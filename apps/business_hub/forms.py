from django import forms
from django.forms.models import fields_for_model

from .costing import MAX_AMOUNT, MAX_QUANTITY, PARAMETERS, validate_profile
from .models import CostProfile


FIELD_GROUPS = (
    ("Printing inputs", ("material_grams", "material_rate_kg", "print_minutes", "power_watts",
                         "electricity_rate_kwh", "machine_rate_hour", "failure_pct")),
    ("Per-unit expenses", ("labor_minutes", "labor_rate_hour", "finishing_per_unit",
                            "packaging_per_unit", "overhead_per_unit", "other_per_unit")),
    ("Batch and pricing policy", ("batch_capacity", "setup_per_batch", "target_margin_pct")),
)


class CostProfileForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    reviewed = forms.BooleanField(
        label="I have included all applicable expenses; zero means not applicable.",
        required=True,
    )

    def __init__(self, *args, profile=None, hints=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.update(fields_for_model(CostProfile, fields=[*PARAMETERS, "notes"]))
        defaults = profile.inputs() | {"notes": profile.notes} if profile else CostProfile().inputs() | {"notes": ""}
        if not profile:
            defaults.update(hints or {})
        defaults["expected_revision"] = profile.revision if profile else 0
        self.initial.update(defaults)
        help_text = {
            "material_grams": "Slicer material use for one successful unit, including supports.",
            "print_minutes": "Estimated printer time attributable to one good unit.",
            "power_watts": "Average consumption during printing, not the peak rating.",
            "machine_rate_hour": "Include machine wear/depreciation and maintenance per printing hour; avoid double counting overhead.",
            "failure_pct": "Expected percentage of failed attempts. Model assumes a failed print uses the full print resources.",
            "overhead_per_unit": "Allocated per-unit business expenses, such as rent. Do not repeat costs above.",
            "batch_capacity": "Maximum good units sharing one fixed setup charge. Set 1 if setup is per unit.",
            "setup_per_batch": "Fixed preparation cost per batch, not material or print time already counted.",
            "target_margin_pct": "Recommended profit as a percentage of net selling revenue. The hard floor is cost.",
        }
        for name in (*PARAMETERS, "notes"):
            field = self.fields[name]
            field.widget.attrs["class"] = "form-control"
            if name in help_text:
                field.help_text = help_text[name]
        self.fields["notes"].widget.attrs["rows"] = 2

    def clean(self):
        data = super().clean()
        if all(name in data for name in PARAMETERS):
            try:
                validate_profile(data)
            except ValueError as exc:
                raise forms.ValidationError(str(exc)) from exc
        return data


class SimulationForm(forms.Form):
    quantity = forms.IntegerField(min_value=1, max_value=MAX_QUANTITY, initial=1, label="Good units required")
    delivery = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, max_value=MAX_AMOUNT,
                                  initial=0, label="Allocated delivery (₹)")
    extra_order_cost = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, max_value=MAX_AMOUNT,
                                          initial=0, label="Other allocated order expenses (₹)")
    proposed_unit_price = forms.DecimalField(max_digits=10, decimal_places=2, min_value=0, max_value=MAX_AMOUNT,
                                              required=False, label="Proposed net selling price / unit (₹)")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-control"


class SimpleCostForm(forms.Form):
    unit_cost = forms.DecimalField(label="Total cost per piece (₹)", min_value=0, max_value=MAX_AMOUNT,
                                   max_digits=10, decimal_places=2)
    setup_per_batch = forms.DecimalField(label="Extra cost per batch (₹)", required=False, min_value=0,
                                         max_value=MAX_AMOUNT, max_digits=10, decimal_places=2, initial=0)
    batch_capacity = forms.IntegerField(label="Pieces per batch", min_value=1, max_value=MAX_QUANTITY,
                                       required=False, initial=1)
    expected_revision = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    reviewed = forms.BooleanField(label="I included all applicable expenses.")

    def __init__(self, *args, profile=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["expected_revision"] = profile.revision if profile else 0
        if profile:
            from .costing import estimate_cost
            # Preserve the old profile until the owner explicitly saves a simple replacement.
            self.initial.update(unit_cost=estimate_cost(profile.inputs(), 1).total_cost - profile.setup_per_batch,
                                setup_per_batch=profile.setup_per_batch, batch_capacity=profile.batch_capacity)
        for name in ("unit_cost", "setup_per_batch", "batch_capacity"):
            self.fields[name].widget.attrs["class"] = "form-control"

    def clean(self):
        data = super().clean()
        if "unit_cost" in data:
            values = {name: 0 for name in PARAMETERS}
            values.update(other_per_unit=data["unit_cost"], setup_per_batch=data.get("setup_per_batch") or 0,
                          batch_capacity=data.get("batch_capacity") or 1)
            try:
                validate_profile(values)
            except ValueError as exc:
                raise forms.ValidationError(str(exc)) from exc
            data["values"] = values
        return data
