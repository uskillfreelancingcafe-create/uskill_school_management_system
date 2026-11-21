from django.urls import path
from . import views

urlpatterns = [
    path('student/', views.student_attendance, name='student_attendance'),
    path('student/report/', views.student_attendance_report, name='student_attendance_report'),
    path('student/report/export/', views.export_attendance_csv, name='export_attendance_csv'),
    path('staff/', views.staff_attendance, name='staff_attendance'),
]
