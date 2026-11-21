from django.db import models
from django.conf import settings

class ClassLevel(models.Model):
    """E.g., Grade 1, Grade 10, Class 6"""
    name = models.CharField(max_length=50, unique=True, help_text="e.g. Grade 10")
    numeric_order = models.PositiveSmallIntegerField(help_text="For ordering (e.g. 10 for Grade 10)")

    class Meta:
        ordering = ['numeric_order']
        verbose_name = "Class / Grade"
        verbose_name_plural = "Classes / Grades"

    def __str__(self):
        return self.name


class Section(models.Model):
    """E.g., Section A, Section B under a specific Class"""
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='sections')
    name = models.CharField(max_length=10, help_text="e.g. A, B, C")
    capacity = models.PositiveIntegerField(default=40)

    class Meta:
        unique_together = ('class_level', 'name')
        ordering = ['class_level', 'name']

    def __str__(self):
        return f"{self.class_level.name} - Section {self.name}"


class Subject(models.Model):
    """E.g., Mathematics, English, Physics"""
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, unique=True, help_text="e.g. MATH101")
    is_optional = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.name} ({self.code})"


class ClassSubject(models.Model):
    """Maps which subject is taught in which Class & Section, and by which Teacher"""
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='class_subjects')
    section = models.ForeignKey(Section, on_delete=models.CASCADE, null=True, blank=True, help_text="Optional: leave blank if for all sections")
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE)
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={'role': 'TEACHER'},
        related_name='assigned_subjects'
    )

    class Meta:
        verbose_name = "Class Subject Assignment"
        verbose_name_plural = "Class Subject Assignments"

    def __str__(self):
        sec_str = f" ({self.section.name})" if self.section else ""
        return f"{self.class_level.name}{sec_str} - {self.subject.name}"