from functools import wraps
from django.shortcuts import redirect
from django.contrib import messages

def role_required(allowed_roles):
    """
    Restricts access to users whose role is in allowed_roles.
    Superusers automatically bypass checks.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect('login')
            if request.user.is_superuser or request.user.role in allowed_roles:
                return view_func(request, *args, **kwargs)
            
            messages.error(request, "Permission denied: Access denied. You do not have permission to view that section.")
            if getattr(request.user, 'is_student', False) or getattr(request.user, 'is_parent', False):
                return redirect('student_portal')
            if getattr(request.user, 'is_teacher', False) and not getattr(request.user, 'is_school_admin', False):
                return redirect('teacher_portal')
            return redirect('dashboard')
        return _wrapped_view
    return decorator


def admin_required(view_func):
    return role_required(['ADMIN'])(view_func)


def teacher_required(view_func):
    return role_required(['ADMIN', 'TEACHER'])(view_func)


def accountant_required(view_func):
    return role_required(['ADMIN', 'ACCOUNTANT'])(view_func)


def staff_required(view_func):
    return role_required(['ADMIN', 'TEACHER', 'ACCOUNTANT'])(view_func)
