from datetime import date
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from django.contrib.auth import login
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum, Count, Q, Prefetch
from django.utils import timezone
from accounts.models import User
from students.models import Student, StudentEnrollment
from staff.models import StaffProfile, Department, Designation
from academics.models import ClassLevel, Section, Subject
from finance.models import FeeInvoice, FeePayment, Income, Expense
from examinations.models import Exam
from accounts.decorators import admin_required, teacher_required
from accounts.utils import generate_random_password
from django.core.paginator import Paginator
from .models import School, SchoolSetting, AcademicSession, AcademicTerm, Notice, PlatformSetting, get_tenant_school_filter
from .middleware import set_current_school
from .forms import (
    SchoolSettingForm, AcademicSessionForm, AcademicTermForm, NoticeForm,
    SchoolRegistrationForm, SchoolTenantEditForm, PlatformSettingForm
)
from .school_provisioning import provision_new_school


def public_home(request, slug=None):
    """
    Public Institutional / Platform Landing Router:
    - Root / platform paths without school scope display the SaaS Website Service Public Page (uSkill Platform Landing).
    - School-scoped paths (/s/<slug>/ or subdomains) display the specific school tenant's official public website.
    """
    if slug:
        matched_school = School.objects.filter(slug__iexact=slug, is_active=True).first()
        if matched_school:
            request.school = matched_school
            set_current_school(matched_school)

    school_tenant = getattr(request, 'school', None)
    if not slug and not getattr(request, '_has_subdomain_scope', False):
        school_tenant = None

    if not school_tenant:
        # =========================================================================
        # 1. WEBSITE SERVICE PUBLIC PAGE (uSkill Platform Master Landing Page)
        # =========================================================================
        active_schools = School.objects.filter(is_active=True).order_by('name')
        total_schools = School.objects.count()
        active_schools_count = active_schools.count()
        plat_cfg = PlatformSetting.get_solo()

        context = {
            'platform_setting': plat_cfg,
            'platform_brand_name': plat_cfg.brand_name,
            'platform_short_name': plat_cfg.short_name,
            'platform_motto': plat_cfg.motto,
            'contact_heading': plat_cfg.contact_heading,
            'contact_message': plat_cfg.contact_message,
            'support_email': plat_cfg.support_email,
            'support_phone': plat_cfg.support_phone,
            'platform_footer_description': plat_cfg.footer_description,
            'active_schools': active_schools,
            'total_schools': total_schools,
            'active_schools_count': active_schools_count,
        }
        return render(request, 'core/platform_landing.html', context)

    # =========================================================================
    # 2. INDIVIDUAL SCHOOL PUBLIC PAGE (Specific Tenant Institutional Website)
    # =========================================================================
    setting = SchoolSetting.objects.filter(school=school_tenant).first()
    if not setting and hasattr(school_tenant, 'setting'):
        setting = school_tenant.setting
    if not setting:
        setting = SchoolSetting(
            school_name=school_tenant.name,
            school_motto=school_tenant.motto or "Inspiring Excellence, Fostering Innovation",
            email=school_tenant.email or "info@school.edu",
            phone=school_tenant.phone or "+1 (555) 019-2834",
            address=school_tenant.address or "Campus Address",
        )

    current_session = AcademicSession.objects.filter(school=school_tenant, is_current=True).first()
    if not current_session:
        current_session = AcademicSession.objects.filter(get_tenant_school_filter(school_tenant), is_current=True).first()

    # Core Public Statistics (strictly scoped to this school tenant)
    total_students = Student.objects.filter(get_tenant_school_filter(school_tenant), is_active=True).count()
    total_teachers = StaffProfile.objects.filter(get_tenant_school_filter(school_tenant), is_active=True, user__role='TEACHER').count()
    if total_teachers == 0:
        total_teachers = StaffProfile.objects.filter(get_tenant_school_filter(school_tenant), is_active=True).count()
    total_classes = ClassLevel.objects.filter(get_tenant_school_filter(school_tenant)).count()
    total_subjects = Subject.objects.filter(get_tenant_school_filter(school_tenant)).count()

    # Classes & Curriculum
    classes_list = ClassLevel.objects.filter(get_tenant_school_filter(school_tenant)).order_by('numeric_order').prefetch_related('offered_subjects')

    # Principal Profile
    principal = StaffProfile.objects.filter(
        get_tenant_school_filter(school_tenant),
        designation__title__icontains='Principal',
        is_active=True
    ).select_related('user', 'designation', 'department').first()
    if not principal:
        principal = StaffProfile.objects.filter(
            get_tenant_school_filter(school_tenant),
            Q(designation__title__icontains='Head') | Q(user__role=User.Role.ADMIN),
            is_active=True
        ).select_related('user', 'designation', 'department').first()
    if not principal:
        principal = StaffProfile.objects.filter(get_tenant_school_filter(school_tenant), is_active=True).select_related('user', 'designation', 'department').first()

    # Faculty Highlights (Educators)
    faculty_highlights = StaffProfile.objects.filter(
        get_tenant_school_filter(school_tenant),
        is_active=True,
        user__role='TEACHER'
    ).select_related('user', 'designation', 'department')[:8]

    # Department List
    departments = Department.objects.filter(get_tenant_school_filter(school_tenant)).annotate(staff_count=Count('staffprofile')).filter(staff_count__gt=0)

    # Notices
    notices = Notice.objects.filter(get_tenant_school_filter(school_tenant), is_active=True).order_by('-is_pinned', '-published_date')[:6]

    # Published Exams
    recent_exams = Exam.objects.filter(get_tenant_school_filter(school_tenant), is_published=True).order_by('-start_date')[:3]

    context = {
        'school': setting,
        'school_tenant': school_tenant,
        'session': current_session,
        'total_students': total_students,
        'total_teachers': total_teachers,
        'total_classes': total_classes,
        'total_subjects': total_subjects,
        'classes_list': classes_list,
        'principal': principal,
        'faculty_highlights': faculty_highlights,
        'departments': departments,
        'notices': notices,
        'recent_exams': recent_exams,
    }
    return render(request, 'core/public_home.html', context)


