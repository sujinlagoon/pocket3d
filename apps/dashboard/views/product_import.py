"""Optional Studio import; no changes to the normal product creation flow."""
import csv
import hashlib
import json
import logging

from django.contrib.auth.decorators import permission_required
from django.core import signing
from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError
from django.http import HttpResponse, Http404, JsonResponse
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_safe

from apps.catalog.models import Category
from apps.catalog.services.bulk_import import (
    MAX_TOTAL_BYTES, PRODUCT_HEADERS, VARIANT_HEADERS,
    ImportError, build_plan, checked_uploads, create_products, fingerprint, preview_plan,
)
from apps.dashboard.decorators import studio_required

logger = logging.getLogger(__name__)
IMPORT_PERMISSIONS = (
    "catalog.view_product", "catalog.add_product", "catalog.view_category",
    "catalog.add_productimage", "catalog.add_productvariant", "catalog.add_printspecification",
)
SALT = "pocket3d.product-import.v1"


def csv_cell(value):
    # Protect spreadsheet users from formulas in exported category names.
    value = str(value)
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value


@never_cache
@studio_required
@permission_required(IMPORT_PERMISSIONS, raise_exception=True)
@require_safe
def product_import_template(request, kind):
    if kind not in {"products", "variants", "categories"}:
        raise Http404
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="pocket3d_{kind}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    if kind == "products":
        writer.writerow(PRODUCT_HEADERS)
    elif kind == "variants":
        writer.writerow(VARIANT_HEADERS)
    else:
        writer.writerow(("category_slug", "subcategory_slug", "category_name", "subcategory_name"))
        for item in Category.objects.select_related("parent").order_by("slug").iterator(chunk_size=200):
            if item.parent_id:
                writer.writerow(map(csv_cell, (item.parent.slug, item.slug, item.parent.name, item.name)))
            else:
                writer.writerow(map(csv_cell, (item.slug, "", item.name, "")))
    return response


def plan_hash(preview):
    return hashlib.sha256(json.dumps(preview, cls=DjangoJSONEncoder, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


@never_cache
@studio_required
@permission_required(IMPORT_PERMISSIONS, raise_exception=True)
@require_http_methods(["GET", "POST"])
def product_import(request):
    if request.method == "GET":
        return render(request, "dashboard/products/import.html", {"page_title": "Bulk product import"})
    try:
        # Allow modest multipart overhead above the aggregate file limit.
        content_length = request.META.get("CONTENT_LENGTH")
        if content_length and int(content_length) > MAX_TOTAL_BYTES + 1024 * 1024:
            raise ImportError("Upload exceeds the batch limit. Split into smaller batches.")
    except ValueError:
        return JsonResponse({"error": "Invalid upload request."}, status=400)
    except ImportError as error:
        return JsonResponse({"error": " ".join(error.messages)}, status=400)

    try:
        action = request.POST.get("action")
        if action not in ("preview", "confirm"):
            raise ImportError("Choose Preview first, then confirm the same files.")
        files = checked_uploads(request.FILES)
        digest = fingerprint(*files)
        confirmed = None
        if action == "confirm":
            try:
                confirmed = signing.loads(request.POST.get("token", ""), salt=SALT, max_age=900)
            except signing.BadSignature:
                raise ImportError("Preview expired or invalid. Preview the selected files again.")
            if not isinstance(confirmed, dict) or confirmed.get("user") != str(request.user.pk) or confirmed.get("files") != digest:
                raise ImportError("Selected files have changed. Preview again.")
        plan = build_plan(*files)
        preview = preview_plan(plan)
        review_hash = plan_hash(preview)
        if action == "preview":
            token = signing.dumps({"user": str(request.user.pk), "files": digest, "review": review_hash}, salt=SALT)
            return JsonResponse({"products": preview, "token": token})
        if confirmed.get("review") != review_hash:
            raise ImportError("The validated product or category details have changed. Preview again.")
        created = create_products(plan)
        return JsonResponse({"created": [{"sku": product.sku, "name": product.name} for product in created]})
    except ValidationError as error:
        return JsonResponse({"error": " ".join(error.messages)}, status=400)
    except IntegrityError:
        return JsonResponse({"error": "Duplicate or conflicting database records. No products in this batch were imported."}, status=409)
    except Exception:
        logger.exception("Bulk product import failed")
        return JsonResponse({"error": "Import could not be completed. Check the product list before retrying."}, status=500)
