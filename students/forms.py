from django import forms
from .models import Student, StudentEnrollment
from core.models import AcademicSession
from academics.models import ClassLevel, Section, Subject
from .utils import (
    generate_next_admission_number,
    get_default_fourth_subject,
    get_optional_fourth_subjects,
    is_senior_group_class,
    resolve_fourth_subject,
)


def _configure_fourth_subject_field(form, school):
    from core.models import get_tenant_school_filter
    form.fields['fourth_subject'].queryset = Subject.objects.filter(
        get_tenant_school_filter(school),
        is_optional=True
    ).order_by('code', 'name')


def _apply_group_and_fourth_subject_rules(form, cleaned_data, school):
    class_level = cleaned_data.get('class_level')
    group = (cleaned_data.get('group') or '').strip() or None
    fourth_subject = cleaned_data.get('fourth_subject')

    if not is_senior_group_class(class_level):
        cleaned_data['group'] = None
        cleaned_data['fourth_subject'] = None
        return

    cleaned_data['group'] = group
    if not group:
        cleaned_data['fourth_subject'] = None
        return

    if fourth_subject:
        resolved, err = resolve_fourth_subject(
            school=school, class_level=class_level, group=group, raw_value=fourth_subject
        )
        if err:
            form.add_error('fourth_subject', err)
        else:
            cleaned_data['fourth_subject'] = resolved
    else:
        options = get_optional_fourth_subjects(school=school, class_level=class_level, group=group)
        if options:
            default_sub = get_default_fourth_subject(school=school, class_level=class_level, group=group)
            if default_sub:
                cleaned_data['fourth_subject'] = default_sub
            else:
                form.add_error(
                    'fourth_subject',
                    "Please select an optional 4th subject (Higher Mathematics or Agriculture) for Science group."
                )

class StudentAdmissionForm(forms.ModelForm):
    # Additional fields to enroll the student at the same time
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.all(),
        required=True,
        empty_label="Select Academic Session"
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all(),
        required=True,
        empty_label="Select Class / Grade"
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        required=True,
        empty_label="Select Section"
    )
    roll_number = forms.IntegerField(
        required=True,
        min_value=1,
        help_text="Roll number for this class"
    )
    group = forms.ChoiceField(
        choices=[('', 'Select Academic Group (Grades 9 & 10)')] + StudentEnrollment.GROUP_CHOICES,
        required=False,
        help_text="Academic group for Grades 9 & 10 (Science, Humanities, Business Studies)"
    )
    fourth_subject = forms.ModelChoiceField(
        queryset=Subject.objects.none(),
        required=False,
        empty_label="Select 4th Subject (Grades 9 & 10)",
        label="4th Subject (Optional)",
        help_text="Science: Higher Mathematics or Agriculture. Humanities / Business Studies: Agriculture."
    )

    class Meta:
        model = Student
        fields = [
            'admission_number', 'first_name', 'last_name', 'gender',
            'date_of_birth', 'blood_group', 'religion', 'privilege', 'photo',
            'parent_name', 'parent_phone', 'parent_email', 'parent_relation',
            'address'
        ]
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'address': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, school=None, **kwargs):
        from core.middleware import get_current_school
        from core.models import get_tenant_school_filter

        if school is None:
            school = get_current_school()
        self.school = school

        super().__init__(*args, **kwargs)

        if self.school:
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(self.school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(self.school)).order_by('numeric_order')
        from academics.utils import configure_section_field
        configure_section_field(self, school=self.school)
        _configure_fourth_subject_field(self, self.school)

        self.fields['admission_number'].required = False
        self.fields['admission_number'].help_text = "Leave blank to auto-generate (e.g. 20268001) or enter manually."
        self.fields['admission_number'].widget.attrs.update({
            'placeholder': 'Auto-generated e.g. 20268001',
            'id': 'id_admission_number'
        })
        self.fields['privilege'].required = False
        self.fields['privilege'].initial = 'REGULAR'
        self.fields['date_of_birth'].required = False
        self.fields['date_of_birth'].widget = forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d')
        # Pre-select current academic session if available
        current_session = AcademicSession.objects.filter(get_tenant_school_filter(self.school), is_current=True).first()
        if not current_session and self.school:
            current_session = AcademicSession.objects.filter(get_tenant_school_filter(self.school)).first()
        if current_session:
            self.fields['session'].initial = current_session
            classes = self.fields['class_level'].queryset
            self.fields['class_level'].choices = [
                ('', 'Select Class / Grade')
            ] + [
                (cl.id, f"{cl.name} ({StudentEnrollment.objects.filter(session=current_session, class_level=cl).count()} enrolled)")
                for cl in classes
            ]

    def clean_privilege(self):
        priv = self.cleaned_data.get('privilege')
        return priv or 'REGULAR'

    def clean(self):
        cleaned_data = super().clean()
        adm_no = cleaned_data.get('admission_number')
        if not adm_no:
            session = cleaned_data.get('session')
            class_level = cleaned_data.get('class_level')
            auto_adm = generate_next_admission_number(class_level=class_level, session=session, school=self.school)
            cleaned_data['admission_number'] = auto_adm
            self.cleaned_data['admission_number'] = auto_adm
        _apply_group_and_fourth_subject_rules(self, cleaned_data, self.school)
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        if hasattr(self, 'school') and self.school and not instance.school_id:
            instance.school = self.school
        if not instance.admission_number:
            instance.admission_number = self.cleaned_data.get('admission_number')
        if commit:
            instance.save()
        return instance


