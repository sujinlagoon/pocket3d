from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.urls import reverse

from .constants import MAX_ADDRESSES_PER_CUSTOMER

from .forms import CustomerAddressForm

from .models import CustomerAddress

from .selectors import (
    get_customer_addresses,
    get_default_address,
)

from .services import create_address


User = get_user_model()


class AddressTests(TestCase):

    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):

        cls.customer = User.objects.create_user(
            email="addresscustomer@example.com",
            password=cls.PASSWORD,
            first_name="Test",
            last_name="Customer",
            role="customer",
        )

        cls.other_customer = User.objects.create_user(
            email="otheraddress@example.com",
            password=cls.PASSWORD,
            role="customer",
        )

        cls.admin = User.objects.create_superuser(
            email="addressadmin@example.com",
            password=cls.PASSWORD,
        )

    def setUp(self):

        self.client.force_login(
            self.customer
        )

    def address_data(self, **overrides):

        data = {
            "full_name": "Test Customer",
            "phone_number": "9876543210",
            "address_type": "home",
            "address_line_1": "12, Main Road",
            "address_line_2": "Test Street",
            "landmark": "Near Post Office",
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

        return create_address(
            user,
            form,
        )

    def test_empty_address_page(self):

        response = self.client.get(
            reverse("addresses:list")
        )

        self.assertContains(
            response,
            "No saved addresses yet.",
        )

    def test_guest_requires_login(self):

        self.client.logout()

        response = self.client.get(
            reverse("addresses:list")
        )

        self.assertEqual(response.status_code, 302)

        self.assertIn(
            reverse("customer:login"),
            response.url,
        )

    def test_admin_access_rejected(self):

        self.client.force_login(self.admin)

        response = self.client.get(
            reverse("addresses:list")
        )

        self.assertEqual(response.status_code, 403)

    def test_create_page_loads(self):

        response = self.client.get(
            reverse("addresses:create")
        )

        self.assertEqual(response.status_code, 200)

    def test_create_address(self):

        response = self.client.post(
            reverse("addresses:create"),
            self.address_data(),
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

        address = CustomerAddress.objects.get()

        self.assertEqual(
            address.user_id,
            self.customer.pk,
        )

        self.assertEqual(
            address.country,
            "IN",
        )

    def test_first_address_is_default(self):

        address = self.make_address()

        self.assertTrue(address.is_default)

    def test_second_address_not_default(self):

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        first.refresh_from_db()

        self.assertTrue(first.is_default)

        self.assertFalse(second.is_default)

    def test_create_new_default_address(self):

        first = self.make_address()

        second = self.make_address(
            address_type="work",
            make_default="on",
        )

        first.refresh_from_db()

        self.assertFalse(first.is_default)

        self.assertTrue(second.is_default)

    def test_set_default_address(self):

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        response = self.client.post(
            reverse(
                "addresses:set_default",
                args=[second.pk],
            )
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_default_action_requires_post(self):

        address = self.make_address()

        response = self.client.get(
            reverse(
                "addresses:set_default",
                args=[address.pk],
            )
        )

        self.assertEqual(response.status_code, 405)

    def test_update_address(self):

        address = self.make_address()

        response = self.client.post(
            reverse(
                "addresses:update",
                args=[address.pk],
            ),
            self.address_data(
                city="Nagercoil"
            ),
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

        address.refresh_from_db()

        self.assertEqual(
            address.city,
            "Nagercoil",
        )

    def test_edit_preserves_default_address(self):

        address = self.make_address()

        self.client.post(
            reverse(
                "addresses:update",
                args=[address.pk],
            ),
            self.address_data(),
        )

        address.refresh_from_db()

        self.assertTrue(address.is_default)

    def test_edit_can_change_default_address(self):

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        response = self.client.post(
            reverse(
                "addresses:update",
                args=[second.pk],
            ),
            self.address_data(
                address_type="work",
                make_default="on",
            ),
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

        first.refresh_from_db()
        second.refresh_from_db()

        self.assertFalse(first.is_default)
        self.assertTrue(second.is_default)

    def test_delete_confirmation_does_not_delete(self):

        address = self.make_address()

        response = self.client.get(
            reverse(
                "addresses:delete",
                args=[address.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

        self.assertTrue(
            CustomerAddress.objects.filter(
                pk=address.pk
            ).exists()
        )

    def test_delete_non_default_address(self):

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        response = self.client.post(
            reverse(
                "addresses:delete",
                args=[second.pk],
            )
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

        first.refresh_from_db()

        self.assertTrue(first.is_default)

        self.assertFalse(
            CustomerAddress.objects.filter(
                pk=second.pk
            ).exists()
        )

    def test_delete_default_promotes_another(self):

        first = self.make_address()

        second = self.make_address(
            address_type="work"
        )

        self.client.post(
            reverse(
                "addresses:delete",
                args=[first.pk],
            )
        )

        second.refresh_from_db()

        self.assertTrue(second.is_default)

    def test_delete_last_address(self):

        address = self.make_address()

        self.client.post(
            reverse(
                "addresses:delete",
                args=[address.pk],
            )
        )

        self.assertFalse(
            CustomerAddress.objects.filter(
                user=self.customer
            ).exists()
        )

        self.assertIsNone(
            get_default_address(self.customer)
        )

    def test_invalid_phone_rejected(self):

        form = CustomerAddressForm(
            data=self.address_data(
                phone_number="1234567890"
            )
        )

        self.assertFalse(form.is_valid())

        self.assertIn(
            "phone_number",
            form.errors,
        )

    def test_phone_number_normalization(self):

        for number in [
            "+91 98765 43210",
            "09876543210",
            "919876543210",
            "9876543210",
        ]:

            with self.subTest(number=number):

                form = CustomerAddressForm(
                    data=self.address_data(
                        phone_number=number
                    )
                )

                self.assertTrue(
                    form.is_valid(),
                    form.errors,
                )

                self.assertEqual(
                    form.cleaned_data["phone_number"],
                    "9876543210",
                )

    def test_invalid_pincode_rejected(self):

        for pincode in [
            "12345",
            "012345",
            "ABC123",
            "1234567",
        ]:

            with self.subTest(pincode=pincode):

                form = CustomerAddressForm(
                    data=self.address_data(
                        postal_code=pincode
                    )
                )

                self.assertFalse(form.is_valid())

                self.assertIn(
                    "postal_code",
                    form.errors,
                )

    def test_invalid_state_rejected(self):

        form = CustomerAddressForm(
            data=self.address_data(
                state="XX"
            )
        )

        self.assertFalse(form.is_valid())

        self.assertIn(
            "state",
            form.errors,
        )

    def test_required_fields_validation(self):

        form = CustomerAddressForm(
            data=self.address_data(
                full_name="",
                address_line_1="",
                city="",
            )
        )

        self.assertFalse(form.is_valid())

        for field in [
            "full_name",
            "address_line_1",
            "city",
        ]:

            self.assertIn(
                field,
                form.errors,
            )

    def test_address_limit_enforced(self):

        for index in range(
            MAX_ADDRESSES_PER_CUSTOMER
        ):

            self.make_address(
                address_line_1=f"{index}, Main Road"
            )

        response = self.client.post(
            reverse("addresses:create"),
            self.address_data(),
        )

        self.assertContains(
            response,
            "You can save a maximum of",
        )

        self.assertEqual(
            CustomerAddress.objects.filter(
                user=self.customer
            ).count(),
            MAX_ADDRESSES_PER_CUSTOMER,
        )

    def test_other_customer_address_not_listed(self):

        self.make_address(
            user=self.other_customer,
            full_name="Private Other Customer",
        )

        response = self.client.get(
            reverse("addresses:list")
        )

        self.assertNotContains(
            response,
            "Private Other Customer",
        )

        self.assertEqual(
            response.context["address_count"],
            0,
        )

    def test_other_customer_address_edit_rejected(self):

        address = self.make_address(
            user=self.other_customer
        )

        url = reverse(
            "addresses:update",
            args=[address.pk],
        )

        self.assertEqual(
            self.client.get(url).status_code,
            404,
        )

        self.assertEqual(
            self.client.post(
                url,
                self.address_data(city="Changed"),
            ).status_code,
            404,
        )

        address.refresh_from_db()

        self.assertEqual(
            address.city,
            "Colachel",
        )

    def test_other_customer_address_delete_rejected(self):

        address = self.make_address(
            user=self.other_customer
        )

        url = reverse(
            "addresses:delete",
            args=[address.pk],
        )

        self.assertEqual(
            self.client.get(url).status_code,
            404,
        )

        self.assertEqual(
            self.client.post(url).status_code,
            404,
        )

        self.assertTrue(
            CustomerAddress.objects.filter(
                pk=address.pk
            ).exists()
        )

    def test_other_customer_default_action_rejected(self):

        address = self.make_address(
            user=self.other_customer
        )

        response = self.client.post(
            reverse(
                "addresses:set_default",
                args=[address.pk],
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_owner_and_country_tampering_ignored(self):

        response = self.client.post(
            reverse("addresses:create"),
            self.address_data(
                user=self.other_customer.pk,
                country="US",
                default_owner=self.other_customer.pk,
            ),
        )

        self.assertRedirects(
            response,
            reverse("addresses:list"),
        )

        address = CustomerAddress.objects.get()

        self.assertEqual(
            address.user_id,
            self.customer.pk,
        )

        self.assertEqual(
            address.default_owner,
            self.customer.pk,
        )

        self.assertEqual(
            address.country,
            "IN",
        )

    def test_address_mutations_require_csrf(self):

        address = self.make_address()

        client = Client(
            enforce_csrf_checks=True
        )

        client.force_login(self.customer)

        urls = [
            reverse("addresses:create"),
            reverse(
                "addresses:update",
                args=[address.pk],
            ),
            reverse(
                "addresses:delete",
                args=[address.pk],
            ),
            reverse(
                "addresses:set_default",
                args=[address.pk],
            ),
        ]

        for url in urls:

            with self.subTest(url=url):

                response = client.post(
                    url,
                    self.address_data(),
                )

                self.assertEqual(
                    response.status_code,
                    403,
                )

    def test_database_prevents_two_defaults(self):

        self.make_address()

        second = self.make_address(
            address_type="work"
        )

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                CustomerAddress.objects.filter(
                    pk=second.pk
                ).update(
                    default_owner=self.customer.pk
                )

    def test_database_rejects_wrong_default_owner(self):

        address = self.make_address()

        with self.assertRaises(IntegrityError):

            with transaction.atomic():

                CustomerAddress.objects.filter(
                    pk=address.pk
                ).update(
                    default_owner=self.other_customer.pk
                )

    def test_default_address_selector(self):

        address = self.make_address()

        self.assertEqual(
            get_default_address(
                self.customer
            ).pk,
            address.pk,
        )

    def test_default_address_displayed_first(self):

        first = self.make_address()

        self.make_address(
            address_type="work"
        )

        addresses = list(
            get_customer_addresses(
                self.customer
            )
        )

        self.assertEqual(
            addresses[0].pk,
            first.pk,
        )

    def test_address_persists_across_sessions(self):

        self.make_address()

        another_client = Client()

        another_client.force_login(
            self.customer
        )

        response = another_client.get(
            reverse("addresses:list")
        )

        self.assertEqual(
            response.context["address_count"],
            1,
        )

    def test_account_dashboard_address_link(self):

        response = self.client.get(
            reverse("customer:dashboard")
        )

        self.assertContains(
            response,
            reverse("addresses:list"),
        )

    def test_address_page_not_cacheable(self):

        response = self.client.get(
            reverse("addresses:list")
        )

        self.assertIn(
            "no-store",
            response.headers["Cache-Control"],
        )