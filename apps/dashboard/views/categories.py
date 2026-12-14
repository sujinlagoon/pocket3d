from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.catalog.forms.category_form import CategoryForm
from apps.catalog.models import Category
from apps.catalog.selectors.category_selector import (
    get_categories,
    get_category_statistics,
)
from apps.catalog.services.category_service import (
    save_category,
    delete_category,
)

from ..decorators import studio_required


@studio_required
@permission_required("catalog.view_category", raise_exception=True)
def category_list(request):

    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")

    categories = get_categories(
        search=search,
        status=status,
    )

    paginator = Paginator(categories, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    return render(
        request,
        "dashboard/categories/list.html",
        {
            "page_title": "Categories",
            "page_obj": page_obj,
            "search": search,
            "status": status,
            "stats": get_category_statistics(),
        },
    )


def _category_form(request, category=None):

    if request.method == "POST":

        form = CategoryForm(
            request.POST,
            request.FILES,
            instance=category,
        )

        if form.is_valid():
            try:
                save_category(form)

            except ValidationError as exc:
                form.add_error(None, exc)

            except IntegrityError:
                form.add_error(
                    None,
                    "Unable to save category. Please try again."
                )

            else:
                messages.success(
                    request,
                    "Category saved successfully."
                )

                return redirect("dashboard:category_list")

    else:
        form = CategoryForm(instance=category)

    return render(
        request,
        "dashboard/categories/form.html",
        {
            "page_title": (
                "Edit Category" if category
                else "Add Category"
            ),
            "form": form,
            "category": category,
        },
    )


@studio_required
@permission_required("catalog.add_category", raise_exception=True)
@require_http_methods(["GET", "POST"])
def category_create(request):

    return _category_form(request)


@studio_required
@permission_required("catalog.change_category", raise_exception=True)
@require_http_methods(["GET", "POST"])
def category_update(request, pk):

    category = get_object_or_404(Category, pk=pk)

    return _category_form(request, category)


@studio_required
@permission_required("catalog.delete_category", raise_exception=True)
@require_http_methods(["GET", "POST"])
def category_delete(request, pk):

    category = get_object_or_404(Category, pk=pk)

    if request.method == "POST":

        try:
            delete_category(category)

        except ProtectedError:
            messages.error(
                request,
                "This category contains related records and cannot be deleted."
            )

        else:
            messages.success(
                request,
                "Category deleted successfully."
            )

        return redirect("dashboard:category_list")

    return render(
        request,
        "dashboard/categories/delete.html",
        {
            "page_title": "Delete Category",
            "category": category,
        },
    )