from types import SimpleNamespace
from django.template.loader import render_to_string
from django.test import SimpleTestCase
from django.urls import reverse


class RefundNavigationTests(SimpleTestCase):
    def render_sidebar(self, allowed, url_name):
        return render_to_string('dashboard/components/sidebar.html', {
            'perms': {'orders': {'view_order': allowed}},
            'request': SimpleNamespace(resolver_match=SimpleNamespace(
                namespace='studio_orders', url_name=url_name)),
        })

    def test_refunds_active_once(self):
        html = self.render_sidebar(True, 'refund_list')
        self.assertEqual(html.count('href="' + reverse('studio_orders:refund_list') + '"'), 1)
        self.assertIn('class="nav-link active">Refunds</a>', html)
        self.assertNotIn('class="nav-link active">Orders</a>', html)

    def test_orders_active(self):
        html = self.render_sidebar(True, 'list')
        self.assertIn('class="nav-link active">Orders</a>', html)
        self.assertNotIn('class="nav-link active">Refunds</a>', html)

    def test_no_permission(self):
        self.assertNotIn(reverse('studio_orders:refund_list'), self.render_sidebar(False, 'list'))
