"""Bounded, create-only CSV product import; use the existing catalog forms/services."""
import csv
import hashlib
import io
import json
import logging
import unicodedata
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.datastructures import MultiValueDict

from apps.catalog.forms.product_form import (
    PrintSpecificationForm, ProductForm, ProductImageForm,
    ProductImageUploadForm, ProductVariantForm,
)
from apps.catalog.models import Category, ProductImage
from core.images import DEFAULT_MAX_IMAGE_BYTES
from apps.catalog.services.product_service import (
    save_product, save_product_variant, save_print_specification, upload_product_images,
)

logger = logging.getLogger(__name__)
MAX_PRODUCTS = 10
MAX_VARIANTS = 60
MAX_IMAGES = 40
MAX_CSV_BYTES = 512 * 1024
MAX_TOTAL_BYTES = 20 * 1024 * 1024

PRODUCT_FIELDS = tuple(name for name in ProductForm.Meta.fields if name != "category")
PRINT_FIELDS = tuple(PrintSpecificationForm.Meta.fields)
VARIANT_FIELDS = tuple(ProductVariantForm.Meta.fields)
PRODUCT_HEADERS = (
    "category_slug", "subcategory_slug", *PRODUCT_FIELDS,
    "images", "image_alt_texts", "image_sort_orders",
    *("print_" + name for name in PRINT_FIELDS),
)
VARIANT_HEADERS = ("product_sku", *VARIANT_FIELDS)


class ImportError(ValidationError):
    """Errors displayed to the Studio operator, never silently skipped."""


@dataclass
class ProductEntry:
    line: int
    form: ProductForm
    category: Category
    images: list = field(default_factory=list)
    image_forms: list = field(default_factory=list)
    variants: list = field(default_factory=list)
    specification: object = None


def identity(value):
    # Conservative case/accent-insensitive duplicate detection for MySQL collations.
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold()) if not unicodedata.combining(c))


def fail(label, detail):
    raise ImportError(f"{label}: {detail}")


def check_headers(headers, expected, label):
    if len(headers) != len(set(headers)):
        fail(label, "Duplicate column headers.")
    missing = set(expected) - set(headers)
    unknown = set(headers) - set(expected)
    if missing or unknown:
        fail(label, "Use the downloaded template. Missing: "
             + (", ".join(sorted(missing)) or "none")
             + "; unknown: " + (", ".join(sorted(unknown)) or "none"))


def csv_rows(upload, headers, limit, label):
    if not upload or upload.size > MAX_CSV_BYTES:
        fail(label, "A CSV is required (maximum 512 KiB).")
    upload.seek(0)
    try:
        raw = upload.read(MAX_CSV_BYTES + 1)
        if len(raw) > MAX_CSV_BYTES:
            fail(label, "CSV is too large.")
        source = raw.decode("utf-8-sig")
        if "\x00" in source:
            fail(label, "NUL characters are not permitted.")
        reader = csv.DictReader(io.StringIO(source, newline=""), strict=True)
        if not reader.fieldnames:
            fail(label, "CSV is empty.")
        check_headers(reader.fieldnames, headers, label)
        rows = []
        for row in reader:
            if None in row or any(value is None for value in row.values()):
                fail(f"{label} line {reader.line_num}", "The number of cells does not match the header.")
            if not any(value.strip() for value in row.values()):
                continue
            if len(rows) >= limit:
                fail(label, f"Maximum {limit} rows per batch.")
            rows.append((reader.line_num, row))
        return rows
    except (UnicodeDecodeError, csv.Error):
        fail(label, "Invalid CSV. Save as UTF-8 CSV with comma separators and quoted multiline cells.")
    finally:
        upload.seek(0)


def checked_uploads(files):
    if set(files.keys()) - {"products", "variants", "images"}:
        fail("Upload", "Unexpected file field.")
    products = files.getlist("products")
    variants = files.getlist("variants")
    images = files.getlist("images")
    if len(products) != 1 or len(variants) > 1:
        fail("Upload", "Select one products CSV and at most one variants CSV.")
    if len(images) > MAX_IMAGES:
        fail("Upload", f"Maximum {MAX_IMAGES} image files per batch.")
    if any(f.size > MAX_CSV_BYTES for f in products + variants):
        fail("Upload", "Each CSV must be at most 512 KiB.")
    if any(f.size > DEFAULT_MAX_IMAGE_BYTES for f in images):
        fail("Upload", "An image exceeds the existing per-file size limit (5 MiB).")
    if sum(f.size for f in products + variants + images) > MAX_TOTAL_BYTES:
        fail("Upload", "Maximum total upload size is 20 MiB. Split into smaller batches.")
    return products[0], variants[0] if variants else None, images


