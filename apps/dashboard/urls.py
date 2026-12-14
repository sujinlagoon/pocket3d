from django.urls import path

from .views.auth import login_view, logout_view
from .views.overview import overview_view
from apps.dashboard.views import products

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
urlpatterns += [path("analytics/", analytics, name="analytics")]
