from django.contrib import admin
from .models import ClassLevel, Section, Subject, ClassSubject

class SectionInline(admin.TabularInline):
    model = Section
    extra = 1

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