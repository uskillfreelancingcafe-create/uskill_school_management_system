from django import forms
from .models import SchoolSetting, AcademicSession, AcademicTerm

class SchoolSettingForm(forms.ModelForm):
    class Meta:
        model = SchoolSetting
        fields = ['school_name', 'school_motto', 'address', 'phone', 'email', 'logo']
        widgets = {
            'school_name': forms.TextInput(attrs={'placeholder': 'e.g. EduManage Academy'}),
            'school_motto': forms.TextInput(attrs={'placeholder': 'e.g. Excellence & Integrity'}),
            'address': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Campus address...'}),
            'phone': forms.TextInput(attrs={'placeholder': '+1 234 567 8900'}),
            'email': forms.EmailInput(attrs={'placeholder': 'info@school.edu'}),
        }


class AcademicSessionForm(forms.ModelForm):
    class Meta:
        model = AcademicSession
        fields = ['name', 'start_date', 'end_date', 'is_current']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. 2026-2027'}),
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }


class AcademicTermForm(forms.ModelForm):
    class Meta:
        model = AcademicTerm
        fields = ['session', 'name', 'is_current']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. First Term / Fall Semester'}),
        }
