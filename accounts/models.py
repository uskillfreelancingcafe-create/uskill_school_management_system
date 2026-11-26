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
        default=Role.ADMIN,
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
        return self.role == self.Role.ADMIN or self.is_superuser

    @property
    def is_teacher(self):
        return self.role == self.Role.TEACHER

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