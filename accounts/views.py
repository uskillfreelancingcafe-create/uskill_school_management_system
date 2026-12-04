import csv
import logging
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth import update_session_auth_hash, login as auth_login
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.utils.encoding import force_bytes, force_str
from django.core.mail import send_mail
from django.conf import settings
from django.urls import reverse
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
        role = request.POST.get('role', User.Role.TEACHER)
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
            role = User.Role.TEACHER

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


# ================= ROLE-AWARE LOGIN VIEW =================

from django.contrib.auth.views import LoginView
from django.urls import reverse
from .forms import RoleBasedAuthenticationForm
from core.models import School


class RoleBasedLoginView(LoginView):
    """
    Role-Aware and Tenant-Aware Login View.
    Binds the active role mode in session ('school_admin', 'student', 'website_admin').
    If Website Admin logs in under School Admin, restricts platform features in session.
    """
    template_name = 'accounts/login.html'
    authentication_form = RoleBasedAuthenticationForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        slug = self.kwargs.get('slug')
        matched_school = None
        if slug:
            matched_school = School.objects.filter(slug__iexact=slug, is_active=True).first()
        context['matched_school'] = matched_school
        context['initial_role'] = self.request.POST.get('role') or self.request.GET.get('role') or 'school_admin'
        school_tenant = getattr(self.request, 'school', None)
        context['active_school_slug'] = (matched_school.slug if matched_school else getattr(school_tenant, 'slug', ''))
        return context

    def get_success_url(self):
        login_role = self.request.session.get('login_role')
        if login_role == 'student':
            return reverse('student_portal')
        elif login_role == 'website_admin':
            return reverse('platform_dashboard')
        elif login_role == 'teacher' or (getattr(self.request.user, 'is_teacher', False) and not getattr(self.request.user, 'is_school_admin', False)):
            slug = self.request.session.get('current_school_slug')
            if slug:
                return reverse('school_teacher_portal', kwargs={'slug': slug})
            return reverse('teacher_portal')
        elif login_role == 'school_admin':
            slug = self.request.session.get('current_school_slug')
            if slug:
                return reverse('school_dashboard', kwargs={'slug': slug})
            return reverse('dashboard')
        return super().get_success_url()

    def form_valid(self, form):
        role = (form.cleaned_data.get('role') or '').strip().lower()
        user = form.get_user()

        # If role was not supplied (e.g. programmatic test or standard form), infer from user
        if not role:
            if user.role in [User.Role.STUDENT, User.Role.PARENT] or getattr(user, 'is_student', False) or getattr(user, 'is_parent', False):
                role = 'student'
            elif user.is_superuser:
                role = 'website_admin'
            elif getattr(user, 'is_teacher', False) and not getattr(user, 'is_school_admin', False):
                role = 'teacher'
            else:
                role = 'school_admin'
        elif getattr(user, 'is_teacher', False) and not getattr(user, 'is_school_admin', False):
            role = 'teacher'

        # Preserve multi-school logins across auth_login session rotation
        active_logins = dict(self.request.session.get('active_school_logins', {}))

        # Determine school tenant info
        user_school = getattr(user, 'school', None)
        explicit_slug = form.cleaned_data.get('school_slug') or self.kwargs.get('slug')
        matched_school = None
        if explicit_slug:
            matched_school = School.objects.filter(slug__iexact=explicit_slug, is_active=True).first()
        target_school = user_school or matched_school
        if not target_school and not user.is_superuser:
            target_school = School.objects.filter(is_active=True).first()

        if user.is_superuser and role == 'website_admin':
            school_slug = 'platform'
            school_name = 'Platform Control'
            role_display = 'Website Admin'
        elif target_school:
            school_slug = target_school.slug
            school_name = target_school.name
            role_display = dict(User.Role.choices).get(user.role, role.replace('_', ' ').title())
        else:
            school_slug = 'default'
            school_name = 'School'
            role_display = role.replace('_', ' ').title()

        # Record this login in the multi-school session map
        active_logins[school_slug] = {
            'user_id': user.id,
            'username': user.username,
            'school_name': school_name,
            'school_slug': school_slug,
            'role': role,
            'role_display': role_display,
            'full_name': user.get_full_name() or user.username,
        }

        # Perform standard Django login
        response = super().form_valid(form)

        # Re-attach and update session keys on the rotated session
        self.request.session['active_school_logins'] = active_logins
        self.request.session['login_role'] = role
        if school_slug != 'platform':
            self.request.session['current_school_slug'] = school_slug

        return response


