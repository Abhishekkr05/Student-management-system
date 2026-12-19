from base64 import b32encode

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import INTERNAL_RESET_SESSION_TOKEN, LoginView, PasswordResetConfirmView
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils.encoding import force_bytes
from django.utils.http import url_has_allowed_host_and_scheme, urlsafe_base64_encode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice

from .access import active_memberships
from .forms import ContactLoginForm
from .identity import contact_lookup
from .models import AccountSecurityEvent, SecurityAttempt, User
from .security import attempt_key, contact_key, needs_mfa, record_attempt, recovery_token, send_reset_link


class ThrottledLoginView(LoginView):
    template_name = "sms/login.html"
    authentication_form = ContactLoginForm

    def post(self, request, *args, **kwargs):
        contact = contact_key(request.POST.get("username", "")[:254])
        source = request.META.get("REMOTE_ADDR", "")
        self.contact_attempt_key = attempt_key("login-contact", contact)
        if not (
            record_attempt(attempt_key("login-source", source), limit=50, minutes=10)
            and record_attempt(self.contact_attempt_key, limit=8, minutes=10)
        ):
            return self.render_to_response(
                self.get_context_data(form=self.get_form_class()(), throttled=True), status=429,
            )
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        SecurityAttempt.objects.filter(pk=self.contact_attempt_key).delete()
        return super().form_valid(form)


class AuthenticatorCodeForm(forms.Form):
    code = forms.RegexField(
        regex=r"^[0-9]{6}$", label="Authenticator code",
        widget=forms.TextInput(attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}),
    )


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def verify_mfa(request):
    target = request.POST.get("next") if request.method == "POST" else request.GET.get("next")
    if not target or not url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        target = reverse("home")
    if request.user.is_verified() or not needs_mfa(request.user):
        return redirect(target)

    form = AuthenticatorCodeForm(request.POST if request.method == "POST" else None)
    with transaction.atomic():
        user = get_object_or_404(User.objects.select_for_update(), pk=request.user.pk, is_active=True)
        device, _ = TOTPDevice.objects.get_or_create(user=user, name="School portal", defaults={"confirmed": False})
        if request.method == "POST" and form.is_valid():
            if device.verify_token(form.cleaned_data["code"]):
                if not device.confirmed:
                    device.confirmed = True
                    device.save(update_fields=["confirmed"])
                    AccountSecurityEvent.objects.create(user=user, action="authenticator_enrolled")
                otp_login(request, device)
                request.session.cycle_key()
                return redirect(target)
            form.add_error("code", "Invalid or recently used code. Wait for a new code and try again.")

    return render(request, "sms/verify_mfa.html", {
        "form": form, "next": target,
        "setup_key": b32encode(device.bin_key).decode() if not device.confirmed else "",
    })


class RecoveryContactForm(forms.Form):
    contact = forms.CharField(max_length=254, label="Email or Indian mobile number")

    def clean_contact(self):
        contact = self.cleaned_data["contact"]
        contact_lookup(contact)
        return contact


def recovery_eligible(user):
    return user.is_active and user.has_usable_password() and (active_memberships(user).exists() or needs_mfa(user))


@never_cache
@require_http_methods(["GET", "POST"])
def request_recovery(request):
    form = RecoveryContactForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        lookup = contact_lookup(form.cleaned_data["contact"])
        channel, destination = next(iter(lookup.items()))
        source = request.META.get("REMOTE_ADDR", "")
        if (
            record_attempt(attempt_key("recovery-source", source), limit=20, minutes=15)
            and record_attempt(attempt_key("recovery-contact", destination), limit=3, minutes=15)
        ):
            user = User.objects.filter(**lookup, is_active=True).first()
            if user and recovery_eligible(user):
                path = reverse("reset_password", args=[urlsafe_base64_encode(force_bytes(user.pk)), recovery_token.make_token(user)])
                origin = settings.PUBLIC_ORIGIN
                if origin or settings.DEVELOPMENT:
                    link = origin + path if origin else request.build_absolute_uri(path)
                    send_reset_link(channel, destination, link)
        return render(request, "sms/recovery_sent.html")
    return render(request, "sms/recovery_request.html", {"form": form})


class AccountResetView(PasswordResetConfirmView):
    token_generator = recovery_token
    template_name = "sms/recovery_confirm.html"
    success_url = reverse_lazy("login")

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        return user if user and recovery_eligible(user) else None

    @transaction.atomic
    def form_valid(self, form):
        user = User.objects.select_for_update().get(pk=self.user.pk)
        token = self.request.session.get(INTERNAL_RESET_SESSION_TOKEN)
        if not recovery_eligible(user) or not self.token_generator.check_token(user, token):
            return redirect("request_recovery")
        form.user = user
        response = super().form_valid(form)
        AccountSecurityEvent.objects.create(user=user, action="password_reset")
        return response
