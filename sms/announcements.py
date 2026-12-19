from zoneinfo import ZoneInfo

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.functions import TruncDate
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.utils.timezone import now
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .models import Announcement, AuditEvent, Enrollment, Membership, Section
from .school_views import module_context


class AnnouncementForm(forms.ModelForm):
    publish_at = forms.DateTimeField(
        widget=forms.DateTimeInput(format="%Y-%m-%dT%H:%M", attrs={"type": "datetime-local"}),
        input_formats=["%Y-%m-%dT%H:%M"], required=False, label="Publish at",
        help_text="Leave blank to publish immediately. Scheduled times use the school's timezone.",
    )

    class Meta:
        model = Announcement
        fields = ["title", "body", "section", "audience_role", "publish_at"]

    def __init__(self, *args, sections, manager, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["section"].queryset = sections
        self.fields["section"].required = not manager
        if not manager:
            self.fields.pop("audience_role")

    def clean(self):
        values = super().clean()
        if values.get("section") and values.get("audience_role"):
            self.add_error("audience_role", "Choose a section or a role. Leave both blank for the whole school.")
        return values

    def clean_publish_at(self):
        return self.cleaned_data["publish_at"] or now()


def announcement_scope(request, slug):
    context = module_context(request.user, slug, "announcements")
    roles = {member.role for member in context["memberships"]}
    teacher_ids = [member.pk for member in context["memberships"] if member.role == Membership.Role.TEACHER]
    student_ids = [member.pk for member in context["memberships"] if member.role == Membership.Role.STUDENT]
    school = context["school"]
    manager = bool(roles & {Membership.Role.ADMIN, Membership.Role.OFFICE})
    sections = Section.objects.filter(year__school=school).select_related("year")
    context.update(can_create=manager or sections.filter(teachers__in=teacher_ids).exists(), school_timezone=school.timezone)
    notices = Announcement.objects.filter(school=school).select_related("section__year")
    if manager:
        return context, sections, notices, manager
    teaching = sections.filter(teachers__in=teacher_ids)
    active_enrollment = Enrollment.objects.filter(
        student_id__in=student_ids, section_id=OuterRef("section_id"),
        starts_on__lte=OuterRef("publication_day"), ends_on__gte=OuterRef("publication_day"),
    )
    notices = notices.annotate(publication_day=TruncDate("publish_at", tzinfo=ZoneInfo(school.timezone))).filter(
        (
            Q(publish_at__lte=now()) & (
                Q(section__isnull=True, audience_role__in=["", *roles])
                | Q(section__in=teaching)
                | Q(Exists(active_enrollment))
            )
        ) | Q(author=request.user, section__in=teaching)
    )
    return context, teaching.distinct(), notices, manager


@never_cache
@login_required
def announcement_list(request, slug):
    context, _, notices, _ = announcement_scope(request, slug)
    context["notices"] = Paginator(notices, 20).get_page(request.GET.get("page"))
    context["now"] = now()
    return render(request, "sms/announcements.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def announcement_create(request, slug):
    context, sections, _, manager = announcement_scope(request, slug)
    if not context["can_create"]:
        raise Http404
    form = AnnouncementForm(
        request.POST if request.method == "POST" else None, sections=sections, manager=manager,
    )
    with timezone.override(ZoneInfo(context["school_timezone"])):
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                notice = form.save(commit=False)
                notice.school = context["school"]
                notice.author = request.user
                notice.save()
                AuditEvent.objects.create(
                    school=notice.school, actor=request.user, target_id=notice.pk, action="announcement_created",
                )
            return redirect("announcements", slug=slug)
    context["form"] = form
    return render(request, "sms/announcement_create.html", context)
