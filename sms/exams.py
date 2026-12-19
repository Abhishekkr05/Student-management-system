from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Prefetch
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from .exam_forms import AssessmentForm, GradeCorrectionForm, GradingScaleForm, MarkForm
from .models import Assessment, AssessmentMark, AuditEvent, GradeCorrection, Membership, School, SectionTeacher
from .school_views import module_context


def exam_scope(request, slug):
    context = module_context(request.user, slug, "exams")
    memberships = context["memberships"]
    admin = any(member.role == Membership.Role.ADMIN for member in memberships)
    teacher_ids = [member.pk for member in memberships if member.role == Membership.Role.TEACHER]
    assessments = Assessment.objects.filter(term__year__school=context["school"]).select_related(
        "term__year", "section__year", "subject", "teacher__user", "scale",
    )
    assigned = assessments.filter(teacher_id__in=teacher_ids).filter(Exists(
        SectionTeacher.objects.filter(teacher_id=OuterRef("teacher_id"), section_id=OuterRef("section_id")),
    ))
    context["exam_admin"] = admin
    context["teacher_ids"] = teacher_ids
    return context, assessments if admin else assigned, assigned


def school_today(context):
    return timezone.localdate(timezone=ZoneInfo(context["school"].timezone))


def eligible_enrollments(assessment, school):
    return assessment.section.enrollments.filter(
        student__school=school, student__role=Membership.Role.STUDENT,
        starts_on__lte=assessment.held_on, ends_on__gte=assessment.held_on,
    )


def audit(context, request, action, target):
    AuditEvent.objects.create(school=context["school"], actor=request.user, action=action, target_id=target)


