import csv
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth import update_session_auth_hash, login as auth_login
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import HttpResponse
from core.models import get_tenant_school_filter
from accounts.models import User
from accounts.decorators import admin_required
from accounts.utils import generate_random_password


@login_required
@admin_required
def user_list(request):
    """
    Modern User Management View:
    Displays system users with stats, filters by role and status, search, and action modals.
    """
    school = getattr(request, 'school', None)
    search_query = request.GET.get('q', '').strip()
    role_filter = request.GET.get('role', '').strip()
    status_filter = request.GET.get('status', '').strip()
    order_by = request.GET.get('order', '-date_joined')

    if request.user.is_superuser:
        base_users = User.objects.all()
    else:
        base_users = User.objects.filter(get_tenant_school_filter(school))

    users_qs = base_users.select_related('staff_profile', 'student_profile')

    # Total Counts
    total_users = base_users.count()
    admin_count = base_users.filter(role=User.Role.ADMIN).count()
    teacher_count = base_users.filter(role=User.Role.TEACHER).count()
    accountant_count = base_users.filter(role=User.Role.ACCOUNTANT).count()
    student_count = base_users.filter(role=User.Role.STUDENT).count()
    parent_count = base_users.filter(role=User.Role.PARENT).count()
    active_count = base_users.filter(is_active=True).count()
    inactive_count = base_users.filter(is_active=False).count()

    # Search
    if search_query:
        users_qs = users_qs.filter(
            Q(username__icontains=search_query) |
            Q(first_name__icontains=search_query) |
            Q(last_name__icontains=search_query) |
            Q(email__icontains=search_query) |
            Q(phone_number__icontains=search_query)
        )

    # Role filter
    if role_filter in dict(User.Role.choices):
        users_qs = users_qs.filter(role=role_filter)

    # Status filter
    if status_filter == 'active':
        users_qs = users_qs.filter(is_active=True)
    elif status_filter == 'inactive':
        users_qs = users_qs.filter(is_active=False)

    valid_orders = ['username', '-username', 'date_joined', '-date_joined', 'last_login', '-last_login', 'role', '-role']
    if order_by in valid_orders:
        users_qs = users_qs.order_by(order_by)
    else:
        users_qs = users_qs.order_by('-date_joined')

    # Pagination
    paginator = Paginator(users_qs, 25)
    page_number = request.GET.get('page', 1)
    page_obj = paginator.get_page(page_number)

    context = {
        'users': page_obj,
        'page_obj': page_obj,
        'search_query': search_query,
        'role_filter': role_filter,
        'status_filter': status_filter,
        'order_by': order_by,
        'total_users': total_users,
        'admin_count': admin_count,
        'teacher_count': teacher_count,
        'accountant_count': accountant_count,
        'student_count': student_count,
        'parent_count': parent_count,
        'active_count': active_count,
        'inactive_count': inactive_count,
        'role_choices': User.Role.choices,
    }
    return render(request, 'accounts/user_list.html', context)


@login_required
@admin_required
def user_create(request):
    """
    Creates a new system user with designated role and password.
    """
    school = getattr(request, 'school', None)
    if request.method == 'POST':
        username = request.POST.get('username', '').strip().lower()
        password = request.POST.get('password', '').strip()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone_number', '').strip()
        role = request.POST.get('role', User.Role.ADMIN)
        is_active = request.POST.get('is_active') == 'on'

        if not username:
            messages.error(request, "Username is required.")
            return redirect('user_list')

        if User.objects.filter(username__iexact=username).exists():
            messages.error(request, f"A user with username '{username}' already exists.")
            return redirect('user_list')

        if not password:
            password = generate_random_password()
        elif len(password) < 4:
            messages.error(request, "Password must be at least 4 characters long.")
            return redirect('user_list')

        if role not in dict(User.Role.choices):
            role = User.Role.ADMIN

        user = User.objects.create_user(
            school=school,
            username=username,
            password=password,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone_number=phone,
            role=role,
            is_active=is_active
        )
        user.initial_password = password
        user.must_change_password = True
        user.save(update_fields=['initial_password', 'must_change_password'])
        messages.success(
            request,
            f"User account '{user.username}' ({user.get_role_display()}) created successfully! Initial Password: '{password}'."
        )
        return redirect('user_list')

    return redirect('user_list')


@login_required
@admin_required
def user_edit(request, user_id):
    """
    Updates basic user profile, contact, role, and active status.
    """
    school = getattr(request, 'school', None)
    if request.user.is_superuser:
        target_user = get_object_or_404(User, id=user_id)
    else:
        target_user = get_object_or_404(User, get_tenant_school_filter(school), id=user_id)

    if request.method == 'POST':
        username = request.POST.get('username', '').strip().lower()
        first_name = request.POST.get('first_name', '').strip()
        last_name = request.POST.get('last_name', '').strip()
        email = request.POST.get('email', '').strip()
        phone = request.POST.get('phone_number', '').strip()
        role = request.POST.get('role', target_user.role)
        is_active = request.POST.get('is_active') == 'on'

        if username and username != target_user.username:
            if User.objects.filter(username__iexact=username).exclude(id=target_user.id).exists():
                messages.error(request, f"Username '{username}' is already taken.")
                return redirect('user_list')
            target_user.username = username

        target_user.first_name = first_name
        target_user.last_name = last_name
        target_user.email = email
        target_user.phone_number = phone

        if role in dict(User.Role.choices):
            target_user.role = role

        # Prevent admin from deactivating themselves
        if target_user.id == request.user.id and not is_active:
            messages.warning(request, "You cannot deactivate your own administrative account.")
        else:
            target_user.is_active = is_active

        target_user.save()
        messages.success(request, f"User '{target_user.username}' updated successfully.")
        return redirect('user_list')

    return redirect('user_list')


