from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.notifications.services import send_security_email

from .constants import UserRole
from .models import AccountAuditLog

User = get_user_model()


def _user_snapshot(user):
    return {
        "role": user.role,
        "is_active": user.is_active,
        "is_staff": user.is_staff,
        "is_superuser": user.is_superuser,
        "groups": sorted(user.groups.values_list("name", flat=True)),
        "permissions": sorted(
            f"{p.content_type.app_label}.{p.codename}"
            for p in user.user_permissions.select_related("content_type")
        ),
    }


def _group_snapshot(group):
    return {
        "name": group.name,
        "permissions": sorted(
            f"{p.content_type.app_label}.{p.codename}"
            for p in group.permissions.select_related("content_type")
        ),
    }


def _perm_str(perm):
    return f"{perm.content_type.app_label}.{perm.codename}"


def validate_actor_permission_authority(
    actor,
    *,
    role=UserRole.STAFF,
    is_superuser=False,
    groups=None,
    permissions=None,
):
    if not actor.is_authenticated or not actor.is_active or not actor.is_staff:
        raise PermissionDenied("Studio staff access required.")

    if actor.is_superuser:
        return

    if is_superuser or role == UserRole.ADMIN:
        raise PermissionDenied(
            "Only superusers can grant administrator or superuser privileges."
        )

    for perm in permissions or ():
        if not actor.has_perm(_perm_str(perm)):
            raise PermissionDenied(
                f"You do not have authority to grant permission '{_perm_str(perm)}'."
            )

    for group in groups or ():
        for perm in group.permissions.select_related("content_type"):
            if not actor.has_perm(_perm_str(perm)):
                raise PermissionDenied(
                    f"You do not have authority to assign group '{group.name}'."
                )


def _assert_not_last_active_superuser(target, new_active, new_superuser, new_role):
    if not (target.is_superuser and target.is_active):
        return
    if new_active and new_superuser and new_role == UserRole.ADMIN:
        return
    other_exists = (
        User.objects.select_for_update()
        .filter(is_active=True, is_superuser=True)
        .exclude(pk=target.pk)
        .exists()
    )
    if not other_exists:
        raise ValidationError(
            "Cannot deactivate or remove superuser access from the last active superuser."
        )


@transaction.atomic
def set_customer_active_status(*, actor, customer_id, is_active):
    if not actor.has_perm("accounts.manage_customer_account"):
        raise PermissionDenied("Permission required to manage customer accounts.")

    customer = (
        User.objects.select_for_update()
        .filter(
            pk=customer_id,
            role=UserRole.CUSTOMER,
            is_staff=False,
            is_superuser=False,
        )
        .first()
    )
    if customer is None:
        raise ValidationError("Customer account not found.")

    desired = bool(is_active)
    if customer.is_active == desired:
        return customer

    before = _user_snapshot(customer)
    customer.is_active = desired
    customer.save(update_fields=["is_active", "updated_at"])
    after = _user_snapshot(customer)

    AccountAuditLog.objects.create(
        actor=actor,
        target_user=customer,
        action="customer_activate" if desired else "customer_deactivate",
        summary=f"{'Activated' if desired else 'Deactivated'} customer {customer.email}",
        before_state=before,
        after_state=after,
    )
    return customer


def send_staff_setup_email(user, request=None):
    if not (
        user.is_active
        and user.is_staff
        and user.role in (UserRole.STAFF, UserRole.ADMIN)
    ):
        return None
    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    path = reverse(
        "dashboard:staff_setup_password",
        kwargs={"uidb64": uidb64, "token": token},
    )
    setup_url = request.build_absolute_uri(path) if request is not None else path
    return send_security_email(
        user=user,
        recipient_email=user.email,
        event_type="staff.password_setup",
        subject="Set up your Pocket3D Studio password",
        template_name="staff_setup",
        context={
            "first_name": user.first_name or "Team member",
            "role_label": user.get_role_display(),
            "setup_url": setup_url,
        },
    )


