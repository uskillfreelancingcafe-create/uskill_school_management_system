from django.db import migrations

def populate_default_school(apps, schema_editor):
    School = apps.get_model('core', 'School')
    SchoolSetting = apps.get_model('core', 'SchoolSetting')
    AcademicSession = apps.get_model('core', 'AcademicSession')
    Notice = apps.get_model('core', 'Notice')
    User = apps.get_model('accounts', 'User')
    ClassLevel = apps.get_model('academics', 'ClassLevel')
    Subject = apps.get_model('academics', 'Subject')
    ClassPeriod = apps.get_model('academics', 'ClassPeriod')
    Student = apps.get_model('students', 'Student')
    StaffProfile = apps.get_model('staff', 'StaffProfile')
    Department = apps.get_model('staff', 'Department')
    Designation = apps.get_model('staff', 'Designation')
    Exam = apps.get_model('examinations', 'Exam')
    GradeScale = apps.get_model('examinations', 'GradeScale')
    FeeCategory = apps.get_model('finance', 'FeeCategory')
    FeeInvoice = apps.get_model('finance', 'FeeInvoice')
    FeePayment = apps.get_model('finance', 'FeePayment')
    IncomeCategory = apps.get_model('finance', 'IncomeCategory')
    ExpenseCategory = apps.get_model('finance', 'ExpenseCategory')
    Income = apps.get_model('finance', 'Income')
    Expense = apps.get_model('finance', 'Expense')
    StudentAttendance = apps.get_model('attendance', 'StudentAttendance')
    StaffAttendance = apps.get_model('attendance', 'StaffAttendance')

    # Find existing setting or create default
    setting = SchoolSetting.objects.first()
    name = setting.school_name if setting and setting.school_name else "Matkhola ML High School"
    motto = setting.school_motto if setting else "Excellence in Education"
    address = setting.address if setting else "Dhanmondi, Dhaka"
    phone = setting.phone if setting else "+880 1711-234567"
    email = setting.email if setting else "info@school.edu"

    # Create default school
    default_school, created = School.objects.get_or_create(
        slug="default",
        defaults={
            'name': name,
            'motto': motto,
            'address': address,
            'phone': phone,
            'email': email,
            'is_active': True,
        }
    )

    if setting and not setting.school_id:
        setting.school = default_school
        setting.save()

    # Link all existing unassigned records to default_school
    AcademicSession.objects.filter(school__isnull=True).update(school=default_school)
    Notice.objects.filter(school__isnull=True).update(school=default_school)
    User.objects.filter(school__isnull=True).update(school=default_school)
    ClassLevel.objects.filter(school__isnull=True).update(school=default_school)
    Subject.objects.filter(school__isnull=True).update(school=default_school)
    ClassPeriod.objects.filter(school__isnull=True).update(school=default_school)
    Student.objects.filter(school__isnull=True).update(school=default_school)
    StaffProfile.objects.filter(school__isnull=True).update(school=default_school)
    Department.objects.filter(school__isnull=True).update(school=default_school)
    Designation.objects.filter(school__isnull=True).update(school=default_school)
    Exam.objects.filter(school__isnull=True).update(school=default_school)
    GradeScale.objects.filter(school__isnull=True).update(school=default_school)
    FeeCategory.objects.filter(school__isnull=True).update(school=default_school)
    FeeInvoice.objects.filter(school__isnull=True).update(school=default_school)
    FeePayment.objects.filter(school__isnull=True).update(school=default_school)
    IncomeCategory.objects.filter(school__isnull=True).update(school=default_school)
    ExpenseCategory.objects.filter(school__isnull=True).update(school=default_school)
    Income.objects.filter(school__isnull=True).update(school=default_school)
    Expense.objects.filter(school__isnull=True).update(school=default_school)
    StudentAttendance.objects.filter(school__isnull=True).update(school=default_school)
    StaffAttendance.objects.filter(school__isnull=True).update(school=default_school)


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0003_school_alter_academicsession_options_and_more'),
        ('academics', '0006_classlevel_school_classperiod_school_subject_school_and_more'),
        ('accounts', '0002_user_school'),
        ('attendance', '0002_staffattendance_school_studentattendance_school'),
        ('examinations', '0004_exam_school_gradescale_school'),
        ('students', '0007_student_school_alter_student_admission_number_and_more'),
        ('finance', '0006_expense_school_expensecategory_school_and_more'),
        ('staff', '0002_department_school_designation_school_and_more'),
    ]

    operations = [
        migrations.RunPython(populate_default_school, reverse_code=migrations.RunPython.noop),
    ]
