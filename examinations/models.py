from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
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


def is_junior_class(class_level):
    """
    Returns True for junior secondary classes (Grades 6 to 8)
    where separate CQ/MCQ passing is not mandatory and Bangla/English papers are combined.
    """
    if not class_level:
        return False
    if hasattr(class_level, 'numeric_order') and class_level.numeric_order is not None:
        if class_level.numeric_order in [6, 7, 8]:
            return True
        if class_level.numeric_order in [9, 10]:
            return False
    if hasattr(class_level, 'name') and class_level.name:
        name_lower = class_level.name.lower()
        if any(g in name_lower for g in ['class 6', 'class 7', 'class 8', 'grade 6', 'grade 7', 'grade 8', 'six', 'seven', 'eight']):
            return True
        if any(g in name_lower for g in ['class 9', 'class 10', 'grade 9', 'grade 10', 'nine', 'ten']):
            return False
    if hasattr(class_level, 'has_groups'):
        return not class_level.has_groups
    return False


def get_combined_subject_type(subject_code, subject_name=""):
    """
    Identifies whether a subject is Bangla 1st/2nd Paper or English 1st/2nd Paper.
    Returns:
        ('BANGLA', 1) for Bangla 1st Paper
        ('BANGLA', 2) for Bangla 2nd Paper
        ('ENGLISH', 1) for English 1st Paper
        ('ENGLISH', 2) for English 2nd Paper
        None for other subjects
    """
    code = (subject_code or '').strip().upper()
    name = (subject_name or '').strip().upper()

    if code == 'BAN101' or 'BANGLA 1' in name or 'BANGLA 1ST' in name or 'BENGALI 1ST' in name:
        return ('BANGLA', 1)
    if code in ('BAN102J', 'BAN102') or 'BANGLA 2' in name or 'BANGLA 2ND' in name or 'BENGALI 2ND' in name:
        return ('BANGLA', 2)
    if code == 'ENG101' or 'ENGLISH 1' in name or 'ENGLISH 1ST' in name:
        return ('ENGLISH', 1)
    if code in ('ENG102J', 'ENG102') or 'ENGLISH 2' in name or 'ENGLISH 2ND' in name:
        return ('ENGLISH', 2)
    return None


def _resolve_grade_and_gp(percentage, is_passed):
    if not is_passed:
        return "F", Decimal('0.00')
    scale = GradeScale.objects.filter(min_score__lte=percentage, max_score__gte=percentage).exclude(grade_name__iexact='F').first()
    if scale:
        return scale.grade_name, scale.grade_point
    # Standard NCTB secondary grade thresholds fallback
    if percentage >= 80:
        return 'A+', Decimal('5.00')
    elif percentage >= 70:
        return 'A', Decimal('4.00')
    elif percentage >= 60:
        return 'A-', Decimal('3.50')
    elif percentage >= 50:
        return 'B', Decimal('3.00')
    elif percentage >= 40:
        return 'C', Decimal('2.00')
    elif percentage >= 33:
        return 'D', Decimal('1.00')
    return 'F', Decimal('0.00')


def resolve_overall_grade_and_remark(gpa, is_passed=True):
    """
    Determines overall Letter Grade and Remark based on GPA and pass status.
    If student failed any subject (is_passed=False) or gpa < 1.00:
        returns ('F', 'Fail')
    Otherwise maps GPA:
        GPA == 5.00 -> 'A+', 'Outstanding'
        4.00 <= GPA < 5.00 -> 'A', 'Very Good'
        3.50 <= GPA < 4.00 -> 'A-', 'Good'
        3.00 <= GPA < 3.50 -> 'B', 'Satisfactory'
        2.00 <= GPA < 3.00 -> 'C', 'Acceptable'
        1.00 <= GPA < 2.00 -> 'D', 'Passing'
        < 1.00 -> 'F', 'Fail'
    """
    if not is_passed:
        return 'F', 'Fail'

    try:
        gpa_dec = Decimal(str(gpa)) if gpa is not None else Decimal('0.00')
    except Exception:
        gpa_dec = Decimal('0.00')

    if gpa_dec < Decimal('1.00'):
        return 'F', 'Fail'

    scale = GradeScale.objects.filter(
        grade_point__lte=gpa_dec
    ).exclude(grade_name__iexact='F').order_by('-grade_point').first()
    if scale:
        return scale.grade_name, scale.remark or ''

    if gpa_dec >= Decimal('5.00'):
        return 'A+', 'Outstanding'
    elif gpa_dec >= Decimal('4.00'):
        return 'A', 'Very Good'
    elif gpa_dec >= Decimal('3.50'):
        return 'A-', 'Good'
    elif gpa_dec >= Decimal('3.00'):
        return 'B', 'Satisfactory'
    elif gpa_dec >= Decimal('2.00'):
        return 'C', 'Acceptable'
    elif gpa_dec >= Decimal('1.00'):
        return 'D', 'Passing'
    return 'F', 'Fail'