def dashboard(request, slug=None):
    if not slug and request.GET.get('school'):
        slug = request.GET.get('school')

    if slug:
        matched_school = School.objects.filter(slug__iexact=slug, is_active=True).first()
        if matched_school:
            request.school = matched_school
            set_current_school(matched_school)
            if hasattr(request, 'session'):
                request.session['current_school_slug'] = matched_school.slug
                if request.user.is_authenticated and request.user.is_superuser:
                    request.session['login_role'] = 'school_admin'

    if request.user.is_authenticated:
        if getattr(request.user, 'is_student', False) or getattr(request.user, 'is_parent', False):
            return redirect('student_portal')

        if getattr(request.user, 'is_teacher', False) and not request.user.is_school_admin:
            return teacher_dashboard(request, slug=slug)

        # SuperAdmin / Platform Owner lands on their Platform Dashboard to manage schools
        # ONLY when in Website Admin mode (request.session.get('login_role') != 'school_admin')
        if request.user.is_superuser and request.session.get('login_role') != 'school_admin' and not getattr(request.user, 'school_id', None) and not request.GET.get('school_view'):
            return redirect('platform_dashboard')

    today = timezone.localdate() if hasattr(timezone, 'localdate') else timezone.now().date()
    this_year = today.year
    this_month = today.month

    session = getattr(request, 'session', None)
    login_role = session.get('login_role', '') if session else ''
    is_authenticated = bool(request.user and request.user.is_authenticated)
    is_website_admin = bool(
        login_role == 'website_admin' or
        (is_authenticated and request.user.is_superuser and not getattr(request.user, 'school_id', None) and login_role != 'school_admin')
    )
    is_public_view = bool(
        not is_authenticated or
        is_website_admin or
        getattr(request, 'GET', {}).get('public') == '1'
    )

    if is_public_view:
        active_schools = School.objects.filter(is_active=True).order_by('name')[:6]
        total_schools = School.objects.count()
        active_schools_count = School.objects.filter(status=School.Status.APPROVED, is_active=True).count()
        context = {
            'is_public_view': True,
            'platform_brand_name': "uSkill School Management System",
            'platform_short_name': "uSkill",
            'total_schools': total_schools,
            'active_schools_count': active_schools_count,
            'active_schools': active_schools,
            'today': today,
        }
        return render(request, 'core/dashboard.html', context)

    school = getattr(request, 'school', None)
    if not school and request.user.is_authenticated and getattr(request.user, 'school', None):
        school = request.user.school

    current_session = None
    if school:
        current_session = AcademicSession.objects.filter(school=school, is_current=True).first()
    if not current_session:
        current_session = AcademicSession.objects.filter(is_current=True).first()

    # Core Counts (Strictly scoped to active school tenant)
    students_qs = Student.objects.filter(get_tenant_school_filter(school))
    total_students = students_qs.filter(is_active=True).count()
    male_students = students_qs.filter(is_active=True, gender='M').count()
    female_students = students_qs.filter(is_active=True, gender='F').count()
    other_students = students_qs.filter(is_active=True, gender='O').count()
    male_pct = round((male_students / total_students * 100), 1) if total_students > 0 else 0
    female_pct = round((female_students / total_students * 100), 1) if total_students > 0 else 0
    other_pct = round((other_students / total_students * 100), 1) if total_students > 0 else 0

    staff_qs = StaffProfile.objects.filter(get_tenant_school_filter(school))
    total_staff = staff_qs.filter(is_active=True).count()
    male_staff = staff_qs.filter(is_active=True, gender='M').count()
    female_staff = staff_qs.filter(is_active=True, gender='F').count()
    departments_qs = Department.objects.filter(get_tenant_school_filter(school))
    departments_count = departments_qs.count()
    total_salary_commitment = staff_qs.filter(is_active=True).aggregate(Sum('basic_salary'))['basic_salary__sum'] or Decimal('0.00')
    departments_list = list(departments_qs.annotate(staff_count=Count('staffprofile')).order_by('-staff_count'))
    recent_staff = list(staff_qs.filter(is_active=True).select_related('user', 'department', 'designation').order_by('-id')[:5])
    classes_qs = ClassLevel.objects.filter(get_tenant_school_filter(school))
    total_classes = classes_qs.count()

    # 1. Total Fees Collected: this year, this month, all time (scoped to school)
    invoices_base = FeeInvoice.objects.filter(get_tenant_school_filter(school))
    payments_base = FeePayment.objects.filter(get_tenant_school_filter(school))
    fees_collected_all_time = payments_base.aggregate(Sum('amount_paid'))['amount_paid__sum'] or Decimal('0.00')
    fees_collected_this_month = payments_base.filter(
        payment_date__year=this_year,
        payment_date__month=this_month
    ).aggregate(Sum('amount_paid'))['amount_paid__sum'] or Decimal('0.00')

    # Payments made this calendar year OR for current session
    fee_year_q = Q(payment_date__year=this_year)
    if current_session:
        fee_year_q |= Q(invoice__session=current_session)
    fees_collected_this_year = payments_base.filter(fee_year_q).distinct().aggregate(Sum('amount_paid'))['amount_paid__sum'] or Decimal('0.00')

    # 2. Total Invoiced & Total Due this year & all time
    inv_year_q = Q(created_at__year=this_year) | Q(due_date__year=this_year)
    if current_session:
        inv_year_q |= Q(session=current_session)
    invoices_this_year_qs = invoices_base.filter(inv_year_q).distinct()

    total_invoiced_this_year = invoices_this_year_qs.aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0.00')
    paid_on_invoices_this_year = FeePayment.objects.filter(invoice__in=invoices_this_year_qs).aggregate(Sum('amount_paid'))['amount_paid__sum'] or Decimal('0.00')
    total_due_this_year = max(Decimal('0.00'), total_invoiced_this_year - paid_on_invoices_this_year)

    total_invoiced_all_time = invoices_base.aggregate(Sum('total_amount'))['total_amount__sum'] or Decimal('0.00')
    total_due_all_time = max(Decimal('0.00'), total_invoiced_all_time - fees_collected_all_time)

    # 3. Expenses: this year, this month, all time
    expenses_base = Expense.objects.filter(get_tenant_school_filter(school))
    total_expenses_all_time = expenses_base.aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')
    total_expenses_this_year = expenses_base.filter(date__year=this_year).aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')
    total_expenses_this_month = expenses_base.filter(date__year=this_year, date__month=this_month).aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')

    # 4. Income: Miscellaneous Income + Fees Collected
    incomes_base = Income.objects.filter(get_tenant_school_filter(school))
    misc_income_all_time = incomes_base.aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')
    misc_income_this_year = incomes_base.filter(date__year=this_year).aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')
    misc_income_this_month = incomes_base.filter(date__year=this_year, date__month=this_month).aggregate(Sum('amount'))['amount__sum'] or Decimal('0.00')

    total_income_this_month = fees_collected_this_month + misc_income_this_month
    total_income_this_year = fees_collected_this_year + misc_income_this_year
    total_income_all_time = fees_collected_all_time + misc_income_all_time

    # Net balance / cashflow
    net_balance_this_year = total_income_this_year - total_expenses_this_year
    net_balance_this_month = total_income_this_month - total_expenses_this_month
    net_balance_all_time = total_income_all_time - total_expenses_all_time

    # 5. Classwise Students and Grade 9 & 10 Groups Breakdown
    enrollment_qs = StudentEnrollment.objects.filter(student__is_active=True).filter(get_tenant_school_filter(school, prefix='student__'))
    if current_session and enrollment_qs.filter(session=current_session).exists():
        enrollment_qs = enrollment_qs.filter(session=current_session)
    enrollment_qs = enrollment_qs.select_related('student', 'class_level', 'section')

    # Group enrollments by class
    enrollments_by_class = {}
    for enr in enrollment_qs:
        enrollments_by_class.setdefault(enr.class_level_id, []).append(enr)

    all_classes = classes_qs.prefetch_related('sections').order_by('numeric_order')
    classwise_students = []

    # Aggregators for Grades 9 and 10 high school summaries
    def _create_group_summary(label):
        return {
            'label': label,
            'total': 0,
            'male': 0,
            'female': 0,
            'science': {'name': 'Science', 'total': 0, 'male': 0, 'female': 0},
            'humanities': {'name': 'Humanities', 'total': 0, 'male': 0, 'female': 0},
            'business': {'name': 'Business Studies', 'total': 0, 'male': 0, 'female': 0},
            'unassigned': {'name': 'General / Unassigned', 'total': 0, 'male': 0, 'female': 0},
        }

    grade_9_summary = _create_group_summary('Grade 9')
    grade_10_summary = _create_group_summary('Grade 10')
    grade_9_10_summary = _create_group_summary('Grades 9 & 10')

    def _resolve_student_group(enr):
        if enr.group:
            grp = enr.group.strip()
            if grp.lower() == 'science':
                return 'Science'
            elif grp.lower() in ('humanities', 'arts'):
                return 'Humanities'
            elif grp.lower() in ('business studies', 'business', 'commerce'):
                return 'Business Studies'
            return grp
        if enr.section and enr.section.name:
            sec_lower = enr.section.name.lower()
            if 'science' in sec_lower:
                return 'Science'
            elif 'humanities' in sec_lower or 'arts' in sec_lower:
                return 'Humanities'
            elif 'business' in sec_lower or 'commerce' in sec_lower:
                return 'Business Studies'
        return 'Unassigned'

    for cl in all_classes:
        cl_enrs = enrollments_by_class.get(cl.id, [])
        total_enrolled = len(cl_enrs)
        m_count = sum(1 for e in cl_enrs if e.student.gender == 'M')
        f_count = sum(1 for e in cl_enrs if e.student.gender == 'F')

        # Section-wise count
        sec_counts = {}
        for sec in cl.sections.all():
            sec_counts[sec.id] = {
                'name': sec.name,
                'count': 0,
                'male': 0,
                'female': 0,
            }
        for e in cl_enrs:
            if e.section_id in sec_counts:
                sec_counts[e.section_id]['count'] += 1
                if e.student.gender == 'M':
                    sec_counts[e.section_id]['male'] += 1
                elif e.student.gender == 'F':
                    sec_counts[e.section_id]['female'] += 1

        is_grade_9_or_10 = cl.has_groups or cl.numeric_order in [9, 10]

        groups_data = None
        if is_grade_9_or_10:
            groups_map = {
                'Science': {'name': 'Science', 'total': 0, 'male': 0, 'female': 0, 'badge_class': 'bg-primary'},
                'Humanities': {'name': 'Humanities', 'total': 0, 'male': 0, 'female': 0, 'badge_class': 'bg-warning text-dark'},
                'Business Studies': {'name': 'Business Studies', 'total': 0, 'male': 0, 'female': 0, 'badge_class': 'bg-success'},
                'Unassigned': {'name': 'General / Unassigned', 'total': 0, 'male': 0, 'female': 0, 'badge_class': 'bg-secondary'},
            }

            for e in cl_enrs:
                grp_key = _resolve_student_group(e)
                if grp_key not in groups_map:
                    grp_key = 'Unassigned'
                groups_map[grp_key]['total'] += 1
                if e.student.gender == 'M':
                    groups_map[grp_key]['male'] += 1
                elif e.student.gender == 'F':
                    groups_map[grp_key]['female'] += 1

            groups_data = list(groups_map.values())

            # Update specific Grade 9 summary
            if cl.numeric_order == 9:
                grade_9_summary['total'] += total_enrolled
                grade_9_summary['male'] += m_count
                grade_9_summary['female'] += f_count
                for k_code, k_map in [
                    ('science', 'Science'),
                    ('humanities', 'Humanities'),
                    ('business', 'Business Studies'),
                    ('unassigned', 'Unassigned'),
                ]:
                    grade_9_summary[k_code]['total'] += groups_map[k_map]['total']
                    grade_9_summary[k_code]['male'] += groups_map[k_map]['male']
                    grade_9_summary[k_code]['female'] += groups_map[k_map]['female']

            # Update specific Grade 10 summary
            if cl.numeric_order == 10:
                grade_10_summary['total'] += total_enrolled
                grade_10_summary['male'] += m_count
                grade_10_summary['female'] += f_count
                for k_code, k_map in [
                    ('science', 'Science'),
                    ('humanities', 'Humanities'),
                    ('business', 'Business Studies'),
                    ('unassigned', 'Unassigned'),
                ]:
                    grade_10_summary[k_code]['total'] += groups_map[k_map]['total']
                    grade_10_summary[k_code]['male'] += groups_map[k_map]['male']
                    grade_10_summary[k_code]['female'] += groups_map[k_map]['female']

            # Update combined Grade 9 & 10 summary
            grade_9_10_summary['total'] += total_enrolled
            grade_9_10_summary['male'] += m_count
            grade_9_10_summary['female'] += f_count
            for k_code, k_map in [
                ('science', 'Science'),
                ('humanities', 'Humanities'),
                ('business', 'Business Studies'),
                ('unassigned', 'Unassigned'),
            ]:
                grade_9_10_summary[k_code]['total'] += groups_map[k_map]['total']
                grade_9_10_summary[k_code]['male'] += groups_map[k_map]['male']
                grade_9_10_summary[k_code]['female'] += groups_map[k_map]['female']

        classwise_students.append({
            'class_level': cl,
            'class_name': cl.name,
            'numeric_order': cl.numeric_order,
            'has_groups': is_grade_9_or_10,
            'total_students': total_enrolled,
            'male_count': m_count,
            'female_count': f_count,
            'sections': list(sec_counts.values()),
            'groups': groups_data,
        })

    recent_students = list(students_qs.filter(is_active=True).order_by('-id')[:5])

    context = {
        'total_students': total_students,
        'male_students': male_students,
        'female_students': female_students,
        'other_students': other_students,
        'male_pct': male_pct,
        'female_pct': female_pct,
        'other_pct': other_pct,

        'total_staff': total_staff,
        'male_staff': male_staff,
        'female_staff': female_staff,
        'departments_count': departments_count,
        'departments_list': departments_list,
        'recent_staff': recent_staff,
        'total_salary_commitment': total_salary_commitment,
        'total_classes': total_classes,

        # Fees Collected
        'fees_collected_this_year': fees_collected_this_year,
        'fees_collected_this_month': fees_collected_this_month,
        'fees_collected_all_time': fees_collected_all_time,

        # Invoiced & Due
        'total_invoiced_this_year': total_invoiced_this_year,
        'total_due_this_year': total_due_this_year,
        'total_invoiced_all_time': total_invoiced_all_time,
        'total_due_all_time': total_due_all_time,
        'total_invoiced': total_invoiced_all_time,

        # Income
        'misc_income_this_month': misc_income_this_month,
        'misc_income_this_year': misc_income_this_year,
        'misc_income_all_time': misc_income_all_time,
        'total_income_this_month': total_income_this_month,
        'total_income_this_year': total_income_this_year,
        'total_income_all_time': total_income_all_time,
        'total_income': total_income_all_time,

        # Expenses
        'total_expenses_this_month': total_expenses_this_month,
        'total_expenses_this_year': total_expenses_this_year,
        'total_expenses_all_time': total_expenses_all_time,
        'total_expenses': total_expenses_all_time,

        # Net Balances
        'net_balance_this_month': net_balance_this_month,
        'net_balance_this_year': net_balance_this_year,
        'net_balance_all_time': net_balance_all_time,

        # Student Breakdowns
        'classwise_students': classwise_students,
        'grade_9_summary': grade_9_summary,
        'grade_10_summary': grade_10_summary,
        'grade_9_10_summary': grade_9_10_summary,
        'current_session': current_session,
        'today': today,
        'recent_students': recent_students,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
@teacher_required
def teacher_dashboard(request, slug=None):
    """
    Dedicated Teacher Dashboard:
    Surfaces the educator's assigned curriculum, today's teaching routine,
    quick 1-click marks entry access, and student attendance tools.
    """
    if slug:
        matched_school = School.objects.filter(slug__iexact=slug, is_active=True).first()
        if matched_school:
            request.school = matched_school
            set_current_school(matched_school)
            if hasattr(request, 'session'):
                request.session['current_school_slug'] = matched_school.slug

    today = timezone.localdate() if hasattr(timezone, 'localdate') else timezone.now().date()
    weekday = today.isoweekday()  # 1=Mon, ..., 7=Sun
    current_session = AcademicSession.objects.filter(is_current=True).first()

    staff_profile = getattr(request.user, 'staff_profile', None)

    # Assigned subjects mapped in ClassSubject
    from academics.models import ClassSubject, TimetableEntry
    assigned_subjects = list(
        ClassSubject.objects.filter(teacher=request.user)
        .select_related('class_level', 'section', 'subject')
        .order_by('class_level__numeric_order', 'subject__name')
    )

    # Today's scheduled teaching periods
    today_schedule = list(
        TimetableEntry.objects.filter(teacher=request.user, day_of_week=weekday)
        .select_related('period', 'class_level', 'section', 'subject')
        .order_by('period__period_number', 'period__start_time')
    )

    weekly_classes_count = TimetableEntry.objects.filter(teacher=request.user).count()

    # Classes taught by this teacher
    class_ids = set([asgn.class_level_id for asgn in assigned_subjects])
    for entry in TimetableEntry.objects.filter(teacher=request.user).values_list('class_level_id', flat=True):
        class_ids.add(entry)

    classes_taught = ClassLevel.objects.filter(id__in=class_ids).order_by('numeric_order')

    # Total students under instruction
    enr_q = StudentEnrollment.objects.filter(class_level__in=classes_taught, student__is_active=True)
    if current_session:
        enr_q = enr_q.filter(session=current_session)
    total_students = enr_q.values('student').distinct().count()

    # Active / recent exams
    from examinations.models import Exam
    exam_qs = Exam.objects.select_related('session')
    if current_session:
        exam_qs = exam_qs.filter(session=current_session)
    active_exams = list(exam_qs.order_by('-start_date')[:6])

    context = {
        'staff_profile': staff_profile,
        'current_session': current_session,
        'today': today,
        'weekday_name': today.strftime('%A'),
        'assigned_subjects': assigned_subjects,
        'today_schedule': today_schedule,
        'weekly_classes_count': weekly_classes_count,
        'classes_taught': classes_taught,
        'total_students': total_students,
        'active_exams': active_exams,
    }
    return render(request, 'core/teacher_dashboard.html', context)


@login_required
@admin_required
def school_settings(request):
    school = getattr(request, 'school', None)
    setting = SchoolSetting.objects.filter(school=school).first() if school else None
    if not setting and school and hasattr(school, 'setting'):
        setting = school.setting
    if not setting:
        setting = SchoolSetting.objects.first()
    if not setting:
        setting = SchoolSetting.objects.create(
            school=school,
            school_name=school.name if school else "uSkill School Management System",
            school_motto=school.motto if school else "Excellence in Education & Leadership",
            email=school.email if school else "support@uskill.com",
            phone=school.phone if school else "+1 (555) 019-2834",
            address=school.address if school else "100 Academic Way, Education City",
        )

    school_form = SchoolSettingForm(instance=setting)
    session_form = AcademicSessionForm()
    term_form = AcademicTermForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_school':
            school_form = SchoolSettingForm(request.POST, request.FILES, instance=setting)
            if school_form.is_valid():
                st = school_form.save(commit=False)
                if school and not st.school_id:
                    st.school = school
                st.save()
                messages.success(request, "Institutional branding and profile details saved successfully!")
                return redirect('school_settings')
        elif action == 'add_session':
            session_form = AcademicSessionForm(request.POST)
            if session_form.is_valid():
                ses = session_form.save(commit=False)
                if school and not ses.school_id:
                    ses.school = school
                ses.save()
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
            ses = get_object_or_404(AcademicSession.objects.filter(get_tenant_school_filter(school)), id=session_id)
            # Unset active session only for this school
            AcademicSession.objects.filter(get_tenant_school_filter(school)).update(is_current=False)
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

                # 1. Clear examination marks and exam configs for this school
                StudentMark.objects.filter(exam_subject__exam__in=Exam.objects.filter(get_tenant_school_filter(school))).delete()
                ExamSubject.objects.filter(exam__in=Exam.objects.filter(get_tenant_school_filter(school))).delete()
                Exam.objects.filter(get_tenant_school_filter(school)).delete()

                # 2. Clear attendance registers
                StudentAttendance.objects.filter(get_tenant_school_filter(school)).delete()
                StaffAttendance.objects.filter(get_tenant_school_filter(school)).delete()

                # 3. Clear finance and fee records
                FeePayment.objects.filter(get_tenant_school_filter(school)).delete()
                FeeInvoice.objects.filter(get_tenant_school_filter(school)).delete()
                FeeStructure.objects.filter(class_level__in=ClassLevel.objects.filter(get_tenant_school_filter(school))).delete()
                Income.objects.filter(get_tenant_school_filter(school)).delete()
                Expense.objects.filter(get_tenant_school_filter(school)).delete()
                SalaryPayment.objects.filter(staff__in=StaffProfile.objects.filter(get_tenant_school_filter(school))).delete()

                # 4. Clear timetables
                TimetableEntry.objects.filter(class_level__in=ClassLevel.objects.filter(get_tenant_school_filter(school))).delete()
                ClassSubject.objects.filter(class_level__in=ClassLevel.objects.filter(get_tenant_school_filter(school))).delete()

                # 5. Clear student enrollments and students
                StudentEnrollment.objects.filter(student__in=Student.objects.filter(get_tenant_school_filter(school))).delete()
                Student.objects.filter(get_tenant_school_filter(school)).delete()

                # 6. Delete student & parent auth accounts, preserve admin
                User.objects.filter(get_tenant_school_filter(school), role__in=[User.Role.STUDENT, User.Role.PARENT]).delete()

                # 7. Optional staff directory cleanup
                if clear_staff:
                    StaffProfile.objects.filter(get_tenant_school_filter(school)).delete()
                    User.objects.filter(get_tenant_school_filter(school), role__in=[User.Role.TEACHER, User.Role.ACCOUNTANT]).exclude(id=request.user.id).delete()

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
                GradeScale.objects.filter(get_tenant_school_filter(school)).delete()
                GradeScale.objects.create(school=school, grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00, remark='Outstanding')
                GradeScale.objects.create(school=school, grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00, remark='Very Good')
                GradeScale.objects.create(school=school, grade_name='A-', min_score=60.00, max_score=69.99, grade_point=3.50, remark='Good')
                GradeScale.objects.create(school=school, grade_name='B', min_score=50.00, max_score=59.99, grade_point=3.00, remark='Satisfactory')
                GradeScale.objects.create(school=school, grade_name='C', min_score=40.00, max_score=49.99, grade_point=2.00, remark='Pass')
                GradeScale.objects.create(school=school, grade_name='D', min_score=33.00, max_score=39.99, grade_point=1.00, remark='Pass')
                GradeScale.objects.create(school=school, grade_name='F', min_score=0.00, max_score=32.99, grade_point=0.00, remark='Fail')

                # 10. Re-seed the 21 standard NCTB curriculum subjects & classes for this school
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

    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).prefetch_related('terms').order_by('-start_date')

    principal = StaffProfile.objects.filter(
        get_tenant_school_filter(school),
        designation__title__icontains='Principal',
        is_active=True
    ).select_related('user', 'designation', 'department').first()
    if not principal:
        principal = StaffProfile.objects.filter(
            get_tenant_school_filter(school),
            Q(designation__title__icontains='Head') | Q(user__role=User.Role.ADMIN),
            is_active=True
        ).select_related('user', 'designation', 'department').first()
    if not principal:
        principal = StaffProfile.objects.filter(get_tenant_school_filter(school), is_active=True).select_related('user', 'designation', 'department').first()

    context = {
        'school_form': school_form,
        'session_form': session_form,
        'term_form': term_form,
        'sessions': sessions,
        'setting': setting,
        'principal': principal,
    }
    return render(request, 'core/school_settings.html', context)


