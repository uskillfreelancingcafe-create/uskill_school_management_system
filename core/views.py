from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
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

    sessions = AcademicSession.objects.prefetch_related('terms').order_by('-start_date')

    context = {
        'school_form': school_form,
        'session_form': session_form,
        'term_form': term_form,
        'sessions': sessions,
        'setting': setting,
    }
    return render(request, 'core/school_settings.html', context)
