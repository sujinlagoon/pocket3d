from django.urls import path

from . import search, seo, views


app_name = "storefront"


urlpatterns = [
    path(
        "sitemap.xml",
        seo.sitemap_xml,
        name="sitemap_xml",
    ),
    path(
        "robots.txt",
        seo.robots_txt,
        name="robots_txt",
    ),

    path(
        "",
        views.home,
        name="home",
    ),

    path("search/suggestions/", search.search_suggestions, name="search_suggestions"),

    path(
        "shop/",
        views.shop,
        name="shop",
    ),

    path(
        "product/<slug:slug>/",
        views.product_detail,
        name="product_detail",
    ),

    path(
        "pages/<slug:slug>/",
        views.cms_page,
        name="cms_page",
    ),

]