def fingerprint(products, variants, images):
    """Bind confirmation to the exact selected files, not only their filenames."""
    digest = hashlib.sha256()
    for group, items in (("products", [products]), ("variants", [variants] if variants else []),
                         ("images", sorted(images, key=lambda f: f.name))):
        for upload in items:
            file_digest = hashlib.sha256()
            upload.seek(0)
            try:
                for chunk in upload.chunks():
                    file_digest.update(chunk)
            finally:
                upload.seek(0)
            digest.update(json.dumps([group, upload.name, upload.size, file_digest.hexdigest()]).encode())
    return digest.hexdigest()


def bool_cell(raw, label, default):
    value = raw.strip().lower()
    if not value:
        return default
    if value in ("1", "true", "yes"):
        return True
    if value in ("0", "false", "no"):
        return False
    fail(label, "Use true/false, yes/no, or 1/0.")


def form_checked(form, label):
    if not form.is_valid():
        fail(label, "; ".join(f"{key}: {', '.join(str(error) for error in errors)}" for key, errors in form.errors.items()))
    return form


def resolve_category(row, label):
    parent_slug = row["category_slug"].strip()
    child_slug = row["subcategory_slug"].strip()
    parent = Category.objects.filter(slug=parent_slug, parent__isnull=True).first()
    # Exact string comparison also avoids collation-based accidental matches.
    if parent is None or parent.slug != parent_slug:
        fail(label, f"Main category slug '{parent_slug}' not found. Use an existing main category.")
    if not child_slug:
        return parent
    child = Category.objects.filter(slug=child_slug, parent=parent).first()
    if child is None or child.slug != child_slug:
        fail(label, f"Subcategory '{child_slug}' does not belong to '{parent_slug}'.")
    return child


def split_cells(value):
    return [cell.strip() for cell in value.split("|")] if value.strip() else []


def build_plan(products_csv, variants_csv, uploads):
    products = csv_rows(products_csv, PRODUCT_HEADERS, MAX_PRODUCTS, "Products CSV")
    if not products:
        fail("Products CSV", "No product rows.")
    variants = csv_rows(variants_csv, VARIANT_HEADERS, MAX_VARIANTS, "Variants CSV") if variants_csv else []
    files = {}
    file_keys = set()
    for upload in uploads:
        name = upload.name
        key = identity(name)
        if not name or "|" in name or "/" in name or "\\" in name or key in file_keys:
            fail("Images", f"Invalid or duplicate image filename '{name}'. Rename files to be unique.")
        files[name] = upload
        file_keys.add(key)

    plan, by_sku, used = [], {}, set()
    image_count = image_bytes = 0
    for line, row in products:
        label = f"Products CSV line {line}"
        category = resolve_category(row, label)
        data = {name: row[name] for name in PRODUCT_FIELDS}
        data["category"] = category.pk
        data["is_featured"] = bool_cell(row["is_featured"], label + " is_featured", False)
        form = form_checked(ProductForm(data=data), label)
        sku = form.cleaned_data["sku"]
        key = identity(sku)
        if key in by_sku:
            fail(label, f"Duplicate product SKU '{sku}'.")
        entry = ProductEntry(line, form, category)
        by_sku[key] = entry
        plan.append(entry)

        names = split_cells(row["images"])
        alt = split_cells(row["image_alt_texts"])
        order = split_cells(row["image_sort_orders"])
        if len(names) > 10:
            fail(label, "The existing image upload form supports at most 10 images per product per upload.")
        if any(not name for name in names) or len(set(names)) != len(names):
            fail(label, "Image filenames cannot be blank or repeated in a product.")
        if (alt and len(alt) != len(names)) or (order and len(order) != len(names)):
            fail(label, "Image alt texts and sort orders must match the number of image filenames (or leave the whole cell blank).")
        for name in names:
            if name not in files:
                fail(label, f"Image '{name}' is missing. Filename must match exactly.")
            used.add(name)
            entry.images.append(files[name])
            image_count += 1
            image_bytes += files[name].size
        if image_count > MAX_IMAGES or image_bytes > MAX_TOTAL_BYTES:
            fail(label, "Too many image references or repeated image bytes for this batch.")

        if names:
            # Delegate actual format, pixel and per-file size validation to the manual upload form.
            for upload in entry.images:
                upload.seek(0)
            upload_form = form_checked(ProductImageUploadForm(
                data={}, files=MultiValueDict({"images": entry.images})
            ), label + " images")
            entry.images = upload_form.cleaned_data["images"]
            for idx, upload in enumerate(entry.images):
                upload.seek(0)
                metadata = {
                    "alt_text": alt[idx] if alt else form.cleaned_data["name"],
                    "sort_order": order[idx] if order else idx,
                }
                image_form = form_checked(ProductImageForm(data=metadata), f"{label} image {idx + 1}")
                entry.image_forms.append(image_form)

        spec = {name: row["print_" + name] for name in PRINT_FIELDS}
        if any(value.strip() for value in spec.values()):
            entry.specification = form_checked(PrintSpecificationForm(data=spec), label + " print specification")

    unused = set(files) - used
    if unused:
        fail("Images", "Uploaded images not referenced by any product: " + ", ".join(sorted(unused)))

    variant_skus, combinations = set(), set()
    for line, row in variants:
        label = f"Variants CSV line {line}"
        key = identity(row["product_sku"].strip().upper())
        entry = by_sku.get(key)
        if entry is None or entry.form.cleaned_data["sku"] != row["product_sku"].strip().upper():
            fail(label, "product_sku must match a new product SKU in this batch.")
        data = {name: row[name] for name in VARIANT_FIELDS}
        data["is_active"] = bool_cell(row["is_active"], label + " is_active", True)
        form = form_checked(ProductVariantForm(data=data), label)
        clean = form.cleaned_data
        sku = identity(clean["sku"])
        if sku in variant_skus:
            fail(label, f"Duplicate variant SKU '{clean['sku']}'.")
        variant_skus.add(sku)
        signature = (key, *(identity(clean[name]) for name in ("color", "size", "material")))
        if signature in combinations:
            fail(label, "Duplicate color/size/material combination for this product.")
        combinations.add(signature)
        entry.variants.append(form)
    return plan


