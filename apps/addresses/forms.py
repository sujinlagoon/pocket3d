from django import forms

from .models import CustomerAddress

from .validators import normalize_mobile


class CustomerAddressForm(forms.ModelForm):

    phone_number = forms.CharField(
        label="Mobile number",
        max_length=30,
        widget=forms.TextInput(
            attrs={
                "type": "tel",
                "inputmode": "tel",
                "autocomplete": "tel",
                "placeholder": "9876543210",
            }
        ),
    )

    make_default = forms.BooleanField(
        required=False,
        label="Set as my default shipping address",
    )

    class Meta:

        model = CustomerAddress

        fields = [
            "full_name",
            "phone_number",
            "address_type",
            "address_line_1",
            "address_line_2",
            "landmark",
            "city",
            "district",
            "state",
            "postal_code",
        ]

        labels = {
            "full_name": "Recipient name",
            "address_line_1": "House / Flat / Building",
            "address_line_2": "Street / Area / Locality",
            "postal_code": "PIN code",
            "city": "City / Town",
        }

        widgets = {

            "full_name": forms.TextInput(
                attrs={
                    "autocomplete": "name",
                    "placeholder": "Full name",
                }
            ),

            "address_line_1": forms.TextInput(
                attrs={
                    "autocomplete": "address-line1",
                    "placeholder": "House number, building name",
                }
            ),

            "address_line_2": forms.TextInput(
                attrs={
                    "autocomplete": "address-line2",
                    "placeholder": "Street, area, locality",
                }
            ),

            "landmark": forms.TextInput(
                attrs={
                    "placeholder": "Nearby landmark",
                }
            ),

            "city": forms.TextInput(
                attrs={
                    "autocomplete": "address-level2",
                }
            ),

            "state": forms.Select(
                attrs={
                    "autocomplete": "address-level1",
                }
            ),

            "postal_code": forms.TextInput(
                attrs={
                    "inputmode": "numeric",
                    "autocomplete": "postal-code",
                    "maxlength": "6",
                    "placeholder": "600001",
                }
            ),
        }

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        for field in self.fields.values():

            if not isinstance(
                field.widget,
                forms.CheckboxInput,
            ):

                field.widget.attrs["class"] = (
                    "address-input"
                )

        if self.instance.pk:

            self.fields["make_default"].initial = (
                self.instance.is_default
            )

    def clean_phone_number(self):

        return normalize_mobile(
            self.cleaned_data["phone_number"]
        )

    def clean_postal_code(self):

        return self.cleaned_data[
            "postal_code"
        ].strip()