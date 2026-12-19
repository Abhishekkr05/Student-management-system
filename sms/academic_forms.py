from django import forms

from .models import AcademicYear, Attendance, Enrollment, Membership, Section, SectionTeacher, Subject, Term


class DateInput(forms.DateInput):
    input_type = "date"

    def __init__(self):
        super().__init__(format="%Y-%m-%d")


def school_accounts(school, role):
    return school.memberships.filter(
        role=role, is_active=True, user__is_active=True, activated_at__isnull=False,
    ).select_related("user").order_by("user__email", "user__phone")


class AccountChoice(forms.ModelChoiceField):
    def label_from_instance(self, membership):
        return membership.user.get_full_name() or membership.user.email or membership.user.phone


class AcademicYearForm(forms.ModelForm):
    class Meta:
        model = AcademicYear
        fields = ["name", "starts_on", "ends_on"]
        widgets = {"starts_on": DateInput(), "ends_on": DateInput()}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.school = school

    def clean(self):
        values = super().clean()
        if values.get("name") and self.instance.school.academic_years.filter(name=values["name"]).exists():
            self.add_error("name", "This school already has an academic year with that name.")
        if values.get("starts_on") and values.get("ends_on") and values["ends_on"] < values["starts_on"]:
            self.add_error("ends_on", "The end date must be on or after the start date.")
        return values


class SectionForm(forms.ModelForm):
    class Meta:
        model = Section
        fields = ["year", "grade", "name"]
        labels = {"grade": "Grade or class", "name": "Section"}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["year"].queryset = school.academic_years.all()

    def clean(self):
        values = super().clean()
        if all(values.get(key) for key in ("year", "grade", "name")) and Section.objects.filter(**values).exists():
            self.add_error("name", "This section already exists in the selected class and year.")
        return values


class SectionTeacherForm(forms.ModelForm):
    teacher = AccountChoice(queryset=Membership.objects.none())

    class Meta:
        model = SectionTeacher
        fields = ["section", "teacher"]

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["section"].queryset = Section.objects.filter(year__school=school).select_related("year")
        self.fields["teacher"].queryset = school_accounts(school, Membership.Role.TEACHER)


class EnrollmentForm(forms.ModelForm):
    student = AccountChoice(queryset=Membership.objects.none(), label="Student account")

    class Meta:
        model = Enrollment
        fields = ["student", "student_name", "section", "starts_on", "ends_on"]
        widgets = {"starts_on": DateInput(), "ends_on": DateInput()}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["section"].queryset = Section.objects.filter(year__school=school).select_related("year")
        self.fields["student"].queryset = school_accounts(school, Membership.Role.STUDENT)

    def clean(self):
        values = super().clean()
        section, start, end = (values.get(key) for key in ("section", "starts_on", "ends_on"))
        if section and start and end and not section.year.starts_on <= start <= end <= section.year.ends_on:
            self.add_error("ends_on", "Enter an enrollment date range within the academic year.")
        return values


class AttendanceDateForm(forms.Form):
    day = forms.DateField(widget=DateInput(), label="Attendance date")


class AttendanceEntryForm(forms.Form):
    status = forms.ChoiceField(choices=[("", "Choose a status"), *Attendance.Status.choices])
    version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    reason = forms.CharField(max_length=240, required=False, label="Correction reason")


class TermForm(forms.ModelForm):
    class Meta:
        model = Term
        fields = ["year", "name", "starts_on", "ends_on"]
        widgets = {"starts_on": DateInput(), "ends_on": DateInput()}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["year"].queryset = school.academic_years.all()

    def clean(self):
        values = super().clean()
        year, start, end = (values.get(key) for key in ("year", "starts_on", "ends_on"))
        if year and start and end and not year.starts_on <= start <= end <= year.ends_on:
            self.add_error("ends_on", "Choose an ordered date range within the academic year.")
        return values


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ["code", "name"]

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.school = school

    def clean_code(self):
        code = self.cleaned_data["code"].upper()
        if len(code) > self.fields["code"].max_length or self.instance.school.subjects.filter(code=code).exists():
            raise forms.ValidationError("Use a unique subject code of at most 16 characters.")
        return code


class EnrollmentChangeForm(forms.Form):
    effective_on = forms.DateField(
        widget=DateInput(), label="Effective date",
        help_text="The student's final day in their current section is the day before this date.",
    )
    destination = forms.ModelChoiceField(queryset=Section.objects.none(), required=False, label="New section")

    def __init__(self, *args, enrollment, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["destination"].queryset = Section.objects.filter(year__school=school).exclude(
            pk=enrollment.section_id,
        ).select_related("year")
        if enrollment.student.is_active:
            self.fields["destination"].help_text = "Leave blank to withdraw without transferring."
        else:
            self.fields["destination"].queryset = self.fields["destination"].queryset.none()
            self.fields["destination"].help_text = "Reactivate the student account before transferring it."