# ================= NOTICE MANAGER VIEWS =================

@login_required
def notice_list(request):
    """
    Modern Notice Manager:
    Lists all school notices with search, category filtering, stats, and action modals.
    """
    school = getattr(request, 'school', None)
    search_query = request.GET.get('q', '').strip()
    category_filter = request.GET.get('category', '').strip()
    status_filter = request.GET.get('status', '').strip()

    base_notices = Notice.objects.filter(get_tenant_school_filter(school))
    notices_qs = base_notices

    # Stat counters
    total_notices = base_notices.count()
    pinned_count = base_notices.filter(is_pinned=True).count()
    active_count = base_notices.filter(is_active=True).count()
    academic_count = base_notices.filter(category=Notice.Category.ACADEMIC).count()
    exam_count = base_notices.filter(category=Notice.Category.EXAMINATION).count()
    event_count = base_notices.filter(category=Notice.Category.EVENT).count()
    admission_count = base_notices.filter(category=Notice.Category.ADMISSION).count()

    # Search
    if search_query:
        notices_qs = notices_qs.filter(
            Q(title__icontains=search_query) | Q(content__icontains=search_query)
        )

    # Category filter
    if category_filter in dict(Notice.Category.choices):
        notices_qs = notices_qs.filter(category=category_filter)

    # Status filter
    if status_filter == 'pinned':
        notices_qs = notices_qs.filter(is_pinned=True)
    elif status_filter == 'active':
        notices_qs = notices_qs.filter(is_active=True)
    elif status_filter == 'inactive':
        notices_qs = notices_qs.filter(is_active=False)

    notices_qs = notices_qs.order_by('-is_pinned', '-published_date', '-id')

    # Pagination
    paginator = Paginator(notices_qs, 15)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    form = NoticeForm()

    context = {
        'notices': page_obj,
        'page_obj': page_obj,
        'search_query': search_query,
        'category_filter': category_filter,
        'status_filter': status_filter,
        'total_notices': total_notices,
        'pinned_count': pinned_count,
        'active_count': active_count,
        'academic_count': academic_count,
        'exam_count': exam_count,
        'event_count': event_count,
        'admission_count': admission_count,
        'category_choices': Notice.Category.choices,
        'form': form,
    }
    return render(request, 'core/notice_list.html', context)


