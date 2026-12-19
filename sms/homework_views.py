from zoneinfo import ZoneInfo

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import content_disposition_header
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .academic_forms import DateInput
from .models import AuditEvent, Enrollment, Homework, HomeworkAttachment, Membership, Section, SectionTeacher
from .school_views import module_context


class HomeworkForm(forms.ModelForm):
    attachment = forms.FileField(
        required=False, label="Attach PDF (up to 2 MB)",
        widget=forms.FileInput(attrs={"accept": ".pdf,application/pdf"}),
    )
    remove_attachment = forms.BooleanField(required=False, label="Remove current attachment")
    version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)

    class Meta:
        model = Homework
        fields = ["section", "title", "instructions", "due_on"]
        widgets = {"due_on": DateInput(), "instructions": forms.Textarea(attrs={"rows": 7})}
        labels = {"due_on": "Due date"}

    def __init__(self, *args, sections, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["section"].queryset = sections
        self.initial["version"] = self.instance.version if self.instance.pk else 0
        if not self.instance.pk or not HomeworkAttachment.objects.filter(homework=self.instance).exists():
            self.fields.pop("remove_attachment")

    def clean_attachment(self):
        attachment = self.cleaned_data["attachment"]
        if attachment:
            if attachment.size > 2 * 1024 * 1024:
                raise forms.ValidationError("Choose a PDF file of 2 MB or less.")
            if not attachment.name.lower().endswith(".pdf") or attachment.read(5) != b"%PDF-":
                raise forms.ValidationError("Choose a PDF file.")
            attachment.seek(0)
        return attachment

    def clean(self):
        values = super().clean()
        section, due_on = values.get("section"), values.get("due_on")
        if section and due_on and not section.year.starts_on <= due_on <= section.year.ends_on:
            self.add_error("due_on", "Choose a due date within the section’s academic year.")
        if values.get("version") != self.initial["version"]:
            self.add_error(None, "This draft changed. Reload the page before saving.")
        return values


def homework_scope(request, slug):
    context = module_context(request.user, slug, "homework")
    school = context["school"]
    memberships = context["memberships"]
    roles = {membership.role for membership in memberships}
    teacher_ids = [member.pk for member in memberships if member.role == Membership.Role.TEACHER]
    student_ids = [member.pk for member in memberships if member.role == Membership.Role.STUDENT]

    sections = Section.objects.filter(year__school=school).select_related("year")
    assignments = Homework.objects.filter(section__year__school=school).select_related("section__year")
    if Membership.Role.ADMIN in roles:
        return context, sections, assignments, assignments

    teaching = sections.filter(Exists(
        SectionTeacher.objects.filter(section_id=OuterRef("pk"), teacher_id__in=teacher_ids)
    ))
    editable = assignments.filter(section__in=teaching, author=request.user)
    published = Q(published_on__isnull=False)
    student_enrollment = Exists(Enrollment.objects.filter(
        student_id__in=student_ids, section_id=OuterRef("section_id"),
        starts_on__lte=OuterRef("published_on"), ends_on__gte=OuterRef("published_on"),
    ))
    can_view_published = Q(section__in=teaching) | Q(student_enrollment)
    if Membership.Role.OFFICE in roles:
        can_view_published = Q()
    visible = assignments.filter(Q(pk__in=editable) | (published & can_view_published))
    return context, teaching, visible, editable


@never_cache
@login_required
def homework_list(request, slug):
    context, sections, visible, _ = homework_scope(request, slug)
    context["can_create"] = sections.exists()
    context["assignments"] = Paginator(visible, 25).get_page(request.GET.get("page"))
    return render(request, "sms/homework_list.html", context)


@never_cache
@login_required
def homework_detail(request, slug, homework_id):
    context, _, visible, editable = homework_scope(request, slug)
    assignment = get_object_or_404(visible, pk=homework_id)
    context["assignment"] = assignment
    context["attachment_name"] = HomeworkAttachment.objects.filter(homework=assignment).values_list("filename", flat=True).first()
    context["can_edit"] = assignment.published_on is None and editable.filter(pk=homework_id).exists()
    return render(request, "sms/homework_detail.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def homework_editor(request, slug, homework_id=None):
    context, sections, _, editable = homework_scope(request, slug)
    if not sections.exists():
        raise Http404
    with transaction.atomic():
        assignment = None
        if homework_id is not None:
            assignment = get_object_or_404(
                editable.select_for_update(), pk=homework_id, published_on__isnull=True,
            )
        form = HomeworkForm(
            request.POST if request.method == "POST" else None,
            request.FILES if request.method == "POST" else None,
            instance=assignment, sections=sections,
        )
        if request.method == "POST" and form.is_valid():
            saved = form.save(commit=False)
            if assignment is None:
                saved.author = request.user
            else:
                saved.version += 1
            saved.save()
            if attachment := form.cleaned_data["attachment"]:
                HomeworkAttachment.objects.update_or_create(
                    homework=saved, defaults={"filename": attachment.name[:120], "content": attachment.read()},
                )
            elif form.cleaned_data.get("remove_attachment"):
                HomeworkAttachment.objects.filter(homework=saved).delete()
            AuditEvent.objects.create(
                school=context["school"], actor=request.user,
                action="homework_created" if assignment is None else "homework_updated", target_id=saved.pk,
            )
            return redirect("homework_detail", slug=slug, homework_id=saved.pk)

    context.update(form=form, assignment=assignment)
    return render(request, "sms/homework_editor.html", context)


@never_cache
@login_required
@require_POST
@transaction.atomic
def homework_publish(request, slug, homework_id):
    context, _, _, editable = homework_scope(request, slug)
    assignment = get_object_or_404(editable.select_for_update(), pk=homework_id)
    target = redirect("homework_detail", slug=slug, homework_id=assignment.pk)
    if assignment.published_on is not None:
        return target

    today = timezone.localdate(timezone=ZoneInfo(context["school"].timezone))
    if request.POST.get("version") != str(assignment.version):
        messages.error(request, "The draft changed. Review the latest version before publishing.")
    elif not assignment.section.year.starts_on <= today <= assignment.due_on:
        messages.error(request, "Publish during the academic year, on or before the due date.")
    else:
        assignment.published_on = today
        assignment.save(update_fields=["published_on"])
        AuditEvent.objects.create(
            school=context["school"], actor=request.user, action="homework_published", target_id=assignment.pk,
        )
        messages.success(request, "Homework published.")
    return target


@never_cache
@login_required
def homework_download(request, slug, homework_id):
    _, _, visible, _ = homework_scope(request, slug)
    attachment = get_object_or_404(HomeworkAttachment, homework_id=homework_id, homework__in=visible)
    response = HttpResponse(bytes(attachment.content), content_type="application/octet-stream")
    response["Content-Disposition"] = content_disposition_header(True, attachment.filename)
    return response
