from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import permission_required
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from apps.accounts.constants import UserRole
from apps.accounts.models import AccountAuditLog
from apps.accounts.studio_forms import (
    StaffAccountCreateForm,
    StaffAccountEditForm,
    StaffGroupForm,
)
from apps.accounts.studio_selectors import (
    get_account_audit_logs,
    get_customer_base_queryset,
    get_customer_segmentation_summary,
    get_customer_segments_for_row,
    get_high_value_threshold,
    get_inactive_cutoff,
    get_studio_customers,
    get_studio_staff,
)
from apps.accounts.studio_services import (
    create_staff_account,
    resolve_staff_setup_user,
    save_permission_group,
    send_staff_setup_email,
    set_customer_active_status,
    toggle_staff_active_status,
    update_staff_account,
    validate_actor_permission_authority,
)
from apps.addresses.selectors import get_customer_addresses
from apps.orders.models import Order

from ..decorators import studio_required

User = get_user_model()


@never_cache
@studio_required
@permission_required("accounts.view_customer_account", raise_exception=True)
@require_safe
def customer_list(request):
    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    verified = request.GET.get("verified", "")
    segment = request.GET.get("segment", "")
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")

    customers = get_studio_customers(
        search=search,
        status=status,
        verified=verified,
        segment=segment,
        date_from=date_from,
        date_to=date_to,
    )
    page_obj = Paginator(customers, 15).get_page(request.GET.get("page"))
    threshold = get_high_value_threshold()
    cutoff = get_inactive_cutoff()
    for c in page_obj:
        c.segment_labels = get_customer_segments_for_row(
            c, threshold=threshold, cutoff=cutoff
        )

    return render(
        request,
        "dashboard/accounts/customer_list.html",
        {
            "page_title": "Customers",
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "verified": verified,
            "segment": segment,
            "date_from": date_from,
            "date_to": date_to,
            "summary": get_customer_segmentation_summary(),
        },
    )


@never_cache
@studio_required
@permission_required("accounts.view_customer_account", raise_exception=True)
@require_safe
def customer_detail(request, pk):
    customer = get_object_or_404(get_customer_base_queryset(), pk=pk)
    segments = get_customer_segments_for_row(customer)
    can_view_orders = request.user.has_perm("orders.view_order")
    can_view_addresses = request.user.has_perm("addresses.view_customeraddress")
    can_manage = request.user.has_perm("accounts.manage_customer_account")

    orders = (
        Order.objects.filter(user=customer).order_by("-created_at", "-pk")[:20]
        if can_view_orders
        else []
    )
    addresses = (
        list(get_customer_addresses(customer))
        if can_view_addresses
        else []
    )
    audits = get_account_audit_logs(target_user=customer, limit=20)

    return render(
        request,
        "dashboard/accounts/customer_detail.html",
        {
            "page_title": customer.get_full_name() or customer.email,
            "customer": customer,
            "segments": segments,
            "orders": orders,
            "addresses": addresses,
            "audits": audits,
            "can_view_orders": can_view_orders,
            "can_view_addresses": can_view_addresses,
            "can_manage": can_manage,
        },
    )


@never_cache
@studio_required
@permission_required("accounts.manage_customer_account", raise_exception=True)
@require_POST
def customer_toggle(request, pk):
    action = request.POST.get("action")
    if action not in ("activate", "deactivate"):
        messages.error(request, "Invalid action.")
        return redirect("dashboard:customer_detail", pk=pk)
    try:
        customer = set_customer_active_status(
            actor=request.user,
            customer_id=pk,
            is_active=(action == "activate"),
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("dashboard:customer_list")
    messages.success(
        request,
        f"Customer {customer.email} {'activated' if customer.is_active else 'deactivated'}.",
    )
    return redirect("dashboard:customer_detail", pk=customer.pk)


@never_cache
@studio_required
@permission_required("accounts.view_staff_account", raise_exception=True)
@require_safe
def staff_list(request):
    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    role = request.GET.get("role", "")
    staff_qs = get_studio_staff(search=search, status=status, role=role)
    page_obj = Paginator(staff_qs, 15).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/accounts/staff_list.html",
        {
            "page_title": "Staff & Roles",
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "role": role,
            "can_manage": request.user.has_perm("accounts.manage_staff_account"),
            "can_view_groups": request.user.has_perm("auth.view_group"),
        },
    )


