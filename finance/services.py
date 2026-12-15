from decimal import Decimal
from core.models import AcademicSession
from academics.models import ClassLevel
from students.models import Student, StudentEnrollment
from .models import FeeCategory, FeeStructure, PrivilegeWaiverRule


def get_fee_title_choices(school=None):
    """
    Returns structured fee title choices for select dropdowns.
    Grouped by Monthly Tuition, Term & Exams, Annual & Session, and Facility Fees.
    """
    if school is None:
        from core.middleware import get_current_school
        school = get_current_school()
    from core.models import get_tenant_school_filter

    monthly = [
        ('January Tuition Fee', 'January Tuition Fee'),
        ('February Tuition Fee', 'February Tuition Fee'),
        ('March Tuition Fee', 'March Tuition Fee'),
        ('April Tuition Fee', 'April Tuition Fee'),
        ('May Tuition Fee', 'May Tuition Fee'),
        ('June Tuition Fee', 'June Tuition Fee'),
        ('July Tuition Fee', 'July Tuition Fee'),
        ('August Tuition Fee', 'August Tuition Fee'),
        ('September Tuition Fee', 'September Tuition Fee'),
        ('October Tuition Fee', 'October Tuition Fee'),
        ('November Tuition Fee', 'November Tuition Fee'),
        ('December Tuition Fee', 'December Tuition Fee'),
    ]
    exams = [
        ('Half-Yearly Examination Fee', 'Half-Yearly Examination Fee (Term 1)'),
        ('Annual Examination Fee', 'Annual Examination Fee (Term 2)'),
        ('First Term Exam Fee', 'First Term Exam Fee'),
        ('Final Exam Fee', 'Final Exam Fee'),
    ]
    annual = [
        ('Annual Admission Fee', 'Annual Admission Fee'),
        ('Annual Session Fee', 'Annual Session Fee'),
        ('Re-admission Fee', 'Re-admission Fee'),
        ('Development Fee', 'Development Fee'),
        ('Full Year Composite Fee', 'Full Year Composite Fee'),
        ('Remaining Annual Fee Balance', 'Remaining Annual Fee Balance'),
    ]
    facility = [
        ('Lab & ICT Fee', 'Lab & ICT Fee'),
        ('Library Fee', 'Library Fee'),
        ('Sports & Cultural Fee', 'Sports & Cultural Fee'),
        ('Transport Fee', 'Transport Fee'),
    ]

    try:
        db_cats = FeeCategory.objects.filter(get_tenant_school_filter(school)).values_list('name', flat=True)
        known = set([c[0] for g in [monthly, exams, annual, facility] for c in g])
        extra = [(name, name) for name in db_cats if name not in known]
    except Exception:
        extra = []

    groups = [
        ('', [('', '-- Choose Fee Title --')]),
        ('Monthly Tuition Fees', monthly),
        ('Term & Examination Fees', exams),
        ('Annual & Session Fees', annual),
        ('Facility & Activity Fees', facility),
    ]
    if extra:
        groups.append(('Custom Categories in System', extra))
    groups.append(('Custom Entry', [('CUSTOM', 'Other / Custom Fee Title...')]))
    return groups


def get_default_fee_structure_templates_for_class(class_level):
    """
    Provides standard progressive benchmark fee items for each class level.
    Tuition fee scales with grade (e.g. Class 6 = 120 Tk, Class 7 = 140 Tk, Class 8 = 160 Tk, Class 9 = 180 Tk, Class 10 = 200 Tk).
    """
    order = class_level.numeric_order if hasattr(class_level, 'numeric_order') and class_level.numeric_order else 10
    if order == 6:
        tuition_mo = Decimal('120.00')
        session_fee = Decimal('800.00')
        exam_term = Decimal('200.00')
        lab_fee = Decimal('100.00')
        sports_fee = Decimal('100.00')
    elif order == 7:
        tuition_mo = Decimal('140.00')
        session_fee = Decimal('900.00')
        exam_term = Decimal('200.00')
        lab_fee = Decimal('100.00')
        sports_fee = Decimal('100.00')
    elif order == 8:
        tuition_mo = Decimal('160.00')
        session_fee = Decimal('1000.00')
        exam_term = Decimal('250.00')
        lab_fee = Decimal('150.00')
        sports_fee = Decimal('100.00')
    elif order == 9:
        tuition_mo = Decimal('180.00')
        session_fee = Decimal('1200.00')
        exam_term = Decimal('300.00')
        lab_fee = Decimal('200.00')
        sports_fee = Decimal('150.00')
    else:  # Grade 10 and above
        tuition_mo = Decimal('200.00')
        session_fee = Decimal('1200.00')
        exam_term = Decimal('300.00')
        lab_fee = Decimal('200.00')
        sports_fee = Decimal('150.00')

    return [
        {'name': 'Tuition Fee', 'frequency': 'MONTHLY', 'is_tuition': True, 'amount': tuition_mo},
        {'name': 'Annual Session Fee', 'frequency': 'ANNUAL', 'is_tuition': False, 'amount': session_fee},
        {'name': 'Examination Fee', 'frequency': 'PER_TERM', 'is_tuition': False, 'amount': exam_term},
        {'name': 'Lab & ICT Fee', 'frequency': 'ANNUAL', 'is_tuition': False, 'amount': lab_fee},
        {'name': 'Sports & Cultural Fee', 'frequency': 'ANNUAL', 'is_tuition': False, 'amount': sports_fee},
    ]


