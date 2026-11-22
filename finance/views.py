import csv
import json
from decimal import Decimal
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, JsonResponse
from django.db.models import Sum, Q, Count
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from students.models import Student, StudentEnrollment
from .models import FeeInvoice, FeePayment, Income, Expense, SalaryPayment, FeeCategory, FeeStructure, PrivilegeWaiverRule
from .forms import FeeInvoiceForm, FeePaymentForm, IncomeForm, ExpenseForm, SalaryPaymentForm, FeeStructureForm, FeeCategoryForm
from .pdf_generator import generate_invoice_pdf
from .services import calculate_student_annual_fee, calculate_fee_for_title, seed_standard_fee_structures, seed_standard_fee_categories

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
        initial_title = request.GET.get('title')
        initial_session = request.GET.get('session')
        initial_data = {}
        if initial_student:
            initial_data['student'] = initial_student
        if initial_title:
            initial_data['title'] = initial_title
        if initial_session:
            initial_data['session'] = initial_session
        form = FeeInvoiceForm(initial=initial_data if initial_data else None)

    # Build student privilege map for instant live updates in frontend
    students = Student.objects.filter(is_active=True).values('id', 'first_name', 'last_name', 'admission_number', 'privilege')
    students_priv_map = {
        s['id']: {
            'name': f"{s['first_name']} {s['last_name']}",
            'admission_number': s['admission_number'],
            'privilege': s['privilege'],
            'privilege_display': dict(Student.PRIVILEGE_CHOICES).get(s['privilege'], 'Regular'),
        }
        for s in students
    }

    return render(request, 'finance/invoice_form.html', {
        'form': form,
        'students_priv_map_json': json.dumps(students_priv_map),
    })


@login_required
def api_calculate_fee(request):
    """
    AJAX endpoint returning suggested fee amount based on student's class fee
    structure and student privilege.
    """
    student_id = request.GET.get('student') or request.GET.get('student_id')
    session_id = request.GET.get('session') or request.GET.get('session_id')
    title = request.GET.get('title', '').strip()

    if not student_id:
        return JsonResponse({'success': False, 'error': 'No student selected.'}, status=400)

    student = Student.objects.filter(id=student_id).first()
    if not student:
        return JsonResponse({'success': False, 'error': 'Student not found.'}, status=404)

    session = None
    if session_id:
        session = AcademicSession.objects.filter(id=session_id).first()
    if not session:
        session = AcademicSession.objects.filter(is_current=True).first()

    data = calculate_fee_for_title(student, session, title)
    return JsonResponse(data)


@login_required
def student_annual_fees(request):
    """
    Calculates each student's total fee per year, factoring in the FeeStructure of
    their class and their assigned Privilege (Regular, Scholarship, Donor Family, Half Tuition, Special Waiver).
    Supports filtering by AcademicSession, ClassLevel, Section, and Privilege, plus CSV export.
    """
    sessions = AcademicSession.objects.all().order_by('-start_date')
    selected_session_id = request.GET.get('session')
    selected_session = None
    if selected_session_id:
        selected_session = AcademicSession.objects.filter(id=selected_session_id).first()
    if not selected_session:
        selected_session = AcademicSession.objects.filter(is_current=True).first() or sessions.first()

    classes = ClassLevel.objects.all().order_by('numeric_order')
    class_id = request.GET.get('class_level')
    section_id = request.GET.get('section')
    privilege_filter = request.GET.get('privilege', '').strip()
    search_query = request.GET.get('q', '').strip()

    # Query enrollments for the selected session
    enrollment_qs = StudentEnrollment.objects.filter(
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
            'Net Total Fee Per Year', 'Invoiced To Date', 'Paid To Date', 'Balance Due'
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
                f"{row['total_invoiced']:.2f}",
                f"{row['total_paid']:.2f}",
                f"{row['remaining_annual_due']:.2f}",
            ])
        return response

    sections = Section.objects.filter(class_level_id=class_id) if class_id else Section.objects.all()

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
        'total_invoiced': total_invoiced,
        'total_paid': total_paid,
        'total_due': total_due,
        'privilege_counts': privilege_counts,
        'privilege_choices': Student.PRIVILEGE_CHOICES,
    }
    return render(request, 'finance/student_annual_fees.html', context)


