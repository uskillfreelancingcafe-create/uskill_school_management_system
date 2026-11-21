from django import forms
from django.contrib.auth import get_user_model
from .models import Department, Designation, StaffProfile

User = get_user_model()

class StaffUserForm(forms.ModelForm):
    password = forms.CharField(widget=forms.PasswordInput, required=True, help_text="Temporary login password")

    class Meta:
        model = User
        fields = ['first_name', 'last_name', 'username', 'email', 'role', 'phone_number', 'password']
        help_texts = {
            'role': 'Select Teacher, Accountant, or Admin role',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Exclude Student and Parent from staff creation
        self.fields['role'].choices = [
            (User.Role.TEACHER, 'Teacher'),
            (User.Role.ACCOUNTANT, 'Accountant'),
            (User.Role.ADMIN, 'Admin / Principal'),
        ]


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
