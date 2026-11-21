from django.contrib import admin
from .models import ClassLevel, Section, Subject, ClassSubject, ClassPeriod, TimetableEntry

class SectionInline(admin.TabularInline):
    model = Section
    extra = 1

@admin.register(ClassPeriod)
class ClassPeriodAdmin(admin.ModelAdmin):
    list_display = ('period_number', 'name', 'start_time', 'end_time', 'is_break')
    ordering = ('period_number', 'start_time')

@admin.register(TimetableEntry)
class TimetableEntryAdmin(admin.ModelAdmin):
    list_display = ('day_of_week', 'period', 'class_level', 'section', 'subject', 'teacher', 'room', 'session')
    list_filter = ('session', 'class_level', 'day_of_week', 'teacher')
    search_fields = ('subject__name', 'room', 'teacher__username', 'teacher__first_name', 'teacher__last_name')

@admin.register(ClassLevel)
class ClassLevelAdmin(admin.ModelAdmin):
    list_display = ('name', 'numeric_order')
    inlines = [SectionInline]

@admin.register(Section)
class SectionAdmin(admin.ModelAdmin):
    list_display = ('name', 'class_level', 'capacity')
    list_filter = ('class_level',)

@admin.register(Subject)
class SubjectAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'is_optional')
    search_fields = ('name', 'code')

@admin.register(ClassSubject)
class ClassSubjectAdmin(admin.ModelAdmin):
    list_display = ('class_level', 'section', 'subject', 'teacher')
    list_filter = ('class_level', 'teacher')