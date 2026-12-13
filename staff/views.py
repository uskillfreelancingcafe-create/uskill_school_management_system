from django.contrib.auth import get_user_model
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from core.models import get_tenant_school_filter
from .models import StaffProfile, Department, Designation
from .forms import StaffUserForm, StaffProfileForm, DepartmentForm, DesignationForm
from academics.models import ClassSubject
from finance.models import SalaryPayment
from accounts.decorators import admin_required

User = get_user_model()

@login_required
@admin_required
def staff_list(request):
    school = getattr(request, 'school', None)
    dept_id = request.GET.get('department')
    search_query = request.GET.get('q', '').strip()

    base_staff = StaffProfile.objects.filter(get_tenant_school_filter(school))
    staff_queryset = base_staff.select_related('user', 'department', 'designation').order_by('employee_id')

    if dept_id:
        staff_queryset = staff_queryset.filter(department_id=dept_id)

    if search_query:
        staff_queryset = staff_queryset.filter(
            Q(employee_id__icontains=search_query) |
            Q(user__first_name__icontains=search_query) |
            Q(user__last_name__icontains=search_query) |
            Q(user__username__icontains=search_query) |
            Q(designation__title__icontains=search_query)
        )

    departments = Department.objects.filter(get_tenant_school_filter(school)).order_by('name')

    total_staff = base_staff.count()
    active_staff = base_staff.filter(is_active=True).count()
    teachers_count = base_staff.filter(user__role='TEACHER').count()

    context = {
        'staff_list': staff_queryset,
        'departments': departments,
        'selected_dept': int(dept_id) if dept_id and dept_id.isdigit() else None,
        'search_query': search_query,
        'total_staff': total_staff,
        'active_staff': active_staff,
        'teachers_count': teachers_count,
    }
    return render(request, 'staff/staff_list.html', context)


@login_required
@admin_required
def staff_detail(request, staff_id):
    school = getattr(request, 'school', None)
    staff = get_object_or_404(
        StaffProfile.objects.filter(get_tenant_school_filter(school)).select_related('user', 'department', 'designation'),
        id=staff_id
    )
    assigned_subjects = ClassSubject.objects.filter(teacher=staff.user).select_related('class_level', 'section', 'subject')
    salary_history = SalaryPayment.objects.filter(staff=staff).order_by('-year', '-month')

    context = {
        'staff': staff,
        'assigned_subjects': assigned_subjects,
        'salary_history': salary_history,
    }
    return render(request, 'staff/staff_detail.html', context)


@login_required
@admin_required
def staff_edit(request, staff_id):
    school = getattr(request, 'school', None)
    staff = get_object_or_404(
        StaffProfile.objects.filter(get_tenant_school_filter(school)).select_related('user', 'department', 'designation'),
        id=staff_id
    )
    user = staff.user

    if request.method == 'POST':
        user_form = StaffUserForm(request.POST, request.FILES, instance=user)
        profile_form = StaffProfileForm(request.POST, instance=staff, school=school)

        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                u = user_form.save(commit=False)
                if request.POST.get('clear_photo') == '1' and not request.FILES.get('profile_picture'):
                    if user.profile_picture:
                        user.profile_picture.delete(save=False)
                    u.profile_picture = None
                raw_pwd = user_form.cleaned_data.get('password')
                if raw_pwd:
                    u.set_password(raw_pwd)
                    u.initial_password = raw_pwd
                u.save()

                p = profile_form.save()

                # Safety guard: ensure teachers don't receive unnecessary ADMIN role
                desig_title = (p.designation.title or '').lower() if p.designation else ''
                dept_name = (p.department.name or '').lower() if p.department else ''
                is_admin_leadership = any(adm in desig_title for adm in ['principal', 'head teacher', 'headmaster', 'vice principal', 'director'])
                if not is_admin_leadership:
                    if any(t in desig_title for t in ['teacher', 'lecturer', 'instructor', 'faculty', 'assistant teacher', 'senior teacher']) or ('academic' in dept_name or 'teaching' in dept_name):
                        if u.role != User.Role.TEACHER:
                            u.role = User.Role.TEACHER
                            u.save(update_fields=['role'])
                    elif any(acct in desig_title for acct in ['accountant', 'cashier', 'finance']) or ('finance' in dept_name or 'accounts' in dept_name):
                        if u.role != User.Role.ACCOUNTANT:
                            u.role = User.Role.ACCOUNTANT
                            u.save(update_fields=['role'])

            messages.success(
                request,
                f"Staff member '{user.get_full_name() or user.username}' ({staff.employee_id}) updated successfully!"
            )
            return redirect('staff_detail', staff_id=staff.id)
    else:
        user_form = StaffUserForm(instance=user)
        profile_form = StaffProfileForm(instance=staff, school=school)

    context = {
        'user_form': user_form,
        'profile_form': profile_form,
        'staff': staff,
        'is_edit': True,
    }
    return render(request, 'staff/staff_form.html', context)


