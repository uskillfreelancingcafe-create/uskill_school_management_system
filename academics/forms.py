from django import forms
from .models import ClassLevel, Section, Subject, ClassSubject

class ClassLevelForm(forms.ModelForm):
    class Meta:
        model = ClassLevel
        fields = ['name', 'numeric_order']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Grade 10 or Class 6'}),
            'numeric_order': forms.NumberInput(attrs={'placeholder': 'e.g. 10'}),
        }


class SectionForm(forms.ModelForm):
    class Meta:
        model = Section
        fields = ['class_level', 'name', 'capacity']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. A, B, or Rose'}),
            'capacity': forms.NumberInput(attrs={'placeholder': 'e.g. 40'}),
        }


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ['name', 'code', 'is_optional']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. Mathematics'}),
            'code': forms.TextInput(attrs={'placeholder': 'e.g. MATH101'}),
        }


class ClassSubjectForm(forms.ModelForm):
    class Meta:
        model = ClassSubject
        fields = ['class_level', 'section', 'subject', 'teacher']
