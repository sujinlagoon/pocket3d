from django.shortcuts import render

from ..decorators import studio_required


@studio_required
def overview_view(request):

    stats = [
        {
            "label": "Total revenue",
            "value": "₹0.00",
            "description": "Revenue from sales",
        },
        {
            "label": "Total orders",
            "value": "0",
            "description": "All customer orders",
        },
        {
            "label": "Active products",
            "value": "0",
            "description": "Published products",
        },
        {
            "label": "Customers",
            "value": "0",
            "description": "Registered customers",
        },
    ]

    context = {
        "page_title": "Overview",
        "stats": stats,
    }

    return render(
        request,
        "dashboard/overview.html",
        context,
    )