@login_required
def switch_active_school(request, slug):
    """
    1-Click School Account Switcher:
    Exclusive to Platform Website Administrators (SuperAdmins) to manage multiple schools.
    Regular school admins are strictly restricted to their own institution.
    """
    if not request.user.is_superuser and request.session.get('login_role') != 'website_admin':
        messages.error(request, "Permission denied. School switching is restricted to Platform Website Administrators.")
        return redirect('dashboard')

    active_logins = request.session.get('active_school_logins', {})

    # Switching to Website Admin Platform Master
    if slug == 'platform':
        if request.user.is_superuser or ('platform' in active_logins):
            if 'platform' in active_logins:
                plat_id = active_logins['platform']['user_id']
                p_user = User.objects.filter(id=plat_id, is_active=True, is_superuser=True).first()
                if p_user and p_user.id != request.user.id:
                    auth_login(request, p_user)
                    request.session['active_school_logins'] = active_logins
            request.session['login_role'] = 'website_admin'
            request.session.pop('current_school_slug', None)
            messages.success(request, "Switched to Website Admin (Platform Master) mode.")
            return redirect('platform_dashboard')

    if slug in active_logins:
        login_info = active_logins[slug]
        target_user_id = login_info.get('user_id')
        target_user = User.objects.filter(id=target_user_id, is_active=True).first()
        if target_user:
            if target_user.id != request.user.id:
                auth_login(request, target_user)
                request.session['active_school_logins'] = active_logins
            request.session['current_school_slug'] = slug
            request.session['login_role'] = login_info.get('role', 'school_admin')
            messages.success(request, f"Switched to {login_info['school_name']} (@{login_info['username']}).")
            return redirect('school_dashboard', slug=slug)

    # Superuser can switch to any registered active school
    if request.user.is_superuser:
        school = School.objects.filter(slug__iexact=slug, is_active=True).first()
        if school:
            request.session['current_school_slug'] = school.slug
            request.session['login_role'] = 'school_admin'
            messages.success(request, f"Switched to {school.name}.")
            return redirect('school_dashboard', slug=school.slug)

    messages.error(request, f"Institution '{slug}' is not currently active in your session. Please sign in.")
    return redirect('school_login', slug=slug)


@login_required
def logout_school(request, slug):
    """
    Signs out of a single school tenant in a multi-school session (Website Admin).
    """
    if not request.user.is_superuser and request.session.get('login_role') != 'website_admin':
        messages.error(request, "Permission denied.")
        return redirect('dashboard')

    active_logins = dict(request.session.get('active_school_logins', {}))
    removed = active_logins.pop(slug, None)
    request.session['active_school_logins'] = active_logins

    # If the active school in session was the one logged out of, clear it
    if request.session.get('current_school_slug') == slug:
        request.session.pop('current_school_slug', None)

    if removed:
        messages.info(request, f"Signed out of {removed.get('school_name', slug)}.")

    remaining_slugs = [s for s in active_logins.keys() if s != 'platform']
    if remaining_slugs:
        next_slug = remaining_slugs[0]
        return redirect('switch_active_school', slug=next_slug)
    else:
        # If no other managed schools remain, return cleanly to Website Admin Platform Master
        request.session['login_role'] = 'website_admin'
        request.session.pop('current_school_slug', None)
        return redirect('platform_dashboard')


def _mask_email(email):
    """
    Masks an email for privacy, e.g. j***n@domain.com
    """
    if not email or '@' not in email:
        return email
    user_part, domain = email.split('@', 1)
    if len(user_part) <= 2:
        masked_user = user_part[0] + '*'
    else:
        masked_user = user_part[0] + '*' * (len(user_part) - 2) + user_part[-1]
    return f"{masked_user}@{domain}"


logger = logging.getLogger(__name__)


def _resolve_reset_email(user):
    """Return the user's primary email, falling back to student parent_email if present."""
    if user.email and user.email.strip():
        return user.email.strip()
    try:
        student_profile = user.student_profile
    except Exception:
        student_profile = None
    if student_profile and student_profile.parent_email and student_profile.parent_email.strip():
        return student_profile.parent_email.strip()
    return None


def _resolve_login_role_param(user):
    """Return the login portal role query param matching the user's role."""
    if user.is_superuser:
        return 'website_admin'
    if user.role in [User.Role.STUDENT, User.Role.PARENT] or getattr(user, 'is_student', False) or getattr(user, 'is_parent', False):
        return 'student'
    if getattr(user, 'is_teacher', False) and not getattr(user, 'is_school_admin', False):
        return 'teacher'
    return 'school_admin'


