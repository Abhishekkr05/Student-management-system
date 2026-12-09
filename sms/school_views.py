from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .access import active_memberships
from .forms import IdentityCardForm
from .models import AuditEvent, IdentityCard, Membership
from .modules import MODULES


def module_url(slug, key):
    if key == "id-cards":
        return reverse("card_list", args=[slug])
    if key == "accounts":
        return reverse("accounts", args=[slug])
    return reverse("school_module", args=[slug, key])


def school_context(user, slug):
    memberships = list(active_memberships(user).filter(school__slug=slug).select_related("school"))
    if not memberships:
        raise Http404
    school = memberships[0].school
    roles = {membership.role for membership in memberships}
    sections = {}
    permitted = {}
    for key, module in MODULES.items():
        if roles.intersection(module.roles):
            url = module_url(slug, key)
            permitted[key] = module
            sections.setdefault(module.section, []).append((module, url))
    return {
        "school": school, "memberships": memberships,
        "sections": sections, "permitted": permitted,
    }


def module_context(user, slug, key):
    context = school_context(user, slug)
    if key not in context["permitted"]:
        raise Http404
    context["module"] = context["permitted"][key]
    context["module_url"] = module_url(slug, key)
    return context


@never_cache
@login_required
def module_page(request, slug, key):
    # Accounts have their own view because invitations and deactivation are admin-only.
    if key == "accounts":
        return redirect("accounts", slug=slug)
    context = module_context(request.user, slug, key)
    school = context["school"]
    query = request.GET.get("q", "").strip()[:100]
    context["query"] = query

    if key == "id-cards":
        cards = school.identity_cards.all()
        if query:
            cards = cards.filter(Q(holder_name__icontains=query) | Q(identifier__icontains=query))
        context["cards"] = Paginator(cards, 20).get_page(request.GET.get("page"))
        return render(request, "sms/id_cards.html", context)

    if key in {"students", "staff"}:
        accounts = school.memberships.select_related("user").order_by("pk")
        if key == "students":
            accounts = accounts.filter(role=Membership.Role.STUDENT)
        else:
            accounts = accounts.exclude(role__in=[Membership.Role.STUDENT, Membership.Role.GUARDIAN])
        if query:
            accounts = accounts.filter(Q(user__email__icontains=query) | Q(user__phone__icontains=query))
        context["accounts"] = Paginator(accounts, 25).get_page(request.GET.get("page"))
        return render(request, "sms/directory.html", context)

    if key == "reports":
        counts = school.memberships.filter(
            is_active=True, activated_at__isnull=False, user__is_active=True,
        ).values("role").annotate(total=Count("user", distinct=True)).order_by("role")
        context["totals"] = [(Membership.Role(row["role"]).label, row["total"]) for row in counts]
        return render(request, "sms/reports.html", context)

    return render(request, "sms/module.html", context)


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def card_editor(request, slug, card_id=None):
    context = module_context(request.user, slug, "id-cards")
    school = context["school"]
    card = get_object_or_404(school.identity_cards, public_id=card_id) if card_id else None
    form = IdentityCardForm(request.POST if request.method == "POST" else None, instance=card, school=school)
    if request.method == "POST" and form.is_valid():
        try:
            with transaction.atomic():
                saved = form.save()
                AuditEvent.objects.create(
                    school=school, actor=request.user,
                    action="id_card_updated" if card is not None else "id_card_created",
                    target_id=saved.pk,
                )
        except IntegrityError:
            form.add_error("identifier", "This ID card could not be saved. Check that the ID number is unique for this holder type.")
        else:
            return redirect("card_detail", slug=slug, card_id=saved.public_id)
    context.update(form=form, card=card)
    return render(request, "sms/card_editor.html", context)


@never_cache
@login_required
def card_detail(request, slug, card_id):
    context = module_context(request.user, slug, "id-cards")
    context["card"] = get_object_or_404(context["school"].identity_cards, public_id=card_id)
    return render(request, "sms/card_detail.html", context)
