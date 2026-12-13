import math
from decimal import Decimal
from django.db import models
from django.core.validators import MinValueValidator, MaxValueValidator
from django.core.exceptions import ValidationError
from core.models import AcademicSession, AcademicTerm
from academics.models import ClassLevel, Section, Subject
from students.models import Student, StudentEnrollment

class GradeScale(models.Model):
    """
    Grading rules (e.g., 80-100 = A+ / GPA 5.0, 70-79 = A / GPA 4.0, etc.)
    """
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='grade_scales')
    grade_name = models.CharField(max_length=10, help_text="e.g. A+, A, B, F")
    min_score = models.DecimalField(max_digits=5, decimal_places=2, help_text="Minimum marks percentage (e.g. 80.00)")
    max_score = models.DecimalField(max_digits=5, decimal_places=2, help_text="Maximum marks percentage (e.g. 100.00)")
    grade_point = models.DecimalField(max_digits=3, decimal_places=2, help_text="e.g. 5.00, 4.00")
    remark = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. Outstanding, Satisfactory, Fail")

    class Meta:
        ordering = ['-min_score']

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.grade_name} ({self.min_score}% - {self.max_score}%)"


class Exam(models.Model):
    """
    An examination event (e.g., First Term Exam 2026, Annual Exam)
    """
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='exams')
    name = models.CharField(max_length=150, help_text="e.g. Mid-Term Examination")
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE, related_name='exams')
    term = models.ForeignKey(AcademicTerm, on_delete=models.SET_NULL, null=True, blank=True, related_name='exams')
    start_date = models.DateField()
    end_date = models.DateField()
    is_published = models.BooleanField(
        default=False,
        help_text="Check this to publish results. Students/Parents will only see published results."
    )

    def save(self, *args, **kwargs):
        if not self.school_id:
            if self.session and getattr(self.session, 'school_id', None):
                self.school = self.session.school
            else:
                from core.middleware import get_current_school
                self.school = get_current_school()
        super().save(*args, **kwargs)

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

    if code in ('BAN101', '101') or 'BANGLA 1' in name or 'BANGLA 1ST' in name or 'BENGALI 1ST' in name:
        return ('BANGLA', 1)
    if code in ('BAN102J', 'BAN102', '102', '102J') or 'BANGLA 2' in name or 'BANGLA 2ND' in name or 'BENGALI 2ND' in name:
        return ('BANGLA', 2)
    if code in ('ENG101', '107') or 'ENGLISH 1' in name or 'ENGLISH 1ST' in name:
        return ('ENGLISH', 1)
    if code in ('ENG102J', 'ENG102', '108', '108J') or 'ENGLISH 2' in name or 'ENGLISH 2ND' in name:
        return ('ENGLISH', 2)
    return None


def get_subject_religion_type(subject):
    """
    Identifies if a subject belongs to a specific religion:
    Returns 'islam', 'hindu', 'christian', 'buddhist', or None.
    """
    if not subject:
        return None
    name = (getattr(subject, 'name', '') or '').strip().lower()
    code = (getattr(subject, 'code', '') or '').strip().lower()
    group = (getattr(subject, 'group', '') or '').strip().lower()

    if 'islam' in name or 'islam' in group or code.startswith('isl') or code == '111':
        return 'islam'
    if 'hindu' in name or 'hindu' in group or code.startswith('hin') or code == '112':
        return 'hindu'
    if 'christ' in name or 'christ' in group or code.startswith('chr') or code == '113':
        return 'christian'
    if 'buddh' in name or 'buddh' in group or code.startswith('bud') or code == '114':
        return 'buddhist'
    return None


def is_student_applicable_for_subject_group(student_or_enrollment, subject, class_level=None):
    """
    Checks whether a subject is applicable to a student based on academic group.
    - If subject has no group or group is 'General' (or religion/common), returns True.
    - If class_level is junior (Grades 6-8, or has_groups=False), returns True.
    - For senior classes (Grades 9 & 10), subject.group must match the student's enrollment group.
    """
    if not subject:
        return True

    s_grp = (getattr(subject, 'group', '') or '').strip().lower()
    if not s_grp:
        return True

    # General / common / religion subjects are open to all groups
    if any(k in s_grp for k in ['general', 'islam', 'hindu', 'christ', 'buddh', 'common', 'compulsory', 'religion']):
        return True

    is_science_sub = 'science' in s_grp
    is_humanities_sub = 'humanities' in s_grp
    is_business_sub = ('business' in s_grp or 'commerce' in s_grp)

    if not (is_science_sub or is_humanities_sub or is_business_sub):
        return True

    # Resolve class_level if not provided
    cl = class_level
    if cl is None:
        if hasattr(student_or_enrollment, 'class_level') and student_or_enrollment.class_level:
            cl = student_or_enrollment.class_level

    # Resolve student object and student group
    std = getattr(student_or_enrollment, 'student', student_or_enrollment)
    std_grp = getattr(student_or_enrollment, 'group', None)

    if not std_grp and std and hasattr(std, 'enrollments'):
        if cl:
            enr = std.enrollments.filter(class_level=cl).first()
        else:
            enr = std.enrollments.order_by('-session__start_date', '-id').first()
        if enr:
            std_grp = enr.group
            if cl is None:
                cl = enr.class_level

    # If class is junior (Grades 6-8, has_groups=False), groups do not apply
    if cl and (is_junior_class(cl) or (hasattr(cl, 'has_groups') and not cl.has_groups)):
        return True

    if not std_grp:
        return False

    std_grp_lower = str(std_grp).strip().lower()

    if is_science_sub and 'science' in std_grp_lower:
        return True
    if is_humanities_sub and 'humanities' in std_grp_lower:
        return True
    if is_business_sub and ('business' in std_grp_lower or 'commerce' in std_grp_lower):
        return True

    return False


def _resolve_student_enrollment(student_or_enrollment, class_level=None, session=None):
    """
    Resolves (student, enrollment_or_none, class_level_or_none) from either a Student
    or StudentEnrollment instance.
    """
    if hasattr(student_or_enrollment, 'student_id') and hasattr(student_or_enrollment, 'class_level_id'):
        enr = student_or_enrollment
        std = getattr(enr, 'student', None)
        cl = class_level or getattr(enr, 'class_level', None)
        return std, enr, cl

    std = student_or_enrollment
    enr = None
    cl = class_level
    if std and hasattr(std, 'enrollments'):
        qs = std.enrollments.select_related('fourth_subject', 'class_level')
        if session is not None:
            s_qs = qs.filter(session=session)
            if cl is not None:
                s_qs = s_qs.filter(class_level=cl)
            enr = s_qs.order_by('-id').first()
        if enr is None and cl is not None:
            enr = qs.filter(class_level=cl).order_by('-session__start_date', '-id').first()
        if enr is None and cl is None:
            enr = qs.order_by('-session__start_date', '-id').first()
        if cl is None and enr is not None:
            cl = enr.class_level
    return std, enr, cl


def is_student_applicable_for_subject(student_or_enrollment, subject, class_level=None, session=None):
    """
    Determines if a subject is applicable for a given student based on:
    1. Religion (e.g. Islam/Hindu/Christian/Buddhist studies matching student's religion)
    2. Optional 4th Subject (Grades 9 & 10: if student's enrollment specifies fourth_subject,
       only that chosen optional 4th subject applies among is_optional=True subjects)
    3. Academic Group (Grades 9 & 10: Science vs Humanities vs Business Studies)
    """
    std, enr, cl = _resolve_student_enrollment(student_or_enrollment, class_level=class_level, session=session)

    # 1. Religion check
    rel_type = get_subject_religion_type(subject)
    if rel_type:
        std_rel = (getattr(std, 'religion', '') or '').strip().lower() if std else ''
        if std_rel:
            if rel_type == 'islam' and not any(k in std_rel for k in ['islam', 'muslim']):
                return False
            elif rel_type == 'hindu' and not any(k in std_rel for k in ['hindu']):
                return False
            elif rel_type == 'christian' and not any(k in std_rel for k in ['christ']):
                return False
            elif rel_type == 'buddhist' and not any(k in std_rel for k in ['buddh']):
                return False

    # 2. Explicit 4th Subject selection check for senior classes (Grades 9 & 10)
    is_jr = bool(cl and (is_junior_class(cl) or (hasattr(cl, 'has_groups') and not cl.has_groups)))
    if not is_jr and getattr(subject, 'is_optional', False):
        if enr and getattr(enr, 'fourth_subject_id', None):
            return subject.id == enr.fourth_subject_id

    # 3. Academic Group check
    target = enr if enr is not None else student_or_enrollment
    if not is_student_applicable_for_subject_group(target, subject, class_level=cl):
        return False

    return True


