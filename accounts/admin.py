from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import User

@admin.register(User)
class CustomUserAdmin(UserAdmin):
    # Display these columns in the user list view
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff')
    list_filter = ('role', 'is_staff', 'is_superuser', 'is_active')
    
    # Add our custom fields to the edit forms
    fieldsets = UserAdmin.fieldsets + (
        ('School Role & Info', {'fields': ('role', 'phone_number', 'address', 'profile_picture')}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ('School Role & Info', {'fields': ('role', 'phone_number', 'address', 'profile_picture')}),
    )