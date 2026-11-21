from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse
from django.db.models import Sum, Q
from .models import FeeInvoice, FeePayment, Income, Expense, SalaryPayment
from .forms import FeeInvoiceForm, FeePaymentForm, IncomeForm, ExpenseForm, SalaryPaymentForm
from .pdf_generator import generate_invoice_pdf

@login_required
def invoice_list(request):
    status_filter = request.GET.get('status')
    search_query = request.GET.get('q', '').strip()

    invoices = FeeInvoice.objects.select_related('student', 'session').prefetch_related('payments').order_by('-created_at')

    if status_filter in ['PAID', 'PARTIAL', 'UNPAID']:
        invoices = invoices.filter(status=status_filter)

    if search_query:
        invoices = invoices.filter(
            Q(invoice_number__icontains=search_query) |
            Q(student__first_name__icontains=search_query) |
            Q(student__last_name__icontains=search_query) |
            Q(student__admission_number__icontains=search_query) |
            Q(title__icontains=search_query)
        )

    # Aggregations
    total_invoiced = FeeInvoice.objects.aggregate(Sum('total_amount'))['total_amount__sum'] or 0.00
    total_collected = FeePayment.objects.aggregate(Sum('amount_paid'))['amount_paid__sum'] or 0.00
    total_due = float(total_invoiced) - float(total_collected)

    paid_count = FeeInvoice.objects.filter(status='PAID').count()
    unpaid_count = FeeInvoice.objects.filter(status='UNPAID').count()
    partial_count = FeeInvoice.objects.filter(status='PARTIAL').count()

    context = {
        'invoices': invoices,
        'status_filter': status_filter,
        'search_query': search_query,
        'total_invoiced': total_invoiced,
        'total_collected': total_collected,
        'total_due': total_due,
        'paid_count': paid_count,
        'unpaid_count': unpaid_count,
        'partial_count': partial_count,
    }
    return render(request, 'finance/invoice_list.html', context)


@login_required
def invoice_detail(request, invoice_id):
    invoice = get_object_or_404(
        FeeInvoice.objects.select_related('student', 'session').prefetch_related('payments__received_by'),
        id=invoice_id
    )
    payment_form = FeePaymentForm()

    context = {
        'invoice': invoice,
        'payments': invoice.payments.all().order_by('-payment_date'),
        'payment_form': payment_form,
    }
    return render(request, 'finance/invoice_detail.html', context)


@login_required
def invoice_pdf(request, invoice_id):
    invoice = get_object_or_404(
        FeeInvoice.objects.select_related('student', 'session').prefetch_related('payments__received_by'),
        id=invoice_id
    )

    # Permission check: students can only access their own invoices
    if getattr(request.user, 'is_student', False):
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == invoice.student):
            messages.error(request, "You do not have permission to view that invoice.")
            return redirect('student_portal')

    pdf_bytes = generate_invoice_pdf(invoice)
    safe_name = f"receipt_{invoice.invoice_number}".replace(' ', '_')
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{safe_name}.pdf"'
    return response


@login_required
def invoice_create(request):
    if request.method == 'POST':
        form = FeeInvoiceForm(request.POST)
        if form.is_valid():
            inv = form.save()
            messages.success(request, f"Invoice '{inv.invoice_number}' created for {inv.student.full_name}!")
            return redirect('invoice_detail', invoice_id=inv.id)
    else:
        initial_student = request.GET.get('student')
        form = FeeInvoiceForm(initial={'student': initial_student} if initial_student else None)

    return render(request, 'finance/invoice_form.html', {'form': form})


@login_required
def record_payment(request, invoice_id):
    invoice = get_object_or_404(FeeInvoice, id=invoice_id)
    if request.method == 'POST':
        form = FeePaymentForm(request.POST)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.invoice = invoice
            payment.received_by = request.user
            payment.save()
            messages.success(request, f"Payment of ${payment.amount_paid} recorded (Receipt: {payment.receipt_number})!")
        else:
            messages.error(request, "Invalid payment details submitted.")
    return redirect('invoice_detail', invoice_id=invoice.id)


@login_required
def cashflow_list(request):
    incomes = Income.objects.select_related('category').order_by('-date')[:30]
    expenses = Expense.objects.select_related('category').order_by('-date')[:30]

    total_income = Income.objects.aggregate(Sum('amount'))['amount__sum'] or 0.00
    total_expense = Expense.objects.aggregate(Sum('amount'))['amount__sum'] or 0.00
    net_cashflow = float(total_income) - float(total_expense)

    income_form = IncomeForm()
    expense_form = ExpenseForm()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_income':
            income_form = IncomeForm(request.POST)
            if income_form.is_valid():
                inc = income_form.save()
                messages.success(request, f"Income record '${inc.amount}' ({inc.title}) added!")
                return redirect('cashflow_list')
        elif action == 'add_expense':
            expense_form = ExpenseForm(request.POST)
            if expense_form.is_valid():
                exp = expense_form.save()
                messages.success(request, f"Expense record '${exp.amount}' ({exp.title}) recorded!")
                return redirect('cashflow_list')

    context = {
        'incomes': incomes,
        'expenses': expenses,
        'total_income': total_income,
        'total_expense': total_expense,
        'net_cashflow': net_cashflow,
        'income_form': income_form,
        'expense_form': expense_form,
    }
    return render(request, 'finance/cashflow_list.html', context)


@login_required
def payroll_list(request):
    salaries = SalaryPayment.objects.select_related('staff__user', 'staff__designation').order_by('-year', '-month')
    form = SalaryPaymentForm()

    if request.method == 'POST':
        form = SalaryPaymentForm(request.POST)
        if form.is_valid():
            sal = form.save()
            messages.success(request, f"Payroll voucher saved for {sal.staff} (${sal.net_salary})!")
            return redirect('payroll_list')

    total_payroll = SalaryPayment.objects.filter(status='PAID').aggregate(Sum('net_salary'))['net_salary__sum'] or 0.00
    pending_payroll = SalaryPayment.objects.filter(status='PENDING').aggregate(Sum('net_salary'))['net_salary__sum'] or 0.00

    context = {
        'salaries': salaries,
        'form': form,
        'total_payroll': total_payroll,
        'pending_payroll': pending_payroll,
    }
    return render(request, 'finance/payroll_list.html', context)
