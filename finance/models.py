import uuid
from django.db import models
from django.conf import settings
from core.models import AcademicSession
from academics.models import ClassLevel
from students.models import Student
from staff.models import StaffProfile

# ====================
# 1. FEES MANAGEMENT
# ====================

class FeeCategory(models.Model):
    """E.g., Tuition Fee, Admission Fee, Lab Fee, Transport Fee, Exam Fee"""
    name = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.name

    class Meta:
        verbose_name_plural = "Fee Categories"


class FeeStructure(models.Model):
    """Defines how much a class pays for a specific fee category in a session"""
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE)
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE)
    category = models.ForeignKey(FeeCategory, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        unique_together = ('session', 'class_level', 'category')

    def __str__(self):
        return f"{self.class_level.name} - {self.category.name}: ${self.amount}"


class FeeInvoice(models.Model):
    """An invoice issued to a student (e.g. November Tuition Fee)"""
    STATUS_CHOICES = [
        ('UNPAID', 'Unpaid'),
        ('PARTIAL', 'Partially Paid'),
        ('PAID', 'Paid'),
    ]

    invoice_number = models.CharField(max_length=50, unique=True, editable=False)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='invoices')
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE)
    title = models.CharField(max_length=150, help_text="e.g. November 2026 Tuition & Lab Fee")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='UNPAID')
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self.invoice_number:
            self.invoice_number = f"INV-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    @property
    def total_paid(self):
        payments = self.payments.all()
        return sum(payment.amount_paid for payment in payments) if payments else 0

    @property
    def balance_due(self):
        return self.total_amount - self.total_paid

    def update_status(self):
        paid = self.total_paid
        if paid >= self.total_amount:
            self.status = 'PAID'
        elif paid > 0:
            self.status = 'PARTIAL'
        else:
            self.status = 'UNPAID'
        self.save()

    def __str__(self):
        return f"{self.invoice_number} - {self.student.full_name} (${self.total_amount})"


class FeePayment(models.Model):
    """Payment record against an invoice"""
    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('BANK', 'Bank Transfer'),
        ('CARD', 'Card'),
        ('MOBILE', 'Mobile Banking'),
    ]

    receipt_number = models.CharField(max_length=50, unique=True, editable=False)
    invoice = models.ForeignKey(FeeInvoice, on_delete=models.CASCADE, related_name='payments')
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default='CASH')
    payment_date = models.DateField()
    transaction_id = models.CharField(max_length=100, blank=True, null=True, help_text="For Bank/Mobile Banking")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    def save(self, *args, **kwargs):
        if not self.receipt_number:
            self.receipt_number = f"REC-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)
        self.invoice.update_status()

    def __str__(self):
        return f"{self.receipt_number} - ${self.amount_paid} for {self.invoice.invoice_number}"


# ====================
# 2. INCOMES & EXPENSES
# ====================

class IncomeCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    def __str__(self):
        return self.name
    class Meta:
        verbose_name_plural = "Income Categories"


class Income(models.Model):
    """Other income sources like donations, canteen rent, hall rentals"""
    title = models.CharField(max_length=150)
    category = models.ForeignKey(IncomeCategory, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    receipt_reference = models.CharField(max_length=100, blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.title} - ${self.amount}"


class ExpenseCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    def __str__(self):
        return self.name
    class Meta:
        verbose_name_plural = "Expense Categories"


class Expense(models.Model):
    """School running expenses: electricity, supplies, internet, repairs"""
    title = models.CharField(max_length=150)
    category = models.ForeignKey(ExpenseCategory, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    paid_to = models.CharField(max_length=150, blank=True, null=True, help_text="Vendor or person paid")
    bill_attachment = models.FileField(upload_to='expenses/', blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.title} - ${self.amount}"


# ====================
# 3. SALARY MANAGEMENT
# ====================

class SalaryPayment(models.Model):
    """Staff payroll payment voucher"""
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('PAID', 'Paid'),
    ]

    MONTH_CHOICES = [
        ('01', 'January'), ('02', 'February'), ('03', 'March'),
        ('04', 'April'), ('05', 'May'), ('06', 'June'),
        ('07', 'July'), ('08', 'August'), ('09', 'September'),
        ('10', 'October'), ('11', 'November'), ('12', 'December')
    ]

    staff = models.ForeignKey(StaffProfile, on_delete=models.CASCADE, related_name='salaries')
    month = models.CharField(max_length=2, choices=MONTH_CHOICES)
    year = models.PositiveIntegerField(default=2026)
    basic_salary = models.DecimalField(max_digits=10, decimal_places=2)
    allowances = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Bonuses, medical, housing")
    deductions = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Tax, leave deductions, advances")
    net_salary = models.DecimalField(max_digits=10, decimal_places=2, editable=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='PENDING')
    payment_date = models.DateField(blank=True, null=True)
    payment_method = models.CharField(max_length=20, default="BANK", help_text="Cash, Bank Transfer, Cheque")
    note = models.TextField(blank=True, null=True)

    class Meta:
        unique_together = ('staff', 'month', 'year')
        verbose_name = "Staff Salary Payment"
        verbose_name_plural = "Staff Salary Payments"

    def save(self, *args, **kwargs):
        self.net_salary = (self.basic_salary + self.allowances) - self.deductions
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.staff} - {self.get_month_display()} {self.year}: ${self.net_salary}"