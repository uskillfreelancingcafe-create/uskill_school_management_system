import uuid
from decimal import Decimal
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
    FREQUENCY_CHOICES = [
        ('MONTHLY', 'Monthly (12x/year)'),
        ('ANNUAL', 'Annual / One-Time (1x/year)'),
        ('PER_TERM', 'Per Term (2x/year)'),
    ]

    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='fee_categories')
    name = models.CharField(max_length=100)
    frequency = models.CharField(max_length=20, choices=FREQUENCY_CHOICES, default='ANNUAL')
    is_tuition = models.BooleanField(default=False, help_text="Tuition fee eligible for Half Tuition / Scholarship waivers")
    description = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.name} ({self.get_frequency_display()})"

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        if 'tuition' in self.name.lower():
            self.is_tuition = True
            if not self.frequency or self.frequency == 'ANNUAL':
                self.frequency = 'MONTHLY'
        super().save(*args, **kwargs)

    class Meta:
        verbose_name_plural = "Fee Categories"
        ordering = ['name']
        constraints = [
            models.UniqueConstraint(fields=['school', 'name'], name='unique_school_fee_category')
        ]


class FeeStructure(models.Model):
    """Defines how much a class pays for a specific fee category in a session"""
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE)
    class_level = models.ForeignKey(ClassLevel, on_delete=models.CASCADE)
    category = models.ForeignKey(FeeCategory, on_delete=models.CASCADE)
    amount = models.DecimalField(max_digits=10, decimal_places=2, help_text="Amount per occurrence (e.g. monthly for tuition, annual for admission)")

    class Meta:
        unique_together = ('session', 'class_level', 'category')
        ordering = ['session', 'class_level__numeric_order', 'category__name']

    def __str__(self):
        return f"{self.class_level.name} - {self.category.name}: ${self.amount}"

    @property
    def annual_amount(self):
        """Calculates standard annual base total before privilege waivers."""
        if not self.category:
            return self.amount
        freq = self.category.frequency
        if freq == 'MONTHLY' or self.category.is_tuition:
            return self.amount * 12
        elif freq == 'PER_TERM':
            return self.amount * 2
        return self.amount


class PrivilegeWaiverRule(models.Model):
    """
    Configurable rules for fee discounts / waivers based on student privilege.
    """
    privilege = models.CharField(
        max_length=30,
        choices=Student.PRIVILEGE_CHOICES,
        unique=True,
        help_text="Student privilege code"
    )
    tuition_discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.00,
        help_text="Percentage discount on tuition fees (e.g. 50.00 for Half Tuition, 100.00 for Scholarship)"
    )
    other_discount_percent = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=0.00,
        help_text="Percentage discount on non-tuition fees (e.g. 0.00 or 100.00 for Donor Family)"
    )
    description = models.CharField(max_length=200, blank=True, null=True)

    class Meta:
        verbose_name = "Privilege Waiver Rule"
        verbose_name_plural = "Privilege Waiver Rules"
        ordering = ['privilege']

    def __str__(self):
        return f"{self.get_privilege_display()}: Tuition -{self.tuition_discount_percent}%, Other -{self.other_discount_percent}%"

    @classmethod
    def get_waiver_for(cls, privilege):
        from decimal import Decimal
        rule = cls.objects.filter(privilege=privilege).first()
        if rule:
            return {
                'tuition_pct': Decimal(str(rule.tuition_discount_percent)),
                'other_pct': Decimal(str(rule.other_discount_percent)),
                'description': rule.description or rule.get_privilege_display(),
            }
        defaults = {
            'REGULAR': {
                'tuition_pct': Decimal('0.00'),
                'other_pct': Decimal('0.00'),
                'description': 'Regular (Standard full fee, 0% waiver)',
            },
            'HALF_TUITION': {
                'tuition_pct': Decimal('50.00'),
                'other_pct': Decimal('0.00'),
                'description': 'Half Tuition Fee (50% Tuition Waiver)',
            },
            'SCHOLARSHIP': {
                'tuition_pct': Decimal('100.00'),
                'other_pct': Decimal('0.00'),
                'description': 'Scholarship (100% Tuition Waiver)',
            },
            'DONOR_FAMILY': {
                'tuition_pct': Decimal('100.00'),
                'other_pct': Decimal('0.00'),
                'description': 'Donor Family (100% Tuition Waiver)',
            },
            'SPECIAL_WAIVER': {
                'tuition_pct': Decimal('50.00'),
                'other_pct': Decimal('25.00'),
                'description': 'Special Concession Waiver (50% Tuition, 25% Other Fees)',
            },
        }
        return defaults.get(privilege, {'tuition_pct': Decimal('0.00'), 'other_pct': Decimal('0.00'), 'description': 'Standard'})


