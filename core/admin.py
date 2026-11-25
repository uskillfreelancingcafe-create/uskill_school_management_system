from django.contrib import admin
from .models import SchoolSetting, AcademicSession, AcademicTerm, Notice

@admin.register(SchoolSetting)
class SchoolSettingAdmin(admin.ModelAdmin):
    list_display = ('school_name', 'phone', 'email')

@admin.register(AcademicSession)
class AcademicSessionAdmin(admin.ModelAdmin):
    list_display = ('name', 'start_date', 'end_date', 'is_current')
    list_editable = ('is_current',)

@admin.register(AcademicTerm)
class AcademicTermAdmin(admin.ModelAdmin):
    list_display = ('name', 'session', 'is_current')
    list_filter = ('session',)
    list_editable = ('is_current',)

@admin.register(Notice)
class NoticeAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'published_date', 'is_pinned', 'is_active')
    list_filter = ('category', 'is_pinned', 'is_active')
    search_fields = ('title', 'content')
    list_editable = ('is_pinned', 'is_active')