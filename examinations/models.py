from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from core.models import AcademicSession, AcademicTerm
from academics.models import ClassLevel, Section, Subject
from students.models import Student

class GradeScale(models.Model):
    """
    Grading rules (e.g., 80-100 = A+ / GPA 5.0, 70-79 = A / GPA 4.0, etc.)
    """
    grade_name = models.CharField(max_length=10, help_text="e.g. A+, A, B, F")
    min_score = models.DecimalField(max_digits=5, decimal_places=2, help_text="Minimum marks percentage (e.g. 80.00)")
    max_score = models.DecimalField(max_digits=5, decimal_places=2, help_text="Maximum marks percentage (e.g. 100.00)")
    grade_point = models.DecimalField(max_digits=3, decimal_places=2, help_text="e.g. 5.00, 4.00")
    remark = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. Outstanding, Satisfactory, Fail")

    class Meta:
        ordering = ['-min_score']

    def __str__(self):
        return f"{self.grade_name} ({self.min_score}% - {self.max_score}%)"


class Exam(models.Model):
    """
    An examination event (e.g., First Term Exam 2026, Annual Exam)
    """
    name = models.CharField(max_length=150, help_text="e.g. Mid-Term Examination")
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE, related_name='exams')
    term = models.ForeignKey(AcademicTerm, on_delete=models.SET_NULL, null=True, blank=True, related_name='exams')
    start_date = models.DateField()
    end_date = models.DateField()
    is_published = models.BooleanField(
        default=False,
        help_text="Check this to publish results. Students/Parents will only see published results."
    )

    def __str__(self):
        return f"{self.name} ({self.session.name})"


class ExamSubject(models.Model):
    """
    Configures an exam for a specific Class & Subject (date, full marks, pass marks)
    """
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name='exam_subjects')
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='exam_subjects')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    exam_date = models.DateField(blank=True, null=True)
    full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=100.00)
    pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=33.00)

    class Meta:
        unique_together = ('exam', 'class_level', 'subject')
        verbose_name = "Exam Subject Configuration"
        verbose_name_plural = "Exam Subject Configurations"

    def __str__(self):
        return f"{self.exam.name} - {self.class_level.name} - {self.subject.name}"


class StudentMark(models.Model):
    """
    The marks scored by a student in an ExamSubject
    """
    exam_subject = models.ForeignKey(ExamSubject, on_delete=models.CASCADE, related_name='marks')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='exam_marks')
    marks_obtained = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.00,
        validators=[MinValueValidator(0.00)]
    )
    is_absent = models.BooleanField(default=False)
    remarks = models.CharField(max_length=150, blank=True, null=True)

    class Meta:
        unique_together = ('exam_subject', 'student')

    def __str__(self):
        return f"{self.student.full_name} - {self.exam_subject.subject.name}: {self.marks_obtained}"

    @property
    def percentage(self):
        if self.exam_subject.full_marks > 0 and not self.is_absent:
            return round((self.marks_obtained / self.exam_subject.full_marks) * 100, 2)
        return 0.00

    @property
    def is_passed(self):
        if self.is_absent:
            return False
        return self.marks_obtained >= self.exam_subject.pass_marks

    def get_grade(self):
        """Looks up the grade scale automatically based on score percentage"""
        if self.is_absent:
            return "Absent"
        pct = self.percentage
        scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).first()
        return scale.grade_name if scale else "N/A"

    def get_grade_point(self):
        if self.is_absent:
            return 0.00
        pct = self.percentage
        scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).first()
        return scale.grade_point if scale else 0.00