def _compute_combined_context(p1_mark, p2_mark, family, is_junior=None):
    """
    Computes combined marks, pass/fail, percentage, grade, and GP for combined companion papers.
    For junior classes (Grades 6 to 8): base is 150 marks (100+50), pass mark is 49.50 (33% of 150).
    For senior classes (Grades 9 to 10): base is 200 marks (100+100), pass mark is 66.00 (33% of 200).
    """
    if is_junior is None:
        cl = p1_mark.exam_subject.class_level if (p1_mark and hasattr(p1_mark, 'exam_subject')) else None
        is_junior = is_junior_class(cl)

    p1_absent = p1_mark.is_absent if p1_mark else False
    p2_absent = p2_mark.is_absent if p2_mark else False

    p1_score = Decimal('0.00') if p1_absent or not p1_mark else Decimal(str(p1_mark.marks_obtained or '0.00'))
    p2_score = Decimal('0.00') if p2_absent or not p2_mark else Decimal(str(p2_mark.marks_obtained or '0.00'))

    combined_score = round(p1_score + p2_score, 2)
    p1_full_raw = p1_mark.exam_subject.full_marks if (p1_mark and hasattr(p1_mark, 'exam_subject')) else Decimal('100.00')
    p2_full_raw = p2_mark.exam_subject.full_marks if (p2_mark and hasattr(p2_mark, 'exam_subject')) else (Decimal('50.00') if is_junior else Decimal('100.00'))
    p1_full = Decimal(str(p1_full_raw))
    p2_full = Decimal(str(p2_full_raw))
    combined_full = p1_full + p2_full
    combined_pass = Decimal('49.50') if is_junior else round(combined_full * Decimal('0.33'), 2)

    # Pass condition: combined score >= combined_pass and not absent in both papers
    is_passed = (combined_score >= combined_pass) and not (p1_absent and p2_absent)

    pct = round((float(combined_score) / float(combined_full)) * 100, 2)
    grade, gp = _resolve_grade_and_gp(pct, is_passed)

    reasons = []
    if not is_passed:
        if p1_absent and p2_absent:
            reasons.append(f"Absent in both {family.title()} papers")
        else:
            reasons.append(f"Failed Combined {family.title()} ({combined_score:g} / {combined_pass:g})")

    return {
        'family': family,
        'paper1_mark': p1_mark,
        'paper2_mark': p2_mark,
        'combined_score': combined_score,
        'combined_full': combined_full,
        'combined_pass': combined_pass,
        'is_passed': is_passed,
        'percentage': pct,
        'grade': grade,
        'grade_point': gp,
        'failure_reasons': reasons,
        'standalone_fallback': False,
    }


def link_combined_marks(marks_list, class_level=None):
    """
    Links companion marks in memory for combined papers (Bangla 1st/2nd, English 1st/2nd)
    across all classes to avoid N+1 queries.
    Pre-populates `_combined_cache` across all provided StudentMark instances.
    """
    if not marks_list:
        return

    cl = class_level or (marks_list[0].exam_subject.class_level if hasattr(marks_list[0], 'exam_subject') else None)
    is_jr = is_junior_class(cl)

    grouped = {}
    for m in marks_list:
        if not hasattr(m, 'exam_subject') or not m.exam_subject:
            continue
        sub = m.exam_subject.subject
        comb_type = get_combined_subject_type(sub.code, sub.name)
        if comb_type:
            family, p_num = comb_type
            key = (m.student_id, family)
            grouped.setdefault(key, {})[p_num] = m

    for (sid, family), papers in grouped.items():
        if 1 in papers and 2 in papers:
            ctx = _compute_combined_context(papers[1], papers[2], family, is_junior=is_jr)
            papers[1]._combined_cache = ctx
            papers[2]._combined_cache = ctx


