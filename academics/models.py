from decimal import Decimal
from django.db import models
from django.conf import settings

class ClassLevel(models.Model):
    """E.g., Grade 1, Grade 10, Class 6"""
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='classes')
    name = models.CharField(max_length=50, help_text="e.g. Grade 10")
    numeric_order = models.PositiveSmallIntegerField(help_text="For ordering (e.g. 10 for Grade 10)")
    absence_fine_per_day = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        default=Decimal('30.00'),
        help_text="Fine charged per absent day for students in this class/grade (e.g. 30.00 Taka). Set to 0.00 to disable."
    )

    class Meta:
        ordering = ['numeric_order']
        verbose_name = "Class / Grade"
        verbose_name_plural = "Classes / Grades"
        constraints = [
            models.UniqueConstraint(fields=['school', 'name'], name='unique_school_class_level')
        ]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            curr = get_current_school()
            if curr:
                self.school = curr
        super().save(*args, **kwargs)

    @property
    def has_groups(self):
        """Only Grades 9 and 10 have academic groups (Science, Humanities, Business Studies)."""
        return self.numeric_order in [9, 10]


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
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='subjects')
    name = models.CharField(max_length=100)
    code = models.CharField(max_length=20, help_text="e.g. MATH101")
    is_optional = models.BooleanField(default=False)
    classes = models.ManyToManyField('ClassLevel', blank=True, related_name='offered_subjects')

    # Component Marks Breakdown
    has_cq = models.BooleanField(default=True, help_text="Creative / Written section")
    cq_full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=70.00)
    cq_pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=23.00)

    has_mcq = models.BooleanField(default=True, help_text="Multiple Choice Questions section")
    mcq_full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=30.00)
    mcq_pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=10.00)

    has_practical = models.BooleanField(default=False, help_text="Practical laboratory or field work")
    practical_full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)
    practical_pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=0.00)

    full_marks = models.DecimalField(max_digits=5, decimal_places=2, default=100.00)
    pass_marks = models.DecimalField(max_digits=5, decimal_places=2, default=33.00)
    
    group = models.CharField(
        max_length=50, blank=True, null=True,
        help_text="e.g. Science, Humanities, Business Studies, General"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school', 'code'], name='unique_school_subject_code')
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            curr = get_current_school()
            if curr:
                self.school = curr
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


class ClassPeriod(models.Model):
    """Defines a period / time slot in the school daily schedule"""
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='class_periods')
    name = models.CharField(max_length=50, help_text="e.g. Period 1, Morning Assembly, Recess")
    period_number = models.PositiveSmallIntegerField(default=1, help_text="Sequence order of the period")
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_break = models.BooleanField(default=False, help_text="Check if this slot is a break, recess, or assembly")

    class Meta:
        ordering = ['period_number', 'start_time']
        verbose_name = "Class Period / Time Slot"
        verbose_name_plural = "Class Periods / Time Slots"

    def __str__(self):
        break_tag = " (Break)" if self.is_break else ""
        return f"{self.name} ({self.start_time.strftime('%H:%M')} - {self.end_time.strftime('%H:%M')}){break_tag}"

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            curr = get_current_school()
            if curr:
                self.school = curr
        super().save(*args, **kwargs)


class TimetableEntry(models.Model):
    """An individual scheduled class slot on the weekly timetable"""
    DAYS_OF_WEEK = [
        (1, 'Monday'),
        (2, 'Tuesday'),
        (3, 'Wednesday'),
        (4, 'Thursday'),
        (5, 'Friday'),
        (6, 'Saturday'),
        (7, 'Sunday'),
    ]

    session = models.ForeignKey(
        'core.AcademicSession',
        on_delete=models.CASCADE,
        related_name='timetable_entries'
    )
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE, related_name='timetable_entries')
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='timetable_entries')
    day_of_week = models.PositiveSmallIntegerField(choices=DAYS_OF_WEEK)
    period = models.ForeignKey(ClassPeriod, on_delete=models.CASCADE, related_name='timetable_entries')
    subject = models.ForeignKey(Subject, on_delete=models.CASCADE, related_name='timetable_entries')
    teacher = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        limit_choices_to={'role': 'TEACHER'},
        related_name='teaching_schedule'
    )
    room = models.CharField(max_length=50, blank=True, null=True, help_text="e.g. Room 101, Science Lab")

    class Meta:
        unique_together = ('session', 'class_level', 'section', 'day_of_week', 'period')
        ordering = ['day_of_week', 'period__period_number']
        verbose_name = "Timetable Entry"
        verbose_name_plural = "Timetable Entries"

    def clean(self):
        from django.core.exceptions import ValidationError
        # 1. Conflict Check: Teacher conflict
        if self.teacher:
            teacher_conflict = TimetableEntry.objects.filter(
                session=self.session,
                day_of_week=self.day_of_week,
                period=self.period,
                teacher=self.teacher
            ).exclude(pk=self.pk).first()

            if teacher_conflict:
                teacher_name = self.teacher.get_full_name() or self.teacher.username
                day_name = self.get_day_of_week_display()
                conflict_class = f"{teacher_conflict.class_level.name} - Section {teacher_conflict.section.name}"
                raise ValidationError(
                    f"Teacher conflict: {teacher_name} is already assigned to {conflict_class} on {day_name} during {self.period.name}."
                )

        # 2. Conflict Check: Room conflict
        if self.room and self.room.strip():
            room_conflict = TimetableEntry.objects.filter(
                session=self.session,
                day_of_week=self.day_of_week,
                period=self.period,
                room__iexact=self.room.strip()
            ).exclude(pk=self.pk).first()

            if room_conflict:
                day_name = self.get_day_of_week_display()
                conflict_class = f"{room_conflict.class_level.name} - Section {room_conflict.section.name}"
                raise ValidationError(
                    f"Room conflict: Room '{self.room}' is already booked for {conflict_class} on {day_name} during {self.period.name}."
                )

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.class_level.name}-{self.section.name} | {self.get_day_of_week_display()} {self.period.name}: {self.subject.name}"