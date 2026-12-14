from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ImproperlyConfigured
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.addresses.forms import CustomerAddressForm
from apps.addresses.models import CustomerAddress
from apps.addresses.services import create_address

from apps.cart.models import Cart, CartItem
from apps.cart.services import add_to_cart

from apps.catalog.models import Category, Product

from .constants import CHECKOUT_ADDRESS_SESSION_KEY

from .services import calculate_shipping


User = get_user_model()


@override_settings(
    CHECKOUT_CURRENCY="INR",
    CHECKOUT_STANDARD_SHIPPING="49.00",
    CHECKOUT_FREE_SHIPPING_THRESHOLD="999.00",
)
class CheckoutTests(TestCase):

    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            email="checkout@example.com",
            password=cls.PASSWORD,
            first_name="Test",
            role="customer",
        )

        cls.other_customer = User.objects.create_user(
            email="othercheckout@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

        cls.admin = User.objects.create_superuser(
            email="checkoutadmin@example.com",
            password=cls.PASSWORD,
        )

        cls.category = Category.objects.create(
            name="Home Decor",
            slug="home-decor",
            is_active=True,
        )

        cls.product = Product.objects.create(
            category=cls.category,
            name="Geometric Planter",
            slug="geometric-planter",
            sku="CHECKOUT-001",
            price=Decimal("399.00"),
            offer_price=Decimal("349.00"),
            stock_quantity=20,
            status="active",
            fulfillment_type="ready_stock",
        )

    def setUp(self):

        self.client.force_login(self.customer)

        self.url = reverse("checkout:detail")

    def address_data(self, **overrides):

        data = {
            "full_name": "Test Customer",
            "phone_number": "9876543210",
            "address_type": "home",
            "address_line_1": "12, Main Road",
            "address_line_2": "Test Street",
            "landmark": "",
            "city": "Colachel",
            "district": "Kanyakumari",
            "state": "TN",
            "postal_code": "629251",
        }

        data.update(overrides)

        return data

    def make_address(self, user=None, **overrides):

        user = user or self.customer

        form = CustomerAddressForm(
            data=self.address_data(**overrides)
        )

        self.assertTrue(
            form.is_valid(),
            form.errors,
        )

        return create_address(user, form)

    def make_cart(self, quantity=1):

        cart, _ = Cart.objects.get_or_create(
            user=self.customer
        )

        add_to_cart(
            cart=cart,
            product_id=self.product.pk,
            quantity=quantity,
        )

        return cart

    def test_guest_requires_login(self):

        self.client.logout()

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            302,
        )

        self.assertIn(
            reverse("customer:login"),
            response.url,
        )

        self.assertIn(
            "next=/checkout/",
            response.url,
        )

    def test_admin_access_rejected(self):

        self.client.force_login(self.admin)

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_empty_cart_redirects(self):

        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("cart:detail"),
        )

    def test_empty_cart_does_not_create_cart(self):

        self.client.get(self.url)

        self.assertFalse(
            Cart.objects.filter(
                user=self.customer
            ).exists()
        )

    def test_checkout_page_loads(self):

        self.make_cart()

        response = self.client.get(self.url)

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertContains(
            response,
            "Order summary",
        )

    def test_cart_contains_checkout_link(self):

        self.make_cart()

        response = self.client.get(
            reverse("cart:detail")
        )

        self.assertContains(
            response,
            self.url,
        )

    def test_default_address_selected(self):

        self.make_cart()

        address = self.make_address()

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["selected_address"].pk,
            address.pk,
        )

    def test_checkout_without_address(self):

        self.make_cart()

        response = self.client.get(self.url)

        self.assertContains(
            response,
            "Add your delivery address",
        )

        self.assertIsNone(
            response.context["selected_address"]
        )

    def test_only_owned_addresses_displayed(self):

        self.make_cart()

        own_address = self.make_address()

        self.make_address(
            user=self.other_customer,
            full_name="Private Other Customer",
        )

        response = self.client.get(self.url)

        self.assertEqual(
            [
                address.pk
                for address in response.context["addresses"]
            ],
            [own_address.pk],
        )

        self.assertNotContains(
            response,
            "Private Other Customer",
        )

    def test_select_shipping_address(self):

        self.make_cart()

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        response = self.client.post(
            self.url,
            {"address": second.pk},
        )

        self.assertRedirects(
            response,
            self.url,
        )

        self.assertEqual(
            self.client.session[
                CHECKOUT_ADDRESS_SESSION_KEY
            ],
            second.pk,
        )

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertTrue(first.is_default)
        self.assertFalse(second.is_default)

    def test_selected_address_persists(self):

        self.make_cart()

        self.make_address()

        second = self.make_address(
            address_type="work"
        )

        self.client.post(
            self.url,
            {"address": second.pk},
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["selected_address"].pk,
            second.pk,
        )

    def test_other_customer_address_rejected(self):

        self.make_cart()

        address = self.make_address(
            user=self.other_customer
        )

        response = self.client.post(
            self.url,
            {"address": address.pk},
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        self.assertTrue(
            response.context["form"].errors
        )

        self.assertNotIn(
            CHECKOUT_ADDRESS_SESSION_KEY,
            self.client.session,
        )

    def test_invalid_address_rejected(self):

        self.make_cart()

        response = self.client.post(
            self.url,
            {"address": 999999},
        )

        self.assertTrue(
            response.context["form"].errors
        )

    def test_missing_address_rejected(self):

        self.make_cart()

        response = self.client.post(
            self.url,
            {},
        )

        self.assertIn(
            "address",
            response.context["form"].errors,
        )

    def test_deleted_selection_falls_back_to_default(self):

        self.make_cart()

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        self.client.post(
            self.url,
            {"address": second.pk},
        )

        second.delete()

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["selected_address"].pk,
            first.pk,
        )

    def test_foreign_session_address_is_ignored(self):

        self.make_cart()

        own_address = self.make_address()

        foreign_address = self.make_address(
            user=self.other_customer
        )

        session = self.client.session

        session[CHECKOUT_ADDRESS_SESSION_KEY] = (
            foreign_address.pk
        )

        session.save()

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["selected_address"].pk,
            own_address.pk,
        )

    def test_standard_shipping_calculation(self):

        self.make_cart(quantity=2)

        response = self.client.get(self.url)

        summary = response.context["summary"]

        self.assertEqual(
            summary.subtotal,
            Decimal("798.00"),
        )

        self.assertEqual(
            summary.discount,
            Decimal("100.00"),
        )

        self.assertEqual(
            summary.merchandise_total,
            Decimal("698.00"),
        )

        self.assertEqual(
            summary.shipping_charge,
            Decimal("49.00"),
        )

        self.assertEqual(
            summary.total,
            Decimal("747.00"),
        )

    def test_free_shipping_calculation(self):

        self.make_cart(quantity=3)

        response = self.client.get(self.url)

        summary = response.context["summary"]

        self.assertEqual(
            summary.shipping_charge,
            Decimal("0.00"),
        )

        self.assertEqual(
            summary.total,
            Decimal("1047.00"),
        )

        self.assertTrue(
            summary.has_free_shipping
        )

    def test_free_shipping_exact_threshold(self):

        self.assertEqual(
            calculate_shipping(
                Decimal("999.00")
            ),
            Decimal("0.00"),
        )

    def test_shipping_below_threshold(self):

        self.assertEqual(
            calculate_shipping(
                Decimal("998.99")
            ),
            Decimal("49.00"),
        )

    def test_zero_merchandise_shipping(self):

        self.assertEqual(
            calculate_shipping(
                Decimal("0.00")
            ),
            Decimal("0.00"),
        )

    def test_remaining_for_free_shipping(self):

        self.make_cart(quantity=2)

        response = self.client.get(self.url)

        self.assertEqual(
            response.context[
                "summary"
            ].remaining_for_free_shipping,
            Decimal("301.00"),
        )

    @override_settings(
        CHECKOUT_STANDARD_SHIPPING="75.00"
    )
    def test_shipping_configuration(self):

        self.assertEqual(
            calculate_shipping(
                Decimal("500.00")
            ),
            Decimal("75.00"),
        )

    @override_settings(
        CHECKOUT_STANDARD_SHIPPING="-49.00"
    )
    def test_invalid_shipping_configuration(self):

        with self.assertRaises(
            ImproperlyConfigured
        ):

            calculate_shipping(
                Decimal("500.00")
            )

    def test_current_database_price_used(self):

        self.make_cart(quantity=2)

        Product.objects.filter(
            pk=self.product.pk
        ).update(
            offer_price=Decimal("299.00")
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["summary"].total,
            Decimal("647.00"),
        )

    def test_client_price_tampering_ignored(self):

        self.make_cart()

        address = self.make_address()

        self.client.post(
            self.url,
            {
                "address": address.pk,
                "subtotal": "1.00",
                "shipping_charge": "0.00",
                "total": "1.00",
            },
        )

        response = self.client.get(self.url)

        self.assertEqual(
            response.context["summary"].total,
            Decimal("398.00"),
        )

    def test_insufficient_stock_blocks_checkout(self):

        self.make_cart(quantity=2)

        Product.objects.filter(
            pk=self.product.pk
        ).update(
            stock_quantity=1
        )

        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("cart:detail"),
        )

    def test_archived_product_blocks_checkout(self):

        self.make_cart()

        Product.objects.filter(
            pk=self.product.pk
        ).update(
            status="archived"
        )

        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("cart:detail"),
        )

    def test_inactive_category_blocks_checkout(self):

        self.make_cart()

        Category.objects.filter(
            pk=self.category.pk
        ).update(
            is_active=False
        )

        response = self.client.get(self.url)

        self.assertRedirects(
            response,
            reverse("cart:detail"),
        )

    def test_checkout_does_not_deduct_stock(self):

        self.make_cart(quantity=2)

        address = self.make_address()

        self.client.get(self.url)

        self.client.post(
            self.url,
            {"address": address.pk},
        )

        self.product.refresh_from_db()

        self.assertEqual(
            self.product.stock_quantity,
            20,
        )

    def test_checkout_does_not_clear_cart(self):

        cart = self.make_cart(quantity=2)

        address = self.make_address()

        self.client.post(
            self.url,
            {"address": address.pk},
        )

        item = CartItem.objects.get(
            cart=cart
        )

        self.assertEqual(
            item.quantity,
            2,
        )

    def test_checkout_requires_csrf(self):

        self.make_cart()

        address = self.make_address()

        client = Client(
            enforce_csrf_checks=True
        )

        client.force_login(self.customer)

        response = client.post(
            self.url,
            {"address": address.pk},
        )

        self.assertEqual(
            response.status_code,
            403,
        )

    def test_checkout_rejects_put(self):

        self.make_cart()

        response = self.client.put(
            self.url,
            {},
        )

        self.assertEqual(
            response.status_code,
            405,
        )

    def test_checkout_not_cacheable(self):

        self.make_cart()

        response = self.client.get(self.url)

        self.assertIn(
            "no-store",
            response.headers["Cache-Control"],
        )

    def test_create_address_returns_to_checkout(self):

        self.make_cart()

        response = self.client.post(
            reverse("addresses:create"),
            self.address_data(
                return_to="checkout"
            ),
        )

        self.assertRedirects(
            response,
            self.url,
        )

        address = CustomerAddress.objects.get(
            user=self.customer
        )

        self.assertEqual(
            self.client.session[
                CHECKOUT_ADDRESS_SESSION_KEY
            ],
            address.pk,
        )

    def test_normal_address_creation_unchanged(self):

        response = self.client.post(
            reverse("addresses:create"),
            self.address_data(),
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

    def test_external_address_redirect_rejected(self):

        response = self.client.post(
            reverse("addresses:create"),
            self.address_data(
                return_to="https://example.com"
            ),
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

    def test_checkout_address_form_preserves_return(self):

        response = self.client.get(
            reverse("addresses:create"),
            {"return_to": "checkout"},
        )

        self.assertContains(
            response,
            'name="return_to"',
        )

        self.assertTrue(
            response.context["return_to_checkout"]
        )

    def test_guest_cart_login_returns_to_checkout(self):

        self.client.logout()

        self.client.post(
            reverse("cart:add"),
            {
                "product_id": self.product.pk,
                "quantity": 2,
            },
        )

        response = self.client.post(
            reverse("customer:login"),
            {
                "email": self.customer.email,
                "password": self.PASSWORD,
                "next": self.url,
            },
        )

        self.assertRedirects(
            response,
            self.url,
        )

        cart = Cart.objects.get(
            user=self.customer
        )

        self.assertEqual(
            cart.items.get().quantity,
            2,
        )

    def test_payment_button_is_disabled(self):

        self.make_cart()

        self.make_address()

        response = self.client.get(self.url)

        self.assertContains(
            response,
            "Payment processing is not enabled yet.",
        )

        self.assertContains(
            response,
            "disabled",
        )