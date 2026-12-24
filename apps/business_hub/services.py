from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from apps.catalog.models import Product, ProductVariant
from .costing import PARAMETERS, snapshot_inputs, validate_profile
from .models import CostProfile, CostRevision


@transaction.atomic
def save_cost_profile(*, product_id, variant_id, values, expected_revision, actor):
    """Lock the catalog parent to serialize creation/update for the scope."""
    if not actor.is_authenticated or not actor.is_active or not actor.is_staff or not actor.has_perm("business_hub.view_costprofile"):
        raise PermissionDenied
    Product.objects.select_for_update().get(pk=product_id)
    if variant_id is not None:
        ProductVariant.objects.select_for_update().get(pk=variant_id, product_id=product_id)
        scope = {"variant_id": variant_id, "product_id": None}
    else:
        scope = {"product_id": product_id, "variant_id": None}

    profile = CostProfile.objects.select_for_update().filter(**scope).first()
    permission = "business_hub.change_costprofile" if profile else "business_hub.add_costprofile"
    if not actor.has_perm(permission):
        raise PermissionDenied
    existing_revision = profile.revision if profile else 0
    if expected_revision != existing_revision:
        raise ValidationError("The profile changed in another tab. Reload before saving.")
    if profile is None:
        profile = CostProfile(**scope)
    if values.get("reviewed") is not True:
        raise ValidationError("Review and confirm all applicable expenses first.")
    try:
        cleaned = validate_profile(values)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    for key in PARAMETERS:
        setattr(profile, key, cleaned[key])
    profile.notes = values.get("notes", "")
    profile.revision = existing_revision + 1
    profile.full_clean()
    profile.save()
    CostRevision.objects.create(
        profile=profile, revision=profile.revision,
        snapshot={"inputs": snapshot_inputs(profile.inputs()), "notes": profile.notes},
        actor=actor,
    )
    return profile
