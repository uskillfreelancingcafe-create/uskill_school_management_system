from django.contrib import admin
from .models import GradeScale, Exam, ExamSubject, StudentMark

@admin.register(GradeScale)
class GradeScaleAdmin(admin.ModelAdmin):
    list_display = ('grade_name', 'min_score', 'max_score', 'grade_point', 'remark')
    ordering = ('-min_score',)

class ExamSubjectInline(admin.TabularInline):
    model = ExamSubject
    extra = 1

@admin.register(Exam)
class ExamAdmin(admin.ModelAdmin):
    list_display = ('name', 'session', 'term', 'start_date', 'end_date', 'is_published')
    list_filter = ('session', 'term', 'is_published')
    list_editable = ('is_published',)
    inlines = [ExamSubjectInline]

@admin.register(ExamSubject)
class ExamSubjectAdmin(admin.ModelAdmin):
    list_display = ('exam', 'class_level', 'subject', 'exam_date', 'full_marks', 'pass_marks')
    list_filter = ('exam', 'class_level', 'subject')

@admin.register(StudentMark)
class StudentMarkAdmin(admin.ModelAdmin):
    list_display = ('student', 'exam_subject', 'marks_obtained', 'is_absent', 'get_calculated_grade', 'is_passed')
    list_filter = ('exam_subject__exam', 'exam_subject__class_level', 'exam_subject__subject', 'is_absent')
    search_fields = ('student__first_name', 'student__last_name', 'student__admission_number')

    def get_calculated_grade(self, obj):
        return obj.get_grade()
    get_calculated_grade.short_description = "Grade"