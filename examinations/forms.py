from django import forms
from core.models import AcademicSession, AcademicTerm, get_tenant_school_filter
from core.middleware import get_current_school
from .models import Exam
from academics.models import ClassLevel, Section, Subject


class ExamForm(forms.ModelForm):
    class Meta:
        model = Exam
        fields = ['name', 'session', 'term', 'start_date', 'end_date', 'is_published']
        widgets = {
            'name': forms.TextInput(attrs={
                'placeholder': 'e.g. First Term Examination 2026',
                'class': 'form-control',
            }),
            'start_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'),
            'end_date': forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d'),
            'is_published': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'name': 'Examination Title',
            'session': 'Academic Session',
            'term': 'Academic Term (Optional)',
            'start_date': 'Start Date',
            'end_date': 'End Date',
            'is_published': 'Publish Results Immediately',
        }
        help_texts = {
            'name': 'Full name or title of the examination event.',
            'is_published': 'If enabled, students and parents can view published marks and report cards.',
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['term'].queryset = AcademicTerm.objects.filter(get_tenant_school_filter(school, prefix='session__')).select_related('session').order_by('name')
        else:
            self.fields['session'].queryset = AcademicSession.objects.all().order_by('-start_date')
            self.fields['term'].queryset = AcademicTerm.objects.all().select_related('session').order_by('name')

        self.fields['session'].empty_label = "Select Academic Session"
        self.fields['term'].empty_label = "Select Term (Optional)"
        self.fields['term'].required = False

        if not self.instance.pk and not self.is_bound:
            curr_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
            if curr_session:
                self.fields['session'].initial = curr_session

    def clean(self):
        cleaned_data = super().clean()
        start_date = cleaned_data.get('start_date')
        end_date = cleaned_data.get('end_date')
        session = cleaned_data.get('session')
        term = cleaned_data.get('term')

        if start_date and end_date and end_date < start_date:
            self.add_error('end_date', "End date cannot be earlier than start date.")

        if session and term and term.session_id != session.id:
            self.add_error('term', f"The selected term '{term.name}' does not belong to session '{session.name}'.")

        return cleaned_data


GROUP_CHOICES = [
    ('', 'All Groups'),
    ('Science', 'Science'),
    ('Humanities', 'Humanities'),
    ('Business Studies', 'Business Studies'),
]


class MarksFilterForm(forms.Form):
    """Filter form to select session, exam, class, group, section, and subject for quick mark entry"""
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.none(),
        empty_label="Select Session",
        required=True
    )
    exam = forms.ModelChoiceField(
        queryset=Exam.objects.none(),
        empty_label="Select Exam Term",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.none(),
        empty_label="Select Class",
        required=True
    )
    group = forms.ChoiceField(
        choices=GROUP_CHOICES,
        required=False,
        label="Group",
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_group'})
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.none(),
        empty_label="All Sections",
        required=False
    )
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.none(),
        empty_label="Select Subject",
        required=True
    )

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)

        if school:
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['exam'].queryset = Exam.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.filter(class_level__in=self.fields['class_level'].queryset)
            self.fields['subject'].queryset = Subject.objects.filter(get_tenant_school_filter(school)).order_by('name')
        else:
            self.fields['session'].queryset = AcademicSession.objects.all().order_by('-start_date')
            self.fields['exam'].queryset = Exam.objects.all().order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.all().order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.all()
            self.fields['subject'].queryset = Subject.objects.all().order_by('name')

        curr = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
        if curr and not self.is_bound and 'session' not in self.initial:
            self.fields['session'].initial = curr

        # Customize subject label to include mark breakdown
        self.fields['subject'].label_from_instance = lambda obj: f"{obj.name} ({obj.breakdown_display})"

        # Dynamic session -> exam queryset
        session_id = None
        if self.is_bound:
            session_id = self.data.get('session')
        elif 'session' in self.initial:
            val = self.initial.get('session')
            session_id = val.id if hasattr(val, 'id') else val
        elif curr:
            session_id = curr.id

        if session_id:
            self.fields['exam'].queryset = Exam.objects.filter(get_tenant_school_filter(school), session_id=session_id).order_by('-start_date')

        # Dynamic class_level -> section and subject queryset
        class_id = None
        if self.is_bound:
            class_id = self.data.get('class_level')
        elif 'class_level' in self.initial:
            val = self.initial.get('class_level')
            class_id = val.id if hasattr(val, 'id') else val

        group = None
        if self.is_bound:
            group = self.data.get('group')
        elif 'group' in self.initial:
            group = self.initial.get('group')

        if class_id:
            self.fields['section'].queryset = Section.objects.filter(class_level_id=class_id).order_by('name')
            # Filter subjects strictly to those offered for this class
            offered_subjects = Subject.objects.filter(get_tenant_school_filter(school), classes__id=class_id).order_by('name')
            if not offered_subjects.exists():
                offered_subjects = Subject.objects.filter(get_tenant_school_filter(school)).order_by('name')

            cl_obj = ClassLevel.objects.filter(get_tenant_school_filter(school), id=class_id).first()
            has_groups = cl_obj.has_groups if cl_obj else False

            if has_groups:
                # If a specific group is chosen, filter subjects by group
                if group:
                    from django.db.models import Q
                    q_group = (
                        Q(group__isnull=True) |
                        Q(group='') |
                        Q(group__icontains='General') |
                        Q(group__icontains='Islam') |
                        Q(group__icontains='Hindu') |
                        Q(group__icontains='Religion') |
                        Q(group__icontains='Common')
                    )
                    if group == 'Science':
                        q_group |= Q(group__icontains='Science')
                    elif group == 'Humanities':
                        q_group |= Q(group__icontains='Humanities')
                    elif group == 'Business Studies':
                        q_group |= Q(group__icontains='Business')
                    offered_subjects = offered_subjects.filter(q_group)
            else:
                self.fields['group'].widget.attrs['disabled'] = True
                self.fields['group'].widget.attrs['title'] = "Groups apply only to Grades 9 & 10"
                if 'group' in self.initial:
                    self.initial['group'] = ''

            self.fields['subject'].queryset = offered_subjects
        else:
            if not self.is_bound:
                self.fields['subject'].empty_label = "Select Subject (Choose Class First)"
            self.fields['group'].widget.attrs['disabled'] = True
            self.fields['group'].widget.attrs['title'] = "Select a Class (Grades 9 & 10 only)"

    def clean(self):
        cleaned_data = super().clean()
        class_level = cleaned_data.get('class_level')
        group = cleaned_data.get('group')
        subject = cleaned_data.get('subject')

        if class_level and subject:
            if class_level.offered_subjects.exists():
                if not class_level.offered_subjects.filter(id=subject.id).exists():
                    self.add_error('subject', f"'{subject.name}' is not an offered subject for {class_level.name}.")

            if not class_level.has_groups:
                cleaned_data['group'] = ''
            elif group:
                s_grp = (subject.group or '').lower()
                is_general = any(k in s_grp for k in ['general', 'islam', 'hindu', 'common', 'compulsory', 'religion']) or not s_grp
                grp_match = False
                if is_general:
                    grp_match = True
                elif group == 'Science' and 'science' in s_grp:
                    grp_match = True
                elif group == 'Humanities' and 'humanities' in s_grp:
                    grp_match = True
                elif group == 'Business Studies' and 'business' in s_grp:
                    grp_match = True

                if not grp_match:
                    self.add_error('subject', f"'{subject.name}' does not belong to the '{group}' group in {class_level.name}.")

        return cleaned_data


