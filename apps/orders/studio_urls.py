from django.urls import path
from . import document_views as documents
from . import studio_views as views
from .refund_views import refund_action
app_name = 'studio_orders'
from .refund_tracking_views import refund_list
urlpatterns = [path("refunds/", refund_list, name="refund_list"), path('<int:pk>/refund/', refund_action, name='refund'), path('', views.order_list, name='list'), path('<int:pk>/', views.order_detail, name='detail'), path('<int:pk>/action/', views.order_action, name='action'), path('<int:pk>/document/', documents.studio_document, name='document'), path('<int:pk>/packing/', documents.packing_document, name='packing')]
