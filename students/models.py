from django.db import models
from django.conf import settings
from core.models import AcademicSession
from academics.models import ClassLevel, Section

class Student(models.Model):
    GENDER_CHOICES = [
        ('M', 'Male'),
        ('F', 'Female'),
        ('O', 'Other'),
    ]

    BLOOD_GROUPS = [
        ('A+', 'A+'), ('A-', 'A-'),
        ('B+', 'B+'), ('B-', 'B-'),
        ('O+', 'O+'), ('O-', 'O-'),
        ('AB+', 'AB+'), ('AB-', 'AB-'),
    ]

    PRIVILEGE_CHOICES = [
        ('REGULAR', 'Regular'),
        ('SCHOLARSHIP', 'Scholarship'),
        ('DONOR_FAMILY', 'Donor Family'),
        ('HALF_TUITION', 'Half Tuition Fee'),
        ('SPECIAL_WAIVER', 'Special Waiver'),
    ]

    RELIGION_CHOICES = [
        ('Islam', 'Islam'),
        ('Hinduism', 'Hinduism'),
        ('Christianity', 'Christianity'),
        ('Buddhism', 'Buddhism'),
        ('Other', 'Other'),
    ]

    # School tenant
    school = models.ForeignKey(
        'core.School',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='students',
        help_text="School this student belongs to"
    )

    # Optional login account for the student
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='student_profile'
    )
    admission_number = models.CharField(max_length=50, help_text="e.g. ADM-2026-0001")
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    date_of_birth = models.DateField(blank=True, null=True)
    blood_group = models.CharField(max_length=5, choices=BLOOD_GROUPS, blank=True, null=True)
    religion = models.CharField(max_length=50, choices=RELIGION_CHOICES, blank=True, null=True)
    privilege = models.CharField(max_length=30, choices=PRIVILEGE_CHOICES, default='REGULAR', blank=True, verbose_name="Privilege")
    photo = models.ImageField(upload_to='students/', blank=True, null=True)
    date_of_admission = models.DateField(auto_now_add=True)
    
    # Guardian / Parent Info
    parent_name = models.CharField(max_length=150)
    parent_phone = models.CharField(max_length=25)
    parent_email = models.EmailField(blank=True, null=True)
    parent_relation = models.CharField(max_length=50, default="Father", help_text="Father / Mother / Guardian")
    address = models.TextField()

    is_active = models.BooleanField(default=True)

    def save(self, *args, **kwargs):
        if not self.privilege:
            self.privilege = 'REGULAR'
        if not self.school_id:
            from core.middleware import get_current_school
            curr = get_current_school()
            if curr:
                self.school = curr
        super().save(*args, **kwargs)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school', 'admission_number'], name='unique_school_admission_number')
        ]

    def __str__(self):
        return f"{self.first_name} {self.last_name} ({self.admission_number})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class StudentEnrollment(models.Model):
    """
    Tracks which Class, Section, and Roll Number a student holds in a given Academic Session.
    This preserves academic history across promotions.
    """
    GROUP_CHOICES = [
        ('Science', 'Science'),
        ('Humanities', 'Humanities'),
        ('Business Studies', 'Business Studies'),
    ]

    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='enrollments')
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE, related_name='student_enrollments')
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='enrolled_students')
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='enrolled_students')
    roll_number = models.PositiveIntegerField(help_text="Roll number for this session & section")
    group = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        choices=GROUP_CHOICES,
        help_text="Academic group for Grades 9 & 10 (Science, Humanities, Business Studies)"
    )
    fourth_subject = models.ForeignKey(
        'academics.Subject',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='fourth_subject_enrollments',
        help_text="Optional 4th subject for Grades 9 & 10 (e.g., Higher Mathematics or Agriculture)"
    )

    class Meta:
        # A student can only be enrolled once per academic session
        unique_together = ('student', 'session')
        # Roll numbers must be unique within a section for a given session
        # unique_together = (('student', 'session'), ('session', 'section', 'roll_number'))
        ordering = ['class_level', 'section', 'roll_number']

    def __str__(self):
        return f"{self.student.full_name} | {self.class_level.name}-{self.section.name} (Roll: {self.roll_number})"