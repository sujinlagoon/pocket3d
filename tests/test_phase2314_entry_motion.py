"""Entry motion is optional presentation: no navigation or checkout dependency."""
from pathlib import Path
from django.conf import settings
from django.test import TestCase
from django.urls import reverse


class EntryMotionTests(TestCase):
    def test_public_pages_include_hidden_nonblocking_loader(self):
        for route in ("storefront:home", "storefront:shop"):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'data-print-loader hidden aria-hidden="true"')
            self.assertContains(response, 'storefront/css/print_loader.css')
            self.assertContains(response, 'storefront/js/print_loader.js')
            self.assertContains(response, 'class="p3d-print-ink"')

    def test_account_and_cart_do_not_include_loader(self):
        for route in ("customer:login", "cart:detail"):
            response = self.client.get(reverse(route))
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, 'data-print-loader')
            self.assertNotContains(response, 'storefront/js/print_loader.js')

    def test_motion_is_responsive_and_reduced_motion_is_respected(self):
        root = Path(settings.BASE_DIR) / "static/storefront/css"
        runway = (root / "home_categories.css").read_text(encoding="utf-8")
        loader = (root / "print_loader.css").read_text(encoding="utf-8")
        self.assertIn("rotate(var(--art-tilt))", runway)
        self.assertIn(":active picture", runway)
        self.assertIn("prefers-reduced-motion: reduce", runway)
        self.assertIn("transform: none !important", runway)
        self.assertIn("pointer-events: none", loader)
        self.assertIn(".p3d-print-loader[hidden]", loader)
        self.assertIn("steps(9, end)", loader)
        self.assertIn("prefers-reduced-motion: reduce", loader)
        self.assertIn("display: none !important", loader)
