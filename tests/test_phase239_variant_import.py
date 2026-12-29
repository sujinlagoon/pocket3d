import csv
import io
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.test import Client, TestCase, SimpleTestCase
from django.urls import reverse
from django.utils import timezone

from apps.cart.models import Cart, CartItem
from apps.cart.services import add_to_cart
from apps.cart.exceptions import InvalidVariantError
from apps.catalog.models import Category, Product, ProductVariant, PrintSpecification
from apps.catalog.services.existing_variant_csv import HEADERS, VariantImportError, read_rows, variant_sku
from apps.orders.models import Order, OrderItem


def csv_bytes(*rows, with_sku=False):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow((*HEADERS, "product_sku") if with_sku else HEADERS)
    for row in rows:
        writer.writerow([row.get(field, "") for field in (*HEADERS, "product_sku")] if with_sku
                        else [row.get(field, "") for field in HEADERS])
    return stream.getvalue().encode("utf-8-sig")


class VariantCSVTests(SimpleTestCase):
    def test_invalid_headers(self):
        with self.assertRaises(VariantImportError):
            read_rows(b"sku,color\nX,red\n")

    def test_sku_generation(self):
        self.assertEqual(variant_sku("p3d-01", "red"), "P3D-01-RED")
        sku = variant_sku("A" * 50, "LONG-CODE-0123456789")
        self.assertLessEqual(len(sku), 60)
        self.assertNotEqual(sku, variant_sku("A" * 50, "LONG-CODE-0123456788"))

    def test_invalid_encoding_and_empty(self):
        for raw in (b"\xff", b"", b"x" * (512 * 1024 + 1), csv_bytes()):
            with self.subTest(raw_length=len(raw)), self.assertRaises(VariantImportError):
                read_rows(raw)


class VariantImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model()
        cls.owner = users.objects.create_superuser(email="variant-owner@example.com", password="TestPassword123!")
        cls.other = users.objects.create_superuser(email="variant-other@example.com", password="TestPassword123!")
        cls.staff = users.objects.create_user(email="variant-staff@example.com", password="TestPassword123!", is_staff=True)
        cls.customer = users.objects.create_user(email="variant-customer@example.com", password="TestPassword123!")
        cat = Category.objects.create(name="Gifts", slug="variant-gifts")
        cls.product = Product.objects.create(category=cat, name="Keychain", sku="KEY-01", slug="keychain",
                                             price=Decimal("119.00"), status="active",
                                             fulfillment_type="made_to_order", stock_quantity=0)
        cls.second = Product.objects.create(category=cat, name="Another", sku="KEY-02", slug="another",
                                            price=Decimal("149.00"), status="active",
                                            fulfillment_type="made_to_order", stock_quantity=0)
        PrintSpecification.objects.create(product=cls.product, material="pla_plus")

    def setUp(self):
        self.client.force_login(self.owner)
        self.url = reverse("dashboard:variant_import")

    def row(self, product=None, **updates):
        product = product or self.product
        return dict(product_slug=product.slug, product_name=product.name, product_sku=product.sku,
                    option_code="RED", color="Red", color_hex="#FF0000", material="auto",
                    size="", price_override="", stock_quantity="0", is_active="true") | updates

    def raw(self, *rows, **kwargs):
        return csv_bytes(*(rows or (self.row(),)), **kwargs)

    def post(self, raw=None, action="preview", fallback="", **values):
        return self.client.post(self.url, {
            "variants": SimpleUploadedFile("variants.csv", raw if raw is not None else self.raw(), content_type="text/csv"),
            "action": action, "fallback": fallback, **values,
        })

    def confirm(self, preview, raw=None, fallback="", **values):
        data = {"token": preview.json()["token"], "acknowledged": "true"} | values
        return self.post(raw, "confirm", fallback, **data)

    def test_preview_create_and_repeat(self):
        before = Product.objects.values().get(pk=self.product.pk)
        preview = self.post()
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()["new_count"], 1)
        self.assertEqual(preview.json()["rows"][0]["material"], "pla_plus")
        self.assertEqual(preview.json()["rows"][0]["price"], "119.00")
        self.assertEqual(ProductVariant.objects.count(), 0)
        confirmed = self.confirm(preview)
        self.assertEqual(confirmed.status_code, 200, confirmed.content)
        item = ProductVariant.objects.get()
        self.assertEqual((item.sku, item.color, item.material, item.price_override), ("KEY-01-RED", "Red", "pla_plus", None))
        self.assertEqual(Product.objects.values().get(pk=self.product.pk), before)
        self.assertEqual(self.confirm(preview).status_code, 400)
        again = self.post()
        self.assertEqual(again.json()["new_count"], 0)
        self.assertEqual(again.json()["skip_count"], 1)
        self.assertEqual(ProductVariant.objects.count(), 1)

    def test_price_and_fallback(self):
        raw = self.raw(self.row(self.second, price_override="199.00", size="Large"))
        self.assertEqual(self.post(raw).status_code, 400)
        preview = self.post(raw, fallback="pla")
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(preview.json()["rows"][0]["price"], "199.00")
        self.assertEqual(self.confirm(preview, raw, fallback="petg").status_code, 400)
        self.assertEqual(self.confirm(preview, raw, fallback="pla").status_code, 200)
        self.assertEqual(ProductVariant.objects.get().price_override, Decimal("199.00"))

    def test_invalid_rows_do_not_partially_create(self):
        raw = self.raw(self.row(), self.row(self.second, product_name="Wrong", material="pla"))
        self.assertEqual(self.post(raw).status_code, 400)
        self.assertEqual(ProductVariant.objects.count(), 0)

    def test_sku_match(self):
        raw = self.raw(self.row(product_sku="WRONG"), with_sku=True)
        self.assertEqual(self.post(raw).status_code, 400)

    def test_duplicate_row_codes_or_combos(self):
        for row in (self.row(color="Black"), self.row(option_code="RED2", color="red")):
            self.assertEqual(self.post(self.raw(self.row(), row)).status_code, 400)

    def test_conflicting_existing_does_not_edit(self):
        existing = ProductVariant.objects.create(product=self.product, sku="OTHER-SKU", color="Red",
                                                  color_hex="#FF0000", material="pla_plus", price_override=Decimal("150.00"))
        rejected = self.post()
        self.assertEqual(rejected.status_code, 400)
        existing.refresh_from_db()
        self.assertEqual(existing.price_override, Decimal("150.00"))
        self.assertEqual(ProductVariant.objects.count(), 1)

    def test_existing_option_with_other_sku_skipped(self):
        ProductVariant.objects.create(product=self.product, sku="MANUAL-SKU", color="Red",
                                      color_hex="#FF0000", material="pla_plus")
        response = self.post()
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["skip_count"], 1)

    def test_ready_stock_first_and_base_stock_are_blocked(self):
        Product.objects.filter(pk=self.product.pk).update(fulfillment_type="ready_stock")
        self.assertEqual(self.post().status_code, 400)
        Product.objects.filter(pk=self.product.pk).update(fulfillment_type="made_to_order", stock_quantity=1)
        self.assertEqual(self.post().status_code, 400)

    def test_ready_stock_existing_variants(self):
        Product.objects.filter(pk=self.product.pk).update(fulfillment_type="ready_stock")
        ProductVariant.objects.create(product=self.product, sku="BLUE", color="Blue", material="pla_plus", stock_quantity=4)
        raw = self.raw(self.row(stock_quantity="3"))
        response = self.post(raw)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.confirm(response, raw).status_code, 200)
        self.assertEqual(ProductVariant.objects.get(sku="BLUE").stock_quantity, 4)
        self.assertEqual(ProductVariant.objects.get(sku="KEY-01-RED").stock_quantity, 3)

    def test_inactive_first_archived_and_invalid_stock(self):
        for row in (self.row(is_active="false"), self.row(stock_quantity="1"), self.row(price_override="-2")):
            self.assertEqual(self.post(self.raw(row)).status_code, 400)
        Product.objects.filter(pk=self.product.pk).update(status="archived")
        self.assertEqual(self.post().status_code, 400)

    def test_existing_cart_blocks_conversion_and_new_cart_requires_variant(self):
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart, self.product.pk)
        self.assertEqual(self.post().status_code, 400)
        self.assertEqual(CartItem.objects.count(), 1)
        CartItem.objects.all().delete()
        preview = self.post()
        self.assertEqual(self.confirm(preview).status_code, 200)
        with self.assertRaises(InvalidVariantError):
            add_to_cart(cart, self.product.pk)
        self.assertEqual(add_to_cart(cart, self.product.pk, variant_id=ProductVariant.objects.get().pk).quantity, 1)

    def test_pending_payment_blocks_and_past_order_unchanged(self):
        order = Order.objects.create(user=self.customer, order_number="TEST-VARIANT-001", idempotency_key=uuid4(),
                                     subtotal=119, discount=0, merchandise_total=119, shipping_charge=0, total=119,
                                     item_count=1, customer_email=self.customer.email, expires_at=timezone.now())
        item = OrderItem.objects.create(order=order, product=self.product, product_name=self.product.name,
                                        product_sku=self.product.sku, fulfillment_type="made_to_order",
                                        quantity=1, original_unit_price=119, unit_price=119, line_total=119)
        self.assertEqual(self.post().status_code, 400)
        order.status = "cancelled"
        order.save(update_fields=["status"])
        before = OrderItem.objects.values().get(pk=item.pk)
        preview = self.post()
        self.assertEqual(preview.status_code, 200, preview.content)
        self.assertEqual(self.confirm(preview).status_code, 200)
        self.assertEqual(OrderItem.objects.values().get(pk=item.pk), before)

    def test_catalog_changes_and_cart_after_preview_rejected(self):
        preview = self.post()
        Product.objects.filter(pk=self.product.pk).update(price=Decimal("129"))
        self.assertEqual(self.confirm(preview).status_code, 400)
        preview = self.post()
        add_to_cart(Cart.objects.create(user=self.customer), self.product.pk)
        self.assertEqual(self.confirm(preview).status_code, 400)
        self.assertEqual(ProductVariant.objects.count(), 0)

    def test_confirm_needs_same_file_owner_and_ack(self):
        preview = self.post()
        self.assertEqual(self.confirm(preview, acknowledged="false").status_code, 400)
        self.assertEqual(self.confirm(preview, self.raw(self.row(color="Pink"))).status_code, 400)
        self.client.force_login(self.other)
        self.assertEqual(self.confirm(preview).status_code, 400)
        self.assertEqual(ProductVariant.objects.count(), 0)

    def test_rollback_entire_batch(self):
        raw = self.raw(self.row(), self.row(self.second, material="pla"))
        preview = self.post(raw)
        original = ProductVariant.save
        def fail_second(instance, *args, **kwargs):
            if instance.product_id == self.second.pk:
                raise IntegrityError("simulated collision")
            return original(instance, *args, **kwargs)
        with patch.object(ProductVariant, "save", fail_second):
            self.assertEqual(self.confirm(preview, raw).status_code, 409)
        self.assertEqual(ProductVariant.objects.count(), 0)

    def test_permissions_csrf_and_download(self):
        self.assertContains(self.client.get(self.url), "Import Variants")
        self.assertContains(self.client.get(reverse("dashboard:product_list")), "Import Variants")
        response = self.client.get(reverse("dashboard:variant_download", args=["products"]))
        self.assertContains(response, "KEY-01")
        self.assertContains(self.client.get(reverse("dashboard:variant_download", args=["template"])), "option_code")
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.owner)
        self.assertEqual(secure.post(self.url).status_code, 403)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.post().status_code, 403)
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