@login_required
@admin_required
def user_change_password(request, user_id):
    """
    Sets a new password for a user.
    """
    school = getattr(request, 'school', None)
    if request.user.is_superuser:
        target_user = get_object_or_404(User, id=user_id)
    else:
        target_user = get_object_or_404(User, get_tenant_school_filter(school), id=user_id)

    if request.method == 'POST':
        new_password = request.POST.get('password', '').strip()
        if not new_password or len(new_password) < 4:
            messages.error(request, "Password must be at least 4 characters long.")
            return redirect('user_list')

        target_user.set_password(new_password)
        target_user.initial_password = new_password
        target_user.must_change_password = True
        target_user.save()
        messages.success(request, f"Password for '{target_user.username}' has been updated to '{new_password}'.")
        return redirect('user_list')

    return redirect('user_list')


@login_required
@admin_required
def user_reset_password(request, user_id):
    """
    Quick 1-click action to reset any user account password with a fresh random password.
    """
    school = getattr(request, 'school', None)
    if request.user.is_superuser:
        target_user = get_object_or_404(User, id=user_id)
    else:
        target_user = get_object_or_404(User, get_tenant_school_filter(school), id=user_id)

    new_pwd = generate_random_password()
    target_user.set_password(new_pwd)
    target_user.initial_password = new_pwd
    target_user.must_change_password = True
    target_user.is_active = True
    target_user.save()

    messages.success(
        request,
        f"Password for user '@{target_user.username}' ({target_user.get_role_display()}) has been reset! New Temporary Password: '{new_pwd}'"
    )
    return redirect('user_list')


@login_required
def change_my_password(request):
    """
    Allows any authenticated user (teacher, staff, admin) to securely change their own password.
    Clears the temporary/initial password and sets must_change_password to False.
    """
    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save(commit=False)
            user.initial_password = None  # Clear initial password for user privacy
            user.must_change_password = False
            user.save()
            update_session_auth_hash(request, user)
            messages.success(request, "Your password has been changed successfully!")
            if user.role == User.Role.STUDENT:
                return redirect('student_portal')
            return redirect('dashboard')
        else:
            for error_list in form.errors.values():
                for err in error_list:
                    messages.error(request, err)
    else:
        form = PasswordChangeForm(request.user)

    return render(request, 'accounts/password_change.html', {'form': form})


@login_required
@admin_required
def user_toggle_status(request, user_id):
    """
    Quick 1-click toggle to activate or deactivate a user account.
    """
    school = getattr(request, 'school', None)
    if request.user.is_superuser:
        target_user = get_object_or_404(User, id=user_id)
    else:
        target_user = get_object_or_404(User, get_tenant_school_filter(school), id=user_id)

    if target_user.id == request.user.id:
        messages.error(request, "You cannot change the status of your own account.")
        return redirect('user_list')

    target_user.is_active = not target_user.is_active
    target_user.save()
    status_str = "activated" if target_user.is_active else "deactivated"
    messages.success(request, f"User '{target_user.username}' has been {status_str}.")
    return redirect('user_list')


def demo_role_login(request, role):
    """
    1-Click Quick Login by role:
      - website_admin: Logs in as the Platform SuperAdmin / Website Owner -> /platform/
      - school_admin: Logs in as the active School Principal / Admin -> /dashboard/
      - student: Logs in as an enrolled Student / Parent -> /portal/
    """
    school = getattr(request, 'school', None)
    target_user = None

    if role == 'website_admin':
        target_user = User.objects.filter(is_superuser=True).first()
        redirect_to = 'platform_dashboard'
    elif role == 'school_admin':
        if school:
            target_user = User.objects.filter(school=school, role=User.Role.ADMIN, is_superuser=False).first()
        if not target_user:
            target_user = User.objects.filter(role=User.Role.ADMIN, is_superuser=False).first()
        redirect_to = 'dashboard'
    elif role == 'student':
        if school:
            target_user = User.objects.filter(school=school, role=User.Role.STUDENT).first()
        if not target_user:
            target_user = User.objects.filter(role=User.Role.STUDENT).first()
        redirect_to = 'student_portal'
    else:
        messages.error(request, "Invalid role selection.")
        return redirect('login')

    if target_user:
        auth_login(request, target_user, backend='django.contrib.auth.backends.ModelBackend')
        messages.success(request, f"Welcome! Signed in as {target_user.get_role_display()} (@{target_user.username}).")
        return redirect(redirect_to)
    else:
        messages.error(request, f"No active account found for role '{role}'.")
        return redirect('login')