def prepare_marksheet_marks(marks_list, class_level=None):
    """
    Prepares student marks for the marksheet table:
    - Pairs combined companion papers (Bangla 1st & 2nd, English 1st & 2nd) so Paper 1
      is immediately followed by Paper 2.
    - Annotates `m.is_combined_head = True` on Paper 1 (so Grade, GP, and Status span 2 rows).
    - Annotates `m.is_combined_companion = True` on Paper 2 (so Grade, GP, and Status cells are omitted).
    - Annotates `m.combined_rowspan = 2` on Paper 1, `0` on Paper 2, and `1` on standalone marks.
    """
    if not marks_list:
        return []

    cl = class_level or (marks_list[0].exam_subject.class_level if hasattr(marks_list[0], 'exam_subject') else None)
    link_combined_marks(marks_list, cl)

    ordered_marks = []
    seen_marks = set()

    for m in marks_list:
        if m in seen_marks:
            continue

        comb = m.get_combined_context() if hasattr(m, 'get_combined_context') else None
        if comb and not comb.get('standalone_fallback') and comb.get('paper1_mark') and comb.get('paper2_mark'):
            p1 = comb['paper1_mark']
            p2 = comb['paper2_mark']

            p1.is_combined_head = True
            p1.is_combined_companion = False
            p1.combined_rowspan = 2

            p2.is_combined_head = False
            p2.is_combined_companion = True
            p2.combined_rowspan = 0

            ordered_marks.append(p1)
            ordered_marks.append(p2)
            seen_marks.add(p1)
            seen_marks.add(p2)
        else:
            m.is_combined_head = False
            m.is_combined_companion = False
            m.combined_rowspan = 1
            ordered_marks.append(m)
            seen_marks.add(m)

    return ordered_marks


