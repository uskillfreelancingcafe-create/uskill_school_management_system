from django.db import models
from django.contrib.auth.models import AbstractUser

class User(AbstractUser):
    class Role(models.TextChoices):
        ADMIN = 'ADMIN', 'Admin / Principal'
        TEACHER = 'TEACHER', 'Teacher'
        ACCOUNTANT = 'ACCOUNTANT', 'Accountant'
        STUDENT = 'STUDENT', 'Student'
        PARENT = 'PARENT', 'Parent'

    school = models.ForeignKey(
        'core.School',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='users',
        help_text="The school tenant this user belongs to"
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.TEACHER,
        help_text="Designated role of the user in the school system"
    )
    initial_password = models.CharField(
        max_length=128,
        blank=True,
        null=True,
        help_text="Initial or last admin-reset temporary password accessible to administrators"
    )
    must_change_password = models.BooleanField(
        default=False,
        help_text="Flags whether the user must change their temporary password upon login"
    )
    phone_number = models.CharField(max_length=20, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    profile_picture = models.ImageField(upload_to='profiles/', blank=True, null=True)

    @property
    def is_school_admin(self):
        if self.is_superuser:
            return True
        if self.role != self.Role.ADMIN:
            return False
        if hasattr(self, 'staff_profile') and self.staff_profile:
            desig = (getattr(self.staff_profile.designation, 'title', '') or '').lower()
            if desig and any(t in desig for t in ['teacher', 'lecturer', 'instructor', 'faculty']):
                if not any(admin_term in desig for admin_term in ['head', 'principal', 'vice', 'assistant head', 'director']):
                    return False
        return True

    @property
    def is_teacher(self):
        if self.role == self.Role.TEACHER:
            return True
        if hasattr(self, 'staff_profile') and self.staff_profile:
            desig = (getattr(self.staff_profile.designation, 'title', '') or '').lower()
            if any(t in desig for t in ['teacher', 'lecturer', 'instructor', 'faculty']):
                return True
        return False

    @property
    def is_accountant(self):
        return self.role == self.Role.ACCOUNTANT

    @property
    def is_student(self):
        return self.role == self.Role.STUDENT

    @property
    def is_parent(self):
        return self.role == self.Role.PARENT

    def save(self, *args, **kwargs):
        if not self.school_id and not self.is_superuser:
            from core.middleware import get_current_school
            self.school = get_current_school()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"