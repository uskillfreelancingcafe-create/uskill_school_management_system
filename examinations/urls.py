from django.urls import path
from . import views

urlpatterns = [
    path('', views.exam_list, name='exam_list'),
    path('create/', views.exam_create, name='exam_create'),
    path('<int:exam_id>/edit/', views.exam_edit, name='exam_edit'),
    path('<int:exam_id>/delete/', views.exam_delete, name='exam_delete'),
    path('toggle-publish/<int:exam_id>/', views.toggle_publish_exam, name='toggle_publish_exam'),
    path('marks-entry/', views.marks_entry, name='marks_entry'),
    path('api/class-subjects/', views.api_class_subjects, name='api_class_subjects'),
    path('report-card/<int:student_id>/<int:exam_id>/', views.report_card, name='report_card'),
    path('report-card/<int:student_id>/<int:exam_id>/pdf/', views.report_card_pdf, name='report_card_pdf'),
    path('report-card/<int:student_id>/dual/', views.dual_report_card, name='dual_report_card'),
    path('report-card/<int:student_id>/dual/<int:exam1_id>/<int:exam2_id>/', views.dual_report_card, name='dual_report_card_exams'),
    path('batch-report-cards/<int:exam_id>/<int:class_level_id>/', views.batch_report_cards, name='batch_report_cards'),
    path('batch-dual-report-cards/<int:exam1_id>/<int:exam2_id>/<int:class_level_id>/', views.batch_dual_report_cards, name='batch_dual_report_cards'),
    path('tabulation/', views.tabulation_sheet, name='tabulation_sheet'),
    path('tabulation/export/', views.export_tabulation_csv, name='export_tabulation_csv'),
    path('result-sheet/', views.result_sheet, name='result_sheet'),
    path('result-sheet/export/', views.export_result_sheet_csv, name='export_result_sheet_csv'),
    path('promotion-sheet/', views.annual_promotion_sheet, name='annual_promotion_sheet'),
    path('promotion-sheet/export/', views.export_promotion_sheet_csv, name='export_promotion_sheet_csv'),
]