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


def generate_next_admission_number(class_level=None, session=None, year=None, class_name=None, existing_in_batch=None, offset=0):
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
