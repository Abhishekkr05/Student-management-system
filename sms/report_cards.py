from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Max
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache

from .models import AssessmentMark, Membership
from .school_views import module_context


def report_scope(request, slug):
    context = module_context(request.user, slug, "report-cards")
    school = context["school"]
    marks = AssessmentMark.objects.filter(
        assessment__term__year__school=school, assessment__published_at__isnull=False,
        enrollment__student__school=school,
    )
    if not any(member.role == Membership.Role.ADMIN for member in context["memberships"]):
        student_ids = [member.pk for member in context["memberships"] if member.role == Membership.Role.STUDENT]
        marks = marks.filter(enrollment__student_id__in=student_ids)
    return context, marks


@never_cache
@login_required
def report_cards(request, slug):
    context, marks = report_scope(request, slug)
    reports = marks.order_by().values(
        "assessment__term_id", "assessment__term__name", "assessment__term__year__name",
        "assessment__term__year__starts_on", "assessment__term__starts_on", "enrollment__student_id",
    ).annotate(
        student_name=Max("enrollment__student_name"), total=Count("pk"),
    ).order_by("-assessment__term__year__starts_on", "-assessment__term__starts_on", "student_name", "enrollment__student_id")
    context["reports"] = Paginator(reports, 25).get_page(request.GET.get("page"))
    return render(request, "sms/report_cards.html", context)


@never_cache
@login_required
def report_card(request, slug, term_id, student_id):
    context, visible = report_scope(request, slug)
    marks = list(visible.filter(
        assessment__term_id=term_id, enrollment__student_id=student_id,
    ).select_related(
        "assessment__term__year", "assessment__scale", "assessment__subject", "assessment__section__year", "enrollment",
    ).order_by("-assessment__held_on", "-assessment_id"))
    if not marks:
        raise Http404
    context.update(marks=marks, term=marks[0].assessment.term, student_name=marks[0].enrollment.student_name)
    return render(request, "sms/report_card.html", context)
