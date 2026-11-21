import re
from django.db import migrations


def update_admission_numbers(apps, schema_editor):
    Student = apps.get_model('students', 'Student')
    StudentEnrollment = apps.get_model('students', 'StudentEnrollment')

    for s in Student.objects.all().order_by('id'):
        enr = StudentEnrollment.objects.filter(student=s).select_related('session', 'class_level', 'section').first()
        year = 2026
        if enr and enr.session and getattr(enr.session, 'start_date', None):
            year = enr.session.start_date.year
        elif enr and enr.session and getattr(enr.session, 'name', None):
            m = re.search(r'\d{4}', str(enr.session.name))
            year = int(m.group(0)) if m else 2026

        cl_name = ''
        if enr and getattr(enr, 'class_level', None) and getattr(enr.class_level, 'name', None):
            cl_name = enr.class_level.name

        m_grade = re.search(r'\d+', cl_name)
        grade = m_grade.group(0) if m_grade else '8'

        roll = enr.roll_number if enr and enr.roll_number else s.id
        prefix = f"{year}{grade}"
        new_adm = f"{prefix}{roll:03d}"

        # In case new_adm is already taken by another student
        counter = roll
        while Student.objects.filter(admission_number=new_adm).exclude(id=s.id).exists():
            counter += 1
            new_adm = f"{prefix}{counter:03d}"

        s.admission_number = new_adm
        s.save(update_fields=['admission_number'])


def reverse_func(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('students', '0002_alter_student_date_of_birth'),
    ]

    operations = [
        migrations.RunPython(update_admission_numbers, reverse_code=reverse_func),
    ]
