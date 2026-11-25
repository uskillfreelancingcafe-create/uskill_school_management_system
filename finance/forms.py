from django import forms
from django.utils import timezone
from core.models import AcademicSession, get_tenant_school_filter
from core.middleware import get_current_school
from academics.models import ClassLevel
from students.models import Student
from staff.models import StaffProfile
from .models import FeeInvoice, FeePayment, Income, Expense, SalaryPayment, FeeStructure, FeeCategory, IncomeCategory, ExpenseCategory
from .services import get_fee_title_choices

class FeeInvoiceForm(forms.ModelForm):
    title = forms.ChoiceField(
        choices=[],
        widget=forms.Select(attrs={'class': 'form-select', 'id': 'id_fee_title_select'}),
        label="Fee Title",
        help_text="Select a standard school fee title or choose 'Other / Custom Fee Title...'",
        required=False,
    )
    custom_title = forms.CharField(
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Type custom fee title...', 'id': 'id_custom_title'}),
        label="Custom Fee Title"
    )

    class Meta:
        model = FeeInvoice
        fields = ['student', 'session', 'title', 'total_amount', 'due_date']
        widgets = {
            'due_date': forms.DateInput(attrs={'type': 'date', 'id': 'id_due_date'}),
            'total_amount': forms.NumberInput(attrs={'placeholder': '0.00', 'step': '0.01', 'id': 'id_total_amount'}),
            'student': forms.Select(attrs={'class': 'form-select', 'id': 'id_student_select'}),
            'session': forms.Select(attrs={'class': 'form-select', 'id': 'id_session_select'}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        choices = get_fee_title_choices(school=school)

        if school:
            self.fields['student'].queryset = Student.objects.filter(get_tenant_school_filter(school), is_active=True).order_by('first_name', 'last_name')
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')

        # Handle posted or existing titles that might not be in standard list
        submitted_title = None
        if self.data and 'title' in self.data:
            submitted_title = self.data.get('title')
        elif self.instance and self.instance.pk and self.instance.title:
            submitted_title = self.instance.title

        if submitted_title:
            flat = [c[0] for g in choices for c in g[1]]
            if submitted_title not in flat and submitted_title != 'CUSTOM':
                choices.append(('Custom / Existing Title', [(submitted_title, submitted_title)]))

        self.fields['title'].choices = choices

        if not self.instance.pk:
            if not self.initial.get('session'):
                curr_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
                if curr_session:
                    self.fields['session'].initial = curr_session.id
            if not self.initial.get('due_date'):
                from datetime import date, timedelta
                self.fields['due_date'].initial = date.today() + timedelta(days=15)

    def clean(self):
        cleaned_data = super().clean()
        title = cleaned_data.get('title')
        custom = cleaned_data.get('custom_title', '').strip()
        if title == 'CUSTOM' or not title:
            if custom:
                if len(custom) > 250:
                    custom = custom[:247] + '...'
                cleaned_data['title'] = custom
            else:
                self.add_error('custom_title', 'Please provide a fee title.')
        return cleaned_data


class FeeCategoryForm(forms.ModelForm):
    class Meta:
        model = FeeCategory
        fields = ['name', 'frequency', 'is_tuition', 'description']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Annual Session Fee, Examination Fee',
                'required': True
            }),
            'frequency': forms.Select(attrs={'class': 'form-select'}),
            'is_tuition': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'Optional description of this fee category'
            }),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)

    def clean_name(self):
        name = self.cleaned_data.get('name', '').strip()
        if not name:
            raise forms.ValidationError('Fee category name is required.')
        qs = FeeCategory.objects.filter(get_tenant_school_filter(self.school), name__iexact=name)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(f"A fee category named '{name}' already exists.")
        return name


class FeeStructureForm(forms.ModelForm):
    class Meta:
        model = FeeStructure
        fields = ['session', 'class_level', 'category', 'amount']
        widgets = {
            'amount': forms.NumberInput(attrs={'step': '0.01', 'placeholder': '0.00', 'class': 'form-control'}),
            'session': forms.Select(attrs={'class': 'form-select'}),
            'class_level': forms.Select(attrs={'class': 'form-select'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['session'].queryset = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
            self.fields['class_level'].queryset = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
            self.fields['category'].queryset = FeeCategory.objects.filter(get_tenant_school_filter(school)).order_by('name')


class FeePaymentForm(forms.ModelForm):
    class Meta:
        model = FeePayment
        fields = ['amount_paid', 'payment_method', 'payment_date', 'transaction_id']
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}),
            'amount_paid': forms.NumberInput(attrs={'placeholder': '0.00', 'step': '0.01'}),
            'transaction_id': forms.TextInput(attrs={'placeholder': 'Optional bank/trx reference'}),
        }

    def __init__(self, *args, invoice=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get('payment_date'):
            self.initial['payment_date'] = timezone.localdate()
        if invoice and not self.initial.get('amount_paid'):
            self.initial['amount_paid'] = invoice.balance_due


class IncomeForm(forms.ModelForm):
    class Meta:
        model = Income
        fields = ['title', 'category', 'amount', 'date', 'receipt_reference', 'description']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'amount': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'description': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['category'].queryset = IncomeCategory.objects.filter(get_tenant_school_filter(school)).order_by('name')


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ['title', 'category', 'amount', 'date', 'paid_to', 'description']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'amount': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'description': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['category'].queryset = ExpenseCategory.objects.filter(get_tenant_school_filter(school)).order_by('name')


class SalaryPaymentForm(forms.ModelForm):
    class Meta:
        model = SalaryPayment
        fields = ['staff', 'month', 'year', 'basic_salary', 'allowances', 'deductions', 'status', 'payment_date', 'payment_method', 'note']
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}),
            'basic_salary': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'allowances': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'deductions': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'note': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, school=None, **kwargs):
        if school is None:
            school = get_current_school()
        self.school = school
        super().__init__(*args, **kwargs)
        if school:
            self.fields['staff'].queryset = StaffProfile.objects.filter(get_tenant_school_filter(school), is_active=True).select_related('user', 'designation')
