from django import forms
from .models import FeeInvoice, FeePayment, Income, Expense, SalaryPayment

class FeeInvoiceForm(forms.ModelForm):
    class Meta:
        model = FeeInvoice
        fields = ['student', 'session', 'title', 'total_amount', 'due_date']
        widgets = {
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'title': forms.TextInput(attrs={'placeholder': 'e.g. November 2026 Tuition & Exam Fee'}),
            'total_amount': forms.NumberInput(attrs={'placeholder': '0.00'}),
        }


class FeePaymentForm(forms.ModelForm):
    class Meta:
        model = FeePayment
        fields = ['amount_paid', 'payment_method', 'payment_date', 'transaction_id']
        widgets = {
            'payment_date': forms.DateInput(attrs={'type': 'date'}),
            'amount_paid': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'transaction_id': forms.TextInput(attrs={'placeholder': 'Optional bank/trx reference'}),
        }


class IncomeForm(forms.ModelForm):
    class Meta:
        model = Income
        fields = ['title', 'category', 'amount', 'date', 'receipt_reference', 'description']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'amount': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'description': forms.Textarea(attrs={'rows': 2}),
        }


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ['title', 'category', 'amount', 'date', 'paid_to', 'description']
        widgets = {
            'date': forms.DateInput(attrs={'type': 'date'}),
            'amount': forms.NumberInput(attrs={'placeholder': '0.00'}),
            'description': forms.Textarea(attrs={'rows': 2}),
        }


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
