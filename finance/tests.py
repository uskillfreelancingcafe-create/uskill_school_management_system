from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession
from academics.models import ClassLevel
from students.models import Student
from staff.models import StaffProfile, Department
from finance.models import FeeCategory, FeeStructure, FeeInvoice, FeePayment, Income, IncomeCategory, Expense, ExpenseCategory, SalaryPayment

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
