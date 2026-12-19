import csv
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .academic_forms import (
    AcademicYearForm, AttendanceDateForm, AttendanceEntryForm, EnrollmentChangeForm, EnrollmentForm,
    SectionForm, SectionTeacherForm, SubjectForm, TermForm, school_accounts,
)
from .models import Attendance, AttendanceChange, AuditEvent, Enrollment, Membership, School, Section, Term
from .school_views import module_context

SETUP_FORMS = {
    "year": ("Add academic year", AcademicYearForm),
    "term": ("Add term", TermForm),
    "subject": ("Add subject", SubjectForm),
    "section": ("Add section", SectionForm),
    "teacher": ("Assign teacher", SectionTeacherForm),
    "enrollment": ("Enroll student", EnrollmentForm),
}


def school_sections(school):
    return Section.objects.filter(year__school=school).select_related("year")


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def academic_setup(request, slug, operation=None):
    context = module_context(request.user, slug, "academic-setup")
    school = context["school"]
    if operation is None:
        sections = school_sections(school).prefetch_related(
            Prefetch("teachers", queryset=school_accounts(school, Membership.Role.TEACHER))
        )
        enrollments = Enrollment.objects.filter(section__year__school=school).select_related(
            "section__year",
        ).order_by("-starts_on", "student_name", "pk")
        context.update(
            years=school.academic_years.all(), sections=sections,
            terms=Term.objects.filter(year__school=school).select_related("year"), subjects=school.subjects.all(),
            enrollments=Paginator(enrollments, 25).get_page(request.GET.get("page")),
        )
        return render(request, "sms/academic_setup.html", context)

    if operation not in SETUP_FORMS:
        raise Http404
    title, form_type = SETUP_FORMS[operation]
    form = form_type(request.POST if request.method == "POST" else None, school=school)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                if operation == "term":
                    year = school.academic_years.select_for_update().get(pk=form.instance.year_id)
                    if year.terms.filter(starts_on__lte=form.instance.ends_on, ends_on__gte=form.instance.starts_on).exists():
                        form.add_error("starts_on", "This term overlaps another term in the same year.")
                existing_enrollment = False
                if operation == "enrollment":
                    School.objects.select_for_update().get(pk=school.pk)
                    student = get_object_or_404(
                        school_accounts(school, Membership.Role.STUDENT).select_for_update(),
                        pk=form.instance.student_id,
                    )
                    existing_enrollment = student.enrollments.filter(
                        starts_on__lte=form.instance.ends_on, ends_on__gte=form.instance.starts_on,
                    ).exists()
                if existing_enrollment:
                    form.add_error("student", "This student already has an enrollment during these dates.")
                if not form.errors:
                    record = form.save()
                    AuditEvent.objects.create(
                        school=school, actor=request.user, action=f"academic_{operation}_created",
                        target_id=record.pk,
                    )
                    return redirect("academic_setup", slug=slug)
        except IntegrityError:
            form.add_error(None, "The record could not be saved. Check for a duplicate and try again.")
    context.update(form=form, title=title)
    return render(request, "sms/academic_form.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def enrollment_change(request, slug, enrollment_id):
    context = module_context(request.user, slug, "academic-setup")
    school = context["school"]
    enrollments = Enrollment.objects.filter(section__year__school=school, student__school=school)
    enrollment = get_object_or_404(enrollments.select_related("student", "section__year"), pk=enrollment_id)
    form = EnrollmentChangeForm(
        request.POST if request.method == "POST" else None, enrollment=enrollment, school=school,
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            School.objects.select_for_update().get(pk=school.pk)
            student = school.memberships.select_for_update().get(pk=enrollment.student_id)
            enrollment = enrollments.select_for_update().get(pk=enrollment_id)
            day = form.cleaned_data["effective_on"]
            destination = form.cleaned_data["destination"]
            today = timezone.localdate(timezone=ZoneInfo(school.timezone))
            if day < today:
                form.add_error("effective_on", "Choose today or a future date to preserve enrollment history.")
            elif not enrollment.starts_on < day <= enrollment.ends_on:
                form.add_error("effective_on", "Choose a date after enrollment began and on or before its current end.")
            elif enrollment.attendance.filter(day__gte=day).exists():
                form.add_error("effective_on", "Choose a date after the last recorded attendance in this section.")
            elif enrollment.marks.filter(assessment__held_on__gte=day).exists():
                form.add_error("effective_on", "Choose a date after the last assessment with recorded marks in this section.")
            elif destination and (
                not student.is_active
                or not student.user.is_active
                or not destination.year.starts_on <= day <= destination.year.ends_on
            ):
                form.add_error("destination", "Choose a section in session on that date for an active student.")
            elif destination and student.enrollments.exclude(pk=enrollment.pk).filter(
                starts_on__lte=destination.year.ends_on, ends_on__gte=day,
            ).exists():
                form.add_error("destination", "The new enrollment would overlap another enrollment.")
            else:
                enrollment.ends_on = day - timedelta(days=1)
                enrollment.save(update_fields=["ends_on"])
                if destination:
                    Enrollment.objects.create(
                        section=destination, student=student, student_name=enrollment.student_name,
                        starts_on=day, ends_on=destination.year.ends_on,
                    )
                AuditEvent.objects.create(
                    school=school, actor=request.user, target_id=enrollment.pk,
                    action="enrollment_transferred" if destination else "enrollment_withdrawn",
                )
                return redirect("academic_setup", slug=slug)
    context.update(enrollment=enrollment, form=form)
    return render(request, "sms/enrollment_change.html", context)


def attendance_scope(context):
    roles = {membership.role for membership in context["memberships"]}
    sections = school_sections(context["school"])
    can_manage = Membership.Role.ADMIN in roles
    teacher_ids = [membership.pk for membership in context["memberships"] if membership.role == Membership.Role.TEACHER]
    if can_manage or Membership.Role.OFFICE in roles:
        return sections, can_manage, teacher_ids
    return sections.filter(teachers__in=teacher_ids).distinct(), can_manage, teacher_ids


@never_cache
@login_required
def attendance_page(request, slug):
    context = module_context(request.user, slug, "attendance")
    school = context["school"]
    sections, can_manage, teacher_ids = attendance_scope(context)
    student_ids = [membership.pk for membership in context["memberships"] if membership.role == Membership.Role.STUDENT]
    history = Attendance.objects.filter(
        enrollment__student_id__in=student_ids, enrollment__section__year__school=school,
    ).select_related("enrollment__section__year").order_by("-day", "-pk")
    context.update(
        sections=sections,
        show_register=can_manage or bool(teacher_ids) or any(
            membership.role == Membership.Role.OFFICE for membership in context["memberships"]
        ),
        show_history=bool(student_ids),
        history=Paginator(history, 25).get_page(request.GET.get("page")),
    )
    return render(request, "sms/attendance.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def attendance_register(request, slug, section_id, enrollment_id=None, export=False):
    context = module_context(request.user, slug, "attendance")
    school = context["school"]
    sections, can_manage, teacher_ids = attendance_scope(context)
    section = get_object_or_404(sections, pk=section_id)
    can_mark = can_manage or section.teachers.filter(pk__in=teacher_ids).exists()
    today = timezone.localdate(timezone=ZoneInfo(school.timezone))
    default_day = min(today, section.year.ends_on)
    default_day = default_day if default_day >= section.year.starts_on else None
    date_form = AttendanceDateForm(request.GET if "day" in request.GET else None, initial={"day": default_day})
    day = date_form.cleaned_data["day"] if date_form.is_bound and date_form.is_valid() else default_day
    if (enrollment_id is not None or export) and not date_form.is_bound:
        raise Http404
    if date_form.errors:
        day = None
    if day and not section.year.starts_on <= day <= min(section.year.ends_on, today):
        date_form.add_error("day", "Choose a date in this academic year on or before today.")
        day = None

    context.update(section=section, day=day, date_form=date_form, can_mark=can_mark)
    if day is None:
        if enrollment_id is not None or export:
            raise Http404
        return render(request, "sms/attendance_register.html", context)

    roster = section.enrollments.filter(starts_on__lte=day, ends_on__gte=day).order_by("student_name", "pk")
    records = Attendance.objects.filter(day=day)
    if enrollment_id is None:
        if request.method == "POST":
            raise Http404
        roster = roster.prefetch_related(Prefetch("attendance", queryset=records, to_attr="daily_record"))
        if export:
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = f'attachment; filename="attendance-{day.isoformat()}.csv"'
            response.write("\ufeff")
            writer = csv.writer(response)
            writer.writerow(("Date", "Student", "Section", "Status"))
            for enrollment in roster:
                record = next(iter(enrollment.daily_record), None)
                writer.writerow((
                    day.isoformat(), csv_cell(enrollment.student_name), csv_cell(str(section)),
                    record.get_status_display() if record else "Unmarked",
                ))
            AuditEvent.objects.create(
                school=school, actor=request.user, action="attendance_exported", target_id=section.pk,
            )
            return response
        context["roster"] = roster
        return render(request, "sms/attendance_register.html", context)

    if not can_mark:
        raise Http404
    register_url = reverse("attendance_register", args=[slug, section_id], query={"day": day.isoformat()})
    with transaction.atomic():
        enrollment = get_object_or_404(roster.select_for_update(), pk=enrollment_id)
        record = records.filter(enrollment=enrollment).first()
        form = AttendanceEntryForm(
            request.POST if request.method == "POST" else None,
            initial={"status": record.status if record else "", "version": record.version if record else 0},
        )
        if request.method == "POST" and form.is_valid():
            status = form.cleaned_data["status"]
            reason = form.cleaned_data["reason"]
            if record and status == record.status:
                return redirect(register_url)
            if form.cleaned_data["version"] != (record.version if record else 0):
                form.add_error(None, "Someone changed this record. Reload it before making another correction.")
            elif record and not reason:
                form.add_error("reason", "Enter a reason for the correction.")
            else:
                previous = record.status if record else ""
                if record:
                    record.status = status
                    record.version += 1
                    record.save(update_fields=["status", "version"])
                else:
                    record = Attendance.objects.create(enrollment=enrollment, day=day, status=status)
                AttendanceChange.objects.create(
                    attendance=record, actor=request.user, previous_status=previous, status=status, reason=reason,
                )
                return redirect(register_url)

    context.update(enrollment=enrollment, form=form, changes=record.changes.all() if record else [])
    return render(request, "sms/attendance_entry.html", context)


def csv_cell(value):
    if value.startswith(("\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value
