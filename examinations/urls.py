from django.urls import path
from . import views

urlpatterns = [
    path('', views.exam_list, name='exam_list'),
    path('toggle-publish/<int:exam_id>/', views.toggle_publish_exam, name='toggle_publish_exam'),
    path('marks-entry/', views.marks_entry, name='marks_entry'),
    path('report-card/<int:student_id>/<int:exam_id>/', views.report_card, name='report_card'),
    path('report-card/<int:student_id>/<int:exam_id>/pdf/', views.report_card_pdf, name='report_card_pdf'),
    path('tabulation/', views.tabulation_sheet, name='tabulation_sheet'),
    path('tabulation/export/', views.export_tabulation_csv, name='export_tabulation_csv'),
]