class StudentEditForm(forms.ModelForm):
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.all().order_by('-start_date'),
        required=False,
        empty_label="Select Academic Session"
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all(),
        required=False,
        empty_label="Select Class / Grade"
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        required=False,
        empty_label="Select Section"
    )
    roll_number = forms.IntegerField(
        required=False,
        min_value=1,
        help_text="Roll number for this class & section"
    )
    group = forms.ChoiceField(
        choices=[('', 'Select Academic Group (Grades 9 & 10)')] + StudentEnrollment.GROUP_CHOICES,
        required=False,
        help_text="Academic group for Grades 9 & 10 (Science, Humanities, Business Studies)"
    )
    fourth_subject = forms.ModelChoiceField(
        queryset=Subject.objects.none(),
        required=False,
        empty_label="Select 4th Subject (Grades 9 & 10)",
        label="4th Subject (Optional)",
    )

    class Meta:
        model = Student
        fields = [
            'admission_number', 'first_name', 'last_name', 'gender',
            'date_of_birth', 'blood_group', 'religion', 'privilege', 'photo', 'is_active',
            'parent_name', 'parent_phone', 'parent_email', 'parent_relation',
            'address'
        ]
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'address': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, current_enrollment=None, school=None, **kwargs):
        self.current_enrollment = current_enrollment
        if school is None:
            if 'instance' in kwargs and getattr(kwargs['instance'], 'school', None):
                school = kwargs['instance'].school
            else:
                from core.middleware import get_current_school
                school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)

        if self.school:
            from core.models import get_tenant_school_filter
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(self.school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(self.school)).order_by('numeric_order')

        self.fields['admission_number'].help_text = "Unique permanent admission identifier (e.g. 20268001)."
        self.fields['is_active'].label = "Active Student Status"
        self.fields['is_active'].help_text = "Check if this student is currently active in the school."
        self.fields['privilege'].required = False
        self.fields['privilege'].initial = 'REGULAR'
        self.fields['date_of_birth'].required = False
        self.fields['date_of_birth'].widget = forms.DateInput(attrs={'type': 'date', 'class': 'form-control'}, format='%Y-%m-%d')

        # If not bound to POST and current_enrollment exists, pre-populate enrollment fields
        if not self.is_bound and self.current_enrollment:
            self.fields['session'].initial = self.current_enrollment.session
            self.fields['class_level'].initial = self.current_enrollment.class_level
            self.fields['section'].initial = self.current_enrollment.section
            self.fields['roll_number'].initial = self.current_enrollment.roll_number
            self.fields['group'].initial = self.current_enrollment.group
            self.fields['fourth_subject'].initial = self.current_enrollment.fourth_subject
        elif not self.is_bound and not self.current_enrollment:
            from core.models import get_tenant_school_filter
            curr_session = AcademicSession.objects.filter(get_tenant_school_filter(self.school), is_current=True).first()
            if curr_session:
                self.fields['session'].initial = curr_session

        from academics.utils import configure_section_field
        configure_section_field(self, school=self.school)
        _configure_fourth_subject_field(self, self.school)

    def clean_admission_number(self):
        adm_no = self.cleaned_data.get('admission_number', '').strip()
        if not adm_no and self.instance and self.instance.admission_number:
            return self.instance.admission_number
        if adm_no:
            exists = Student.objects.filter(admission_number=adm_no).exclude(pk=self.instance.pk).exists()
            if exists:
                raise forms.ValidationError(f"Admission number '{adm_no}' is already taken by another student.")
        return adm_no

    def clean_privilege(self):
        priv = self.cleaned_data.get('privilege')
        return priv or 'REGULAR'

    def clean(self):
        cleaned_data = super().clean()
        session = cleaned_data.get('session')
        class_level = cleaned_data.get('class_level')
        section = cleaned_data.get('section')
        roll = cleaned_data.get('roll_number')

        # If any enrollment field is provided, ensure all 4 are provided
        if any([session, class_level, section, roll]):
            if not session:
                self.add_error('session', "Academic session is required to update enrollment.")
            if not class_level:
                self.add_error('class_level', "Class / Grade is required to update enrollment.")
            if not section:
                self.add_error('section', "Section is required to update enrollment.")
            if not roll:
                self.add_error('roll_number', "Roll number is required to update enrollment.")

            if session and class_level and section and roll:
                if section.class_level_id != class_level.id:
                    self.add_error('section', f"Section '{section.name}' does not belong to {class_level.name}.")

                # Check if roll is already taken by another student in this session & section
                qs = StudentEnrollment.objects.filter(
                    session=session,
                    section=section,
                    roll_number=roll
                )
                if self.instance and self.instance.pk:
                    qs = qs.exclude(student=self.instance)
                if qs.exists():
                    conflict_st = qs.select_related('student').first().student
                    self.add_error('roll_number', f"Roll {roll} is already assigned to {conflict_st.full_name} in {class_level.name} - Section {section.name}.")

        _apply_group_and_fourth_subject_rules(self, cleaned_data, self.school)
        return cleaned_data

    def save(self, commit=True):
        student = super().save(commit=commit)
        session = self.cleaned_data.get('session')
        class_level = self.cleaned_data.get('class_level')
        section = self.cleaned_data.get('section')
        roll = self.cleaned_data.get('roll_number')
        group = self.cleaned_data.get('group') or None
        fourth_subject = self.cleaned_data.get('fourth_subject') or None

        if commit and session and class_level and section and roll:
            existing_enrollment = StudentEnrollment.objects.filter(
                student=student,
                session=session
            ).first()

            if existing_enrollment:
                existing_enrollment.class_level = class_level
                existing_enrollment.section = section
                existing_enrollment.roll_number = roll
                existing_enrollment.group = group
                existing_enrollment.fourth_subject = fourth_subject
                existing_enrollment.save()
            elif self.current_enrollment and self.current_enrollment.student == student and not StudentEnrollment.objects.filter(student=student, session=session).exists():
                self.current_enrollment.session = session
                self.current_enrollment.class_level = class_level
                self.current_enrollment.section = section
                self.current_enrollment.roll_number = roll
                self.current_enrollment.group = group
                self.current_enrollment.fourth_subject = fourth_subject
                self.current_enrollment.save()
            else:
                StudentEnrollment.objects.create(
                    student=student,
                    session=session,
                    class_level=class_level,
                    section=section,
                    roll_number=roll,
                    group=group,
                    fourth_subject=fourth_subject
                )

        return student