def resolve_staff_setup_user(uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.filter(pk=uid).first()
    except (TypeError, ValueError, OverflowError):
        return None
    if user is None or not user.is_active or not user.is_staff:
        return None
    if user.role not in (UserRole.STAFF, UserRole.ADMIN):
        return None
    if not default_token_generator.check_token(user, token):
        return None
    return user


@transaction.atomic
def create_staff_account(
    *,
    actor,
    email,
    first_name,
    last_name="",
    phone_number="",
    role=UserRole.STAFF,
    is_active=True,
    is_superuser=False,
    groups=None,
    permissions=None,
    send_invite=True,
    request=None,
):
    if not actor.has_perm("accounts.manage_staff_account"):
        raise PermissionDenied("Permission required to manage staff accounts.")

    if role not in (UserRole.STAFF, UserRole.ADMIN):
        raise ValidationError("Select a valid staff or administrator role.")

    groups = list(groups or [])
    permissions = list(permissions or [])
    effective_superuser = bool(is_superuser and role == UserRole.ADMIN)

    validate_actor_permission_authority(
        actor,
        role=role,
        is_superuser=effective_superuser,
        groups=groups,
        permissions=permissions,
    )

    normalized_email = (email or "").strip().lower()
    if User.objects.filter(email__iexact=normalized_email).exists():
        raise ValidationError({"email": "An account with this email already exists."})

    user = User(
        email=normalized_email,
        first_name=(first_name or "").strip(),
        last_name=(last_name or "").strip(),
        phone_number=(phone_number or "").strip(),
        role=role,
        is_staff=True,
        is_active=bool(is_active),
        is_superuser=effective_superuser,
    )
    user.set_unusable_password()
    user.full_clean()
    user.save()

    if groups:
        user.groups.set(groups)
    if permissions:
        user.user_permissions.set(permissions)

    AccountAuditLog.objects.create(
        actor=actor,
        target_user=user,
        action="staff_create",
        summary=f"Created {user.role} account {user.email}",
        before_state={},
        after_state=_user_snapshot(user),
    )

    if send_invite and user.is_active:
        send_staff_setup_email(user, request=request)

    return user


@transaction.atomic
def update_staff_account(
    *,
    actor,
    staff_id,
    first_name,
    last_name="",
    phone_number="",
    role=UserRole.STAFF,
    is_active=True,
    is_superuser=False,
    groups=None,
    permissions=None,
):
    if not actor.has_perm("accounts.manage_staff_account"):
        raise PermissionDenied("Permission required to manage staff accounts.")

    if role not in (UserRole.STAFF, UserRole.ADMIN):
        raise ValidationError("Select a valid staff or administrator role.")

    # Lock target and active superusers in deterministic pk order
    locked = {
        u.pk: u
        for u in User.objects.select_for_update()
        .filter(Q(pk=staff_id) | Q(is_active=True, is_superuser=True))
        .order_by("pk")
    }
    target = locked.get(staff_id)
    if target is None or (target.role == UserRole.CUSTOMER and not target.is_staff):
        raise ValidationError("Staff account not found.")

    if not actor.is_superuser and (target.is_superuser or target.role == UserRole.ADMIN):
        raise PermissionDenied("Only superusers can modify administrator accounts.")

    groups = list(groups or [])
    permissions = list(permissions or [])
    effective_superuser = bool(is_superuser and role == UserRole.ADMIN)

    if target.pk == actor.pk:
        if not is_active:
            raise ValidationError("You cannot deactivate your own account.")
        if target.is_superuser and not effective_superuser:
            raise ValidationError("You cannot remove your own superuser privilege.")
        if target.role == UserRole.ADMIN and role != UserRole.ADMIN:
            raise ValidationError("You cannot downgrade your own administrator role.")

    validate_actor_permission_authority(
        actor,
        role=role,
        is_superuser=effective_superuser,
        groups=groups,
        permissions=permissions,
    )
    _assert_not_last_active_superuser(target, bool(is_active), effective_superuser, role)

    before = _user_snapshot(target)
    target.first_name = (first_name or "").strip()
    target.last_name = (last_name or "").strip()
    target.phone_number = (phone_number or "").strip()
    target.role = role
    target.is_staff = True
    target.is_active = bool(is_active)
    target.is_superuser = effective_superuser
    target.full_clean()
    target.save(
        update_fields=[
            "first_name",
            "last_name",
            "phone_number",
            "role",
            "is_staff",
            "is_active",
            "is_superuser",
            "updated_at",
        ]
    )
    target.groups.set(groups)
    target.user_permissions.set(permissions)

    AccountAuditLog.objects.create(
        actor=actor,
        target_user=target,
        action="staff_update",
        summary=f"Updated {target.role} account {target.email}",
        before_state=before,
        after_state=_user_snapshot(target),
    )
    return target


@transaction.atomic
def toggle_staff_active_status(*, actor, staff_id, is_active):
    if not actor.has_perm("accounts.manage_staff_account"):
        raise PermissionDenied("Permission required to manage staff accounts.")

    locked = {
        u.pk: u
        for u in User.objects.select_for_update()
        .filter(Q(pk=staff_id) | Q(is_active=True, is_superuser=True))
        .order_by("pk")
    }
    target = locked.get(staff_id)
    if target is None or (target.role == UserRole.CUSTOMER and not target.is_staff):
        raise ValidationError("Staff account not found.")

    if not actor.is_superuser and (target.is_superuser or target.role == UserRole.ADMIN):
        raise PermissionDenied("Only superusers can modify administrator accounts.")

    desired = bool(is_active)
    if target.pk == actor.pk and not desired:
        raise ValidationError("You cannot deactivate your own account.")

    _assert_not_last_active_superuser(target, desired, target.is_superuser, target.role)

    if target.is_active == desired:
        return target

    before = _user_snapshot(target)
    target.is_active = desired
    target.save(update_fields=["is_active", "updated_at"])

    AccountAuditLog.objects.create(
        actor=actor,
        target_user=target,
        action="staff_activate" if desired else "staff_deactivate",
        summary=f"{'Activated' if desired else 'Deactivated'} staff {target.email}",
        before_state=before,
        after_state=_user_snapshot(target),
    )
    return target


@transaction.atomic
def save_permission_group(*, actor, form):
    is_new = not form.instance.pk
    before = _group_snapshot(form.instance) if not is_new else {}
    permissions = list(form.cleaned_data.get("permissions") or [])

    if not actor.is_superuser:
        for perm in permissions:
            if not actor.has_perm(_perm_str(perm)):
                raise PermissionDenied(
                    f"You do not have authority to grant permission '{_perm_str(perm)}'."
                )

    group = form.save()
    AccountAuditLog.objects.create(
        actor=actor,
        target_group=group,
        action="group_create" if is_new else "group_update",
        summary=f"{'Created' if is_new else 'Updated'} permission group '{group.name}'",
        before_state=before,
        after_state=_group_snapshot(group),
    )
    return group