@login_required
@admin_required
def staff_create(request):
    school = getattr(request, 'school', None)
    if request.method == 'POST':
        user_form = StaffUserForm(request.POST, request.FILES)
        profile_form = StaffProfileForm(request.POST, school=school)

        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user = user_form.save(commit=False)
                if school and not user.school_id:
                    user.school = school
                raw_pwd = user_form.cleaned_data.get('password')
                if not raw_pwd:
                    from accounts.utils import generate_random_password
                    raw_pwd = generate_random_password()
                user.set_password(raw_pwd)
                user.initial_password = raw_pwd
                user.must_change_password = True
                user.save()

                profile = profile_form.save(commit=False)
                profile.user = user
                if school and not profile.school_id:
                    profile.school = school
                profile.save()

                # Safety guard: ensure teachers don't receive unnecessary ADMIN role
                desig_title = (profile.designation.title or '').lower() if profile.designation else ''
                dept_name = (profile.department.name or '').lower() if profile.department else ''
                is_admin_leadership = any(adm in desig_title for adm in ['principal', 'head teacher', 'headmaster', 'vice principal', 'director'])
                if not is_admin_leadership:
                    if any(t in desig_title for t in ['teacher', 'lecturer', 'instructor', 'faculty', 'assistant teacher', 'senior teacher']) or ('academic' in dept_name or 'teaching' in dept_name):
                        if user.role != User.Role.TEACHER:
                            user.role = User.Role.TEACHER
                            user.save(update_fields=['role'])
                    elif any(acct in desig_title for acct in ['accountant', 'cashier', 'finance']) or ('finance' in dept_name or 'accounts' in dept_name):
                        if user.role != User.Role.ACCOUNTANT:
                            user.role = User.Role.ACCOUNTANT
                            user.save(update_fields=['role'])

            messages.success(
                request,
                f"Staff member '{user.get_full_name() or user.username}' ({profile.employee_id}) registered successfully! Username: '@{user.username}', Temporary Password: '{raw_pwd}'."
            )
            return redirect('staff_detail', staff_id=profile.id)
    else:
        user_form = StaffUserForm()
        profile_form = StaffProfileForm(school=school)

    context = {
        'user_form': user_form,
        'profile_form': profile_form,
    }
    return render(request, 'staff/staff_form.html', context)


@login_required
@admin_required
def reset_staff_account(request, staff_id):
    """
    Resets a teacher/staff member's login password with a fresh, random password.
    """
    from accounts.utils import generate_random_password
    school = getattr(request, 'school', None)
    profile = get_object_or_404(StaffProfile.objects.filter(get_tenant_school_filter(school)), id=staff_id)
    user = profile.user

    new_pwd = generate_random_password()
    user.set_password(new_pwd)
    user.initial_password = new_pwd
    user.must_change_password = True
    user.is_active = True
    user.save()

    messages.success(
        request,
        f"Password for staff member '{user.get_full_name() or user.username}' (@{user.username}) has been reset! New Temporary Password: '{new_pwd}'"
    )
    return redirect('staff_detail', staff_id=profile.id)


@login_required
@admin_required
def department_list(request):
    school = getattr(request, 'school', None)
    departments = Department.objects.filter(get_tenant_school_filter(school)).prefetch_related('designations', 'staffprofile_set').order_by('name')
    dept_form = DepartmentForm()
    desig_form = DesignationForm(school=school)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_department':
            dept_form = DepartmentForm(request.POST)
            if dept_form.is_valid():
                dept = dept_form.save(commit=False)
                if school and not dept.school_id:
                    dept.school = school
                dept.save()
                messages.success(request, f"Department '{dept.name}' created successfully!")
                return redirect('department_list')
        elif action == 'add_designation':
            desig_form = DesignationForm(request.POST, school=school)
            if desig_form.is_valid():
                desig = desig_form.save(commit=False)
                if school and not desig.school_id:
                    desig.school = school
                desig.save()
                messages.success(request, f"Designation '{desig.title}' added successfully!")
                return redirect('department_list')

    context = {
        'departments': departments,
        'dept_form': dept_form,
        'desig_form': desig_form,
    }
    return render(request, 'staff/department_list.html', context)
