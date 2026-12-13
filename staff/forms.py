from django import forms
from django.contrib.auth import get_user_model
from .models import Department, Designation, StaffProfile

User = get_user_model()

class StaffUserForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput,
        required=False,
        help_text="Leave blank to auto-generate a random, secure password"
    )

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'username', 'email', 'role', 'phone_number', 'profile_picture']
        labels = {
            'profile_picture': 'Staff Photo (Optional)',
        }
        widgets = {
            'profile_picture': forms.FileInput(attrs={'accept': 'image/*', 'id': 'id_staff_photo_input'}),
        }
        help_texts = {
            'role': 'Select Teacher (default), Accountant, or Admin / Principal',
            'profile_picture': 'Upload a JPG, PNG, or WEBP headshot for the staff directory and profile.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Exclude Student and Parent from staff creation
        self.fields['role'].choices = [
            (User.Role.TEACHER, 'Teacher'),
            (User.Role.ACCOUNTANT, 'Accountant'),
            (User.Role.ADMIN, 'Admin / Principal'),
        ]
        if not (self.instance and self.instance.pk):
            self.fields['role'].initial = User.Role.TEACHER
        if self.instance and self.instance.pk:
            self.fields['password'].help_text = "Leave blank to keep existing password"


class StaffProfileForm(forms.ModelForm):
    class Meta:
        model = StaffProfile
        fields = [
            'employee_id', 'department', 'designation', 'gender',
            'date_of_birth', 'date_of_joining', 'qualification',
            'basic_salary', 'emergency_contact', 'is_active'
        ]
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'date_of_joining': forms.DateInput(attrs={'type': 'date'}),
            'employee_id': forms.TextInput(attrs={'placeholder': 'e.g. EMP-003'}),
            'qualification': forms.TextInput(attrs={'placeholder': 'e.g. M.Sc in Mathematics, B.Ed'}),
            'basic_salary': forms.NumberInput(attrs={'placeholder': 'Monthly base salary'}),
            'emergency_contact': forms.TextInput(attrs={'placeholder': 'Contact phone number'}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            from core.models import get_tenant_school_filter
            self.fields['department'].queryset = Department.objects.filter(get_tenant_school_filter(school)).order_by('name')
            self.fields['designation'].queryset = Designation.objects.filter(get_tenant_school_filter(school)).order_by('title')


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ['name', 'description']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Science, Mathematics'}),
            'description': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Optional description'}),
        }


class DesignationForm(forms.ModelForm):
    class Meta:
        model = Designation
        fields = ['title', 'department']
        widgets = {
            'title': forms.TextInput(attrs={'placeholder': 'e.g. Senior Lecturer, Headmaster'}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            from core.models import get_tenant_school_filter
            self.fields['department'].queryset = Department.objects.filter(get_tenant_school_filter(school)).order_by('name')
