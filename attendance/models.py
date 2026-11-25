from django.db import models
from django.conf import settings
from django.utils import timezone
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from students.models import Student
from staff.models import StaffProfile

class StudentAttendance(models.Model):
    STATUS_CHOICES = [
        ('PRESENT', 'Present'),
        ('ABSENT', 'Absent'),
        ('LATE', 'Late'),
        ('EXCUSED', 'Excused'),
    ]

    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='student_attendance_records')
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='attendance_records')
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE)
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE)
    section = models.ForeignKey(Section, on_delete=models.CASCADE)
    date = models.DateField(default=timezone.now)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PRESENT')
    note = models.CharField(max_length=150, blank=True, null=True)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('student', 'date')
        ordering = ['-date', 'class_level', 'section', 'student']
        verbose_name = "Student Attendance"
        verbose_name_plural = "Student Attendance Records"

    def save(self, *args, **kwargs):
        if not self.school_id:
            if self.student and getattr(self.student, 'school_id', None):
                self.school = self.student.school
            else:
                from core.middleware import get_current_school
                self.school = get_current_school()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.student.full_name} - {self.date} ({self.status})"


class StaffAttendance(models.Model):
    STATUS_CHOICES = [
        ('PRESENT', 'Present'),
        ('ABSENT', 'Absent'),
        ('LATE', 'Late'),
        ('LEAVE', 'On Leave'),
    ]

    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='staff_attendance_records')
    staff = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name='attendance_records')
    date = models.DateField(default=timezone.now)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PRESENT')
    note = models.CharField(max_length=150, blank=True, null=True)
    marked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('staff', 'date')
        ordering = ['-date', 'staff']
        verbose_name = "Staff Attendance"
        verbose_name_plural = "Staff Attendance Records"

    def save(self, *args, **kwargs):
        if not self.school_id:
            if self.staff and getattr(self.staff, 'school_id', None):
                self.school = self.staff.school
            else:
                from core.middleware import get_current_school
                self.school = get_current_school()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.staff} - {self.date} ({self.status})"