def seed_standard_fee_categories(school=None):
    """
    Creates standard NCTB / School fee categories if they do not exist.
    Returns the number of newly created categories.
    """
    if school is None:
        from core.middleware import get_current_school
        school = get_current_school()
    from core.models import get_tenant_school_filter

    standard_categories = [
        {
            'name': 'Tuition Fee',
            'frequency': 'MONTHLY',
            'is_tuition': True,
            'description': 'Regular monthly tuition fee (eligible for scholarship & half-tuition waivers)'
        },
        {
            'name': 'Annual Session Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Annual institution development and session fee (charged once per year)'
        },
        {
            'name': 'Examination Fee',
            'frequency': 'PER_TERM',
            'is_tuition': False,
            'description': 'Half-yearly and annual examination fee (charged 2 times per academic year)'
        },
        {
            'name': 'ICT & Computer Lab Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Computer lab, internet, and digital education facility fee'
        },
        {
            'name': 'Sports & Cultural Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Annual sports competition, physical training, and cultural events fee'
        },
        {
            'name': 'Library & Student Welfare Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Library book maintenance, reading room, and student welfare fund'
        },
        {
            'name': 'Admission / Re-admission Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'One-time admission or new session re-admission registration fee'
        },
        {
            'name': 'Science Practical Lab Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Physics, Chemistry, and Biology laboratory chemicals and equipment fee'
        },
    ]

    created_count = 0
    for data in standard_categories:
        cat = FeeCategory.objects.filter(get_tenant_school_filter(school), name=data['name']).first()
        if not cat:
            cat = FeeCategory.objects.create(
                school=school,
                name=data['name'],
                frequency=data['frequency'],
                is_tuition=data['is_tuition'],
                description=data['description']
            )
            created_count += 1
        else:
            updated = False
            if not cat.is_tuition and data['is_tuition']:
                cat.is_tuition = True
                updated = True
            if not cat.frequency:
                cat.frequency = data['frequency']
                updated = True
            if not cat.description and data['description']:
                cat.description = data['description']
                updated = True
            if updated:
                cat.save()

    return created_count


def seed_standard_fee_structures(session=None, school=None):
    """
    Seeds standard fee categories and class fee structures for an academic session.
    """
    if school is None:
        if session and getattr(session, 'school', None):
            school = session.school
        else:
            from core.middleware import get_current_school
            school = get_current_school()
    from core.models import get_tenant_school_filter

    if not session:
        session = AcademicSession.objects.filter(get_tenant_school_filter(school), is_current=True).first()
    if not session:
        return 0

    classes = ClassLevel.objects.filter(get_tenant_school_filter(school)).order_by('numeric_order')
    created_count = 0

    for cl in classes:
        templates = get_default_fee_structure_templates_for_class(cl)
        for t in templates:
            cat = FeeCategory.objects.filter(get_tenant_school_filter(school), name=t['name']).first()
            if not cat:
                cat = FeeCategory.objects.create(
                    school=school,
                    name=t['name'],
                    frequency=t['frequency'],
                    is_tuition=t['is_tuition'],
                    description=f"Standard {t['name']}"
                )
            if not cat.is_tuition and t['is_tuition']:
                cat.is_tuition = True
                cat.frequency = 'MONTHLY'
                cat.save()

            _, created = FeeStructure.objects.get_or_create(
                session=session,
                class_level=cl,
                category=cat,
                defaults={'amount': t['amount']}
            )
            if created:
                created_count += 1

    return created_count


def get_class_absence_fine_rate(class_level=None):
    """
    Returns the daily absence fine configured for a specific ClassLevel.
    Defaults to 30.00 Taka when no class level is provided.
    """
    if class_level is not None and getattr(class_level, 'absence_fine_per_day', None) is not None:
        return max(Decimal('0.00'), Decimal(str(class_level.absence_fine_per_day)))
    return Decimal('30.00')


