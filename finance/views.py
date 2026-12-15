import csv
import json
from datetime import date, datetime
from decimal import Decimal
from django.utils import timezone
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.db.models import Sum, Q, Count
from core.models import AcademicSession, SchoolSetting, get_tenant_school_filter
from academics.models import ClassLevel, Section
from students.models import Student, StudentEnrollment
from .models import FeeInvoice, FeeInvoiceItem, FeePayment, Income, Expense, SalaryPayment, FeeCategory, FeeStructure, PrivilegeWaiverRule
from .forms import FeeInvoiceForm, FeePaymentForm, IncomeForm, ExpenseForm, SalaryPaymentForm, FeeStructureForm, FeeCategoryForm
from .pdf_generator import generate_invoice_pdf, generate_3part_challan_pdf
from .services import (
    calculate_student_annual_fee,
    calculate_fee_for_title,
    get_student_category_breakdown,
    get_student_absence_fine_summary,
    seed_standard_fee_structures,
    seed_standard_fee_categories,
    get_default_fee_structure_templates_for_class,
    get_category_wise_fee_collection_report,
    amount_to_taka_words,
)


def _apply_class_absence_fines_from_post(request, classes):
    """Updates per-class daily absence fine rates from POST form fields `absence_fine_<class_id>`."""
    updated = 0
    for cl in classes:
        raw_val = request.POST.get(f'absence_fine_{cl.id}')
        if raw_val is None:
            continue
        raw_val = raw_val.strip()
        if raw_val == '':
            continue
        try:
            new_rate = Decimal(raw_val).quantize(Decimal('0.01'))
            if new_rate < Decimal('0.00'):
                raise ValueError("Negative absence fine")
            if cl.absence_fine_per_day != new_rate:
                cl.absence_fine_per_day = new_rate
                cl.save(update_fields=['absence_fine_per_day'])
                updated += 1
        except Exception:
            messages.error(request, f"Invalid absence fine value for {cl.name}. Please enter a non-negative amount.")
            return None
    return updated
from accounts.decorators import accountant_required, admin_required

@login_required
@accountant_required
def invoice_list(request):
    school = getattr(request, 'school', None)
    status_filter = request.GET.get('status')
    search_query = request.GET.get('q', '').strip()

    base_invoices = FeeInvoice.objects.filter(get_tenant_school_filter(school))
    base_payments = FeePayment.objects.filter(get_tenant_school_filter(school))

    invoices = base_invoices.select_related('student', 'session').prefetch_related('payments').order_by('-created_at')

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
    total_invoiced = base_invoices.aggregate(Sum('total_amount'))['total_amount__sum'] or 0.00
    total_collected = base_payments.aggregate(Sum('amount_paid'))['amount_paid__sum'] or 0.00
    total_due = float(total_invoiced) - float(total_collected)

    paid_count = base_invoices.filter(status='PAID').count()
    unpaid_count = base_invoices.filter(status='UNPAID').count()
    partial_count = base_invoices.filter(status='PARTIAL').count()

    category_report = get_category_wise_fee_collection_report(school=school)
    category_rows = [
        r for r in category_report['rows']
        if r['invoiced_amount'] > 0 or r['collected_amount'] > 0
    ]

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
        'category_rows': category_rows,
        'category_report': category_report,
    }
    return render(request, 'finance/invoice_list.html', context)


@login_required
def invoice_detail(request, invoice_id):
    school = getattr(request, 'school', None)
    invoice = get_object_or_404(
        FeeInvoice.objects.filter(get_tenant_school_filter(school)).select_related('student', 'session').prefetch_related('items__category', 'payments__received_by'),
        id=invoice_id
    )

    # Teachers have no access to finance
    if getattr(request.user, 'is_teacher', False) and not getattr(request.user, 'is_school_admin', False):
        messages.error(request, "Access denied. Teachers do not have access to finance.")
        return redirect('teacher_portal')

    # Permission check: students can only access their own invoices
    if getattr(request.user, 'is_student', False):
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == invoice.student):
            messages.error(request, "Access denied. You do not have permission to view that invoice.")
            return redirect('student_portal')
    elif not (request.user.is_superuser or getattr(request.user, 'role', '') in ['ADMIN', 'ACCOUNTANT']):
        messages.error(request, "Access denied. You do not have permission to view that section.")
        return redirect('dashboard')
    payment_form = FeePaymentForm(
        invoice=invoice,
        initial={
            'amount_paid': invoice.balance_due,
            'payment_date': timezone.localdate(),
        }
    )
    school_setting = SchoolSetting.objects.filter(get_tenant_school_filter(school)).first()
    enrollment = StudentEnrollment.objects.filter(
        student=invoice.student,
        session=invoice.session
    ).select_related('class_level', 'section').first()
    if not enrollment:
        enrollment = invoice.student.enrollments.select_related('class_level', 'section').order_by('-session__start_date').first()

    due_for_words = invoice.balance_due if invoice.balance_due > 0 else invoice.total_amount
    amount_in_words = amount_to_taka_words(due_for_words)
    total_billed_in_words = amount_to_taka_words(invoice.total_amount)

    challan_copies = [
        {
            'copy_id': 'BANK',
            'copy_number': 1,
            'title': 'Bank Copy',
            'subtitle': 'To be kept in bank upon deposit',
            'badge_class': 'bg-secondary',
            'border_color': '#475569',
            'instruction': 'Bank cashier: Receive deposit, seal all 3 copies, retain this copy and return student & school copies to depositor.'
        },
        {
            'copy_id': 'STUDENT',
            'copy_number': 2,
            'title': 'Student Copy',
            'subtitle': 'To be kept by student / guardian',
            'badge_class': 'bg-primary',
            'border_color': '#2563EB',
            'instruction': 'Student / Guardian: Retain this stamped copy safely as official permanent proof of fee deposit.'
        },
        {
            'copy_id': 'SCHOOL',
            'copy_number': 3,
            'title': 'School Copy',
            'subtitle': 'Return to school accounts to record payment',
            'badge_class': 'bg-dark',
            'border_color': '#0F172A',
            'instruction': 'Submit this stamped copy to the school accounts office / cashier to record the payment in the SMS.'
        },
    ]

    context = {
        'invoice': invoice,
        'payments': invoice.payments.all().order_by('-payment_date'),
        'payment_form': payment_form,
        'school': school_setting,
        'enrollment': enrollment,
        'amount_in_words': amount_in_words,
        'total_billed_in_words': total_billed_in_words,
        'challan_copies': challan_copies,
    }
    return render(request, 'finance/invoice_detail.html', context)


