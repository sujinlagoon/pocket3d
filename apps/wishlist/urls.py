from django.urls import path

from . import views


app_name = "wishlist"


urlpatterns = [

    path(
        "",
        views.wishlist_detail,
        name="detail",
    ),

    path(
        "<int:product_id>/add/",
        views.wishlist_add,
        name="add",
    ),

    path(
        "<int:product_id>/remove/",
        views.wishlist_remove,
        name="remove",
    ),

    path(
        "<int:product_id>/move/",
        views.wishlist_move,
        name="move",
    ),
]