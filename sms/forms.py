from django import forms
from django.contrib.auth.forms import AuthenticationForm, UsernameField

from .identity import contact_lookup
from .models import Membership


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