@never_cache
@login_required
def exams(request, slug):
    context, assessments, _ = exam_scope(request, slug)
    context["assessments"] = Paginator(assessments, 25).get_page(request.GET.get("page"))
    if context["exam_admin"]:
        context["scales"] = context["school"].grading_scales.all()
        context["pending_corrections"] = GradeCorrection.objects.filter(
            mark__assessment__in=assessments, decision=GradeCorrection.Decision.PENDING,
        ).select_related("mark__assessment", "mark__enrollment").order_by("requested_at", "pk")[:25]
    return render(request, "sms/exams.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def exam_setup(request, slug, scale=False):
    context, _, _ = exam_scope(request, slug)
    if not context["exam_admin"]:
        raise Http404
    form_type = GradingScaleForm if scale else AssessmentForm
    form = form_type(request.POST if request.method == "POST" else None, school=context["school"])
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                record = form.save(commit=False)
                if scale:
                    record.bands = form.cleaned_data["thresholds"]
                record.save()
                audit(context, request, "grading_scale_created" if scale else "assessment_created", record.pk)
                if scale:
                    return redirect("exams", slug=slug)
                return redirect("exam_detail", slug=slug, assessment_id=record.pk)
        except IntegrityError:
            form.add_error(None, "A record with these details already exists.")
    context.update(form=form, heading="Add grading scale" if scale else "Create assessment")
    return render(request, "sms/exam_setup.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def exam_edit(request, slug, assessment_id):
    context, assessments, _ = exam_scope(request, slug)
    if not context["exam_admin"]:
        raise Http404
    with transaction.atomic():
        if request.method == "POST":
            assessments = assessments.select_for_update(of=("self",))
        assessment = get_object_or_404(assessments, pk=assessment_id, published_at__isnull=True)
        teacher_only = assessment.marks.exists()
        form = AssessmentForm(
            request.POST if request.method == "POST" else None,
            school=context["school"], instance=assessment, teacher_only=teacher_only,
        )
        if request.method == "POST" and form.is_valid():
            try:
                with transaction.atomic():
                    assessment.draft_version += 1
                    form.save()
                    audit(context, request, "assessment_updated", assessment.pk)
                return redirect("exam_detail", slug=slug, assessment_id=assessment_id)
            except IntegrityError:
                form.add_error(None, "An assessment with these details already exists.")

    context.update(form=form, heading="Reassign teacher" if teacher_only else "Edit assessment")
    return render(request, "sms/exam_setup.html", context)


@never_cache
@login_required
def exam_detail(request, slug, assessment_id):
    context, assessments, assigned = exam_scope(request, slug)
    assessment = get_object_or_404(assessments, pk=assessment_id)
    roster = eligible_enrollments(assessment, context["school"])
    marks = assessment.marks.all()
    if assessment.published_at:
        roster = roster.filter(marks__assessment=assessment)
    context.update(
        assessment=assessment,
        can_mark=assigned.filter(pk=assessment_id).exists() and assessment.held_on <= school_today(context),
        marked_count=marks.count(),
        roster_count=roster.count(),
        roster=Paginator(
            roster.order_by("student_name", "pk").prefetch_related(
                Prefetch("marks", queryset=marks, to_attr="assessment_marks"),
            ), 40,
        ).get_page(request.GET.get("page")),
    )
    return render(request, "sms/exam_detail.html", context)


@never_cache
@login_required
@require_POST
@transaction.atomic
def exam_publish(request, slug, assessment_id):
    context, _, assigned = exam_scope(request, slug)
    School.objects.select_for_update().get(pk=context["school"].pk)
    assessment = get_object_or_404(assigned.select_for_update(of=("self",)), pk=assessment_id)
    target = redirect("exam_detail", slug=slug, assessment_id=assessment_id)
    if assessment.published_at:
        return target
    if request.POST.get("version") != str(assessment.draft_version):
        messages.error(request, "Marks changed after you opened the review. Review the latest marks before publishing.")
    elif assessment.held_on > school_today(context):
        messages.error(request, "Publish on or after the assessment date.")
    else:
        roster = set(eligible_enrollments(assessment, context["school"]).values_list("pk", flat=True))
        marked = set(assessment.marks.values_list("enrollment_id", flat=True))
        if not roster or roster != marked:
            messages.error(request, "Record marks, absence, or an exemption for every student before publishing.")
        else:
            assessment.published_at = timezone.now()
            assessment.published_by = request.user
            assessment.save(update_fields=["published_at", "published_by"])
            audit(context, request, "assessment_published", assessment.pk)
            messages.success(request, "Marks published to student report cards.")
    return target


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def exam_mark(request, slug, assessment_id, enrollment_id):
    context, assessments, assigned = exam_scope(request, slug)
    with transaction.atomic():
        if request.method == "POST":
            assessments = assessments.select_for_update(of=("self",))
        assessment = get_object_or_404(assessments, pk=assessment_id)
        enrollments = eligible_enrollments(assessment, context["school"])
        if request.method == "POST":
            enrollments = enrollments.select_for_update(of=("self",))
        enrollment = get_object_or_404(enrollments, pk=enrollment_id)
        mark = assessment.marks.filter(enrollment=enrollment).first()
        published = bool(assessment.published_at)
        if published and mark is None:
            raise Http404
        can_mark = assigned.filter(pk=assessment_id).exists() and assessment.held_on <= school_today(context)
        can_request = published and (can_mark or context["exam_admin"])
        editable = can_request or (not published and can_mark)
        form = None
        if editable:
            form_type = GradeCorrectionForm if published else MarkForm
            form = form_type(
                request.POST if request.method == "POST" else None,
                assessment=assessment,
                initial={
                    "status": mark.status if mark else AssessmentMark.Status.SCORED,
                    "points": mark.points if mark else None,
                    "version": mark.version if mark else 0,
                },
            )
        if request.method == "POST":
            if not editable:
                raise Http404
            if form.is_valid():
                if form.cleaned_data["version"] != (mark.version if mark else 0):
                    form.add_error(None, "This mark changed. Reopen it before submitting.")
                elif save_mark(request, context, assessment, enrollment, mark, form):
                    if published:
                        return redirect("exam_mark", slug=slug, assessment_id=assessment_id, enrollment_id=enrollment_id)
                    return redirect("exam_detail", slug=slug, assessment_id=assessment_id)

    context.update(
        assessment=assessment, enrollment=enrollment, mark=mark, form=form,
        corrections=mark.corrections.select_related("requested_by", "reviewed_by") if mark else [],
    )
    return render(request, "sms/exam_mark.html", context)


def save_mark(request, context, assessment, enrollment, mark, form):
    status, points = form.cleaned_data["status"], form.cleaned_data["points"]
    if mark and (status, points) == (mark.status, mark.points):
        if assessment.published_at:
            form.add_error(None, "Change the marks or status to request a correction.")
            return False
        return True
    if assessment.published_at:
        if mark.corrections.filter(decision=GradeCorrection.Decision.PENDING).exists():
            form.add_error(None, "This mark already has a pending correction.")
            return False
        correction = GradeCorrection.objects.create(
            mark=mark, previous_status=mark.status, previous_points=mark.points,
            new_status=status, new_points=points, reason=form.cleaned_data["reason"], requested_by=request.user,
        )
        audit(context, request, "grade_correction_requested", correction.pk)
    else:
        if mark:
            mark.status, mark.points = status, points
            mark.version += 1
            mark.save(update_fields=["status", "points", "version"])
        else:
            AssessmentMark.objects.create(assessment=assessment, enrollment=enrollment, status=status, points=points)
        assessment.draft_version += 1
        assessment.save(update_fields=["draft_version"])
    return True


@never_cache
@login_required
@require_POST
@transaction.atomic
def review_correction(request, slug, assessment_id, correction_id):
    context, assessments, _ = exam_scope(request, slug)
    if not context["exam_admin"]:
        raise Http404
    assessment = get_object_or_404(
        assessments.select_for_update(of=("self",)), pk=assessment_id, published_at__isnull=False,
    )
    correction = get_object_or_404(
        GradeCorrection.objects.select_related("mark"), pk=correction_id, mark__assessment=assessment,
    )
    decision = request.POST.get("decision")
    if decision not in {GradeCorrection.Decision.APPROVED, GradeCorrection.Decision.REJECTED}:
        raise Http404
    if correction.requested_by_id == request.user.pk:
        raise Http404
    mark = correction.mark
    target = redirect("exam_mark", slug=slug, assessment_id=assessment_id, enrollment_id=mark.enrollment_id)
    if correction.decision != GradeCorrection.Decision.PENDING:
        return target
    if decision == GradeCorrection.Decision.APPROVED:
        mark.status, mark.points = correction.new_status, correction.new_points
        mark.version += 1
        mark.save(update_fields=["status", "points", "version"])
    correction.decision = decision
    correction.reviewed_by = request.user
    correction.reviewed_at = timezone.now()
    correction.save(update_fields=["decision", "reviewed_by", "reviewed_at"])
    audit(context, request, f"grade_correction_{decision}", correction.pk)
    return target
