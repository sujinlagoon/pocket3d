"""Phase 21.1 targeted cache isolation, authentication and asset regressions."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
import os

from django.core.cache import cache
from django.core.management import call_command
from django.contrib.staticfiles.storage import staticfiles_storage
from django.db import DatabaseError, close_old_connections, connections
from django.test import (
    Client, RequestFactory, SimpleTestCase, TestCase, TransactionTestCase,
    override_settings, skipUnlessDBFeature,
)
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import LoginRateLimitBucket
from apps.accounts.rate_limit import (
    _client_identity, clear_login_failures, reserve_login_attempt,
)
from apps.cart.constants import CART_SESSION_KEY
from apps.cart.models import Cart, CartItem
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product
from apps.cms.constants import CmsPageStatus
from apps.cms.models import BusinessSettings, CmsPage
from apps.cms.sanitizer import get_cached_sanitized_cms_html
from apps.cms.signals import CMS_NAV_CACHE_KEY, PUBLIC_SETTINGS_CACHE_KEY


class Phase211CmsIsolationTests(TestCase):
    def setUp(self):
        self.faq = CmsPage.objects.get(slug="faq")
        self.faq.status = CmsPageStatus.PUBLISHED
        self.faq.content = "<p>Fresh FAQ</p>"
        self.faq.save()
        self.addCleanup(cache.clear)

    def test_two_guests_receive_their_own_cart_and_no_public_html_cache(self):
        cat = Category.objects.create(name="Cache test", slug="cache-test", is_active=True)
        prod = Product.objects.create(
            category=cat, name="Cache test item", slug="cache-test-item", sku="CACHE-211",
            price="100.00", stock_quantity=10, status=ProductStatus.ACTIVE,
        )
        cart = Cart.objects.create(guest_token=uuid4())
        CartItem.objects.create(cart=cart, product=prod, quantity=3)
        a, b = Client(), Client()
        session = a.session
        session[CART_SESSION_KEY] = str(cart.guest_token)
        session.save()
        for client, expected in ((a, 3), (b, 0), (a, 3)):
            response = client.get(self.faq.get_absolute_url())
            self.assertContains(response, f'<span data-cart-count>{expected}</span>')
            self.assertContains(response, "Fresh FAQ")
            self.assertIn("private", response["Cache-Control"])
            self.assertIn("no-store", response["Cache-Control"])

    def test_changed_and_unpublished_content_never_uses_old_html(self):
        self.assertContains(self.client.get(self.faq.get_absolute_url()), "Fresh FAQ")
        # Even stale legacy full-page keys must not be read.
        cache.set("pocket3d:cms:page:faq", "<p>Wrong cached HTML</p>", 300)
        CmsPage.objects.filter(pk=self.faq.pk).update(content="<p>New FAQ</p>")
        response = self.client.get(self.faq.get_absolute_url())
        self.assertContains(response, "New FAQ")
        self.assertNotContains(response, "Wrong cached HTML")
        CmsPage.objects.filter(pk=self.faq.pk).update(status=CmsPageStatus.DRAFT)
        self.assertEqual(Client().get(self.faq.get_absolute_url()).status_code, 404)
        sitemap = self.client.get(reverse("storefront:sitemap_xml"))
        self.assertNotContains(sitemap, "/pages/faq/")

    def test_branding_and_navigation_ignore_stale_worker_cache(self):
        business = BusinessSettings.objects.order_by("pk").first()
        if business is None:
            business = BusinessSettings.objects.create(store_name="OldBrand", currency="INR")
        cache.set(PUBLIC_SETTINGS_CACHE_KEY, business, 300)
        cache.set(CMS_NAV_CACHE_KEY, (None, [], []), 300)
        BusinessSettings.objects.filter(pk=business.pk).update(store_name="FreshBrand211")
        CmsPage.objects.filter(pk=self.faq.pk).update(show_in_footer=True, title="Fresh FAQ 211")
        response = self.client.get(self.faq.get_absolute_url())
        self.assertContains(response, "FreshBrand211")
        self.assertContains(response, "Fresh FAQ 211")


@override_settings(
    LOGIN_RATE_LIMIT_MAX_ATTEMPTS=5,
    LOGIN_RATE_LIMIT_WINDOW_SECONDS=300,
    LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS=100,
    LOGIN_RATE_LIMIT_TRUSTED_PROXIES=[],
)
class Phase211RateLimitTests(TestCase):
    def setUp(self):
        self.req = RequestFactory().post("/account/login/", REMOTE_ADDR="192.0.2.22")

    def test_exact_limit_shared_by_requests_and_expiry(self):
        for _ in range(5):
            self.assertIsNotNone(reserve_login_attempt(self.req, "customer", "client@example.com"))
        other_request = RequestFactory().post("/account/login/", REMOTE_ADDR="192.0.2.22")
        self.assertIsNone(reserve_login_attempt(other_request, "customer", "CLIENT@example.com"))
        self.assertIsNotNone(reserve_login_attempt(other_request, "studio", "client@example.com"))
        LoginRateLimitBucket.objects.all().update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertIsNotNone(reserve_login_attempt(other_request, "customer", "client@example.com"))

    def test_success_clears_only_account_bucket_and_no_plaintext(self):
        reservation = reserve_login_attempt(self.req, "customer", "private@example.com")
        self.assertIsNotNone(reservation)
        self.assertEqual(LoginRateLimitBucket.objects.count(), 2)
        for key in LoginRateLimitBucket.objects.values_list("key", flat=True):
            self.assertRegex(key, r"^[0-9a-f]{64}$")
        clear_login_failures(reservation)
        self.assertEqual(LoginRateLimitBucket.objects.count(), 1)
        self.assertIsNotNone(reserve_login_attempt(self.req, "customer", "private@example.com"))

    @override_settings(LOGIN_RATE_LIMIT_IP_MAX_ATTEMPTS=5)
    def test_ip_cap_covers_rotating_identifiers_when_peer_known(self):
        for i in range(5):
            self.assertIsNotNone(reserve_login_attempt(self.req, "customer", f"user{i}@example.com"))
        self.assertIsNone(reserve_login_attempt(self.req, "customer", "different@example.com"))

    def test_unavailable_database_does_not_allow_password_attempt(self):
        with patch("apps.accounts.rate_limit._prune_expired", side_effect=DatabaseError("test unavailable")):
            with self.assertLogs("apps.accounts.rate_limit", level="WARNING"):
                self.assertIsNone(reserve_login_attempt(self.req, "customer", "test@example.com"))


class Phase211RateLimitConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    @override_settings(LOGIN_RATE_LIMIT_MAX_ATTEMPTS=5, LOGIN_RATE_LIMIT_WINDOW_SECONDS=300)
    def test_concurrent_password_attempts_cannot_exceed_limit(self):
        def attempt(_):
            close_old_connections()
            try:
                request = RequestFactory().post("/account/login/", REMOTE_ADDR="127.0.0.1")
                return reserve_login_attempt(request, "customer", "concurrent@example.com") is not None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=4) as pool:
            allowed = list(pool.map(attempt, range(8)))
        self.assertEqual(sum(allowed), 5)
        self.assertEqual(LoginRateLimitBucket.objects.get().attempts, 5)


class Phase211PureAndStaticTests(SimpleTestCase):
    @override_settings(LOGIN_RATE_LIMIT_TRUSTED_PROXIES=[])
    def test_forwarded_headers_are_not_trusted_by_default(self):
        request = RequestFactory().post("/", REMOTE_ADDR="127.0.0.1",
                                        HTTP_X_REAL_IP="192.0.2.7", HTTP_X_FORWARDED_FOR="192.0.2.8")
        self.assertEqual(_client_identity(request), ("127.0.0.1", False))

    @override_settings(LOGIN_RATE_LIMIT_TRUSTED_PROXIES=["127.0.0.1"])
    def test_only_exact_trusted_proxy_can_supply_real_ip(self):
        good = RequestFactory().post("/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="192.0.2.7")
        self.assertEqual(_client_identity(good), ("192.0.2.7", True))
        bad = RequestFactory().post("/", REMOTE_ADDR="192.0.2.9", HTTP_X_REAL_IP="192.0.2.7")
        self.assertEqual(_client_identity(bad), ("192.0.2.9", True))
        malformed = RequestFactory().post("/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="192.0.2.7, 192.0.2.8")
        self.assertEqual(_client_identity(malformed), ("127.0.0.1", False))

    def test_content_cache_sanitizes_and_is_keyed_by_content(self):
        self.assertEqual(get_cached_sanitized_cms_html("<p>One</p><script>bad()</script>"), "<p>One</p>")
        self.assertEqual(get_cached_sanitized_cms_html("<p>Two</p>"), "<p>Two</p>")

    def test_manifest_changes_asset_url_without_mutating_sources(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            source.mkdir()
            asset = source / "phase211.css"
            asset.write_text("body{color:red}", encoding="utf-8")
            collected = Path(tmp) / "collected"
            with override_settings(
                DEBUG=False, STATIC_URL="/static/", STATIC_ROOT=collected,
                STATICFILES_DIRS=[source],
                STATICFILES_FINDERS=["django.contrib.staticfiles.finders.FileSystemFinder"],
                STORAGES={
                    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.ManifestStaticFilesStorage"},
                },
            ):
                call_command("collectstatic", interactive=False, verbosity=0)
                first = staticfiles_storage.url("phase211.css")
                self.assertRegex(first, r"^/static/phase211\.[a-f0-9]{12}\.css$")
                self.assertEqual(asset.read_text(encoding="utf-8"), "body{color:red}")
                asset.write_text("body{color:blue}", encoding="utf-8")
                # Avoid the copy command's one-second timestamp resolution.
                newer = timezone.now().timestamp() + 3
                os.utime(asset, (newer, newer))
                # A new command invocation in production reloads its manifest;
                # reset the in-process instance here between collections.
                call_command("collectstatic", interactive=False, verbosity=0)
                second = staticfiles_storage.url("phase211.css")
                self.assertNotEqual(first, second)
                self.assertEqual(asset.read_text(encoding="utf-8"), "body{color:blue}")
