from django import forms
from django.utils import timezone
from .models import SchoolSetting, AcademicSession, AcademicTerm, Notice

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


class NoticeForm(forms.ModelForm):
    published_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        initial=timezone.localdate
    )

    class Meta:
        model = Notice
        fields = ['title', 'category', 'published_date', 'is_pinned', 'is_active', 'file_attachment', 'content']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Annual Sports Day 2026 Schedule'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'is_pinned': forms.CheckboxInput(attrs={'class': 'form-check-input', 'role': 'switch'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input', 'role': 'switch'}),
            'file_attachment': forms.FileInput(attrs={'class': 'form-control'}),
            'content': forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'placeholder': 'Write the detailed notice circular content...'}),
        }

    def clean_published_date(self):
        val = self.cleaned_data.get('published_date')
        if not val:
            return timezone.localdate()
        return val

