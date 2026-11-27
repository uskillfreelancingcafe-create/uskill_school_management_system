from django.urls import path
from . import views

urlpatterns = [
    path('', views.staff_list, name='staff_list'),
    path('add/', views.staff_create, name='staff_create'),
    path('<int:staff_id>/', views.staff_detail, name='staff_detail'),
    path('<int:staff_id>/edit/', views.staff_edit, name='staff_edit'),
    path('<int:staff_id>/reset-password/', views.reset_staff_account, name='reset_staff_account'),
    path('departments/', views.department_list, name='department_list'),
]
