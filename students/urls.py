from django.urls import path
from . import views

urlpatterns = [
    path('', views.student_list, name='student_list'),
    path('admission/', views.student_admission, name='student_admission'),
    path('bulk-admission/', views.bulk_student_admission, name='bulk_student_admission'),
    path('bulk-edit/', views.bulk_student_edit, name='bulk_student_edit'),
    path('bulk-admission/template/', views.download_admission_template_csv, name='download_admission_template_csv'),
    path('api/next-admission-number/', views.api_next_admission_number, name='api_next_admission_number'),
    path('api/class-enrollment-status/', views.api_next_admission_number, name='api_class_enrollment_status'),
    path('export/csv/', views.export_students_csv, name='export_students_csv'),
    path('export/credentials-csv/', views.export_student_credentials_csv, name='export_student_credentials_csv'),
    path('generate-accounts/', views.generate_student_accounts, name='generate_student_accounts'),
    path('portal/', views.student_portal, name='student_portal'),
    path('id-cards/', views.bulk_id_cards_view, name='bulk_id_cards_view'),
    path('id-cards/pdf/', views.bulk_id_cards_pdf, name='bulk_id_cards_pdf'),
    path('<int:student_id>/', views.student_detail, name='student_detail'),
    path('<int:student_id>/reset-account/', views.reset_student_account, name='reset_student_account'),
    path('<int:student_id>/edit/', views.student_edit, name='student_edit'),
    path('<int:student_id>/reposition-photo/', views.student_reposition_photo, name='student_reposition_photo'),
    path('<int:student_id>/id-card/pdf/', views.student_id_card_pdf, name='student_id_card_pdf'),
]