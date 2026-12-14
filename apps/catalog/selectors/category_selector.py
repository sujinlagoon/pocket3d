from django.db.models import Q

from apps.catalog.models import Category


def get_categories(search="", status=""):

    queryset = Category.objects.select_related("parent")

    if search:
        queryset = queryset.filter(
            Q(name__icontains=search)
            | Q(parent__name__icontains=search)
        )

    if status == "active":
        queryset = queryset.filter(is_active=True)

    elif status == "inactive":
        queryset = queryset.filter(is_active=False)

    return queryset.order_by(
        "sort_order",
        "name",
        "pk",
    )


def get_category_statistics():

    queryset = Category.objects.all()

    return {
        "total": queryset.count(),
        "active": queryset.filter(is_active=True).count(),
        "subcategories": queryset.filter(
            parent__isnull=False
        ).count(),
    }