@login_required
@accountant_required
def invoice_delete(request, invoice_id):
    """
    Deletes a fee invoice. Restricted to school administrators.
    Cascades to related invoice items and payment receipts.
    """
    if not (request.user.is_superuser or getattr(request.user, 'role', '') == 'ADMIN' or getattr(request.user, 'is_school_admin', False)):
        messages.error(request, "Permission denied: Only administrators can delete invoices.")
        return redirect('invoice_list')

    school = getattr(request, 'school', None)
    invoice = get_object_or_404(FeeInvoice, get_tenant_school_filter(school), id=invoice_id)

    if request.method == 'POST':
        inv_number = invoice.invoice_number
        student_name = invoice.student.full_name
        invoice.delete()
        messages.success(request, f"Invoice '{inv_number}' for {student_name} has been deleted.")
        return redirect('invoice_list')

    return render(request, 'finance/invoice_confirm_delete.html', {'invoice': invoice})


@login_required
def invoice_pdf(request, invoice_id):
    school = getattr(request, 'school', None)
    invoice = get_object_or_404(
        FeeInvoice.objects.filter(get_tenant_school_filter(school)).select_related('student', 'session').prefetch_related('items__category', 'payments__received_by'),
        id=invoice_id
    )

    # Teachers have no access to finance
    if getattr(request.user, 'is_teacher', False) and not getattr(request.user, 'is_school_admin', False):
        messages.error(request, "Access denied. Teachers do not have access to finance.")
        return redirect('teacher_portal')

    # Permission check: students can only access their own invoices
    if getattr(request.user, 'is_student', False):
        if not (hasattr(request.user, 'student_profile') and request.user.student_profile == invoice.student):
            messages.error(request, "You do not have permission to view that invoice.")
            return redirect('student_portal')
    elif not (request.user.is_superuser or getattr(request.user, 'role', '') in ['ADMIN', 'ACCOUNTANT']):
        messages.error(request, "Access denied. You do not have permission to view that section.")
        return redirect('dashboard')

    layout = request.GET.get('layout', '3part')
    if layout == 'single':
        pdf_bytes = generate_invoice_pdf(invoice)
    else:
        pdf_bytes = generate_3part_challan_pdf(invoice)

    safe_name = f"receipt_{invoice.invoice_number}".replace(' ', '_')
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{safe_name}.pdf"'
    return response


@login_required
@accountant_required
def invoice_create(request):
    school = getattr(request, 'school', None)
    if request.method == 'POST':
        form = FeeInvoiceForm(request.POST, school=school)
        if form.is_valid():
            inv = form.save(commit=False)
            if school and not inv.school_id:
                inv.school = school
            inv.save()

            # Parse and save line items if submitted (Multi-item Fee Invoice)
            items_json = request.POST.get('invoice_items_json', '').strip()
            if items_json:
                try:
                    items_data = json.loads(items_json)
                    usage = get_student_category_breakdown(inv.student, inv.session, exclude_invoice_id=inv.id)
                    created_items = []
                    for item in items_data:
                        cat_id = item.get('category_id')
                        category = FeeCategory.objects.filter(get_tenant_school_filter(school), id=cat_id).first() if cat_id else None
                        desc = (item.get('description') or (category.name if category else 'Fee Item')).strip()
                        unit_p = Decimal(str(item.get('unit_price', 0)))
                        orig_qty = Decimal(str(item.get('quantity', 1)))
                        qty = orig_qty
                        disc = Decimal(str(item.get('discount_amount', 0)))

                        is_absence_item = (category and 'absence' in category.name.lower()) or ('absence' in desc.lower())
                        if is_absence_item and not category:
                            category = FeeCategory.objects.filter(
                                get_tenant_school_filter(school), name__iexact='Absence Fine'
                            ).first()
                            if not category:
                                category = FeeCategory.objects.create(
                                    school=school,
                                    name='Absence Fine',
                                    frequency='ANNUAL',
                                    is_tuition=False,
                                    description='Fine charged per absent day added to student dues',
                                )

                        # Check if this category is already fully settled or if quantity exceeds remaining
                        if category and not is_absence_item:
                            u = usage.get(category.id)
                            if u:
                                annual_max = 12 if (category.is_tuition or category.frequency == 'MONTHLY') else (2 if category.frequency == 'PER_TERM' else 1)
                                paid_qty = float(u['paid_qty'])
                                paid_amt = float(u['paid_amount'])
                                annual_max_dec = Decimal(str(annual_max))
                                paid_qty_dec = Decimal(str(round(paid_qty, 2)))
                                remaining_qty = max(Decimal('0.00'), annual_max_dec - paid_qty_dec)
                                is_fully_paid = (paid_qty >= annual_max) or (category.frequency == 'ANNUAL' and (paid_qty >= 1 or remaining_qty <= Decimal('0.00')))
                                if is_fully_paid or qty <= 0:
                                    # Skip already settled or zero quantity items
                                    continue
                                if remaining_qty > 0 and qty > remaining_qty:
                                    qty = remaining_qty
                                    if orig_qty > 0 and disc > 0:
                                        disc = round((disc * qty) / orig_qty, 2)
                        elif qty <= 0:
                            continue

                        tot = Decimal(str((unit_p * qty) - disc))
                        created_item = FeeInvoiceItem.objects.create(
                            invoice=inv,
                            category=category,
                            description=desc,
                            unit_price=unit_p,
                            quantity=qty,
                            discount_amount=disc,
                            total_amount=tot
                        )
                        created_items.append(created_item)

                    if created_items:
                        items_sum = sum(it.total_amount for it in created_items)
                        if inv.total_amount != items_sum:
                            inv.total_amount = items_sum
                            inv.save()
                except Exception as e:
                    pass

            # Handle immediate payment collection (Full or Partial Payment)
            collect_now = request.POST.get('collect_payment_now') in ['1', 'true', 'on', True]
            amount_paid_raw = request.POST.get('amount_paid', '').strip()
            if collect_now and amount_paid_raw:
                try:
                    amount_paid = Decimal(amount_paid_raw)
                    if amount_paid > 0:
                        pay_method = request.POST.get('payment_method', 'CASH')
                        pay_date_raw = request.POST.get('payment_date', '').strip()
                        pay_date = date.today()
                        if pay_date_raw:
                            try:
                                pay_date = datetime.strptime(pay_date_raw, '%Y-%m-%d').date()
                            except ValueError:
                                pass
                        trx_id = request.POST.get('transaction_id', '').strip()

                        payment = FeePayment.objects.create(
                            school=school,
                            invoice=inv,
                            amount_paid=amount_paid,
                            payment_method=pay_method,
                            payment_date=pay_date,
                            transaction_id=trx_id or None,
                            received_by=request.user
                        )
                        inv.refresh_from_db()
                        if inv.status == 'PAID':
                            messages.success(
                                request,
                                f"Invoice '{inv.invoice_number}' created and fully paid (৳{amount_paid:,.2f})! Receipt: {payment.receipt_number}"
                            )
                        else:
                            messages.success(
                                request,
                                f"Invoice '{inv.invoice_number}' created! Initial partial payment of ৳{amount_paid:,.2f} recorded (Receipt: {payment.receipt_number}). Balance due: ৳{inv.balance_due:,.2f}."
                            )
                        return redirect('invoice_detail', invoice_id=inv.id)
                except Exception as e:
                    messages.warning(request, f"Invoice created, but payment recording failed: {e}")
                    return redirect('invoice_detail', invoice_id=inv.id)

            messages.success(request, f"Invoice '{inv.invoice_number}' created for {inv.student.full_name}!")
            return redirect('invoice_detail', invoice_id=inv.id)
        else:
            messages.error(request, "Please check the highlighted errors in the form below.")
    else:
        initial_student = request.GET.get('student')
        initial_title = request.GET.get('title')
        initial_session = request.GET.get('session')
        initial_action = request.GET.get('action')
        if initial_action == 'remaining' and not initial_title:
            initial_title = 'Remaining Annual Fee Balance'

        from datetime import timedelta
        initial_data = {
            'due_date': (date.today() + timedelta(days=15)).strftime('%Y-%m-%d')
        }
        if initial_student:
            initial_data['student'] = initial_student
        if initial_title:
            initial_data['title'] = initial_title
        if initial_session:
            initial_data['session'] = initial_session
        form = FeeInvoiceForm(initial=initial_data if initial_data else None, school=school)

    # Build student privilege map and enrollment selector data for instant filtering in frontend
    students = Student.objects.filter(get_tenant_school_filter(school), is_active=True).values('id', 'first_name', 'last_name', 'admission_number', 'privilege')
    priv_choices = dict(Student.PRIVILEGE_CHOICES)
    students_priv_map = {
        s['id']: {
            'id': s['id'],
            'name': f"{s['first_name']} {s['last_name']}",
            'admission_number': s['admission_number'] or '',
            'privilege': s['privilege'],
            'privilege_display': priv_choices.get(s['privilege'], 'Regular'),
        }
        for s in students
    }

    classes_list = [
        {
            'id': cl.id,
            'name': cl.name,
            'numeric_order': cl.numeric_order,
            'has_groups': bool(getattr(cl, 'has_groups', False)),
        }
        for cl in ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
    ]

    sections_list = [
        {
            'id': sec.id,
            'name': sec.name,
            'class_id': sec.class_level_id,
            'class_name': sec.class_level.name,
        }
        for sec in Section.objects.filter(
            get_tenant_school_filter(school, prefix='class_level__')
        ).select_related('class_level').order_by('class_level__numeric_order', 'name')
    ]

    enrollments_qs = (
        StudentEnrollment.objects.filter(
            get_tenant_school_filter(school, prefix='student__'),
            student__is_active=True,
        )
        .select_related('student', 'session', 'class_level', 'section')
        .order_by('class_level__numeric_order', 'section__name', 'roll_number', 'student__first_name')
    )
    enrollments_data = [
        {
            'student_id': enr.student_id,
            'student_name': enr.student.full_name,
            'admission_number': enr.student.admission_number or '',
            'session_id': enr.session_id,
            'class_id': enr.class_level_id,
            'class_name': enr.class_level.name,
            'class_order': enr.class_level.numeric_order,
            'section_id': enr.section_id,
            'section_name': enr.section.name,
            'group': enr.group or '',
            'roll': enr.roll_number,
        }
        for enr in enrollments_qs
    ]
    group_options = [choice[0] for choice in StudentEnrollment.GROUP_CHOICES]

    return render(request, 'finance/invoice_form.html', {
        'form': form,
        'students_priv_map_json': json.dumps(students_priv_map),
        'classes_json': json.dumps(classes_list),
        'sections_json': json.dumps(sections_list),
        'enrollments_json': json.dumps(enrollments_data),
        'groups_json': json.dumps(group_options),
        'today_date': date.today().strftime('%Y-%m-%d'),
    })