# On MySQL, verify a shopper cannot add a base line while the importer holds
# the parent row lock. SQLite cannot simulate that locking behavior.
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from django.db import close_old_connections, connections, transaction
from django.test import TransactionTestCase, skipUnlessDBFeature
from apps.catalog.services.existing_variant_import import build_plan, confirm_import


class VariantImportLockTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_cart_waits_for_variant_conversion(self):
        user = get_user_model().objects.create_user(email="lock-variant@example.com", password="TestPassword123!")
        cart = Cart.objects.create(user=user)
        category = Category.objects.create(name="Lock Gifts", slug="lock-gifts")
        product = Product.objects.create(category=category, name="Lock Keychain", slug="lock-keychain",
                                         sku="LOCK-KEY", price=119, status="active", fulfillment_type="made_to_order")
        raw = csv_bytes(dict(product_slug=product.slug, product_name=product.name,
                             option_code="RED", color="Red", color_hex="#FF0000", material="pla",
                             size="", price_override="", stock_quantity="0", is_active="true"))
        review, _ = build_plan(raw)
        started = Event()
        def shopper():
            close_old_connections()
            try:
                shopper_cart = Cart.objects.get(pk=cart.pk)
                started.set()
                try:
                    add_to_cart(shopper_cart, product.pk)
                except InvalidVariantError:
                    return "rejected"
                return "added"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                Product.objects.select_for_update().get(pk=product.pk)
                future = pool.submit(shopper)
                self.assertTrue(started.wait(5))
                confirm_import(raw, "", review["review"])
            self.assertEqual(future.result(timeout=20), "rejected")
        self.assertFalse(CartItem.objects.filter(product=product, variant__isnull=True).exists())
