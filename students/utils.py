import re
from datetime import datetime


def generate_next_admission_number(class_level=None, session=None, year=None, class_name=None, existing_in_batch=None, offset=0):
    """
    Generates an auto-incremented admission number in the format:
    ADM-Year-Gradename-001, 002, ...
    e.g. ADM-2026-Class6-001 or ADM-2026-Grade10-001

    :param class_level: ClassLevel instance (optional)
    :param session: AcademicSession instance (optional)
    :param year: int or str for year (optional)
    :param class_name: str for class/grade name (optional)
    :param existing_in_batch: iterable/set of admission numbers already planned in the current batch
    :param offset: integer offset to add to next_seq (default: 0)
    :return: str formatted admission number
    """
    from .models import Student

    # 1. Determine Year
    if not year:
        if session and getattr(session, 'start_date', None):
            year = session.start_date.year
        elif session and getattr(session, 'name', None):
            m = re.search(r'\d{4}', str(session.name))
            year = int(m.group(0)) if m else datetime.now().year
        else:
            year = datetime.now().year

    # 2. Determine Gradename
    if not class_name:
        if class_level and getattr(class_level, 'name', None):
            class_name = class_level.name
        else:
            class_name = "General"

    # Sanitize Gradename: strip spaces, non-alphanumeric (e.g. "Class 6" -> "Class6", "Grade 10" -> "Grade10")
    clean_grade = re.sub(r'[^a-zA-Z0-9]', '', str(class_name)) or "General"

    prefix = f"ADM-{year}-{clean_grade}-"

    # 3. Find highest existing numeric suffix with this prefix in DB
    existing_admissions = Student.objects.filter(
        admission_number__startswith=prefix
    ).values_list('admission_number', flat=True)

    max_seq = 0
    for adm in existing_admissions:
        suffix = adm[len(prefix):]
        if suffix.isdigit():
            max_seq = max(max_seq, int(suffix))

    # 4. Also check against batch in-memory records
    if existing_in_batch:
        for adm in existing_in_batch:
            if adm.startswith(prefix):
                suffix = adm[len(prefix):]
                if suffix.isdigit():
                    max_seq = max(max_seq, int(suffix))

    next_seq = max_seq + 1 + offset
    return f"{prefix}{next_seq:03d}"
