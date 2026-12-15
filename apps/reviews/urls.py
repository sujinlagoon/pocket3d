from django.urls import path
from . import views

app_name = "reviews"

urlpatterns = [
    path("my/", views.my_reviews, name="my_reviews"),
    path("product/<int:product_id>/submit/", views.submit_review, name="submit"),
    path("<int:review_id>/edit/", views.edit_review, name="edit"),
]