@login_required
@admin_required
def notice_create(request):
    """
    Creates a new school notice.
    """
    if request.method == 'POST':
        form = NoticeForm(request.POST, request.FILES)
        if form.is_valid():
            notice = form.save(commit=False)
            school = getattr(request, 'school', None)
            if school and not notice.school_id:
                notice.school = school
            notice.created_by = request.user
            notice.save()
            messages.success(request, f"Notice '{notice.title}' published successfully!")
        else:
            messages.error(request, "Failed to create notice. Please verify all required fields.")
    return redirect('notice_list')


@login_required
@admin_required
def notice_edit(request, notice_id):
    """
    Updates an existing school notice.
    """
    school = getattr(request, 'school', None)
    notice = get_object_or_404(Notice.objects.filter(get_tenant_school_filter(school)), id=notice_id)
    if request.method == 'POST':
        form = NoticeForm(request.POST, request.FILES, instance=notice)
        if form.is_valid():
            notice = form.save()
            messages.success(request, f"Notice '{notice.title}' updated successfully!")
            return redirect('notice_list')
        else:
            messages.error(request, "Failed to update notice. Please check the entered data.")
    else:
        form = NoticeForm(instance=notice)

    return render(request, 'core/notice_edit.html', {'form': form, 'notice': notice})


