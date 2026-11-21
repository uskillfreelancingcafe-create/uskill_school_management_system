from decimal import Decimal
from django.db import migrations

def update_junior_bangla_2nd_paper(apps, schema_editor):
    Subject = apps.get_model('academics', 'Subject')
    
    # Update Subject BAN102J to 35 CQ + 15 MCQ = 50
    Subject.objects.filter(code='BAN102J').update(
        has_cq=True,
        cq_full_marks=Decimal('35.00'),
        cq_pass_marks=Decimal('11.55'),
        has_mcq=True,
        mcq_full_marks=Decimal('15.00'),
        mcq_pass_marks=Decimal('4.95'),
        has_practical=False,
        practical_full_marks=Decimal('0.00'),
        practical_pass_marks=Decimal('0.00'),
        full_marks=Decimal('50.00'),
        pass_marks=Decimal('16.50'),
    )

    # Synchronize ExamSubject records
    try:
        ExamSubject = apps.get_model('examinations', 'ExamSubject')
        ExamSubject.objects.filter(
            subject__code='BAN102J',
            class_level__numeric_order__in=[6, 7, 8]
        ).update(
            has_cq=True,
            cq_full_marks=Decimal('35.00'),
            cq_pass_marks=Decimal('11.55'),
            has_mcq=True,
            mcq_full_marks=Decimal('15.00'),
            mcq_pass_marks=Decimal('4.95'),
            has_practical=False,
            practical_full_marks=Decimal('0.00'),
            practical_pass_marks=Decimal('0.00'),
            full_marks=Decimal('50.00'),
            pass_marks=Decimal('16.50'),
        )
    except Exception:
        pass


def reverse_junior_bangla_2nd_paper(apps, schema_editor):
    Subject = apps.get_model('academics', 'Subject')
    Subject.objects.filter(code='BAN102J').update(
        cq_full_marks=Decimal('30.00'),
        cq_pass_marks=Decimal('10.00'),
        mcq_full_marks=Decimal('20.00'),
        mcq_pass_marks=Decimal('7.00'),
        full_marks=Decimal('50.00'),
        pass_marks=Decimal('16.50'),
    )


class Migration(migrations.Migration):

    dependencies = [
        ('academics', '0004_update_junior_bangla_english_2nd_paper'),
    ]

    operations = [
        migrations.RunPython(update_junior_bangla_2nd_paper, reverse_junior_bangla_2nd_paper),
    ]
