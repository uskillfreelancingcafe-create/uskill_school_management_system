from django.contrib import admin
from django import forms
from django.db import models
from .models import Student, StudentEnrollment

class StudentEnrollmentInline(admin.TabularInline):
    model = StudentEnrollment
    extra = 1

@admin.register(Student)
class StudentAdmin(admin.ModelAdmin):
    list_display = ('admission_number', 'full_name', 'gender', 'parent_name', 'parent_phone', 'is_active')
    search_fields = ('admission_number', 'first_name', 'last_name', 'parent_phone')
    list_filter = ('gender', 'is_active')
    inlines = [StudentEnrollmentInline]

    # This replaces the clunky calendar with the browser's modern date/year picker:
    formfield_overrides = {
        models.DateField: {'widget': forms.DateInput(attrs={'type': 'date'})},
    }

@admin.register(StudentEnrollment)
class StudentEnrollmentAdmin(admin.ModelAdmin):
    list_display = ('student', 'session', 'class_level', 'section', 'roll_number')
    list_filter = ('session', 'class_level', 'section')
    search_fields = ('student__first_name', 'student__last_name', 'student__admission_number', 'roll_number')