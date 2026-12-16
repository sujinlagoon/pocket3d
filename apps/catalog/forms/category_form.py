from django import forms

from apps.catalog.models import Category
from core.images import ALLOWED_FORMATS_STANDARD, DEFAULT_MAX_IMAGE_BYTES, validate_uploaded_image


class CategoryForm(forms.ModelForm):

    class Meta:
        model = Category

        fields = [
            "name",
            "parent",
            "description",
            "image",
            "sort_order",
            "is_active",
            "seo_title",
            "seo_description",
        ]

        widgets = {
            "name": forms.TextInput(attrs={
                "placeholder": "Enter category name",
            }),
            "description": forms.Textarea(attrs={
                "rows": 4,
                "placeholder": "Enter category description",
            }),
            "image": forms.ClearableFileInput(attrs={
                "accept": "image/jpeg,image/png,image/webp",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        parents = Category.objects.filter(
            parent__isnull=True,
        )

        if self.instance.pk:
            parents = parents.exclude(pk=self.instance.pk)

        self.fields["parent"].queryset = parents
        self.fields["parent"].required = False
        self.fields["parent"].empty_label = "None — Main category"

        for field in self.fields.values():
            if not isinstance(field.widget, forms.CheckboxInput):
                field.widget.attrs["class"] = "form-control"

    def clean_name(self):
        name = self.cleaned_data["name"].strip()

        if not name:
            raise forms.ValidationError("Category name is required.")

        return name

    def clean_image(self):
        image = self.cleaned_data.get("image")
        return validate_uploaded_image(
            image,
            allowed_formats=ALLOWED_FORMATS_STANDARD,
            max_bytes=DEFAULT_MAX_IMAGE_BYTES,
            label="Category image",
        )