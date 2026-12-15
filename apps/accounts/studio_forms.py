from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError

from apps.catalog.forms.product_form import StyledModelForm

from .constants import UserRole
from .studio_selectors import get_assignable_groups, get_assignable_permissions

User = get_user_model()

STAFF_ROLE_CHOICES = [
    (UserRole.STAFF, "Staff"),
    (UserRole.ADMIN, "Admin"),
]


class StaffAccountCreateForm(forms.Form):
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={"class": "form-control", "placeholder": "staff@pocket3d.local"})
    )
    first_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role = forms.ChoiceField(
        choices=STAFF_ROLE_CHOICES,
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    is_superuser = forms.BooleanField(
        required=False,
        label="Superuser access (unrestricted studio access)",
    )
    is_active = forms.BooleanField(
        required=False,
        initial=True,
        label="Active account",
    )
    groups = forms.ModelMultipleChoiceField(
        queryset=Group.objects.none(),
        required=False,
        widget=forms.SelectMultiple(attrs={"class": "form-control", "size": 5}),
    )
    user_permissions = forms.ModelMultipleChoiceField(
        queryset=Group.objects.none(),
        required=False,
        widget=forms.SelectMultiple(attrs={"class": "form-control", "size": 8}),
    )
    send_invite = forms.BooleanField(
        required=False,
        initial=True,
        label="Send password setup invitation email",
    )

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        if actor is not None:
            self.fields["groups"].queryset = get_assignable_groups(actor)
            self.fields["user_permissions"].queryset = get_assignable_permissions(actor)
            if not actor.is_superuser:
                self.fields["role"].choices = [(UserRole.STAFF, "Staff")]
                self.fields["is_superuser"].disabled = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists.")
        return email

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_superuser") and cleaned.get("role") != UserRole.ADMIN:
            self.add_error("is_superuser", "Superuser access requires the Admin role.")
        return cleaned


class StaffAccountEditForm(forms.Form):
    first_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    phone_number = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control"}),
    )
    role = forms.ChoiceField(
        choices=STAFF_ROLE_CHOICES,
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    is_superuser = forms.BooleanField(
        required=False,
        label="Superuser access (unrestricted studio access)",
    )
    is_active = forms.BooleanField(
        required=False,
        label="Active account",
    )
    groups = forms.ModelMultipleChoiceField(
        queryset=Group.objects.none(),
        required=False,
        widget=forms.SelectMultiple(attrs={"class": "form-control", "size": 5}),
    )
    user_permissions = forms.ModelMultipleChoiceField(
        queryset=Group.objects.none(),
        required=False,
        widget=forms.SelectMultiple(attrs={"class": "form-control", "size": 8}),
    )

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.actor = actor
        if actor is not None:
            self.fields["groups"].queryset = get_assignable_groups(actor)
            self.fields["user_permissions"].queryset = get_assignable_permissions(actor)
            if not actor.is_superuser:
                self.fields["role"].choices = [(UserRole.STAFF, "Staff")]
                self.fields["is_superuser"].disabled = True

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_superuser") and cleaned.get("role") != UserRole.ADMIN:
            self.add_error("is_superuser", "Superuser access requires the Admin role.")
        return cleaned


class StaffGroupForm(StyledModelForm):
    class Meta:
        model = Group
        fields = ["name", "permissions"]
        widgets = {
            "permissions": forms.SelectMultiple(attrs={"size": 10}),
        }

    def __init__(self, *args, actor=None, **kwargs):
        super().__init__(*args, **kwargs)
        if actor is not None:
            self.fields["permissions"].queryset = get_assignable_permissions(actor)

    def clean_name(self):
        return self.cleaned_data["name"].strip()