def get_subject_order_priority(subject):
    """
    Returns a sorting tuple (priority_index, sub_priority, subject_name) to sort subjects
    according to canonical curriculum order:
    1. Bangla (Bangla 1st Paper, Bangla 2nd Paper)
    2. English (English 1st Paper, English 2nd Paper)
    3. Maths (Mathematics, Higher Maths)
    4. Religion (Islam, Hindu, Christian, Buddhist)
    5. Science (General Science, Physics, Chemistry, Biology)
    6. Bangladesh and global studies (BGS, History, Civics, Geography)
    7. Arts and Crafts (Fine Arts / Charukala)
    8. ICT (Information and Communication Technology)
    9. Other electives & business studies (Physical Ed, Agriculture, Accounting, Finance, Business Ent., etc.)
    """
    if not subject:
        return (99, 99, '')

    name = (getattr(subject, 'name', '') or '').strip().upper()
    code = (getattr(subject, 'code', '') or '').strip().upper()

    # 1. Bangla (exclude Bangladesh and Global Studies)
    if (('BANGLA' in name or 'BENGALI' in name or code.startswith('BAN') or code in ('101', '102', '102J')) and 'BANGLADESH' not in name):
        if '1' in name or '1ST' in name or code in ('BAN101', '101'):
            return (1, 1, name)
        if '2' in name or '2ND' in name or code in ('BAN102', 'BAN102J', '102', '102J'):
            return (1, 2, name)
        return (1, 3, name)

    # 2. English
    if 'ENGLISH' in name or code.startswith('ENG') or code in ('107', '108', '108J'):
        if '1' in name or '1ST' in name or code in ('ENG101', '107'):
            return (2, 1, name)
        if '2' in name or '2ND' in name or code in ('ENG102', 'ENG102J', '108', '108J'):
            return (2, 2, name)
        return (2, 3, name)

    # 3. Maths
    if 'HIGHER MATH' in name or code.startswith('HMATH') or code in ('HMATH101', '126'):
        return (3, 2, name)
    if 'MATH' in name or code.startswith('MATH') or code.startswith('MTH') or code in ('MATH101', '109'):
        return (3, 1, name)

    # 4. Religion
    if any(k in name for k in ['ISLAM', 'HINDU', 'CHRIST', 'BUDDH', 'RELIGION', 'MORALITY', 'MORAL']) or \
       any(code.startswith(k) for k in ['ISL', 'HIN', 'CHR', 'BUD', 'REL']) or \
       code in ('111', '112', '113', '114'):
        if 'ISLAM' in name or code.startswith('ISL') or code == '111':
            return (4, 1, name)
        if 'HINDU' in name or code.startswith('HIN') or code == '112':
            return (4, 2, name)
        if 'CHRIST' in name or code.startswith('CHR') or code == '113':
            return (4, 3, name)
        if 'BUDDH' in name or code.startswith('BUD') or code == '114':
            return (4, 4, name)
        return (4, 5, name)

    # 5. Science
    if name == 'SCIENCE' or 'GENERAL SCIENCE' in name or code in ('SCI101', '127'):
        return (5, 1, name)
    if 'PHYSIC' in name or code.startswith('PHY') or code in ('PHY101', '136'):
        return (5, 2, name)
    if 'CHEMIST' in name or code.startswith('CHE') or code in ('CHE101', '137'):
        return (5, 3, name)
    if 'BIOLOG' in name or code.startswith('BIO') or code in ('BIO101', '138'):
        return (5, 4, name)
    if 'SCIENCE' in name:
        return (5, 5, name)

    # 6. Bangladesh and global studies (BGS)
    if 'BANGLADESH' in name or 'BGS' in name or code.startswith('BGS') or code in ('BGS101', '150'):
        return (6, 1, name)
    if 'HISTOR' in name or code.startswith('HIS') or code in ('HIS101', '153'):
        return (6, 2, name)
    if 'CIVIC' in name or code.startswith('CIV') or code in ('CIV101', '140'):
        return (6, 3, name)
    if 'GEOGRAPH' in name or code.startswith('GEO') or code in ('GEO101', '110'):
        return (6, 4, name)

    # 7. Arts and Crafts
    if any(k in name for k in ['ART', 'CRAFT', 'FINE ART', 'CHARUKALA']) or code.startswith('ART'):
        return (7, 1, name)

    # 8. ICT
    if 'ICT' in name or 'INFORMATION' in name or 'COMPUTER' in name or code.startswith('ICT') or code in ('ICT101', '154'):
        return (8, 1, name)

    # 9. Other subjects
    if 'PHYSICAL' in name or 'HEALTH' in name:
        return (9, 1, name)
    if 'AGRICULTUR' in name or code.startswith('AGR') or code in ('AGR101', '134'):
        return (9, 2, name)
    if 'ACCOUNT' in name or code.startswith('ACC') or code in ('ACC101', '146'):
        return (9, 3, name)
    if 'FINANCE' in name or code.startswith('FIN') or code in ('FIN101', '152'):
        return (9, 4, name)
    if 'ENTREPRENEUR' in name or 'BUSINESS' in name or code.startswith('BUE') or code in ('BUE101', '143'):
        return (9, 5, name)

    return (10, 1, name)


def get_short_subject_name(subject_or_name, code=""):
    """
    Returns a clean, shortened subject name for display on tabulation sheets and cards.
    e.g. 'BANGLA 1ST PAPER' -> 'Bangla 1st', 'MATHEMATICS' -> 'Mathematics',
    'HISTORY OF BANGLADESH AND WORLD CIVILIZATION' -> 'History',
    'BANGLADESH AND GLOBAL STUDIES' -> 'BGDS', etc.
    """
    if hasattr(subject_or_name, 'name'):
        name = getattr(subject_or_name, 'name', '') or ''
        code = getattr(subject_or_name, 'code', '') or code
    else:
        name = str(subject_or_name or '')

    name_upper = name.strip().upper()
    code_upper = (code or '').strip().upper()

    # Bangla
    if ('BANGLA' in name_upper or 'BENGALI' in name_upper or code_upper.startswith('BAN') or code_upper in ('101', '102', '102J')) and 'BANGLADESH' not in name_upper:
        if '1' in name_upper or '1ST' in name_upper or code_upper in ('BAN101', '101'):
            return 'Bangla 1st'
        if '2' in name_upper or '2ND' in name_upper or code_upper in ('BAN102', 'BAN102J', '102', '102J'):
            return 'Bangla 2nd'
        return 'Bangla'

    # English
    if 'ENGLISH' in name_upper or code_upper.startswith('ENG') or code_upper in ('107', '108', '108J'):
        if '1' in name_upper or '1ST' in name_upper or code_upper in ('ENG101', '107'):
            return 'English 1st'
        if '2' in name_upper or '2ND' in name_upper or code_upper in ('ENG102', 'ENG102J', '108', '108J'):
            return 'English 2nd'
        return 'English'

    # Mathematics
    if 'HIGHER MATH' in name_upper or code_upper.startswith('HMATH') or code_upper in ('HMATH101', '126'):
        return 'Higher Maths'
    if 'MATH' in name_upper or code_upper.startswith('MATH') or code_upper.startswith('MTH') or code_upper in ('MATH101', '109'):
        return 'Mathematics'

    # Religion
    if 'ISLAM' in name_upper or code_upper.startswith('ISL') or code_upper in ('ISL101', '111'):
        return 'Islam'
    if 'HINDU' in name_upper or code_upper.startswith('HIN') or code_upper in ('HIN101', '112'):
        return 'Hinduism'
    if 'CHRIST' in name_upper or code_upper.startswith('CHR') or code_upper in ('CHR101', '113'):
        return 'Christianity'
    if 'BUDDH' in name_upper or code_upper.startswith('BUD') or code_upper in ('BUD101', '114'):
        return 'Buddhism'

    # ICT
    if 'ICT' in name_upper or 'INFORMATION' in name_upper or code_upper.startswith('ICT') or code_upper in ('ICT101', '154'):
        return 'ICT'

    # History
    if 'HISTOR' in name_upper or code_upper.startswith('HIS') or code_upper in ('HIS101', '153'):
        return 'History'

    # Science / BGDS / Groups
    if name_upper == 'SCIENCE' or 'GENERAL SCIENCE' in name_upper or code_upper in ('SCI101', '127'):
        return 'Science'
    if 'GLOBAL' in name_upper or 'BGS' in name_upper or 'BGDS' in name_upper or code_upper.startswith('BGS') or code_upper in ('BGS101', '150') or (
        'BANGLADESH' in name_upper and 'HISTOR' not in name_upper
    ):
        return 'BGDS'
    if 'PHYSIC' in name_upper or code_upper.startswith('PHY') or code_upper in ('PHY101', '136'):
        return 'Physics'
    if 'ACCOUNT' in name_upper or code_upper.startswith('ACC') or code_upper in ('ACC101', '146'):
        return 'Accounting'
    if 'CHEMIST' in name_upper or code_upper.startswith('CHE') or code_upper in ('CHE101', '137'):
        return 'Chemistry'
    if 'GEOGRAPH' in name_upper or code_upper.startswith('GEO') or code_upper in ('GEO101', '110'):
        return 'Geography'
    if 'FINANCE' in name_upper or code_upper.startswith('FIN') or code_upper in ('FIN101', '152'):
        return 'Finance & Banking'
    if 'BIOLOG' in name_upper or code_upper.startswith('BIO') or code_upper in ('BIO101', '138'):
        return 'Biology'
    if 'CIVIC' in name_upper or code_upper.startswith('CIV') or code_upper in ('CIV101', '140'):
        return 'Civics & Citizenship'
    if 'ENTREPRENEUR' in name_upper or 'BUSINESS ENT' in name_upper or code_upper.startswith('BUE') or code_upper in ('BUE101', '143'):
        return 'Business Entrepreneurship'
    if 'AGRICULTUR' in name_upper or code_upper.startswith('AGR') or code_upper in ('AGR101', '134'):
        return 'Agriculture'
    if 'PHYSICAL' in name_upper or 'HEALTH' in name_upper:
        return 'Physical Ed'
    if any(k in name_upper for k in ['ART', 'CRAFT', 'CHARUKALA']) or code_upper.startswith('ART'):
        return 'Arts & Crafts'

    return name.title() if len(name) > 20 else name