@login_required
@admin_required
def notice_delete(request, notice_id):
    """
    Deletes a school notice.
    """
    school = getattr(request, 'school', None)
    notice = get_object_or_404(Notice.objects.filter(get_tenant_school_filter(school)), id=notice_id)
    title = notice.title
    notice.delete()
    messages.success(request, f"Notice '{title}' has been deleted.")
    return redirect('notice_list')
    return redirect('notice_list')


@login_required
@admin_required
def notice_toggle_pin(request, notice_id):
    """
    Quick 1-click toggle for pinning/unpinning a notice to the top.
    """
    notice = get_object_or_404(Notice, id=notice_id)
    notice.is_pinned = not notice.is_pinned
    notice.save()
    status_str = "pinned to top" if notice.is_pinned else "unpinned"
    messages.success(request, f"Notice '{notice.title}' has been {status_str}.")
    return redirect('notice_list')


@login_required
@admin_required
def notice_toggle_status(request, notice_id):
    """
    Quick 1-click toggle for activating/deactivating (publishing/unpublishing) a notice.
    """
    notice = get_object_or_404(Notice, id=notice_id)
    notice.is_active = not notice.is_active
    notice.save()
    status_str = "published" if notice.is_active else "archived / unpublished"
    messages.success(request, f"Notice '{notice.title}' has been {status_str}.")
    return redirect('notice_list')


