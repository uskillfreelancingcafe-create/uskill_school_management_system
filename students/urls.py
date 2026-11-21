from django.urls import path
from . import views

urlpatterns = [
    path('', views.student_list, name='student_list'),
    path('admission/', views.student_admission, name='student_admission'),
    path('export/csv/', views.export_students_csv, name='export_students_csv'),
    path('portal/', views.student_portal, name='student_portal'),
    path('<int:student_id>/', views.student_detail, name='student_detail'),
]