def get_tabulation_subject_short_name(subject_or_name, code=""):
    """
    Returns an ultra-short subject name / abbreviation for tight display on Tabulation Sheets.
    e.g. Physics -> 'Phy', Chemistry -> 'Chem', Biology -> 'Bio',
    History -> 'Hist', Accounting -> 'Acc', Geography -> 'Geo',
    Finance & Banking -> 'Fin', Civics & Citizenship -> 'Civ',
    Business Entrepreneurship -> 'B.Ent', Higher Maths -> 'H.Math',
    Agriculture -> 'Agri', Science -> 'Sci', Mathematics -> 'Math', etc.
    """
    if hasattr(subject_or_name, 'name'):
        name = getattr(subject_or_name, 'name', '') or ''
        code = getattr(subject_or_name, 'code', '') or code
    else:
        name = str(subject_or_name or '')

    name_upper = name.strip().upper()
    code_upper = (code or '').strip().upper()

    # Physics
    if 'PHYSIC' in name_upper or code_upper.startswith('PHY') or code_upper in ('PHY101', '136'):
        return 'Phy'

    # Chemistry
    if 'CHEMIST' in name_upper or code_upper.startswith('CHE') or code_upper in ('CHE101', '137'):
        return 'Chem'

    # Biology
    if 'BIOLOG' in name_upper or code_upper.startswith('BIO') or code_upper in ('BIO101', '138'):
        return 'Bio'

    # History
    if 'HISTOR' in name_upper or code_upper.startswith('HIS') or code_upper in ('HIS101', '153'):
        return 'Hist'

    # Accounting
    if 'ACCOUNT' in name_upper or code_upper.startswith('ACC') or code_upper in ('ACC101', '146'):
        return 'Acc'

    # Geography
    if 'GEOGRAPH' in name_upper or code_upper.startswith('GEO') or code_upper in ('GEO101', '110'):
        return 'Geo'

    # Finance & Banking
    if 'FINANCE' in name_upper or code_upper.startswith('FIN') or code_upper in ('FIN101', '152'):
        return 'Fin'

    # Civics & Citizenship
    if 'CIVIC' in name_upper or code_upper.startswith('CIV') or code_upper in ('CIV101', '140'):
        return 'Civ'

    # Business Entrepreneurship
    if 'ENTREPRENEUR' in name_upper or 'BUSINESS ENT' in name_upper or code_upper.startswith('BUE') or code_upper in ('BUE101', '143'):
        return 'B.Ent'

    # Higher Mathematics
    if 'HIGHER MATH' in name_upper or code_upper.startswith('HMATH') or code_upper in ('HMATH101', '126'):
        return 'H.Math'

    # Agriculture
    if 'AGRICULTUR' in name_upper or code_upper.startswith('AGR') or code_upper in ('AGR101', '134'):
        return 'Agri'

    # Science
    if name_upper == 'SCIENCE' or 'GENERAL SCIENCE' in name_upper or code_upper in ('SCI101', '127'):
        return 'Sci'

    # Bangladesh and Global Studies
    if 'GLOBAL' in name_upper or 'BGS' in name_upper or 'BGDS' in name_upper or code_upper.startswith('BGS') or code_upper in ('BGS101', '150') or (
        'BANGLADESH' in name_upper and 'HISTOR' not in name_upper
    ):
        return 'BGDS'

    # Mathematics
    if 'MATH' in name_upper or code_upper.startswith('MATH') or code_upper.startswith('MTH') or code_upper in ('MATH101', '109'):
        return 'Math'

    # Bangla
    if ('BANGLA' in name_upper or 'BENGALI' in name_upper or code_upper.startswith('BAN') or code_upper in ('101', '102', '102J')) and 'BANGLADESH' not in name_upper:
        if '1' in name_upper or '1ST' in name_upper or code_upper in ('BAN101', '101'):
            return 'Ban 1st'
        if '2' in name_upper or '2ND' in name_upper or code_upper in ('BAN102', 'BAN102J', '102', '102J'):
            return 'Ban 2nd'
        return 'Bangla'

    # English
    if 'ENGLISH' in name_upper or code_upper.startswith('ENG') or code_upper in ('107', '108', '108J'):
        if '1' in name_upper or '1ST' in name_upper or code_upper in ('ENG101', '107'):
            return 'Eng 1st'
        if '2' in name_upper or '2ND' in name_upper or code_upper in ('ENG102', 'ENG102J', '108', '108J'):
            return 'Eng 2nd'
        return 'English'

    # Religion
    if 'ISLAM' in name_upper or code_upper.startswith('ISL') or code_upper in ('ISL101', '111'):
        return 'Islam'
    if 'HINDU' in name_upper or code_upper.startswith('HIN') or code_upper in ('HIN101', '112'):
        return 'Hindu'
    if 'CHRIST' in name_upper or code_upper.startswith('CHR') or code_upper in ('CHR101', '113'):
        return 'Christ'
    if 'BUDDH' in name_upper or code_upper.startswith('BUD') or code_upper in ('BUD101', '114'):
        return 'Buddh'

    # ICT
    if 'ICT' in name_upper or 'INFORMATION' in name_upper or code_upper.startswith('ICT') or code_upper in ('ICT101', '154'):
        return 'ICT'

    # Physical Ed & Arts
    if 'PHYSICAL' in name_upper or 'HEALTH' in name_upper:
        return 'Phy.Ed'
    if any(k in name_upper for k in ['ART', 'CRAFT', 'CHARUKALA']) or code_upper.startswith('ART'):
        return 'Arts'

    # Economics & Statistics
    if 'ECONOM' in name_upper or code_upper.startswith('ECO'):
        return 'Econ'
    if 'STATISTIC' in name_upper or code_upper.startswith('STAT'):
        return 'Stat'

    return get_short_subject_name(subject_or_name, code=code)


COMBINED_COLUMN_SHORT_NAMES = {
    'RELIGION': 'Religion',
    'SCI_BGDS': 'Sci/BGDS',
    'PHY_HIS_ACC': 'Phy/Hist/Acc',
    'CHE_GEO_FIN': 'Chem/Geo/Fin',
    'BIO_CIV_BUE': 'Bio/Civ/B.Ent',
    'HMATH_AGR': 'H.Math/Agri',
}


