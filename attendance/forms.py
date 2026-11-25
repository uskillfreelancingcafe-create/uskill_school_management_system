from django import forms
from django.utils import timezone
from core.models import AcademicSession, get_tenant_school_filter
from core.middleware import get_current_school
from academics.models import ClassLevel, Section
from staff.models import Department

class StudentAttendanceFilterForm(forms.Form):
    date = forms.DateField(
        initial=timezone.now().date,
        widget=forms.DateInput(attrs={'type': 'date'}),
        required=True
    )
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.none(),
        empty_label="Select Session",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        empty_label="Select Class",
        required=True
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.none(),
        empty_label="Select Section",
        required=True
    )

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.filter(class_level__in=self.fields['class_level'].queryset).order_by('name')
        else:
            self.fields['session'].queryset = AcademicSession.objects.all().order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.all().order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.all().order_by('name')


class StudentAttendanceReportFilterForm(forms.Form):
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.none(),
        empty_label="Select Session",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        empty_label="Select Class",
        required=True
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.none(),
        empty_label="Select Section",
        required=True
    )

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.filter(class_level__in=self.fields['class_level'].queryset).order_by('name')
        else:
            self.fields['session'].queryset = AcademicSession.objects.all().order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.all().order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.all().order_by('name')


class StaffAttendanceFilterForm(forms.Form):
    date = forms.DateField(
        initial=timezone.now().date,
        widget=forms.DateInput(attrs={'type': 'date'}),
        required=True
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.none(),
        empty_label="All Departments",
        required=False
    )

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['department'].queryset = Department.objects.filter(get_tenant_school_filter(school)).order_by('name')
        else:
            self.fields['department'].queryset = Department.objects.all().order_by('name')
