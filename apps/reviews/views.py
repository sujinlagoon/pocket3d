from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.accounts.customer_decorators import customer_required
from apps.catalog.models import Product

from .exceptions import ReviewError
from .forms import ProductReviewForm
from .models import ProductReview
from .selectors import get_customer_reviews
from .services import create_review, update_customer_review


def _product_review_redirect(product):
    return redirect(
        reverse("storefront:product_detail", args=[product.slug]) + "#reviews"
    )


@never_cache
@customer_required
@require_POST
def submit_review(request, product_id):
    product = get_object_or_404(Product, pk=product_id)
    form = ProductReviewForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = " ".join(str(err) for errs in form.errors.values() for err in errs)
        messages.error(request, errors)
        return _product_review_redirect(product)

    try:
        create_review(
            user=request.user,
            product=product,
            rating=form.cleaned_data["rating"],
            title=form.cleaned_data["title"],
            description=form.cleaned_data["description"],
            images=form.cleaned_data["images"],
        )
    except ReviewError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(
            request,
            "Thank you! Your review has been submitted and is pending moderation.",
        )
    return _product_review_redirect(product)


@never_cache
@customer_required
@require_POST
def edit_review(request, review_id):
    review = get_object_or_404(
        ProductReview.objects.select_related("product"),
        pk=review_id,
        user=request.user,
    )
    form = ProductReviewForm(request.POST, request.FILES)
    if not form.is_valid():
        errors = " ".join(str(err) for errs in form.errors.values() for err in errs)
        messages.error(request, errors)
        if request.POST.get("return_to") == "my_reviews":
            return redirect("reviews:my_reviews")
        return _product_review_redirect(review.product)

    remove_ids = []
    for raw_id in request.POST.getlist("remove_images"):
        if str(raw_id).isdigit():
            remove_ids.append(int(raw_id))

    try:
        updated = update_customer_review(
            user=request.user,
            review_id=review.pk,
            rating=form.cleaned_data["rating"],
            title=form.cleaned_data["title"],
            description=form.cleaned_data["description"],
            images=form.cleaned_data["images"],
            remove_image_ids=remove_ids,
        )
    except ReviewError as exc:
        messages.error(request, str(exc))
    else:
        if updated.status == "pending":
            messages.success(request, "Your updated review is pending moderation.")
        else:
            messages.success(request, "Your review has been updated.")

    if request.POST.get("return_to") == "my_reviews":
        return redirect("reviews:my_reviews")
    return _product_review_redirect(review.product)


@never_cache
@customer_required
@require_safe
def my_reviews(request):
    reviews = get_customer_reviews(request.user)
    page_obj = Paginator(reviews, 10).get_page(request.GET.get("page"))
    for rev in page_obj:
        if rev.can_customer_edit:
            rev.edit_form = ProductReviewForm(
                initial={
                    "rating": rev.rating,
                    "title": rev.title,
                    "description": rev.description,
                }
            )
        else:
            rev.edit_form = None
    return render(
        request,
        "storefront/reviews/my_reviews.html",
        {"page_obj": page_obj},
    )
