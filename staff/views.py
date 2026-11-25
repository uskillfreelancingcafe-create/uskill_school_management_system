from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from .models import StaffProfile, Department, Designation
from .forms import StaffUserForm, StaffProfileForm, DepartmentForm, DesignationForm
from academics.models import ClassSubject
from finance.models import SalaryPayment
from accounts.decorators import admin_required

@login_required
@admin_required
def staff_list(request):
    dept_id = request.GET.get('department')
    search_query = request.GET.get('q', '').strip()

    staff_queryset = StaffProfile.objects.select_related('user', 'department', 'designation').order_by('employee_id')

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

    departments = Department.objects.all().order_by('name')

    total_staff = StaffProfile.objects.count()
    active_staff = StaffProfile.objects.filter(is_active=True).count()
    teachers_count = StaffProfile.objects.filter(user__role='TEACHER').count()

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
def staff_detail(request, staff_id):
    staff = get_object_or_404(
        StaffProfile.objects.select_related('user', 'department', 'designation'),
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
def staff_create(request):
    if request.method == 'POST':
        user_form = StaffUserForm(request.POST)
        profile_form = StaffProfileForm(request.POST)

        if user_form.is_valid() and profile_form.is_valid():
            with transaction.atomic():
                user = user_form.save(commit=False)
                password = user_form.cleaned_data['password']
                user.set_password(password)
                user.save()

                profile = profile_form.save(commit=False)
                profile.user = user
                profile.save()

            messages.success(request, f"Staff member '{user.get_full_name() or user.username}' ({profile.employee_id}) registered successfully!")
            return redirect('staff_detail', staff_id=profile.id)
    else:
        user_form = StaffUserForm()
        profile_form = StaffProfileForm()

    context = {
        'user_form': user_form,
        'profile_form': profile_form,
    }
    return render(request, 'staff/staff_form.html', context)


@login_required
@admin_required
def department_list(request):
    departments = Department.objects.prefetch_related('designations', 'staffprofile_set').all().order_by('name')
    dept_form = DepartmentForm()
    desig_form = DesignationForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_department':
            dept_form = DepartmentForm(request.POST)
            if dept_form.is_valid():
                dept_form.save()
                messages.success(request, f"Department '{dept_form.cleaned_data['name']}' created successfully!")
                return redirect('department_list')
        elif action == 'add_designation':
            desig_form = DesignationForm(request.POST)
            if desig_form.is_valid():
                desig = desig_form.save()
                messages.success(request, f"Designation '{desig.title}' added successfully!")
                return redirect('department_list')

    context = {
        'departments': departments,
        'dept_form': dept_form,
        'desig_form': desig_form,
    }
    return render(request, 'staff/department_list.html', context)
