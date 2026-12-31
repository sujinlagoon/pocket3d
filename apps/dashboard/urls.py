from django.urls import path

from .views.auth import login_view, logout_view
from .views.overview import overview_view
from apps.dashboard.views import products, product_import, variant_import
from apps.business_hub import views as business_views
from apps.business_hub import wholesale_views, tracker_views

from .views.categories import (
    category_list,
    category_create,
    category_update,
    category_delete,
)


app_name = "dashboard"


urlpatterns = [
    path("", overview_view, name="overview"),
    path("login/", login_view, name="login"),
    path("logout/", logout_view, name="logout"),

    # Categories
    path(
        "categories/",
        category_list,
        name="category_list",
    ),
    path(
        "categories/create/",
        category_create,
        name="category_create",
    ),
    path(
        "categories/<int:pk>/edit/",
        category_update,
        name="category_update",
    ),
    path(
        "categories/<int:pk>/delete/",
        category_delete,
        name="category_delete",
    ),
]

# products
urlpatterns += [

    path(
        "products/",
        products.product_list,
        name="product_list",
    ),

    path(
        "products/create/",
        products.product_create,
        name="product_create",
    ),

    path("products/import/", product_import.product_import, name="product_import"),
    path("products/import/template/<str:kind>/", product_import.product_import_template, name="product_import_template"),
    path("products/variants/import/", variant_import.variant_import, name="variant_import"),
    path("products/variants/import/<str:kind>/", variant_import.variant_download, name="variant_download"),


    path(
        "products/<int:pk>/",
        products.product_manage,
        name="product_manage",
    ),

    path(
        "products/<int:pk>/edit/",
        products.product_update,
        name="product_update",
    ),

    path(
        "products/<int:pk>/archive/",
        products.product_archive,
        name="product_archive",
    ),

    path(
        "products/<int:pk>/delete/",
        products.product_delete,
        name="product_delete",
    ),

    path(
        "products/<int:pk>/images/upload/",
        products.product_image_upload,
        name="product_image_upload",
    ),

    path(
        "products/<int:pk>/images/<int:image_pk>/edit/",
        products.product_image_update,
        name="product_image_update",
    ),

    path(
        "products/<int:pk>/images/<int:image_pk>/delete/",
        products.product_image_delete,
        name="product_image_delete",
    ),

    path(
        "products/<int:pk>/variants/create/",
        products.product_variant_create,
        name="product_variant_create",
    ),

    path(
        "products/<int:pk>/variants/<int:variant_pk>/edit/",
        products.product_variant_update,
        name="product_variant_update",
    ),

    path(
        "products/<int:pk>/variants/<int:variant_pk>/disable/",
        products.product_variant_disable,
        name="product_variant_disable",
    ),

    path(
        "products/<int:pk>/print/",
        products.product_print_edit,
        name="product_print_edit",
    ),

]
from .views.analytics import analytics
from .views import accounts, cms, notifications, promotions, reviews