# ================= MULTI-TENANT SAAS SCHOOL ONBOARDING =================

def school_register(request):
    """
    Self-Service Multi-Tenant Onboarding:
    Public users submit a registration application which enters PENDING status
    awaiting review and approval by the Website Admin.
    Website Admin can directly provision an instantly APPROVED school.
    """
    is_master = bool(request.user.is_authenticated and request.user.is_superuser)

    if request.method == 'POST':
        form = SchoolRegistrationForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                if is_master:
                    school, admin_user = provision_new_school(
                        school_name=data['school_name'],
                        slug=data['slug'],
                        admin_name=data['admin_name'],
                        admin_username=data['admin_username'],
                        admin_email=data['admin_email'],
                        admin_password=data['admin_password'],
                        phone=data.get('phone'),
                        address=data.get('address'),
                        motto=data.get('motto'),
                        status=School.Status.APPROVED,
                        is_active=True,
                    )
                    messages.success(
                        request,
                        f"🎉 School '{school.name}' has been provisioned and approved immediately! "
                        f"Admin Username: '{admin_user.username}' | Password: '{data['admin_password']}'."
                    )
                    return redirect('platform_dashboard')
                else:
                    school, admin_user = provision_new_school(
                        school_name=data['school_name'],
                        slug=data['slug'],
                        admin_name=data['admin_name'],
                        admin_username=data['admin_username'],
                        admin_email=data['admin_email'],
                        admin_password=data['admin_password'],
                        phone=data.get('phone'),
                        address=data.get('address'),
                        motto=data.get('motto'),
                        status=School.Status.PENDING,
                        is_active=False,
                    )
                    return render(request, 'core/registration_pending.html', {
                        'school': school,
                        'admin_user': admin_user,
                    })
            except Exception as e:
                messages.error(request, f"An error occurred while submitting your registration: {str(e)}")
        else:
            messages.error(request, "Please review the form errors below and complete all required fields.")
    else:
        form = SchoolRegistrationForm()

    return render(request, 'core/school_register.html', {'form': form})