@never_cache
@studio_required
@permission_required("accounts.manage_staff_account", raise_exception=True)
@require_http_methods(["GET", "POST"])
def staff_create(request):
    form = StaffAccountCreateForm(
        request.POST if request.method == "POST" else None,
        actor=request.user,
    )
    if request.method == "POST" and form.is_valid():
        try:
            user = create_staff_account(
                actor=request.user,
                email=form.cleaned_data["email"],
                first_name=form.cleaned_data["first_name"],
                last_name=form.cleaned_data["last_name"],
                phone_number=form.cleaned_data["phone_number"],
                role=form.cleaned_data["role"],
                is_active=form.cleaned_data["is_active"],
                is_superuser=form.cleaned_data["is_superuser"],
                groups=form.cleaned_data["groups"],
                permissions=form.cleaned_data["user_permissions"],
                send_invite=form.cleaned_data["send_invite"],
                request=request,
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(
                request,
                f"Staff account {user.email} created.",
            )
            return redirect("dashboard:staff_detail", pk=user.pk)

    return render(
        request,
        "dashboard/accounts/staff_form.html",
        {
            "page_title": "Add Staff Member",
            "form": form,
            "staff_user": None,
        },
    )


@never_cache
@studio_required
@permission_required("accounts.view_staff_account", raise_exception=True)
@require_safe
def staff_detail(request, pk):
    staff_user = get_object_or_404(
        User.objects.filter(
            Q(is_staff=True)
            | Q(is_superuser=True)
            | Q(role__in=[UserRole.STAFF, UserRole.ADMIN])
        ).prefetch_related("groups", "user_permissions__content_type"),
        pk=pk,
    )
    audits = get_account_audit_logs(target_user=staff_user, limit=30)
    can_manage = request.user.has_perm("accounts.manage_staff_account") and (
        request.user.is_superuser
        or not (staff_user.is_superuser or staff_user.role == UserRole.ADMIN)
    )
    return render(
        request,
        "dashboard/accounts/staff_detail.html",
        {
            "page_title": staff_user.get_full_name() or staff_user.email,
            "staff_user": staff_user,
            "audits": audits,
            "can_manage": can_manage,
        },
    )


@never_cache
@studio_required
@permission_required("accounts.manage_staff_account", raise_exception=True)
@require_http_methods(["GET", "POST"])
def staff_update(request, pk):
    staff_user = get_object_or_404(
        User.objects.filter(
            Q(is_staff=True)
            | Q(is_superuser=True)
            | Q(role__in=[UserRole.STAFF, UserRole.ADMIN])
        ),
        pk=pk,
    )
    if not request.user.is_superuser and (
        staff_user.is_superuser or staff_user.role == UserRole.ADMIN
    ):
        raise PermissionDenied("Only superusers can modify administrator accounts.")

    if request.method == "POST":
        form = StaffAccountEditForm(request.POST, actor=request.user)
        if form.is_valid():
            try:
                update_staff_account(
                    actor=request.user,
                    staff_id=staff_user.pk,
                    first_name=form.cleaned_data["first_name"],
                    last_name=form.cleaned_data["last_name"],
                    phone_number=form.cleaned_data["phone_number"],
                    role=form.cleaned_data["role"],
                    is_active=form.cleaned_data["is_active"],
                    is_superuser=form.cleaned_data["is_superuser"],
                    groups=form.cleaned_data["groups"],
                    permissions=form.cleaned_data["user_permissions"],
                )
            except ValidationError as exc:
                form.add_error(None, exc)
            else:
                messages.success(request, f"Staff account {staff_user.email} updated.")
                return redirect("dashboard:staff_detail", pk=staff_user.pk)
    else:
        form = StaffAccountEditForm(
            actor=request.user,
            initial={
                "first_name": staff_user.first_name,
                "last_name": staff_user.last_name,
                "phone_number": staff_user.phone_number,
                "role": staff_user.role,
                "is_superuser": staff_user.is_superuser,
                "is_active": staff_user.is_active,
                "groups": staff_user.groups.all(),
                "user_permissions": staff_user.user_permissions.all(),
            },
        )

    return render(
        request,
        "dashboard/accounts/staff_form.html",
        {
            "page_title": f"Edit {staff_user.email}",
            "form": form,
            "staff_user": staff_user,
        },
    )


@never_cache
@studio_required
@permission_required("accounts.manage_staff_account", raise_exception=True)
@require_POST
def staff_toggle(request, pk):
    action = request.POST.get("action")
    if action not in ("activate", "deactivate"):
        messages.error(request, "Invalid action.")
        return redirect("dashboard:staff_detail", pk=pk)
    try:
        staff_user = toggle_staff_active_status(
            actor=request.user,
            staff_id=pk,
            is_active=(action == "activate"),
        )
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return redirect("dashboard:staff_detail", pk=pk)
    messages.success(
        request,
        f"Staff account {staff_user.email} {'activated' if staff_user.is_active else 'deactivated'}.",
    )
    return redirect("dashboard:staff_detail", pk=staff_user.pk)


@never_cache
@studio_required
@permission_required("accounts.manage_staff_account", raise_exception=True)
@require_POST
def staff_resend_setup(request, pk):
    staff_user = get_object_or_404(
        User.objects.filter(
            Q(is_staff=True)
            | Q(is_superuser=True)
            | Q(role__in=[UserRole.STAFF, UserRole.ADMIN])
        ),
        pk=pk,
    )
    if not request.user.is_superuser and (
        staff_user.is_superuser or staff_user.role == UserRole.ADMIN
    ):
        raise PermissionDenied("Only superusers can manage administrator invitations.")
    if not staff_user.is_active:
        messages.error(request, "Activate this staff account before sending a setup link.")
        return redirect("dashboard:staff_detail", pk=staff_user.pk)

    send_staff_setup_email(staff_user, request=request)
    AccountAuditLog.objects.create(
        actor=request.user,
        target_user=staff_user,
        action="staff_invite",
        summary=f"Sent password setup invitation to {staff_user.email}",
    )
    messages.success(request, f"Password setup invitation sent to {staff_user.email}.")
    return redirect("dashboard:staff_detail", pk=staff_user.pk)


@never_cache
@require_http_methods(["GET", "POST"])
def staff_setup_password(request, uidb64, token):
    user = resolve_staff_setup_user(uidb64, token)
    if user is None:
        return render(
            request,
            "dashboard/accounts/staff_setup_password.html",
            {"validlink": False, "form": None},
        )
    form = SetPasswordForm(user, request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Your studio password is set. You can now sign in.")
        return redirect("dashboard:login")
    return render(
        request,
        "dashboard/accounts/staff_setup_password.html",
        {"validlink": True, "form": form, "staff_user": user},
    )


@never_cache
@studio_required
@permission_required("auth.view_group", raise_exception=True)
@require_safe
def group_list(request):
    groups = Group.objects.prefetch_related("permissions__content_type").order_by("name")
    return render(
        request,
        "dashboard/accounts/group_list.html",
        {
            "page_title": "Permission Groups",
            "groups": groups,
            "can_add": request.user.has_perm("auth.add_group"),
            "can_change": request.user.has_perm("auth.change_group"),
        },
    )


@never_cache
@studio_required
@permission_required("auth.add_group", raise_exception=True)
@require_http_methods(["GET", "POST"])
def group_create(request):
    form = StaffGroupForm(
        request.POST if request.method == "POST" else None,
        actor=request.user,
    )
    if request.method == "POST" and form.is_valid():
        save_permission_group(actor=request.user, form=form)
        messages.success(request, "Permission group created.")
        return redirect("dashboard:group_list")
    return render(
        request,
        "dashboard/accounts/group_form.html",
        {"page_title": "Create Permission Group", "form": form, "group": None},
    )


@never_cache
@studio_required
@permission_required("auth.change_group", raise_exception=True)
@require_http_methods(["GET", "POST"])
def group_update(request, pk):
    group = get_object_or_404(Group.objects.prefetch_related("permissions__content_type"), pk=pk)
    validate_actor_permission_authority(
        request.user,
        groups=[group],
    )
    form = StaffGroupForm(
        request.POST if request.method == "POST" else None,
        instance=group,
        actor=request.user,
    )
    if request.method == "POST" and form.is_valid():
        save_permission_group(actor=request.user, form=form)
        messages.success(request, "Permission group updated.")
        return redirect("dashboard:group_list")
    return render(
        request,
        "dashboard/accounts/group_form.html",
        {"page_title": f"Edit Group: {group.name}", "form": form, "group": group},
    )


@never_cache
@studio_required
@require_safe
def account_audit_list(request):
    can_staff = request.user.has_perm("accounts.view_staff_account")
    can_customer = request.user.has_perm("accounts.view_customer_account")
    if not (can_staff or can_customer):
        raise PermissionDenied
    qs = AccountAuditLog.objects.select_related("actor", "target_user", "target_group")
    if not can_staff:
        qs = qs.filter(action__startswith="customer_")
    page_obj = Paginator(qs, 25).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/accounts/audit_list.html",
        {"page_title": "Account & Permission Audit", "page_obj": page_obj},
    )
