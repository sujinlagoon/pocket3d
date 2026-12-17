from apps.catalog.inventory import with_inventory
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.shortcuts import (
    get_object_or_404,
    redirect,
    render,
)
from django.views.decorators.http import require_http_methods, require_POST

from apps.catalog.constants import ProductStatus

from apps.catalog.models import (
    Category,
    Product,
    ProductImage,
    ProductVariant,
    PrintSpecification,
)

from apps.catalog.forms.product_form import (
    ProductForm,
    ProductImageUploadForm,
    ProductImageForm,
    ProductVariantForm,
    PrintSpecificationForm,
)

from apps.catalog.selectors.product_selector import (
    get_products,
    get_product_statistics,
)

from apps.catalog.services.product_service import (
    save_product,
    archive_product,
    delete_product,
    upload_product_images,
    delete_product_image,
    save_product_variant,
    save_print_specification,
)

from apps.dashboard.decorators import studio_required


def add_service_error(form, error):

    if isinstance(error, ValidationError):

        if hasattr(error, "error_dict"):
            for field, errors in error.error_dict.items():

                target = (
                    field if field in form.fields else None
                )

                for item in errors:
                    form.add_error(target, item)

        else:
            form.add_error(None, error)

    else:
        form.add_error(
            None,
            "Duplicate or conflicting data. "
            "Please check the entered values.",
        )


def render_product_form(
    request,
    form,
    title,
    product=None,
):

    return render(
        request,
        "dashboard/products/form.html",
        {
            "form": form,
            "page_title": title,
            "product": product,
        },
    )


@studio_required
@permission_required(
    "catalog.view_product",
    raise_exception=True,
)
def product_list(request):

    search = request.GET.get("search", "").strip()
    status = request.GET.get("status", "")
    stock = request.GET.get("stock", "")
    category = request.GET.get("category", "")

    products = get_products(
        search=search,
        status=status,
        stock=stock,
        category=category,
    )

    paginator = Paginator(products, 10)

    page_obj = paginator.get_page(
        request.GET.get("page")
    )

    filters = request.GET.copy()
    filters.pop("page", None)

    return render(
        request,
        "dashboard/products/list.html",
        {
            "page_title": "Products",
            "page_obj": page_obj,
            "stats": get_product_statistics(),
            "search": search,
            "status": status,
            "stock": stock,
            "category": category,
            "categories": Category.objects.order_by("name"),
            "status_choices": ProductStatus.choices,
            "filter_query": filters.urlencode(),
        },
    )


@studio_required
@permission_required(
    "catalog.add_product",
    raise_exception=True,
)
def product_create(request):

    form = ProductForm(
        request.POST if request.method == "POST" else None
    )

    if request.method == "POST" and form.is_valid():

        try:
            product = save_product(form)

        except (ValidationError, IntegrityError) as error:
            add_service_error(form, error)

        else:
            messages.success(
                request,
                "Product created successfully.",
            )

            if request.user.has_perm("catalog.view_product"):
                return redirect(
                    "dashboard:product_manage",
                    pk=product.pk,
                )

            return redirect("dashboard:overview")

    return render_product_form(
        request,
        form,
        "Add Product",
    )


@studio_required
@permission_required(
    "catalog.change_product",
    raise_exception=True,
)
def product_update(request, pk):

    product = get_object_or_404(Product, pk=pk)

    form = ProductForm(
        request.POST if request.method == "POST" else None,
        instance=product,
    )

    if request.method == "POST" and form.is_valid():

        try:
            save_product(form)

        except (ValidationError, IntegrityError) as error:
            add_service_error(form, error)

        else:
            messages.success(
                request,
                "Product updated successfully.",
            )

            if request.user.has_perm("catalog.view_product"):
                return redirect(
                    "dashboard:product_manage",
                    pk=product.pk,
                )

            return redirect("dashboard:overview")

    return render_product_form(
        request,
        form,
        "Edit Product",
        product,
    )


