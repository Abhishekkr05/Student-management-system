from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import SetPasswordForm
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from .access import accept_invitation, active_memberships, issue_invitation, token_digest
from .forms import InvitationForm
from .models import AuditEvent, Invitation, Membership, SchoolGroup
from .school_views import school_context, module_context


@never_cache
@login_required
def home(request):
    return render(request, "sms/home.html", {
        "memberships": active_memberships(request.user).select_related("school").order_by("school__name"),
        "groups": SchoolGroup.objects.filter(groupreporter__user=request.user).order_by("name"),
    })


@never_cache
@login_required
def workspace(request, slug):
    return render(request, "sms/workspace.html", school_context(request.user, slug))


@never_cache
@login_required
def accounts(request, slug):
    context = module_context(request.user, slug, "accounts")
    accounts = context["school"].memberships.filter(
        role__in=[value for value, _ in InvitationForm.base_fields["role"].choices],
    ).select_related("user").order_by("pk")
    context.update(
        accounts=Paginator(accounts, 50).get_page(request.GET.get("page")),
        form=InvitationForm(),
    )
    return render(request, "sms/accounts.html", context)


@never_cache
@login_required
@require_POST
def invite(request, slug):
    membership = get_object_or_404(
        active_memberships(request.user).select_related("school"),
        school__slug=slug, role=Membership.Role.ADMIN,
    )
    form = InvitationForm(request.POST)
    if not form.is_valid():
        return render(request, "sms/invite.html", {"school": membership.school, "form": form}, status=400)
    token = issue_invitation(membership.school, **form.cleaned_data, actor=request.user)
    activation_path = reverse("activate", args=[token])
    link = settings.PUBLIC_ORIGIN + activation_path if settings.PUBLIC_ORIGIN else request.build_absolute_uri(activation_path)
    return render(request, "sms/invite.html", {"school": membership.school, "link": link})


@never_cache
@login_required
@require_POST
@transaction.atomic
def deactivate(request, slug, membership_id):
    admin = get_object_or_404(
        active_memberships(request.user),
        school__slug=slug, role=Membership.Role.ADMIN,
    )
    membership = get_object_or_404(
        Membership.objects.exclude(role=Membership.Role.ADMIN),
        school=admin.school, pk=membership_id,
    )
    Invitation.objects.filter(membership=membership, used_at__isnull=True).update(expires_at=timezone.now())
    if Membership.objects.filter(pk=membership.pk, is_active=True).update(is_active=False):
        AuditEvent.objects.create(
            school=admin.school, actor=request.user, action="membership_deactivated",
            target_id=membership.pk,
        )
    return redirect("accounts", slug=slug)


@never_cache
def activate(request, token):
    invitation = get_object_or_404(
        Invitation.objects.select_related("membership__user", "membership__school"),
        token_digest=token_digest(token), used_at__isnull=True, expires_at__gt=timezone.now(),
        membership__school__is_active=True,
        membership__user__is_active=True,
    )
    user = invitation.membership.user
    needs_sign_in = user.has_usable_password() and request.user.pk != user.pk
    form = None
    if not user.has_usable_password() and not request.user.is_authenticated:
        form = SetPasswordForm(user, request.POST if request.method == "POST" else None)

    if request.method == "POST" and not needs_sign_in:
        if request.user.is_authenticated and request.user.pk != user.pk:
            return HttpResponseBadRequest("Sign out of the current account before continuing.")
        if form is None or form.is_valid():
            password = form.cleaned_data["new_password1"] if form else None
            if not accept_invitation(invitation, request.user, password):
                raise Http404
            return redirect("home" if request.user.is_authenticated else "login")

    return render(request, "sms/activate.html", {
        "school": invitation.membership.school,
        "form": form,
        "needs_sign_in": needs_sign_in,
    })


@never_cache
@login_required
def group_report(request, slug):
    group = get_object_or_404(SchoolGroup, slug=slug, groupreporter__user=request.user)
    active_students = Q(
        memberships__role=Membership.Role.STUDENT,
        memberships__is_active=True,
        memberships__activated_at__isnull=False,
        memberships__user__is_active=True,
    )
    schools = group.schools.filter(is_active=True).annotate(
        student_count=Count("memberships", filter=active_students),
    ).order_by("name")
    return render(request, "sms/group.html", {"group": group, "schools": schools})