@login_required
def fee_structure_list(request):
    """
    Lists and manages class fee structures per academic session.
    Allows adding, updating, and deleting class structures as well as seeding defaults.
    """
    sessions = AcademicSession.objects.all().order_by('-start_date')
    selected_session_id = request.GET.get('session')
    selected_session = None
    if selected_session_id:
        selected_session = AcademicSession.objects.filter(id=selected_session_id).first()
    if not selected_session:
        selected_session = AcademicSession.objects.filter(is_current=True).first() or sessions.first()

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'seed_defaults':
            count = seed_standard_fee_structures(selected_session)
            messages.success(request, f"Successfully created/verified standard fee structures for {selected_session.name}!")
            return redirect(f"{request.path}?session={selected_session.id}")
        elif action == 'create_structure':
            session_id = request.POST.get('session')
            class_id = request.POST.get('class_level')
            cat_id = request.POST.get('category')
            amount_val = request.POST.get('amount')

            sess = AcademicSession.objects.filter(id=session_id).first() or selected_session
            cl = ClassLevel.objects.filter(id=class_id).first()
            cat = FeeCategory.objects.filter(id=cat_id).first()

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
            for cat in FeeCategory.objects.all():
                for cl in ClassLevel.objects.all():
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
            messages.success(request, f"Successfully updated fee amounts across grades for {selected_session.name} ({updated_count} items updated)!")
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
            cat_form = FeeCategoryForm(request.POST)
            if cat_form.is_valid():
                cat = cat_form.save()
                messages.success(request, f"Fee category '{cat.name}' created successfully!")
                return redirect(f"{request.path}?session={selected_session.id}")
            else:
                err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in cat_form.errors.items()])
                messages.error(request, f"Failed to create fee category: {err_msg}")

    classes = ClassLevel.objects.all().order_by('numeric_order')
    structures = FeeStructure.objects.filter(session=selected_session).select_related('class_level', 'category')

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

    categories = FeeCategory.objects.annotate(structure_count=Count('feestructure')).order_by('name')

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
    form = FeeStructureForm(initial={'session': selected_session})
    category_form = FeeCategoryForm()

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
    }
    return render(request, 'finance/fee_structure_list.html', context)


@login_required
def fee_category_list(request):
    """
    CRUD management for Fee Categories.
    Lists categories with frequency, tuition status, and usage count across fee structures.
    Supports creating, updating, deleting, and seeding standard categories.
    """
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            form = FeeCategoryForm(request.POST)
            if form.is_valid():
                cat = form.save()
                messages.success(request, f"Fee category '{cat.name}' created successfully!")
                return redirect('fee_category_list')
            else:
                err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
                messages.error(request, f"Failed to create fee category: {err_msg}")
        elif action == 'update':
            category_id = request.POST.get('category_id')
            cat = get_object_or_404(FeeCategory, id=category_id)
            form = FeeCategoryForm(request.POST, instance=cat)
            if form.is_valid():
                cat = form.save()
                messages.success(request, f"Fee category '{cat.name}' updated successfully!")
                return redirect('fee_category_list')
            else:
                err_msg = '; '.join([f"{k}: {', '.join(v)}" for k, v in form.errors.items()])
                messages.error(request, f"Failed to update fee category: {err_msg}")
        elif action == 'delete':
            category_id = request.POST.get('category_id')
            cat = get_object_or_404(FeeCategory, id=category_id)
            structure_count = cat.feestructure_set.count()
            name = cat.name
            cat.delete()
            if structure_count > 0:
                messages.success(request, f"Fee category '{name}' and its {structure_count} associated class structure(s) were deleted.")
            else:
                messages.success(request, f"Fee category '{name}' deleted successfully.")
            return redirect('fee_category_list')
        elif action == 'seed_defaults':
            count = seed_standard_fee_categories()
            messages.success(request, f"Successfully created/verified standard fee categories ({count} newly added)!")
            return redirect('fee_category_list')

    categories = FeeCategory.objects.annotate(structure_count=Count('feestructure')).order_by('name')
    form = FeeCategoryForm()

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
def fee_category_edit(request, category_id):
    """
    Dedicated view to edit a single FeeCategory.
    """
    cat = get_object_or_404(FeeCategory, id=category_id)
    if request.method == 'POST':
        form = FeeCategoryForm(request.POST, instance=cat)
        if form.is_valid():
            form.save()
            messages.success(request, f"Fee category '{cat.name}' updated successfully.")
            return redirect('fee_category_list')
        else:
            messages.error(request, "Failed to update category. Please check form errors below.")
    else:
        form = FeeCategoryForm(instance=cat)

    return render(request, 'finance/fee_category_edit.html', {'form': form, 'category': cat})


@login_required
def fee_category_delete(request, category_id):
    """
    Confirmation view to delete a FeeCategory.
    """
    cat = get_object_or_404(FeeCategory, id=category_id)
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
def api_create_fee_category(request):
    """
    AJAX endpoint to create a FeeCategory inline (e.g. from the Add/Configure Fee Structure modal).
    """
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'POST method required.'}, status=405)

    form = FeeCategoryForm(request.POST)
    if form.is_valid():
        cat = form.save()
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
