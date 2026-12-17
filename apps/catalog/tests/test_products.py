from decimal import Decimal
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.constants import ProductStatus
from apps.catalog.forms.product_form import ProductForm
from apps.orders.services import create_order

from apps.catalog.models import (
    Category,
    Product,
    ProductVariant,
    PrintSpecification,
)

from apps.catalog.services.product_service import (
    archive_product,
    delete_product,
    save_product,
    save_product_variant,
)

from apps.catalog.forms.product_form import (
    ProductVariantForm,
)


class ProductManagementTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.category = Category.objects.create(
            name="Home Decor",
            slug="home-decor",
        )

        cls.admin = get_user_model().objects.create_superuser(
            email="admin@example.com",
            password="TestPassword123!",
        )

        cls.customer = get_user_model().objects.create_user(
            email="customer@example.com",
            password="TestPassword123!",
        )

        cls.product = Product.objects.create(
            category=cls.category,
            name="Geometric Planter",
            slug="geometric-planter",
            sku="P3D-001",
            price=Decimal("399.00"),
            offer_price=Decimal("349.00"),
            stock_quantity=10,
            status=ProductStatus.ACTIVE,
        )

    def test_effective_price(self):

        self.assertEqual(
            self.product.effective_price,
            Decimal("349.00"),
        )

    def test_invalid_offer_price(self):

        self.product.offer_price = Decimal("500.00")

        with self.assertRaises(ValidationError):
            self.product.full_clean()

    def test_archive_product(self):

        archive_product(self.product)

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.status,
            ProductStatus.ARCHIVED,
        )

    def test_product_list_requires_login(self):

        response = self.client.get(
            reverse("dashboard:product_list")
        )

        self.assertEqual(response.status_code, 302)

    def test_customer_cannot_access_products(self):

        self.client.force_login(self.customer)

        response = self.client.get(
            reverse("dashboard:product_list")
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_can_access_product_list(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("dashboard:product_list")
        )

        self.assertEqual(response.status_code, 200)

        self.assertContains(
            response,
            self.product.name,
        )

    def test_admin_can_manage_product(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse(
                "dashboard:product_manage",
                args=[self.product.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_create_product_service(self):

        form = ProductForm(
            data={
                "name": "Desk Organizer",
                "sku": "p3d-002",
                "category": self.category.pk,
                "price": "299.00",
                "stock_quantity": 5,
                "low_stock_threshold": 2,
                "fulfillment_type": "ready_stock",
                "status": "draft",
            }
        )

        self.assertTrue(
            form.is_valid(),
            form.errors,
        )

        product = save_product(form)

        self.assertEqual(product.sku, "P3D-002")

        self.assertEqual(
            product.slug,
            "desk-organizer",
        )

    def test_create_variant(self):

        form = ProductVariantForm(
            data={
                "sku": "P3D-001-BLK",
                "color": "Black",
                "color_hex": "#000000",
                "size": "Medium",
                "material": "pla",
                "stock_quantity": 5,
                "is_active": True,
            }
        )

        self.assertTrue(
            form.is_valid(),
            form.errors,
        )

        variant = save_product_variant(
            form,
            self.product,
        )

        self.assertEqual(
            variant.product,
            self.product,
        )

        self.assertEqual(
            variant.effective_price,
            self.product.effective_price,
        )

    def test_print_cost(self):

        specification = PrintSpecification.objects.create(
            product=self.product,
            filament_cost=Decimal("96.00"),
            electricity_cost=Decimal("3.84"),
            packaging_cost=Decimal("25.00"),
            other_cost=Decimal("20.00"),
        )

        self.assertEqual(
            specification.manufacturing_cost,
            Decimal("144.84"),
        )

        self.assertEqual(
            specification.estimated_unit_profit,
            Decimal("204.16"),
        )

    def test_variant_disable_requires_post(self):

        variant = ProductVariant.objects.create(
            product=self.product,
            sku="P3D-001-WHT",
            color="White",
        )

        self.client.force_login(self.admin)

        url = reverse(
            "dashboard:product_variant_disable",
            args=[self.product.pk, variant.pk],
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 405)

        variant.refresh_from_db()

        self.assertTrue(variant.is_active)

        response = self.client.post(url)

        self.assertEqual(response.status_code, 302)

        variant.refresh_from_db()

        self.assertFalse(variant.is_active)

    def test_archive_get_does_not_change_status(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse(
                "dashboard:product_archive",
                args=[self.product.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.status,
            ProductStatus.ACTIVE,
        )

    def test_product_delete_requires_delete_permission(self):

        staff = get_user_model().objects.create_user(
            email="staff-viewer@example.com",
            password="TestPassword123!",
            role="staff",
            is_staff=True,
        )
        view_perm = Permission.objects.get(codename="view_product")
        staff.user_permissions.add(view_perm)

        url = reverse("dashboard:product_delete", args=[self.product.pk])

        # Anonymous user redirects to login
        self.assertEqual(self.client.get(url).status_code, 302)

        # Customer receives 403
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 403)

        # Staff with only view_product receives 403
        self.client.force_login(staff)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())

    def test_product_delete_get_does_not_delete(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("dashboard:product_delete", args=[self.product.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Confirm Delete")
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())

    def test_delete_unreferenced_product_then_category(self):

        temp_category = Category.objects.create(
            name="Temp Category",
            slug="temp-category",
        )
        temp_product = Product.objects.create(
            category=temp_category,
            name="Temp Product",
            slug="temp-product",
            sku="P3D-TEMP-1",
            price=Decimal("199.00"),
            stock_quantity=3,
            status=ProductStatus.ARCHIVED,
        )
        ProductVariant.objects.create(
            product=temp_product,
            sku="P3D-TEMP-1-RED",
            color="Red",
        )

        self.client.force_login(self.admin)

        # Category cannot be deleted while product exists
        cat_delete_url = reverse("dashboard:category_delete", args=[temp_category.pk])
        self.client.post(cat_delete_url)
        self.assertTrue(Category.objects.filter(pk=temp_category.pk).exists())

        # Delete the product first
        prod_delete_url = reverse("dashboard:product_delete", args=[temp_product.pk])
        response = self.client.post(prod_delete_url, follow=True)
        self.assertRedirects(response, reverse("dashboard:product_list"))
        self.assertContains(response, "Product deleted successfully.")
        self.assertFalse(Product.objects.filter(pk=temp_product.pk).exists())

        # Now the empty category can be deleted
        response = self.client.post(cat_delete_url, follow=True)
        self.assertRedirects(response, reverse("dashboard:category_list"))
        self.assertContains(response, "Category deleted successfully.")
        self.assertFalse(Category.objects.filter(pk=temp_category.pk).exists())

    def test_delete_product_blocked_when_ordered(self):

        address = CustomerAddress.objects.create(
            user=self.customer,
            full_name="Test Customer",
            phone_number="9876543210",
            address_line_1="12 Main Road",
            city="Colachel",
            state="TN",
            postal_code="629251",
        )
        cart = Cart.objects.create(user=self.customer)
        add_to_cart(cart=cart, product_id=self.product.pk, quantity=1)
        create_order(
            user=self.customer,
            address_id=address.pk,
            idempotency_key=uuid4(),
        )

        with self.assertRaises(ProtectedError):
            delete_product(self.product)

        self.client.force_login(self.admin)
        url = reverse("dashboard:product_delete", args=[self.product.pk])

        get_resp = self.client.get(url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, "cannot be permanently deleted")
        self.assertNotContains(get_resp, "Confirm Delete")

        post_resp = self.client.post(url, follow=True)
        self.assertRedirects(
            post_resp,
            reverse("dashboard:product_manage", args=[self.product.pk]),
        )
        self.assertContains(
            post_resp,
            "This product is referenced by existing orders and cannot be deleted.",
        )
        self.assertTrue(Product.objects.filter(pk=self.product.pk).exists())