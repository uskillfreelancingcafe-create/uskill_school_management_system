import logging
from django.contrib.auth import get_user_model
from django.db import transaction
from accounts.utils import generate_random_password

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


def create_or_link_student_account(student, default_password=None):
    """
    Creates or links a User login account with role='STUDENT' for a student.
    If default_password is not supplied, generates a unique, readable random password.
    Returns (user, created, plain_password).
    """
    if student.user:
        return student.user, False, student.user.initial_password

    plain_password = default_password if default_password is not None else generate_random_password()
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
            existing.set_password(plain_password)
            existing.initial_password = plain_password
            existing.must_change_password = True
            existing.save()
            student.user = existing
            student.save(update_fields=['user'])
            return existing, False, plain_password
        else:
            username = f"{username}_{student.id}"

    with transaction.atomic():
        user = User.objects.create_user(
            username=username,
            email=student.parent_email or f"{username}@school.internal",
            first_name=student.first_name,
            last_name=student.last_name,
            role=User.Role.STUDENT,
            password=plain_password,
            school=student.school,
            initial_password=plain_password,
            must_change_password=True,
        )
        student.user = user
        student.save(update_fields=['user'])

    return user, True, plain_password


def bulk_create_student_accounts(default_password=None, school=None):
    """
    Auto-generates user accounts for all active students who currently lack one.
    Generates a unique random password for each student unless a specific default is provided.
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
            pwd = default_password if default_password is not None else generate_random_password()
            _, created, _ = create_or_link_student_account(std, default_password=pwd)
            if created:
                created_count += 1
        except Exception as e:
            logger.error(f"Error creating account for student {std.admission_number}: {e}")

    return created_count
