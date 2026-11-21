from django.urls import path
from . import views

urlpatterns = [
    path('classes/', views.class_list, name='class_list'),
    path('promotion/', views.student_promotion, name='student_promotion'),
    path('subjects/', views.subject_list, name='subject_list'),
    path('assignments/', views.subject_assignment_list, name='subject_assignment_list'),
    path('assignments/<int:assignment_id>/delete/', views.delete_assignment, name='delete_assignment'),
]
