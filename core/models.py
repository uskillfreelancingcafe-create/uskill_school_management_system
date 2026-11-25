from django.db import models
from django.utils import timezone

class SchoolSetting(models.Model):
    """General school identity details used on report cards, fee slips, etc."""
    school_name = models.CharField(max_length=200, default="My School")
    school_motto = models.CharField(max_length=255, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    phone = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    logo = models.ImageField(upload_to='school_logo/', blank=True, null=True)

    def __str__(self):
        return self.school_name

    class Meta:
        verbose_name = "School Setting"
        verbose_name_plural = "School Settings"


class AcademicSession(models.Model):
    """E.g., 2026-2027"""
    name = models.CharField(max_length=50, unique=True, help_text="e.g. 2026-2027")
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False, help_text="Only one session should be active at a time")

    def save(self, *args, **kwargs):
        # Ensure only one session is marked as current
        if self.is_current:
            AcademicSession.objects.filter(is_current=True).exclude(pk=self.pk).update(is_current=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} {'(Current)' if self.is_current else ''}"


class AcademicTerm(models.Model):
    """E.g., 1st Term, Mid-Term, Final Term"""
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE, related_name='terms')
    name = models.CharField(max_length=50, help_text="e.g. First Term, Second Term")
    is_current = models.BooleanField(default=False)

    def save(self, *args, **kwargs):
        if self.is_current:
            AcademicTerm.objects.filter(session=self.session, is_current=True).exclude(pk=self.pk).update(is_current=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.session.name}"


class Notice(models.Model):
    class Category(models.TextChoices):
        ACADEMIC = 'ACADEMIC', 'Academic'
        EXAMINATION = 'EXAMINATION', 'Examination'
        ADMISSION = 'ADMISSION', 'Admission'
        EVENT = 'EVENT', 'Event & Sports'
        HOLIDAY = 'HOLIDAY', 'Holiday'

    title = models.CharField(max_length=200)
    category = models.CharField(max_length=30, choices=Category.choices, default=Category.ACADEMIC)
    content = models.TextField()
    published_date = models.DateField(default=timezone.localdate)
    is_pinned = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    file_attachment = models.FileField(upload_to='notices/', blank=True, null=True)

    class Meta:
        ordering = ['-is_pinned', '-published_date', '-id']

    def __str__(self):
        return self.title