@login_required
@accountant_required
def api_student_fee_items(request):
    """
    AJAX endpoint returning student details, class fee categories, unit rates,
    privilege discounts, and suggested quantities for multi-item invoice builder.
    """
    school = getattr(request, 'school', None)
    student_id = request.GET.get('student') or request.GET.get('student_id')
    session_id = request.GET.get('session') or request.GET.get('session_id')

    if not student_id:
        return JsonResponse({'success': False, 'error': 'No student selected.'}, status=400)

    student = Student.objects.filter(get_tenant_school_filter(school), id=student_id).first()
    if not student:
        return JsonResponse({'success': False, 'error': 'Student not found.'}, status=404)

    session = None
    if session_id:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=session_id).first()
    if not session:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()

    enrollment = StudentEnrollment.objects.filter(student=student, session=session).select_related('class_level').first()
    if not enrollment:
        enrollment = student.enrollments.select_related('class_level').order_by('-session__start_date').first()
        if enrollment and not session:
            session = enrollment.session

    class_level = enrollment.class_level if enrollment else None
    privilege = student.privilege or 'REGULAR'
    waiver = PrivilegeWaiverRule.get_waiver_for(privilege)
    tuition_discount_pct = float(waiver['tuition_pct'])
    other_discount_pct = float(waiver['other_pct'])

    structures = []
    if session and class_level:
        structures = list(FeeStructure.objects.filter(
            session=session, class_level=class_level
        ).select_related('category').order_by('category__name'))

    ann = calculate_student_annual_fee(student, session)
    usage = get_student_category_breakdown(student, session)

    fee_items = []
    if structures:
        for fs in structures:
            cat = fs.category
            cat_name = cat.name
            freq = cat.frequency
            is_tuition = cat.is_tuition or ('tuition' in cat_name.lower())
            base_amt = float(fs.amount)
            discount_pct = tuition_discount_pct if is_tuition else other_discount_pct

            u = usage.get(cat.id, {
                'invoiced_qty': Decimal('0'),
                'paid_qty': Decimal('0'),
                'invoiced_amount': Decimal('0'),
                'paid_amount': Decimal('0'),
            })
            paid_qty = float(u['paid_qty'])
            invoiced_qty = float(u['invoiced_qty'])
            paid_amt = float(u['paid_amount'])

            annual_max_qty = 12 if (is_tuition or freq == 'MONTHLY') else (2 if freq == 'PER_TERM' else 1)
            unit_discount = round(base_amt * (discount_pct / 100.0), 2)
            net_unit_price = round(base_amt - unit_discount, 2)
            annual_net_total = round(net_unit_price * annual_max_qty, 2)
            remaining_amount = max(0.0, round(annual_net_total - paid_amt, 2))

            raw_remaining_qty = max(0.0, round(float(annual_max_qty) - paid_qty, 2))
            if raw_remaining_qty.is_integer():
                remaining_qty = int(raw_remaining_qty)
            else:
                remaining_qty = raw_remaining_qty

            is_fully_paid = (paid_qty >= annual_max_qty) or (remaining_amount <= 0.01 and paid_amt > 0) or (freq == 'ANNUAL' and paid_qty >= 1)

            if is_tuition or freq == 'MONTHLY':
                qty_label = "Months"
                unit_label = "/ month"
            elif freq == 'PER_TERM':
                qty_label = "Terms"
                unit_label = "/ term"
            else:
                qty_label = "Times / Year"
                unit_label = "/ year"

            # Smart defaults:
            # - Fully paid items are unchecked by default with default_qty = 0
            # - Partially paid items (e.g. 6 of 12 months paid, or 0.5 of annual fee paid) are checked with default_qty = remaining_qty
            # - Unpaid items default to 1 (or remaining_qty)
            if is_fully_paid:
                default_checked = False
                default_qty = 0
            elif paid_qty > 0 or paid_amt > 0:
                default_checked = True
                default_qty = remaining_qty
            else:
                default_checked = True
                default_qty = 1

            fee_items.append({
                'category_id': cat.id,
                'category_name': cat_name,
                'frequency': freq,
                'frequency_display': cat.get_frequency_display() if hasattr(cat, 'get_frequency_display') else freq,
                'is_tuition': is_tuition,
                'base_unit_price': base_amt,
                'discount_percent': discount_pct,
                'unit_discount': unit_discount,
                'net_unit_price': net_unit_price,
                'default_qty': default_qty,
                'default_checked': default_checked,
                'annual_max_qty': annual_max_qty,
                'already_paid_qty': round(paid_qty, 2),
                'already_invoiced_qty': round(invoiced_qty, 2),
                'already_paid_amount': round(paid_amt, 2),
                'remaining_amount': round(remaining_amount, 2),
                'remaining_qty': remaining_qty,
                'is_fully_paid': is_fully_paid,
                'qty_label': qty_label,
                'unit_label': unit_label,
            })
    elif class_level:
        templates = get_default_fee_structure_templates_for_class(class_level)
        for t in templates:
            cat_name = t['name']
            freq = t['frequency']
            is_tuition = t['is_tuition']
            base_amt = float(t['amount'])
            discount_pct = tuition_discount_pct if is_tuition else other_discount_pct

            cat = FeeCategory.objects.filter(get_tenant_school_filter(school), name=cat_name).first()
            u = usage.get(cat.id if cat else -1, {
                'invoiced_qty': Decimal('0'),
                'paid_qty': Decimal('0'),
                'invoiced_amount': Decimal('0'),
                'paid_amount': Decimal('0'),
            })
            paid_qty = float(u['paid_qty'])
            invoiced_qty = float(u['invoiced_qty'])
            paid_amt = float(u['paid_amount'])

            annual_max_qty = 12 if (is_tuition or freq == 'MONTHLY') else (2 if freq == 'PER_TERM' else 1)
            unit_discount = round(base_amt * (discount_pct / 100.0), 2)
            net_unit_price = round(base_amt - unit_discount, 2)
            annual_net_total = round(net_unit_price * annual_max_qty, 2)
            remaining_amount = max(0.0, round(annual_net_total - paid_amt, 2))

            raw_remaining_qty = max(0.0, round(float(annual_max_qty) - paid_qty, 2))
            if raw_remaining_qty.is_integer():
                remaining_qty = int(raw_remaining_qty)
            else:
                remaining_qty = raw_remaining_qty

            is_fully_paid = (paid_qty >= annual_max_qty) or (remaining_amount <= 0.01 and paid_amt > 0) or (freq == 'ANNUAL' and paid_qty >= 1)

            if is_tuition or freq == 'MONTHLY':
                qty_label = "Months"
                unit_label = "/ month"
            elif freq == 'PER_TERM':
                qty_label = "Terms"
                unit_label = "/ term"
            else:
                qty_label = "Times / Year"
                unit_label = "/ year"

            if is_fully_paid:
                default_checked = False
                default_qty = 0
            elif paid_qty > 0 or paid_amt > 0:
                default_checked = True
                default_qty = remaining_qty
            else:
                default_checked = True
                default_qty = 1

            fee_items.append({
                'category_id': cat.id if cat else None,
                'category_name': cat_name,
                'frequency': freq,
                'frequency_display': dict(FeeCategory.FREQUENCY_CHOICES).get(freq, freq),
                'is_tuition': is_tuition,
                'base_unit_price': base_amt,
                'discount_percent': discount_pct,
                'unit_discount': unit_discount,
                'net_unit_price': net_unit_price,
                'default_qty': default_qty,
                'default_checked': default_checked,
                'annual_max_qty': annual_max_qty,
                'already_paid_qty': round(paid_qty, 2),
                'already_invoiced_qty': round(invoiced_qty, 2),
                'already_paid_amount': round(paid_amt, 2),
                'remaining_amount': round(remaining_amount, 2),
                'remaining_qty': remaining_qty,
                'is_fully_paid': is_fully_paid,
                'qty_label': qty_label,
                'unit_label': unit_label,
            })

    abs_summary = get_student_absence_fine_summary(student, session)
    absent_days = abs_summary['absent_days']
    fine_per_day = float(abs_summary['fine_per_day'])
    if abs_summary['absence_fine_total'] > Decimal('0.00') or abs_summary['invoiced_absence_fine'] > Decimal('0.00'):
        abs_cat = FeeCategory.objects.filter(get_tenant_school_filter(school), name__iexact='Absence Fine').first()
        unbilled_days = abs_summary['unbilled_absence_days']
        unbilled_unit_price = (
            float((abs_summary['unbilled_absence_fine'] / Decimal(unbilled_days)).quantize(Decimal('0.01')))
            if unbilled_days > 0 else fine_per_day
        )
        invoiced_days = float(abs_summary['invoiced_absence_days'])
        paid_days = float(abs_summary['paid_absence_days'])
        paid_fine = float(abs_summary['paid_absence_fine'])
        remaining_fine_amt = float(abs_summary['remaining_fine_to_pay'])
        is_fine_paid = absent_days > 0 and remaining_fine_amt <= 0.01 and paid_fine > 0
        day_unit = 'Day' if absent_days == 1 else 'Days'
        fee_items.append({
            'category_id': abs_cat.id if abs_cat else None,
            'category_name': 'Absence Fine',
            'frequency': 'PER_DAY',
            'frequency_display': f"Absence Fine ({absent_days} {day_unit})",
            'is_tuition': False,
            'is_absence_fine': True,
            'base_unit_price': unbilled_unit_price,
            'discount_percent': 0.0,
            'unit_discount': 0.0,
            'net_unit_price': unbilled_unit_price,
            'default_qty': 0 if is_fine_paid else unbilled_days,
            'default_checked': (not is_fine_paid) and unbilled_days > 0,
            'annual_max_qty': absent_days,
            'already_paid_qty': round(paid_days, 2),
            'already_invoiced_qty': round(invoiced_days, 2),
            'already_paid_amount': round(paid_fine, 2),
            'remaining_amount': round(remaining_fine_amt, 2),
            'remaining_qty': max(0, unbilled_days),
            'is_fully_paid': is_fine_paid,
            'qty_label': 'Absent Days',
            'unit_label': '/ day',
        })

    all_categories = list(FeeCategory.objects.filter(get_tenant_school_filter(school)).values('id', 'name', 'frequency', 'is_tuition'))

    return JsonResponse({
        'success': True,
        'student': {
            'id': student.id,
            'name': student.full_name,
            'admission_number': student.admission_number,
            'class_name': class_level.name if class_level else '',
            'privilege': privilege,
            'privilege_display': student.get_privilege_display(),
        },
        'session': {
            'id': session.id if session else None,
            'name': session.name if session else '',
        },
        'waiver_info': {
            'tuition_pct': tuition_discount_pct,
            'other_pct': other_discount_pct,
            'description': waiver.get('description', ''),
        },
        'annual_summary': {
            'standard_annual_total': float(ann['standard_annual_total']),
            'total_discount': float(ann['total_discount']),
            'net_annual_total': float(ann['net_annual_total']),
            'absent_days': ann['absent_days'],
            'absence_fine_total': float(ann['absence_fine_total']),
            'total_invoiced': float(ann['total_invoiced']),
            'total_paid': float(ann['total_paid']),
            'unpaid_invoice_balance': float(ann['unpaid_invoice_balance']),
            'remaining_annual_due': float(ann['remaining_annual_due']),
        },
        'fee_items': fee_items,
        'all_categories': all_categories,
    })


