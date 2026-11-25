from django.urls import path
from . import views

urlpatterns = [
    path('', views.user_list, name='user_list'),
    path('create/', views.user_create, name='user_create'),
    path('<int:user_id>/edit/', views.user_edit, name='user_edit'),
    path('<int:user_id>/password/', views.user_change_password, name='user_change_password'),
    path('<int:user_id>/toggle-status/', views.user_toggle_status, name='user_toggle_status'),
]
