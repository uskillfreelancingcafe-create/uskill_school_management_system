from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from students.models import Student
from staff.models import StaffProfile
from academics.models import ClassLevel
from finance.models import FeeInvoice, Income, Expense
from accounts.decorators import admin_required
from .models import SchoolSetting, AcademicSession, AcademicTerm
from .forms import SchoolSettingForm, AcademicSessionForm, AcademicTermForm

@login_required
def dashboard(request):
    if getattr(request.user, 'is_student', False) or getattr(request.user, 'is_parent', False):
        return redirect('student_portal')

    # Core Counts
    total_students = Student.objects.filter(is_active=True).count()
    total_staff = StaffProfile.objects.filter(is_active=True).count()
    total_classes = ClassLevel.objects.count()

    # Financial Aggregations
    total_invoiced = FeeInvoice.objects.aggregate(Sum('total_amount'))['total_amount__sum'] or 0
    total_income = Income.objects.aggregate(Sum('amount'))['amount__sum'] or 0
    total_expenses = Expense.objects.aggregate(Sum('amount'))['amount__sum'] or 0

    recent_students = Student.objects.order_by('-id')[:5]

    context = {
        'total_students': total_students,
        'total_staff': total_staff,
        'total_classes': total_classes,
        'total_invoiced': total_invoiced,
        'total_income': total_income,
        'total_expenses': total_expenses,
        'recent_students': recent_students,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
@admin_required
def school_settings(request):
    setting = SchoolSetting.objects.first()
    if not setting:
        setting = SchoolSetting.objects.create(
            school_name="EduManage International School",
            school_motto="Excellence in Education & Leadership",
            email="info@edumanage.edu",
            phone="+1 (555) 019-2834",
            address="100 Academic Way, Education City",
        )

    school_form = SchoolSettingForm(instance=setting)
    session_form = AcademicSessionForm()
    term_form = AcademicTermForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_school':
            school_form = SchoolSettingForm(request.POST, request.FILES, instance=setting)
            if school_form.is_valid():
                school_form.save()
                messages.success(request, "Institutional branding and profile details saved successfully!")
                return redirect('school_settings')
        elif action == 'add_session':
            session_form = AcademicSessionForm(request.POST)
            if session_form.is_valid():
                ses = session_form.save()
                messages.success(request, f"Academic session '{ses.name}' registered!")
                return redirect('school_settings')
        elif action == 'add_term':
            term_form = AcademicTermForm(request.POST)
            if term_form.is_valid():
                term = term_form.save()
                messages.success(request, f"Term '{term.name}' added to {term.session.name}!")
                return redirect('school_settings')
        elif action == 'set_active_session':
            session_id = request.POST.get('session_id')
            ses = get_object_or_404(AcademicSession, id=session_id)
            ses.is_current = True
            ses.save()
            messages.success(request, f"Active academic session switched to '{ses.name}'!")
            return redirect('school_settings')
        elif action == 'reset_school':
            confirm_text = request.POST.get('confirm_text', '').strip()
            if confirm_text != 'RESET':
                messages.error(request, "Confirmation keyword did not match RESET. School reset was aborted.")
                return redirect('school_settings')

            new_school_name = request.POST.get('new_school_name', '').strip() or "New Model School"
            clear_staff = request.POST.get('clear_staff') == '1'

            with transaction.atomic():
                from examinations.models import StudentMark, ExamSubject, Exam, GradeScale
                from attendance.models import StudentAttendance, StaffAttendance
                from finance.models import FeePayment, FeeInvoice, FeeStructure, Income, Expense, SalaryPayment
                from academics.models import TimetableEntry, ClassSubject, ClassPeriod, Section, ClassLevel, Subject
                from students.models import StudentEnrollment, Student
                from django.contrib.auth import get_user_model

                User = get_user_model()

                # 1. Clear examination marks and exam configs
                StudentMark.objects.all().delete()
                ExamSubject.objects.all().delete()
                Exam.objects.all().delete()

                # 2. Clear attendance registers
                StudentAttendance.objects.all().delete()
                StaffAttendance.objects.all().delete()

                # 3. Clear finance and fee records
                FeePayment.objects.all().delete()
                FeeInvoice.objects.all().delete()
                FeeStructure.objects.all().delete()
                Income.objects.all().delete()
                Expense.objects.all().delete()
                SalaryPayment.objects.all().delete()

                # 4. Clear timetables
                TimetableEntry.objects.all().delete()
                ClassSubject.objects.all().delete()

                # 5. Clear student enrollments and students
                StudentEnrollment.objects.all().delete()
                Student.objects.all().delete()

                # 6. Delete student & parent auth accounts, preserve admin
                User.objects.filter(role__in=[User.Role.STUDENT, User.Role.PARENT]).delete()

                # 7. Optional staff directory cleanup
                if clear_staff:
                    from staff.models import StaffProfile
                    StaffProfile.objects.all().delete()
                    User.objects.filter(role__in=[User.Role.TEACHER, User.Role.ACCOUNTANT]).exclude(id=request.user.id).delete()

                # 8. Reset institutional branding
                setting.school_name = new_school_name
                setting.school_motto = "Excellence in Education & Leadership"
                setting.email = request.POST.get('new_email', '').strip() or "info@school.edu"
                setting.phone = request.POST.get('new_phone', '').strip() or ""
                setting.address = request.POST.get('new_address', '').strip() or ""
                if setting.logo:
                    setting.logo = None
                setting.save()

                # 9. Ensure standard grade scales
                GradeScale.objects.all().delete()
                GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00, remark='Outstanding')
                GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00, remark='Very Good')
                GradeScale.objects.create(grade_name='A-', min_score=60.00, max_score=69.99, grade_point=3.50, remark='Good')
                GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=59.99, grade_point=3.00, remark='Satisfactory')
                GradeScale.objects.create(grade_name='C', min_score=40.00, max_score=49.99, grade_point=2.00, remark='Pass')
                GradeScale.objects.create(grade_name='D', min_score=33.00, max_score=39.99, grade_point=1.00, remark='Pass')
                GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=32.99, grade_point=0.00, remark='Fail')

                # 10. Re-seed the 21 standard NCTB curriculum subjects & classes
                from django.core.management import call_command
                try:
                    call_command('seed_nctb_subjects')
                except Exception:
                    pass

            messages.success(
                request,
                f"School reset complete! Welcome to '{new_school_name}'. System is initialized with standard classes (6-10) and curriculum subjects."
            )
            return redirect('school_settings')

    sessions = AcademicSession.objects.prefetch_related('terms').order_by('-start_date')

    context = {
        'school_form': school_form,
        'session_form': session_form,
        'term_form': term_form,
        'sessions': sessions,
        'setting': setting,
    }
    return render(request, 'core/school_settings.html', context)
