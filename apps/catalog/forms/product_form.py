from django import forms
from django.core.exceptions import ValidationError

from apps.catalog.models import (
    Category,
    Product,
    ProductImage,
    ProductVariant,
    PrintSpecification,
)


class StyledModelForm(forms.ModelForm):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        for field in self.fields.values():
            if not isinstance(
                field.widget,
                forms.CheckboxInput,
            ):
                field.widget.attrs["class"] = "form-control"


class ProductForm(StyledModelForm):

    class Meta:
        model = Product

        fields = [
            "name",
            "sku",
            "category",
            "short_description",
            "description",
            "price",
            "offer_price",
            "stock_quantity",
            "low_stock_threshold",
            "fulfillment_type",
            "status",
            "is_featured",
        ]

        widgets = {
            "short_description": forms.Textarea(
                attrs={"rows": 3}
            ),
            "description": forms.Textarea(
                attrs={"rows": 6}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance.pk and self.instance.variants.exists():
            self.fields["stock_quantity"].disabled = True
            self.fields["stock_quantity"].help_text = "Base stock is retained but not sellable. Manage stock in Product Variants."

        self.fields["category"].queryset = (
            Category.objects
            .select_related("parent")
            .order_by("name")
        )

    def clean_sku(self):
        return self.cleaned_data["sku"].strip().upper()


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):

    def clean(self, data, initial=None):
        clean_image = super().clean

        if isinstance(data, (list, tuple)):
            return [
                clean_image(item, initial)
                for item in data
            ]

        return [clean_image(data, initial)]


class ProductImageUploadForm(forms.Form):

    images = MultipleImageField(
        widget=MultipleFileInput(
            attrs={
                "multiple": True,
                "accept": "image/jpeg,image/png,image/webp",
                "class": "form-control",
                "id": "product-images",
            }
        )
    )

    def clean_images(self):
        images = self.cleaned_data["images"]

        if len(images) > 10:
            raise ValidationError(
                "Upload a maximum of 10 images at a time."
            )

        for image in images:

            if image.size > 5 * 1024 * 1024:
                raise ValidationError(
                    "Each image must be below 5 MB."
                )

            if image.image.format not in {
                "JPEG",
                "PNG",
                "WEBP",
            }:
                raise ValidationError(
                    "Only JPEG, PNG and WebP are supported."
                )

        return images


class ProductImageForm(StyledModelForm):

    class Meta:
        model = ProductImage
        fields = ["alt_text", "sort_order"]


class ProductVariantForm(StyledModelForm):

    class Meta:
        model = ProductVariant

        fields = [
            "sku",
            "color",
            "color_hex",
            "size",
            "material",
            "price_override",
            "stock_quantity",
            "is_active",
        ]

        widgets = {
            "color_hex": forms.TextInput(
                attrs={"placeholder": "#FF6B35"}
            ),
        }

    def clean_sku(self):
        return self.cleaned_data["sku"].strip().upper()


class PrintSpecificationForm(StyledModelForm):

    class Meta:
        model = PrintSpecification

        fields = [
            "material",
            "printer_name",
            "print_duration_minutes",
            "filament_weight_grams",
            "length_mm",
            "width_mm",
            "height_mm",
            "filament_cost",
            "electricity_cost",
            "packaging_cost",
            "other_cost",
            "production_notes",
        ]

        widgets = {
            "production_notes": forms.Textarea(
                attrs={"rows": 4}
            ),
        }