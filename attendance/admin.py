from django.contrib import admin
from .models import StudentAttendance, StaffAttendance

@admin.register(StudentAttendance)
class StudentAttendanceAdmin(admin.ModelAdmin):
    list_display = ('student', 'date', 'class_level', 'section', 'status', 'marked_by')
    list_filter = ('status', 'class_level', 'section', 'date')
    search_fields = ('student__first_name', 'student__last_name', 'student__admission_number')


@admin.register(StaffAttendance)
class StaffAttendanceAdmin(admin.ModelAdmin):
    list_display = ('staff', 'date', 'status', 'marked_by')
    list_filter = ('status', 'date')
    search_fields = ('staff__user__first_name', 'staff__user__last_name', 'staff__employee_id')