@login_required
@accountant_required
def api_calculate_fee(request):
    """
    AJAX endpoint returning suggested fee amount based on student's class fee
    structure and student privilege.
    """
    school = getattr(request, 'school', None)
    student_id = request.GET.get('student') or request.GET.get('student_id')
    session_id = request.GET.get('session') or request.GET.get('session_id')
    title = request.GET.get('title', '').strip()

    if not student_id:
        return JsonResponse({'success': False, 'error': 'No student selected.'}, status=400)

    student = Student.objects.filter(get_tenant_school_filter(school), id=student_id).first()
    if not student:
        return JsonResponse({'success': False, 'error': 'Student not found.'}, status=404)

    session = None
    if session_id:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=session_id).first()
    if not session:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()

    data = calculate_fee_for_title(student, session, title)
    return JsonResponse(data)


@login_required
@accountant_required
def student_annual_fees(request):
    """
    Calculates each student's total fee per year, factoring in the FeeStructure of
    their class and their assigned Privilege (Regular, Scholarship, Donor Family, Half Tuition, Special Waiver).
    Supports filtering by AcademicSession, ClassLevel, Section, and Privilege, plus CSV export.
    """
    school = getattr(request, 'school', None)
    is_admin_user = bool(request.user.is_superuser or getattr(request.user, 'is_school_admin', False))
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')

    if request.method == 'POST' and request.POST.get('action') == 'update_class_absence_fines':
        if not is_admin_user:
            messages.error(request, "Only School Administrators can change class absence fines.")
            return redirect('student_annual_fees')
        updated = _apply_class_absence_fines_from_post(request, classes)
        if updated is not None:
            messages.success(request, "Class-wise daily absence fines saved and applied to student dues.")
        return redirect(request.get_full_path())

    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    selected_session_id = request.GET.get('session')
    selected_session = None
    if selected_session_id:
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=selected_session_id).first()
    if not selected_session:
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first() or sessions.first()

    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    privilege_filter = request.GET.get('privilege', '').strip()
    search_query = request.GET.get('q', '').strip()

    # Query enrollments for the selected session
    enrollment_qs = StudentEnrollment.objects.filter(
        get_tenant_school_filter(school, prefix='student__'),
        session=selected_session
    ).select_related('student', 'class_level', 'section').order_by('class_level__numeric_order', 'section__name', 'roll_number')

    if class_id:
        enrollment_qs = enrollment_qs.filter(class_level_id=class_id)
    if section_id:
        enrollment_qs = enrollment_qs.filter(section_id=section_id)
    if privilege_filter:
        enrollment_qs = enrollment_qs.filter(student__privilege=privilege_filter)
    if search_query:
        enrollment_qs = enrollment_qs.filter(
            Q(student__first_name__icontains=search_query) |
            Q(student__last_name__icontains=search_query) |
            Q(student__admission_number__icontains=search_query) |
            Q(roll_number__icontains=search_query)
        )

    # Calculate fee for each student
    students_fee_data = []
    total_gross = Decimal('0.00')
    total_waivers = Decimal('0.00')
    total_net = Decimal('0.00')
    total_absence_fines = Decimal('0.00')
    total_absent_days = 0
    total_invoiced = Decimal('0.00')
    total_paid = Decimal('0.00')
    total_due = Decimal('0.00')

    privilege_counts = {
        'REGULAR': 0,
        'HALF_TUITION': 0,
        'SCHOLARSHIP': 0,
        'DONOR_FAMILY': 0,
        'SPECIAL_WAIVER': 0,
    }

    for enr in enrollment_qs:
        student = enr.student
        fee_calc = calculate_student_annual_fee(student, selected_session)
        fee_calc['enrollment'] = enr
        fee_calc['roll_number'] = enr.roll_number
        fee_calc['section_name'] = enr.section.name if enr.section else '-'
        fee_calc['class_name'] = enr.class_level.name

        priv_code = student.privilege or 'REGULAR'
        if priv_code in privilege_counts:
            privilege_counts[priv_code] += 1

        students_fee_data.append(fee_calc)

        total_gross += fee_calc['standard_annual_total']
        total_waivers += fee_calc['total_discount']
        total_net += fee_calc['net_annual_total']
        total_absence_fines += fee_calc['absence_fine_total']
        total_absent_days += fee_calc['absent_days']
        total_invoiced += fee_calc['total_invoiced']
        total_paid += fee_calc['total_paid']
        total_due += fee_calc['remaining_annual_due']

    # CSV Export
    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        safe_sess = (selected_session.name if selected_session else 'All').replace(' ', '_')
        response['Content-Disposition'] = f'attachment; filename="student_annual_fees_{safe_sess}.csv"'
        writer = csv.writer(response)
        writer.writerow([
            'Roll', 'Admission Number', 'Student Name', 'Class', 'Section',
            'Privilege', 'Standard Annual Fee', 'Privilege Waiver Amount',
            'Net Total Fee Per Year', 'Absent Days', 'Absence Fine',
            'Invoiced To Date', 'Paid To Date', 'Balance Due'
        ])
        for row in students_fee_data:
            writer.writerow([
                row['roll_number'],
                row['student'].admission_number,
                row['student'].full_name,
                row['class_name'],
                row['section_name'],
                row['privilege_display'],
                f"{row['standard_annual_total']:.2f}",
                f"{row['total_discount']:.2f}",
                f"{row['net_annual_total']:.2f}",
                row['absent_days'],
                f"{row['absence_fine_total']:.2f}",
                f"{row['total_invoiced']:.2f}",
                f"{row['total_paid']:.2f}",
                f"{row['remaining_annual_due']:.2f}",
            ])
        return response

    sections = Section.objects.filter(class_level__in=classes)
    if class_id:
        sections = sections.filter(class_level_id=class_id)

    context = {
        'sessions': sessions,
        'selected_session': selected_session,
        'classes': classes,
        'sections': sections,
        'selected_class_id': class_id,
        'selected_section_id': section_id,
        'privilege_filter': privilege_filter,
        'search_query': search_query,
        'students_fee_data': students_fee_data,
        'total_students': len(students_fee_data),
        'total_gross': total_gross,
        'total_waivers': total_waivers,
        'total_net': total_net,
        'total_absence_fines': total_absence_fines,
        'total_absent_days': total_absent_days,
        'is_admin_user': is_admin_user,
        'total_invoiced': total_invoiced,
        'total_paid': total_paid,
        'total_due': total_due,
        'privilege_counts': privilege_counts,
        'privilege_choices': Student.PRIVILEGE_CHOICES,
    }
    return render(request, 'finance/student_annual_fees.html', context)