def password_reset_request(request, slug=None):
    """
    Self-Service Password Reset for all school portal roles:
    Supports School Admins, Teachers, Accountants, Students, Parents, and Superusers.
    Accepts username, registered email, student admission number, or parent email.
    """
    error_message = None
    matched_school = School.objects.filter(slug__iexact=slug).first() if slug else None
    school_slug = matched_school.slug if matched_school else None

    if request.method == 'POST':
        identifier = request.POST.get('identifier', '').strip()
        if not identifier:
            error_message = "Please enter your username, registered email, or admission number."
        elif slug and not matched_school:
            return render(request, 'accounts/password_reset_sent.html', {
                'user_found': None,
                'email_sent': False,
                'reset_url': None,
                'matched_school': None,
                'school_slug': None,
            })
        else:
            user_candidates = User.objects.filter(
                Q(username__iexact=identifier) |
                Q(email__iexact=identifier) |
                Q(student_profile__admission_number__iexact=identifier) |
                Q(student_profile__parent_email__iexact=identifier)
            ).distinct()
            if matched_school:
                user_candidates = user_candidates.filter(school=matched_school)

            user = (
                user_candidates.filter(role=User.Role.ADMIN).first()
                or user_candidates.filter(role__in=[User.Role.TEACHER, User.Role.ACCOUNTANT]).first()
                or user_candidates.filter(role__in=[User.Role.STUDENT, User.Role.PARENT]).first()
                or user_candidates.first()
            )

            if user:
                if not user.is_active:
                    error_message = (
                        "This account is currently deactivated. "
                        "Please contact your School Administrator for assistance."
                    )
                elif user.school and not user.school.is_active:
                    error_message = (
                        f"The institution '{user.school.name}' is currently deactivated or pending review. "
                        "Please contact the platform administrator for assistance."
                    )
                else:
                    token = default_token_generator.make_token(user)
                    uidb64 = urlsafe_base64_encode(force_bytes(user.pk))
                    reset_url = request.build_absolute_uri(
                        reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': token})
                    )

                    school_title = user.school.name if user.school else "uSkill School Management System"
                    subject = f"Password Reset Request - {school_title}"
                    body = (
                        f"Hello {user.get_full_name() or user.username},\n\n"
                        f"We received a request to reset your password for your account (@{user.username}) at {school_title}.\n\n"
                        f"To set a new password, click the link below or copy and paste it into your browser:\n"
                        f"{reset_url}\n\n"
                        f"This link will expire in 24 hours.\n\n"
                        f"If you did not make this request, you can safely ignore this email.\n\n"
                        f"Regards,\n"
                        f"{school_title} Administration"
                    )

                    recipient = _resolve_reset_email(user)
                    email_sent = False
                    delivery_failed = False
                    no_email_on_file = recipient is None

                    if recipient:
                        try:
                            send_mail(
                                subject=subject,
                                message=body,
                                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@school.edu.bd'),
                                recipient_list=[recipient],
                                fail_silently=False,
                            )
                            email_sent = True
                        except Exception:
                            logger.exception("Failed to send password reset email for user_id=%s", user.pk)
                            email_sent = False
                            delivery_failed = True

                    return render(request, 'accounts/password_reset_sent.html', {
                        'user_found': user,
                        'email_sent': email_sent,
                        'delivery_failed': delivery_failed,
                        'no_email_on_file': no_email_on_file,
                        'reset_url': reset_url if settings.DEBUG else None,
                        'recipient_masked': _mask_email(recipient) if recipient else None,
                        'matched_school': matched_school or user.school,
                        'school_slug': school_slug or (user.school.slug if user.school else None),
                        'login_role': _resolve_login_role_param(user),
                    })
            else:
                return render(request, 'accounts/password_reset_sent.html', {
                    'user_found': None,
                    'email_sent': False,
                    'delivery_failed': False,
                    'no_email_on_file': False,
                    'reset_url': None,
                    'matched_school': matched_school,
                    'school_slug': school_slug,
                })

    return render(request, 'accounts/password_reset_request.html', {
        'error_message': error_message,
        'matched_school': matched_school,
        'school_slug': school_slug,
    })


def password_reset_confirm(request, uidb64, token):
    """
    Validates token and updates user password.
    """
    user = None
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    token_valid = bool(user and default_token_generator.check_token(user, token))
    school_slug = user.school.slug if (user and user.school) else None

    if not token_valid:
        return render(request, 'accounts/password_reset_invalid.html', {
            'school_slug': school_slug,
        })

    form_error = None
    login_role = _resolve_login_role_param(user)
    if request.method == 'POST':
        p1 = request.POST.get('password1', '').strip()
        p2 = request.POST.get('password2', '').strip()

        if not p1 or not p2:
            form_error = "Please fill in both password fields."
        elif p1 != p2:
            form_error = "Passwords do not match. Please verify and retype."
        elif len(p1) < 8:
            form_error = "Password must be at least 8 characters long."
        else:
            user.set_password(p1)
            user.initial_password = None
            user.must_change_password = False
            user.save()

            messages.success(
                request,
                f"Password updated successfully for @{user.username}! You can now sign in with your new password."
            )
            if school_slug:
                login_url = reverse('school_login', kwargs={'slug': school_slug})
            else:
                login_url = reverse('login')
            return redirect(f"{login_url}?role={login_role}")

    return render(request, 'accounts/password_reset_confirm.html', {
        'user_to_reset': user,
        'form_error': form_error,
        'uidb64': uidb64,
        'token': token,
        'school_slug': school_slug,
        'login_role': login_role,
    })


