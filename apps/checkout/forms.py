from django import forms

from apps.addresses.models import CustomerAddress

from apps.addresses.selectors import (
    get_customer_addresses,
)


class CheckoutAddressForm(forms.Form):

    address = forms.ModelChoiceField(
        queryset=CustomerAddress.objects.none(),
        empty_label=None,
        widget=forms.RadioSelect,
        error_messages={
            "required": "Please select a delivery address.",
            "invalid_choice": (
                "Please select one of your saved addresses."
            ),
        },
    )

    def __init__(self, *args, user, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["address"].queryset = (
            get_customer_addresses(user)
        )