@login_required
@accountant_required
def fee_structure_list(request):
    """
    Lists and manages class fee structures per academic session.
    Allows adding, updating, and deleting class structures as well as seeding defaults.
    """
    school = getattr(request, 'school', None)
    is_admin_user = bool(request.user.is_superuser or getattr(request.user, 'is_school_admin', False))
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    selected_session_id = request.GET.get('session')
    selected_session = None
    if selected_session_id:
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), id=selected_session_id).first()
    if not selected_session:
        selected_session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first() or sessions.first()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'seed_defaults':
            count = seed_standard_fee_structures(selected_session, school=school)
            messages.success(request, f"Successfully created/verified standard fee structures for {selected_session.name}!")
            return redirect(f"{request.path}?session={selected_session.id}")
        elif action == 'create_structure':
            session_id = request.POST.get('session')
            class_id = request.POST.get('class_level')
            cat_id = request.POST.get('category')
            amount_val = request.POST.get('amount')

            sess = AcademicSession.objects.filter(get_tenant_school_filter(school), id=session_id).first() or selected_session
            cl = ClassLevel.objects.filter(get_tenant_school_filter(school), id=class_id).first()
            cat = FeeCategory.objects.filter(get_tenant_school_filter(school), id=cat_id).first()

            if sess and cl and cat and amount_val:
                try:
                    amt = Decimal(amount_val)
                    fs, created = FeeStructure.objects.update_or_create(
                        session=sess,
                        class_level=cl,
                        category=cat,
                        defaults={'amount': amt}
                    )
                    action_word = "created" if created else "updated"
                    messages.success(request, f"Fee structure for {cl.name} - {cat.name} {action_word} (${fs.amount})!")
                    return redirect(f"{request.path}?session={sess.id}")
                except Exception as e:
                    messages.error(request, f"Error saving fee structure: {e}")
            else:
                messages.error(request, "Please fill in all required fields (Session, Class, Category, Amount).")
        elif action == 'delete_structure':
            fs_id = request.POST.get('structure_id')
            fs = FeeStructure.objects.filter(id=fs_id, session=selected_session).first()
            if fs:
                cl_name = fs.class_level.name
                cat_name = fs.category.name
                fs.delete()
                messages.success(request, f"Removed {cat_name} from {cl_name}.")
            return redirect(f"{request.path}?session={selected_session.id}")
        elif action == 'save_matrix':
            updated_count = 0
            for cat in FeeCategory.objects.filter(get_tenant_school_filter(school)):
                for cl in ClassLevel.objects.filter(get_tenant_school_filter(school)):
                    key = f"fee_{cat.id}_{cl.id}"
                    val = request.POST.get(key, '').strip()
                    if val != '':
                        try:
                            amt = Decimal(val)
                            FeeStructure.objects.update_or_create(
                                session=selected_session,
                                class_level=cl,
                                category=cat,
                                defaults={'amount': amt}
                            )
                            updated_count += 1
                        except Exception:
                            pass
            if is_admin_user:
                fine_updated = _apply_class_absence_fines_from_post(request, classes)
                if fine_updated:
                    updated_count += fine_updated
            messages.success(request, f"Successfully updated fee amounts across grades for {selected_session.name} ({updated_count} items updated)!")
            return redirect(f"{request.path}?session={selected_session.id}")
        elif action == 'update_class_absence_fines':
            if not is_admin_user:
                messages.error(request, "Only School Administrators can update class absence fines.")
                return redirect(f"{request.path}?session={selected_session.id}")
            updated = _apply_class_absence_fines_from_post(request, classes)
            if updated is not None:
                messages.success(request, "Class-wise daily absence fines saved and applied to student dues.")
            return redirect(f"{request.path}?session={selected_session.id}")
        elif action == 'update_structure':
            structure_id = request.POST.get('structure_id')
            amount_val = request.POST.get('amount', '').strip()
            fs = FeeStructure.objects.filter(id=structure_id, session=selected_session).first()
            if fs and amount_val:
                try:
                    fs.amount = Decimal(amount_val)
                    fs.save()
                    messages.success(request, f"Updated fee for {fs.class_level.name} - {fs.category.name} to ৳{fs.amount}!")
                except Exception as e:
                    messages.error(request, f"Error updating fee: {e}")
            return redirect(f"{request.path}?session={selected_session.id}")
        elif action == 'create_category':
            cat_form = FeeCategoryForm(request.POST, school=school)
            if cat_form.is_valid():
                cat = cat_form.save(commit=False)
                if school and not cat.school_id:
                    cat.school = school
                cat.save()
                messages.success(request, f"Fee category '{cat.name}' created successfully!")
                return redirect(f"{request.path}?session={selected_session.id}")
            else:
                err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in cat_form.errors.items()])
                messages.error(request, f"Failed to create fee category: {err_msg}")

    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
    structures = FeeStructure.objects.filter(session=selected_session, class_level__in=classes).select_related('class_level', 'category')

    # Matrix grouped by class
    class_matrix = []
    for cl in classes:
        cl_structures = structures.filter(class_level=cl)
        gross_annual = sum((fs.annual_amount for fs in cl_structures), Decimal('0.00'))
        class_matrix.append({
            'class_level': cl,
            'structures': cl_structures,
            'gross_annual': gross_annual,
        })

    categories = FeeCategory.objects.filter(get_tenant_school_filter(school)).annotate(structure_count=Count('feestructure')).order_by('name')

    # Construct Grade Fee Matrix (Rows = Fee Categories, Columns = Classes)
    fee_matrix = []
    for cat in categories:
        row_cells = []
        for cl in classes:
            fs = structures.filter(category=cat, class_level=cl).first()
            row_cells.append({
                'class_level': cl,
                'structure': fs,
                'amount': fs.amount if fs else None,
                'field_name': f"fee_{cat.id}_{cl.id}",
            })
        fee_matrix.append({
            'category': cat,
            'cells': row_cells,
        })

    waiver_rules = PrivilegeWaiverRule.objects.all()
    form = FeeStructureForm(initial={'session': selected_session}, school=school)
    category_form = FeeCategoryForm(school=school)

    context = {
        'sessions': sessions,
        'selected_session': selected_session,
        'classes': classes,
        'class_matrix': class_matrix,
        'fee_matrix': fee_matrix,
        'categories': categories,
        'waiver_rules': waiver_rules,
        'form': form,
        'category_form': category_form,
        'is_admin_user': is_admin_user,
    }
    return render(request, 'finance/fee_structure_list.html', context)


