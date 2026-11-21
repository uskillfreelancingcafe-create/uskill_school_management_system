from django import forms
from .models import Student, StudentEnrollment
from core.models import AcademicSession
from academics.models import ClassLevel, Section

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
        # Pre-select current academic session if available
        current_session = AcademicSession.objects.filter(is_current=True).first()
        if current_session:
            self.fields['session'].initial = current_session