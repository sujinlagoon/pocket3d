from django import forms
from django.core.exceptions import ValidationError

from .constants import (
    ALLOWED_REVIEW_IMAGE_FORMATS,
    MAX_RATING,
    MAX_REVIEW_IMAGES,
    MAX_REVIEW_IMAGE_BYTES,
    MIN_RATING,
)


class MultipleReviewFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleReviewImageField(forms.ImageField):
    def clean(self, data, initial=None):
        if not data:
            return []
        clean_image = super().clean
        if isinstance(data, (list, tuple)):
            return [clean_image(item, initial) for item in data if item]
        return [clean_image(data, initial)]


class ProductReviewForm(forms.Form):
    rating = forms.TypedChoiceField(
        choices=[(i, f"{i} Star{'s' if i > 1 else ''}") for i in range(MAX_RATING, MIN_RATING - 1, -1)],
        coerce=int,
        empty_value=None,
    )
    title = forms.CharField(
        max_length=140,
        strip=True,
        widget=forms.TextInput(attrs={"placeholder": "Summarize your experience"}),
    )
    description = forms.CharField(
        max_length=2000,
        strip=True,
        widget=forms.Textarea(attrs={"rows": 4, "placeholder": "Share how the product looks, fits, and performs."}),
    )
    images = MultipleReviewImageField(
        required=False,
        widget=MultipleReviewFileInput(
            attrs={
                "multiple": True,
                "accept": "image/jpeg,image/png,image/webp",
            }
        ),
    )

    def clean_rating(self):
        rating = self.cleaned_data.get("rating")
        if rating is None or not (MIN_RATING <= rating <= MAX_RATING):
            raise ValidationError("Select a rating between 1 and 5 stars.")
        return rating

    def clean_title(self):
        title = (self.cleaned_data.get("title") or "").strip()
        if not title:
            raise ValidationError("Review title is required.")
        return title

    def clean_description(self):
        desc = (self.cleaned_data.get("description") or "").strip()
        if not desc:
            raise ValidationError("Review description is required.")
        return desc

    def clean_images(self):
        images = self.cleaned_data.get("images") or []
        if len(images) > MAX_REVIEW_IMAGES:
            raise ValidationError(f"Upload at most {MAX_REVIEW_IMAGES} images per review.")
        for image in images:
            if image.size > MAX_REVIEW_IMAGE_BYTES:
                raise ValidationError("Each review image must be 5 MB or smaller.")
            img_obj = getattr(image, "image", None)
            if img_obj is None or img_obj.format not in ALLOWED_REVIEW_IMAGE_FORMATS:
                raise ValidationError("Only JPEG, PNG, and WebP images are supported.")
        return images


class ReviewModerationForm(forms.Form):
    moderation_reason = forms.CharField(
        max_length=255,
        required=False,
        strip=True,
        widget=forms.TextInput(
            attrs={
                "class": "form-control",
                "placeholder": "Reason (required when rejecting)",
            }
        ),
    )
    merchant_response = forms.CharField(
        max_length=1000,
        required=False,
        strip=True,
        widget=forms.Textarea(
            attrs={
                "class": "form-control",
                "rows": 3,
                "placeholder": "Optional official Pocket3D response shown publicly once approved",
            }
        ),
    )