class TabulationFilterForm(forms.Form):
    """Filter form to select exam, class, and section for class-wide results and tabulation"""
    exam = forms.ModelChoiceField(queryset=Exam.objects.none(), empty_label="Select Exam", required=True)
    class_level = forms.ModelChoiceField(queryset=ClassLevel.objects.none(), empty_label="Select Class", required=True)
    section = forms.ModelChoiceField(queryset=Section.objects.none(), empty_label="Select Section", required=True)

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['exam'].queryset = Exam.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.filter(class_level__in=self.fields['class_level'].queryset)
        else:
            self.fields['exam'].queryset = Exam.objects.all().order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.all().order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.all()

    def clean(self):
        cleaned_data = super().clean()
        class_level = cleaned_data.get('class_level')
        section = cleaned_data.get('section')
        if class_level and section and section.class_level_id != class_level.id:
            matching_sec = Section.objects.filter(class_level=class_level, name=section.name).first()
            if matching_sec:
                cleaned_data['section'] = matching_sec
            else:
                first_sec = Section.objects.filter(class_level=class_level).first()
                if first_sec:
                    cleaned_data['section'] = first_sec
        return cleaned_data


class ResultSheetFilterForm(forms.Form):
    """Filter form to select exam, class, section, and optional group/status for official result gazette"""
    STATUS_CHOICES = [
        ('', 'All Status'),
        ('passed', 'Passed Only'),
        ('failed', 'Failed Only'),
    ]
    GROUP_CHOICES = [
        ('', 'All Groups'),
        ('Science', 'Science'),
        ('Humanities', 'Humanities'),
        ('Business Studies', 'Business Studies'),
        ('General', 'General'),
    ]

    exam = forms.ModelChoiceField(queryset=Exam.objects.none(), empty_label="Select Exam", required=True)
    class_level = forms.ModelChoiceField(queryset=ClassLevel.objects.none(), empty_label="Select Class", required=True)
    section = forms.ModelChoiceField(queryset=Section.objects.none(), empty_label="All Sections", required=False)
    group = forms.ChoiceField(choices=GROUP_CHOICES, required=False)
    status = forms.ChoiceField(choices=STATUS_CHOICES, required=False)

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['exam'].queryset = Exam.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.filter(class_level__in=self.fields['class_level'].queryset)
        else:
            self.fields['exam'].queryset = Exam.objects.all().order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.all().order_by('numeric_order')
            self.fields['section'].queryset = Section.objects.all()

    def clean(self):
        cleaned_data = super().clean()
        class_level = cleaned_data.get('class_level')
        section = cleaned_data.get('section')
        if class_level and section and section.class_level_id != class_level.id:
            matching_sec = Section.objects.filter(class_level=class_level, name=section.name).first()
            cleaned_data['section'] = matching_sec
        return cleaned_data
