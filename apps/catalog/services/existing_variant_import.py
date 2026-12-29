"""Add-only bulk import. Never updates/deletes products, variants, stock or orders."""
from collections import defaultdict
import hashlib
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.cart.models import CartItem
from apps.catalog.constants import FulfillmentType, ProductStatus
from apps.catalog.models import Product, ProductVariant, PrintSpecification
from apps.orders.constants import OrderStatus
from apps.orders.models import OrderItem
from .existing_variant_csv import MATERIALS, VariantImportError, fail, read_rows, variant_sku


def digest(value):
    return hashlib.sha256(json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True,
                                     ensure_ascii=False).encode("utf-8")).hexdigest()


def combination(color, size, material):
    return (color.strip().casefold(), size.strip().casefold(), material.casefold())


def details(variant):
    return (variant.color_hex.upper(), variant.price_override, variant.stock_quantity, variant.is_active)


def build_plan(raw, fallback="", *, lock=False):
    """Validate and return row preview and unsaved ProductVariant objects."""
    rows = read_rows(raw)
    if fallback and fallback not in MATERIALS:
        raise VariantImportError("Choose a valid fallback material.")
    products_qs = Product.objects.filter(slug__in={r["product_slug"] for r in rows}).order_by("pk")
    products = {p.slug: p for p in (products_qs.select_for_update() if lock else products_qs)}
    ids = [p.pk for p in products.values()]
    variant_qs = ProductVariant.objects.filter(product_id__in=ids).order_by("pk")
    spec_qs = PrintSpecification.objects.filter(product_id__in=ids).order_by("pk")
    variants = defaultdict(list)
    for variant in (variant_qs.select_for_update() if lock else variant_qs):
        variants[variant.product_id].append(variant)
    specs = {s.product_id: s.material for s in (spec_qs.select_for_update() if lock else spec_qs)}
    existing_keys = {
        p.pk: {combination(v.color, v.size, v.material): v for v in variants[p.pk]}
        for p in products.values()
    }
    first_ids = {p.pk for p in products.values() if not variants[p.pk]}
    # We refuse conversion if any current base cart or unpaid base order would be affected.
    blocked_cart_ids = set(CartItem.objects.filter(product_id__in=first_ids, variant__isnull=True)
                           .values_list("product_id", flat=True))
    blocked_order_ids = set(OrderItem.objects.filter(product_id__in=first_ids, variant__isnull=True,
                                                     order__status=OrderStatus.PENDING_PAYMENT)
                            .values_list("product_id", flat=True))
    pending, previews = [], []
    seen_combos, seen_skus = set(), set()
    first_active = set()
    for row in rows:
        line = row["line"]
        product = products.get(row["product_slug"])
        if product is None or product.name != row["product_name"]:
            fail(line, "Exact product slug/name not found or renamed. Download a fresh catalog reference.")
        if row.get("product_sku") and product.sku != row["product_sku"]:
            fail(line, "Product SKU does not match the catalog reference.")
        if product.status == ProductStatus.ARCHIVED:
            fail(line, f"{product.name} is archived.")
        if product.pk in first_ids:
            if product.fulfillment_type != FulfillmentType.MADE_TO_ORDER or product.stock_quantity != 0:
                fail(line, f"{product.name}: first-variant conversion is limited to made-to-order products with zero base stock. Manage stocked products manually.")
            if product.pk in blocked_cart_ids or product.pk in blocked_order_ids:
                fail(line, f"{product.name}: an existing cart or pending payment uses the base product. No data was changed. Retry after it clears.")
        material = row["material"]
        source = "CSV"
        if material == "auto":
            known = {v.material for v in variants[product.pk]}
            if product.pk in specs:
                known.add(specs[product.pk])
            if len(known) == 1 and next(iter(known)) in MATERIALS:
                material, source = next(iter(known)), "Existing catalog"
            elif not known and fallback:
                material, source = fallback, "Selected fallback"
            else:
                fail(line, f"{product.name}: material is missing or ambiguous. Choose a fallback if missing, or enter the verified material in the CSV.")
        if product.fulfillment_type == FulfillmentType.MADE_TO_ORDER and row["stock_quantity"] != 0:
            fail(line, "Made-to-order variants must have zero stock quantity.")
        combo = combination(row["color"], row["size"], material)
        key = (product.pk, *combo)
        if key in seen_combos:
            fail(line, "Duplicate color/size/material combination in this file.")
        seen_combos.add(key)
        generated = variant_sku(product.sku, row["option_code"])
        sku_key = generated.casefold()
        if sku_key in seen_skus:
            fail(line, "Generated variant SKU collides with another row.")
        seen_skus.add(sku_key)
        # The database may contain legacy casing differences (e.g. SQLite).
        matches = [v for v in variants[product.pk] if combination(v.color, v.size, v.material) == combo]
        if len(matches) > 1:
            fail(line, "Multiple matching existing variants. Resolve them manually before importing.")
        existing = existing_keys[product.pk].get(combo)
        obj = ProductVariant(product=product, sku=generated, color=row["color"],
                             color_hex=row["color_hex"], size=row["size"], material=material,
                             price_override=row["price_override"], stock_quantity=row["stock_quantity"],
                             is_active=row["is_active"])
        # If the generated SKU already belongs elsewhere, block rather than silently skip.
        sku_owner = ProductVariant.objects.filter(sku__iexact=generated).first()
        if existing:
            if sku_owner and sku_owner.pk != existing.pk:
                fail(line, "Generated SKU already belongs to a different variant.")
            if details(existing) != details(obj):
                fail(line, f"{product.name}: existing option {existing.sku} has different price, color hex, stock or status. Edit it manually if intended.")
            status = "Already exists"
            obj = existing
        else:
            if sku_owner:
                fail(line, f"Generated SKU {generated} already exists.")
            try:
                obj.full_clean()
            except ValidationError as error:
                fail(line, " ".join(error.messages))
            pending.append(obj)
            status = "Add"
        if obj.is_active:
            first_active.add(product.pk)
        previews.append({
            "line": line, "product": product.name, "product_sku": product.sku,
            "slug": product.slug, "variant_sku": obj.sku, "color": obj.color,
            "color_hex": obj.color_hex, "size": obj.size, "material": obj.material,
            "material_source": source, "price": str(obj.effective_price),
            "price_override": obj.price_override is not None, "stock": obj.stock_quantity,
            "active": obj.is_active, "action": status, "first_variant": product.pk in first_ids,
            "fulfillment": product.fulfillment_type,
        })
    if first_ids - first_active:
        names = ", ".join(p.name for p in products.values() if p.pk in first_ids - first_active)
        raise VariantImportError(f"At least one active variant is required for each new variant product: {names}.")
    snapshot = [{
        "pk": p.pk, "sku": p.sku, "slug": p.slug, "name": p.name,
        "updated_at": p.updated_at, "status": p.status, "stock": p.stock_quantity,
        "fulfillment": p.fulfillment_type, "price": p.price, "offer_price": p.offer_price,
        "offer_starts": p.offer_starts_at, "offer_ends": p.offer_ends_at,
        "material": specs.get(p.pk),
        "variants": [(v.pk, v.sku, v.color, v.size, v.material, *details(v), v.updated_at)
                     for v in variants[p.pk]],
    } for p in products.values()]
    return {
        "rows": previews, "new_count": len(pending), "skip_count": len(previews) - len(pending),
        "product_count": len(products), "first_count": len(first_ids),
        "review": digest({"rows": previews, "snapshot": snapshot}),
    }, pending


@transaction.atomic
def confirm_import(raw, fallback, expected_review):
    # Rebuild with row locks; abort the whole batch if preview data has changed.
    preview, pending = build_plan(raw, fallback, lock=True)
    if preview["review"] != expected_review:
        raise VariantImportError("Catalog or prices changed since preview. Preview again before importing.")
    for variant in pending:
        variant.save(force_insert=True)
    return preview
