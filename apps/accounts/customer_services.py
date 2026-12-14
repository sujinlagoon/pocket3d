from django.contrib.auth import get_user_model
from django.db import transaction


User = get_user_model()


@transaction.atomic
def register_customer(form):

    user = form.save(commit=False)

    user.email = user.email.strip().lower()

    user.role = "customer"

    user.is_staff = False
    user.is_superuser = False
    user.is_active = True

    user.is_email_verified = False
    user.is_phone_verified = False

    user.set_password(
        form.cleaned_data["password1"]
    )

    user.full_clean()
    user.save()

    return user


@transaction.atomic
def update_customer_profile(form):

    user = form.save(commit=False)

    if "phone_number" in form.changed_data:

        user.is_phone_verified = False

    user.full_clean()
    user.save()

    return user