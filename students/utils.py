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


def is_senior_group_class(class_level):
    """Returns True if the ClassLevel supports academic groups / 4th subjects (Grades 9 & 10)."""
    if not class_level:
        return False
    if getattr(class_level, 'has_groups', False):
        return True
    return getattr(class_level, 'numeric_order', None) in [9, 10]


def is_agriculture_subject(subject):
    """Returns True if subject represents Agriculture (code 134 or 'agri' in name)."""
    if not subject:
        return False
    code = (getattr(subject, 'code', '') or '').strip().upper()
    name = (getattr(subject, 'name', '') or '').strip().lower()
    return code == '134' or 'agri' in name


def is_fourth_subject_allowed_for_group(subject, group):
    """
    Determines whether an optional 4th subject is valid for a senior student's academic group:
    - Science students can choose either Higher Mathematics (Science only) or Agriculture (plus General optional).
    - Humanities / Business Studies students choose Agriculture (or non-Science-only optional subjects).
    """
    if not subject or not getattr(subject, 'is_optional', False):
        return False

    if not group:
        return True

    g_lower = str(group).strip().lower()
    sub_grp = (getattr(subject, 'group', '') or '').strip().lower()

    is_science_group = 'science' in g_lower
    is_hum_or_bus_group = ('humanities' in g_lower or 'arts' in g_lower or 'business' in g_lower or 'commerce' in g_lower)

    if is_science_group:
        if 'science' in sub_grp or sub_grp in ('', 'general') or is_agriculture_subject(subject):
            return True
        if ('humanities' in sub_grp or 'business' in sub_grp) and not (
            sub_grp in ('humanities only', 'business studies only', 'business only')
        ):
            return True
        return False

    if is_hum_or_bus_group:
        # Exclude subjects strictly marked for Science only
        is_science_only = ('science' in sub_grp and 'humanities' not in sub_grp and 'business' not in sub_grp)
        if is_science_only:
            return False
        if 'humanities' in g_lower and 'business' in sub_grp and 'humanities' not in sub_grp:
            return False
        if ('business' in g_lower or 'commerce' in g_lower) and 'humanities' in sub_grp and 'business' not in sub_grp:
            return False
        return True

    return True


def get_optional_fourth_subjects(school=None, class_level=None, group=None):
    """
    Returns ordered list of optional 4th-subject Subject objects applicable for the school,
    optionally narrowed to class_level (when M2M classes are configured) and group.
    """
    from academics.models import Subject
    from core.models import get_tenant_school_filter

    if school is None and class_level is not None:
        school = getattr(class_level, 'school', None)

    qs = Subject.objects.filter(
        get_tenant_school_filter(school),
        is_optional=True,
    ).prefetch_related('classes').order_by('code', 'name')

    candidates = list(qs)
    if class_level is not None:
        any_mapped = any(s.classes.exists() for s in candidates)
        if any_mapped:
            candidates = [
                s for s in candidates
                if not s.classes.exists() or any(c.id == class_level.id for c in s.classes.all())
            ]

    if group:
        candidates = [s for s in candidates if is_fourth_subject_allowed_for_group(s, group)]

    return candidates


def get_default_fourth_subject(school=None, class_level=None, group=None):
    """
    Returns the default optional 4th subject for a group in Grades 9 & 10:
    - For Humanities / Business Studies: Agriculture (if configured).
    - For Science: None if multiple options exist (prompt explicit choice), or single option.
    """
    if class_level is not None and not is_senior_group_class(class_level):
        return None
    if not group:
        return None

    options = get_optional_fourth_subjects(school=school, class_level=class_level, group=group)
    if not options:
        return None

    g_lower = str(group).strip().lower()
    if 'humanities' in g_lower or 'arts' in g_lower or 'business' in g_lower or 'commerce' in g_lower:
        for s in options:
            if is_agriculture_subject(s):
                return s
        return options[0]

    if len(options) == 1:
        return options[0]
    return None


def resolve_fourth_subject(school=None, class_level=None, group=None, raw_value=None):
    """
    Resolves a raw form/CSV/API value (Subject instance, PK, code, or name) into a valid
    optional 4th Subject for (school, class_level, group).
    Returns (subject_or_none, error_message_or_none).
    """
    from academics.models import Subject

    if class_level is not None and not is_senior_group_class(class_level):
        return None, None

    if school is None and class_level is not None:
        school = getattr(class_level, 'school', None)

    if isinstance(raw_value, Subject):
        sub = raw_value
    elif raw_value is None or str(raw_value).strip() == '':
        return get_default_fourth_subject(school=school, class_level=class_level, group=group), None
    else:
        val_str = str(raw_value).strip()
        all_opts = get_optional_fourth_subjects(school=school, class_level=class_level, group=None)
        sub = None
        if val_str.isdigit():
            val_int = int(val_str)
            sub = next((s for s in all_opts if s.id == val_int), None)
        if not sub:
            val_upper = val_str.upper()
            sub = next((s for s in all_opts if (s.code or '').strip().upper() == val_upper), None)
        if not sub:
            val_lower = val_str.lower()
            sub = next((s for s in all_opts if (s.name or '').strip().lower() == val_lower), None)
        if not sub:
            val_lower = val_str.lower()
            if val_lower in ('hm', 'higher math', 'higher maths', 'higher mathematics', 'h. math', 'h.math'):
                sub = next((s for s in all_opts if 'higher math' in (s.name or '').lower() or (s.code or '') == '126'), None)
            elif val_lower in ('agr', 'agri', 'agriculture', 'agriculture studies'):
                sub = next((s for s in all_opts if is_agriculture_subject(s)), None)
            else:
                sub = next((s for s in all_opts if val_lower in (s.name or '').lower()), None)
        if not sub:
            return None, f"Optional 4th subject '{val_str}' was not found."

    if not getattr(sub, 'is_optional', False):
        return None, f"'{sub.name}' is not configured as an optional 4th subject."

    if group and not is_fourth_subject_allowed_for_group(sub, group):
        return None, f"'{sub.name}' is not valid as a 4th subject for the {group} group."

    return sub, None


def get_fourth_subjects_payload(school=None):
    """
    Returns a JSON-serializable dict keyed by str(class_level.id) mapping:
      {
        "has_groups": bool,
        "by_group": {
          "Science": [{"id": int, "name": str, "code": str, "is_default": bool}, ...],
          "Humanities": [...],
          "Business Studies": [...],
        }
      }
    """
    from academics.models import ClassLevel
    from core.models import get_tenant_school_filter

    groups = ['Science', 'Humanities', 'Business Studies']
    payload = {}
    for cl in ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order'):
        has_grp = is_senior_group_class(cl)
        by_group = {}
        if has_grp:
            for g in groups:
                opts = get_optional_fourth_subjects(school=school, class_level=cl, group=g)
                default_sub = get_default_fourth_subject(school=school, class_level=cl, group=g)
                default_id = default_sub.id if default_sub else None
                by_group[g] = [
                    {
                        'id': s.id,
                        'name': s.name,
                        'code': s.code,
                        'is_default': (s.id == default_id),
                    }
                    for s in opts
                ]
        payload[str(cl.id)] = {
            'has_groups': has_grp,
            'by_group': by_group,
        }
    return payload
