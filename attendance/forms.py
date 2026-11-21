from django import forms
from django.utils import timezone
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from staff.models import Department

class StudentAttendanceFilterForm(forms.Form):
    date = forms.DateField(
        initial=timezone.now().date,
        widget=forms.DateInput(attrs={'type': 'date'}),
        required=True
    )
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.all(),
        empty_label="Select Session",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all(),
        empty_label="Select Class",
        required=True
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        empty_label="Select Section",
        required=True
    )


class StudentAttendanceReportFilterForm(forms.Form):
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.all(),
        empty_label="Select Session",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all(),
        empty_label="Select Class",
        required=True
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        empty_label="Select Section",
        required=True
    )


class StaffAttendanceFilterForm(forms.Form):
    date = forms.DateField(
        initial=timezone.now().date,
        widget=forms.DateInput(attrs={'type': 'date'}),
        required=True
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.all(),
        empty_label="All Departments",
        required=False
    )