def preview_plan(plan):
    """Return all manual form fields for review; no private data from existing products."""
    def clean(form, fields):
        return {key: form.cleaned_data.get(key) for key in fields}
    return [{
        "line": entry.line,
        "category": str(entry.category.parent) if entry.category.parent_id else entry.category.name,
        "subcategory": entry.category.name if entry.category.parent_id else "",
        "category_id": entry.category.pk,
        "category_slug": entry.category.slug,
        "parent_id": entry.category.parent_id,
        "details": clean(entry.form, PRODUCT_FIELDS),
        "images": [{"file": upload.name, **clean(form, ("alt_text", "sort_order"))}
                   for upload, form in zip(entry.images, entry.image_forms)],
        "variants": [clean(form, VARIANT_FIELDS) for form in entry.variants],
        "print_specification": clean(entry.specification, PRINT_FIELDS) if entry.specification else None,
    } for entry in plan]


def create_products(plan):
    """All-or-nothing DB write; remove new master images if any later row rolls back."""
    stored = []
    created = []
    try:
        with transaction.atomic():
            # Confirm the category hierarchy still matches the validated plan.
            category_ids = {entry.category.pk for entry in plan}
            category_ids.update(entry.category.parent_id for entry in plan if entry.category.parent_id)
            locked = {c.pk: c for c in Category.objects.select_for_update().filter(pk__in=category_ids).order_by("pk")}
            for entry in plan:
                current = locked.get(entry.category.pk)
                if current is None or current.slug != entry.category.slug or current.parent_id != entry.category.parent_id:
                    fail(f"Product line {entry.line}", "Category changed. Preview the batch again.")
                if current.parent_id:
                    parent = locked.get(current.parent_id)
                    if parent is None or parent.parent_id or parent.slug != entry.category.parent.slug:
                        fail(f"Product line {entry.line}", "Main category changed. Preview again.")
                product = save_product(entry.form)
                for variant in entry.variants:
                    save_product_variant(variant, product)
                if entry.specification:
                    save_print_specification(entry.specification, product)
                if entry.images:
                    for upload in entry.images:
                        upload.seek(0)
                    images = upload_product_images(product, entry.images)
                    stored.extend((image.image.storage, image.image.name) for image in images)
                    for image, metadata in zip(images, entry.image_forms):
                        # Metadata was validated by the exact manual ProductImageForm.
                        image.alt_text = metadata.cleaned_data["alt_text"]
                        image.sort_order = metadata.cleaned_data["sort_order"]
                        image.save(update_fields=["alt_text", "sort_order"])
                created.append(product)
        return created
    except Exception:
        for storage, name in stored:
            try:
                # If a database commit had an ambiguous outcome, never remove a
                # file that is actually referenced by a product image.
                if not ProductImage.objects.filter(image=name).exists():
                    storage.delete(name)
            except Exception:
                logger.exception("Could not remove an uncommitted bulk-import image")
        raise
