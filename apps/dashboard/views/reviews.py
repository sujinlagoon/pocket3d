from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_safe

from apps.reviews.constants import ReviewStatus
from apps.reviews.exceptions import ReviewError
from apps.reviews.forms import ReviewModerationForm
from apps.reviews.models import ProductReview
from apps.reviews.selectors import get_review_statistics, get_studio_reviews
from apps.reviews.services import moderate_review

from ..decorators import studio_required


@never_cache
@studio_required
@permission_required("reviews.view_productreview", raise_exception=True)
@require_safe
def review_list(request):
    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    rating = request.GET.get("rating", "")
    reviews = get_studio_reviews(search=search, status=status, rating=rating)
    page_obj = Paginator(reviews, 15).get_page(request.GET.get("page"))
    return render(
        request,
        "dashboard/reviews/list.html",
        {
            "page_title": "Reviews",
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "rating": rating,
            "statuses": ReviewStatus.choices,
            "stats": get_review_statistics(),
        },
    )


@never_cache
@studio_required
@permission_required("reviews.view_productreview", raise_exception=True)
@require_safe
def review_detail(request, pk):
    review = get_object_or_404(
        ProductReview.objects.select_related(
            "product",
            "user",
            "order_item",
            "order_item__order",
            "moderated_by",
            "merchant_responded_by",
        ).prefetch_related("images", "moderation_audits__actor"),
        pk=pk,
    )
    form = ReviewModerationForm(
        initial={
            "moderation_reason": review.moderation_reason,
            "merchant_response": review.merchant_response,
        }
    )
    return render(
        request,
        "dashboard/reviews/detail.html",
        {
            "page_title": f"Review #{review.pk}",
            "review": review,
            "form": form,
            "can_moderate": request.user.has_perm("reviews.change_productreview"),
        },
    )


@never_cache
@studio_required
@permission_required("reviews.change_productreview", raise_exception=True)
@require_POST
def review_moderate(request, pk):
    review = get_object_or_404(ProductReview, pk=pk)
    action = request.POST.get("action", "")
    form = ReviewModerationForm(request.POST)
    if not form.is_valid():
        errors = " ".join(str(err) for errs in form.errors.values() for err in errs)
        messages.error(request, errors)
        return redirect("dashboard:review_detail", pk=review.pk)

    try:
        moderate_review(
            review_id=review.pk,
            actor=request.user,
            action=action,
            moderation_reason=form.cleaned_data["moderation_reason"],
            merchant_response=form.cleaned_data["merchant_response"],
        )
    except ReviewError as exc:
        messages.error(request, str(exc))
    else:
        messages.success(request, "Review moderation updated.")
    return redirect("dashboard:review_detail", pk=review.pk)