def get_curriculum_subject_grade_points(marks, class_level=None):
    """
    Calculates grade points for GPA:
    Combined subjects (Bangla and English) count as 1 curriculum subject each with their combined grade point.
    """
    if not marks:
        return []

    cl = class_level or (marks[0].exam_subject.class_level if hasattr(marks[0], 'exam_subject') else None)
    link_combined_marks(marks, cl)

    gps = []
    handled_families = set()

    for m in marks:
        if m.is_absent:
            continue
        comb = m.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            family = comb['family']
            if family in handled_families:
                continue
            handled_families.add(family)
            gps.append(float(comb['grade_point']))
        else:
            gps.append(float(m.get_grade_point()))

    return gps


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

    def clean(self):
        super().clean()
        if not self.is_absent and hasattr(self, 'exam_subject') and self.exam_subject:
            es = self.exam_subject
            if self.cq_marks is not None:
                if self.cq_marks < Decimal('0.00'):
                    raise ValidationError({'cq_marks': 'CQ marks cannot be negative.'})
                if es.has_cq and self.cq_marks > es.cq_full_marks:
                    raise ValidationError({'cq_marks': f'CQ marks ({self.cq_marks:g}) cannot exceed full marks ({es.cq_full_marks:g}).'})
            if self.mcq_marks is not None:
                if self.mcq_marks < Decimal('0.00'):
                    raise ValidationError({'mcq_marks': 'MCQ marks cannot be negative.'})
                if es.has_mcq and self.mcq_marks > es.mcq_full_marks:
                    raise ValidationError({'mcq_marks': f'MCQ marks ({self.mcq_marks:g}) cannot exceed full marks ({es.mcq_full_marks:g}).'})
            if self.practical_marks is not None:
                if self.practical_marks < Decimal('0.00'):
                    raise ValidationError({'practical_marks': 'Practical marks cannot be negative.'})
                if es.has_practical and self.practical_marks > es.practical_full_marks:
                    raise ValidationError({'practical_marks': f'Practical marks ({self.practical_marks:g}) cannot exceed full marks ({es.practical_full_marks:g}).'})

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

    def get_combined_context(self):
        """
        Returns the combined evaluation context if this mark belongs to a combined
        junior subject (Bangla 1st/2nd or English 1st/2nd in Grades 6-8).
        Returns None for senior classes or non-combined subjects.
        """
        if not hasattr(self, 'exam_subject') or not self.exam_subject:
            return None

        cl = self.exam_subject.class_level
        if not is_junior_class(cl):
            return None

        sub = self.exam_subject.subject
        comb_type = get_combined_subject_type(sub.code, sub.name)
        if not comb_type:
            return None

        if hasattr(self, '_combined_cache') and self._combined_cache is not None:
            return self._combined_cache

        family, p_num = comb_type
        companion_p_num = 2 if p_num == 1 else 1

        # Look up companion mark in database
        companion_mark = None
        if self.student_id and self.exam_subject.exam_id:
            all_marks = StudentMark.objects.filter(
                student_id=self.student_id,
                exam_subject__exam_id=self.exam_subject.exam_id,
                exam_subject__class_level_id=self.exam_subject.class_level_id
            ).select_related('exam_subject__subject')

            for m in all_marks:
                if m.id == self.id:
                    continue
                m_sub = m.exam_subject.subject
                m_type = get_combined_subject_type(m_sub.code, m_sub.name)
                if m_type == (family, companion_p_num):
                    companion_mark = m
                    break

        if companion_mark:
            p1 = self if p_num == 1 else companion_mark
            p2 = companion_mark if p_num == 1 else self
            ctx = _compute_combined_context(p1, p2, family)
            self._combined_cache = ctx
            companion_mark._combined_cache = ctx
            return ctx
        else:
            # Companion mark not entered yet in system - fallback to standalone evaluation
            standalone_passed = (self.marks_obtained >= self.exam_subject.pass_marks) and not self.is_absent
            pct = round((float(self.marks_obtained) / float(self.exam_subject.full_marks)) * 100, 2) if self.exam_subject.full_marks > 0 else 0.00
            grade, gp = _resolve_grade_and_gp(pct, standalone_passed)
            ctx = {
                'family': family,
                'paper1_mark': self if p_num == 1 else None,
                'paper2_mark': self if p_num == 2 else None,
                'combined_score': self.marks_obtained,
                'combined_full': self.exam_subject.full_marks,
                'combined_pass': self.exam_subject.pass_marks,
                'is_passed': standalone_passed,
                'percentage': pct,
                'grade': grade,
                'grade_point': gp,
                'failure_reasons': [f"Below Pass Mark ({self.marks_obtained:g} / {self.exam_subject.pass_marks:g})"] if not standalone_passed and not self.is_absent else [],
                'standalone_fallback': True,
            }
            self._combined_cache = ctx
            return ctx

    @property
    def percentage(self):
        if self.is_absent:
            return 0.00
        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['percentage']
        if self.exam_subject.full_marks > 0:
            return round((float(self.marks_obtained) / float(self.exam_subject.full_marks)) * 100, 2)
        return 0.00

    @property
    def is_passed(self):
        """
        Pass criteria:
        - For senior classes (Grades 9 & 10): Board rules strictly enforced (CQ, MCQ, Practical passed separately + overall pass mark).
        - For junior classes (Grades 6 to 8): CQ and MCQ passes are NOT mandatory.
          Bangla 1st + 2nd and English 1st + 2nd are combined out of 150 (Pass >= 49.50).
        """
        if self.is_absent:
            return False

        es = self.exam_subject
        cl = es.class_level

        # Senior classes (Grades 9 and 10): separate CQ, MCQ, and Practical passing is mandatory
        if not is_junior_class(cl):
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

            # Overall total pass mark check for senior classes
            if self.marks_obtained < es.pass_marks:
                return False

            return True

        # Junior classes (Grades 6 to 8): CQ and MCQ passes are NOT mandatory
        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['is_passed']

        # Standalone junior subject (or companion mark not yet entered)
        return self.marks_obtained >= es.pass_marks

    @property
    def failure_reasons(self):
        """Returns human-readable failure details if any"""
        if self.is_absent:
            return ["Absent"]

        es = self.exam_subject
        cl = es.class_level

        # Senior classes
        if not is_junior_class(cl):
            reasons = []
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

        # Junior classes (Grades 6 to 8)
        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['failure_reasons']

        if self.marks_obtained < es.pass_marks:
            return [f"Below Pass Mark ({self.marks_obtained:g} / {es.pass_marks:g})"]
        return []

    def get_grade(self):
        """Looks up the grade scale automatically based on score percentage"""
        if self.is_absent:
            return "Absent"
        if not self.is_passed:
            return "F"
        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['grade']
        pct = self.percentage
        scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).exclude(grade_name__iexact='F').first()
        if scale:
            return scale.grade_name
        grade, _ = _resolve_grade_and_gp(pct, True)
        return grade

    def get_grade_point(self):
        if self.is_absent or not self.is_passed:
            return Decimal('0.00')
        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['grade_point']
        pct = self.percentage
        scale = GradeScale.objects.filter(min_score__lte=pct, max_score__gte=pct).exclude(grade_name__iexact='F').first()
        if scale:
            return scale.grade_point
        _, gp = _resolve_grade_and_gp(pct, True)
        return gp