def get_student_absence_fine_summary(student, session=None):
    """
    Calculates absent days, per-class accrued absence fine, and already invoiced/paid
    absence fines for a student (scoped to session when provided).
    """
    if not student:
        return {
            'absent_days': 0,
            'fine_per_day': Decimal('30.00'),
            'class_level': None,
            'absence_fine_total': Decimal('0.00'),
            'invoiced_absence_days': Decimal('0.00'),
            'invoiced_absence_fine': Decimal('0.00'),
            'paid_absence_days': Decimal('0.00'),
            'paid_absence_fine': Decimal('0.00'),
            'unbilled_absence_days': 0,
            'unbilled_absence_fine': Decimal('0.00'),
            'remaining_fine_to_pay': Decimal('0.00'),
        }

    from attendance.models import StudentAttendance

    att_qs = StudentAttendance.objects.filter(student=student, status='ABSENT').select_related('class_level')
    if session is not None:
        att_qs = att_qs.filter(session=session)
    absent_records = list(att_qs)
    absent_days = len(absent_records)
    absence_fine_total = sum(
        (get_class_absence_fine_rate(rec.class_level) for rec in absent_records),
        Decimal('0.00')
    ).quantize(Decimal('0.01'))

    enrollment = None
    if session is not None:
        enrollment = StudentEnrollment.objects.filter(
            student=student, session=session
        ).select_related('class_level').first()
    if not enrollment:
        enrollment = student.enrollments.select_related('class_level').order_by('-session__start_date').first()

    rate_class = enrollment.class_level if enrollment else (absent_records[-1].class_level if absent_records else None)
    fine_per_day = get_class_absence_fine_rate(rate_class)

    inv_qs = student.invoices.all()
    if session is not None:
        inv_qs = inv_qs.filter(session=session)
    inv_qs = inv_qs.prefetch_related('items__category', 'payments')

    invoiced_absence_fine = Decimal('0.00')
    paid_absence_fine = Decimal('0.00')
    invoiced_absence_days = Decimal('0.00')
    paid_absence_days = Decimal('0.00')

    for inv in inv_qs:
        total_amt = Decimal(str(inv.total_amount))
        total_pd = Decimal(str(inv.total_paid))
        paid_ratio = (total_pd / total_amt) if total_amt > 0 else Decimal('1.00')
        paid_ratio = min(Decimal('1.00'), max(Decimal('0.00'), paid_ratio))

        items = list(inv.items.all())
        if items:
            for it in items:
                cat_name = (it.category.name if it.category else '') or ''
                desc = (it.description or '')
                if 'absence' in cat_name.lower() or 'absence fine' in desc.lower():
                    qty = Decimal(str(it.quantity))
                    tot = Decimal(str(it.total_amount))
                    invoiced_absence_days += qty
                    invoiced_absence_fine += tot
                    paid_absence_days += qty * paid_ratio
                    paid_absence_fine += tot * paid_ratio
        else:
            title_lower = (inv.title or '').lower()
            if 'absence' in title_lower:
                invoiced_absence_fine += total_amt
                paid_absence_fine += total_pd
                if fine_per_day > 0:
                    qty = (total_amt / fine_per_day).quantize(Decimal('0.01'))
                    invoiced_absence_days += qty
                    paid_absence_days += qty * paid_ratio

    unbilled_absence_fine = max(Decimal('0.00'), absence_fine_total - invoiced_absence_fine)
    unbilled_absence_days = max(0, int(Decimal(absent_days) - invoiced_absence_days))
    remaining_fine_to_pay = max(Decimal('0.00'), absence_fine_total - paid_absence_fine)

    return {
        'absent_days': absent_days,
        'fine_per_day': fine_per_day,
        'class_level': rate_class,
        'absence_fine_total': absence_fine_total,
        'invoiced_absence_days': invoiced_absence_days,
        'invoiced_absence_fine': invoiced_absence_fine.quantize(Decimal('0.01')),
        'paid_absence_days': paid_absence_days,
        'paid_absence_fine': paid_absence_fine.quantize(Decimal('0.01')),
        'unbilled_absence_days': unbilled_absence_days,
        'unbilled_absence_fine': unbilled_absence_fine.quantize(Decimal('0.01')),
        'remaining_fine_to_pay': remaining_fine_to_pay.quantize(Decimal('0.01')),
    }


