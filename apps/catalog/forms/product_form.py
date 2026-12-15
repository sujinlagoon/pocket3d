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

    expected_stock_quantity = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(),
    )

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
            "offer_starts_at",
            "offer_ends_at",
            "stock_quantity",
            "low_stock_threshold",
            "fulfillment_type",
            "status",
            "is_featured",
            "hsn_code",
            "gst_rate",
            "seo_title",
            "seo_description",
        ]

        widgets = {
            "short_description": forms.Textarea(
                attrs={"rows": 3}
            ),
            "description": forms.Textarea(
                attrs={"rows": 6}
            ),
            "offer_starts_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "offer_ends_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "hsn_code": forms.TextInput(attrs={"placeholder": "e.g. 39269099 (optional)"}),
            "gst_rate": forms.NumberInput(attrs={"step": "0.01", "min": "0", "max": "100", "placeholder": "e.g. 18.00 (optional)"}),
        }
        help_texts = {
            "hsn_code": "4, 6, or 8-digit HSN code once applicable GST classification is confirmed.",
            "gst_rate": "Applicable GST rate (%) for this product once GST billing is enabled.",
            "seo_title": "Optional search engine title (max 70 chars). Uses product name if blank.",
            "seo_description": "Optional meta description (max 160 chars). Uses short description if blank.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance.pk:
            self.fields["expected_stock_quantity"].initial = self.instance.stock_quantity

        if self.instance.pk and self.instance.variants.exists():
            self.fields["stock_quantity"].disabled = True
            self.fields["stock_quantity"].help_text = "Base stock is retained but not sellable. Manage stock in Product Variants."

        for dt_field in ("offer_starts_at", "offer_ends_at"):
            if dt_field in self.fields:
                self.fields[dt_field].input_formats = [
                    "%Y-%m-%dT%H:%M",
                    "%Y-%m-%d %H:%M:%S",
                    "%Y-%m-%d %H:%M",
                    "%Y-%m-%d",
                ]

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

    expected_stock_quantity = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(),
    )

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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields["expected_stock_quantity"].initial = self.instance.stock_quantity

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