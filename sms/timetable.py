from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .academic_forms import AccountChoice, DateInput, school_accounts
from .models import AuditEvent, Enrollment, Membership, School, Section, Term, TimetableSlot
from .school_views import module_context


class TimetableSlotForm(forms.ModelForm):
    teacher = AccountChoice(queryset=Membership.objects.none())

    class Meta:
        model = TimetableSlot
        fields = ["section", "subject", "teacher", "weekday", "starts_at", "ends_at", "room"]
        widgets = {
            "starts_at": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "ends_at": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }

    def __init__(self, *args, term, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.term = term
        self.fields["section"].queryset = term.year.sections.select_related("year")
        self.fields["subject"].queryset = term.year.school.subjects.all()
        self.fields["teacher"].queryset = school_accounts(term.year.school, Membership.Role.TEACHER)

    def clean_room(self):
        return " ".join(self.cleaned_data["room"].split())

    def clean(self):
        values = super().clean()
        section, teacher = values.get("section"), values.get("teacher")
        if section and teacher and not section.teachers.filter(pk=teacher.pk).exists():
            self.add_error("teacher", "Choose a teacher assigned to this section.")
        start, end = values.get("starts_at"), values.get("ends_at")
        if start and end and end <= start:
            self.add_error("ends_at", "The end time must be after the start time.")
        return values


class TimetableDateForm(forms.Form):
    day = forms.DateField(widget=DateInput(), label="Date")


def scope(request, slug):
    context = module_context(request.user, slug, "timetable")
    roles = {member.role for member in context["memberships"]}
    manager = bool(roles & {Membership.Role.ADMIN, Membership.Role.OFFICE})
    terms = Term.objects.filter(year__school=context["school"]).select_related("year")
    context["manager"] = manager
    return context, terms


def periods(term):
    return term.slots.select_related("section__year", "subject", "teacher__user").order_by(
        "weekday", "starts_at", "section__grade", "section__name",
    )


@never_cache
@login_required
def timetable(request, slug):
    context, terms = scope(request, slug)
    if context["manager"]:
        context["terms"] = terms
    else:
        today = timezone.localdate(timezone=ZoneInfo(context["school"].timezone))
        date_form = TimetableDateForm(request.GET or None, initial={"day": today})
        day = date_form.cleaned_data["day"] if date_form.is_bound and date_form.is_valid() else today
        context["date_form"] = date_form
        if not date_form.errors:
            teacher_ids = [member.pk for member in context["memberships"] if member.role == Membership.Role.TEACHER]
            student_ids = [member.pk for member in context["memberships"] if member.role == Membership.Role.STUDENT]
            sections = Enrollment.objects.filter(
                student_id__in=student_ids, starts_on__lte=day, ends_on__gte=day,
            ).values("section_id")
            context["slots"] = TimetableSlot.objects.filter(
                term__in=terms.filter(starts_on__lte=day, ends_on__gte=day, timetable_published_at__isnull=False),
            ).filter(Q(teacher_id__in=teacher_ids) | Q(section_id__in=sections)).select_related(
                "section__year", "subject", "teacher__user",
            )
    return render(request, "sms/timetable.html", context)


@never_cache
@login_required
def timetable_term(request, slug, term_id):
    context, terms = scope(request, slug)
    if not context["manager"]:
        raise Http404
    term = get_object_or_404(terms, pk=term_id)
    context.update(term=term, slots=periods(term))
    return render(request, "sms/timetable_term.html", context)


def overlap(first, second):
    if first.weekday != second.weekday or first.starts_at >= second.ends_at or second.starts_at >= first.ends_at:
        return False
    first_day = max(first.term.starts_on, second.term.starts_on)
    last_day = min(first.term.ends_on, second.term.ends_on)
    return first_day + timedelta(days=(first.weekday - first_day.isoweekday()) % 7) <= last_day


def conflict(slot, others):
    for other in others:
        if not overlap(slot, other):
            continue
        if slot.teacher_id == other.teacher_id:
            return "Teacher"
        if slot.section_id == other.section_id:
            return "Section"
        if slot.room and slot.room.casefold() == other.room.casefold():
            return "Room"
    return None


def published_slots(school, term):
    return TimetableSlot.objects.filter(
        term__year__school=school, term__timetable_published_at__isnull=False,
        term__starts_on__lte=term.ends_on, term__ends_on__gte=term.starts_on,
    ).select_related("term")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def timetable_editor(request, slug, term_id, slot_id=None):
    context, terms = scope(request, slug)
    if not context["manager"]:
        raise Http404
    school = context["school"]
    with transaction.atomic():
        if request.method == "POST":
            School.objects.select_for_update().get(pk=school.pk)
        term = get_object_or_404(terms.filter(timetable_published_at__isnull=True), pk=term_id)
        slot = get_object_or_404(term.slots, pk=slot_id) if slot_id is not None else None
        if request.method == "POST" and slot and request.POST.get("remove") == "1":
            slot.delete()
            return redirect("timetable_term", slug=slug, term_id=term.pk)
        form = TimetableSlotForm(
            request.POST if request.method == "POST" else None, term=term, instance=slot,
        )
        if request.method == "POST" and form.is_valid():
            candidate = form.save(commit=False)
            others = term.slots.exclude(pk=candidate.pk).filter(weekday=candidate.weekday).select_related("term")
            problem = conflict(candidate, others) or conflict(candidate, published_slots(school, term).filter(weekday=candidate.weekday))
            if problem:
                form.add_error(None, f"{problem} conflict with another period. Choose a different time or resource.")
            else:
                candidate.save()
                return redirect("timetable_term", slug=slug, term_id=term.pk)
    context.update(term=term, form=form, slot=slot)
    return render(request, "sms/timetable_editor.html", context)


@never_cache
@login_required
@require_POST
@transaction.atomic
def timetable_publish(request, slug, term_id):
    context, terms = scope(request, slug)
    if not context["manager"]:
        raise Http404
    school = context["school"]
    School.objects.select_for_update().get(pk=school.pk)
    term = get_object_or_404(terms, pk=term_id)
    target = redirect("timetable_term", slug=slug, term_id=term.pk)
    if term.timetable_published_at:
        return target
    slots = list(periods(term))
    conflicts = defaultdict(list)
    for published in published_slots(school, term):
        conflicts[published.weekday].append(published)
    teachers = set(school_accounts(school, Membership.Role.TEACHER).values_list("pk", flat=True))
    assignments = set(Section.objects.filter(year=term.year).values_list("pk", "teachers"))
    error = "Add at least one period before publishing." if not slots else None
    for slot in slots:
        if slot.teacher_id not in teachers or (slot.section_id, slot.teacher_id) not in assignments:
            error = "Every period must have an active teacher assigned to its section."
            break
        if problem := conflict(slot, conflicts[slot.weekday]):
            error = f"Resolve the {problem.lower()} conflict before publishing."
            break
        conflicts[slot.weekday].append(slot)
    if error:
        context.update(term=term, slots=slots, publish_error=error)
        return render(request, "sms/timetable_term.html", context, status=400)
    term.timetable_published_at = timezone.now()
    term.save(update_fields=["timetable_published_at"])
    AuditEvent.objects.create(school=school, actor=request.user, target_id=term.pk, action="timetable_published")
    return target
