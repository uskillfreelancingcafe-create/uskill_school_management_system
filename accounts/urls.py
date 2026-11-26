from django.urls import path
from . import views

urlpatterns = [
    path('', views.user_list, name='user_list'),
    path('create/', views.user_create, name='user_create'),
    path('change-password/', views.change_my_password, name='change_my_password'),
    path('<int:user_id>/edit/', views.user_edit, name='user_edit'),
    path('<int:user_id>/password/', views.user_change_password, name='user_change_password'),
    path('<int:user_id>/reset-password/', views.user_reset_password, name='user_reset_password'),
    path('<int:user_id>/toggle-status/', views.user_toggle_status, name='user_toggle_status'),
]
