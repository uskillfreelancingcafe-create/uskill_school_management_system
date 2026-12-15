from datetime import date
from decimal import Decimal
from django.utils import timezone
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from students.models import Student, StudentEnrollment
from staff.models import StaffProfile, Department
from finance.models import (
    FeeCategory, FeeStructure, FeeInvoice, FeeInvoiceItem, FeePayment,
    Income, IncomeCategory, Expense, ExpenseCategory, SalaryPayment,
    PrivilegeWaiverRule
)
from finance.forms import FeeInvoiceForm, FeeStructureForm
from finance.services import (
    calculate_student_annual_fee, calculate_fee_for_title,
    seed_standard_fee_structures, get_fee_title_choices
)

User = get_user_model()

class FinanceModelTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        self.student = Student.objects.create(
            admission_number="ADM-FIN-01",
            first_name="Ada",
            last_name="Lovelace",
            gender="F",
            date_of_birth=date(2011, 12, 10),
            parent_name="Lord Byron",
            parent_phone="555-1815",
            address="London"
        )
        self.teacher_user = User.objects.create_user(username='babbage', password='password', role=User.Role.TEACHER)
        self.dept = Department.objects.create(name="Computing")
        self.staff = StaffProfile.objects.create(
            user=self.teacher_user,
            employee_id="EMP-FIN-01",
            department=self.dept,
            gender="M",
            date_of_joining=date(2024, 1, 1),
            basic_salary=4000.00
        )

    def test_fee_structure_str(self):
        cat = FeeCategory.objects.create(name="Tuition Fee")
        fs = FeeStructure.objects.create(session=self.session, class_level=self.class_level, category=cat, amount=1200.00)
        self.assertEqual(str(fs), "Grade 10 - Tuition Fee: $1200.0")

        # 2 terms for PER_TERM
        exam_cat = FeeCategory.objects.create(name="Term Exam Fee", frequency='PER_TERM')
        fs_exam = FeeStructure.objects.create(session=self.session, class_level=self.class_level, category=exam_cat, amount=300.00)
        self.assertEqual(fs_exam.annual_amount, Decimal('600.00'))  # 300 * 2 = 600

    def test_invoice_creation_and_payment_status_transitions(self):
        invoice = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Term 1 Tuition & Lab Fee",
            total_amount=1000.00,
            due_date=date(2026, 2, 1)
        )
        self.assertTrue(invoice.invoice_number.startswith("INV-"))
        self.assertEqual(invoice.status, 'UNPAID')
        self.assertEqual(invoice.total_paid, 0)
        self.assertEqual(invoice.balance_due, 1000.00)

        # 1. Partial payment of $400
        payment1 = FeePayment.objects.create(
            invoice=invoice,
            amount_paid=400.00,
            payment_method='CASH',
            payment_date=date(2026, 1, 20)
        )
        invoice.refresh_from_db()
        self.assertTrue(payment1.receipt_number.startswith("REC-"))
        self.assertEqual(invoice.status, 'PARTIAL')
        self.assertEqual(invoice.total_paid, 400.00)
        self.assertEqual(invoice.balance_due, 600.00)

        # 2. Remaining payment of $600
        payment2 = FeePayment.objects.create(
            invoice=invoice,
            amount_paid=600.00,
            payment_method='BANK',
            payment_date=date(2026, 1, 25)
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'PAID')
        self.assertEqual(invoice.total_paid, 1000.00)
        self.assertEqual(invoice.balance_due, 0.00)

    def test_salary_payment_net_salary_calculation(self):
        sal = SalaryPayment.objects.create(
            staff=self.staff,
            month='03',
            year=2026,
            basic_salary=4000.00,
            allowances=500.00,
            deductions=200.00,
            status='PAID',
            payment_date=date(2026, 3, 31)
        )
        # Net salary = (4000 + 500) - 200 = 4300
        self.assertEqual(float(sal.net_salary), 4300.00)


class FinanceViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_fin', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.student = Student.objects.create(
            admission_number="ADM-FIN-02",
            first_name="Grace",
            last_name="Hopper",
            gender="F",
            date_of_birth=date(2011, 12, 9),
            parent_name="Walter Hopper",
            parent_phone="555-1906",
            address="New York"
        )
        self.invoice = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Term 1 Tuition",
            total_amount=500.00,
            due_date=date(2026, 2, 1)
        )

    def test_invoice_list_and_filter(self):
        res = self.client.get(reverse('invoice_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Grace Hopper")
        self.assertContains(res, self.invoice.invoice_number)

        # Status filter
        res_unpaid = self.client.get(reverse('invoice_list'), {'status': 'UNPAID'})
        self.assertEqual(res_unpaid.status_code, 200)
        self.assertContains(res_unpaid, self.invoice.invoice_number)

        res_paid = self.client.get(reverse('invoice_list'), {'status': 'PAID'})
        self.assertEqual(res_paid.status_code, 200)
        self.assertNotContains(res_paid, self.invoice.invoice_number)

    def test_invoice_create_post(self):
        post_data = {
            'student': self.student.id,
            'session': self.session.id,
            'title': 'Library & Sports Fee',
            'total_amount': '150.00',
            'due_date': '2026-03-01',
        }
        res = self.client.post(reverse('invoice_create'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(FeeInvoice.objects.filter(title='Library & Sports Fee').exists())

    def test_record_payment_post(self):
        post_url = reverse('record_payment', args=[self.invoice.id])
        post_data = {
            'amount_paid': '500.00',
            'payment_method': 'CASH',
            'payment_date': '2026-01-15',
            'transaction_id': 'TRX-12345',
        }
        res = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.invoice.refresh_from_db()
        self.assertEqual(self.invoice.status, 'PAID')
        self.assertEqual(self.invoice.total_paid, 500.00)

    def test_cashflow_list_get_and_post_actions(self):
        res = self.client.get(reverse('cashflow_list'))
        self.assertEqual(res.status_code, 200)

        inc_cat = IncomeCategory.objects.create(name="Grants")
        exp_cat = ExpenseCategory.objects.create(name="Utilities")

        # POST add income
        inc_data = {
            'action': 'add_income',
            'title': 'Science Fair Donation',
            'category': inc_cat.id,
            'amount': '2500.00',
            'date': '2026-02-10',
        }
        res_inc = self.client.post(reverse('cashflow_list'), data=inc_data, follow=True)
        self.assertEqual(res_inc.status_code, 200)
        self.assertTrue(Income.objects.filter(title='Science Fair Donation').exists())

        # POST add expense
        exp_data = {
            'action': 'add_expense',
            'title': 'Electricity Bill Jan 2026',
            'category': exp_cat.id,
            'amount': '450.00',
            'date': '2026-02-05',
        }
        res_exp = self.client.post(reverse('cashflow_list'), data=exp_data, follow=True)
        self.assertEqual(res_exp.status_code, 200)
        self.assertTrue(Expense.objects.filter(title='Electricity Bill Jan 2026').exists())

    def test_invoice_pdf_view(self):
        url = reverse('invoice_pdf', args=[self.invoice.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertIn(f"receipt_{self.invoice.invoice_number}", res['Content-Disposition'])
        self.assertTrue(res.content.startswith(b'%PDF-'))
        self.assertGreater(len(res.content), 1000)

    def test_invoice_detail_renders_redesigned_challan(self):
        url = reverse('invoice_detail', args=[self.invoice.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "FEE DEPOSIT CHALLAN")
        self.assertContains(res, "1. Bank Copy")
        self.assertContains(res, "2. Student Copy")
        self.assertContains(res, "3. School Copy")
        self.assertContains(res, reverse('invoice_delete', args=[self.invoice.id]))

    def test_invoice_delete_view_get_and_post(self):
        # Non-admin student cannot delete
        student_user = User.objects.create_user(username='stu_user_del', password='password', role=User.Role.STUDENT)
        self.client.force_login(student_user)
        del_url = reverse('invoice_delete', args=[self.invoice.id])
        res_stu = self.client.get(del_url, follow=True)
        self.assertContains(res_stu, "Permission denied")
        self.assertTrue(FeeInvoice.objects.filter(id=self.invoice.id).exists())

        # Admin GET confirmation
        self.client.force_login(self.admin)
        res_get = self.client.get(del_url)
        self.assertEqual(res_get.status_code, 200)
        self.assertContains(res_get, "Confirm Invoice Deletion")
        self.assertContains(res_get, self.invoice.invoice_number)

        # Admin POST delete
        res_post = self.client.post(del_url, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertContains(res_post, "has been deleted")
        self.assertFalse(FeeInvoice.objects.filter(id=self.invoice.id).exists())

    def test_record_payment_form_prefills_balance_due_and_current_date(self):
        url = reverse('invoice_detail', args=[self.invoice.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        form = res.context['payment_form']
        today = timezone.localdate()
        self.assertEqual(form.initial['payment_date'], today)
        self.assertEqual(form.initial['amount_paid'], self.invoice.balance_due)

        today_str = today.strftime('%Y-%m-%d')
        self.assertContains(res, f'value="{today_str}"')
        self.assertContains(res, f'value="{self.invoice.balance_due:.2f}"')


class AnnualFeeCalculationTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        self.section = Section.objects.create(name="A", class_level=self.class_level)

        # 5 students covering all privilege types
        self.student_reg = Student.objects.create(
            admission_number="ADM-REG-01", first_name="Rahim", last_name="Ahmed",
            gender="M", date_of_birth=date(2012, 1, 1), privilege='REGULAR'
        )
        StudentEnrollment.objects.create(
            student=self.student_reg, session=self.session, class_level=self.class_level,
            section=self.section, roll_number="1"
        )

        self.student_half = Student.objects.create(
            admission_number="ADM-HALF-02", first_name="Karim", last_name="Hasan",
            gender="M", date_of_birth=date(2012, 2, 2), privilege='HALF_TUITION'
        )
        StudentEnrollment.objects.create(
            student=self.student_half, session=self.session, class_level=self.class_level,
            section=self.section, roll_number="2"
        )

        self.student_sch = Student.objects.create(
            admission_number="ADM-SCH-03", first_name="Fatima", last_name="Khatun",
            gender="F", date_of_birth=date(2012, 3, 3), privilege='SCHOLARSHIP'
        )
        StudentEnrollment.objects.create(
            student=self.student_sch, session=self.session, class_level=self.class_level,
            section=self.section, roll_number="3"
        )

        self.student_donor = Student.objects.create(
            admission_number="ADM-DONOR-04", first_name="Amina", last_name="Begum",
            gender="F", date_of_birth=date(2012, 4, 4), privilege='DONOR_FAMILY'
        )
        StudentEnrollment.objects.create(
            student=self.student_donor, session=self.session, class_level=self.class_level,
            section=self.section, roll_number="4"
        )

        self.student_spec = Student.objects.create(
            admission_number="ADM-SPEC-05", first_name="Tariq", last_name="Islam",
            gender="M", date_of_birth=date(2012, 5, 5), privilege='SPECIAL_WAIVER'
        )
        StudentEnrollment.objects.create(
            student=self.student_spec, session=self.session, class_level=self.class_level,
            section=self.section, roll_number="5"
        )

        # Standard Fee Categories and Structures
        self.cat_tuition = FeeCategory.objects.create(name="Tuition Fee", frequency='MONTHLY', is_tuition=True)
        self.cat_session = FeeCategory.objects.create(name="Annual Session Fee", frequency='ANNUAL', is_tuition=False)
        self.cat_exam = FeeCategory.objects.create(name="Examination Fee", frequency='PER_TERM', is_tuition=False)

        # Monthly $1000 * 12 = $12,000
        FeeStructure.objects.create(session=self.session, class_level=self.class_level, category=self.cat_tuition, amount=1000.00)
        # Annual $2000 * 1 = $2,000
        FeeStructure.objects.create(session=self.session, class_level=self.class_level, category=self.cat_session, amount=2000.00)
        # Per Term $500 * 2 = $1,000 (2 exam terms per year)
        FeeStructure.objects.create(session=self.session, class_level=self.class_level, category=self.cat_exam, amount=500.00)
        # Total standard gross = 12000 + 2000 + 1000 = 15000

    def test_regular_student_annual_fee(self):
        calc = calculate_student_annual_fee(self.student_reg, self.session)
        self.assertEqual(calc['standard_annual_total'], Decimal('15000.00'))
        self.assertEqual(calc['total_discount'], Decimal('0.00'))
        self.assertEqual(calc['net_annual_total'], Decimal('15000.00'))
        self.assertEqual(calc['remaining_annual_due'], Decimal('15000.00'))

    def test_half_tuition_student_annual_fee(self):
        calc = calculate_student_annual_fee(self.student_half, self.session)
        self.assertEqual(calc['standard_annual_total'], Decimal('15000.00'))
        # 50% discount on tuition ($12,000) = $6,000; non-tuition discount = $0
        self.assertEqual(calc['total_discount'], Decimal('6000.00'))
        self.assertEqual(calc['net_annual_total'], Decimal('9000.00'))
        self.assertEqual(calc['remaining_annual_due'], Decimal('9000.00'))

    def test_scholarship_student_annual_fee(self):
        calc = calculate_student_annual_fee(self.student_sch, self.session)
        self.assertEqual(calc['standard_annual_total'], Decimal('15000.00'))
        # 100% discount on tuition ($12,000) = $12,000; non-tuition discount = $0
        self.assertEqual(calc['total_discount'], Decimal('12000.00'))
        self.assertEqual(calc['net_annual_total'], Decimal('3000.00'))

    def test_donor_family_student_annual_fee(self):
        calc = calculate_student_annual_fee(self.student_donor, self.session)
        self.assertEqual(calc['standard_annual_total'], Decimal('15000.00'))
        # 100% discount on tuition only ($12,000) = $12,000; non-tuition discount = $0
        self.assertEqual(calc['total_discount'], Decimal('12000.00'))
        self.assertEqual(calc['net_annual_total'], Decimal('3000.00'))
        self.assertEqual(calc['remaining_annual_due'], Decimal('3000.00'))

    def test_special_waiver_student_annual_fee(self):
        calc = calculate_student_annual_fee(self.student_spec, self.session)
        self.assertEqual(calc['standard_annual_total'], Decimal('15000.00'))
        # 50% on tuition ($6,000) + 25% on other ($3,000 * 0.25 = $750) = $6,750
        self.assertEqual(calc['total_discount'], Decimal('6750.00'))
        self.assertEqual(calc['net_annual_total'], Decimal('8250.00'))

    def test_calculate_fee_for_title_helper(self):
        # Tuition fee for regular student = $1000
        res_reg = calculate_fee_for_title(self.student_reg, self.session, "Monthly Tuition Fee (January)")
        self.assertEqual(res_reg['status'], 'success')
        self.assertEqual(res_reg['amount'], 1000.0)

        # Tuition fee for half-tuition student = $500
        res_half = calculate_fee_for_title(self.student_half, self.session, "Monthly Tuition Fee (January)")
        self.assertEqual(res_half['amount'], 500.0)

        # Tuition fee for scholarship student = $0
        res_sch = calculate_fee_for_title(self.student_sch, self.session, "Monthly Tuition Fee (January)")
        self.assertEqual(res_sch['amount'], 0.0)


class FeeInvoiceFormTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.student = Student.objects.create(
            admission_number="ADM-FORM-01", first_name="Bilal", last_name="Khan",
            gender="M", date_of_birth=date(2011, 5, 5)
        )

    def test_standard_title_choice_selection(self):
        form = FeeInvoiceForm(data={
            'student': self.student.id,
            'session': self.session.id,
            'title': 'Monthly Tuition Fee (January)',
            'total_amount': '1200.00',
            'due_date': '2026-01-31',
        })
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['title'], 'Monthly Tuition Fee (January)')

    def test_custom_title_handling(self):
        form = FeeInvoiceForm(data={
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': 'Robotics Competition Registration',
            'total_amount': '250.00',
            'due_date': '2026-03-15',
        })
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['title'], 'Robotics Competition Registration')

    def test_custom_title_missing_error(self):
        form = FeeInvoiceForm(data={
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': '',
            'total_amount': '250.00',
            'due_date': '2026-03-15',
        })
        self.assertFalse(form.is_valid())
        self.assertIn('custom_title', form.errors)

    def test_backward_compatible_arbitrary_string(self):
        form = FeeInvoiceForm(data={
            'student': self.student.id,
            'session': self.session.id,
            'title': 'Mid-Term Lab Assessment Fee',
            'total_amount': '450.00',
            'due_date': '2026-04-01',
        })
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data['title'], 'Mid-Term Lab Assessment Fee')


class FinanceViewsExtendedTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_fin_ext', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.session = AcademicSession.objects.create(
            name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 7", numeric_order=7)
        self.section = Section.objects.create(name="A", class_level=self.class_level)

        self.student = Student.objects.create(
            admission_number="ADM-FIN-EXT", first_name="Zubair", last_name="Hossain",
            gender="M", date_of_birth=date(2012, 6, 6), privilege='HALF_TUITION'
        )
        StudentEnrollment.objects.create(
            student=self.student, session=self.session, class_level=self.class_level,
            section=self.section, roll_number="12"
        )

        self.cat_tuition = FeeCategory.objects.create(name="Tuition Fee", frequency='MONTHLY', is_tuition=True)
        FeeStructure.objects.create(session=self.session, class_level=self.class_level, category=self.cat_tuition, amount=800.00)

    def test_api_calculate_fee_endpoint(self):
        url = reverse('api_calculate_fee')
        res = self.client.get(url, {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'Monthly Tuition Fee (February)'
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'success')
        self.assertEqual(data['amount'], 400.0)  # 50% waiver of 800
        self.assertEqual(data['privilege'], 'HALF_TUITION')
        self.assertTrue(data['is_tuition'])

    def test_student_annual_fees_view_and_csv_export(self):
        # 1. HTML view
        res = self.client.get(reverse('student_annual_fees'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Zubair Hossain")
        self.assertContains(res, "Half Tuition")

        # 2. Filter by privilege
        res_filt = self.client.get(reverse('student_annual_fees'), {'privilege': 'HALF_TUITION'})
        self.assertEqual(res_filt.status_code, 200)
        self.assertContains(res_filt, "Zubair Hossain")

        res_none = self.client.get(reverse('student_annual_fees'), {'privilege': 'SCHOLARSHIP'})
        self.assertEqual(res_none.status_code, 200)
        self.assertNotContains(res_none, "Zubair Hossain")

        # 3. CSV export
        res_csv = self.client.get(reverse('student_annual_fees'), {'export': 'csv'})
        self.assertEqual(res_csv.status_code, 200)
        self.assertEqual(res_csv['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('attachment; filename="student_annual_fees_', res_csv['Content-Disposition'])
        self.assertIn("ADM-FIN-EXT", res_csv.content.decode('utf-8'))
        self.assertIn("Zubair Hossain", res_csv.content.decode('utf-8'))

    def test_fee_structure_list_and_seeding(self):
        # 1. GET page
        res = self.client.get(reverse('fee_structure_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Grade 7")
        self.assertContains(res, "Tuition Fee")

        # 2. Seed default fee structures
        res_seed = self.client.post(reverse('fee_structure_list'), {'action': 'seed_defaults'}, follow=True)
        self.assertEqual(res_seed.status_code, 200)
        # Verify additional categories created (Session Fee, Exam Fee, etc.)
        self.assertTrue(FeeCategory.objects.filter(name='Annual Session Fee').exists())
        self.assertTrue(FeeStructure.objects.filter(session=self.session, class_level=self.class_level).count() >= 3)

        # 3. Add fee structure via POST
        new_cat = FeeCategory.objects.create(name="Sports & Gymnasium", frequency='ANNUAL')
        res_add = self.client.post(reverse('fee_structure_list'), {
            'action': 'create_structure',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'category': new_cat.id,
            'amount': '300.00',
        }, follow=True)
        self.assertEqual(res_add.status_code, 200)
        self.assertTrue(FeeStructure.objects.filter(category=new_cat, class_level=self.class_level).exists())

        # 4. Remove fee structure via POST
        fs_to_delete = FeeStructure.objects.filter(category=new_cat, class_level=self.class_level).first()
        res_del = self.client.post(reverse('fee_structure_list'), {
            'action': 'delete_structure',
            'structure_id': fs_to_delete.id,
        }, follow=True)
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(FeeStructure.objects.filter(id=fs_to_delete.id).exists())

    def test_save_grade_fee_matrix(self):
        class6 = ClassLevel.objects.create(name="Class 6", numeric_order=6)
        class10 = ClassLevel.objects.create(name="Class 10", numeric_order=10)

        # POST bulk matrix save
        matrix_data = {
            'action': 'save_matrix',
            f'fee_{self.cat_tuition.id}_{class6.id}': '120.00',
            f'fee_{self.cat_tuition.id}_{class10.id}': '200.00',
        }
        res = self.client.post(reverse('fee_structure_list'), data=matrix_data, follow=True)
        self.assertEqual(res.status_code, 200)

        fs6 = FeeStructure.objects.get(session=self.session, class_level=class6, category=self.cat_tuition)
        fs10 = FeeStructure.objects.get(session=self.session, class_level=class10, category=self.cat_tuition)
        self.assertEqual(fs6.amount, Decimal('120.00'))
        self.assertEqual(fs10.amount, Decimal('200.00'))

    def test_update_single_structure_action(self):
        fs = FeeStructure.objects.filter(session=self.session, class_level=self.class_level, category=self.cat_tuition).first()
        res = self.client.post(reverse('fee_structure_list'), {
            'action': 'update_structure',
            'structure_id': fs.id,
            'amount': '135.00',
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        fs.refresh_from_db()
        self.assertEqual(fs.amount, Decimal('135.00'))

    def test_progressive_default_benchmarks(self):
        from finance.services import get_default_fee_structure_templates_for_class
        cl6 = ClassLevel(name="Class 6", numeric_order=6)
        cl10 = ClassLevel(name="Class 10", numeric_order=10)

        t6 = get_default_fee_structure_templates_for_class(cl6)
        t10 = get_default_fee_structure_templates_for_class(cl10)

        t6_tuition = next(item['amount'] for item in t6 if item['name'] == 'Tuition Fee')
        t10_tuition = next(item['amount'] for item in t10 if item['name'] == 'Tuition Fee')

        self.assertEqual(t6_tuition, Decimal('120.00'))
        self.assertEqual(t10_tuition, Decimal('200.00'))


class FeeCategoryCRUDTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_cat', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.cat = FeeCategory.objects.create(
            name="Tuition Fee", frequency="MONTHLY", is_tuition=True, description="Monthly tuition"
        )

    def test_fee_category_list_view(self):
        res = self.client.get(reverse('fee_category_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Tuition Fee")
        self.assertContains(res, "Monthly (12x/yr)")

    def test_fee_category_create_action(self):
        res = self.client.post(reverse('fee_category_list'), {
            'action': 'create',
            'name': 'Annual Session Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Yearly development charge'
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(FeeCategory.objects.filter(name='Annual Session Fee').exists())
        created = FeeCategory.objects.get(name='Annual Session Fee')
        self.assertEqual(created.frequency, 'ANNUAL')
        self.assertFalse(created.is_tuition)

    def test_fee_category_update_action(self):
        res = self.client.post(reverse('fee_category_list'), {
            'action': 'update',
            'category_id': self.cat.id,
            'name': 'Updated Tuition Fee',
            'frequency': 'MONTHLY',
            'is_tuition': True,
            'description': 'Updated description'
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.cat.refresh_from_db()
        self.assertEqual(self.cat.name, 'Updated Tuition Fee')
        self.assertEqual(self.cat.description, 'Updated description')

    def test_fee_category_delete_action(self):
        to_delete = FeeCategory.objects.create(name="Temporary Fee", frequency="ANNUAL")
        res = self.client.post(reverse('fee_category_list'), {
            'action': 'delete',
            'category_id': to_delete.id,
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(FeeCategory.objects.filter(id=to_delete.id).exists())

    def test_fee_category_seed_defaults_action(self):
        res = self.client.post(reverse('fee_category_list'), {'action': 'seed_defaults'}, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(FeeCategory.objects.filter(name='Examination Fee').exists())
        self.assertTrue(FeeCategory.objects.filter(name='ICT & Computer Lab Fee').exists())
        self.assertTrue(FeeCategory.objects.filter(name='Sports & Cultural Fee').exists())

    def test_api_create_fee_category(self):
        url = reverse('api_create_fee_category')
        res = self.client.post(url, {
            'name': 'Robotics Lab Fee',
            'frequency': 'ANNUAL',
            'is_tuition': False,
            'description': 'Robotics workshop and hardware kit fee'
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['category']['name'], 'Robotics Lab Fee')
        self.assertEqual(data['category']['frequency'], 'ANNUAL')
        self.assertTrue(FeeCategory.objects.filter(name='Robotics Lab Fee').exists())

    def test_api_create_fee_category_duplicate_error(self):
        url = reverse('api_create_fee_category')
        res = self.client.post(url, {
            'name': 'Tuition Fee',  # already exists
            'frequency': 'MONTHLY',
        })
        self.assertEqual(res.status_code, 400)
        data = res.json()
        self.assertFalse(data['success'])
        self.assertIn('already exists', data['error'])

    def test_fee_category_edit_view(self):
        url = reverse('fee_category_edit', args=[self.cat.id])
        res_get = self.client.get(url)
        self.assertEqual(res_get.status_code, 200)

        res_post = self.client.post(url, {
            'name': 'Regular Tuition Fee',
            'frequency': 'MONTHLY',
            'is_tuition': True,
            'description': 'Direct edit test'
        }, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.cat.refresh_from_db()
        self.assertEqual(self.cat.name, 'Regular Tuition Fee')

    def test_fee_category_delete_view(self):
        cat_del = FeeCategory.objects.create(name="Discontinued Transport Fee", frequency="MONTHLY")
        url = reverse('fee_category_delete', args=[cat_del.id])
        res_get = self.client.get(url)
        self.assertEqual(res_get.status_code, 200)

        res_post = self.client.post(url, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertFalse(FeeCategory.objects.filter(id=cat_del.id).exists())


class MultiItemInvoiceAndPartialPaymentTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_multi', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.session = AcademicSession.objects.create(
            name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.class_6 = ClassLevel.objects.create(name="Class 6", numeric_order=6)
        self.section_a = Section.objects.create(name="A", class_level=self.class_6)

        # Student with Half Tuition Privilege
        self.student = Student.objects.create(
            admission_number="ADM-6001",
            first_name="Rafi",
            last_name="Ahmed",
            gender="M",
            date_of_birth=date(2013, 2, 2),
            privilege='HALF_TUITION'
        )
        StudentEnrollment.objects.create(
            student=self.student, session=self.session, class_level=self.class_6,
            section=self.section_a, roll_number="1"
        )

        # Fee Categories
        self.cat_session = FeeCategory.objects.create(name="Annual Session Fee", frequency='ANNUAL', is_tuition=False)
        self.cat_tuition = FeeCategory.objects.create(name="Tuition Fee", frequency='MONTHLY', is_tuition=True)
        self.cat_exam = FeeCategory.objects.create(name="Examination Fee", frequency='PER_TERM', is_tuition=False)
        self.cat_lab = FeeCategory.objects.create(name="ICT & Computer Lab Fee", frequency='ANNUAL', is_tuition=False)

        # Fee Structures for Class 6
        FeeStructure.objects.create(session=self.session, class_level=self.class_6, category=self.cat_session, amount=800.00)
        FeeStructure.objects.create(session=self.session, class_level=self.class_6, category=self.cat_tuition, amount=120.00)
        FeeStructure.objects.create(session=self.session, class_level=self.class_6, category=self.cat_exam, amount=200.00)
        FeeStructure.objects.create(session=self.session, class_level=self.class_6, category=self.cat_lab, amount=100.00)

    def test_api_student_fee_items(self):
        url = reverse('api_student_fee_items')
        res = self.client.get(url, {'student': self.student.id, 'session': self.session.id})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['student']['privilege'], 'HALF_TUITION')
        self.assertEqual(data['waiver_info']['tuition_pct'], 50.0)

        # Check fee items returned
        items = {item['category_name']: item for item in data['fee_items']}
        self.assertIn("Tuition Fee", items)
        self.assertIn("Annual Session Fee", items)
        self.assertIn("Examination Fee", items)
        self.assertIn("ICT & Computer Lab Fee", items)

        # Tuition fee base 120, 50% discount -> net 60
        self.assertEqual(items["Tuition Fee"]['base_unit_price'], 120.0)
        self.assertEqual(items["Tuition Fee"]['discount_percent'], 50.0)
        self.assertEqual(items["Tuition Fee"]['net_unit_price'], 60.0)

        # Session fee base 800, 0% discount -> net 800
        self.assertEqual(items["Annual Session Fee"]['base_unit_price'], 800.0)
        self.assertEqual(items["Annual Session Fee"]['net_unit_price'], 800.0)

    def test_multi_item_invoice_creation_with_line_items(self):
        """
        Tests creating an invoice with multiple fee components:
        Session fee (1x = 800) + 6 months Tuition (6 x 120 - 360 discount = 360) + 1 Exam (1x = 200) + Lab (1x = 100)
        Total = 800 + 360 + 200 + 100 = 1460.
        """
        import json
        items_payload = [
            {
                'category_id': self.cat_session.id,
                'description': 'Annual Session Fee',
                'unit_price': 800.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 800.00
            },
            {
                'category_id': self.cat_tuition.id,
                'description': 'Tuition Fee (6 Months)',
                'unit_price': 120.00,
                'quantity': 6,
                'discount_amount': 360.00,
                'total_amount': 360.00
            },
            {
                'category_id': self.cat_exam.id,
                'description': 'Examination Fee (1 Term)',
                'unit_price': 200.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 200.00
            },
            {
                'category_id': self.cat_lab.id,
                'description': 'ICT & Computer Lab Fee',
                'unit_price': 100.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 100.00
            },
        ]

        post_data = {
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': 'Fee Collection: Session (1x), Tuition (6 Mos), Exam (1 Term), Lab (1x)',
            'total_amount': '1460.00',
            'due_date': '2026-06-30',
            'invoice_items_json': json.dumps(items_payload),
        }

        res = self.client.post(reverse('invoice_create'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        invoice = FeeInvoice.objects.get(student=self.student, session=self.session)
        self.assertEqual(invoice.total_amount, Decimal('1460.00'))
        self.assertEqual(invoice.status, 'UNPAID')
        self.assertEqual(invoice.balance_due, Decimal('1460.00'))

        # Check that 4 line items were saved
        line_items = list(invoice.items.all().order_by('id'))
        self.assertEqual(len(line_items), 4)
        self.assertEqual(line_items[0].description, 'Annual Session Fee')
        self.assertEqual(line_items[0].total_amount, Decimal('800.00'))
        self.assertEqual(line_items[1].description, 'Tuition Fee (6 Months)')
        self.assertEqual(line_items[1].quantity, Decimal('6.00'))
        self.assertEqual(line_items[1].discount_amount, Decimal('360.00'))
        self.assertEqual(line_items[1].total_amount, Decimal('360.00'))

    def test_multi_item_invoice_with_immediate_partial_payment(self):
        """
        User creates invoice of 1460 and pays 1000 in cash immediately.
        Status should become PARTIAL with balance due 460.
        """
        import json
        items_payload = [
            {
                'category_id': self.cat_session.id,
                'description': 'Annual Session Fee',
                'unit_price': 800.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 800.00
            },
            {
                'category_id': self.cat_tuition.id,
                'description': 'Tuition Fee (6 Months)',
                'unit_price': 120.00,
                'quantity': 6,
                'discount_amount': 360.00,
                'total_amount': 360.00
            },
            {
                'category_id': self.cat_exam.id,
                'description': 'Examination Fee (1 Term)',
                'unit_price': 200.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 200.00
            },
            {
                'category_id': self.cat_lab.id,
                'description': 'ICT & Computer Lab Fee',
                'unit_price': 100.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 100.00
            },
        ]

        post_data = {
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': 'Fee Collection: Session (1x), Tuition (6 Mos), Exam (1 Term), Lab (1x)',
            'total_amount': '1460.00',
            'due_date': '2026-06-30',
            'invoice_items_json': json.dumps(items_payload),
            'collect_payment_now': '1',
            'amount_paid': '1000.00',
            'payment_method': 'CASH',
            'payment_date': '2026-01-15',
            'transaction_id': 'REC-CASH-001',
        }

        res = self.client.post(reverse('invoice_create'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        invoice = FeeInvoice.objects.get(student=self.student, session=self.session)
        self.assertEqual(invoice.total_amount, Decimal('1460.00'))
        self.assertEqual(invoice.total_paid, Decimal('1000.00'))
        self.assertEqual(invoice.balance_due, Decimal('460.00'))
        self.assertEqual(invoice.status, 'PARTIAL')

        # Check payment record
        payments = list(invoice.payments.all())
        self.assertEqual(len(payments), 1)
        self.assertEqual(payments[0].amount_paid, Decimal('1000.00'))
        self.assertEqual(payments[0].payment_method, 'CASH')
        self.assertEqual(payments[0].received_by, self.admin)

        # Verify invoice detail page renders line items and partial status
        detail_res = self.client.get(reverse('invoice_detail', args=[invoice.id]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, "Annual Session Fee")
        self.assertContains(detail_res, "Tuition Fee (6 Months)")
        self.assertContains(detail_res, "Partially Paid")
        self.assertContains(detail_res, "460.00")

    def test_subsequent_payment_recording_clears_balance(self):
        """
        Record a second partial payment clearing the remaining 460 balance -> status becomes PAID.
        """
        invoice = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Fee Collection Multi-Item",
            total_amount=Decimal('1460.00'),
            due_date=date(2026, 6, 30),
            status='PARTIAL'
        )
        # First payment: 1000
        FeePayment.objects.create(
            invoice=invoice,
            amount_paid=Decimal('1000.00'),
            payment_method='CASH',
            payment_date=date(2026, 1, 15),
            received_by=self.admin
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, 'PARTIAL')
        self.assertEqual(invoice.balance_due, Decimal('460.00'))

        # Record subsequent payment of 460 via record_payment view
        pay_url = reverse('record_payment', args=[invoice.id])
        res = self.client.post(pay_url, {
            'amount_paid': '460.00',
            'payment_method': 'MOBILE',
            'payment_date': '2026-02-01',
            'transaction_id': 'BKASH-998877',
        }, follow=True)
        self.assertEqual(res.status_code, 200)

        invoice.refresh_from_db()
        self.assertEqual(invoice.total_paid, Decimal('1460.00'))
        self.assertEqual(invoice.balance_due, Decimal('0.00'))
        self.assertEqual(invoice.status, 'PAID')
        self.assertEqual(invoice.payments.count(), 2)

    def test_pdf_generation_with_multi_items(self):
        invoice = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Fee Collection Multi-Item",
            total_amount=Decimal('1460.00'),
            due_date=date(2026, 6, 30)
        )
        FeeInvoiceItem.objects.create(
            invoice=invoice,
            category=self.cat_session,
            description="Annual Session Fee",
            unit_price=Decimal('800.00'),
            quantity=Decimal('1.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('800.00')
        )
        FeeInvoiceItem.objects.create(
            invoice=invoice,
            category=self.cat_tuition,
            description="Tuition Fee (6 Months)",
            unit_price=Decimal('120.00'),
            quantity=Decimal('6.00'),
            discount_amount=Decimal('360.00'),
            total_amount=Decimal('360.00')
        )

        res = self.client.get(reverse('invoice_pdf', args=[invoice.id]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertTrue(len(res.content) > 1000)

    def test_three_part_challan_layout_and_pdf(self):
        invoice = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Composite Fee Collection",
            total_amount=Decimal('2740.00'),
            due_date=date(2026, 12, 1)
        )
        FeeInvoiceItem.objects.create(
            invoice=invoice,
            category=self.cat_tuition,
            description="Tuition Fee (1 Month)",
            unit_price=Decimal('160.00'),
            quantity=Decimal('1.00'),
            discount_amount=Decimal('160.00'),
            total_amount=Decimal('0.00')
        )
        FeeInvoiceItem.objects.create(
            invoice=invoice,
            category=self.cat_exam,
            description="Term Examination Fee",
            unit_price=Decimal('600.00'),
            quantity=Decimal('1.00'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('600.00')
        )

        # Test invoice detail view context
        detail_res = self.client.get(reverse('invoice_detail', args=[invoice.id]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertIn('challan_copies', detail_res.context)
        self.assertEqual(len(detail_res.context['challan_copies']), 3)
        self.assertEqual(detail_res.context['challan_copies'][0]['title'], 'Bank Copy')
        self.assertEqual(detail_res.context['challan_copies'][1]['title'], 'Student Copy')
        self.assertEqual(detail_res.context['challan_copies'][2]['title'], 'School Copy')
        self.assertContains(detail_res, '1. Bank Copy')
        self.assertContains(detail_res, '2. Student Copy')
        self.assertContains(detail_res, '3. School Copy')
        self.assertContains(detail_res, 'Print 3-Part Bank Challan')

        # Test 3-part PDF endpoint
        pdf_res = self.client.get(reverse('invoice_pdf', args=[invoice.id]) + '?layout=3part')
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res['Content-Type'], 'application/pdf')
        self.assertTrue(pdf_res.content.startswith(b'%PDF-'))
        self.assertGreater(len(pdf_res.content), 2000)

        # Test single PDF endpoint
        single_pdf_res = self.client.get(reverse('invoice_pdf', args=[invoice.id]) + '?layout=single')
        self.assertEqual(single_pdf_res.status_code, 200)
        self.assertEqual(single_pdf_res['Content-Type'], 'application/pdf')
        self.assertTrue(single_pdf_res.content.startswith(b'%PDF-'))

    def test_amount_to_taka_words(self):
        from finance.services import amount_to_taka_words
        self.assertEqual(amount_to_taka_words(0), 'Zero Taka Only')
        self.assertEqual(amount_to_taka_words(Decimal('0.00')), 'Zero Taka Only')
        self.assertEqual(amount_to_taka_words(160), 'One Hundred Sixty Taka Only')
        self.assertEqual(amount_to_taka_words(2740), 'Two Thousand Seven Hundred Forty Taka Only')
        self.assertEqual(amount_to_taka_words(Decimal('5260.00')), 'Five Thousand Two Hundred Sixty Taka Only')
        self.assertEqual(amount_to_taka_words(Decimal('150000.00')), 'One Lakh Fifty Thousand Taka Only')
        self.assertEqual(amount_to_taka_words(Decimal('2740.50')), 'Two Thousand Seven Hundred Forty Taka and Fifty Paisa Only')

    def test_generate_new_invoice_deducts_already_paid_fees(self):
        """
        When a student has paid half the year's fees, creating a new invoice
        must reflect remaining balance due, NOT full year fees.
        """
        from datetime import date
        from finance.services import calculate_student_annual_fee

        # 1. Check initial full year fee
        ann_initial = calculate_student_annual_fee(self.student, self.session)
        full_net = float(ann_initial['net_annual_total'])
        self.assertGreater(full_net, 0)

        # 2. Student pays half-year invoice (Session Fee 800 + 6 mos Tuition 360 = 1160)
        inv1 = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Half Year Fee Invoice",
            total_amount=Decimal('1160.00'),
            due_date=date.today(),
            status='PAID'
        )
        FeeInvoiceItem.objects.create(
            invoice=inv1,
            category=self.cat_session,
            description="Annual Session Fee",
            unit_price=Decimal('800.00'),
            quantity=Decimal('1.00'),
            total_amount=Decimal('800.00')
        )
        FeeInvoiceItem.objects.create(
            invoice=inv1,
            category=self.cat_tuition,
            description="Tuition Fee (6 Months)",
            unit_price=Decimal('120.00'),
            quantity=Decimal('6.00'),
            discount_amount=Decimal('360.00'),
            total_amount=Decimal('360.00')
        )
        FeePayment.objects.create(
            invoice=inv1,
            amount_paid=Decimal('1160.00'),
            payment_method='CASH',
            payment_date=date.today()
        )

        # 3. Check annual fee status after half-year payment
        ann_after = calculate_student_annual_fee(self.student, self.session)
        self.assertEqual(float(ann_after['total_paid']), 1160.0)
        expected_remaining = round(full_net - 1160.0, 2)
        self.assertEqual(float(ann_after['remaining_annual_due']), expected_remaining)

        # 4. Single Title: 'Full Year Composite Fee' should calculate remaining due, NOT full year!
        res_composite = self.client.get(reverse('api_calculate_fee'), {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'Full Year Composite Fee'
        })
        self.assertEqual(res_composite.status_code, 200)
        data_comp = res_composite.json()
        self.assertEqual(data_comp['amount'], expected_remaining)
        self.assertIn("Remaining Annual Fee Balance", data_comp['explanation'])

        # 5. Single Title: 'Remaining Annual Fee Balance' should calculate remaining due
        res_remaining = self.client.get(reverse('api_calculate_fee'), {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'Remaining Annual Fee Balance'
        })
        self.assertEqual(res_remaining.status_code, 200)
        data_rem = res_remaining.json()
        self.assertEqual(data_rem['amount'], expected_remaining)

        # 6. Single Title: 'Annual Session Fee' was already paid, should return 0.00 and already settled note
        res_session = self.client.get(reverse('api_calculate_fee'), {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'Annual Session Fee'
        })
        self.assertEqual(res_session.status_code, 200)
        data_sess = res_session.json()
        self.assertEqual(data_sess['amount'], 0.0)
        self.assertIn("Already Settled", data_sess['explanation'])

        # 7. Multi-Item endpoint: api_student_fee_items
        res_items = self.client.get(reverse('api_student_fee_items'), {
            'student': self.student.id,
            'session': self.session.id
        })
        self.assertEqual(res_items.status_code, 200)
        items_data = res_items.json()
        self.assertTrue(items_data['success'])
        self.assertEqual(items_data['annual_summary']['total_paid'], 1160.0)
        self.assertEqual(items_data['annual_summary']['remaining_annual_due'], expected_remaining)

        items_dict = {i['category_name']: i for i in items_data['fee_items']}

        # Session fee was 1x/yr and already paid -> unchecked, qty=0, is_fully_paid=True
        self.assertTrue(items_dict['Annual Session Fee']['is_fully_paid'])
        self.assertFalse(items_dict['Annual Session Fee']['default_checked'])
        self.assertEqual(items_dict['Annual Session Fee']['default_qty'], 0)
        self.assertEqual(items_dict['Annual Session Fee']['remaining_qty'], 0)

        # Tuition fee: 6 months paid out of 12 -> remaining_qty=6, default_qty=6, checked=True
        self.assertFalse(items_dict['Tuition Fee']['is_fully_paid'])
        self.assertTrue(items_dict['Tuition Fee']['default_checked'])
        self.assertEqual(items_dict['Tuition Fee']['already_paid_qty'], 6.0)
        self.assertEqual(items_dict['Tuition Fee']['remaining_qty'], 6)
        self.assertEqual(items_dict['Tuition Fee']['default_qty'], 6)

    def test_invoice_create_view_renders_hide_paid_fees_toggle(self):
        """
        Verify that the invoice create template contains the 'Hide fees already paid' toggle,
        switch container, and count badge.
        """
        res = self.client.get(reverse('invoice_create'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'id="toggleHidePaidFees"')
        self.assertContains(res, 'Hide fees already paid')
        self.assertContains(res, 'id="hidePaidFeesSwitchContainer"')
        self.assertContains(res, 'id="paidFeesCountBadge"')

    def test_subsequent_invoice_server_validation_skips_paid_fees_and_clamps_qty(self):
        """
        Verify that when generating the next invoice for a student:
        1. Fully paid items (e.g. Annual Session Fee) submitted in invoice_items_json are rejected/skipped.
        2. Partially paid items (e.g. Tuition Fee with 6 months remaining) with excessive quantity (e.g. 10 months)
           are clamped to the remaining quantity (6 months).
        """
        import json

        # 1. First invoice: Student pays Annual Session Fee (800) and 6 months Tuition Fee (360)
        inv1 = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="First Half Fees",
            total_amount=Decimal('1160.00'),
            due_date=date.today(),
            status='PAID'
        )
        FeeInvoiceItem.objects.create(
            invoice=inv1,
            category=self.cat_session,
            description="Annual Session Fee",
            unit_price=Decimal('800.00'),
            quantity=Decimal('1.00'),
            total_amount=Decimal('800.00')
        )
        FeeInvoiceItem.objects.create(
            invoice=inv1,
            category=self.cat_tuition,
            description="Tuition Fee (6 Months)",
            unit_price=Decimal('120.00'),
            quantity=Decimal('6.00'),
            discount_amount=Decimal('360.00'),
            total_amount=Decimal('360.00')
        )
        FeePayment.objects.create(
            invoice=inv1,
            amount_paid=Decimal('1160.00'),
            payment_method='CASH',
            payment_date=date.today()
        )

        # 2. Attempt to create next invoice attempting to re-bill Annual Session Fee + 10 months Tuition
        # (even though Session fee is 100% paid, and only 6 months of tuition remain)
        items_payload = [
            {
                'category_id': self.cat_session.id,
                'description': 'Annual Session Fee',
                'unit_price': 800.00,
                'quantity': 1,
                'discount_amount': 0.00,
                'total_amount': 800.00
            },
            {
                'category_id': self.cat_tuition.id,
                'description': 'Tuition Fee (Remaining)',
                'unit_price': 120.00,
                'quantity': 10,  # exceeds 6 remaining!
                'discount_amount': 600.00,
                'total_amount': 600.00
            },
        ]

        post_data = {
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': 'Fee Collection: Remaining Tuition',
            'total_amount': '1400.00',
            'due_date': '2026-11-30',
            'invoice_items_json': json.dumps(items_payload),
        }

        res = self.client.post(reverse('invoice_create'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        # Retrieve the newly created second invoice
        inv2 = FeeInvoice.objects.exclude(id=inv1.id).get(student=self.student, session=self.session)

        # The Annual Session Fee was skipped because it was already fully settled
        # Only Tuition Fee was created, and its quantity was clamped to 6!
        items = list(inv2.items.all())
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].category, self.cat_tuition)
        self.assertEqual(items[0].quantity, Decimal('6.00'))  # Clamped to 6 remaining
        # 6 * 120 = 720, 50% discount = 360 -> net 360
        self.assertEqual(items[0].total_amount, Decimal('360.00'))
        self.assertEqual(inv2.total_amount, Decimal('360.00'))

    def test_calculate_fee_for_title_settled_tuition_when_all_12_months_paid(self):
        """
        Verify that calculate_fee_for_title recognizes when all 12 months of tuition
        have been paid and returns 0.00 with 'Already Settled'.
        """
        # Create invoice where student pays all 12 months tuition
        inv = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="Full Year Tuition",
            total_amount=Decimal('720.00'),
            due_date=date.today(),
            status='PAID'
        )
        FeeInvoiceItem.objects.create(
            invoice=inv,
            category=self.cat_tuition,
            description="Tuition Fee (12 Months)",
            unit_price=Decimal('120.00'),
            quantity=Decimal('12.00'),
            discount_amount=Decimal('720.00'),
            total_amount=Decimal('720.00')
        )
        FeePayment.objects.create(
            invoice=inv,
            amount_paid=Decimal('720.00'),
            payment_method='BANK',
            payment_date=date.today()
        )

        res = self.client.get(reverse('api_calculate_fee'), {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'Monthly Tuition Fee'
        })
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['amount'], 0.0)
        self.assertIn("Already Settled", data['explanation'])

    def test_partial_annual_fee_payment_shows_remaining_balance_in_next_invoice(self):
        """
        When student pays 120 taka for ICT & Computer Lab Fee out of 240 taka (e.g. 0.5x / 6 months),
        the next invoice generator must show the remaining 120 taka (remaining_qty=0.5, default_qty=0.5,
        remaining_amount=120.0), NOT the full 240 taka.
        """
        # Ensure FeeStructure exists for ICT & Computer Lab Fee = 240
        cat_ict, _ = FeeCategory.objects.get_or_create(
            name="ICT & Computer Lab Fee",
            defaults={'frequency': 'ANNUAL', 'is_tuition': False}
        )
        FeeStructure.objects.update_or_create(
            session=self.session,
            class_level=self.class_6,
            category=cat_ict,
            defaults={'amount': Decimal('240.00')}
        )

        # 1. Student pays 120 taka (0.5x) in first invoice
        inv1 = FeeInvoice.objects.create(
            student=self.student,
            session=self.session,
            title="First Semester Fee Collection",
            total_amount=Decimal('120.00'),
            due_date=date.today(),
            status='PAID'
        )
        FeeInvoiceItem.objects.create(
            invoice=inv1,
            category=cat_ict,
            description="ICT & Computer Lab Fee",
            unit_price=Decimal('240.00'),
            quantity=Decimal('0.50'),
            discount_amount=Decimal('0.00'),
            total_amount=Decimal('120.00')
        )
        FeePayment.objects.create(
            invoice=inv1,
            amount_paid=Decimal('120.00'),
            payment_method='CASH',
            payment_date=date.today()
        )

        # 2. Check Single Fee Title calculation returns remaining 120.00
        res_single = self.client.get(reverse('api_calculate_fee'), {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'ICT & Computer Lab Fee'
        })
        self.assertEqual(res_single.status_code, 200)
        single_data = res_single.json()
        self.assertEqual(single_data['amount'], 120.0)
        self.assertIn("Remaining Balance for ICT & Computer Lab Fee", single_data['explanation'])
        self.assertIn("120.00", single_data['explanation'])

        # 3. Check Multi-Item endpoint: api_student_fee_items
        res_multi = self.client.get(reverse('api_student_fee_items'), {
            'student': self.student.id,
            'session': self.session.id
        })
        self.assertEqual(res_multi.status_code, 200)
        multi_data = res_multi.json()
        self.assertTrue(multi_data['success'])

        items = {i['category_name']: i for i in multi_data['fee_items']}
        self.assertIn("ICT & Computer Lab Fee", items)
        ict_item = items["ICT & Computer Lab Fee"]

        # Crucial checks: remaining quantity is 0.5, default_qty is 0.5, and remaining amount is 120.00!
        self.assertFalse(ict_item['is_fully_paid'])
        self.assertTrue(ict_item['default_checked'])
        self.assertEqual(ict_item['base_unit_price'], 240.0)
        self.assertEqual(ict_item['default_qty'], 0.5)
        self.assertEqual(ict_item['remaining_qty'], 0.5)
        self.assertEqual(ict_item['already_paid_amount'], 120.0)
        self.assertEqual(ict_item['remaining_amount'], 120.0)

        # 4. Generate the second invoice for remaining 120.00
        import json
        items_payload = [
            {
                'category_id': cat_ict.id,
                'description': 'ICT & Computer Lab Fee (Remaining)',
                'unit_price': 240.00,
                'quantity': 0.50,
                'discount_amount': 0.00,
                'total_amount': 120.00
            }
        ]
        post_data = {
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': 'Fee Collection: ICT Remaining',
            'total_amount': '120.00',
            'due_date': '2026-12-31',
            'invoice_items_json': json.dumps(items_payload),
        }
        res_post = self.client.post(reverse('invoice_create'), post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)

        inv2 = FeeInvoice.objects.exclude(id=inv1.id).get(student=self.student, session=self.session)
        self.assertEqual(inv2.total_amount, Decimal('120.00'))
        item2 = inv2.items.first()
        self.assertEqual(item2.quantity, Decimal('0.50'))
        self.assertEqual(item2.total_amount, Decimal('120.00'))

        # Record payment for inv2
        FeePayment.objects.create(
            invoice=inv2,
            amount_paid=Decimal('120.00'),
            payment_method='CASH',
            payment_date=date.today()
        )
        inv2.refresh_from_db()
        self.assertEqual(inv2.status, 'PAID')

        # 5. After paying the second 120, ICT fee is now 100% fully settled!
        res_after = self.client.get(reverse('api_calculate_fee'), {
            'student_id': self.student.id,
            'session_id': self.session.id,
            'title': 'ICT & Computer Lab Fee'
        })
        self.assertEqual(res_after.status_code, 200)
        after_data = res_after.json()
        self.assertEqual(after_data['amount'], 0.0)
        self.assertIn("Already Settled", after_data['explanation'])


class AbsenceFineTests(TestCase):
    def setUp(self):
        from core.models import School, SchoolSetting
        self.school = School.objects.create(name="Sample School", slug="sample", is_active=True)
        self.setting = SchoolSetting.objects.create(
            school=self.school,
            school_name="Sample School",
        )
        self.admin_user = User.objects.create_user(
            username='abs_admin',
            password='password123',
            role=User.Role.ADMIN,
            school=self.school,
        )
        self.accountant_user = User.objects.create_user(
            username='abs_accountant',
            password='password123',
            role=User.Role.ACCOUNTANT,
            school=self.school,
        )
        self.session = AcademicSession.objects.create(
            school=self.school,
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True,
        )
        self.cls = ClassLevel.objects.create(school=self.school, name="Class 6", numeric_order=6)
        self.sec = Section.objects.create(class_level=self.cls, name="A")
        self.cls_senior = ClassLevel.objects.create(
            school=self.school,
            name="Class 10",
            numeric_order=10,
            absence_fine_per_day=Decimal('50.00'),
        )
        self.sec_senior = Section.objects.create(class_level=self.cls_senior, name="A")

        self.student_user = User.objects.create_user(
            username='abs_student',
            password='password123',
            role=User.Role.STUDENT,
            school=self.school,
        )
        self.student = Student.objects.create(
            school=self.school,
            user=self.student_user,
            admission_number="ADM-ABS-001",
            first_name="Rafiq",
            last_name="Islam",
            gender="M",
            parent_name="Karim Islam",
            parent_phone="01711111111",
            address="Dhaka",
        )
        StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.cls,
            section=self.sec,
            roll_number=1,
        )

        self.senior_user = User.objects.create_user(
            username='abs_senior',
            password='password123',
            role=User.Role.STUDENT,
            school=self.school,
        )
        self.senior_student = Student.objects.create(
            school=self.school,
            user=self.senior_user,
            admission_number="ADM-ABS-002",
            first_name="Nadia",
            last_name="Akter",
            gender="F",
            parent_name="Kamal Akter",
            parent_phone="01722222222",
            address="Dhaka",
        )
        StudentEnrollment.objects.create(
            student=self.senior_student,
            session=self.session,
            class_level=self.cls_senior,
            section=self.sec_senior,
            roll_number=1,
        )

    def _login_into_school(self, user, role):
        self.client.force_login(user)
        session = self.client.session
        session['current_school_slug'] = self.school.slug
        session['login_role'] = role
        session.save()

    def test_per_class_default_and_different_grade_absence_fines(self):
        from attendance.models import StudentAttendance
        # Default Class 6 rate is 30.00; Class 10 was configured to 50.00
        self.assertEqual(self.cls.absence_fine_per_day, Decimal('30.00'))
        self.assertEqual(self.cls_senior.absence_fine_per_day, Decimal('50.00'))

        # Class 6 student: 3 ABSENT + 1 EXCUSED + 1 PRESENT -> 90.00 fine
        for day in [1, 2, 3]:
            StudentAttendance.objects.create(
                school=self.school,
                student=self.student,
                session=self.session,
                class_level=self.cls,
                section=self.sec,
                date=date(2026, 5, day),
                status='ABSENT',
            )
        StudentAttendance.objects.create(
            school=self.school,
            student=self.student,
            session=self.session,
            class_level=self.cls,
            section=self.sec,
            date=date(2026, 5, 4),
            status='EXCUSED',
        )
        StudentAttendance.objects.create(
            school=self.school,
            student=self.student,
            session=self.session,
            class_level=self.cls,
            section=self.sec,
            date=date(2026, 5, 5),
            status='PRESENT',
        )

        # Class 10 student: 2 ABSENT -> 100.00 fine (2 * 50.00)
        for day in [1, 2]:
            StudentAttendance.objects.create(
                school=self.school,
                student=self.senior_student,
                session=self.session,
                class_level=self.cls_senior,
                section=self.sec_senior,
                date=date(2026, 5, day),
                status='ABSENT',
            )

        ann_junior = calculate_student_annual_fee(self.student, self.session)
        self.assertEqual(ann_junior['absent_days'], 3)
        self.assertEqual(ann_junior['absence_fine_per_day'], Decimal('30.00'))
        self.assertEqual(ann_junior['absence_fine_total'], Decimal('90.00'))
        self.assertEqual(ann_junior['remaining_annual_due'], ann_junior['net_annual_total'] + Decimal('90.00'))

        ann_senior = calculate_student_annual_fee(self.senior_student, self.session)
        self.assertEqual(ann_senior['absent_days'], 2)
        self.assertEqual(ann_senior['absence_fine_per_day'], Decimal('50.00'))
        self.assertEqual(ann_senior['absence_fine_total'], Decimal('100.00'))
        self.assertEqual(ann_senior['remaining_annual_due'], ann_senior['net_annual_total'] + Decimal('100.00'))

        # Student portal reflects each student's grade fine in total_due immediately
        self._login_into_school(self.senior_user, 'student')
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['total_due'], Decimal('100.00'))
        self.assertEqual(res.context['absence_fine_total'], Decimal('100.00'))
        self.assertContains(res, "100.00")

    def test_admin_updates_absence_fine_per_class_but_non_admin_cannot(self):
        from attendance.models import StudentAttendance
        for st, cls, sec in [(self.student, self.cls, self.sec), (self.senior_student, self.cls_senior, self.sec_senior)]:
            StudentAttendance.objects.create(
                school=self.school,
                student=st,
                session=self.session,
                class_level=cls,
                section=sec,
                date=date(2026, 6, 1),
                status='ABSENT',
            )
            StudentAttendance.objects.create(
                school=self.school,
                student=st,
                session=self.session,
                class_level=cls,
                section=sec,
                date=date(2026, 6, 2),
                status='ABSENT',
            )

        # Accountant cannot change per-class absence fines
        self._login_into_school(self.accountant_user, 'school_admin')
        res_acc = self.client.post(reverse('student_annual_fees'), {
            'action': 'update_class_absence_fines',
            f'absence_fine_{self.cls.id}': '15.00',
        }, follow=True)
        self.assertEqual(res_acc.status_code, 200)
        self.cls.refresh_from_db()
        self.assertEqual(self.cls.absence_fine_per_day, Decimal('30.00'))

        # Admin updates Class 6 to 20.00 and Class 10 to 60.00 via student_annual_fees
        self._login_into_school(self.admin_user, 'school_admin')
        res_adm = self.client.post(reverse('student_annual_fees'), {
            'action': 'update_class_absence_fines',
            f'absence_fine_{self.cls.id}': '20.00',
            f'absence_fine_{self.cls_senior.id}': '60.00',
        }, follow=True)
        self.assertEqual(res_adm.status_code, 200)
        self.cls.refresh_from_db()
        self.cls_senior.refresh_from_db()
        self.assertEqual(self.cls.absence_fine_per_day, Decimal('20.00'))
        self.assertEqual(self.cls_senior.absence_fine_per_day, Decimal('60.00'))

        self.assertEqual(calculate_student_annual_fee(self.student, self.session)['absence_fine_total'], Decimal('40.00'))
        self.assertEqual(calculate_student_annual_fee(self.senior_student, self.session)['absence_fine_total'], Decimal('120.00'))

        # Admin updates Class 6 via Classes & Sections (`class_list`) to 0.00 (disables for Class 6 only)
        res_cls = self.client.post(reverse('class_list'), {
            'action': 'update_class_absence_fine',
            'class_id': self.cls.id,
            'absence_fine_per_day': '0.00',
        }, follow=True)
        self.assertEqual(res_cls.status_code, 200)
        self.cls.refresh_from_db()
        self.assertEqual(self.cls.absence_fine_per_day, Decimal('0.00'))
        self.assertEqual(calculate_student_annual_fee(self.student, self.session)['absence_fine_total'], Decimal('0.00'))
        # Class 10 remains 60.00 unaffected
        self.assertEqual(calculate_student_annual_fee(self.senior_student, self.session)['absence_fine_total'], Decimal('120.00'))

        # Admin updates via Grade Fee Matrix (`fee_structure_list`)
        res_mat = self.client.post(reverse('fee_structure_list'), {
            'action': 'save_matrix',
            f'absence_fine_{self.cls.id}': '25.00',
            f'absence_fine_{self.cls_senior.id}': '45.00',
        }, follow=True)
        self.assertEqual(res_mat.status_code, 200)
        self.cls.refresh_from_db()
        self.cls_senior.refresh_from_db()
        self.assertEqual(self.cls.absence_fine_per_day, Decimal('25.00'))
        self.assertEqual(self.cls_senior.absence_fine_per_day, Decimal('45.00'))

    def test_invoicing_and_paying_per_class_absence_fine_prevents_double_counting(self):
        import json
        from attendance.models import StudentAttendance
        self.cls.absence_fine_per_day = Decimal('25.00')
        self.cls.save()

        for day in [10, 11, 12]:
            StudentAttendance.objects.create(
                school=self.school,
                student=self.student,
                session=self.session,
                class_level=self.cls,
                section=self.sec,
                date=date(2026, 7, day),
                status='ABSENT',
            )

        self._login_into_school(self.admin_user, 'school_admin')

        # 1. api_student_fee_items includes Absence Fine with 3 days * 25.00 = 75.00
        res_items = self.client.get(reverse('api_student_fee_items'), {
            'student': self.student.id,
            'session': self.session.id,
        })
        self.assertEqual(res_items.status_code, 200)
        items_data = res_items.json()
        abs_item = next(i for i in items_data['fee_items'] if i.get('is_absence_fine'))
        self.assertEqual(abs_item['base_unit_price'], 25.0)
        self.assertEqual(abs_item['default_qty'], 3)
        self.assertTrue(abs_item['default_checked'])

        # 2. Invoice all 3 absent days (must NOT cap quantity to 1)
        payload = [{
            'category_id': abs_item['category_id'],
            'description': 'Absence Fine',
            'unit_price': 25.0,
            'quantity': 3,
            'discount_amount': 0.0,
        }]
        res_create = self.client.post(reverse('invoice_create'), {
            'student': self.student.id,
            'session': self.session.id,
            'title': 'CUSTOM',
            'custom_title': 'Absence Fine Settlement',
            'total_amount': '75.00',
            'due_date': '2026-07-31',
            'invoice_items_json': json.dumps(payload),
        }, follow=True)
        self.assertEqual(res_create.status_code, 200)
        inv = FeeInvoice.objects.get(student=self.student, session=self.session)
        self.assertEqual(inv.total_amount, Decimal('75.00'))
        self.assertEqual(inv.items.first().quantity, Decimal('3.00'))

        # 3. Student portal must still show total_due == 75.00 (not 150.00) while unpaid
        self._login_into_school(self.student_user, 'student')
        portal_unpaid = self.client.get(reverse('student_portal'))
        self.assertEqual(portal_unpaid.context['total_due'], Decimal('75.00'))
        self.assertEqual(portal_unpaid.context['unbilled_absence_fine'], Decimal('0.00'))

        # 4. Pay invoice -> student portal total_due becomes 0.00 and annual due returns to catalog fees
        FeePayment.objects.create(
            school=self.school,
            invoice=inv,
            amount_paid=Decimal('75.00'),
            payment_method='CASH',
            payment_date=date(2026, 7, 15),
        )
        portal_paid = self.client.get(reverse('student_portal'))
        self.assertEqual(portal_paid.context['total_due'], Decimal('0.00'))

        ann_paid = calculate_student_annual_fee(self.student, self.session)
        self.assertEqual(ann_paid['remaining_annual_due'], ann_paid['net_annual_total'])


class InvoiceCreateSelectorsTest(TestCase):
    def setUp(self):
        from core.models import School
        self.school_a = School.objects.create(name="Selector School A", slug="selector-school-a")
        self.school_b = School.objects.create(name="Selector School B", slug="selector-school-b")
        self.admin_a = User.objects.create_user(
            username='sel_admin_a', password='password123', role=User.Role.ADMIN, school=self.school_a
        )
        self.session_a = AcademicSession.objects.create(
            school=self.school_a, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.session_b = AcademicSession.objects.create(
            school=self.school_b, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.cls_a9 = ClassLevel.objects.create(school=self.school_a, name="Class 9", numeric_order=9)
        self.sec_a9 = Section.objects.create(class_level=self.cls_a9, name="A")
        self.cls_b9 = ClassLevel.objects.create(school=self.school_b, name="Class 9 B-Only", numeric_order=9)
        self.sec_b9 = Section.objects.create(class_level=self.cls_b9, name="B-Sec")

        self.st_a = Student.objects.create(
            school=self.school_a, admission_number="SA-01", first_name="Rafi", last_name="Ahmed", gender="M"
        )
        self.st_b = Student.objects.create(
            school=self.school_b, admission_number="SB-01", first_name="Hidden", last_name="Student", gender="F"
        )
        StudentEnrollment.objects.create(
            student=self.st_a, session=self.session_a, class_level=self.cls_a9,
            section=self.sec_a9, roll_number=7, group="Science"
        )
        StudentEnrollment.objects.create(
            student=self.st_b, session=self.session_b, class_level=self.cls_b9,
            section=self.sec_b9, roll_number=1, group="Humanities"
        )

    def test_invoice_create_provides_tenant_scoped_cascading_selector_data(self):
        import json
        self.client.force_login(self.admin_a)
        res = self.client.get(reverse('invoice_create'))
        self.assertEqual(res.status_code, 200)

        # Page contains the new selectors
        self.assertContains(res, 'id="filterClassSelect"')
        self.assertContains(res, 'id="filterSectionSelect"')
        self.assertContains(res, 'id="filterGroupSelect"')
        self.assertContains(res, 'id="filterRollSelect"')

        classes = json.loads(res.context['classes_json'])
        sections = json.loads(res.context['sections_json'])
        enrollments = json.loads(res.context['enrollments_json'])
        groups = json.loads(res.context['groups_json'])

        self.assertEqual([c['id'] for c in classes], [self.cls_a9.id])
        self.assertTrue(classes[0]['has_groups'])
        self.assertEqual([s['id'] for s in sections], [self.sec_a9.id])
        self.assertEqual(len(enrollments), 1)
        self.assertEqual(enrollments[0]['student_id'], self.st_a.id)
        self.assertEqual(enrollments[0]['roll'], 7)
        self.assertEqual(enrollments[0]['group'], 'Science')
        self.assertIn('Science', groups)
        self.assertNotContains(res, "Class 9 B-Only")
        self.assertNotContains(res, "Hidden Student")


class CategoryWiseCollectionReportTests(TestCase):
    def setUp(self):
        from core.models import School
        self.school_a = School.objects.create(name="Report School A", slug="report-school-a")
        self.school_b = School.objects.create(name="Report School B", slug="report-school-b")
        self.admin_a = User.objects.create_user(
            username='rep_admin_a', password='password123', role=User.Role.ADMIN, school=self.school_a
        )
        self.teacher_a = User.objects.create_user(
            username='rep_teacher_a', password='password123', role=User.Role.TEACHER, school=self.school_a
        )

        self.session_26 = AcademicSession.objects.create(
            school=self.school_a, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.cls_6 = ClassLevel.objects.create(school=self.school_a, name="Class 6", numeric_order=6)
        self.sec_6a = Section.objects.create(class_level=self.cls_6, name="A")
        self.cls_7 = ClassLevel.objects.create(school=self.school_a, name="Class 7", numeric_order=7)
        self.sec_7a = Section.objects.create(class_level=self.cls_7, name="A")

        self.st_6 = Student.objects.create(
            school=self.school_a, admission_number="R-6", first_name="Nabila", last_name="Islam", gender="F"
        )
        self.st_7 = Student.objects.create(
            school=self.school_a, admission_number="R-7", first_name="Tanvir", last_name="Hasan", gender="M"
        )
        StudentEnrollment.objects.create(
            student=self.st_6, session=self.session_26, class_level=self.cls_6, section=self.sec_6a, roll_number=1
        )
        StudentEnrollment.objects.create(
            student=self.st_7, session=self.session_26, class_level=self.cls_7, section=self.sec_7a, roll_number=1
        )

        self.cat_tuition = FeeCategory.objects.create(
            school=self.school_a, name="Monthly Tuition Fee", frequency="MONTHLY", is_tuition=True
        )
        self.cat_exam = FeeCategory.objects.create(
            school=self.school_a, name="Examination Fee", frequency="PER_TERM"
        )
        self.cat_session = FeeCategory.objects.create(
            school=self.school_a, name="Annual Session Fee", frequency="ANNUAL"
        )

        # Other school data (must be excluded)
        self.st_b = Student.objects.create(
            school=self.school_b, admission_number="RB-1", first_name="Other", last_name="School", gender="M"
        )
        self.sess_b = AcademicSession.objects.create(
            school=self.school_b, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.cat_b = FeeCategory.objects.create(
            school=self.school_b, name="School B Secret Fee", frequency="ANNUAL"
        )
        inv_b = FeeInvoice.objects.create(
            school=self.school_b, student=self.st_b, session=self.sess_b,
            title="Secret Fee", total_amount=Decimal('9999.00'), due_date=date(2026, 12, 31)
        )
        FeeInvoiceItem.objects.create(
            invoice=inv_b, category=self.cat_b, description="Secret Fee",
            unit_price=Decimal('9999.00'), quantity=Decimal('1.00'), total_amount=Decimal('9999.00')
        )
        FeePayment.objects.create(
            school=self.school_b, invoice=inv_b, amount_paid=Decimal('9999.00'),
            payment_method='CASH', payment_date=date(2026, 6, 1)
        )

        # Invoice 1 (Class 6): Multi-item (800 Tuition + 200 Exam = 1000), 500 paid in Cash (50% proportional -> 400 Tuition, 100 Exam)
        self.inv1 = FeeInvoice.objects.create(
            school=self.school_a, student=self.st_6, session=self.session_26,
            title="Composite Fee 1", total_amount=Decimal('1000.00'), due_date=date(2026, 12, 31)
        )
        FeeInvoiceItem.objects.create(
            invoice=self.inv1, category=self.cat_tuition, description="Monthly Tuition Fee",
            unit_price=Decimal('400.00'), quantity=Decimal('2.00'), total_amount=Decimal('800.00')
        )
        FeeInvoiceItem.objects.create(
            invoice=self.inv1, category=self.cat_exam, description="Examination Fee",
            unit_price=Decimal('200.00'), quantity=Decimal('1.00'), total_amount=Decimal('200.00')
        )
        FeePayment.objects.create(
            school=self.school_a, invoice=self.inv1, amount_paid=Decimal('500.00'),
            payment_method='CASH', payment_date=date(2026, 3, 10)
        )
        self.inv1.update_status()

        # Invoice 2 (Class 7): Single-title matching Annual Session Fee (1200), paid in full via BANK in April
        self.inv2 = FeeInvoice.objects.create(
            school=self.school_a, student=self.st_7, session=self.session_26,
            title="Annual Session Fee", total_amount=Decimal('1200.00'), due_date=date(2026, 12, 31)
        )
        FeePayment.objects.create(
            school=self.school_a, invoice=self.inv2, amount_paid=Decimal('1200.00'),
            payment_method='BANK', payment_date=date(2026, 4, 15)
        )
        self.inv2.update_status()

        # Invoice 3 (Class 7): Custom uncategorized item (300), paid in CASH in April
        self.inv3 = FeeInvoice.objects.create(
            school=self.school_a, student=self.st_7, session=self.session_26,
            title="Picnic Contribution", total_amount=Decimal('300.00'), due_date=date(2026, 12, 31)
        )
        FeeInvoiceItem.objects.create(
            invoice=self.inv3, category=None, description="Picnic Contribution",
            unit_price=Decimal('300.00'), quantity=Decimal('1.00'), total_amount=Decimal('300.00')
        )
        FeePayment.objects.create(
            school=self.school_a, invoice=self.inv3, amount_paid=Decimal('300.00'),
            payment_method='CASH', payment_date=date(2026, 4, 20)
        )
        self.inv3.update_status()

    def test_category_report_totals_and_invoice_list_summary(self):
        self.client.force_login(self.admin_a)

        # invoice_list includes category-wise summary directly on Fee Collection page
        res_list = self.client.get(reverse('invoice_list'))
        self.assertEqual(res_list.status_code, 200)
        self.assertContains(res_list, "Category-Wise Fee Collection")
        self.assertContains(res_list, "Monthly Tuition Fee")
        self.assertContains(res_list, "Annual Session Fee")
        self.assertNotContains(res_list, "School B Secret Fee")

        # Dedicated full report reconciles all totals
        res_rep = self.client.get(reverse('fee_category_report'))
        self.assertEqual(res_rep.status_code, 200)
        self.assertContains(res_rep, "size: A4 portrait;")
        self.assertContains(res_rep, "a4-report-sheet")
        rep = res_rep.context['report']
        self.assertEqual(rep['total_invoiced'], Decimal('2500.00'))
        self.assertEqual(rep['total_collected'], Decimal('2000.00'))
        self.assertEqual(rep['total_due'], Decimal('500.00'))

        by_name = {r['category_name']: r for r in rep['rows']}
        self.assertEqual(by_name['Annual Session Fee']['collected_amount'], Decimal('1200.00'))
        self.assertEqual(by_name['Monthly Tuition Fee']['collected_amount'], Decimal('400.00'))
        self.assertEqual(by_name['Monthly Tuition Fee']['due_amount'], Decimal('400.00'))
        self.assertEqual(by_name['Examination Fee']['collected_amount'], Decimal('100.00'))
        self.assertEqual(by_name['Examination Fee']['due_amount'], Decimal('100.00'))
        self.assertEqual(by_name['Other / Custom Fees']['collected_amount'], Decimal('300.00'))
        self.assertNotIn('School B Secret Fee', by_name)

    def test_category_report_filters_and_csv_export_and_permissions(self):
        # Teachers blocked
        self.client.force_login(self.teacher_a)
        res_t = self.client.get(reverse('fee_category_report'))
        self.assertEqual(res_t.status_code, 302)

        self.client.force_login(self.admin_a)

        # Filter by Class 6
        res_cls6 = self.client.get(reverse('fee_category_report'), {'class_level': self.cls_6.id})
        rep_cls6 = res_cls6.context['report']
        self.assertEqual(rep_cls6['total_invoiced'], Decimal('1000.00'))
        self.assertEqual(rep_cls6['total_collected'], Decimal('500.00'))
        self.assertEqual(rep_cls6['total_due'], Decimal('500.00'))

        # Filter by CASH & April date range -> only Invoice 3 (300)
        res_apr_cash = self.client.get(reverse('fee_category_report'), {
            'payment_method': 'CASH',
            'start_date': '2026-04-01',
            'end_date': '2026-04-30',
        })
        rep_apr_cash = res_apr_cash.context['report']
        self.assertEqual(rep_apr_cash['total_collected'], Decimal('300.00'))
        self.assertEqual(rep_apr_cash['payments_count'], 1)

        # CSV export
        res_csv = self.client.get(reverse('fee_category_report'), {'export': 'csv'})
        self.assertEqual(res_csv.status_code, 200)
        self.assertIn('category_wise_fee_collection_report.csv', res_csv['Content-Disposition'])
        csv_body = res_csv.content.decode('utf-8-sig')
        self.assertIn('Annual Session Fee', csv_body)
        self.assertIn('GRAND TOTAL', csv_body)
        self.assertIn('2000.00', csv_body)