urlpatterns += [
    path("analytics/", analytics, name="analytics"),

    # Customer & Staff Management
    path("customers/", accounts.customer_list, name="customer_list"),
    path("customers/<int:pk>/", accounts.customer_detail, name="customer_detail"),
    path("customers/<int:pk>/toggle/", accounts.customer_toggle, name="customer_toggle"),
    path("staff/", accounts.staff_list, name="staff_list"),
    path("staff/create/", accounts.staff_create, name="staff_create"),
    path("staff/<int:pk>/", accounts.staff_detail, name="staff_detail"),
    path("staff/<int:pk>/edit/", accounts.staff_update, name="staff_update"),
    path("staff/<int:pk>/toggle/", accounts.staff_toggle, name="staff_toggle"),
    path("staff/<int:pk>/resend-setup/", accounts.staff_resend_setup, name="staff_resend_setup"),
    path("setup-password/<uidb64>/<token>/", accounts.staff_setup_password, name="staff_setup_password"),
    path("groups/", accounts.group_list, name="group_list"),
    path("groups/create/", accounts.group_create, name="group_create"),
    path("groups/<int:pk>/edit/", accounts.group_update, name="group_update"),
    path("account-audit/", accounts.account_audit_list, name="account_audit_list"),

    # Notifications & Email Administration
    path("notifications/", notifications.staff_notifications, name="staff_notifications"),
    path("notifications/<int:pk>/read/", notifications.staff_notification_read, name="staff_notification_read"),
    path("notifications/read-all/", notifications.staff_notification_read_all, name="staff_notification_read_all"),
    path("notifications/emails/", notifications.email_log_list, name="email_log_list"),
    path("notifications/emails/<int:pk>/", notifications.email_log_detail, name="email_log_detail"),
    path("notifications/emails/<int:pk>/retry/", notifications.email_log_retry, name="email_log_retry"),

    # Reviews
    path("reviews/", reviews.review_list, name="review_list"),
    path("reviews/<int:pk>/", reviews.review_detail, name="review_detail"),
    path("reviews/<int:pk>/moderate/", reviews.review_moderate, name="review_moderate"),

    # Coupons
    path("coupons/", promotions.coupon_list, name="coupon_list"),
    path("coupons/create/", promotions.coupon_create, name="coupon_create"),
    path("coupons/<int:pk>/", promotions.coupon_detail, name="coupon_detail"),
    path("coupons/<int:pk>/edit/", promotions.coupon_update, name="coupon_update"),
    path("coupons/<int:pk>/toggle/", promotions.coupon_toggle, name="coupon_toggle"),
    path("coupons/<int:pk>/delete/", promotions.coupon_delete, name="coupon_delete"),

    # Banners
    path("banners/", promotions.banner_list, name="banner_list"),
    path("banners/create/", promotions.banner_create, name="banner_create"),
    path("banners/<int:pk>/edit/", promotions.banner_update, name="banner_update"),
    path("banners/<int:pk>/toggle/", promotions.banner_toggle, name="banner_toggle"),
    path("banners/<int:pk>/delete/", promotions.banner_delete, name="banner_delete"),

    # CMS, Business Settings, GST & Legal
    path("settings/business/", cms.business_settings_view, name="business_settings"),
    path("settings/contact/", cms.public_contact_view, name="public_contact"),
    path("settings/branding/", cms.branding_settings_view, name="branding_settings"),
    path("settings/tax/", cms.tax_settings_view, name="tax_settings"),
    path("cms/pages/", cms.cms_page_list, name="cms_page_list"),
    path("cms/pages/create/", cms.cms_page_create, name="cms_page_create"),
    path("cms/pages/<int:pk>/edit/", cms.cms_page_update, name="cms_page_update"),
    path("cms/pages/<int:pk>/toggle/", cms.cms_page_toggle_status, name="cms_page_toggle_status"),
    path("cms/legal-acceptances/", cms.legal_acceptance_list, name="legal_acceptances"),
]

# Private Business Hub (Phase 23.1)
urlpatterns += [
    path("business/costing/", business_views.costing_list, name="business_cost_list"),
    path("business/costing/<int:product_pk>/", business_views.costing_detail, name="business_cost_detail"),
    path("business/costing/<int:product_pk>/variants/<int:variant_pk>/", business_views.costing_detail, name="business_cost_variant"),
]

# Private shop supply and collections
urlpatterns += [
    path("business/legacy/", wholesale_views.overview, name="business_hub"),
    path("business/legacy/shops/add/", wholesale_views.partner_form, name="business_partner_add"),
    path("business/legacy/shops/<int:pk>/", wholesale_views.partner_detail, name="business_partner"),
    path("business/legacy/shops/<int:pk>/edit/", wholesale_views.partner_form, name="business_partner_edit"),
    path("business/legacy/shops/<int:pk>/rates/<int:rate_pk>/remove/", wholesale_views.remove_rate, name="business_rate_remove"),
    path("business/legacy/rate-preview/", wholesale_views.rate_preview, name="business_rate_preview"),
    path("business/legacy/supplies/", wholesale_views.supply_list, name="business_supplies"),
    path("business/legacy/supplies/new/", wholesale_views.supply_create, name="business_supply_create"),
    path("business/legacy/supplies/<int:pk>/", wholesale_views.supply_detail, name="business_supply"),
    path("business/legacy/supplies/<int:pk>/print/", wholesale_views.printable, name="business_supply_print"),
]

# Shop Supply Tracker — normal Studio workflow
urlpatterns += [
    path("business/", tracker_views.overview, name="tracker_home"),
    path("business/shops/add/", tracker_views.shop_form, name="tracker_shop_add"),
    path("business/shops/<int:pk>/", tracker_views.shop, name="tracker_shop"),
    path("business/shops/<int:pk>/edit/", tracker_views.shop_form, name="tracker_shop_edit"),
    path("business/shops/<int:pk>/remove/", tracker_views.shop_remove, name="tracker_shop_remove"),
    path("business/supplies/new/", tracker_views.new_delivery, name="tracker_delivery"),
    path("business/supplies/<int:pk>/", tracker_views.delivery_detail, name="tracker_record"),
]

# Private manual cash ledger (no order/payment integration).
from apps.business_hub import finance_views

urlpatterns += [
    path("business/finance/", finance_views.overview, name="finance_home"),
    path("business/finance/new/<str:kind>/", finance_views.create, name="finance_create"),
    path("business/finance/export/", finance_views.export, name="finance_export"),
    path("business/finance/<int:pk>/", finance_views.detail, name="finance_detail"),
    path("business/finance/<int:pk>/receipt/", finance_views.receipt, name="finance_receipt"),
    path("business/finance/<int:pk>/void/", finance_views.void, name="finance_void"),
]
