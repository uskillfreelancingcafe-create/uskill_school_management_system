from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.utils.html import format_html
from .models import User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'full_name_display', 'role_badge', 'email', 'phone_number', 'is_active_badge', 'last_login')
    list_filter = ('role', 'is_active', 'is_staff', 'is_superuser')
    search_fields = ('username', 'first_name', 'last_name', 'email', 'phone_number')
    ordering = ('-date_joined',)
    list_per_page = 30

    def full_name_display(self, obj):
        name = obj.get_full_name()
        return name if name else "-"
    full_name_display.short_description = "Full Name"

    def role_badge(self, obj):
        colors = {
            'ADMIN': '#dc2626',
            'TEACHER': '#2563eb',
            'ACCOUNTANT': '#7c3aed',
            'STUDENT': '#16a34a',
            'PARENT': '#0891b2'
        }
        color = colors.get(obj.role, '#64748b')
        return format_html(
            '<span style="background-color: {}; color: white; padding: 3px 10px; border-radius: 12px; font-weight: 600; font-size: 11px; display: inline-block;">{}</span>',
            color,
            obj.get_role_display()
        )
    role_badge.short_description = "Role"

    def is_active_badge(self, obj):
        if obj.is_active:
            return format_html('<span style="color: #16a34a; font-weight: 600;">&#10004; Active</span>')
        return format_html('<span style="color: #dc2626; font-weight: 600;">&#10008; Inactive</span>')
    is_active_badge.short_description = "Status"

    # Add custom fields to the edit forms
    fieldsets = UserAdmin.fieldsets + (
        ('School Role & Profile Info', {'fields': ('role', 'phone_number', 'address', 'profile_picture')}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('School Role & Profile Info', {'fields': ('role', 'phone_number', 'address', 'profile_picture')}),
    )
