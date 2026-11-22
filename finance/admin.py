from django.contrib import admin
from .models import (
    FeeCategory, FeeStructure, FeeInvoice, FeeInvoiceItem, FeePayment, PrivilegeWaiverRule,
    IncomeCategory, Income, ExpenseCategory, Expense, SalaryPayment
)

@admin.register(FeeCategory)
class FeeCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'frequency', 'is_tuition')
    list_filter = ('frequency', 'is_tuition')

@admin.register(FeeStructure)
class FeeStructureAdmin(admin.ModelAdmin):
    list_display = ('class_level', 'category', 'session', 'amount')
    list_filter = ('session', 'class_level', 'category')

@admin.register(PrivilegeWaiverRule)
class PrivilegeWaiverRuleAdmin(admin.ModelAdmin):
    list_display = ('privilege', 'tuition_discount_percent', 'other_discount_percent', 'description')
    list_filter = ('privilege',)

class FeeInvoiceItemInline(admin.TabularInline):
    model = FeeInvoiceItem
    extra = 0

class FeePaymentInline(admin.TabularInline):
    model = FeePayment
    extra = 0
    readonly_fields = ('receipt_number',)

@admin.register(FeeInvoice)
class FeeInvoiceAdmin(admin.ModelAdmin):
    list_display = ('invoice_number', 'student', 'title', 'total_amount', 'total_paid', 'balance_due', 'status', 'due_date')
    list_filter = ('status', 'session')
    search_fields = ('invoice_number', 'student__first_name', 'student__last_name', 'student__admission_number')
    readonly_fields = ('invoice_number',)
    inlines = [FeeInvoiceItemInline, FeePaymentInline]

@admin.register(FeePayment)
class FeePaymentAdmin(admin.ModelAdmin):
    list_display = ('receipt_number', 'invoice', 'amount_paid', 'payment_method', 'payment_date')
    readonly_fields = ('receipt_number',)

@admin.register(IncomeCategory)
class IncomeCategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)

@admin.register(Income)
class IncomeAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'amount', 'date')
    list_filter = ('category', 'date')

@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ('name',)

@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ('title', 'category', 'amount', 'paid_to', 'date')
    list_filter = ('category', 'date')

@admin.register(SalaryPayment)
class SalaryPaymentAdmin(admin.ModelAdmin):
    list_display = ('staff', 'month', 'year', 'basic_salary', 'allowances', 'deductions', 'net_salary', 'status', 'payment_date')
    list_filter = ('status', 'year', 'month')