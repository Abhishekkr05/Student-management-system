from decimal import Decimal, InvalidOperation

from django import forms

from .academic_forms import AccountChoice, DateInput, school_accounts
from .models import Assessment, AssessmentMark, GradingScale, Membership, Section, Term


class GradingScaleForm(forms.ModelForm):
    thresholds = forms.CharField(
        label="Grade thresholds",
        widget=forms.Textarea(attrs={"rows": 6, "placeholder": "90 A\n75 B\n60 C\n0 D"}),
        help_text="Enter one minimum percentage and grade per line. Include a grade starting at 0.",
        max_length=500,
    )

    class Meta:
        model = GradingScale
        fields = ["name"]

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.school = school

    def clean_thresholds(self):
        thresholds = {}
        for line in self.cleaned_data["thresholds"].splitlines():
            if not line.strip():
                continue
            parts = line.split(maxsplit=1)
            minimum = parts[0]
            grade = parts[1].strip() if len(parts) == 2 else ""
            try:
                percentage = Decimal(minimum)
            except InvalidOperation as error:
                raise forms.ValidationError("Enter a percentage followed by a grade on each line.") from error
            if (
                not percentage.is_finite() or not 0 <= percentage <= 100
                or percentage.as_tuple().exponent < -2
                or percentage in thresholds or not grade or len(grade) > 12
            ):
                raise forms.ValidationError("Use unique percentages from 0 to 100 and grades of up to 12 characters.")
            thresholds[percentage] = grade
        if Decimal(0) not in thresholds:
            raise forms.ValidationError("Include a grade starting at 0 percent.")
        return [
            {"minimum": format(percentage, "f"), "grade": thresholds[percentage]}
            for percentage in sorted(thresholds, reverse=True)
        ]


class AssessmentForm(forms.ModelForm):
    teacher = AccountChoice(queryset=Membership.objects.none())

    class Meta:
        model = Assessment
        fields = ["title", "term", "section", "subject", "teacher", "held_on", "max_marks", "scale"]
        labels = {"held_on": "Assessment date", "max_marks": "Maximum marks", "scale": "Grading scale"}
        widgets = {"held_on": DateInput()}

    def __init__(self, *args, school, teacher_only=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.teacher_only = teacher_only
        self.fields["term"].queryset = Term.objects.filter(year__school=school).select_related("year")
        self.fields["section"].queryset = Section.objects.filter(year__school=school).select_related("year")
        self.fields["subject"].queryset = school.subjects.all()
        self.fields["teacher"].queryset = school_accounts(school, Membership.Role.TEACHER)
        self.fields["scale"].queryset = school.grading_scales.all()
        if teacher_only:
            self.fields = {"teacher": self.fields["teacher"]}
        if self.instance.pk:
            self.fields["version"] = forms.IntegerField(
                min_value=0, widget=forms.HiddenInput, initial=self.instance.draft_version,
            )

    def clean(self):
        values = super().clean()
        term, section, teacher, day = (values.get(field) for field in ("term", "section", "teacher", "held_on"))
        if self.teacher_only:
            section = self.instance.section
        if self.instance.pk and values.get("version") != self.instance.draft_version:
            self.add_error(None, "This assessment changed. Reopen it before saving.")
        if term and section and section.year_id != term.year_id:
            self.add_error("section", "Choose a section from the selected term's academic year.")
        if term and day and not term.starts_on <= day <= term.ends_on:
            self.add_error("held_on", "Choose a date within the selected term.")
        if section and teacher and not section.teachers.filter(pk=teacher.pk).exists():
            self.add_error("teacher", "Choose a teacher assigned to the selected section.")
        return values


class MarkForm(forms.Form):
    status = forms.ChoiceField(choices=AssessmentMark.Status.choices)
    points = forms.DecimalField(max_digits=7, decimal_places=2, min_value=Decimal(0), required=False, label="Marks")
    version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)

    def __init__(self, *args, assessment, **kwargs):
        super().__init__(*args, **kwargs)
        self.assessment = assessment

    def clean(self):
        values = super().clean()
        status, points = values.get("status"), values.get("points")
        if status == AssessmentMark.Status.SCORED and "points" in values:
            if points is None or points > self.assessment.max_marks:
                self.add_error("points", f"Enter marks between 0 and {self.assessment.max_marks}.")
        elif status and points is not None:
            self.add_error("points", "Leave marks blank for an absent or exempt student.")
        return values


class GradeCorrectionForm(MarkForm):
    reason = forms.CharField(max_length=240, widget=forms.Textarea(attrs={"rows": 3}))
