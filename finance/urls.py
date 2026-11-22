from django.urls import path
from . import views

urlpatterns = [
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/create/', views.invoice_create, name='invoice_create'),
    path('invoices/<int:invoice_id>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:invoice_id>/pdf/', views.invoice_pdf, name='invoice_pdf'),
    path('invoices/<int:invoice_id>/pay/', views.record_payment, name='record_payment'),
    path('annual-fees/', views.student_annual_fees, name='student_annual_fees'),
    path('fee-structures/', views.fee_structure_list, name='fee_structure_list'),
    path('api/calculate-fee/', views.api_calculate_fee, name='api_calculate_fee'),
    path('cashflow/', views.cashflow_list, name='cashflow_list'),
    path('payroll/', views.payroll_list, name='payroll_list'),
]
