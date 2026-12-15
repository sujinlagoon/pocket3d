from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import (
    validate_password,
)
from django.core.exceptions import ValidationError


User = get_user_model()


class CustomerRegistrationForm(forms.ModelForm):

    password1 = forms.CharField(
        label="Password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password"}
        ),
    )

    password2 = forms.CharField(
        label="Confirm password",
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "new-password"}
        ),
    )

    accept_policies = forms.BooleanField(
        label="I accept the published legal policies",
        required=False,
    )

    class Meta:

        model = User

        fields = [
            "first_name",
            "last_name",
            "email",
        ]

        widgets = {
            "first_name": forms.TextInput(
                attrs={"autocomplete": "given-name"}
            ),
            "last_name": forms.TextInput(
                attrs={"autocomplete": "family-name"}
            ),
            "email": forms.EmailInput(
                attrs={"autocomplete": "email"}
            ),
        }

    def __init__(self, *args, require_policies=False, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["first_name"].required = True
        self.fields["accept_policies"].required = bool(require_policies)
        if require_policies:
            self.fields["accept_policies"].error_messages["required"] = (
                "Please accept the Terms and Conditions and Privacy Policy to create an account."
            )

    def clean_email(self):

        email = self.cleaned_data["email"].strip().lower()

        if User.objects.filter(email__iexact=email).exists():

            raise forms.ValidationError(
                "An account with this email already exists."
            )

        return email

    def clean(self):

        cleaned_data = super().clean()

        password1 = cleaned_data.get("password1")
        password2 = cleaned_data.get("password2")

        if password1 and password2:

            if password1 != password2:

                self.add_error(
                    "password2",
                    "Passwords do not match.",
                )

        if password1:

            candidate = User(
                email=cleaned_data.get("email", ""),
                first_name=cleaned_data.get(
                    "first_name", ""
                ),
                last_name=cleaned_data.get(
                    "last_name", ""
                ),
            )

            try:

                validate_password(
                    password1,
                    user=candidate,
                )

            except ValidationError as error:

                self.add_error("password1", error)

        return cleaned_data


class CustomerLoginForm(forms.Form):

    email = forms.EmailField(
        widget=forms.EmailInput(
            attrs={"autocomplete": "email"}
        )
    )

    password = forms.CharField(
        strip=False,
        widget=forms.PasswordInput(
            attrs={"autocomplete": "current-password"}
        ),
    )

    def clean_email(self):

        return self.cleaned_data["email"].strip().lower()


class CustomerProfileForm(forms.ModelForm):

    class Meta:

        model = User

        fields = [
            "first_name",
            "last_name",
            "phone_number",
            "email_marketing_consent",
        ]

        labels = {
            "email_marketing_consent": "Receive optional promotional emails and offers",
        }

        widgets = {
            "first_name": forms.TextInput(
                attrs={"autocomplete": "given-name"}
            ),
            "last_name": forms.TextInput(
                attrs={"autocomplete": "family-name"}
            ),
            "phone_number": forms.TextInput(
                attrs={
                    "autocomplete": "tel",
                    "inputmode": "tel",
                }
            ),
        }

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.fields["first_name"].required = True

    def clean_phone_number(self):

        phone = self.cleaned_data.get(
            "phone_number", ""
        ) or ""

        return phone.strip()


class CustomerPasswordResetRequestForm(forms.Form):

    email = forms.EmailField(
        label="Email address",
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@example.com"}
        ),
    )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()


class ResendVerificationForm(forms.Form):

    email = forms.EmailField(
        label="Email address",
        required=False,
        widget=forms.EmailInput(
            attrs={"autocomplete": "email", "placeholder": "you@example.com"}
        ),
    )

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()