import csv
import io
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.catalog.forms.product_form import ProductForm, ProductVariantForm, PrintSpecificationForm
from apps.catalog.models import Category, Product
from apps.catalog.services.bulk_import import PRODUCT_HEADERS, VARIANT_HEADERS
from apps.catalog.services.product_service import save_product


def csv_file(name, headers, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=headers)
    writer.writeheader()
    writer.writerows(rows)
    return SimpleUploadedFile(name, buffer.getvalue().encode("utf-8-sig"), content_type="text/csv")


def photo(name):
    buffer = io.BytesIO()
    Image.new("RGB", (24, 24), (100, 20, 160)).save(buffer, "PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class BulkProductImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.parent = Category.objects.create(name="Gifts", slug="gifts")
        cls.child = Category.objects.create(name="Keychains", slug="keychains", parent=cls.parent)
        cls.admin = get_user_model().objects.create_superuser(email="import-admin@example.com", password="TestPassword123!")
        cls.customer = get_user_model().objects.create_user(email="import-customer@example.com", password="TestPassword123!")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.media = Path(tmp.name)
        settings = override_settings(MEDIA_ROOT=tmp.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.client.force_login(self.admin)
        self.url = reverse("dashboard:product_import")

    def row(self, **changes):
        row = {header: "" for header in PRODUCT_HEADERS}
        row.update({
            "name": "Name keychain", "sku": "BULK-1", "category_slug": "gifts", "subcategory_slug": "keychains",
            "short_description": "A name keychain", "description": 'First line, with comma.\nSecond line.',
            "price": "299.00", "offer_price": "249.00", "offer_starts_at": "2026-12-01T00:00",
            "offer_ends_at": "2027-01-01T00:00", "stock_quantity": "4", "low_stock_threshold": "2",
            "fulfillment_type": "ready_stock", "status": "draft", "is_featured": "true",
            "hsn_code": "39269099", "gst_rate": "18.00", "seo_title": "Custom keychain", "seo_description": "Gift keychain",
        })
        row.update(changes)
        return row

    def payload(self, rows=None, variant_rows=None, names=None, action="preview", token=""):
        data = {
            "products": csv_file("products.csv", PRODUCT_HEADERS, rows if rows is not None else [self.row()]),
            "action": action, "token": token,
        }
        if variant_rows is not None:
            data["variants"] = csv_file("variants.csv", VARIANT_HEADERS, variant_rows)
        if names:
            data["images"] = [photo(name) for name in names]
        return data

    def test_template_covers_manual_fields(self):
        self.assertEqual(set(ProductForm.Meta.fields) - {"category"}, set(PRODUCT_HEADERS) & set(ProductForm.Meta.fields))
        self.assertTrue({"category_slug", "subcategory_slug", "images", "image_alt_texts", "image_sort_orders"} <= set(PRODUCT_HEADERS))
        self.assertTrue({"print_" + field for field in PrintSpecificationForm.Meta.fields} <= set(PRODUCT_HEADERS))
        self.assertEqual(set(VARIANT_HEADERS), {"product_sku", *ProductVariantForm.Meta.fields})
        response = self.client.get(reverse("dashboard:product_import_template", args=["categories"]))
        self.assertContains(response, "gifts,keychains,Gifts,Keychains")
        self.assertContains(self.client.get(self.url), "Bulk product import")

    def test_full_product_with_subcategory_variants_specs_and_multiple_images(self):
        row = self.row(
            images="front.png|side.png|back.png|detail.png",
            image_alt_texts="Front|Side|Back|Detail", image_sort_orders="3|0|2|1",
            print_material="pla", print_printer_name="Kobra",
            print_print_duration_minutes="45", print_filament_weight_grams="12.50",
            print_length_mm="45", print_width_mm="30", print_height_mm="3",
            print_filament_cost="12.50", print_electricity_cost="3",
            print_packaging_cost="5", print_other_cost="2", print_production_notes="Check edges",
        )
        variants = [{
            "product_sku": "BULK-1", "sku": "BULK-1-P", "color": "Purple",
            "color_hex": "#9333B8", "size": "Small", "material": "pla",
            "price_override": "279", "stock_quantity": "3", "is_active": "true",
        }, {
            "product_sku": "BULK-1", "sku": "BULK-1-W", "color": "White",
            "color_hex": "#FFFFFF", "size": "Small", "material": "pla",
            "price_override": "", "stock_quantity": "0", "is_active": "false",
        }]
        names = ["front.png", "side.png", "back.png", "detail.png"]
        payload = lambda **kw: self.payload([row], variants, names, **kw)
        preview = self.client.post(self.url, payload())
        self.assertEqual(preview.status_code, 200, preview.content)
        reviewed = preview.json()["products"][0]
        self.assertEqual(reviewed["subcategory"], "Keychains")
        self.assertEqual(len(reviewed["images"]), 4)
        self.assertEqual(len(reviewed["variants"]), 2)
        self.assertFalse(Product.objects.filter(sku="BULK-1").exists())
        self.assertFalse(any(p.is_file() for p in self.media.rglob("*")))
        with patch("apps.catalog.services.product_service.optimize_field_for_context") as optimize:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(self.url, payload(action="confirm", token=preview.json()["token"]))
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(optimize.call_count, 4)
        product = Product.objects.get(sku="BULK-1")
        self.assertEqual(product.category, self.child)
        self.assertEqual(product.description, row["description"])
        self.assertEqual(product.offer_price, Decimal("249.00"))
        self.assertEqual(product.gst_rate, Decimal("18.00"))
        self.assertEqual(product.hsn_code, "39269099")
        self.assertEqual(product.seo_title, "Custom keychain")
        self.assertTrue(product.is_featured)
        self.assertEqual(product.status, "draft")
        self.assertEqual(product.variants.count(), 2)
        self.assertEqual(product.variants.get(sku="BULK-1-W").is_active, False)
        self.assertEqual(product.print_specification.filament_weight_grams, Decimal("12.50"))
        self.assertEqual(list(product.images.values_list("alt_text", flat=True)), ["Side", "Detail", "Back", "Front"])
        self.assertTrue(all(image.image.storage.exists(image.image.name) for image in product.images.all()))

    def test_wrong_subcategory_and_missing_images_rejected(self):
        for row in (self.row(subcategory_slug="gifts"), self.row(images="missing.png")):
            response = self.client.post(self.url, self.payload([row]))
            self.assertEqual(response.status_code, 400)
        self.assertFalse(Product.objects.filter(sku="BULK-1").exists())

    def test_invalid_image_and_extra_unreferenced_image_rejected(self):
        data = self.payload([self.row(images="bad.png")])
        data["images"] = [SimpleUploadedFile("bad.png", b"not an image", content_type="image/png")]
        self.assertEqual(self.client.post(self.url, data).status_code, 400)
        self.assertEqual(self.client.post(self.url, self.payload(names=["unused.png"])).status_code, 400)

    def test_confirmation_requires_unchanged_preview_and_no_overwrite(self):
        preview = self.client.post(self.url, self.payload())
        self.assertEqual(preview.status_code, 200, preview.content)
        token = preview.json()["token"]
        changed = self.client.post(self.url, self.payload([self.row(price="499")], action="confirm", token=token))
        self.assertEqual(changed.status_code, 400)
        self.assertEqual(self.client.post(self.url, self.payload(action="confirm")).status_code, 400)
        self.assertEqual(self.client.post(self.url, self.payload(action="confirm", token=token)).status_code, 200)
        self.assertEqual(self.client.post(self.url, self.payload(action="confirm", token=token)).status_code, 400)
        self.assertEqual(Product.objects.filter(sku="BULK-1").count(), 1)

    def test_rollback_removes_new_master_files_if_later_product_fails(self):
        rows = [self.row(images="first.png"), self.row(sku="BULK-2", name="Second")]
        preview = self.client.post(self.url, self.payload(rows, names=["first.png"]))
        self.assertEqual(preview.status_code, 200, preview.content)

        def save_or_fail(form):
            if form.cleaned_data["sku"] == "BULK-2":
                raise ValidationError("Simulated second-row failure")
            return save_product(form)

        with patch("apps.catalog.services.bulk_import.save_product", side_effect=save_or_fail):
            result = self.client.post(self.url, self.payload(rows, names=["first.png"], action="confirm", token=preview.json()["token"]))
        self.assertEqual(result.status_code, 400, result.content)
        self.assertFalse(Product.objects.filter(sku__in=["BULK-1", "BULK-2"]).exists())
        self.assertFalse(any(p.is_file() for p in self.media.rglob("*")))

    def test_customer_and_missing_csrf_blocked(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, self.payload()).status_code, 403)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin)
        self.assertEqual(csrf_client.post(self.url, self.payload()).status_code, 403)
