from django.db import models
from django.conf import settings

class Department(models.Model):
    """E.g., Science, Humanities, Administration, Sports"""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name


class Designation(models.Model):
    """E.g., Senior Teacher, Assistant Teacher, Accountant, Principal"""
    title = models.CharField(max_length=100, unique=True)
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name='designations')

    def __str__(self):
        return self.title


class StaffProfile(models.Model):
    GENDER_CHOICES = [
        ('M', 'Male'),
        ('F', 'Female'),
        ('O', 'Other'),
    ]

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='staff_profile')
    employee_id = models.CharField(max_length=30, unique=True, help_text="e.g. EMP-001")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True)
    designation = models.ForeignKey(Designation, on_delete=models.SET_NULL, null=True, blank=True)
    gender = models.CharField(max_length=1, choices=GENDER_CHOICES)
    date_of_birth = models.DateField(blank=True, null=True)
    date_of_joining = models.DateField()
    qualification = models.CharField(max_length=255, blank=True, null=True, help_text="e.g. M.Sc in Mathematics, B.Ed")
    basic_salary = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Base monthly salary")
    emergency_contact = models.CharField(max_length=50, blank=True, null=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.employee_id})"