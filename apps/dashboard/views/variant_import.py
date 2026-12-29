"""Studio-only add-variant importer: review exact changes before an atomic commit."""
import csv
import hashlib
import logging

from django.contrib.auth.decorators import permission_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.catalog.constants import MaterialType
from apps.catalog.models import Product
from apps.catalog.services.existing_variant_csv import HEADERS, MAX_BYTES, OPTIONAL_HEADER, VariantImportError
from apps.catalog.services.existing_variant_import import build_plan, confirm_import
from apps.dashboard.decorators import studio_required
from .product_import import csv_cell

PERMISSIONS = ("catalog.view_product", "catalog.view_productvariant", "catalog.add_productvariant")
SALT = "pocket3d.existing-variant-import.v1"
logger = logging.getLogger(__name__)


@never_cache
@studio_required
@permission_required(PERMISSIONS, raise_exception=True)
@require_safe
def variant_download(request, kind):
    if kind not in ("template", "products"):
        raise Http404
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    filename = "Pocket3D_existing_variant_template.csv" if kind == "template" else "Pocket3D_product_reference.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")
    writer = csv.writer(response)
    if kind == "template":
        writer.writerow((*HEADERS, OPTIONAL_HEADER))
    else:
        writer.writerow(("product_slug", "product_name", "product_sku", "status",
                         "fulfillment_type", "current_price", "base_stock", "print_material",
                         "existing_variants", "existing_variant_materials"))
        products = Product.objects.select_related("print_specification").prefetch_related("variants").order_by("name", "pk")
        for product in products.iterator(chunk_size=200):
            variants = list(product.variants.all())
            spec = getattr(product, "print_specification", None)
            writer.writerow(map(csv_cell, (product.slug, product.name, product.sku, product.status,
                                           product.fulfillment_type, product.effective_price,
                                           product.stock_quantity, spec.material if spec else "",
                                           len(variants), "|".join(sorted({v.material for v in variants})))))
    return response


@never_cache
@studio_required
@permission_required(PERMISSIONS, raise_exception=True)
@require_http_methods(["GET", "POST"])
def variant_import(request):
    if request.method == "GET":
        return render(request, "dashboard/products/variant_import.html", {
            "page_title": "Import Variants", "materials": MaterialType.choices,
        })
    try:
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            raise VariantImportError("Invalid upload request.") from None
        if length < 0 or length > MAX_BYTES + 128 * 1024:
            raise VariantImportError("Upload exceeds the 512 KB limit.")
        files = request.FILES.getlist("variants")
        if len(files) != 1 or len(request.FILES) != 1 or files[0].size > MAX_BYTES:
            raise VariantImportError("Select one CSV file, maximum 512 KB.")
        if not files[0].name.lower().endswith(".csv"):
            raise VariantImportError("Select a CSV file.")
        raw = files[0].read(MAX_BYTES + 1)
        fallback = request.POST.get("fallback", "")
        action = request.POST.get("action")
        file_digest = hashlib.sha256(raw).hexdigest()
        expected = {"user": str(request.user.pk), "file": file_digest, "fallback": fallback}
        if action == "preview":
            preview, _ = build_plan(raw, fallback)
            token = signing.dumps({**expected, "review": preview["review"]}, salt=SALT)
            return JsonResponse({**preview, "token": token})
        if action != "confirm" or request.POST.get("acknowledged") != "true":
            raise VariantImportError("Preview and acknowledge the reviewed changes before confirming.")
        try:
            signed = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=900)
        except signing.BadSignature:
            raise VariantImportError("Preview expired or invalid. Preview again.") from None
        if not isinstance(signed, dict) or any(signed.get(k) != v for k, v in expected.items()):
            raise VariantImportError("CSV, material selection or account changed. Preview again.")
        preview = confirm_import(raw, fallback, signed.get("review"))
        return JsonResponse({"created_count": preview["new_count"], "skip_count": preview["skip_count"],
                             "product_count": preview["product_count"]})
    except (VariantImportError, ValidationError) as error:
        message = " ".join(error.messages) if isinstance(error, ValidationError) else str(error)
        return JsonResponse({"error": message}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "A conflicting record was found. Nothing was imported. Preview again."}, status=409)
    except DatabaseError:
        logger.exception("Variant import database operation failed")
        return JsonResponse({"error": "Database operation failed. Check the variant list and preview again."}, status=503)