@login_required
@accountant_required
def fee_category_list(request):
    """
    CRUD management for Fee Categories.
    Lists categories with frequency, tuition status, and usage count across fee structures.
    Supports creating, updating, deleting, and seeding standard categories.
    """
    school = getattr(request, 'school', None)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            form = FeeCategoryForm(request.POST, school=school)
            if form.is_valid():
                cat = form.save(commit=False)
                if school and not cat.school_id:
                    cat.school = school
                cat.save()
                messages.success(request, f"Fee category '{cat.name}' created successfully!")
                return redirect('fee_category_list')
            else:
                err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
                messages.error(request, f"Failed to create fee category: {err_msg}")
        elif action == 'update':
            category_id = request.POST.get('category_id')
            cat = get_object_or_404(FeeCategory, get_tenant_school_filter(school), id=category_id)
            form = FeeCategoryForm(request.POST, instance=cat, school=school)
            if form.is_valid():
                cat = form.save()
                messages.success(request, f"Fee category '{cat.name}' updated successfully!")
                return redirect('fee_category_list')
            else:
                err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
                messages.error(request, f"Failed to update fee category: {err_msg}")
        elif action == 'delete':
            category_id = request.POST.get('category_id')
            cat = get_object_or_404(FeeCategory, get_tenant_school_filter(school), id=category_id)
            structure_count = cat.feestructure_set.count()
            name = cat.name
            cat.delete()
            if structure_count > 0:
                messages.success(request, f"Fee category '{name}' and its {structure_count} associated class structure(s) were deleted.")
            else:
                messages.success(request, f"Fee category '{name}' deleted successfully.")
            return redirect('fee_category_list')
        elif action == 'seed_defaults':
            count = seed_standard_fee_categories(school=school)
            messages.success(request, f"Successfully created/verified standard fee categories ({count} newly added)!")
            return redirect('fee_category_list')

    categories = FeeCategory.objects.filter(get_tenant_school_filter(school)).annotate(structure_count=Count('feestructure')).order_by('name')
    form = FeeCategoryForm(school=school)

    context = {
        'categories': categories,
        'form': form,
        'total_categories': categories.count(),
        'tuition_categories': categories.filter(is_tuition=True).count(),
        'annual_categories': categories.filter(frequency='ANNUAL').count(),
        'monthly_categories': categories.filter(frequency='MONTHLY').count(),
        'term_categories': categories.filter(frequency='PER_TERM').count(),
    }
    return render(request, 'finance/fee_category_list.html', context)


