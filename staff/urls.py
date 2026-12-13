from django.urls import path
from . import views

urlpatterns = [
    path('', views.staff_list, name='staff_list'),
    path('add/', views.staff_create, name='staff_create'),
    path('<int:staff_id>/', views.staff_detail, name='staff_detail'),
    path('<int:staff_id>/edit/', views.staff_edit, name='staff_edit'),
    path('<int:staff_id>/reset-password/', views.reset_staff_account, name='reset_staff_account'),
    path('<int:staff_id>/id-card/pdf/', views.staff_id_card_pdf, name='staff_id_card_pdf'),
    path('id-cards/', views.bulk_staff_id_cards_view, name='bulk_staff_id_cards_view'),
    path('id-cards/pdf/', views.bulk_staff_id_cards_pdf, name='bulk_staff_id_cards_pdf'),
    path('departments/', views.department_list, name='department_list'),
]