@login_required
def school_explore(request):
    """
    Public School Directory:
    Accessible only to the Platform SuperAdmin to monitor participating institutions.
    Regular school users and public visitors are redirected to prevent cross-school data visibility.
    """
    if not request.user.is_superuser or request.session.get('login_role') == 'school_admin':
        messages.warning(request, "Access restricted: Institution network directory is only available to platform administrators.")
        return redirect('dashboard')

    query = request.GET.get('q', '').strip()
    schools = School.objects.filter(is_active=True)

    if query:
        schools = schools.filter(
            Q(name__icontains=query) | Q(address__icontains=query) | Q(slug__icontains=query)
        )

    schools = schools.order_by('name')

    context = {
        'schools': schools,
        'query': query,
        'total_schools': schools.count(),
    }
    return render(request, 'core/school_explore.html', context)


# ================= SAAS PLATFORM SUPERADMIN MANAGEMENT =================

@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_dashboard(request):
    """
    SaaS Platform Central Dashboard (Website Admin only):
    Streamlined exclusively to the essential controls:
      - Tracks school tenants & operational status.
      - Retains administrator username & credentials info to log in as school admin.
      - 1-Click "Login as School Admin" for any institution.
    """
    if request.session.get('login_role') == 'school_admin':
        messages.error(request, "Access Denied: You are currently signed in as a School Administrator. Switch to Website Admin login to access platform management.")
        return redirect('dashboard')

    schools_qs = School.objects.all().prefetch_related(
        Prefetch('users', queryset=User.objects.filter(role=User.Role.ADMIN).order_by('id'), to_attr='admin_users')
    ).order_by('-created_at')

    search_query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', '').strip()

    if search_query:
        schools_qs = schools_qs.filter(
            Q(name__icontains=search_query) |
            Q(slug__icontains=search_query) |
            Q(email__icontains=search_query) |
            Q(users__username__icontains=search_query)
        ).distinct()

    if status_filter == 'active' or status_filter == 'approved':
        schools_qs = schools_qs.filter(status=School.Status.APPROVED, is_active=True)
    elif status_filter == 'pending':
        schools_qs = schools_qs.filter(status=School.Status.PENDING)
    elif status_filter == 'rejected':
        schools_qs = schools_qs.filter(status=School.Status.REJECTED)
    elif status_filter == 'inactive' or status_filter == 'suspended':
        schools_qs = schools_qs.filter(is_active=False)

    # Pending applications queue
    pending_schools_list = list(School.objects.filter(status=School.Status.PENDING).prefetch_related(
        Prefetch('users', queryset=User.objects.filter(role=User.Role.ADMIN).order_by('id'), to_attr='admin_users')
    ).order_by('-created_at'))
    for p_sc in pending_schools_list:
        p_sc.primary_admin = p_sc.admin_users[0] if getattr(p_sc, 'admin_users', None) else None

    total_schools = School.objects.count()
    active_schools = School.objects.filter(status=School.Status.APPROVED, is_active=True).count()
    pending_schools_count = len(pending_schools_list)
    rejected_schools_count = School.objects.filter(status=School.Status.REJECTED).count()
    suspended_schools = School.objects.filter(status=School.Status.APPROVED, is_active=False).count()

    paginator = Paginator(schools_qs, 20)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    for sc in page_obj:
        sc.primary_admin = sc.admin_users[0] if getattr(sc, 'admin_users', None) else None

    plat_cfg = PlatformSetting.get_solo()
    plat_form = PlatformSettingForm(instance=plat_cfg)

    context = {
        'page_obj': page_obj,
        'schools': page_obj,
        'pending_schools': pending_schools_list,
        'pending_schools_count': pending_schools_count,
        'total_schools': total_schools,
        'active_schools': active_schools,
        'suspended_schools': suspended_schools,
        'rejected_schools_count': rejected_schools_count,
        'search_query': search_query,
        'status_filter': status_filter,
        'platform_setting': plat_cfg,
        'platform_setting_form': plat_form,
    }
    return render(request, 'core/platform_dashboard.html', context)


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_update_settings(request):
    """Allows the Website / SaaS Admin to update public platform landing & contact details."""
    if request.session.get('login_role') == 'school_admin':
        messages.error(request, "Access Denied: Switch to Website Admin mode to edit platform settings.")
        return redirect('dashboard')

    plat_cfg = PlatformSetting.objects.order_by('id').first()
    if request.method == 'POST':
        form = PlatformSettingForm(request.POST, instance=plat_cfg)
        if form.is_valid():
            form.save()
            messages.success(request, "Public SaaS platform contact & branding settings updated successfully!")
        else:
            err_list = [f"{field}: {errs[0]}" for field, errs in form.errors.items()]
            messages.error(request, "Could not update platform settings: " + "; ".join(err_list))
    return redirect('platform_dashboard')


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_approve_school(request, school_id):
    """
    Website Admin 1-Click Approval of a Pending School Registration:
    Activates the school tenant and the primary school admin user account.
    """
    school = get_object_or_404(School, id=school_id)
    school.status = School.Status.APPROVED
    school.is_active = True
    school.approved_at = timezone.now()
    school.rejection_reason = None
    school.save()

    # Activate school admin account(s)
    User.objects.filter(school=school, role=User.Role.ADMIN).update(is_active=True)

    messages.success(request, f"🎉 School '{school.name}' has been APPROVED! Administrator can now sign in and manage their institution.")
    return redirect('platform_dashboard')


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_reject_school(request, school_id):
    """
    Website Admin Rejection of a Pending School Registration:
    Marks the school as REJECTED with an optional reason and deactivates users.
    """
    school = get_object_or_404(School, id=school_id)
    rejection_reason = request.POST.get('rejection_reason', '').strip() if request.method == 'POST' else ''
    school.status = School.Status.REJECTED
    school.is_active = False
    school.rejection_reason = rejection_reason or "Registration was declined by Platform Administrator."
    school.save()

    # Deactivate users
    User.objects.filter(school=school).update(is_active=False)

    messages.warning(request, f"Application for '{school.name}' has been REJECTED.")
    return redirect('platform_dashboard')


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_reset_school_admin_password(request, school_id):
    """
    Website Admin Direct Reset of a School Administrator's Password:
    Generates a fresh temporary password or accepts a custom password,
    updates the primary admin user, and flags must_change_password=True.
    """
    school = get_object_or_404(School, id=school_id)
    admin_user = User.objects.filter(school=school, role=User.Role.ADMIN).first()

    if not admin_user:
        messages.error(request, f"No administrator account found for '{school.name}'.")
        return redirect('platform_dashboard')

    if request.method == 'POST':
        custom_password = request.POST.get('custom_password', '').strip()
        new_password = custom_password if custom_password else generate_random_password(8)

        admin_user.set_password(new_password)
        admin_user.initial_password = new_password
        admin_user.must_change_password = True
        admin_user.is_active = True
        admin_user.save()

        messages.success(
            request,
            f"🔑 Password for School Admin '@{admin_user.username}' ({school.name}) has been reset successfully! "
            f"New Temporary Password: '{new_password}' (Mandatory change on first login enabled)."
        )
    return redirect('platform_dashboard')


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_login_as_school_admin(request, school_id):
    """
    Website Admin 1-Click Direct Login as School Admin:
    Registers the school in active_school_logins and binds session role to 'school_admin',
    allowing Website Admin to manage multiple schools simultaneously.
    """
    school = get_object_or_404(School, id=school_id)
    active_logins = dict(request.session.get('active_school_logins', {}))

    # Retain platform master in multi-school session
    active_logins['platform'] = {
        'user_id': request.user.id,
        'username': request.user.username,
        'school_name': 'uSkill School Management System',
        'school_slug': 'platform',
        'role': 'website_admin',
        'role_display': 'Website Admin',
        'full_name': 'uSkill Master Administrator',
    }

    # Record target school in active logins
    active_logins[school.slug] = {
        'user_id': request.user.id,
        'username': request.user.username,
        'school_name': school.name,
        'school_slug': school.slug,
        'role': 'school_admin',
        'role_display': 'School Admin',
        'full_name': f"Website Admin ({school.name})",
    }

    request.session['active_school_logins'] = active_logins
    request.session['login_role'] = 'school_admin'
    request.session['current_school_slug'] = school.slug
    request.school = school
    set_current_school(school)
    messages.success(request, f"Logged in as School Administrator for '{school.name}'.")
    return redirect('school_dashboard', slug=school.slug)


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_return_to_master(request):
    """
    Returns the Website Admin from School Admin mode back to Platform Master mode.
    """
    request.session['login_role'] = 'website_admin'
    request.session.pop('current_school_slug', None)
    messages.info(request, "Switched back to uSkill Website Admin (Platform Master) mode.")
    return redirect('platform_dashboard')



