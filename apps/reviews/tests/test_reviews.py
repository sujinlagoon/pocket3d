from decimal import Decimal
from io import BytesIO
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from apps.addresses.models import CustomerAddress
from apps.cart.models import Cart
from apps.cart.services import add_to_cart
from apps.catalog.constants import ProductStatus
from apps.catalog.models import Category, Product
from apps.orders.constants import InventoryStatus, OrderStatus, PaymentStatus
from apps.orders.models import Order, OrderItem
from apps.orders.services import create_order
from apps.reviews.constants import ReviewStatus
from apps.reviews.exceptions import (
    DuplicateReviewError,
    ReviewEligibilityError,
    ReviewModerationError,
    ReviewOwnershipError,
)
from apps.reviews.forms import ProductReviewForm
from apps.reviews.models import ProductReview, ReviewImage, ReviewModerationAudit
from apps.reviews.selectors import get_product_rating_summary
from apps.reviews.services import create_review, moderate_review, update_customer_review

User = get_user_model()


def make_image_bytes(fmt="PNG", size=(100, 100)):
    buf = BytesIO()
    Image.new("RGB", size, color=(255, 107, 53)).save(buf, format=fmt)
    return buf.getvalue()


class ReviewBackendTests(TestCase):
    PASSWORD = "StrongPocket3D!2026"

    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create_user(
            email="rev-buyer@example.com",
            password=cls.PASSWORD,
            first_name="Asha",
            last_name="Rao",
            role="customer",
        )
        cls.other_customer = User.objects.create_user(
            email="rev-other@example.com",
            password=cls.PASSWORD,
            first_name="Vikram",
            role="customer",
        )
        cls.admin = User.objects.create_superuser(
            email="rev-admin@example.com",
            password=cls.PASSWORD,
        )
        cls.category = Category.objects.create(name="Art", slug="art", is_active=True)
        cls.product = Product.objects.create(
            category=cls.category,
            name="Spiral Lamp",
            slug="spiral-lamp",
            sku="REV-1",
            price=Decimal("499.00"),
            stock_quantity=25,
            status=ProductStatus.ACTIVE,
        )
        cls.other_product = Product.objects.create(
            category=cls.category,
            name="Mini Stand",
            slug="mini-stand",
            sku="REV-2",
            price=Decimal("299.00"),
            stock_quantity=25,
            status=ProductStatus.ACTIVE,
        )
        cls.address = CustomerAddress.objects.create(
            user=cls.customer,
            full_name="Asha Rao",
            phone_number="9876543210",
            address_line_1="10 Park Rd",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )

    def _make_order(self, user, product, status=OrderStatus.DELIVERED):
        cart, _ = Cart.objects.get_or_create(user=user)
        cart.items.all().delete()
        add_to_cart(cart=cart, product_id=product.pk, quantity=1)
        addr = self.address if user == self.customer else CustomerAddress.objects.create(
            user=user,
            full_name="Other",
            phone_number="9876543211",
            address_line_1="11 Park Rd",
            city="Chennai",
            state="TN",
            postal_code="600001",
        )
        order = create_order(user=user, address_id=addr.pk, idempotency_key=uuid4())
        Order.objects.filter(pk=order.pk).update(
            status=status,
            payment_status=PaymentStatus.PAID if status == OrderStatus.DELIVERED else PaymentStatus.PENDING,
            inventory_status=InventoryStatus.COMMITTED if status in (OrderStatus.CONFIRMED, OrderStatus.DELIVERED) else InventoryStatus.RESERVED,
        )
        return order

    def test_verified_purchase_eligibility_required(self):
        # Non-buyer rejected
        with self.assertRaises(ReviewEligibilityError):
            create_review(
                user=self.other_customer,
                product=self.product,
                rating=5,
                title="Great",
                description="Loved it",
            )

        # Staff/admin rejected
        with self.assertRaises(ReviewEligibilityError):
            create_review(
                user=self.admin,
                product=self.product,
                rating=5,
                title="Staff",
                description="Self review",
            )

        # Undelivered (confirmed only) order rejected
        self._make_order(self.customer, self.product, status=OrderStatus.CONFIRMED)
        with self.assertRaises(ReviewEligibilityError):
            create_review(
                user=self.customer,
                product=self.product,
                rating=5,
                title="Early",
                description="Not delivered yet",
            )

        # Delivered order succeeds
        order = self._make_order(self.customer, self.product, status=OrderStatus.DELIVERED)
        review = create_review(
            user=self.customer,
            product=self.product,
            rating=5,
            title="Awesome print",
            description="Clean layers and finish.",
        )
        self.assertTrue(review.is_verified_purchase)
        self.assertEqual(review.status, ReviewStatus.PENDING)
        self.assertEqual(review.order_item.order_id, order.pk)
        self.assertEqual(review.author_display_name, "Asha R.")

    def test_duplicate_review_prevented(self):
        self._make_order(self.customer, self.product, status=OrderStatus.DELIVERED)
        create_review(
            user=self.customer,
            product=self.product,
            rating=4,
            title="First",
            description="Good quality",
        )
        with self.assertRaises(DuplicateReviewError):
            create_review(
                user=self.customer,
                product=self.product,
                rating=5,
                title="Second",
                description="Trying duplicate",
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProductReview.objects.create(
                user=self.customer,
                product=self.product,
                rating=5,
                title="DB dup",
                description="DB dup",
            )

    def test_rating_validation_and_image_upload_validation(self):
        for bad_rating in (0, 6, -1):
            r = ProductReview(
                user=self.customer,
                product=self.product,
                rating=bad_rating,
                title="Bad",
                description="Bad rating",
            )
            with self.assertRaises(ValidationError):
                r.full_clean()

        # Invalid image format rejected by form
        bad_img = SimpleUploadedFile("evil.txt", b"not-an-image", content_type="text/plain")
        form_bad = ProductReviewForm(
            data={"rating": 5, "title": "Photo test", "description": "Testing bad photo"},
            files={"images": [bad_img]},
        )
        self.assertFalse(form_bad.is_valid())
        self.assertIn("images", form_bad.errors)

        # Too many images (>4) rejected
        too_many = [
            SimpleUploadedFile(f"img{i}.png", make_image_bytes("PNG"), content_type="image/png")
            for i in range(5)
        ]
        form_many = ProductReviewForm(
            data={"rating": 5, "title": "Too many", "description": "5 photos"},
            files={"images": too_many},
        )
        self.assertFalse(form_many.is_valid())
        self.assertIn("images", form_many.errors)

        # Valid 2 images succeed
        self._make_order(self.customer, self.product, status=OrderStatus.DELIVERED)
        good_imgs = [
            SimpleUploadedFile("a.png", make_image_bytes("PNG"), content_type="image/png"),
            SimpleUploadedFile("b.jpg", make_image_bytes("JPEG"), content_type="image/jpeg"),
        ]
        review = create_review(
            user=self.customer,
            product=self.product,
            rating=5,
            title="With photos",
            description="Looks sharp.",
            images=good_imgs,
        )
        self.assertEqual(review.images.count(), 2)
        for img in review.images.all():
            img.image.delete(save=False)

    def test_ownership_and_moderation_editing_rules(self):
        self._make_order(self.customer, self.product, status=OrderStatus.DELIVERED)
        review = create_review(
            user=self.customer,
            product=self.product,
            rating=4,
            title="Initial title",
            description="Initial body",
        )
        # Other customer cannot edit (ownership violation)
        with self.assertRaises(ReviewOwnershipError):
            update_customer_review(
                user=self.other_customer,
                review_id=review.pk,
                rating=1,
                title="Hacked",
                description="Hacked",
            )

        # Editing while pending keeps pending
        updated = update_customer_review(
            user=self.customer,
            review_id=review.pk,
            rating=5,
            title="Updated title",
            description="Updated body",
        )
        self.assertEqual(updated.status, ReviewStatus.PENDING)
        self.assertIsNotNone(updated.customer_edited_at)

        # Approve, then edit -> returns to pending with audit log
        moderate_review(
            review_id=review.pk,
            actor=self.admin,
            action="approve",
            merchant_response="Thanks for your feedback!",
        )
        review.refresh_from_db()
        self.assertEqual(review.status, ReviewStatus.APPROVED)

        re_edited = update_customer_review(
            user=self.customer,
            review_id=review.pk,
            rating=3,
            title="Re-edited",
            description="Changed mind",
        )
        self.assertEqual(re_edited.status, ReviewStatus.PENDING)
        self.assertTrue(
            ReviewModerationAudit.objects.filter(
                review=review,
                previous_status=ReviewStatus.APPROVED,
                new_status=ReviewStatus.PENDING,
            ).exists()
        )

        # Reject requires reason, and rejected review cannot be edited by customer
        with self.assertRaises(ReviewModerationError):
            moderate_review(review_id=review.pk, actor=self.admin, action="reject", moderation_reason="")
        moderate_review(
            review_id=review.pk,
            actor=self.admin,
            action="reject",
            moderation_reason="Off-topic content",
        )
        with self.assertRaises(ReviewModerationError):
            update_customer_review(
                user=self.customer,
                review_id=review.pk,
                rating=5,
                title="Retry",
                description="Trying after reject",
            )

    def test_rating_aggregation_excludes_pending_and_rejected(self):
        self._make_order(self.customer, self.product, status=OrderStatus.DELIVERED)
        self._make_order(self.other_customer, self.product, status=OrderStatus.DELIVERED)

        r1 = create_review(
            user=self.customer,
            product=self.product,
            rating=5,
            title="Five",
            description="Five stars",
        )
        r2 = create_review(
            user=self.other_customer,
            product=self.product,
            rating=1,
            title="One",
            description="One star",
        )
        # Before approval -> 0
        s0 = get_product_rating_summary(self.product)
        self.assertEqual(s0["total_count"], 0)
        self.assertEqual(s0["average_rating"], Decimal("0.0"))

        # Approve r1 only -> avg 5.0
        moderate_review(review_id=r1.pk, actor=self.admin, action="approve")
        s1 = get_product_rating_summary(self.product)
        self.assertEqual(s1["total_count"], 1)
        self.assertEqual(s1["average_rating"], Decimal("5.0"))

        # Reject r2 -> still avg 5.0
        moderate_review(
            review_id=r2.pk,
            actor=self.admin,
            action="reject",
            moderation_reason="Abusive",
        )
        s2 = get_product_rating_summary(self.product)
        self.assertEqual(s2["total_count"], 1)
        self.assertEqual(s2["average_rating"], Decimal("5.0"))
