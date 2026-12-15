from django.urls import path
from . import views

urlpatterns = [
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/create/', views.invoice_create, name='invoice_create'),
    path('invoices/<int:invoice_id>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:invoice_id>/delete/', views.invoice_delete, name='invoice_delete'),
    path('invoices/<int:invoice_id>/pdf/', views.invoice_pdf, name='invoice_pdf'),
    path('invoices/<int:invoice_id>/pay/', views.record_payment, name='record_payment'),
    path('reports/category-collection/', views.fee_category_report, name='fee_category_report'),
    path('annual-fees/', views.student_annual_fees, name='student_annual_fees'),
    path('fee-structures/', views.fee_structure_list, name='fee_structure_list'),
    path('fee-categories/', views.fee_category_list, name='fee_category_list'),
    path('fee-categories/<int:category_id>/edit/', views.fee_category_edit, name='fee_category_edit'),
    path('fee-categories/<int:category_id>/delete/', views.fee_category_delete, name='fee_category_delete'),
    path('api/fee-categories/create/', views.api_create_fee_category, name='api_create_fee_category'),
    path('api/calculate-fee/', views.api_calculate_fee, name='api_calculate_fee'),
    path('api/student-fee-items/', views.api_student_fee_items, name='api_student_fee_items'),
    path('cashflow/', views.cashflow_list, name='cashflow_list'),
    path('payroll/', views.payroll_list, name='payroll_list'),
]