def get_tabulation_column_group(subject, class_level=None):
    """
    Returns (group_key, group_display_name, order_priority) if the subject belongs to a
    canonical combined group, or None if it should be a standalone column.
    Canonical combined groups:
    1. 'Religion' (Islam and Hinduism / Christianity / Buddhism) - all classes
    2. 'Science/BGDS' - senior classes only (Grades 9 & 10)
    3. 'Physics/History/Accounting' - senior classes only
    4. 'Chemistry/Geography/Finance&Banking' - senior classes only
    5. 'Biology/Civics&Citizenship/Business Entrepreneurship' - senior classes only
    6. 'Highermaths/Agriculture' - senior classes only
    """
    if not subject:
        return None

    name = (getattr(subject, 'name', '') or '').strip().upper()
    code = (getattr(subject, 'code', '') or '').strip().upper()

    # 1. Religion (All classes)
    if any(k in name for k in ['ISLAM', 'HINDU', 'CHRIST', 'BUDDH', 'RELIGION', 'MORALITY', 'MORAL']) or \
       any(code.startswith(k) for k in ['ISL', 'HIN', 'CHR', 'BUD', 'REL']) or \
       code in ('111', '112', '113', '114'):
        return ('RELIGION', 'Religion', 60)

    # For groups 2-6, only combine in Senior classes (Grades 9 & 10 / has_groups)
    is_jr = is_junior_class(class_level)
    if is_jr:
        return None

    # 2. Science/BGDS (Senior only)
    if (name == 'SCIENCE' or 'GENERAL SCIENCE' in name or code in ('SCI101', '127')) or \
       ('GLOBAL' in name or 'BGS' in name or 'BGDS' in name or code.startswith('BGS') or code in ('BGS101', '150') or ('BANGLADESH' in name and 'HISTOR' not in name)):
        return ('SCI_BGDS', 'Science/BGDS', 80)

    # 3. Physics / History / Accounting
    if ('PHYSIC' in name or code.startswith('PHY') or code in ('PHY101', '136')) or \
       ('HISTOR' in name or code.startswith('HIS') or code in ('HIS101', '153')) or \
       ('ACCOUNT' in name or code.startswith('ACC') or code in ('ACC101', '146')):
        return ('PHY_HIS_ACC', 'Physics/History/Accounting', 90)

    # 4. Chemistry / Geography / Finance & Banking
    if ('CHEMIST' in name or code.startswith('CHE') or code in ('CHE101', '137')) or \
       ('GEOGRAPH' in name or code.startswith('GEO') or code in ('GEO101', '110')) or \
       ('FINANCE' in name or code.startswith('FIN') or code in ('FIN101', '152')):
        return ('CHE_GEO_FIN', 'Chemistry/Geography/Finance&Banking', 100)

    # 5. Biology / Civics & Citizenship / Business Entrepreneurship
    if ('BIOLOG' in name or code.startswith('BIO') or code in ('BIO101', '138')) or \
       ('CIVIC' in name or code.startswith('CIV') or code in ('CIV101', '140')) or \
       ('ENTREPRENEUR' in name or 'BUSINESS' in name or code.startswith('BUE') or code in ('BUE101', '143')):
        return ('BIO_CIV_BUE', 'Biology/Civics&Citizenship/Business Entrepreneurship', 110)

    # 6. Higher Maths / Agriculture
    if ('HIGHER MATH' in name or code.startswith('HMATH') or code in ('HMATH101', '126')) or \
       ('AGRICULTUR' in name or code.startswith('AGR') or code in ('AGR101', '134')):
        return ('HMATH_AGR', 'Highermaths/Agriculture', 120)

    return None


def _get_standalone_column_priority(subject, class_level=None):
    """
    Returns an integer sorting priority for standalone tabulation columns.
    """
    name = (getattr(subject, 'name', '') or '').strip().upper()
    code = (getattr(subject, 'code', '') or '').strip().upper()

    if ('BANGLA' in name or 'BENGALI' in name or code.startswith('BAN') or code in ('101', '102', '102J')) and 'BANGLADESH' not in name:
        if '1' in name or '1ST' in name or code in ('BAN101', '101'):
            return 10
        if '2' in name or '2ND' in name or code in ('BAN102', 'BAN102J', '102', '102J'):
            return 20
        return 15

    if 'ENGLISH' in name or code.startswith('ENG') or code in ('107', '108', '108J'):
        if '1' in name or '1ST' in name or code in ('ENG101', '107'):
            return 30
        if '2' in name or '2ND' in name or code in ('ENG102', 'ENG102J', '108', '108J'):
            return 40
        return 35

    if 'HIGHER MATH' in name or code.startswith('HMATH') or code in ('HMATH101', '126'):
        return 120

    if 'MATH' in name or code.startswith('MATH') or code.startswith('MTH') or code in ('MATH101', '109'):
        return 50

    if 'ICT' in name or 'INFORMATION' in name or code.startswith('ICT') or code in ('ICT101', '154'):
        return 70

    if name == 'SCIENCE' or 'GENERAL SCIENCE' in name or code in ('SCI101', '127'):
        return 75

    if 'GLOBAL' in name or 'BGS' in name or 'BGDS' in name or code.startswith('BGS') or code in ('BGS101', '150') or ('BANGLADESH' in name and 'HISTOR' not in name):
        return 78

    prio_tuple = get_subject_order_priority(subject)
    return 130 + prio_tuple[0] * 10 + prio_tuple[1]


def build_tabulation_columns(exam_subjects, class_level=None):
    """
    Groups exam_subjects into consolidated tabulation columns:
    - Combined columns: Religion, Science/BGDS (senior), Physics/History/Accounting,
      Chemistry/Geography/Finance&Banking, Biology/Civics&Citizenship/Business Entrepreneurship,
      Highermaths/Agriculture.
    - Standalone columns: Bangla 1st, Bangla 2nd, English 1st, English 2nd, Mathematics, ICT, etc.
    Returns ordered list of column dicts with display attributes and child exam_subjects.
    """
    combined_groups = {}
    standalone = []

    for es in exam_subjects:
        grp = get_tabulation_column_group(es.subject, class_level=class_level)
        if grp:
            grp_key, grp_name, grp_prio = grp
            if grp_key not in combined_groups:
                combined_groups[grp_key] = {
                    'key': grp_key,
                    'name': grp_name,
                    'priority': grp_prio,
                    'is_combined': True,
                    'exam_subjects': [],
                }
            combined_groups[grp_key]['exam_subjects'].append(es)
        else:
            short_name = get_short_subject_name(es.subject)
            prio = _get_standalone_column_priority(es.subject, class_level=class_level)
            standalone.append((prio, es, short_name))

    columns = []

    for grp in combined_groups.values():
        es_list = grp['exam_subjects']
        es_list.sort(key=lambda x: get_subject_order_priority(x.subject))
        full_marks = es_list[0].full_marks if es_list else Decimal('100.00')
        has_cq = any(x.has_cq for x in es_list)
        has_mcq = any(x.has_mcq for x in es_list)
        has_practical = any(x.has_practical for x in es_list)

        def get_es_breakdown(x):
            parts = []
            if x.has_cq:
                parts.append(f"CQ:{int(x.cq_full_marks) if x.cq_full_marks % 1 == 0 else f'{x.cq_full_marks:g}'}")
            if x.has_mcq:
                parts.append(f"MCQ:{int(x.mcq_full_marks) if x.mcq_full_marks % 1 == 0 else f'{x.mcq_full_marks:g}'}")
            if x.has_practical:
                parts.append(f"PR:{int(x.practical_full_marks) if x.practical_full_marks % 1 == 0 else f'{x.practical_full_marks:g}'}")
            return ", ".join(parts)

        breakdowns = set(get_es_breakdown(x) for x in es_list)
        if len(breakdowns) == 1:
            marks_breakdown_display = list(breakdowns)[0]
        else:
            comp_parts = []
            if has_cq: comp_parts.append("CQ")
            if has_mcq: comp_parts.append("MCQ")
            if has_practical: comp_parts.append("PR")
            marks_breakdown_display = " / ".join(comp_parts)

        columns.append({
            'key': grp['key'],
            'name': grp['name'],
            'short_name': COMBINED_COLUMN_SHORT_NAMES.get(grp['key'], grp['name']),
            'priority': grp['priority'],
            'is_combined': True,
            'exam_subjects': es_list,
            'full_marks': full_marks,
            'has_cq': has_cq,
            'has_mcq': has_mcq,
            'has_practical': has_practical,
            'marks_breakdown_display': marks_breakdown_display,
        })

    for prio, es, short_name in standalone:
        def get_es_breakdown(x):
            parts = []
            if x.has_cq:
                parts.append(f"CQ:{int(x.cq_full_marks) if x.cq_full_marks % 1 == 0 else f'{x.cq_full_marks:g}'}")
            if x.has_mcq:
                parts.append(f"MCQ:{int(x.mcq_full_marks) if x.mcq_full_marks % 1 == 0 else f'{x.mcq_full_marks:g}'}")
            if x.has_practical:
                parts.append(f"PR:{int(x.practical_full_marks) if x.practical_full_marks % 1 == 0 else f'{x.practical_full_marks:g}'}")
            return ", ".join(parts)

        columns.append({
            'key': f"ES_{es.id}",
            'name': short_name,
            'short_name': get_tabulation_subject_short_name(es.subject),
            'priority': prio,
            'is_combined': False,
            'exam_subjects': [es],
            'full_marks': es.full_marks,
            'has_cq': es.has_cq,
            'has_mcq': es.has_mcq,
            'has_practical': es.has_practical,
            'marks_breakdown_display': get_es_breakdown(es),
        })

    columns.sort(key=lambda c: (c['priority'], c['name']))
    return columns


