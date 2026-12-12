from decimal import Decimal
from django import forms
from django.core.exceptions import ValidationError
from .models import ClassLevel, Section, Subject, ClassSubject, ClassPeriod, TimetableEntry

class ClassLevelForm(forms.ModelForm):
    absence_fine_per_day = forms.DecimalField(
        required=False,
        max_digits=10,
        decimal_places=2,
        min_value=Decimal('0.00'),
        initial=Decimal('30.00'),
        label='Absence Fine Per Day (৳)',
        help_text="Fine charged per absent day for students in this class (default ৳30.00). Set to 0.00 to disable.",
        widget=forms.NumberInput(attrs={'min': '0', 'step': '0.01', 'placeholder': '30.00'}),
    )

    class Meta:
        model = ClassLevel
        fields = ['name', 'numeric_order', 'absence_fine_per_day']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Grade 10 or Class 6'}),
            'numeric_order': forms.NumberInput(attrs={'placeholder': 'e.g. 10'}),
        }

    def clean_absence_fine_per_day(self):
        val = self.cleaned_data.get('absence_fine_per_day')
        if val is None:
            if self.instance and self.instance.pk and self.instance.absence_fine_per_day is not None:
                return self.instance.absence_fine_per_day
            return Decimal('30.00')
        if val < 0:
            raise ValidationError("Absence fine per day cannot be negative.")
        return val


class SectionForm(forms.ModelForm):
    class Meta:
        model = Section
        fields = ['class_level', 'name', 'capacity']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. A, B, or Rose'}),
            'capacity': forms.NumberInput(attrs={'placeholder': 'e.g. 40'}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        super().__init__(*args, **kwargs)
        if school:
            from core.models import get_tenant_school_filter
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'code', 'is_optional']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Mathematics'}),
            'code': forms.TextInput(attrs={'placeholder': 'e.g. 101 or 109'}),
        }


class ClassSubjectForm(forms.ModelForm):
    class Meta:
        model = ClassSubject
        fields = ['class_level', 'section', 'subject', 'teacher']

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        super().__init__(*args, **kwargs)
        if school:
            from core.models import get_tenant_school_filter
            from django.contrib.auth import get_user_model
            User = get_user_model()
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['subject'].queryset = Subject.objects.filter(get_tenant_school_filter(school)).order_by('name')
            self.fields['teacher'].queryset = User.objects.filter(get_tenant_school_filter(school), role='TEACHER').order_by('first_name', 'last_name')
        from .utils import configure_section_field
        configure_section_field(self, school=school)


class PromotionFilterForm(forms.Form):
    FAILED_ACTION_CHOICES = (
        ('RETAIN', 'Retain Failed Students in Current Class (Default)'),
        ('PROMOTE', 'Promote Failed Students (Grace / Trial Promotion)'),
        ('EXCLUDE', 'Exclude Failed Students from Transition'),
    )

    from_session = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        label="From Academic Session",
        empty_label="Select Current / Source Session",
        required=True
    )
    from_class = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all(),
        label="From Class / Grade",
        empty_label="Select Source Class",
        required=True
    )
    from_section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        label="From Section",
        empty_label="All Sections",
        required=False
    )
    to_session = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        label="To Academic Session",
        empty_label="Select Target / Next Session",
        required=True
    )
    to_class = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all(),
        label="Promote To Class",
        empty_label="Select Target Class",
        required=True
    )
    to_section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        label="Default Target Section",
        empty_label="Select Default Section (Optional)",
        required=False
    )
    failed_action = forms.ChoiceField(
        choices=FAILED_ACTION_CHOICES,
        initial='RETAIN',
        required=False,
        label="Policy for Failed Students",
        widget=forms.Select(attrs={'class': 'form-select'})
    )

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        super().__init__(*args, **kwargs)
        from core.models import AcademicSession, get_tenant_school_filter
        self.fields['from_session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
        self.fields['to_session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
        self.fields['from_class'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
        self.fields['to_class'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
        from .utils import configure_section_field
        configure_section_field(self, class_field_name='from_class', section_field_name='from_section', school=school)
        configure_section_field(self, class_field_name='to_class', section_field_name='to_section', school=school)

        # Set initial from_session to current session if available
        curr = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
        if curr and not self.is_bound:
            self.fields['from_session'].initial = curr

    def clean(self):
        cleaned_data = super().clean()
        from_session = cleaned_data.get('from_session')
        to_session = cleaned_data.get('to_session')
        if from_session and to_session and from_session == to_session:
            raise forms.ValidationError("Destination Academic Session must be different from Source Session.")
        return cleaned_data


class ClassPeriodForm(forms.ModelForm):
    class Meta:
        model = ClassPeriod
        fields = ['name', 'period_number', 'start_time', 'end_time', 'is_break']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Period 1, Recess'}),
            'period_number': forms.NumberInput(attrs={'placeholder': '1'}),
            'start_time': forms.TimeInput(attrs={'type': 'time'}),
            'end_time': forms.TimeInput(attrs={'type': 'time'}),
        }


class TimetableEntryForm(forms.ModelForm):
    class Meta:
        model = TimetableEntry
        fields = ['session', 'class_level', 'section', 'day_of_week', 'period', 'subject', 'teacher', 'room']
        widgets = {
            'room': forms.TextInput(attrs={'placeholder': 'e.g. Room 101, Science Lab'}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        super().__init__(*args, **kwargs)
        from core.models import AcademicSession, get_tenant_school_filter
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
        self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
        from .utils import configure_section_field
        configure_section_field(self, school=school)
        self.fields['period'].queryset = ClassPeriod.objects.filter(get_tenant_school_filter(school)).order_by('period_number')
        self.fields['subject'].queryset = Subject.objects.filter(get_tenant_school_filter(school)).order_by('name')
        self.fields['teacher'].queryset = User.objects.filter(get_tenant_school_filter(school), role='TEACHER').order_by('first_name', 'last_name')
        curr = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
        if curr and not self.is_bound:
            self.fields['session'].initial = curr


class TimetableFilterForm(forms.Form):
    session = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        label="Academic Session",
        empty_label="Select Session",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        label="Class / Grade",
        empty_label="Select Class",
        required=True
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.none(),
        label="Section",
        empty_label="Select Section",
        required=True
    )

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            from core.middleware import get_current_school
            school = get_current_school()
        super().__init__(*args, **kwargs)
        from core.models import AcademicSession, get_tenant_school_filter
        self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
        self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
        from .utils import configure_section_field
        configure_section_field(self, school=school)
        curr = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
        if curr and not self.is_bound:
            self.fields['session'].initial = curr
