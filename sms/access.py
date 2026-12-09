import hashlib
import secrets
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .identity import contact_lookup
from .models import AuditEvent, Invitation, Membership, User, new_username


def token_digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def active_memberships(user):
    return Membership.objects.filter(
        user=user, is_active=True, school__is_active=True, activated_at__isnull=False,
    )


@transaction.atomic
def issue_invitation(school, contact, role, actor=None):
    user, _ = User.objects.get_or_create(
        **contact_lookup(contact),
        defaults={"username": new_username(), "password": "!"},
    )
    membership, _ = Membership.objects.get_or_create(school=school, user=user, role=role)
    token = secrets.token_urlsafe(32)
    now = timezone.now()
    Invitation.objects.filter(membership=membership, used_at__isnull=True).update(expires_at=now)
    Invitation.objects.create(
        membership=membership, token_digest=token_digest(token),
        expires_at=now + timedelta(hours=24),
    )
    AuditEvent.objects.create(
        school=school, actor=actor, action="invitation_issued", target_id=membership.pk,
    )
    return token


@transaction.atomic
def accept_invitation(invitation, current_user, password=None):
    membership = invitation.membership
    user = membership.user
    if not user.is_active or not membership.school.is_active:
        return False
    now = timezone.now()
    claimed = Invitation.objects.filter(
        pk=invitation.pk, used_at__isnull=True, expires_at__gt=now,
        membership__user__is_active=True, membership__school__is_active=True,
    ).update(used_at=now)
    if not claimed:
        return False
    if current_user.pk != user.pk:
        # Keep the claim and password update in one transaction.
        # A simultaneous activation must never overwrite an established password.
        if not password or user.has_usable_password():
            transaction.set_rollback(True)
            return False
        old_password = user.password
        user.set_password(password)
        if not User.objects.filter(pk=user.pk, password=old_password, is_active=True).update(
            password=user.password,
        ):
            transaction.set_rollback(True)
            return False
    Membership.objects.filter(pk=membership.pk).update(is_active=True, activated_at=now)
    AuditEvent.objects.create(
        school=membership.school, actor=user, action="invitation_accepted", target_id=membership.pk,
    )
    return True