def ensure_exam_subjects_for_class(exam, class_level):
    """
    Ensures that ExamSubject records exist for all subjects offered to this class level,
    copying CQ, MCQ, Practical, full marks, and pass marks from the Subject definition.
    Returns the ordered list of ExamSubject instances for this exam and class level.
    """
    if not (exam and class_level):
        return []

    # If subjects are assigned to this class level via offered_subjects
    if hasattr(class_level, 'offered_subjects'):
        offered_subjects = list(class_level.offered_subjects.all())
    else:
        offered_subjects = []

    if offered_subjects:
        existing_es_subject_ids = set(
            ExamSubject.objects.filter(exam=exam, class_level=class_level)
            .values_list('subject_id', flat=True)
        )
        to_create = []
        for sub in offered_subjects:
            if sub.id not in existing_es_subject_ids:
                to_create.append(ExamSubject(
                    exam=exam,
                    class_level=class_level,
                    subject=sub,
                    has_cq=sub.has_cq,
                    cq_full_marks=sub.cq_full_marks,
                    cq_pass_marks=sub.cq_pass_marks,
                    has_mcq=sub.has_mcq,
                    mcq_full_marks=sub.mcq_full_marks,
                    mcq_pass_marks=sub.mcq_pass_marks,
                    has_practical=sub.has_practical,
                    practical_full_marks=sub.practical_full_marks,
                    practical_pass_marks=sub.practical_pass_marks,
                    full_marks=sub.full_marks,
                    pass_marks=sub.pass_marks,
                ))
        if to_create:
            ExamSubject.objects.bulk_create(to_create, ignore_conflicts=True)

    exam_subjects = list(ExamSubject.objects.filter(
        exam=exam,
        class_level=class_level
    ).select_related('subject'))
    exam_subjects.sort(key=lambda es: get_subject_order_priority(es.subject))
    return exam_subjects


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
    For junior classes (Grades 6 to 8): base is 150 marks (100+50), pass mark is 50.00 (33% of 150, rounded up from 49.50).
    For senior classes (Grades 9 to 10): base is 200 marks (100+100), pass mark is 66.00 (33% of 200).
    In senior classes:
      - Separate CQ and MCQ component pass checks are enforced on both Bangla papers.
      - Absence in either paper fails the unit (Section 7).
      - If either paper is unmarked / unentered, unit is incomplete (shows dash '-').
    """
    if is_junior is None:
        cl = p1_mark.exam_subject.class_level if (p1_mark and hasattr(p1_mark, 'exam_subject')) else None
        is_junior = is_junior_class(cl)

    p1_absent = p1_mark.is_absent if p1_mark else False
    p2_absent = p2_mark.is_absent if p2_mark else False

    p1_unmarked = getattr(p1_mark, 'is_unmarked', False) if p1_mark else True
    p2_unmarked = getattr(p2_mark, 'is_unmarked', False) if p2_mark else True

    p1_score = Decimal('0.00') if p1_absent or p1_unmarked or not p1_mark else Decimal(str(p1_mark.marks_obtained or '0.00'))
    p2_score = Decimal('0.00') if p2_absent or p2_unmarked or not p2_mark else Decimal(str(p2_mark.marks_obtained or '0.00'))

    combined_score = round(p1_score + p2_score, 2)
    p1_full_raw = p1_mark.exam_subject.full_marks if (p1_mark and hasattr(p1_mark, 'exam_subject')) else Decimal('100.00')
    p2_full_raw = p2_mark.exam_subject.full_marks if (p2_mark and hasattr(p2_mark, 'exam_subject')) else (Decimal('50.00') if is_junior else Decimal('100.00'))
    p1_full = Decimal(str(p1_full_raw))
    p2_full = Decimal(str(p2_full_raw))
    combined_full = p1_full + p2_full
    combined_pass = Decimal('50.00') if is_junior else Decimal('66.00')

    reasons = []
    is_incomplete = False

    if not p1_mark or not p2_mark or p1_unmarked or p2_unmarked:
        is_incomplete = True
    elif not is_junior:
        p1_comp_unmarked = not p1_absent and ((p1_mark.exam_subject.has_cq and p1_mark.cq_marks is None) or (p1_mark.exam_subject.has_mcq and p1_mark.mcq_marks is None))
        p2_comp_unmarked = not p2_absent and ((p2_mark.exam_subject.has_cq and p2_mark.cq_marks is None) or (p2_mark.exam_subject.has_mcq and p2_mark.mcq_marks is None))
        if p1_comp_unmarked or p2_comp_unmarked:
            is_incomplete = True

    if is_incomplete:
        is_passed = False
        reasons = []
    elif is_junior:
        # Junior classes (Grades 6 to 8): pass if combined_score >= 50.00 and not absent in both papers
        is_passed = (combined_score >= combined_pass) and not (p1_absent and p2_absent)
        if not is_passed:
            if p1_absent and p2_absent:
                reasons.append(f"Absent in both {family.title()} papers")
            else:
                reasons.append(f"Failed Combined {family.title()} ({combined_score:g} / {combined_pass:g})")
    else:
        # Senior classes (Grades 9 & 10):
        if p1_absent and p2_absent:
            is_passed = False
            reasons.append(f"Absent in both {family.title()} papers")
        elif p1_absent:
            is_passed = False
            reasons.append(f"Absent in {family.title()} 1st Paper")
        elif p2_absent:
            is_passed = False
            reasons.append(f"Absent in {family.title()} 2nd Paper")
        else:
            failed_parts = False
            if family.upper() == 'BANGLA':
                es1 = p1_mark.exam_subject
                cq1 = Decimal(str(p1_mark.cq_marks or '0.00'))
                mcq1 = Decimal(str(p1_mark.mcq_marks or '0.00'))
                if es1.has_cq and cq1 < es1.cq_pass_marks:
                    reasons.append(f"Failed Bangla 1st Paper CQ ({cq1:g} / {es1.cq_pass_marks:g})")
                    failed_parts = True
                if es1.has_mcq and mcq1 < es1.mcq_pass_marks:
                    reasons.append(f"Failed Bangla 1st Paper MCQ ({mcq1:g} / {es1.mcq_pass_marks:g})")
                    failed_parts = True

                es2 = p2_mark.exam_subject
                cq2 = Decimal(str(p2_mark.cq_marks or '0.00'))
                mcq2 = Decimal(str(p2_mark.mcq_marks or '0.00'))
                if es2.has_cq and cq2 < es2.cq_pass_marks:
                    reasons.append(f"Failed Bangla 2nd Paper CQ ({cq2:g} / {es2.cq_pass_marks:g})")
                    failed_parts = True
                if es2.has_mcq and mcq2 < es2.mcq_pass_marks:
                    reasons.append(f"Failed Bangla 2nd Paper MCQ ({mcq2:g} / {es2.mcq_pass_marks:g})")
                    failed_parts = True

            if combined_score < combined_pass:
                reasons.append(f"Below Pass Mark in Combined {family.title()} ({combined_score:g} / {combined_pass:g})")
                is_passed = False
            elif failed_parts:
                is_passed = False
            else:
                is_passed = True

    pct = round((float(combined_score) / float(combined_full)) * 100, 2) if combined_full > 0 else 0.00

    cq1 = Decimal(str(p1_mark.cq_marks or '0.00')) if (p1_mark and getattr(getattr(p1_mark, 'exam_subject', None), 'has_cq', False) and not p1_absent and not p1_unmarked) else Decimal('0.00')
    cq2 = Decimal(str(p2_mark.cq_marks or '0.00')) if (p2_mark and getattr(getattr(p2_mark, 'exam_subject', None), 'has_cq', False) and not p2_absent and not p2_unmarked) else Decimal('0.00')

    mcq1 = Decimal(str(p1_mark.mcq_marks or '0.00')) if (p1_mark and getattr(getattr(p1_mark, 'exam_subject', None), 'has_mcq', False) and not p1_absent and not p1_unmarked) else Decimal('0.00')
    mcq2 = Decimal(str(p2_mark.mcq_marks or '0.00')) if (p2_mark and getattr(getattr(p2_mark, 'exam_subject', None), 'has_mcq', False) and not p2_absent and not p2_unmarked) else Decimal('0.00')

    prac1 = Decimal(str(p1_mark.practical_marks or '0.00')) if (p1_mark and getattr(getattr(p1_mark, 'exam_subject', None), 'has_practical', False) and not p1_absent and not p1_unmarked) else Decimal('0.00')
    prac2 = Decimal(str(p2_mark.practical_marks or '0.00')) if (p2_mark and getattr(getattr(p2_mark, 'exam_subject', None), 'has_practical', False) and not p2_absent and not p2_unmarked) else Decimal('0.00')

    has_cq = bool((p1_mark and getattr(getattr(p1_mark, 'exam_subject', None), 'has_cq', False)) or (p2_mark and getattr(getattr(p2_mark, 'exam_subject', None), 'has_cq', False)))
    has_mcq = bool((p1_mark and getattr(getattr(p1_mark, 'exam_subject', None), 'has_mcq', False)) or (p2_mark and getattr(getattr(p2_mark, 'exam_subject', None), 'has_mcq', False)))
    has_practical = bool((p1_mark and getattr(getattr(p1_mark, 'exam_subject', None), 'has_practical', False)) or (p2_mark and getattr(getattr(p2_mark, 'exam_subject', None), 'has_practical', False)))

    # Total CQ and MCQ sum (unhalved: never divide CQ or MCQ by two)
    combined_cq = (cq1 + cq2) if has_cq else Decimal('0.00')
    combined_mcq = (mcq1 + mcq2) if has_mcq else Decimal('0.00')
    combined_practical = (prac1 + prac2) if has_practical else Decimal('0.00')

    # Divide ONLY the total marks by 2 and round them up
    combined_total_halved = Decimal(str(math.ceil(float(combined_score) / 2.0)))

    if is_incomplete:
        grade = '-'
        gp = Decimal('0.00')
    else:
        # For senior classes (base 200 marks), halved-and-rounded total gives standard 100-mark normalized score
        if not is_junior and combined_full == Decimal('200.00'):
            pct = float(combined_total_halved)
        grade, gp = _resolve_grade_and_gp(pct, is_passed)

    return {
        'family': family,
        'paper1_mark': p1_mark,
        'paper2_mark': p2_mark,
        'combined_score': combined_score,
        'combined_full': combined_full,
        'combined_pass': combined_pass,
        'combined_cq': combined_cq,
        'combined_mcq': combined_mcq,
        'combined_practical': combined_practical,
        'combined_total_halved': combined_total_halved,
        'total_cq': combined_cq,
        'total_mcq': combined_mcq,
        'total_practical': combined_practical,
        'total_halved': combined_total_halved,
        'has_cq': has_cq,
        'has_mcq': has_mcq,
        'has_practical': has_practical,
        'is_passed': is_passed,
        'is_incomplete': is_incomplete,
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


def prepare_marksheet_marks(marks_list, class_level=None, student=None):
    """
    Prepares student marks for the marksheet table:
    - Filters out religion subjects that do not match the student's religion.
    - Sorts marks into canonical NCTB curriculum order:
      Bangla, English, Maths, Religion, Science, BGS, Arts and Crafts, ICT, others.
    - Pairs combined companion papers (Bangla 1st & 2nd, English 1st & 2nd) so Paper 1
      is immediately followed by Paper 2.
    - Annotates `m.is_combined_head = True` on Paper 1 (so Grade, GP, and Status span 2 rows).
    - Annotates `m.is_combined_companion = True` on Paper 2 (so Grade, GP, and Status cells are omitted).
    - Annotates `m.combined_rowspan = 2` on Paper 1, `0` on Paper 2, and `1` on standalone marks.
    """
    if not marks_list:
        return []

    std = student or (marks_list[0].student if hasattr(marks_list[0], 'student') else None)

    # 1. Filter by student religion and academic group if applicable
    filtered_marks = []
    for m in marks_list:
        sub = m.exam_subject.subject if (hasattr(m, 'exam_subject') and m.exam_subject) else None
        cl_m = class_level or (m.exam_subject.class_level if hasattr(m, 'exam_subject') and m.exam_subject else None)
        if sub and std and not is_student_applicable_for_subject(std, sub, class_level=cl_m):
            continue
        filtered_marks.append(m)

    # 2. Sort by canonical curriculum order
    filtered_marks.sort(key=lambda m: get_subject_order_priority(m.exam_subject.subject if (hasattr(m, 'exam_subject') and m.exam_subject) else None))

    cl = class_level or (filtered_marks[0].exam_subject.class_level if (filtered_marks and hasattr(filtered_marks[0], 'exam_subject')) else None)
    link_combined_marks(filtered_marks, cl)

    ordered_marks = []
    seen_mark_ids = set()

    for m in filtered_marks:
        if id(m) in seen_mark_ids:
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
            seen_mark_ids.add(id(p1))
            seen_mark_ids.add(id(p2))
        else:
            m.is_combined_head = False
            m.is_combined_companion = False
            m.combined_rowspan = 1
            ordered_marks.append(m)
            seen_mark_ids.add(id(m))

    return ordered_marks


def get_student_marksheet_marks(student, exam, class_level=None):
    """
    Returns the complete list of marksheet marks for a student in an exam:
    - Automatically ensures ExamSubject records exist for all subjects in the class curriculum.
    - Filters to subjects strictly applicable to this student (matching religion and academic group).
    - Includes existing StudentMark records for entered subjects.
    - Instantiates in-memory placeholder StudentMark instances with `is_unmarked = True` for
      unentered applicable subjects so all curriculum subjects appear on the marksheet.
    - Annotates `short_name = get_short_subject_name(subject)` on every mark object.
    - Passes the resulting list through `prepare_marksheet_marks(marks, cl, student=student)`
      which enforces canonical NCTB curriculum ordering and pairs combined companion papers.
    """
    if not (student and exam):
        return []

    cl = class_level
    enrollment = StudentEnrollment.objects.filter(
        student=student,
        session=exam.session
    ).select_related('class_level', 'section', 'session', 'fourth_subject').first()
    if (not cl or not hasattr(cl, 'offered_subjects')) and enrollment:
        cl = enrollment.class_level

    # Ensure exam subjects exist for the class curriculum
    exam_subjects = ensure_exam_subjects_for_class(exam, cl)
    if not exam_subjects:
        exam_subjects = list(ExamSubject.objects.filter(exam=exam).select_related('subject', 'class_level'))
        if cl:
            exam_subjects = [es for es in exam_subjects if es.class_level_id == cl.id]

    target_enrollment = enrollment or student
    applicable_es = [
        es for es in exam_subjects
        if is_student_applicable_for_subject(target_enrollment, es.subject, class_level=cl)
    ]

    existing_marks = {
        m.exam_subject_id: m
        for m in StudentMark.objects.filter(
            student=student,
            exam_subject__in=applicable_es
        ).select_related('exam_subject__subject', 'exam_subject__class_level')
    }

    marks_list = []
    for es in applicable_es:
        if es.id in existing_marks:
            m = existing_marks[es.id]
            m.is_unmarked = False
        else:
            m = StudentMark(
                student=student,
                exam_subject=es,
                marks_obtained=Decimal('0.00'),
                is_absent=False,
            )
            m.is_unmarked = True
            m.cq_marks = None
            m.mcq_marks = None
            m.practical_marks = None

        m.short_name = get_short_subject_name(es.subject)
        marks_list.append(m)

    return prepare_marksheet_marks(marks_list, class_level=cl, student=student)


def get_curriculum_subject_grade_points(marks, class_level=None):
    """
    Calculates grade points for GPA:
    Combined subjects (Bangla and English) count as 1 curriculum subject each with their combined grade point.
    Optional subjects in senior classes are excluded (as they provide numerator bonus instead of standard divisor).
    """
    if not marks:
        return []

    cl = class_level or (marks[0].exam_subject.class_level if hasattr(marks[0], 'exam_subject') else None)
    link_combined_marks(marks, cl)
    is_jr = is_junior_class(cl)

    gps = []
    handled_families = set()

    for m in marks:
        if m.is_absent:
            continue
        # In senior classes, optional subjects are excluded from standard compulsory divisor
        if not is_jr and getattr(m.exam_subject.subject, 'is_optional', False):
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


def calculate_student_exam_result(student, marks, class_level=None):
    """
    Evaluates complete exam performance for a student according to NCTB Board rules:
    - Junior classes (Grades 6 to 8):
        - Bangla (100+50=150) & English (100+50=150) combined. Pass >= 50.00.
        - All subjects compulsory.
        - GPA = round(sum(grade_points) / len(grade_points), 2).
        - If any subject fails or absent -> GPA 0.00, Grade F, Fail.
    - Senior classes (Grades 9 and 10 / SSC):
        - Bangla 1st+2nd (100+100=200) & English 1st+2nd (100+100=200) combined. Pass >= 66.00.
        - Bangla requires passing CQ >= 23 & MCQ >= 10 on both papers.
        - Standalone subjects require passing each component separately (CQ, MCQ, Practical).
        - Any failed component fails the subject.
        - Optional 4th subject (Higher Maths / Agriculture):
            - Points above 2.00 added as bonus to numerator: max(0, optional_gp - 2.00).
            - Never in divisor (divisor is strictly count of compulsory units, typically 9).
            - Failing optional subject costs nothing and CANNOT fail the student.
        - If any compulsory subject fails or absent -> GPA 0.00, Grade F, Fail.
        - If any compulsory subject is incomplete (unmarked) -> GPA None ('-'), Grade '-', Incomplete.
        - Total marks includes optional subject marks if sat.
    """
    if not marks:
        return {
            'gpa': 0.00,
            'overall_grade': 'F',
            'overall_remark': 'Fail',
            'all_passed': False,
            'is_incomplete': False,
            'total_obtained': Decimal('0.00'),
            'total_full_marks': Decimal('0.00'),
            'bangla_1st_marks': Decimal('0.00'),
            'failed_subjects': [],
            'compulsory_count': 0,
            'optional_bonus': Decimal('0.00'),
            'grade_points': [],
            'units': [],
        }

    cl = class_level or (marks[0].exam_subject.class_level if hasattr(marks[0], 'exam_subject') else None)
    exam_obj = getattr(getattr(marks[0], 'exam_subject', None), 'exam', None)
    exam_session = getattr(exam_obj, 'session', None)
    is_jr = is_junior_class(cl)

    # 1. Filter marks applicable to this student (Religion, 4th Subject, and Academic Group filter)
    std = student or (marks[0].student if hasattr(marks[0], 'student') else None)
    applicable_marks = [
        m for m in marks
        if not std or is_student_applicable_for_subject(std, m.exam_subject.subject, class_level=cl, session=exam_session)
    ]

    # 2. Link combined marks
    link_combined_marks(applicable_marks, cl)

    # Extract Bangla 1st Paper marks for merit tie-breaking
    bangla_1st_marks = Decimal('0.00')
    for m in applicable_marks:
        sub = getattr(getattr(m, 'exam_subject', None), 'subject', None)
        if sub:
            c_type = get_combined_subject_type(getattr(sub, 'code', ''), getattr(sub, 'name', ''))
            if c_type == ('BANGLA', 1):
                if not getattr(m, 'is_absent', False) and not getattr(m, 'is_unmarked', False):
                    bangla_1st_marks = Decimal(str(m.marks_obtained or '0.00'))
                break

    # 3. Group into curriculum units
    units = []
    handled_families = set()
    total_obtained = Decimal('0.00')
    total_full_marks = Decimal('0.00')

    for m in applicable_marks:
        comb = m.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            fam = comb['family']
            if fam in handled_families:
                continue
            handled_families.add(fam)
            p1 = comb.get('paper1_mark')
            p2 = comb.get('paper2_mark')
            if p1 and not p1.is_absent and not getattr(p1, 'is_unmarked', False):
                total_obtained += Decimal(str(p1.marks_obtained or '0.00'))
            if p2 and not p2.is_absent and not getattr(p2, 'is_unmarked', False):
                total_obtained += Decimal(str(p2.marks_obtained or '0.00'))
            total_full_marks += comb['combined_full']

            units.append({
                'name': fam.title(),
                'is_optional': False,
                'is_passed': comb['is_passed'],
                'is_incomplete': comb.get('is_incomplete', False),
                'grade': comb['grade'],
                'grade_point': Decimal(str(comb['grade_point'] or '0.00')),
                'failure_reasons': comb['failure_reasons'] if not comb.get('is_incomplete', False) else [],
                'marks': [p1, p2],
            })
        else:
            is_unmk = getattr(m, 'is_unmarked', False)
            if not m.is_absent and not is_unmk:
                total_obtained += Decimal(str(m.marks_obtained or '0.00'))
            total_full_marks += Decimal(str(m.exam_subject.full_marks or '0.00'))

            is_opt = getattr(m.exam_subject.subject, 'is_optional', False) and not is_jr
            units.append({
                'name': m.exam_subject.subject.name,
                'is_optional': is_opt,
                'is_passed': m.is_passed if not is_unmk else False,
                'is_incomplete': is_unmk,
                'grade': '-' if is_unmk else m.get_grade(),
                'grade_point': Decimal('0.00') if is_unmk else Decimal(str(m.get_grade_point() or '0.00')),
                'failure_reasons': [] if is_unmk else m.failure_reasons,
                'marks': [m],
            })

    compulsory_units = [u for u in units if not u['is_optional']]
    optional_units = [u for u in units if u['is_optional']]

    # 4. Check for incomplete results
    is_incomplete = any(u['is_incomplete'] for u in units)

    # 5. Check for failures in compulsory units
    failed_compulsory = [u for u in compulsory_units if not u['is_passed'] and not u['is_incomplete']]
    failed_names = [u['name'] for u in failed_compulsory]
    all_passed = (len(failed_compulsory) == 0) and not is_incomplete

    comp_gps = [u['grade_point'] for u in compulsory_units]
    comp_sum = sum(comp_gps)
    comp_count = len(compulsory_units)

    optional_bonus = Decimal('0.00')
    if optional_units and not is_jr:
        opt_u = optional_units[0]
        # Points above 2.00
        if opt_u['grade_point'] > Decimal('2.00'):
            optional_bonus = opt_u['grade_point'] - Decimal('2.00')

    if is_incomplete:
        gpa = None
        overall_grade = '-'
        overall_remark = 'Incomplete'
    elif not all_passed:
        gpa = 0.00
        overall_grade = 'F'
        overall_remark = 'Fail'
    else:
        if comp_count > 0:
            raw_gpa = (comp_sum + optional_bonus) / Decimal(str(comp_count))
            gpa = float(min(Decimal('5.00'), round(raw_gpa, 2)))
        else:
            gpa = 0.00
        overall_grade, overall_remark = resolve_overall_grade_and_remark(gpa, is_passed=True)

    return {
        'gpa': gpa,
        'overall_grade': overall_grade,
        'overall_remark': overall_remark,
        'all_passed': all_passed,
        'is_incomplete': is_incomplete,
        'total_obtained': total_obtained,
        'total_full_marks': total_full_marks,
        'bangla_1st_marks': bangla_1st_marks,
        'failed_subjects': failed_names,
        'compulsory_count': comp_count,
        'optional_bonus': optional_bonus,
        'grade_points': [float(gp) for gp in comp_gps],
        'units': units,
    }


def extract_bangla_1st_marks(marks):
    """
    Extracts marks obtained in Bangla 1st Paper from an iterable of StudentMark objects or mark dicts.
    NCTB Bangla 1st Paper is identified via subject code ('101', 'BAN101') or name ('BANGLA 1ST PAPER', 'BANGLA 1').
    Returns float value (0.0 if missing, absent, unmarked, or exempt).
    """
    if not marks:
        return 0.0
    items = marks.values() if isinstance(marks, dict) else marks
    for m in items:
        sub = None
        if hasattr(m, 'exam_subject') and getattr(m.exam_subject, 'subject', None):
            sub = m.exam_subject.subject
        elif isinstance(m, dict) and 'subject' in m:
            sub = m['subject']
        elif isinstance(m, dict) and 'exam_subject' in m and hasattr(m['exam_subject'], 'subject'):
            sub = m['exam_subject'].subject

        if not sub:
            continue

        c_type = get_combined_subject_type(getattr(sub, 'code', ''), getattr(sub, 'name', ''))
        if c_type == ('BANGLA', 1):
            is_abs = getattr(m, 'is_absent', False) if not isinstance(m, dict) else m.get('is_absent', False)
            is_unmk = getattr(m, 'is_unmarked', False) if not isinstance(m, dict) else m.get('is_unmarked', False)
            if is_abs or is_unmk:
                return 0.0
            obt = getattr(m, 'marks_obtained', None) if not isinstance(m, dict) else m.get('marks_obtained')
            return float(obt or 0.0)
    return 0.0


def compute_merit_sort_key(is_passed, gpa=0.0, total=0.0, bangla_1st=0.0, roll=999999, failed_count=0, is_incomplete=False):
    """
    Universal Merit Ranking Key:
    - Tier 0: PASSING Students (all applicable subjects passed and complete)
        1. Highest GPA (descending -> -gpa)
        2. Total Marks (descending -> -total)
        3. Bangla 1st Paper Marks (descending -> -bangla_1st)
        4. Previous Roll Number (ascending -> roll)
    - Tier 1: FAILING Students (one or more failed subjects, or incomplete)
        1. Less Failing Subjects (ascending -> failed_count: fewer failed subjects ranks higher)
        2. Total Marks (descending -> -total)
        3. Bangla 1st Paper Marks (descending -> -bangla_1st)
        4. Previous Roll Number (ascending -> roll)
    """
    g = float(gpa or 0.0)
    tot = float(total or 0.0)
    b1 = float(bangla_1st or 0.0)
    try:
        r = int(roll) if roll is not None else 999999
    except (ValueError, TypeError):
        r = 999999
    fc = int(failed_count or 0)
    if is_incomplete and fc == 0:
        fc = 99

    if is_passed and not is_incomplete:
        return (0, -g, -tot, -b1, r)
    else:
        return (1, fc, -tot, -b1, r)


def passing_student_merit_key(item):
    """
    Merit sort key for passed students:
    1. Highest GPA (descending)
    2. Total Marks (descending)
    3. Bangla 1st Paper Marks (descending)
    4. Previous Roll Number (ascending)
    """
    gpa = float(item.get('gpa') or 0.0)
    tot = float(item.get('total_obtained') if item.get('total_obtained') is not None else (item.get('total') or 0.0))
    b1 = float(item.get('bangla_1st_marks') or 0.0)
    roll = item.get('roll_number') if item.get('roll_number') is not None else item.get('roll')
    if roll is None and 'enrollment' in item and hasattr(item['enrollment'], 'roll_number'):
        roll = item['enrollment'].roll_number
    try:
        r = int(roll) if roll is not None else 999999
    except (ValueError, TypeError):
        r = 999999
    return (-gpa, -tot, -b1, r)


def failing_student_merit_key(item):
    """
    Merit serial sort key for failing students:
    1. Less Failing Subjects (ascending: fewer failed subjects ranks higher)
    2. Total Marks (descending)
    3. Bangla 1st Paper Marks (descending)
    4. Previous Roll Number (ascending)
    """
    fc = item.get('failed_count')
    if fc is None:
        fc = len(item.get('failed_subjects', []))
    fc = int(fc)
    if item.get('is_incomplete') and fc == 0:
        fc = 99
    tot = float(item.get('total_obtained') if item.get('total_obtained') is not None else (item.get('total') or 0.0))
    b1 = float(item.get('bangla_1st_marks') or 0.0)
    roll = item.get('roll_number') if item.get('roll_number') is not None else item.get('roll')
    if roll is None and 'enrollment' in item and hasattr(item['enrollment'], 'roll_number'):
        roll = item['enrollment'].roll_number
    try:
        r = int(roll) if roll is not None else 999999
    except (ValueError, TypeError):
        r = 999999
    return (fc, -tot, -b1, r)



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
        subject (Bangla 1st/2nd or English 1st/2nd) for junior (Grades 6-8) or senior (Grades 9-10).
        Returns None for non-combined subjects.
        """
        if not hasattr(self, 'exam_subject') or not self.exam_subject:
            return None

        sub = self.exam_subject.subject
        comb_type = get_combined_subject_type(sub.code, sub.name)
        if not comb_type:
            return None

        if hasattr(self, '_combined_cache') and self._combined_cache is not None:
            return self._combined_cache

        cl = self.exam_subject.class_level
        is_jr = is_junior_class(cl)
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
            ctx = _compute_combined_context(p1, p2, family, is_junior=is_jr)
            self._combined_cache = ctx
            companion_mark._combined_cache = ctx
            return ctx
        else:
            # Companion mark not entered yet in system
            if not is_jr:
                # Senior class: missing companion mark means incomplete unit
                pct = round((float(self.marks_obtained) / 200.0) * 100, 2)
                ctx = {
                    'family': family,
                    'paper1_mark': self if p_num == 1 else None,
                    'paper2_mark': self if p_num == 2 else None,
                    'combined_score': self.marks_obtained,
                    'combined_full': Decimal('200.00'),
                    'combined_pass': Decimal('66.00'),
                    'is_passed': False,
                    'is_incomplete': True,
                    'percentage': pct,
                    'grade': '-',
                    'grade_point': Decimal('0.00'),
                    'failure_reasons': [f"Companion {family.title()} paper not yet entered"],
                    'standalone_fallback': False,
                }
                self._combined_cache = ctx
                return ctx
            else:
                # Junior fallback to standalone evaluation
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
                    'is_incomplete': False,
                    'percentage': pct,
                    'grade': grade,
                    'grade_point': gp,
                    'failure_reasons': [f"Below Pass Mark ({self.marks_obtained:g} / {self.exam_subject.pass_marks:g})"] if not standalone_passed and not self.is_absent else [],
                    'standalone_fallback': True,
                }
                self._combined_cache = ctx
                return ctx

    @property
    def combined_cq(self):
        ctx = self.get_combined_context()
        if ctx and not ctx.get('standalone_fallback'):
            return ctx.get('combined_cq')
        return self.cq_marks

    @property
    def combined_mcq(self):
        ctx = self.get_combined_context()
        if ctx and not ctx.get('standalone_fallback'):
            return ctx.get('combined_mcq')
        return self.mcq_marks

    @property
    def combined_total_halved(self):
        ctx = self.get_combined_context()
        if ctx and not ctx.get('standalone_fallback'):
            return ctx.get('combined_total_halved')
        return self.marks_obtained

    @property
    def percentage(self):
        if getattr(self, 'is_unmarked', False) or self.is_absent:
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
        - For combined subjects (Bangla/English in junior or senior): evaluated via combined context.
        - For senior classes (Grades 9 & 10): Board rules strictly enforced (CQ, MCQ, Practical passed separately + overall pass mark).
        - For junior classes (Grades 6 to 8): CQ and MCQ passes are NOT mandatory.
        """
        if getattr(self, 'is_unmarked', False) or self.is_absent:
            return False

        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['is_passed']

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
        return self.marks_obtained >= es.pass_marks

    @property
    def failure_reasons(self):
        """Returns human-readable failure details if any"""
        if getattr(self, 'is_unmarked', False):
            return []
        if self.is_absent:
            return ["Absent"]

        comb = self.get_combined_context()
        if comb and not comb.get('standalone_fallback'):
            return comb['failure_reasons']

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
        if self.marks_obtained < es.pass_marks:
            return [f"Below Pass Mark ({self.marks_obtained:g} / {es.pass_marks:g})"]
        return []

    def get_grade(self):
        """Looks up the grade scale automatically based on score percentage"""
        if getattr(self, 'is_unmarked', False):
            return "-"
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
        if getattr(self, 'is_unmarked', False):
            return Decimal('0.00')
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
