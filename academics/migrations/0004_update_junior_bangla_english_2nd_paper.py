from decimal import Decimal
from django.db import migrations

def update_junior_subjects(apps, schema_editor):
    ClassLevel = apps.get_model('academics', 'ClassLevel')
    Subject = apps.get_model('academics', 'Subject')

    junior_classes = list(ClassLevel.objects.filter(numeric_order__in=[6, 7, 8]))
    senior_classes = list(ClassLevel.objects.filter(numeric_order__in=[9, 10]))

    # 1. Update senior subjects BAN102 and ENG102 to be offered only to Grades 9 & 10
    ban_sr = Subject.objects.filter(code='BAN102').first()
    if ban_sr:
        ban_sr.classes.set(senior_classes)

    eng_sr = Subject.objects.filter(code='ENG102').first()
    if eng_sr:
        eng_sr.classes.set(senior_classes)

    # 2. Create or update junior Bangla 2nd Paper (50 marks: CQ 35 + MCQ 15)
    ban_jr, _ = Subject.objects.update_or_create(
        code='BAN102J',
        defaults={
            'name': 'BANGLA 2ND PAPER',
            'has_cq': True,
            'cq_full_marks': Decimal('35.00'),
            'cq_pass_marks': Decimal('11.55'),
            'has_mcq': True,
            'mcq_full_marks': Decimal('15.00'),
            'mcq_pass_marks': Decimal('4.95'),
            'has_practical': False,
            'practical_full_marks': Decimal('0.00'),
            'practical_pass_marks': Decimal('0.00'),
            'full_marks': Decimal('50.00'),
            'pass_marks': Decimal('16.50'),
            'group': 'General',
            'is_optional': False,
        }
    )
    ban_jr.classes.set(junior_classes)

    # 3. Create or update junior English 2nd Paper (50 marks: WRITTEN 50)
    eng_jr, _ = Subject.objects.update_or_create(
        code='ENG102J',
        defaults={
            'name': 'ENGLISH 2ND PAPER',
            'has_cq': True,
            'cq_full_marks': Decimal('50.00'),
            'cq_pass_marks': Decimal('16.50'),
            'has_mcq': False,
            'mcq_full_marks': Decimal('0.00'),
            'mcq_pass_marks': Decimal('0.00'),
            'has_practical': False,
            'practical_full_marks': Decimal('0.00'),
            'practical_pass_marks': Decimal('0.00'),
            'full_marks': Decimal('50.00'),
            'pass_marks': Decimal('16.50'),
            'group': 'General',
            'is_optional': False,
        }
    )
    eng_jr.classes.set(junior_classes)

    # 4. Migrate any existing ExamSubject records for junior classes
    try:
        ExamSubject = apps.get_model('examinations', 'ExamSubject')
        ExamSubject.objects.filter(
            subject__code='BAN102',
            class_level__numeric_order__in=[6, 7, 8]
        ).update(
            subject=ban_jr,
            has_cq=ban_jr.has_cq,
            cq_full_marks=ban_jr.cq_full_marks,
            cq_pass_marks=ban_jr.cq_pass_marks,
            has_mcq=ban_jr.has_mcq,
            mcq_full_marks=ban_jr.mcq_full_marks,
            mcq_pass_marks=ban_jr.mcq_pass_marks,
            has_practical=ban_jr.has_practical,
            practical_full_marks=ban_jr.practical_full_marks,
            practical_pass_marks=ban_jr.practical_pass_marks,
            full_marks=ban_jr.full_marks,
            pass_marks=ban_jr.pass_marks,
        )

        ExamSubject.objects.filter(
            subject__code='ENG102',
            class_level__numeric_order__in=[6, 7, 8]
        ).update(
            subject=eng_jr,
            has_cq=eng_jr.has_cq,
            cq_full_marks=eng_jr.cq_full_marks,
            cq_pass_marks=eng_jr.cq_pass_marks,
            has_mcq=eng_jr.has_mcq,
            mcq_full_marks=eng_jr.mcq_full_marks,
            mcq_pass_marks=eng_jr.mcq_pass_marks,
            has_practical=eng_jr.has_practical,
            practical_full_marks=eng_jr.practical_full_marks,
            practical_pass_marks=eng_jr.practical_pass_marks,
            full_marks=eng_jr.full_marks,
            pass_marks=eng_jr.pass_marks,
        )
    except Exception:
        pass


def reverse_func(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0003_subject_classes_subject_cq_full_marks_and_more'),
    ]

    operations = [
        migrations.RunPython(update_junior_subjects, reverse_func),
    ]
