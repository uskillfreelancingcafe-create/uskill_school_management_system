from django.urls import path
from . import views

urlpatterns = [
    path('classes/', views.class_list, name='class_list'),
    path('promotion/', views.student_promotion, name='student_promotion'),
    path('timetable/', views.timetable_view, name='timetable_view'),
    path('timetable/entry/<int:entry_id>/delete/', views.delete_timetable_entry, name='delete_timetable_entry'),
    path('timetable/my-schedule/', views.teacher_timetable, name='teacher_timetable'),
    path('subjects/', views.subject_list, name='subject_list'),
    path('subjects/<int:subject_id>/edit/', views.subject_edit, name='subject_edit'),
    path('subjects/<int:subject_id>/delete/', views.subject_delete, name='subject_delete'),
    path('assignments/', views.subject_assignment_list, name='subject_assignment_list'),
    path('assignments/<int:assignment_id>/delete/', views.delete_assignment, name='delete_assignment'),
]
