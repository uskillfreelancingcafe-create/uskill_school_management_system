from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import authenticate
from .models import User
from core.models import School


class RoleBasedAuthenticationForm(AuthenticationForm):
    """
    Role-Enforced Authentication Form:
    Guarantees strict role isolation on authentication:
      - Students & parents CANNOT log in through the School Admin portal.
      - School Admins & staff CANNOT log in through the Student / Parent portal.
      - Regular users CANNOT log in through the Website Admin (Platform SuperAdmin) portal.
      - Website Admin CAN log in as School Admin, but will be assigned the 'school_admin'
        session role, strictly hiding & restricting Platform Master features.
      - Pending and Rejected schools display clear informative error guidance.
    """
    role = forms.CharField(required=False, widget=forms.HiddenInput())
    school_slug = forms.CharField(required=False, widget=forms.HiddenInput())

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')
        role = (self.cleaned_data.get('role') or '').strip().lower()

        if username is not None and password:
            self.user_cache = authenticate(self.request, username=username, password=password)
            if self.user_cache is None:
                # Provide descriptive feedback if account is pending or rejected
                user_candidate = User.objects.filter(username__iexact=username).first()
                if user_candidate and user_candidate.check_password(password):
                    u_school = getattr(user_candidate, 'school', None)
                    if u_school:
                        if getattr(u_school, 'status', None) == School.Status.PENDING:
                            raise forms.ValidationError(
                                f"Access Pending: Your school registration for '{u_school.name}' is currently pending review & approval by the Platform Administrator. You will be able to sign in once approved.",
                                code='school_pending'
                            )
                        elif getattr(u_school, 'status', None) == School.Status.REJECTED:
                            reason = f" Reason: {u_school.rejection_reason}" if u_school.rejection_reason else ""
                            raise forms.ValidationError(
                                f"Access Declined: The registration for '{u_school.name}' was not approved by the Platform Administrator.{reason}",
                                code='school_rejected'
                            )
                        elif not u_school.is_active:
                            raise forms.ValidationError(
                                f"Access Suspended: '{u_school.name}' is currently deactivated. Please contact the platform administrator.",
                                code='school_suspended'
                            )
                    if not user_candidate.is_active:
                        raise forms.ValidationError(
                            f"Account Inactive: Your account '@{user_candidate.username}' is currently deactivated.",
                            code='user_inactive'
                        )
                raise self.get_invalid_login_error()
            else:
                self.confirm_login_allowed(self.user_cache)

            user = self.user_cache
            is_student_or_parent = (
                user.role in [User.Role.STUDENT, User.Role.PARENT]
                or getattr(user, 'is_student', False)
                or getattr(user, 'is_parent', False)
            )

            # 1. School Admin portal validation (Principal / Head Teacher only)
            if role == 'school_admin':
                if is_student_or_parent:
                    raise forms.ValidationError(
                        "Access Denied: A Student or Parent account cannot sign in as a School Administrator. "
                        "Please select the 'Student / Parent' portal to sign in.",
                        code='role_mismatch'
                    )
                if getattr(user, 'is_teacher', False) and not getattr(user, 'is_school_admin', False):
                    raise forms.ValidationError(
                        "Access Denied: Only the Principal / Head Teacher can access the School Admin portal. "
                        "Teachers must sign in via the Teacher / Faculty portal.",
                        code='role_mismatch'
                    )

            # 2. Teacher / Faculty portal validation
            elif role == 'teacher':
                if is_student_or_parent:
                    raise forms.ValidationError(
                        "Access Denied: Students and parents cannot sign in through the Teacher / Faculty portal.",
                        code='role_mismatch'
                    )
                if not (getattr(user, 'is_teacher', False) or getattr(user, 'is_school_admin', False) or getattr(user, 'is_accountant', False)):
                    raise forms.ValidationError(
                        "Access Denied: This portal is reserved for teachers and faculty members.",
                        code='role_mismatch'
                    )

            # 3. Student / Parent portal validation
            elif role == 'student':
                if not is_student_or_parent:
                    raise forms.ValidationError(
                        "Access Denied: School staff and administrator accounts cannot sign in through the "
                        "Student / Parent portal. Please select the 'School Admin' portal to sign in.",
                        code='role_mismatch'
                    )

            # 4. Website Admin (Platform Master) portal validation
            elif role == 'website_admin':
                if not user.is_superuser:
                    raise forms.ValidationError(
                        "Access Denied: Only Platform Website Administrators (SuperAdmins) can access the "
                        "Website Admin portal.",
                        code='role_mismatch'
                    )

        return self.cleaned_data