def calculate_student_annual_fee(student, session=None):
    """
    Calculates the complete yearly fee breakdown for an individual student
    based on their class level fee structure and student privilege.
    """
    if not session:
        session = AcademicSession.objects.filter(is_current=True).first()

    enrollment = None
    if session:
        enrollment = StudentEnrollment.objects.filter(
            student=student, session=session
        ).select_related('class_level', 'section').first()

    if not enrollment:
        enrollment = student.enrollments.select_related('session', 'class_level', 'section').order_by('-session__start_date').first()
        if enrollment and not session:
            session = enrollment.session

    class_level = enrollment.class_level if enrollment else None
    privilege = student.privilege or 'REGULAR'
    waiver = PrivilegeWaiverRule.get_waiver_for(privilege)
    tuition_discount_pct = waiver['tuition_pct']
    other_discount_pct = waiver['other_pct']

    items = []
    standard_annual_total = Decimal('0.00')
    total_discount = Decimal('0.00')

    # Look up fee structures for this class and session
    structures = []
    if session and class_level:
        structures = list(FeeStructure.objects.filter(
            session=session, class_level=class_level
        ).select_related('category').order_by('category__name'))

    # If no structures configured yet, use benchmark templates
    if not structures and class_level:
        templates = get_default_fee_structure_templates_for_class(class_level)
        for t in templates:
            cat_name = t['name']
            freq = t['frequency']
            is_tuition = t['is_tuition']
            base_amt = t['amount']
            multiplier = 12 if (freq == 'MONTHLY' or is_tuition) else (2 if freq == 'PER_TERM' else 1)
            gross_annual = base_amt * multiplier

            discount_pct = tuition_discount_pct if is_tuition else other_discount_pct
            discount_amt = round(gross_annual * (discount_pct / Decimal('100.00')), 2)
            net_amt = gross_annual - discount_amt

            items.append({
                'category_name': cat_name,
                'frequency': freq,
                'frequency_display': 'Monthly (12x)' if multiplier == 12 else ('Per Term (2x)' if multiplier == 2 else 'Annual (1x)'),
                'base_amount': base_amt,
                'multiplier': multiplier,
                'gross_annual': gross_annual,
                'discount_percent': discount_pct,
                'discount_amount': discount_amt,
                'net_annual': net_amt,
                'is_tuition': is_tuition,
            })
            standard_annual_total += gross_annual
            total_discount += discount_amt
    else:
        for fs in structures:
            cat_name = fs.category.name
            freq = fs.category.frequency
            is_tuition = fs.category.is_tuition or ('tuition' in cat_name.lower())
            base_amt = fs.amount
            multiplier = 12 if (freq == 'MONTHLY' or is_tuition) else (2 if freq == 'PER_TERM' else 1)
            gross_annual = base_amt * multiplier

            discount_pct = tuition_discount_pct if is_tuition else other_discount_pct
            discount_amt = round(gross_annual * (discount_pct / Decimal('100.00')), 2)
            net_amt = gross_annual - discount_amt

            items.append({
                'category_name': cat_name,
                'frequency': freq,
                'frequency_display': 'Monthly (12x)' if multiplier == 12 else ('Per Term (2x)' if multiplier == 2 else 'Annual (1x)'),
                'base_amount': base_amt,
                'multiplier': multiplier,
                'gross_annual': gross_annual,
                'discount_percent': discount_pct,
                'discount_amount': discount_amt,
                'net_annual': net_amt,
                'is_tuition': is_tuition,
            })
            standard_annual_total += gross_annual
            total_discount += discount_amt

    net_annual_total = standard_annual_total - total_discount

    # Absence fines based on admin-configured daily rate and recorded absences
    absence_summary = get_student_absence_fine_summary(student, session)
    absent_days = absence_summary['absent_days']
    absence_fine_per_day = absence_summary['fine_per_day']
    absence_fine_total = absence_summary['absence_fine_total']

    if absence_fine_total > Decimal('0.00'):
        day_label = 'day' if absent_days == 1 else 'days'
        effective_rate = (absence_fine_total / Decimal(absent_days)).quantize(Decimal('0.01')) if absent_days > 0 else absence_fine_per_day
        items.append({
            'category_name': f"Absence Fine ({absent_days} absent {day_label})",
            'frequency': 'PER_DAY',
            'frequency_display': f"{absent_days} {day_label} × ৳{effective_rate:,.2f}",
            'base_amount': effective_rate,
            'multiplier': absent_days,
            'gross_annual': absence_fine_total,
            'discount_percent': Decimal('0.00'),
            'discount_amount': Decimal('0.00'),
            'net_annual': absence_fine_total,
            'is_tuition': False,
            'is_absence_fine': True,
        })

    total_payable_with_fines = net_annual_total + absence_fine_total

    # Aggregations for invoices and payments in this session
    invoice_qs = student.invoices.filter(session=session) if session else student.invoices.none()
    total_invoiced = sum((inv.total_amount for inv in invoice_qs), Decimal('0.00'))
    total_paid = sum((Decimal(str(inv.total_paid)) for inv in invoice_qs), Decimal('0.00'))
    unpaid_invoice_balance = sum((Decimal(str(inv.balance_due)) for inv in invoice_qs), Decimal('0.00'))
    remaining_annual_due = max(Decimal('0.00'), total_payable_with_fines - total_paid)

    return {
        'student': student,
        'session': session,
        'class_level': class_level,
        'enrollment': enrollment,
        'privilege': privilege,
        'privilege_display': student.get_privilege_display(),
        'waiver_info': waiver,
        'items': items,
        'standard_annual_total': standard_annual_total,
        'total_discount': total_discount,
        'net_annual_total': net_annual_total,
        'absent_days': absent_days,
        'absence_fine_per_day': absence_fine_per_day,
        'absence_fine_total': absence_fine_total,
        'invoiced_absence_fine': absence_summary['invoiced_absence_fine'],
        'unbilled_absence_fine': absence_summary['unbilled_absence_fine'],
        'total_payable_with_fines': total_payable_with_fines,
        'total_invoiced': total_invoiced,
        'total_paid': total_paid,
        'unpaid_invoice_balance': unpaid_invoice_balance,
        'remaining_annual_due': remaining_annual_due,
    }


def get_student_category_breakdown(student, session=None, exclude_invoice_id=None):
    """
    Computes already invoiced and paid quantities and amounts for each fee category
    for a student within an academic session.
    """
    if not session:
        session = AcademicSession.objects.filter(is_current=True).first()
    if not student or not session:
        return {}

    categories = list(FeeCategory.objects.all())
    cat_usage = {
        cat.id: {
            'category_id': cat.id,
            'category_name': cat.name,
            'frequency': cat.frequency,
            'is_tuition': cat.is_tuition or ('tuition' in cat.name.lower()),
            'invoiced_qty': Decimal('0.00'),
            'paid_qty': Decimal('0.00'),
            'invoiced_amount': Decimal('0.00'),
            'paid_amount': Decimal('0.00'),
        }
        for cat in categories
    }

    invoices = student.invoices.filter(session=session).prefetch_related('items__category', 'payments')
    if exclude_invoice_id:
        invoices = invoices.exclude(id=exclude_invoice_id)
    for inv in invoices:
        total_amt = Decimal(str(inv.total_amount))
        total_pd = Decimal(str(inv.total_paid))
        paid_ratio = (total_pd / total_amt) if total_amt > 0 else Decimal('1.00')
        paid_ratio = min(Decimal('1.00'), max(Decimal('0.00'), paid_ratio))

        items = list(inv.items.all())
        if items:
            for it in items:
                matched_cat = it.category
                if not matched_cat:
                    desc_lower = (it.description or '').lower()
                    for cat in categories:
                        if cat.name.lower() in desc_lower or (cat.is_tuition and 'tuition' in desc_lower):
                            matched_cat = cat
                            break
                if matched_cat and matched_cat.id in cat_usage:
                    qty = Decimal(str(it.quantity))
                    tot = Decimal(str(it.total_amount))
                    cat_usage[matched_cat.id]['invoiced_qty'] += qty
                    cat_usage[matched_cat.id]['invoiced_amount'] += tot
                    cat_usage[matched_cat.id]['paid_qty'] += qty * paid_ratio
                    cat_usage[matched_cat.id]['paid_amount'] += tot * paid_ratio
        else:
            # Single-title invoice (e.g. "Annual Session Fee", "January Tuition Fee")
            title_lower = (inv.title or '').lower()
            matched_cat = None
            for cat in categories:
                if cat.name.lower() in title_lower or (cat.is_tuition and 'tuition' in title_lower):
                    matched_cat = cat
                    break
            if matched_cat and matched_cat.id in cat_usage:
                cat_usage[matched_cat.id]['invoiced_qty'] += Decimal('1.00')
                cat_usage[matched_cat.id]['invoiced_amount'] += total_amt
                cat_usage[matched_cat.id]['paid_qty'] += Decimal('1.00') * paid_ratio
                cat_usage[matched_cat.id]['paid_amount'] += total_pd

    return cat_usage


