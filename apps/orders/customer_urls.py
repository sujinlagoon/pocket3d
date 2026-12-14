from django.urls import path
from . import document_views as documents
from . import customer_views as views
app_name = 'orders'
urlpatterns = [path('<int:pk>/cancel/', views.cancel_request, name='cancel_request'), path('', views.order_list, name='list'), path('<int:pk>/', views.order_detail, name='detail'), path('<int:pk>/document/', documents.customer_document, name='document')]
