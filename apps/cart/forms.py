from django import forms

from .constants import MAX_ITEM_QUANTITY


class AddToCartForm(forms.Form):

    product_id = forms.IntegerField(
        min_value=1,
        max_value=9223372036854775807,
    )

    variant_id = forms.IntegerField(
        required=False,
        min_value=1,
        max_value=9223372036854775807,
    )

    quantity = forms.IntegerField(
        min_value=1,
        max_value=MAX_ITEM_QUANTITY,
    )


class UpdateCartItemForm(forms.Form):

    quantity = forms.IntegerField(
        min_value=1,
        max_value=MAX_ITEM_QUANTITY,
    )