class FeeInvoice(models.Model):
    """An invoice issued to a student (e.g. November Tuition Fee)"""
    STATUS_CHOICES = [
        ('UNPAID', 'Unpaid'),
        ('PARTIAL', 'Partially Paid'),
        ('PAID', 'Paid'),
    ]

    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='invoices')
    invoice_number = models.CharField(max_length=50, editable=False)
    student = models.ForeignKey(Student, on_delete=models.CASCADE, related_name='invoices')
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE)
    title = models.CharField(max_length=255, help_text="e.g. November 2026 Tuition & Lab Fee")
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    due_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='UNPAID')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school', 'invoice_number'], name='unique_school_invoice_number')
        ]

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        if not self.invoice_number:
            self.invoice_number = f"INV-{uuid.uuid4().hex[:8].upper()}"
        if self.total_amount is not None and self.total_amount <= 0:
            self.status = 'PAID'
        super().save(*args, **kwargs)

    @property
    def total_paid(self):
        payments = self.payments.all()
        return sum(payment.amount_paid for payment in payments) if payments else 0

    @property
    def balance_due(self):
        return max(Decimal('0.00'), self.total_amount - self.total_paid)

    def update_status(self):
        paid = self.total_paid
        if paid >= self.total_amount or self.total_amount <= 0:
            self.status = 'PAID'
        elif paid > 0:
            self.status = 'PARTIAL'
        else:
            self.status = 'UNPAID'
        self.save()

    def __str__(self):
        return f"{self.invoice_number} - {self.student.full_name} (${self.total_amount})"


class FeeInvoiceItem(models.Model):
    """
    Individual line item on an invoice (e.g. Session Fee, 6 Months Tuition, 1 Term Exam, Lab Fee).
    """
    invoice = models.ForeignKey(FeeInvoice, on_delete=models.CASCADE, related_name='items')
    category = models.ForeignKey(FeeCategory, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.CharField(max_length=200)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    quantity = models.DecimalField(max_digits=6, decimal_places=2, default=1.00)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f"{self.description} ({self.total_amount})"


class FeePayment(models.Model):
    """Payment record against an invoice"""
    PAYMENT_METHODS = [
        ('CASH', 'Cash'),
        ('BANK', 'Bank Transfer'),
        ('CARD', 'Card'),
        ('MOBILE', 'Mobile Banking'),
    ]

    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='payments')
    receipt_number = models.CharField(max_length=50, editable=False)
    invoice = models.ForeignKey(FeeInvoice, on_delete=models.CASCADE, related_name='payments')
    amount_paid = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default='CASH')
    payment_date = models.DateField()
    transaction_id = models.CharField(max_length=100, blank=True, null=True, help_text="For Bank/Mobile Banking")
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school', 'receipt_number'], name='unique_school_receipt_number')
        ]

    def save(self, *args, **kwargs):
        if not self.school_id:
            if self.invoice and getattr(self.invoice, 'school_id', None):
                self.school = self.invoice.school
            else:
                from core.middleware import get_current_school
                self.school = get_current_school()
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
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='income_categories')
    name = models.CharField(max_length=100)
    def __str__(self):
        return self.name
    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        super().save(*args, **kwargs)
    class Meta:
        verbose_name_plural = "Income Categories"
        constraints = [
            models.UniqueConstraint(fields=['school', 'name'], name='unique_school_income_category')
        ]


class Income(models.Model):
    """Other income sources like donations, canteen rent, hall rentals"""
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='incomes')
    title = models.CharField(max_length=150)
    category = models.ForeignKey(IncomeCategory, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    receipt_reference = models.CharField(max_length=100, blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.title} - ${self.amount}"


class ExpenseCategory(models.Model):
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='expense_categories')
    name = models.CharField(max_length=100)
    def __str__(self):
        return self.name
    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        super().save(*args, **kwargs)
    class Meta:
        verbose_name_plural = "Expense Categories"
        constraints = [
            models.UniqueConstraint(fields=['school', 'name'], name='unique_school_expense_category')
        ]


class Expense(models.Model):
    """School running expenses: electricity, supplies, internet, repairs"""
    school = models.ForeignKey('core.School', on_delete=models.CASCADE, null=True, blank=True, related_name='expenses')
    title = models.CharField(max_length=150)
    category = models.ForeignKey(ExpenseCategory, on_delete=models.SET_NULL, null=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    paid_to = models.CharField(max_length=150, blank=True, null=True, help_text="Vendor or person paid")
    bill_attachment = models.FileField(upload_to='expenses/', blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.school_id:
            from core.middleware import get_current_school
            self.school = get_current_school()
        super().save(*args, **kwargs)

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