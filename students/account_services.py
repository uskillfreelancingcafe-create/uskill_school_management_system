import logging
from django.contrib.auth import get_user_model
from django.db import transaction

logger = logging.getLogger(__name__)
User = get_user_model()


def clean_student_username(admission_number, student_id=None):
    """
    Derives a standard, URL-safe and login-friendly username from the student's admission number.
    e.g., 'ADM-2026-0001' -> 'adm-2026-0001'
    """
    raw = str(admission_number or '').strip().replace(' ', '_').lower()
    if not raw:
        raw = f"student_{student_id or 'user'}"
    return raw


def create_or_link_student_account(student, default_password='student123'):
    """
    Creates or links a User login account with role='STUDENT' for a student.
    Returns (user, created, plain_password).
    """
    if student.user:
        return student.user, False, None

    username = clean_student_username(student.admission_number, student.id)
    
    # Check if a user with this username exists
    existing = User.objects.filter(username__iexact=username).first()
    if existing:
        # Check if already linked to another student
        has_other_student = hasattr(existing, 'student_profile') and existing.student_profile is not None and existing.student_profile.id != student.id
        if not has_other_student:
            existing.role = User.Role.STUDENT
            existing.first_name = student.first_name
            existing.last_name = student.last_name
            existing.save()
            student.user = existing
            student.save(update_fields=['user'])
            return existing, False, default_password
        else:
            username = f"{username}_{student.id}"

    with transaction.atomic():
        user = User.objects.create_user(
            username=username,
            email=student.parent_email or f"{username}@school.internal",
            first_name=student.first_name,
            last_name=student.last_name,
            role=User.Role.STUDENT,
            password=default_password,
            school=student.school
        )
        student.user = user
        student.save(update_fields=['user'])

    return user, True, default_password


def bulk_create_student_accounts(default_password='student123', school=None):
    """
    Auto-generates user accounts for all active students who currently lack one.
    Returns count of created accounts.
    """
    from students.models import Student
    from core.models import get_tenant_school_filter
    from core.middleware import get_current_school

    if school is None:
        school = get_current_school()

    unlinked_students = Student.objects.filter(
        get_tenant_school_filter(school),
        user__isnull=True
    ).order_by('id')
    created_count = 0

    for std in unlinked_students:
        try:
            _, created, _ = create_or_link_student_account(std, default_password=default_password)
            if created:
                created_count += 1
        except Exception as e:
            logger.error(f"Error creating account for student {std.admission_number}: {e}")

    return created_count
