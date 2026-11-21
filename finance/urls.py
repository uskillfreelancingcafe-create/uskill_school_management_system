from django.urls import path
from . import views

urlpatterns = [
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/create/', views.invoice_create, name='invoice_create'),
    path('invoices/<int:invoice_id>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:invoice_id>/pdf/', views.invoice_pdf, name='invoice_pdf'),
    path('invoices/<int:invoice_id>/pay/', views.record_payment, name='record_payment'),
    path('cashflow/', views.cashflow_list, name='cashflow_list'),
    path('payroll/', views.payroll_list, name='payroll_list'),
]