def calculate_fee_for_title(student, session, title):
    """
    Calculates the suggested invoice amount for a specific fee title based on
    the student's class fee structure and privilege.
    """
    if not student:
        return {'success': False, 'error': 'Student not specified.'}

    if not session:
        session = AcademicSession.objects.filter(is_current=True).first()

    enrollment = StudentEnrollment.objects.filter(student=student, session=session).select_related('class_level').first()
    if not enrollment:
        enrollment = student.enrollments.select_related('class_level').order_by('-session__start_date').first()

    class_level = enrollment.class_level if enrollment else None
    privilege = student.privilege or 'REGULAR'
    waiver = PrivilegeWaiverRule.get_waiver_for(privilege)
    tuition_pct = waiver['tuition_pct']
    other_pct = waiver['other_pct']

    title_lower = (title or '').lower()

    # If full year composite fee or remaining annual balance requested
    if 'full year' in title_lower or 'composite' in title_lower or 'remaining' in title_lower or 'annual balance' in title_lower:
        ann = calculate_student_annual_fee(student, session)
        net_annual = float(ann['net_annual_total'])
        absence_fine = float(ann['absence_fine_total'])
        total_payable = float(ann['total_payable_with_fines'])
        total_paid = float(ann['total_paid'])
        remaining_due = float(ann['remaining_annual_due'])

        if total_paid > 0 or absence_fine > 0:
            suggested_amount = remaining_due
            fine_part = f" + Absence Fines: ৳{absence_fine:,.2f}" if absence_fine > 0 else ""
            explanation = (
                f"Remaining Annual Fee Balance: ৳{remaining_due:,.2f} "
                f"(Net Annual Total: ৳{net_annual:,.2f}{fine_part} − Already Paid: ৳{total_paid:,.2f})"
            )
            if remaining_due <= 0:
                explanation = f"All annual fees for {session.name} have already been fully paid (৳{total_paid:,.2f} paid). Balance due: ৳0.00."
        else:
            suggested_amount = total_payable
            explanation = f"Full Year Fee for {student.get_privilege_display()} ({ann['waiver_info']['description']})"

        return {
            'success': True,
            'status': 'success',
            'student_name': student.full_name,
            'class_name': class_level.name if class_level else '',
            'privilege': privilege,
            'privilege_display': student.get_privilege_display(),
            'standard_amount': float(ann['standard_annual_total']),
            'discount_amount': float(ann['total_discount']),
            'absence_fine_amount': absence_fine,
            'net_amount': float(suggested_amount),
            'amount': float(suggested_amount),
            'total_paid': total_paid,
            'remaining_annual_due': remaining_due,
            'explanation': explanation,
        }

    if 'absence' in title_lower:
        abs_summary = get_student_absence_fine_summary(student, session)
        unbilled_amt = float(abs_summary['unbilled_absence_fine'])
        return {
            'success': True,
            'status': 'success',
            'student_name': student.full_name,
            'class_name': class_level.name if class_level else '',
            'privilege': privilege,
            'privilege_display': student.get_privilege_display(),
            'standard_amount': float(abs_summary['absence_fine_total']),
            'discount_amount': 0.0,
            'discount_percent': 0.0,
            'net_amount': unbilled_amt,
            'amount': unbilled_amt,
            'is_tuition': False,
            'explanation': (
                f"{abs_summary['unbilled_absence_days']} unbilled absent day(s) × "
                f"৳{float(abs_summary['fine_per_day']):,.2f}/day "
                f"(Total Fines: ৳{float(abs_summary['absence_fine_total']):,.2f}, "
                f"Already Invoiced: ৳{float(abs_summary['invoiced_absence_fine']):,.2f})"
            ),
        }

    # Find matching fee structure
    base_amount = Decimal('0.00')
    is_tuition = False

    if class_level and session:
        structures = FeeStructure.objects.filter(session=session, class_level=class_level).select_related('category')
        matched_fs = None

        if 'tuition' in title_lower:
            is_tuition = True
            matched_fs = structures.filter(category__is_tuition=True).first() or \
                         structures.filter(category__name__icontains='tuition').first()
        elif 'exam' in title_lower:
            matched_fs = structures.filter(category__name__icontains='exam').first()
        elif 'admission' in title_lower or 'session' in title_lower or 're-admission' in title_lower:
            matched_fs = structures.filter(category__name__icontains='session').first() or \
                         structures.filter(category__name__icontains='admission').first()
        elif 'lab' in title_lower or 'ict' in title_lower:
            matched_fs = structures.filter(category__name__icontains='lab').first()
        elif 'sports' in title_lower or 'cultural' in title_lower:
            matched_fs = structures.filter(category__name__icontains='sports').first()

        if matched_fs:
            base_amount = matched_fs.amount
            if matched_fs.category.is_tuition or 'tuition' in matched_fs.category.name.lower():
                is_tuition = True

            # Check if this category was already paid for this student in this session
            usage = get_student_category_breakdown(student, session)
            u = usage.get(matched_fs.category.id)
            annual_max_qty = 12 if (matched_fs.category.is_tuition or matched_fs.category.frequency == 'MONTHLY') else (2 if matched_fs.category.frequency == 'PER_TERM' else 1)
            if u:
                paid_qty = float(u['paid_qty'])
                paid_amount = float(u['paid_amount'])
                discount_pct = tuition_pct if is_tuition else other_pct
                discount_amount = round(base_amount * (discount_pct / Decimal('100.00')), 2)
                net_annual_amount = base_amount - discount_amount
                remaining_cat_due = max(Decimal('0.00'), net_annual_amount - Decimal(str(paid_amount)))

                is_fully_paid = (paid_qty >= annual_max_qty) or (matched_fs.category.frequency == 'ANNUAL' and (paid_qty >= 1 or remaining_cat_due <= Decimal('0.00') and paid_amount > 0)) or (remaining_cat_due <= Decimal('0.00') and paid_amount > 0)
                if is_fully_paid:
                    return {
                        'success': True,
                        'status': 'success',
                        'student_name': student.full_name,
                        'class_name': class_level.name if class_level else '',
                        'privilege': privilege,
                        'privilege_display': student.get_privilege_display(),
                        'standard_amount': float(base_amount),
                        'discount_amount': 0.0,
                        'discount_percent': 0.0,
                        'net_amount': 0.0,
                        'amount': 0.0,
                        'is_tuition': is_tuition,
                        'explanation': f"Already Settled: {matched_fs.category.name} was already fully paid ({paid_qty:.1f}/{annual_max_qty}, ৳{paid_amount:,.2f}) for this student in {session.name}. Balance: ৳0.00.",
                    }
                elif paid_amount > 0 or paid_qty > 0:
                    suggested_amount = float(remaining_cat_due)
                    return {
                        'success': True,
                        'status': 'success',
                        'student_name': student.full_name,
                        'class_name': class_level.name if class_level else '',
                        'privilege': privilege,
                        'privilege_display': student.get_privilege_display(),
                        'standard_amount': float(base_amount),
                        'discount_amount': float(discount_amount),
                        'discount_percent': float(discount_pct),
                        'net_amount': suggested_amount,
                        'amount': suggested_amount,
                        'total_paid': paid_amount,
                        'remaining_annual_due': suggested_amount,
                        'is_tuition': is_tuition,
                        'explanation': f"Remaining Balance for {matched_fs.category.name}: ৳{suggested_amount:,.2f} (Annual Fee: ৳{float(net_annual_amount):,.2f} − Already Paid: ৳{paid_amount:,.2f})",
                    }

    # Fallback to default benchmarks if not configured
    if base_amount == Decimal('0.00') and class_level:
        templates = get_default_fee_structure_templates_for_class(class_level)
        matched_t = None
        if 'tuition' in title_lower:
            is_tuition = True
            matched_t = next((t for t in templates if t['is_tuition']), None)
        elif 'exam' in title_lower:
            matched_t = next((t for t in templates if 'exam' in t['name'].lower()), None)
        elif 'admission' in title_lower or 'session' in title_lower:
            matched_t = next((t for t in templates if 'session' in t['name'].lower() or 'admission' in t['name'].lower()), None)
        elif 'lab' in title_lower or 'ict' in title_lower:
            matched_t = next((t for t in templates if 'lab' in t['name'].lower()), None)
        elif 'sports' in title_lower or 'cultural' in title_lower:
            matched_t = next((t for t in templates if 'sports' in t['name'].lower()), None)

        if matched_t:
            base_amount = matched_t['amount']
            is_tuition = matched_t['is_tuition']

    discount_pct = tuition_pct if is_tuition else other_pct
    discount_amount = round(base_amount * (discount_pct / Decimal('100.00')), 2)
    net_amount = base_amount - discount_amount

    explanation = ""
    if discount_pct > Decimal('0.00'):
        explanation = f"{discount_pct:g}% {student.get_privilege_display()} concession applied (Standard: ৳{base_amount:g} → Net: ৳{net_amount:g})"
    elif base_amount > Decimal('0.00'):
        explanation = f"Standard {student.get_privilege_display()} rate (৳{base_amount:g})"

    return {
        'success': True,
        'status': 'success',
        'student_name': student.full_name,
        'class_name': class_level.name if class_level else '',
        'privilege': privilege,
        'privilege_display': student.get_privilege_display(),
        'standard_amount': float(base_amount),
        'discount_amount': float(discount_amount),
        'discount_percent': float(discount_pct),
        'net_amount': float(net_amount),
        'amount': float(net_amount),
        'is_tuition': is_tuition,
        'explanation': explanation,
    }


