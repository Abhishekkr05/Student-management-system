import re

from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from .models import User


def contact_lookup(value):
    value = value.strip().lower()
    if "@" in value:
        validate_email(value)
        return {"email": value}

    number = re.sub(r"[\s()-]", "", value)
    if re.fullmatch(r"[6-9][0-9]{9}", number):
        number = "+91" + number
    if not re.fullmatch(r"\+91[6-9][0-9]{9}", number):
        raise ValidationError("Enter an email address or Indian mobile number.")
    return {"phone": number}


class ContactBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        try:
            user = User.objects.get(**contact_lookup(username))
        except (ValidationError, User.DoesNotExist):
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
