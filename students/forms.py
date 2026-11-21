from django import forms
from .models import Student, StudentEnrollment
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from .utils import generate_next_admission_number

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

    class Meta:
        model = Student
        fields = [
            'admission_number', 'first_name', 'last_name', 'gender',
            'date_of_birth', 'blood_group', 'religion', 'photo',
            'parent_name', 'parent_phone', 'parent_email', 'parent_relation',
            'address'
        ]
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'address': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['admission_number'].required = False
        self.fields['admission_number'].help_text = "Leave blank to auto-generate (e.g. ADM-Year-Gradename-001) or enter manually."
        self.fields['admission_number'].widget.attrs.update({
            'placeholder': 'Auto-generated e.g. ADM-2026-Class6-001',
            'id': 'id_admission_number'
        })
        # Pre-select current academic session if available
        current_session = AcademicSession.objects.filter(is_current=True).first()
        if current_session:
            self.fields['session'].initial = current_session
            classes = ClassLevel.objects.all()
            self.fields['class_level'].choices = [
                ('', 'Select Class / Grade')
            ] + [
                (cl.id, f"{cl.name} ({StudentEnrollment.objects.filter(session=current_session, class_level=cl).count()} enrolled)")
                for cl in classes
            ]

    def clean(self):
        cleaned_data = super().clean()
        adm_no = cleaned_data.get('admission_number')
        if not adm_no:
            session = cleaned_data.get('session')
            class_level = cleaned_data.get('class_level')
            auto_adm = generate_next_admission_number(class_level=class_level, session=session)
            cleaned_data['admission_number'] = auto_adm
            self.cleaned_data['admission_number'] = auto_adm
        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        if not instance.admission_number:
            instance.admission_number = self.cleaned_data.get('admission_number')
        if commit:
            instance.save()
        return instance