from django.contrib import admin
from django.urls import path, include, re_path
from django.conf import settings
from django.conf.urls.static import static
from django.views.static import serve
from django.contrib.auth import views as auth_views
from accounts.views import (
    RoleBasedLoginView, switch_active_school, logout_school,
    password_reset_request, password_reset_confirm
)
from core.views import (
    public_home, dashboard, teacher_dashboard, school_settings,
    notice_list, notice_create, notice_edit, notice_delete,
    notice_toggle_pin, notice_toggle_status,
    school_register, school_explore,
    platform_dashboard, platform_toggle_school, platform_delete_school,
    platform_login_as_school_admin, platform_return_to_master,
    platform_approve_school, platform_reject_school,
    platform_reset_school_admin_password, platform_update_settings, serve_media_file
)
from students.views import student_portal

urlpatterns = [
    path('admin/', admin.site.urls),

    # Authentication & Role Entry
    path('login/', RoleBasedLoginView.as_view(), name='login'),
    path('logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('password-reset/', password_reset_request, name='password_reset_request'),
    path('password-reset-confirm/<str:uidb64>/<str:token>/', password_reset_confirm, name='password_reset_confirm'),
    path('switch-school/<slug:slug>/', switch_active_school, name='switch_active_school'),
    path('logout-school/<slug:slug>/', logout_school, name='logout_school'),

    # Public Institutional Website
    path('', public_home, name='public_home'),
    path('home/', public_home, name='public_home_alt'),
    path('register-school/', school_register, name='school_register'),
    path('schools/', school_explore, name='school_explore'),

    # Path-Prefix School Public Website & Portals (works on any host or domain)
    path('s/<slug:slug>/', public_home, name='school_public_home'),
    path('s/<slug:slug>/home/', public_home, name='school_public_home_alt'),
    path('s/<slug:slug>/dashboard/', dashboard, name='school_dashboard'),
    path('s/<slug:slug>/portal/', student_portal, name='school_portal_tenant'),
    path('s/<slug:slug>/teacher/portal/', teacher_dashboard, name='school_teacher_portal'),
    path('s/<slug:slug>/login/', RoleBasedLoginView.as_view(), name='school_login'),
    path('s/<slug:slug>/password-reset/', password_reset_request, name='school_password_reset_request'),

    # SaaS Multi-School Platform Control (SuperAdmin)
    path('platform/', platform_dashboard, name='platform_dashboard'),
    path('platform/settings/', platform_update_settings, name='platform_update_settings'),
    path('platform/schools/<int:school_id>/approve/', platform_approve_school, name='platform_approve_school'),
    path('platform/schools/<int:school_id>/reject/', platform_reject_school, name='platform_reject_school'),
    path('platform/schools/<int:school_id>/reset-admin-password/', platform_reset_school_admin_password, name='platform_reset_school_admin_password'),
    path('platform/schools/<int:school_id>/toggle/', platform_toggle_school, name='platform_toggle_school'),
    path('platform/schools/<int:school_id>/delete/', platform_delete_school, name='platform_delete_school'),
    path('platform/schools/<int:school_id>/login-as-admin/', platform_login_as_school_admin, name='platform_login_as_school_admin'),
    path('platform/return-to-master/', platform_return_to_master, name='platform_return_to_master'),

    # Notice Manager
    path('notices/', notice_list, name='notice_list'),
    path('notices/create/', notice_create, name='notice_create'),
    path('notices/<int:notice_id>/edit/', notice_edit, name='notice_edit'),
    path('notices/<int:notice_id>/delete/', notice_delete, name='notice_delete'),
    path('notices/<int:notice_id>/toggle-pin/', notice_toggle_pin, name='notice_toggle_pin'),
    path('notices/<int:notice_id>/toggle-status/', notice_toggle_status, name='notice_toggle_status'),

    # Dashboard & Institutional Settings
    path('dashboard/', dashboard, name='dashboard'),
    path('teacher/portal/', teacher_dashboard, name='teacher_portal'),
    path('settings/', school_settings, name='school_settings'),
    path('portal/', student_portal, name='student_portal'),
    path('users/', include('accounts.urls')),

    # Students App
    path('students/', include('students.urls')),

    # Examinations App
    path('examinations/', include('examinations.urls')),

    # Academics App
    path('academics/', include('academics.urls')),

    # Staff App
    path('staff/', include('staff.urls')),

    # Finance App
    path('finance/', include('finance.urls')),

    # Attendance App
    path('attendance/', include('attendance.urls')),
]

# Media file handling (serves persisted DB media with local MEDIA_ROOT fallback)
urlpatterns += [
    re_path(r'^media/(?P<path>.*)$', serve_media_file, name='serve_media'),
]
