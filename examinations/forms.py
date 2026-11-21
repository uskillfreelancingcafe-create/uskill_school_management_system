from django import forms
from .models import Exam
from academics.models import ClassLevel, Section, Subject

class MarksFilterForm(forms.Form):
    """Filter form to select which exam, class, section, and subject to enter marks for"""
    exam = forms.ModelChoiceField(queryset=Exam.objects.all(), empty_label="Select Exam", required=True)
    class_level = forms.ModelChoiceField(queryset=ClassLevel.objects.all(), empty_label="Select Class", required=True)
    section = forms.ModelChoiceField(queryset=Section.objects.all(), empty_label="Select Section", required=True)
    subject = forms.ModelChoiceField(queryset=Subject.objects.all(), empty_label="Select Subject", required=True)


class TabulationFilterForm(forms.Form):
    """Filter form to select exam, class, and section for class-wide results and tabulation"""
    exam = forms.ModelChoiceField(queryset=Exam.objects.all(), empty_label="Select Exam", required=True)
    class_level = forms.ModelChoiceField(queryset=ClassLevel.objects.all(), empty_label="Select Class", required=True)
    section = forms.ModelChoiceField(queryset=Section.objects.all(), empty_label="Select Section", required=True)
