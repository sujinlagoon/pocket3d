from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponseBadRequest, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe, require_http_methods

from apps.catalog.models import Product, ProductVariant, PrintSpecification
from apps.dashboard.decorators import studio_required
from .costing import estimate_cost
from .forms import CostProfileForm, SimulationForm, FIELD_GROUPS, SimpleCostForm
from .models import CostProfile
from .services import save_cost_profile


@never_cache
@studio_required
@permission_required("business_hub.view_costprofile", raise_exception=True)
@require_safe
def costing_list(request):
    search = request.GET.get("search", "").strip()[:200]
    products = Product.objects.select_related("category", "business_cost_profile").order_by("name", "pk")
    if search:
        products = products.filter(Q(name__icontains=search) | Q(sku__icontains=search))
    page = Paginator(products, 20).get_page(request.GET.get("page"))
    return render(request, "dashboard/business/costing_list.html", {
        "page_title": "Product Costing", "page_obj": page, "search": search,
    })


@never_cache
@studio_required
@permission_required("business_hub.view_costprofile", raise_exception=True)
@require_http_methods(["GET", "POST"])
def costing_detail(request, product_pk, variant_pk=None):
    product = get_object_or_404(Product, pk=product_pk)
    variant = get_object_or_404(ProductVariant, pk=variant_pk, product=product) if variant_pk is not None else None
    scope = {"variant": variant, "product": None} if variant else {"variant": None, "product": product}
    profile = CostProfile.objects.filter(**scope).first()
    can_edit = request.user.has_perm("business_hub.change_costprofile" if profile else "business_hub.add_costprofile")
    hints = {}
    if not profile and not variant:
        spec = PrintSpecification.objects.filter(product=product).first()
        if spec:
            hints = {"material_grams": spec.filament_weight_grams, "print_minutes": spec.print_duration_minutes}
    form = CostProfileForm(profile=profile, hints=hints)
    simple_form = SimpleCostForm(profile=profile)
    simulation = SimulationForm()
    result = None
    if profile:
        result = estimate_cost(profile.inputs(), 1)
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save_simple":
            if not can_edit:
                raise PermissionDenied
            simple_form = SimpleCostForm(request.POST, profile=profile)
            if simple_form.is_valid():
                data = simple_form.cleaned_data
                try:
                    save_cost_profile(product_id=product.pk, variant_id=variant.pk if variant else None,
                        values=data["values"] | {"reviewed": data["reviewed"], "notes": profile.notes if profile else ""},
                        expected_revision=data["expected_revision"], actor=request.user)
                except ValidationError as exc:
                    simple_form.add_error(None, "; ".join(exc.messages))
                except (Product.DoesNotExist, ProductVariant.DoesNotExist):
                    raise Http404("Catalog item no longer exists.")
                else:
                    messages.success(request, "Private cost saved.")
                    if variant:
                        return redirect("dashboard:business_cost_variant", product_pk=product.pk, variant_pk=variant.pk)
                    return redirect("dashboard:business_cost_detail", product_pk=product.pk)
        elif action == "save":
            if not can_edit:
                raise PermissionDenied
            form = CostProfileForm(request.POST, profile=profile, hints=hints)
            if form.is_valid():
                try:
                    save_cost_profile(product_id=product.pk, variant_id=variant.pk if variant else None,
                                      values=form.cleaned_data, expected_revision=form.cleaned_data["expected_revision"],
                                      actor=request.user)
                except ValidationError as exc:
                    form.add_error(None, "; ".join(exc.messages))
                except (Product.DoesNotExist, ProductVariant.DoesNotExist):
                    raise Http404("Catalog item no longer exists.")
                else:
                    messages.success(request, "Private cost profile saved.")
                    if variant:
                        return redirect("dashboard:business_cost_variant", product_pk=product.pk, variant_pk=variant.pk)
                    return redirect("dashboard:business_cost_detail", product_pk=product.pk)
        elif action == "calculate":
            if profile is None:
                return HttpResponseBadRequest("Save and review a cost profile first.")
            simulation = SimulationForm(request.POST)
            result = None
            if simulation.is_valid():
                try:
                    result = estimate_cost(profile.inputs(), **simulation.cleaned_data)
                except ValueError as exc:
                    simulation.add_error(None, str(exc))
        else:
            return HttpResponseBadRequest("Unknown action.")
    groups = [(label, [form[name] for name in fields]) for label, fields in FIELD_GROUPS]
    revisions = []
    if profile:
        for revision in profile.revisions.select_related("actor")[:10]:
            try:
                floor = estimate_cost(revision.snapshot["inputs"], 1).minimum_unit_price
            except (ValueError, KeyError, TypeError):
                floor = None
            revisions.append((revision, floor))
    variants = product.variants.select_related("business_cost_profile").order_by("pk") if not variant else []
    return render(request, "dashboard/business/costing_detail.html", {
        "page_title": "Product Costing", "product": product, "variant": variant,
        "profile": profile, "form": form, "simple_form": simple_form, "groups": groups, "can_edit": can_edit,
        "hints": bool(hints), "simulation": simulation, "result": result,
        "revisions": revisions, "variants": variants,
    })