@login_required
@accountant_required
def fee_category_edit(request, category_id):
    """
    Dedicated view to edit a single FeeCategory.
    """
    school = getattr(request, 'school', None)
    cat = get_object_or_404(FeeCategory, get_tenant_school_filter(school), id=category_id)
    if request.method == 'POST':
        form = FeeCategoryForm(request.POST, instance=cat, school=school)
        if form.is_valid():
            form.save()
            messages.success(request, f"Fee category '{cat.name}' updated successfully.")
            return redirect('fee_category_list')
        else:
            messages.error(request, "Failed to update category. Please check form errors below.")
    else:
        form = FeeCategoryForm(instance=cat, school=school)

    return render(request, 'finance/fee_category_edit.html', {'form': form, 'category': cat})


@login_required
@accountant_required
def fee_category_delete(request, category_id):
    """
    Confirmation view to delete a FeeCategory.
    """
    school = getattr(request, 'school', None)
    cat = get_object_or_404(FeeCategory, get_tenant_school_filter(school), id=category_id)
    structure_count = cat.feestructure_set.count()

    if request.method == 'POST':
        name = cat.name
        cat.delete()
        if structure_count > 0:
            messages.success(request, f"Fee category '{name}' and its {structure_count} associated class structure(s) were deleted.")
        else:
            messages.success(request, f"Fee category '{name}' deleted successfully.")
        return redirect('fee_category_list')

    return render(request, 'finance/fee_category_confirm_delete.html', {
        'category': cat,
        'structure_count': structure_count,
    })


