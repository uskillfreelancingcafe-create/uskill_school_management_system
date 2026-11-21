from decimal import Decimal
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
    Configures an exam for a specific Class & Subject (date, full marks, pass marks, and component breakdown)
    """
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name='exam_subjects')
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='exam_subjects')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    exam_date = models.DateField(blank=True, null=True)

    has_cq = models.BooleanField(default=True, help_text="Creative / Written component")
    cq_full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=70.00)
    cq_pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=23.00)

    has_mcq = models.BooleanField(default=True, help_text="Multiple Choice component")
    mcq_full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=30.00)
    mcq_pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=10.00)

    has_practical = models.BooleanField(default=False, help_text="Practical component")
    practical_full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    practical_pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)

    full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=100.00)
    pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=33.00)

    class Meta:
        unique_together = ('exam', 'class_level', 'subject')
        verbose_name = "Exam Subject Configuration"
        verbose_name_plural = "Exam Subject Configurations"

    def __str__(self):
        return f"{self.exam.name} - {self.class_level.name} - {self.subject.name}"

    def save(self, *args, **kwargs):
        if not self.pk and self.subject:
            # Inherit component marks distribution from Subject if not customized
            if hasattr(self.subject, 'has_cq'):
                if self.full_marks == Decimal('100.00') and self.pass_marks == Decimal('33.00'):
                    self.full_marks = self.subject.full_marks
                    self.pass_marks = self.subject.pass_marks
                self.has_cq = self.subject.has_cq
                self.cq_full_marks = self.subject.cq_full_marks
                self.cq_pass_marks = self.subject.cq_pass_marks
                self.has_mcq = self.subject.has_mcq
                self.mcq_full_marks = self.subject.mcq_full_marks
                self.mcq_pass_marks = self.subject.mcq_pass_marks
                self.has_practical = self.subject.has_practical
                self.practical_full_marks = self.subject.practical_full_marks
                self.practical_pass_marks = self.subject.practical_pass_marks
        super().save(*args, **kwargs)

    @property
    def breakdown_display(self):
        parts = []
        if self.has_cq:
            label = "WRITTEN" if not self.has_mcq and not self.has_practical else "CQ"
            parts.append(f"{label} {int(self.cq_full_marks) if self.cq_full_marks % 1 == 0 else self.cq_full_marks}")
        if self.has_mcq:
            parts.append(f"MCQ {int(self.mcq_full_marks) if self.mcq_full_marks % 1 == 0 else self.mcq_full_marks}")
        if self.has_practical:
            parts.append(f"PRACTICAL {int(self.practical_full_marks) if self.practical_full_marks % 1 == 0 else self.practical_full_marks}")
        return " + ".join(parts) if parts else f"{int(self.full_marks)} marks"


class StudentMark(models.Model):
    """
    The marks scored by a student in an ExamSubject across CQ, MCQ, and Practical components.
    """
    exam_subject = models.ForeignKey(ExamSubject, on_delete=models.CASCADE, related_name='marks')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='exam_marks')

    cq_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        validators=[MinValueValidator(0.00)]
    )
    mcq_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        validators=[MinValueValidator(0.00)]
    )
    practical_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        null=True,
        blank=True,
        default=None,
        validators=[MinValueValidator(0.00)]
    )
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

    def save(self, *args, **kwargs):
        if self.is_absent:
            self.cq_marks = Decimal('0.00')
            self.mcq_marks = Decimal('0.00')
            self.practical_marks = Decimal('0.00')
            self.marks_obtained = Decimal('0.00')
        else:
            has_components = (self.cq_marks is not None or self.mcq_marks is not None or self.practical_marks is not None)
            if has_components:
                cq = Decimal(str(self.cq_marks or '0.00'))
                mcq = Decimal(str(self.mcq_marks or '0.00'))
                prac = Decimal(str(self.practical_marks or '0.00'))
                self.marks_obtained = round(cq + mcq + prac, 2)
            else:
                self.marks_obtained = Decimal(str(self.marks_obtained or '0.00'))
        super().save(*args, **kwargs)

    @property
    def percentage(self):
        if self.exam_subject.full_marks > 0 and not self.is_absent:
            return round((float(self.marks_obtained) / float(self.exam_subject.full_marks)) * 100, 2)
        return 0.00

    @property
    def is_passed(self):
        """
        Pass criteria: A student must pass CQ, MCQ, and Practical separately (if required),
        as well as meet the overall pass mark.
        """
        if self.is_absent:
            return False

        es = self.exam_subject
        has_components = (self.cq_marks is not None or self.mcq_marks is not None or self.practical_marks is not None)

        if has_components:
            cq = Decimal(str(self.cq_marks or '0.00'))
            mcq = Decimal(str(self.mcq_marks or '0.00'))
            prac = Decimal(str(self.practical_marks or '0.00'))

            # 1. CQ separate pass check
            if es.has_cq and cq < es.cq_pass_marks:
                return False

            # 2. MCQ separate pass check
            if es.has_mcq and mcq < es.mcq_pass_marks:
                return False

            # 3. Practical separate pass check
            if es.has_practical and prac < es.practical_pass_marks:
                return False

        # Overall total pass mark check
        if self.marks_obtained < es.pass_marks:
            return False

        return True

    @property
    def failure_reasons(self):
        """Returns human-readable component failure details if any"""
        if self.is_absent:
            return ["Absent"]
        from decimal import Decimal
        reasons = []
        es = self.exam_subject
        cq = Decimal(str(self.cq_marks or '0.00'))
        mcq = Decimal(str(self.mcq_marks or '0.00'))
        prac = Decimal(str(self.practical_marks or '0.00'))

        if es.has_cq and cq < es.cq_pass_marks:
            reasons.append(f"Failed CQ ({cq:g} / {es.cq_pass_marks:g})")
        if es.has_mcq and mcq < es.mcq_pass_marks:
            reasons.append(f"Failed MCQ ({mcq:g} / {es.mcq_pass_marks:g})")
        if es.has_practical and prac < es.practical_pass_marks:
            reasons.append(f"Failed Practical ({prac:g} / {es.practical_pass_marks:g})")
        if self.marks_obtained < es.pass_marks and not reasons:
            reasons.append(f"Below Pass Mark ({self.marks_obtained:g} / {es.pass_marks:g})")
        return reasons

    def get_grade(self):
        """Looks up the grade scale automatically based on score percentage"""
        if self.is_absent:
            return "Absent"
        if not self.is_passed:
            return "F"
        pct = self.percentage
        scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).first()
        return scale.grade_name if scale else "N/A"

    def get_grade_point(self):
        if self.is_absent or not self.is_passed:
            return 0.00
        pct = self.percentage
        scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).first()
        return scale.grade_point if scale else 0.00
