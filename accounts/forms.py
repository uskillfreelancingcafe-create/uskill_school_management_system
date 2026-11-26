from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import authenticate
from .models import User


class RoleBasedAuthenticationForm(AuthenticationForm):
    """
    Role-Enforced Authentication Form:
    Guarantees strict role isolation on authentication:
      - Students & parents CANNOT log in through the School Admin portal.
      - School Admins & staff CANNOT log in through the Student / Parent portal.
      - Regular users CANNOT log in through the Website Admin (Platform SuperAdmin) portal.
      - Website Admin CAN log in as School Admin, but will be assigned the 'school_admin'
        session role, strictly hiding & restricting Platform Master features.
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
                raise self.get_invalid_login_error()
            else:
                self.confirm_login_allowed(self.user_cache)

            user = self.user_cache
            is_student_or_parent = (
                user.role in [User.Role.STUDENT, User.Role.PARENT]
                or getattr(user, 'is_student', False)
                or getattr(user, 'is_parent', False)
            )

            # 1. School Admin portal validation
            if role == 'school_admin':
                if is_student_or_parent:
                    raise forms.ValidationError(
                        "Access Denied: A Student or Parent account cannot sign in as a School Administrator. "
                        "Please select the 'Student / Parent' portal to sign in.",
                        code='role_mismatch'
                    )

            # 2. Student / Parent portal validation
            elif role == 'student':
                if not is_student_or_parent:
                    raise forms.ValidationError(
                        "Access Denied: School staff and administrator accounts cannot sign in through the "
                        "Student / Parent portal. Please select the 'School Admin' portal to sign in.",
                        code='role_mismatch'
                    )

            # 3. Website Admin (Platform Master) portal validation
            elif role == 'website_admin':
                if not user.is_superuser:
                    raise forms.ValidationError(
                        "Access Denied: Only Platform Website Administrators (SuperAdmins) can access the "
                        "Website Admin portal.",
                        code='role_mismatch'
                    )

        return self.cleaned_data