def amount_to_taka_words(amount):
    """
    Converts a numeric amount to Bangladeshi Taka words (e.g. 'Two Thousand Seven Hundred Forty Taka Only').
    Handles thousands, lakhs, and crores according to Bangladesh financial conventions.
    """
    try:
        amt = Decimal(str(amount))
    except Exception:
        return 'Zero Taka Only'

    if amt == Decimal('0.00') or amt == 0:
        return 'Zero Taka Only'

    ones = [
        '', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
        'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
        'Seventeen', 'Eighteen', 'Nineteen'
    ]
    tens = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']

    def num_to_words(n):
        if n == 0:
            return ''
        elif n < 20:
            return ones[n]
        elif n < 100:
            return tens[n // 10] + (' ' + ones[n % 10] if n % 10 != 0 else '')
        elif n < 1000:
            return ones[n // 100] + ' Hundred' + (' ' + num_to_words(n % 100) if n % 100 != 0 else '')
        elif n < 100000:  # up to 99,999 (Thousand)
            return num_to_words(n // 1000) + ' Thousand' + (' ' + num_to_words(n % 1000) if n % 1000 != 0 else '')
        elif n < 10000000:  # up to 99,99,999 (Lakh)
            return num_to_words(n // 100000) + ' Lakh' + (' ' + num_to_words(n % 100000) if n % 100000 != 0 else '')
        else:  # Crore
            return num_to_words(n // 10000000) + ' Crore' + (' ' + num_to_words(n % 10000000) if n % 10000000 != 0 else '')

    taka = int(amt)
    paisa = int(round((amt - taka) * 100))

    taka_part = num_to_words(taka).strip()
    words = f"{taka_part} Taka" if taka_part else "Zero Taka"
    if paisa > 0:
        words += f" and {num_to_words(paisa).strip()} Paisa"
    words += " Only"
    return words


def _match_fee_category_by_text(text, categories_longest_first):
    """Best-effort category matching for legacy single-title invoices or custom descriptions."""
    text_lower = (text or '').strip().lower()
    if not text_lower:
        return None
    for cat in categories_longest_first:
        if cat.name.lower() in text_lower:
            return cat
    if 'tuition' in text_lower:
        for cat in categories_longest_first:
            if cat.is_tuition or 'tuition' in cat.name.lower():
                return cat
    return None


def get_category_wise_fee_collection_report(
    school=None,
    session=None,
    class_level=None,
    section=None,
    start_date=None,
    end_date=None,
    payment_method=None,
):
    """
    Aggregates total fees invoiced, collected, and due per FeeCategory for a school.
    Attributes multi-item and partial payments proportionally across each invoice's line items
    and preserves unmatched custom items under 'Uncategorized / Custom Fees' so totals reconcile.
    """
    from django.db.models import Exists, OuterRef
    from core.models import get_tenant_school_filter
    from .models import FeeInvoice, FeePayment

    categories = list(
        FeeCategory.objects.filter(get_tenant_school_filter(school)).order_by('name')
    )
    categories_longest_first = sorted(categories, key=lambda c: len(c.name), reverse=True)

    buckets = {}
    for cat in categories:
        buckets[cat.id] = {
            'category_id': cat.id,
            'category_name': cat.name,
            'frequency': cat.frequency,
            'frequency_display': cat.get_frequency_display(),
            'is_tuition': cat.is_tuition,
            'invoiced_amount': Decimal('0.00'),
            'collected_amount': Decimal('0.00'),
            'all_paid_amount': Decimal('0.00'),
            'invoice_ids': set(),
            'paid_invoice_ids': set(),
            'item_count': 0,
        }

    uncat_key = 'uncategorized'
    uncat_bucket = {
        'category_id': None,
        'category_name': 'Other / Custom Fees',
        'frequency': 'CUSTOM',
        'frequency_display': 'Custom / Single Title',
        'is_tuition': False,
        'invoiced_amount': Decimal('0.00'),
        'collected_amount': Decimal('0.00'),
        'all_paid_amount': Decimal('0.00'),
        'invoice_ids': set(),
        'paid_invoice_ids': set(),
        'item_count': 0,
    }

    invoices_qs = (
        FeeInvoice.objects.filter(get_tenant_school_filter(school))
        .select_related('session', 'student')
        .prefetch_related('items__category', 'payments')
    )
    if session:
        invoices_qs = invoices_qs.filter(session=session)
    if class_level or section:
        enr_sub = StudentEnrollment.objects.filter(
            student_id=OuterRef('student_id'),
            session_id=OuterRef('session_id'),
        )
        if class_level:
            enr_sub = enr_sub.filter(class_level=class_level)
        if section:
            enr_sub = enr_sub.filter(section=section)
        invoices_qs = invoices_qs.filter(Exists(enr_sub))

    method_totals = {code: Decimal('0.00') for code, _ in FeePayment.PAYMENT_METHODS}
    method_labels = dict(FeePayment.PAYMENT_METHODS)
    has_payment_filter = bool(start_date or end_date or payment_method)

    total_collected = Decimal('0.00')
    total_invoiced = Decimal('0.00')
    total_all_paid = Decimal('0.00')
    total_payments_count = 0
    matched_invoice_count = 0

    for inv in invoices_qs:
        all_payments = list(inv.payments.all())
        filtered_payments = []
        for p in all_payments:
            if start_date and p.payment_date < start_date:
                continue
            if end_date and p.payment_date > end_date:
                continue
            if payment_method and p.payment_method != payment_method:
                continue
            filtered_payments.append(p)
            method_totals[p.payment_method] = method_totals.get(p.payment_method, Decimal('0.00')) + Decimal(str(p.amount_paid))

        period_paid = sum((Decimal(str(p.amount_paid)) for p in filtered_payments), Decimal('0.00'))
        all_paid = sum((Decimal(str(p.amount_paid)) for p in all_payments), Decimal('0.00'))
        inv_total = Decimal(str(inv.total_amount or 0))

        # When filtering by payment date/method, only count invoices with matching payments toward collection,
        # while still attributing invoiced/due amounts cleanly when no payment-only filter is applied.
        total_collected += period_paid
        total_payments_count += len(filtered_payments)
        if not has_payment_filter or period_paid > 0:
            matched_invoice_count += 1
        if not has_payment_filter:
            total_invoiced += inv_total
            total_all_paid += all_paid

        items = list(inv.items.all())
        if items:
            items_sum = sum((Decimal(str(it.total_amount or 0)) for it in items), Decimal('0.00'))
            denom = items_sum if items_sum > 0 else inv_total
            for it in items:
                matched_cat = it.category
                if not matched_cat or matched_cat.id not in buckets:
                    matched_cat = _match_fee_category_by_text(it.description, categories_longest_first)
                target = buckets[matched_cat.id] if (matched_cat and matched_cat.id in buckets) else uncat_bucket

                it_amt = Decimal(str(it.total_amount or 0))
                if denom > 0:
                    ratio = it_amt / denom
                    it_period_paid = period_paid * ratio
                    it_all_paid = all_paid * ratio
                else:
                    it_period_paid = Decimal('0.00')
                    it_all_paid = Decimal('0.00')

                target['collected_amount'] += it_period_paid
                if not has_payment_filter:
                    target['invoiced_amount'] += it_amt
                    target['all_paid_amount'] += it_all_paid
                    target['invoice_ids'].add(inv.id)
                elif period_paid > 0:
                    target['invoiced_amount'] += it_amt
                    target['all_paid_amount'] += it_all_paid
                    target['invoice_ids'].add(inv.id)

                if it_period_paid > 0:
                    target['paid_invoice_ids'].add(inv.id)
                target['item_count'] += 1
        else:
            matched_cat = _match_fee_category_by_text(inv.title, categories_longest_first)
            target = buckets[matched_cat.id] if (matched_cat and matched_cat.id in buckets) else uncat_bucket

            target['collected_amount'] += period_paid
            if not has_payment_filter or period_paid > 0:
                target['invoiced_amount'] += inv_total
                target['all_paid_amount'] += all_paid
                target['invoice_ids'].add(inv.id)
            if period_paid > 0:
                target['paid_invoice_ids'].add(inv.id)
            target['item_count'] += 1

    all_rows = list(buckets.values())
    if (
        uncat_bucket['invoiced_amount'] > 0
        or uncat_bucket['collected_amount'] > 0
        or uncat_bucket['item_count'] > 0
    ):
        all_rows.append(uncat_bucket)

    q2 = Decimal('0.01')
    report_rows = []
    for row in all_rows:
        invoiced = row['invoiced_amount'].quantize(q2)
        collected = row['collected_amount'].quantize(q2)
        all_paid_q = row['all_paid_amount'].quantize(q2)
        due = max(Decimal('0.00'), invoiced - all_paid_q).quantize(q2)
        share_pct = (
            ((collected / total_collected) * Decimal('100')).quantize(Decimal('0.1'))
            if total_collected > 0
            else Decimal('0.0')
        )
        collection_rate = (
            min(Decimal('100.0'), ((all_paid_q / invoiced) * Decimal('100')).quantize(Decimal('0.1')))
            if invoiced > 0
            else Decimal('0.0')
        )
        report_rows.append({
            'category_id': row['category_id'],
            'category_name': row['category_name'],
            'frequency': row['frequency'],
            'frequency_display': row['frequency_display'],
            'is_tuition': row['is_tuition'],
            'invoiced_amount': invoiced,
            'collected_amount': collected,
            'due_amount': due,
            'invoice_count': len(row['invoice_ids']),
            'paid_invoice_count': len(row['paid_invoice_ids']),
            'share_percent': share_pct,
            'collection_rate': collection_rate,
        })

    report_rows.sort(
        key=lambda r: (-r['collected_amount'], -r['invoiced_amount'], r['category_name'].lower())
    )

    grand_invoiced = (
        sum((r['invoiced_amount'] for r in report_rows), Decimal('0.00'))
        if has_payment_filter
        else total_invoiced
    ).quantize(q2)
    grand_collected = total_collected.quantize(q2)
    grand_due = max(
        Decimal('0.00'),
        (sum((r['due_amount'] for r in report_rows), Decimal('0.00')) if has_payment_filter else (total_invoiced - total_all_paid)),
    ).quantize(q2)

    method_breakdown = [
        {
            'code': code,
            'label': method_labels.get(code, code),
            'amount': method_totals.get(code, Decimal('0.00')).quantize(q2),
        }
        for code, _ in FeePayment.PAYMENT_METHODS
    ]

    return {
        'rows': report_rows,
        'total_collected': grand_collected,
        'total_invoiced': grand_invoiced,
        'total_due': grand_due,
        'payments_count': total_payments_count,
        'invoices_count': matched_invoice_count,
        'method_breakdown': method_breakdown,
        'has_payment_filter': has_payment_filter,
    }