@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_toggle_school(request, school_id):
    """
    Toggles the active status of a school tenant (Suspend or Activate).
    """
    if request.session.get('login_role') == 'school_admin':
        messages.error(request, "Permission denied in School Admin mode.")
        return redirect('dashboard')

    school = get_object_or_404(School, id=school_id)
    school.is_active = not school.is_active
    school.save()
    status_str = "activated" if school.is_active else "suspended / deactivated"
    messages.success(request, f"Institution '{school.name}' has been {status_str}.")
    return redirect('platform_dashboard')


@login_required
@user_passes_test(lambda u: u.is_superuser)
def platform_delete_school(request, school_id):
    """
    Permanently deletes a school tenant and all cascaded data (SuperAdmin only).
    Allows deleting all schools on the platform as requested by the platform owner.
    Safeguards:
      - Requires SuperAdmin privilege.
      - Disassociates superadmin account to prevent accidental cascade deletion.
    """
    if request.session.get('login_role') == 'school_admin':
        messages.error(request, "Permission denied in School Admin mode.")
        return redirect('dashboard')

    school = get_object_or_404(School, id=school_id)

    if request.method == 'POST' or request.GET.get('confirm') == '1':
        school_name = school.name
        # Disassociate superadmin user if they happen to be bound to this school
        if getattr(request.user, 'school_id', None) == school.id:
            request.user.school = None
            request.user.save(update_fields=['school'])

        if getattr(request, 'school', None) == school:
            request.school = None
            set_current_school(None)

        school.delete()
        messages.success(request, f"Institution '{school_name}' and all associated tenant data have been permanently removed.")
        return redirect('platform_dashboard')

    messages.warning(request, "Invalid request method for deleting a school.")
    return redirect('platform_dashboard')


def serve_media_file(request, path):
    """
    Serves uploaded media files from the PostgreSQL `StoredMediaFile` table,
    falling back to local `MEDIA_ROOT` disk if present.
    """
    from django.conf import settings
    from django.http import HttpResponse
    from django.views.static import serve
    from .models import StoredMediaFile

    norm_path = '/'.join(
        p for p in str(path or '').replace('\\', '/').lstrip('/').split('/')
        if p and p not in ('.', '..')
    )
    if norm_path:
        media_obj = StoredMediaFile.objects.filter(name=norm_path).first()
        if media_obj is not None:
            resp = HttpResponse(bytes(media_obj.content), content_type=media_obj.content_type)
            resp['Content-Length'] = str(len(media_obj.content))
            resp['Cache-Control'] = 'public, max-age=86400'
            return resp

    return serve(request, path=path, document_root=settings.MEDIA_ROOT)




