import re
from datetime import datetime


def process_repositioned_image(file_obj=None, base64_str=None, max_size=(800, 1000)):
    """
    Parses and sanitizes image data from either an uploaded file or a base64 string.
    Converts transparent or palette images to RGB, validates with PIL, and outputs
    high-quality JPEG bytes.
    Returns bytes.
    """
    import base64
    import io
    from PIL import Image

    image = None
    if file_obj:
        try:
            image = Image.open(file_obj)
        except Exception as e:
            raise ValueError(f"Invalid image file: {e}")
    elif base64_str:
        try:
            raw_str = str(base64_str)
            if ',' in raw_str:
                raw_str = raw_str.split(',', 1)[1]
            raw_bytes = base64.b64decode(raw_str)
            image = Image.open(io.BytesIO(raw_bytes))
        except Exception as e:
            raise ValueError(f"Invalid base64 image data: {e}")
    else:
        raise ValueError("No image data provided.")

    if not image:
        raise ValueError("Could not open image.")

    # Convert to RGB mode (handling transparency if PNG/WEBP/GIF)
    if image.mode in ('RGBA', 'LA'):
        bg = Image.new('RGB', image.size, (255, 255, 255))
        bg.paste(image, mask=image.split()[-1])
        image = bg
    elif image.mode == 'P':
        image = image.convert('RGBA')
        bg = Image.new('RGB', image.size, (255, 255, 255))
        bg.paste(image, mask=image.split()[-1])
        image = bg
    elif image.mode != 'RGB':
        image = image.convert('RGB')

    # Optional resize if dimensions are excessively large
    if max_size and (image.width > max_size[0] or image.height > max_size[1]):
        image.thumbnail(max_size, Image.Resampling.LANCZOS)

    output = io.BytesIO()
    image.save(output, format='JPEG', quality=95, optimize=True)
    return output.getvalue()


def save_repositioned_student_photo(student, file_obj=None, base64_str=None):
    """
    Processes and saves the repositioned photo to the student model.
    """
    import time
    from django.core.files.base import ContentFile

    jpeg_bytes = process_repositioned_image(file_obj=file_obj, base64_str=base64_str)
    filename = f"student_{student.admission_number}_{int(time.time())}.jpg"
    
    student.photo.save(filename, ContentFile(jpeg_bytes), save=True)
    return student.photo.url


def generate_next_admission_number(class_level=None, session=None, year=None, class_name=None, existing_in_batch=None, offset=0, school=None):
    """
    Generates an auto-incremented admission number in the format:
    YearGrade001, 002, ...
    e.g. 20268001, 20268002, 202610001
    - Year: 4 digits (e.g. 2026)
    - Grade: grade digit/number (e.g. 8 for Class 8 / Grade 8, 10 for Class 10)
    - Sequence: 3-digit zero-padded sequence (001, 002, ...)

    :param class_level: ClassLevel instance (optional)
    :param session: AcademicSession instance (optional)
    :param year: int or str for year (optional)
    :param class_name: str for class/grade name (optional)
    :param existing_in_batch: iterable/set of admission numbers already planned in the current batch
    :param offset: integer offset to add to next_seq (default: 0)
    :param school: School tenant instance (optional)
    :return: str formatted admission number
    """
    from .models import Student
    from core.models import get_tenant_school_filter
    from core.middleware import get_current_school

    if school is None:
        school = getattr(class_level, 'school', None) or getattr(session, 'school', None) or get_current_school()

    # 1. Determine Year
    if not year:
        if session and getattr(session, 'start_date', None):
            year = session.start_date.year
        elif session and getattr(session, 'name', None):
            m = re.search(r'\d{4}', str(session.name))
            year = int(m.group(0)) if m else datetime.now().year
        else:
            year = datetime.now().year

    # 2. Determine Grade code
    raw_class = class_name
    if not raw_class and class_level and getattr(class_level, 'name', None):
        raw_class = class_level.name
    raw_class = str(raw_class or '')

    # Extract digits from class name (e.g. "Grade 8" -> "8", "Class 10" -> "10")
    m_grade = re.search(r'\d+', raw_class)
    if m_grade:
        grade_code = m_grade.group(0)
    else:
        clean = re.sub(r'[^a-zA-Z0-9]', '', raw_class)
        grade_code = clean if clean else "0"

    prefix = f"{year}{grade_code}"

    # 3. Find highest existing numeric suffix with this prefix in DB
    existing_admissions = Student.objects.filter(
        get_tenant_school_filter(school),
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


def get_student_navigation(student, current_enrollment=None, request=None):
    """
    Computes previous and next student relative to the current student
    within their active class cohort, preserving query filters when available.
    """
    from core.models import AcademicSession
    from academics.models import ClassLevel, Section
    from .models import Student, StudentEnrollment

    session_id = request.GET.get('session') if request else None
    class_id = request.GET.get('class_level') if request else None
    section_id = request.GET.get('section') if request else None

    session = None
    class_level = None
    section = None

    if current_enrollment:
        session = current_enrollment.session
        class_level = current_enrollment.class_level
        section = current_enrollment.section

    # Override with request query params if explicitly passed
    if session_id and str(session_id).isdigit():
        found_session = AcademicSession.objects.filter(id=int(session_id)).first()
        if found_session:
            session = found_session

    if class_id and str(class_id).isdigit():
        found_class = ClassLevel.objects.filter(id=int(class_id)).first()
        if found_class:
            class_level = found_class

    if section_id and str(section_id).isdigit():
        found_section = Section.objects.filter(id=int(section_id)).first()
        if found_section:
            section = found_section

    student_list = []
    context_label = ""

    if class_level and session:
        qs = StudentEnrollment.objects.filter(
            session=session,
            class_level=class_level,
            student__is_active=True
        )
        if section_id and section:
            qs = qs.filter(section=section)
            context_label = f"{class_level.name} - Sec {section.name}"
        else:
            context_label = f"{class_level.name}"

        enrollments = list(qs.select_related('student', 'section', 'class_level').order_by(
            'section__name', 'roll_number', 'student__admission_number', 'student__id'
        ))

        for en in enrollments:
            s = en.student
            s.nav_roll = en.roll_number
            s.nav_section = en.section.name if en.section else ""
            student_list.append(s)

    if not student_list or student not in student_list:
        # Fallback to all active students in school
        all_students = list(Student.objects.filter(is_active=True).order_by('admission_number', 'id'))
        if student in all_students:
            student_list = all_students
            context_label = "All Students"
        else:
            # If current student is inactive, include all
            student_list = list(Student.objects.all().order_by('admission_number', 'id'))
            context_label = "All Students"

    try:
        current_idx = student_list.index(student)
    except ValueError:
        return {
            'prev_student': None,
            'next_student': None,
            'current_index': 0,
            'total_count': 0,
            'context_label': context_label,
            'query_params': '',
        }

    prev_student = student_list[current_idx - 1] if current_idx > 0 else None
    next_student = student_list[current_idx + 1] if current_idx < len(student_list) - 1 else None

    # Preserve any query parameters
    q_params = []
    if request:
        for k in ['session', 'class_level', 'section', 'q', 'privilege', 'tab', 'school']:
            v = request.GET.get(k)
            if v:
                q_params.append(f"{k}={v}")
    query_string = f"?{'&'.join(q_params)}" if q_params else ""

    return {
        'prev_student': prev_student,
        'next_student': next_student,
        'current_index': current_idx + 1,
        'total_count': len(student_list),
        'context_label': context_label,
        'query_params': query_string,
    }