@login_required
@accountant_required
def api_create_fee_category(request):
    """
    AJAX endpoint to create a FeeCategory inline (e.g. from the Add/Configure Fee Structure modal).
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST method required.'}, status=405)

    school = getattr(request, 'school', None)
    form = FeeCategoryForm(request.POST, school=school)
    if form.is_valid():
        cat = form.save(commit=False)
        if school and not cat.school_id:
            cat.school = school
        cat.save()
        return JsonResponse({
            'success': True,
            'category': {
                'id': cat.id,
                'name': cat.name,
                'frequency': cat.frequency,
                'frequency_display': cat.get_frequency_display(),
                'is_tuition': cat.is_tuition,
            },
            'message': f"Fee category '{cat.name}' created successfully!"
        })
    else:
        errors = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
        return JsonResponse({'success': False, 'error': errors}, status=400)


@login_required
@accountant_required
def record_payment(request, invoice_id):
    school = getattr(request, 'school', None)
    invoice = get_object_or_404(FeeInvoice, get_tenant_school_filter(school), id=invoice_id)
    if request.method == 'POST':
        form = FeePaymentForm(request.POST)
        if form.is_valid():
            payment = form.save(commit=False)
            payment.invoice = invoice
            if school and not payment.school_id:
                payment.school = school
            payment.received_by = request.user
            payment.save()
            messages.success(request, f"Payment of ৳{payment.amount_paid} recorded (Receipt: {payment.receipt_number})!")
        else:
            messages.error(request, "Invalid payment details submitted.")
    return redirect('invoice_detail', invoice_id=invoice.id)


@login_required
@accountant_required
def cashflow_list(request):
    school = getattr(request, 'school', None)
    incomes = Income.objects.filter(get_tenant_school_filter(school)).select_related('category').order_by('-date')[:30]
    expenses = Expense.objects.filter(get_tenant_school_filter(school)).select_related('category').order_by('-date')[:30]

    total_income = Income.objects.filter(get_tenant_school_filter(school)).aggregate(Sum('amount'))['amount__sum'] or 0.00
    total_expense = Expense.objects.filter(get_tenant_school_filter(school)).aggregate(Sum('amount'))['amount__sum'] or 0.00
    net_cashflow = float(total_income) - float(total_expense)

    income_form = IncomeForm(school=school)
    expense_form = ExpenseForm(school=school)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_income':
            income_form = IncomeForm(request.POST, school=school)
            if income_form.is_valid():
                inc = income_form.save(commit=False)
                if school and not inc.school_id:
                    inc.school = school
                inc.save()
                messages.success(request, f"Income record '${inc.amount}' ({inc.title}) added!")
                return redirect('cashflow_list')
        elif action == 'add_expense':
            expense_form = ExpenseForm(request.POST, school=school)
            if expense_form.is_valid():
                exp = expense_form.save(commit=False)
                if school and not exp.school_id:
                    exp.school = school
                exp.save()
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
@accountant_required
def payroll_list(request):
    school = getattr(request, 'school', None)
    salaries = SalaryPayment.objects.filter(get_tenant_school_filter(school, prefix='staff__')).select_related('staff__user', 'staff__designation').order_by('-year', '-month')
    form = SalaryPaymentForm(school=school)

    if request.method == 'POST':
        form = SalaryPaymentForm(request.POST, school=school)
        if form.is_valid():
            sal = form.save()
            messages.success(request, f"Payroll voucher saved for {sal.staff} (${sal.net_salary})!")
            return redirect('payroll_list')

    total_payroll = SalaryPayment.objects.filter(get_tenant_school_filter(school, prefix='staff__'), status='PAID').aggregate(Sum('net_salary'))['net_salary__sum'] or 0.00
    pending_payroll = SalaryPayment.objects.filter(get_tenant_school_filter(school, prefix='staff__'), status='PENDING').aggregate(Sum('net_salary'))['net_salary__sum'] or 0.00

    context = {
        'salaries': salaries,
        'form': form,
        'total_payroll': total_payroll,
        'pending_payroll': pending_payroll,
    }
    return render(request, 'finance/payroll_list.html', context)


@login_required
@accountant_required
def fee_category_report(request):
    """Category-wise fee collection report filterable by session, class, section, payment method, and date range."""
    school = getattr(request, 'school', None)

    sessions = AcademicSession.objects.filter(get_tenant_school_filter(school)).order_by('-start_date')
    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
    sections = Section.objects.filter(
        get_tenant_school_filter(school, prefix='class_level__')
    ).select_related('class_level').order_by('class_level__numeric_order', 'name')

    session_id = request.GET.get('session', '').strip()
    class_id = request.GET.get('class_level', '').strip()
    section_id = request.GET.get('section', '').strip()
    payment_method = request.GET.get('payment_method', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()

    selected_session = None
    if session_id and session_id.isdigit():
        selected_session = sessions.filter(id=int(session_id)).first()

    selected_class = None
    if class_id and class_id.isdigit():
        selected_class = classes.filter(id=int(class_id)).first()

    selected_section = None
    if section_id and section_id.isdigit():
        selected_section = sections.filter(id=int(section_id)).first()

    valid_methods = {code for code, _ in FeePayment.PAYMENT_METHODS}
    if payment_method not in valid_methods:
        payment_method = ''

    start_date = None
    if start_date_str:
        try:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        except ValueError:
            start_date_str = ''

    end_date = None
    if end_date_str:
        try:
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            end_date_str = ''

    report = get_category_wise_fee_collection_report(
        school=school,
        session=selected_session,
        class_level=selected_class,
        section=selected_section,
        start_date=start_date,
        end_date=end_date,
        payment_method=payment_method or None,
    )

    if request.GET.get('export') == 'csv':
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = 'attachment; filename="category_wise_fee_collection_report.csv"'
        response.write('\ufeff')
        writer = csv.writer(response)
        writer.writerow([
            'Category', 'Frequency', 'Invoices', 'Total Invoiced (BDT)',
            'Total Collected (BDT)', 'Outstanding Due (BDT)', 'Collection %', 'Share of Collected %',
        ])
        for row in report['rows']:
            writer.writerow([
                row['category_name'],
                row['frequency_display'],
                row['invoice_count'],
                f"{row['invoiced_amount']:.2f}",
                f"{row['collected_amount']:.2f}",
                f"{row['due_amount']:.2f}",
                f"{row['collection_rate']:.1f}%",
                f"{row['share_percent']:.1f}%",
            ])
        writer.writerow([
            'GRAND TOTAL',
            '',
            report['invoices_count'],
            f"{report['total_invoiced']:.2f}",
            f"{report['total_collected']:.2f}",
            f"{report['total_due']:.2f}",
            '',
            '100.0%' if report['total_collected'] > 0 else '0.0%',
        ])
        return response

    sections_json = json.dumps([
        {'id': s.id, 'name': s.name, 'class_id': s.class_level_id, 'class_name': s.class_level.name}
        for s in sections
    ])

    return render(request, 'finance/fee_category_report.html', {
        'report': report,
        'sessions': sessions,
        'classes': classes,
        'sections': sections,
        'sections_json': sections_json,
        'payment_methods': FeePayment.PAYMENT_METHODS,
        'selected_session': selected_session,
        'selected_class': selected_class,
        'selected_section': selected_section,
        'selected_payment_method': payment_method,
        'start_date_str': start_date_str,
        'end_date_str': end_date_str,
    })