@studio_required
@permission_required(
    "catalog.view_product",
    raise_exception=True,
)
def product_manage(request, pk):

    product = get_object_or_404(
        with_inventory(Product.objects.select_related("category")),
        pk=pk,
    )

    can_view_images = request.user.has_perm(
        "catalog.view_productimage"
    )

    can_view_variants = request.user.has_perm(
        "catalog.view_productvariant"
    )

    can_view_print = request.user.has_perm(
        "catalog.view_printspecification"
    )

    specification = None

    if can_view_print:
        specification = (
            PrintSpecification.objects
            .filter(product=product)
            .first()
        )

    return render(
        request,
        "dashboard/products/manage.html",
        {
            "page_title": product.name,
            "product": product,
            "images": (
                product.images.all()
                if can_view_images else []
            ),
            "variants": (
                product.variants.all()
                if can_view_variants else []
            ),
            "specification": specification,
            "image_form": ProductImageUploadForm(),
        },
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.change_product",
    ),
    raise_exception=True,
)
def product_archive(request, pk):

    product = get_object_or_404(Product, pk=pk)

    if request.method == "POST":

        archive_product(product)

        messages.success(
            request,
            "Product archived successfully.",
        )

        return redirect("dashboard:product_list")

    return render(
        request,
        "dashboard/products/delete.html",
        {
            "page_title": "Archive Product",
            "product": product,
            "item_name": product.name,
            "action": "Archive",
        },
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.delete_product",
    ),
    raise_exception=True,
)
@require_http_methods(["GET", "POST"])
def product_delete(request, pk):

    product = get_object_or_404(
        Product.objects.select_related("category"),
        pk=pk,
    )

    order_count = product.order_items.count()

    if request.method == "POST":

        try:
            delete_product(product)

        except ProtectedError:
            messages.error(
                request,
                "This product is referenced by existing orders and cannot be deleted. Archive it instead.",
            )
            return redirect(
                "dashboard:product_manage",
                pk=product.pk,
            )

        messages.success(
            request,
            "Product deleted successfully.",
        )

        return redirect("dashboard:product_list")

    return render(
        request,
        "dashboard/products/confirm_delete.html",
        {
            "page_title": "Delete Product",
            "product": product,
            "has_orders": order_count > 0,
            "order_count": order_count,
        },
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.add_productimage",
    ),
    raise_exception=True,
)
@require_POST
def product_image_upload(request, pk):

    product = get_object_or_404(Product, pk=pk)

    form = ProductImageUploadForm(
        request.POST,
        request.FILES,
    )

    if form.is_valid():

        upload_product_images(
            product,
            form.cleaned_data["images"],
        )

        messages.success(
            request,
            "Images uploaded successfully.",
        )

    else:
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)

    return redirect(
        "dashboard:product_manage",
        pk=product.pk,
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.change_productimage",
    ),
    raise_exception=True,
)
def product_image_update(request, pk, image_pk):

    product = get_object_or_404(Product, pk=pk)

    image = get_object_or_404(
        ProductImage,
        pk=image_pk,
        product=product,
    )

    form = ProductImageForm(
        request.POST if request.method == "POST" else None,
        instance=image,
    )

    if request.method == "POST" and form.is_valid():

        form.save()

        messages.success(request, "Image updated.")

        return redirect(
            "dashboard:product_manage",
            pk=product.pk,
        )

    return render_product_form(
        request,
        form,
        "Edit Image",
        product,
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.delete_productimage",
    ),
    raise_exception=True,
)
@require_POST
def product_image_delete(request, pk, image_pk):

    image = get_object_or_404(
        ProductImage,
        pk=image_pk,
        product_id=pk,
    )

    delete_product_image(image)

    messages.success(request, "Image removed.")

    return redirect(
        "dashboard:product_manage",
        pk=pk,
    )


def handle_variant_form(request, product, variant=None):

    form = ProductVariantForm(
        request.POST if request.method == "POST" else None,
        instance=variant,
    )

    if request.method == "POST" and form.is_valid():

        try:
            save_product_variant(form, product)

        except (ValidationError, IntegrityError) as error:
            add_service_error(form, error)

        else:
            messages.success(
                request,
                "Variant saved successfully.",
            )

            return redirect(
                "dashboard:product_manage",
                pk=product.pk,
            )

    return render_product_form(
        request,
        form,
        "Edit Variant" if variant else "Add Variant",
        product,
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.add_productvariant",
    ),
    raise_exception=True,
)
def product_variant_create(request, pk):

    product = get_object_or_404(Product, pk=pk)

    return handle_variant_form(request, product)


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.change_productvariant",
    ),
    raise_exception=True,
)
def product_variant_update(request, pk, variant_pk):

    product = get_object_or_404(Product, pk=pk)

    variant = get_object_or_404(
        ProductVariant,
        pk=variant_pk,
        product=product,
    )

    return handle_variant_form(
        request,
        product,
        variant,
    )


@studio_required
@permission_required(
    (
        "catalog.view_product",
        "catalog.change_productvariant",
    ),
    raise_exception=True,
)
@require_POST
def product_variant_disable(request, pk, variant_pk):

    variant = get_object_or_404(
        ProductVariant,
        pk=variant_pk,
        product_id=pk,
    )

    variant.is_active = False

    variant.save(
        update_fields=["is_active", "updated_at"]
    )

    messages.success(request, "Variant disabled.")

    return redirect(
        "dashboard:product_manage",
        pk=pk,
    )


@studio_required
@permission_required(
    "catalog.view_product",
    raise_exception=True,
)
def product_print_edit(request, pk):

    from django.core.exceptions import PermissionDenied

    product = get_object_or_404(Product, pk=pk)

    specification = (
        PrintSpecification.objects
        .filter(product=product)
        .first()
    )

    permission = (
        "catalog.change_printspecification"
        if specification
        else "catalog.add_printspecification"
    )

    if not request.user.has_perm(permission):
        raise PermissionDenied

    form = PrintSpecificationForm(
        request.POST if request.method == "POST" else None,
        instance=specification,
    )

    if request.method == "POST" and form.is_valid():

        try:
            save_print_specification(form, product)

        except (ValidationError, IntegrityError) as error:
            add_service_error(form, error)

        else:
            messages.success(
                request,
                "Print specifications saved.",
            )

            return redirect(
                "dashboard:product_manage",
                pk=product.pk,
            )

    return render(
        request,
        "dashboard/products/form.html",
        {
            "page_title": "Print Specifications",
            "product": product,
            "form": form,
            "show_calculator": True,
        },
    )