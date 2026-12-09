from django import forms
from django.contrib.auth.forms import AuthenticationForm, UsernameField

from .identity import contact_lookup
from .models import IdentityCard, Membership


class InvitationForm(forms.Form):
    contact = forms.CharField(max_length=254, label="Email or Indian mobile number")
    role = forms.ChoiceField(choices=[
        (role.value, role.label)
        for role in (Membership.Role.TEACHER, Membership.Role.STUDENT,
                     Membership.Role.FINANCE, Membership.Role.OFFICE)
    ])

    def clean_contact(self):
        contact = self.cleaned_data["contact"]
        contact_lookup(contact)
        return contact


class ContactLoginForm(AuthenticationForm):
    username = UsernameField(max_length=254, widget=forms.TextInput(attrs={"autofocus": True}))


class IdentityCardForm(forms.ModelForm):
    class Meta:
        model = IdentityCard
        fields = ["holder_name", "holder_type", "identifier", "detail", "valid_until", "layout", "color"]
        widgets = {"valid_until": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})}

    def __init__(self, *args, school, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.school = school

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("identifier") and cleaned.get("holder_type"):
            duplicate = IdentityCard.objects.filter(
                school=self.instance.school, holder_type=cleaned["holder_type"],
                identifier=cleaned["identifier"],
            ).exclude(pk=self.instance.pk).exists()
            if duplicate:
                self.add_error("identifier", "An ID card already exists for this ID number and holder type.")
        return cleaned
