from django.contrib import admin
from .models import Department, Designation, StaffProfile

@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ('name',)

@admin.register(Designation)
class DesignationAdmin(admin.ModelAdmin):
    list_display = ('title', 'department')
    list_filter = ('department',)

@admin.register(StaffProfile)
class StaffProfileAdmin(admin.ModelAdmin):
    list_display = ('employee_id', 'get_name', 'department', 'designation', 'basic_salary', 'is_active')
    list_filter = ('department', 'designation', 'is_active', 'gender')
    search_fields = ('employee_id', 'user__first_name', 'user__last_name', 'user__username')

    def get_name(self, obj):
        return obj.user.get_full_name() or obj.user.username
    get_name.short_description = 'Staff Name'
    