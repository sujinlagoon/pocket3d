from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.cart.session import is_customer_user
from core.images import optimize_field_for_context, schedule_media_cleanup

from .constants import (
    MAX_RATING,
    MAX_REVIEW_IMAGES,
    MIN_RATING,
    ReviewAuditAction,
    ReviewStatus,
)
from .exceptions import (
    DuplicateReviewError,
    ReviewEligibilityError,
    ReviewModerationError,
    ReviewOwnershipError,
)
from .models import ProductReview, ReviewImage, ReviewModerationAudit
from .selectors import get_qualifying_order_item

User = get_user_model()


def _lock_customer(user):
    if not is_customer_user(user):
        raise ReviewEligibilityError("Only active customer accounts can submit product reviews.")
    locked = User.objects.select_for_update().filter(pk=user.pk).first()
    if locked is None or not is_customer_user(locked):
        raise ReviewEligibilityError("Customer account is unavailable.")
    return locked


def _save_review_images(review, images, start_order=0):
    if not images:
        return []
    stored_files = []
    created = []
    try:
        for idx, image in enumerate(images):
            instance = ReviewImage(review=review, sort_order=start_order + idx)
            instance.image.save(image.name, image, save=False)
            stored_files.append((instance.image.storage, instance.image.name))
            instance.save()
            created.append(instance)
            transaction.on_commit(
                lambda f=instance.image: optimize_field_for_context(f, "review"),
                robust=True,
            )
    except Exception:
        for storage, name in stored_files:
            storage.delete(name)
        raise
    return created


@transaction.atomic
def create_review(*, user, product, rating, title, description, images=None):
    user = _lock_customer(user)
    if not isinstance(rating, int) or isinstance(rating, bool) or not (MIN_RATING <= rating <= MAX_RATING):
        raise ReviewEligibilityError("Rating must be between 1 and 5.")

    if ProductReview.objects.filter(user=user, product=product).exists():
        raise DuplicateReviewError("You have already reviewed this product.")

    order_item = get_qualifying_order_item(user, product)
    if order_item is None:
        raise ReviewEligibilityError(
            "Only customers with a delivered purchase of this product can write a review."
        )

    images = images or []
    if len(images) > MAX_REVIEW_IMAGES:
        raise ReviewEligibilityError(f"Upload at most {MAX_REVIEW_IMAGES} images.")

    try:
        review = ProductReview(
            product=product,
            user=user,
            order_item=order_item,
            rating=rating,
            title=title,
            description=description,
            is_verified_purchase=True,
            status=ReviewStatus.PENDING,
        )
        review.full_clean()
        review.save()
    except IntegrityError as exc:
        raise DuplicateReviewError("You have already reviewed this product.") from exc

    _save_review_images(review, images, start_order=0)
    return review


@transaction.atomic
def update_customer_review(
    *,
    user,
    review_id,
    rating,
    title,
    description,
    images=None,
    remove_image_ids=None,
):
    user = _lock_customer(user)
    review = ProductReview.objects.select_for_update().filter(pk=review_id).first()
    if review is None or review.user_id != user.pk:
        raise ReviewOwnershipError("Review not found.")

    if not review.can_customer_edit:
        raise ReviewModerationError(
            "Rejected reviews cannot be edited. Contact support if you need assistance."
        )

    remove_ids = set(remove_image_ids or [])
    existing_images = list(review.images.all())
    kept_images = [img for img in existing_images if img.pk not in remove_ids]
    images = images or []
    if len(kept_images) + len(images) > MAX_REVIEW_IMAGES:
        raise ReviewEligibilityError(
            f"A review can include at most {MAX_REVIEW_IMAGES} images."
        )

    previous_status = review.status
    review.rating = rating
    review.title = title
    review.description = description
    review.customer_edited_at = timezone.now()
    if previous_status == ReviewStatus.APPROVED:
        review.status = ReviewStatus.PENDING

    review.full_clean()
    review.save(
        update_fields=[
            "rating",
            "title",
            "description",
            "customer_edited_at",
            "status",
            "updated_at",
        ]
    )

    if previous_status == ReviewStatus.APPROVED:
        ReviewModerationAudit.objects.create(
            review=review,
            actor=user,
            action=ReviewAuditAction.CUSTOMER_EDITED,
            previous_status=previous_status,
            new_status=ReviewStatus.PENDING,
            reason="Customer edited approved review; queued for re-moderation.",
        )

    for img in existing_images:
        if img.pk in remove_ids:
            storage = img.image.storage
            filename = img.image.name
            img.delete()
            if filename:
                schedule_media_cleanup(filename, storage=storage, delete_master=True)

    next_order = max((img.sort_order for img in kept_images), default=-1) + 1
    _save_review_images(review, images, start_order=next_order)
    return review


@transaction.atomic
def moderate_review(
    *,
    review_id,
    actor,
    action,
    moderation_reason="",
    merchant_response=None,
):
    review = ProductReview.objects.select_for_update().get(pk=review_id)
    previous_status = review.status
    reason = (moderation_reason or "").strip()
    now = timezone.now()

    if action == "approve":
        review.status = ReviewStatus.APPROVED
        review.moderated_by = actor
        review.moderated_at = now
        review.moderation_reason = reason
        audit_action = ReviewAuditAction.APPROVED
    elif action == "reject":
        if not reason:
            raise ReviewModerationError(
                "Please provide a moderation reason when rejecting a review."
            )
        review.status = ReviewStatus.REJECTED
        review.moderated_by = actor
        review.moderated_at = now
        review.moderation_reason = reason
        audit_action = ReviewAuditAction.REJECTED
    elif action == "respond":
        audit_action = ReviewAuditAction.RESPONSE_UPDATED
    else:
        raise ReviewModerationError("Unsupported moderation action.")

    update_fields = [
        "status",
        "moderated_by",
        "moderated_at",
        "moderation_reason",
        "updated_at",
    ]
    if merchant_response is not None:
        cleaned_resp = merchant_response.strip()
        if cleaned_resp != review.merchant_response:
            review.merchant_response = cleaned_resp
            review.merchant_responded_by = actor if cleaned_resp else None
            review.merchant_responded_at = now if cleaned_resp else None
            update_fields.extend(
                [
                    "merchant_response",
                    "merchant_responded_by",
                    "merchant_responded_at",
                ]
            )

    review.save(update_fields=update_fields)
    ReviewModerationAudit.objects.create(
        review=review,
        actor=actor,
        action=audit_action,
        previous_status=previous_status,
        new_status=review.status,
        reason=reason,
        merchant_response_snapshot=review.merchant_response,
    )
    return review
