from django import forms
from core.models import AcademicSession
from .models import Exam
from academics.models import ClassLevel, Section, Subject

class MarksFilterForm(forms.Form):
    """Filter form to select session, exam, class, section, and subject for quick mark entry"""
    session = forms.ModelChoiceField(
        queryset=AcademicSession.objects.all().order_by('-start_date'),
        empty_label="Select Session",
        required=True
    )
    exam = forms.ModelChoiceField(
        queryset=Exam.objects.all().order_by('-start_date'),
        empty_label="Select Exam Term",
        required=True
    )
    class_level = forms.ModelChoiceField(
        queryset=ClassLevel.objects.all().order_by('numeric_order'),
        empty_label="Select Class",
        required=True
    )
    section = forms.ModelChoiceField(
        queryset=Section.objects.all(),
        empty_label="All Sections",
        required=False
    )
    subject = forms.ModelChoiceField(
        queryset=Subject.objects.all().order_by('name'),
        empty_label="Select Subject",
        required=True
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        curr = AcademicSession.objects.filter(is_current=True).first()
        if curr and not self.is_bound:
            self.fields['session'].initial = curr

        # Customize subject label to include mark breakdown
        self.fields['subject'].label_from_instance = lambda obj: f"{obj.name} ({obj.breakdown_display})"

        if self.is_bound or 'session' in self.initial:
            session_id = self.data.get('session') or (self.initial.get('session').id if hasattr(self.initial.get('session'), 'id') else None)
            if session_id:
                self.fields['exam'].queryset = Exam.objects.filter(session_id=session_id).order_by('-start_date')

        if self.is_bound:
            class_id = self.data.get('class_level')
            if class_id:
                self.fields['section'].queryset = Section.objects.filter(class_level_id=class_id)
                # Filter subjects that belong to this class
                self.fields['subject'].queryset = Subject.objects.filter(classes__id=class_id).order_by('name')
                if not self.fields['subject'].queryset.exists():
                    self.fields['subject'].queryset = Subject.objects.all().order_by('name')


class TabulationFilterForm(forms.Form):
    """Filter form to select exam, class, and section for class-wide results and tabulation"""
    exam = forms.ModelChoiceField(queryset=Exam.objects.all(), empty_label="Select Exam", required=True)
    class_level = forms.ModelChoiceField(queryset=ClassLevel.objects.all(), empty_label="Select Class", required=True)
    section = forms.ModelChoiceField(queryset=Section.objects.all(), empty_label="Select Section", required=True)

