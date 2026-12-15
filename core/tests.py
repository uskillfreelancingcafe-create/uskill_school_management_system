from datetime import date
from decimal import Decimal
from django.conf import settings
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from django.contrib.auth import get_user_model
from django.contrib.messages import get_messages
from core.models import SchoolSetting, AcademicSession, AcademicTerm, Notice, School
from core.school_provisioning import provision_new_school
from core.context_processors import school_context
from students.models import Student, StudentEnrollment
from staff.models import StaffProfile
from academics.models import ClassLevel, Section, Subject
from finance.models import FeeInvoice, FeePayment, Income, Expense, IncomeCategory, ExpenseCategory

User = get_user_model()

class CoreModelsAndContextTests(TestCase):
    def test_school_context_fallback_when_empty(self):
        # Empty DB
        School.objects.all().delete()
        SchoolSetting.objects.all().delete()
        context = school_context(None)
        self.assertIn('school', context)
        self.assertEqual(context['school'].school_name, "uSkill School Management System")
        self.assertIsNone(context['active_session'])

    def test_school_context_in_website_admin_mode(self):
        from django.test.client import RequestFactory
        from django.contrib.sessions.middleware import SessionMiddleware
        factory = RequestFactory()
        request = factory.get('/platform/')
        middleware = SessionMiddleware(lambda req: None)
        middleware.process_request(request)
        request.session['login_role'] = 'website_admin'
        request.session.save()
        context = school_context(request)
        self.assertTrue(context['is_website_admin_mode'])
        self.assertEqual(context['school'].school_name, "uSkill School Management System")
        self.assertEqual(context['school'].short_name, "uSkill")
        self.assertIsNone(context['active_session'])

    def test_school_context_with_database_entry(self):
        School.objects.all().delete()
        SchoolSetting.objects.all().delete()
        setting = SchoolSetting.objects.create(
            school_name="Westbridge Academy",
            school_motto="Knowledge is Power",
            email="info@westbridge.edu",
            phone="123-456-7890",
            address="123 Main St"
        )
        session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )

        context = school_context(None)
        self.assertEqual(context['school'].school_name, "Westbridge Academy")
        self.assertEqual(context['active_session'], session)

    def test_single_active_session_enforcement(self):
        s1 = AcademicSession.objects.create(
            name="2025-2026",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
            is_current=True
        )
        s2 = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )

        s1.refresh_from_db()
        s2.refresh_from_db()

        self.assertFalse(s1.is_current)
        self.assertTrue(s2.is_current)

    def test_single_current_term_enforcement_per_session(self):
        session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        t1 = AcademicTerm.objects.create(session=session, name="Term 1", is_current=True)
        t2 = AcademicTerm.objects.create(session=session, name="Term 2", is_current=True)

        t1.refresh_from_db()
        t2.refresh_from_db()

        self.assertFalse(t1.is_current)
        self.assertTrue(t2.is_current)


class CoreViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_core', password='password', role=User.Role.ADMIN)
        self.student_user = User.objects.create_user(username='student_core', password='password', role=User.Role.STUDENT)
        self.student = Student.objects.create(
            user=self.student_user,
            admission_number="ADM-TEST-001",
            first_name="Jane",
            last_name="Doe",
            gender="F",
            date_of_birth="2010-05-15",
            parent_name="John Doe",
            parent_phone="555-1234",
            address="123 Test Street"
        )

    def test_dashboard_redirects_student_to_portal(self):
        self.client.force_login(self.student_user)
        response = self.client.get(reverse('dashboard'))
        self.assertRedirects(response, reverse('student_portal'))

    def test_dashboard_accessible_by_admin(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'core/dashboard.html')

    def test_school_settings_get_and_post_update(self):
        self.client.force_login(self.admin)
        # GET
        get_res = self.client.get(reverse('school_settings'))
        self.assertEqual(get_res.status_code, 200)
        self.assertTemplateUsed(get_res, 'core/school_settings.html')

        # POST update school
        post_data = {
            'action': 'update_school',
            'school_name': 'Summit International High',
            'school_motto': 'Excellence in all things',
            'email': 'contact@summit.edu',
            'phone': '+1 (555) 999-0000',
            'address': '777 High Mountain Rd',
        }
        post_res = self.client.post(reverse('school_settings'), data=post_data, follow=True)
        self.assertEqual(post_res.status_code, 200)

        setting = SchoolSetting.objects.first()
        self.assertEqual(setting.school_name, 'Summit International High')
        self.assertEqual(setting.email, 'contact@summit.edu')

    def test_school_settings_add_and_set_active_session(self):
        self.client.force_login(self.admin)
        # 1. Add session
        add_data = {
            'action': 'add_session',
            'name': '2027-2028',
            'start_date': '2027-01-01',
            'end_date': '2027-12-31',
        }
        res = self.client.post(reverse('school_settings'), data=add_data, follow=True)
        self.assertEqual(res.status_code, 200)
        ses = AcademicSession.objects.get(name='2027-2028')
        self.assertFalse(ses.is_current)

        # 2. Set active session
        activate_data = {
            'action': 'set_active_session',
            'session_id': ses.id,
        }
        res_act = self.client.post(reverse('school_settings'), data=activate_data, follow=True)
        self.assertEqual(res_act.status_code, 200)
        ses.refresh_from_db()
        self.assertTrue(ses.is_current)

    def test_reset_school_aborts_without_correct_keyword(self):
        self.client.force_login(self.admin)
        post_data = {
            'action': 'reset_school',
            'confirm_text': 'NOPE',
            'new_school_name': 'Hogwarts',
        }
        res = self.client.post(reverse('school_settings'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Confirmation keyword did not match RESET")
        # Verify student not deleted
        self.assertTrue(Student.objects.filter(id=self.student.id).exists())

    def test_reset_school_successful_execution(self):
        self.client.force_login(self.admin)
        post_data = {
            'action': 'reset_school',
            'confirm_text': 'RESET',
            'new_school_name': 'Sunflower International School',
        }
        res = self.client.post(reverse('school_settings'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "School reset complete")
        self.assertContains(res, "Sunflower International School")

        # Verify school setting updated
        setting = SchoolSetting.objects.first()
        self.assertEqual(setting.school_name, 'Sunflower International School')

        # Verify students wiped
        self.assertEqual(Student.objects.count(), 0)

        # Verify admin user remains
        self.assertTrue(User.objects.filter(id=self.admin.id).exists())

    def test_mobile_responsive_navbar_and_offcanvas_sidebar(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)

        # 1. Responsive offcanvas navigation element
        self.assertContains(res, 'id="sidebarNav"')
        self.assertContains(res, 'class="sidebar offcanvas-md offcanvas-start shadow-sm"')

        # 2. Hamburger menu toggle button for mobile
        self.assertContains(res, 'data-bs-toggle="offcanvas"')
        self.assertContains(res, 'data-bs-target="#sidebarNav"')
        self.assertContains(res, 'btn-hamburger d-md-none')

        # 3. Offcanvas close button for mobile
        self.assertContains(res, 'data-bs-dismiss="offcanvas"')
        self.assertContains(res, 'btn-close-white')

    def test_dashboard_financial_aggregations_and_context(self):
        self.client.force_login(self.admin)
        today = timezone.localdate() if hasattr(timezone, 'localdate') else timezone.now().date()

        session = AcademicSession.objects.create(
            name=f"{today.year}-{today.year + 1}",
            start_date=date(today.year, 1, 1),
            end_date=date(today.year, 12, 31),
            is_current=True
        )

        # Invoices: 10,000 total invoiced
        inv1 = FeeInvoice.objects.create(
            student=self.student,
            session=session,
            title="Term 1 Fee",
            total_amount=Decimal('6000.00'),
            due_date=today,
            status='PARTIAL'
        )
        inv2 = FeeInvoice.objects.create(
            student=self.student,
            session=session,
            title="Term 2 Fee",
            total_amount=Decimal('4000.00'),
            due_date=today,
            status='UNPAID'
        )

        # Payments: 3,500 this month, 1,500 earlier this year = 5,000 total paid this year
        # Remaining due: 10,000 - 5,000 = 5,000
        FeePayment.objects.create(
            invoice=inv1,
            amount_paid=Decimal('3500.00'),
            payment_date=today
        )
        earlier_month = 1 if today.month > 1 else 12
        earlier_year = today.year if today.month > 1 else today.year - 1
        FeePayment.objects.create(
            invoice=inv1,
            amount_paid=Decimal('1500.00'),
            payment_date=date(today.year, earlier_month if earlier_year == today.year else 1, 1)
        )

        # Misc Income: 2,000 this month
        inc_cat = IncomeCategory.objects.create(name="Canteen Rent")
        Income.objects.create(
            title="Canteen Monthly Rent",
            category=inc_cat,
            amount=Decimal('2000.00'),
            date=today
        )

        # School Expenses: 1,800 this month
        exp_cat = ExpenseCategory.objects.create(name="Utility Bills")
        Expense.objects.create(
            title="Electricity Bill",
            category=exp_cat,
            amount=Decimal('1800.00'),
            date=today
        )

        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)

        # Check context financial metrics
        ctx = res.context
        self.assertEqual(ctx['fees_collected_this_month'], Decimal('3500.00'))
        self.assertEqual(ctx['fees_collected_this_year'], Decimal('5000.00'))
        self.assertEqual(ctx['fees_collected_all_time'], Decimal('5000.00'))

        self.assertEqual(ctx['total_invoiced_this_year'], Decimal('10000.00'))
        self.assertEqual(ctx['total_due_this_year'], Decimal('5000.00'))

        self.assertEqual(ctx['total_expenses_this_month'], Decimal('1800.00'))
        self.assertEqual(ctx['total_expenses_this_year'], Decimal('1800.00'))

        # Total income = fees collected + misc income
        self.assertEqual(ctx['misc_income_this_month'], Decimal('2000.00'))
        self.assertEqual(ctx['total_income_this_month'], Decimal('5500.00'))  # 3500 + 2000
        self.assertEqual(ctx['total_income_this_year'], Decimal('7000.00'))   # 5000 + 2000

        # Net balance = Total income - total expenses
        self.assertEqual(ctx['net_balance_this_year'], Decimal('5200.00'))    # 7000 - 1800

        # Check rendered HTML uses Bangladeshi Taka symbol ৳
        self.assertContains(res, '৳')
        self.assertContains(res, '5000.00')
        self.assertContains(res, '3500.00')
        self.assertContains(res, '7000.00')
        self.assertContains(res, '1800.00')
        self.assertContains(res, 'Total Due (This Year)')
        self.assertContains(res, 'Fees Collected (This Year)')

    def test_dashboard_student_demographics_and_grade_9_10_groups(self):
        self.client.force_login(self.admin)
        today = timezone.localdate() if hasattr(timezone, 'localdate') else timezone.now().date()
        session = AcademicSession.objects.create(
            name=f"Session-{today.year}",
            start_date=date(today.year, 1, 1),
            end_date=date(today.year, 12, 31),
            is_current=True
        )

        c8 = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        c9 = ClassLevel.objects.create(name="Grade 9", numeric_order=9)
        c10 = ClassLevel.objects.create(name="Grade 10", numeric_order=10)

        s8_a = Section.objects.create(class_level=c8, name="A")
        s9_sci = Section.objects.create(class_level=c9, name="Science-A")
        s9_hum = Section.objects.create(class_level=c9, name="A")
        s9_bus = Section.objects.create(class_level=c9, name="Business")
        s10_sci = Section.objects.create(class_level=c10, name="A")

        # Create students:
        # Class 8: 1 boy, 1 girl (already has self.student female)
        s_boy1 = Student.objects.create(
            admission_number="ADM-B1", first_name="Rahim", last_name="Uddin",
            gender="M", parent_name="P1", parent_phone="01700", address="A1"
        )
        StudentEnrollment.objects.create(
            student=s_boy1, session=session, class_level=c8, section=s8_a, roll_number=1
        )
        StudentEnrollment.objects.create(
            student=self.student, session=session, class_level=c8, section=s8_a, roll_number=2
        )

        # Grade 9 students:
        # 1 Boy in Science (explicit group)
        s9_b_sci = Student.objects.create(
            admission_number="ADM-9B-SCI", first_name="Tanvir", last_name="Hasan",
            gender="M", parent_name="P2", parent_phone="01701", address="A2"
        )
        StudentEnrollment.objects.create(
            student=s9_b_sci, session=session, class_level=c9, section=s9_sci, roll_number=1, group="Science"
        )

        # 1 Girl in Humanities (explicit group)
        s9_g_hum = Student.objects.create(
            admission_number="ADM-9G-HUM", first_name="Fatima", last_name="Zahra",
            gender="F", parent_name="P3", parent_phone="01702", address="A3"
        )
        StudentEnrollment.objects.create(
            student=s9_g_hum, session=session, class_level=c9, section=s9_hum, roll_number=2, group="Humanities"
        )

        # 1 Boy in Business Studies (fallback from section name 'Business')
        s9_b_bus = Student.objects.create(
            admission_number="ADM-9B-BUS", first_name="Karim", last_name="Chowdhury",
            gender="M", parent_name="P4", parent_phone="01703", address="A4"
        )
        StudentEnrollment.objects.create(
            student=s9_b_bus, session=session, class_level=c9, section=s9_bus, roll_number=3, group=""
        )

        # Grade 10 students:
        # 2 Girls in Science
        s10_g1 = Student.objects.create(
            admission_number="ADM-10G-1", first_name="Amina", last_name="Akter",
            gender="F", parent_name="P5", parent_phone="01704", address="A5"
        )
        StudentEnrollment.objects.create(
            student=s10_g1, session=session, class_level=c10, section=s10_sci, roll_number=1, group="Science"
        )
        s10_g2 = Student.objects.create(
            admission_number="ADM-10G-2", first_name="Nusrat", last_name="Jahan",
            gender="F", parent_name="P6", parent_phone="01705", address="A6"
        )
        StudentEnrollment.objects.create(
            student=s10_g2, session=session, class_level=c10, section=s10_sci, roll_number=2, group="Science"
        )

        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)
        ctx = res.context

        # Demographics: 7 students (3 boys, 4 girls including self.student)
        self.assertEqual(ctx['total_students'], 7)
        self.assertEqual(ctx['male_students'], 3)
        self.assertEqual(ctx['female_students'], 4)
        self.assertEqual(ctx['male_pct'], round(3 / 7 * 100, 1))
        self.assertEqual(ctx['female_pct'], round(4 / 7 * 100, 1))

        # Separated Grade 9 Summary
        g9 = ctx['grade_9_summary']
        self.assertEqual(g9['total'], 3)
        self.assertEqual(g9['male'], 2)
        self.assertEqual(g9['female'], 1)
        self.assertEqual(g9['science']['total'], 1)
        self.assertEqual(g9['science']['male'], 1)
        self.assertEqual(g9['science']['female'], 0)
        self.assertEqual(g9['humanities']['total'], 1)
        self.assertEqual(g9['humanities']['female'], 1)
        self.assertEqual(g9['business']['total'], 1)
        self.assertEqual(g9['business']['male'], 1)

        # Separated Grade 10 Summary
        g10 = ctx['grade_10_summary']
        self.assertEqual(g10['total'], 2)
        self.assertEqual(g10['male'], 0)
        self.assertEqual(g10['female'], 2)
        self.assertEqual(g10['science']['total'], 2)
        self.assertEqual(g10['science']['male'], 0)
        self.assertEqual(g10['science']['female'], 2)
        self.assertEqual(g10['humanities']['total'], 0)
        self.assertEqual(g10['business']['total'], 0)

        # Combined Grade 9 & 10 Summary (for backward compatibility)
        g910 = ctx['grade_9_10_summary']
        self.assertEqual(g910['total'], 5)  # 3 in Grade 9 + 2 in Grade 10
        self.assertEqual(g910['science']['total'], 3)  # 1 boy in G9 + 2 girls in G10
        self.assertEqual(g910['science']['male'], 1)
        self.assertEqual(g910['science']['female'], 2)
        self.assertEqual(g910['humanities']['total'], 1)
        self.assertEqual(g910['humanities']['female'], 1)
        self.assertEqual(g910['business']['total'], 1)
        self.assertEqual(g910['business']['male'], 1)

        # Classwise breakdown
        classwise = {c['class_name']: c for c in ctx['classwise_students']}
        self.assertIn('Class 8', classwise)
        self.assertIn('Grade 9', classwise)
        self.assertIn('Grade 10', classwise)

        self.assertEqual(classwise['Class 8']['total_students'], 2)
        self.assertFalse(classwise['Class 8']['has_groups'])

        self.assertEqual(classwise['Grade 9']['total_students'], 3)
        self.assertTrue(classwise['Grade 9']['has_groups'])

        self.assertEqual(classwise['Grade 10']['total_students'], 2)
        self.assertTrue(classwise['Grade 10']['has_groups'])

        # Verify HTML contains separated group sections and labels
        self.assertContains(res, 'Grade 9 Students')
        self.assertContains(res, 'Grade 10 Students')
        self.assertContains(res, 'Academic Groups Breakdown')
        self.assertContains(res, 'Separated group distribution for Grade 9 and Grade 10')
        self.assertContains(res, 'Classwise Student Distribution')


class PublicPageTests(TestCase):
    def setUp(self):
        self.school_tenant = School.objects.create(
            name="Matkhola ML High School",
            slug="matkhola",
            is_active=True
        )
        self.school = SchoolSetting.objects.create(
            school=self.school_tenant,
            school_name="Matkhola ML High School",
            school_motto="Excellence in Education",
            address="Dhanmondi, Dhaka",
            phone="+880 1711-234567",
            email="info@school.edu"
        )
        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.notice = Notice.objects.create(
            school=self.school_tenant,
            title="Annual Examination Notice 2026",
            category=Notice.Category.EXAMINATION,
            content="Examination will be held under NCTB creative question pattern.",
            is_pinned=True,
            is_active=True
        )
        self.admin = User.objects.create_user(username='admin_pub', password='password123', role=User.Role.ADMIN, school=self.school_tenant)

    def test_public_home_accessible_unauthenticated(self):
        # Unauthenticated visitor to root landing page sees uSkill platform service landing page
        res = self.client.get(reverse('public_home'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'core/platform_landing.html')
        self.assertContains(res, "uSkill")
        self.assertContains(res, "School Management System")
        self.assertContains(res, "Sign Up Your School")
        self.assertContains(res, "Sign In to Portal")
        self.assertContains(res, "Participating Schools")
        self.assertNotContains(res, "top-info-bar")
        self.assertNotContains(res, "Annual Examination Notice 2026")
        # Ensure no school-level students or staff info appears on the SaaS public page
        self.assertNotContains(res, "Enrolled Students")
        self.assertNotContains(res, "Faculty & Staff")

    def test_school_public_home_unauthenticated(self):
        # Unauthenticated visitor to specific school tenant URL sees that school's name and school notices
        res = self.client.get(reverse('school_public_home', kwargs={'slug': 'matkhola'}))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'core/public_home.html')
        self.assertContains(res, "Matkhola ML High School")
        self.assertContains(res, "Excellence in Education")
        self.assertContains(res, "Annual Examination Notice 2026")
        self.assertNotContains(res, "top-info-bar")
        self.assertNotContains(res, "Sign Up Your School")
        self.assertContains(res, reverse('school_login', kwargs={'slug': 'matkhola'}))

    def test_public_home_with_authenticated_user(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('public_home'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Dashboard")

    def test_notice_model(self):
        self.assertEqual(str(self.notice), "Annual Examination Notice 2026")
        self.assertTrue(self.notice.is_pinned)
        self.assertTrue(self.notice.is_active)


class PublicDashboardTests(TestCase):
    def setUp(self):
        self.school_tenant = School.objects.create(
            name="Matkhola ML High School",
            slug="matkhola",
            is_active=True
        )
        self.school_setting = SchoolSetting.objects.create(
            school=self.school_tenant,
            school_name="Matkhola ML High School",
            school_motto="Excellence in Education",
        )
        self.admin = User.objects.create_user(
            username='admin_dash',
            password='password123',
            role=User.Role.ADMIN,
            school=self.school_tenant
        )

    def test_dashboard_unauthenticated_public_view(self):
        # Visiting /dashboard/ without login
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'core/dashboard.html')
        # Shows website name, not school name
        self.assertContains(res, "uSkill School Management System")
        self.assertNotContains(res, "Matkhola ML High School")
        # No top navbar or sidebar for unauthenticated public visitor
        self.assertNotContains(res, '<nav class="navbar navbar-expand navbar-custom')
        self.assertNotContains(res, '<nav class="sidebar')
        # Shows Sign In button and Platform Overview
        self.assertContains(res, "Sign In to Portal")
        self.assertContains(res, "uSkill Cloud Platform Architecture")
        # Ensure no school-level student or staff info is visible to public visitor
        self.assertNotContains(res, "Students &amp; Academic Enrollment")
        self.assertNotContains(res, "Staff &amp; Faculty")
        self.assertNotContains(res, "Admit Student")
        self.assertNotContains(res, "Recent Students Admitted")
        self.assertNotContains(res, "Recent Staff Joined")

    def test_dashboard_authenticated_school_admin_view(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)
        # Authenticated school admin sees top bar and sidebar and school name
        self.assertContains(res, '<nav class="navbar navbar-expand navbar-custom')
        self.assertContains(res, '<nav class="sidebar')
        self.assertContains(res, "Matkhola ML High School")

    def test_school_dashboard_public_link_targets_school_public_page(self):
        # When logged in as School Admin, "See as Public" / "Public Website" links navigate to the school's public page
        self.client.force_login(self.admin)
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)
        school_public_url = reverse('school_public_home', kwargs={'slug': self.school_tenant.slug})
        self.assertContains(res, f'href="{school_public_url}"')

        # When logged in as Website Admin, "See as Public" navigates to SaaS platform landing page
        website_admin = User.objects.create_superuser(
            username='webadmin_dash',
            password='password123',
            email='admin@uskill.com'
        )
        self.client.force_login(website_admin)
        session = self.client.session
        session['login_role'] = 'website_admin'
        session['current_school_slug'] = 'platform'
        session.save()

        res_admin = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res_admin.status_code, 200)
        self.assertContains(res_admin, f'href="{reverse("public_home")}"')

    def test_unauthenticated_login_public_link_and_identity(self):
        # Visiting generic /login/ unauthenticated
        res = self.client.get(reverse('login'))
        self.assertEqual(res.status_code, 200)
        # Link to Public Website on login page points to root SaaS landing page (/), never school tenant
        self.assertContains(res, f'href="{reverse("public_home")}"')
        self.assertNotContains(res, f'href="{reverse("school_public_home", kwargs={"slug": self.school_tenant.slug})}"')
        # Does not show a specific school badge on generic SaaS login
        self.assertNotContains(res, "Matkhola ML High School")

    def test_scoped_school_login_public_link_and_identity(self):
        # Visiting tenant-scoped /s/matkhola/login/
        res = self.client.get(reverse('school_login', kwargs={'slug': self.school_tenant.slug}))
        self.assertEqual(res.status_code, 200)
        # Link points to school's public website
        self.assertContains(res, f'href="{reverse("school_public_home", kwargs={"slug": self.school_tenant.slug})}"')
        # Displays the school's badge
        self.assertContains(res, "Matkhola ML High School")

    def test_unauthenticated_dashboard_public_link_targets_platform_landing(self):
        # Visiting /dashboard/ unauthenticated
        res = self.client.get(reverse('dashboard'))
        self.assertEqual(res.status_code, 200)
        # "Public Website" button points to root SaaS landing page (/), never school tenant
        self.assertContains(res, f'href="{reverse("public_home")}"')
        self.assertNotContains(res, f'href="{reverse("school_public_home", kwargs={"slug": self.school_tenant.slug})}"')


class NoticeManagerTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin_notice', password='password123', role=User.Role.ADMIN)
        self.teacher = User.objects.create_user(username='teacher_notice', password='password123', role=User.Role.TEACHER)
        self.student_user = User.objects.create_user(username='student_notice', password='password123', role=User.Role.STUDENT)

        self.notice1 = Notice.objects.create(
            title="Summer Vacation Schedule",
            category=Notice.Category.HOLIDAY,
            content="The school will remain closed for summer vacation from June 1 to June 15.",
            is_pinned=True,
            is_active=True
        )
        self.notice2 = Notice.objects.create(
            title="Science Fair Registration",
            category=Notice.Category.EVENT,
            content="Register your science fair projects with the physics department.",
            is_pinned=False,
            is_active=True
        )
        self.notice3 = Notice.objects.create(
            title="Internal Staff Draft Notice",
            category=Notice.Category.ACADEMIC,
            content="This is an unpublished draft circular.",
            is_pinned=False,
            is_active=False
        )

    def test_notice_list_as_admin(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('notice_list'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'core/notice_list.html')
        self.assertEqual(res.context['total_notices'], 3)
        self.assertEqual(res.context['pinned_count'], 1)
        self.assertEqual(res.context['active_count'], 2)
        self.assertContains(res, "Summer Vacation Schedule")
        self.assertContains(res, "Science Fair Registration")

    def test_notice_list_as_teacher(self):
        self.client.force_login(self.teacher)
        res = self.client.get(reverse('notice_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Summer Vacation Schedule")

    def test_notice_list_filters_and_search(self):
        self.client.force_login(self.admin)

        # Search filter
        res_search = self.client.get(reverse('notice_list'), {'q': 'Vacation'})
        self.assertEqual(res_search.status_code, 200)
        notices = list(res_search.context['notices'])
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].id, self.notice1.id)

        # Category filter
        res_cat = self.client.get(reverse('notice_list'), {'category': Notice.Category.EVENT})
        self.assertEqual(res_cat.status_code, 200)
        notices = list(res_cat.context['notices'])
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].id, self.notice2.id)

        # Pinned filter
        res_pin = self.client.get(reverse('notice_list'), {'status': 'pinned'})
        self.assertEqual(res_pin.status_code, 200)
        notices = list(res_pin.context['notices'])
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].id, self.notice1.id)

        # Inactive filter
        res_inactive = self.client.get(reverse('notice_list'), {'status': 'inactive'})
        self.assertEqual(res_inactive.status_code, 200)
        notices = list(res_inactive.context['notices'])
        self.assertEqual(len(notices), 1)
        self.assertEqual(notices[0].id, self.notice3.id)

    def test_notice_create_by_admin(self):
        self.client.force_login(self.admin)
        post_data = {
            'title': 'New Admission Circular 2027',
            'category': Notice.Category.ADMISSION,
            'published_date': '2026-11-25',
            'content': 'Online applications for Admission 2027 are now open.',
            'is_pinned': 'on',
            'is_active': 'on',
        }
        res = self.client.post(reverse('notice_create'), post_data)
        self.assertRedirects(res, reverse('notice_list'))
        created = Notice.objects.get(title='New Admission Circular 2027')
        self.assertEqual(created.category, Notice.Category.ADMISSION)
        self.assertTrue(created.is_pinned)
        self.assertTrue(created.is_active)

    def test_notice_edit_by_admin(self):
        self.client.force_login(self.admin)
        # GET edit form
        get_res = self.client.get(reverse('notice_edit', args=[self.notice2.id]))
        self.assertEqual(get_res.status_code, 200)
        self.assertTemplateUsed(get_res, 'core/notice_edit.html')

        # POST update
        update_data = {
            'title': 'Science Fair Registration Extended',
            'category': Notice.Category.EVENT,
            'published_date': '2026-11-25',
            'content': 'Deadline extended to next Monday.',
            'is_pinned': 'on',
            'is_active': 'on',
        }
        post_res = self.client.post(reverse('notice_edit', args=[self.notice2.id]), update_data)
        self.assertRedirects(post_res, reverse('notice_list'))
        self.notice2.refresh_from_db()
        self.assertEqual(self.notice2.title, 'Science Fair Registration Extended')
        self.assertTrue(self.notice2.is_pinned)

    def test_notice_toggle_pin(self):
        self.client.force_login(self.admin)
        self.assertFalse(self.notice2.is_pinned)
        res = self.client.get(reverse('notice_toggle_pin', args=[self.notice2.id]))
        self.assertRedirects(res, reverse('notice_list'))
        self.notice2.refresh_from_db()
        self.assertTrue(self.notice2.is_pinned)

        # Toggle back
        res2 = self.client.get(reverse('notice_toggle_pin', args=[self.notice2.id]))
        self.assertRedirects(res2, reverse('notice_list'))
        self.notice2.refresh_from_db()
        self.assertFalse(self.notice2.is_pinned)

    def test_notice_toggle_status(self):
        self.client.force_login(self.admin)
        self.assertTrue(self.notice1.is_active)
        res = self.client.get(reverse('notice_toggle_status', args=[self.notice1.id]))
        self.assertRedirects(res, reverse('notice_list'))
        self.notice1.refresh_from_db()
        self.assertFalse(self.notice1.is_active)

    def test_notice_delete(self):
        self.client.force_login(self.admin)
        notice_id = self.notice3.id
        res = self.client.get(reverse('notice_delete', args=[notice_id]))
        self.assertRedirects(res, reverse('notice_list'))
        self.assertFalse(Notice.objects.filter(id=notice_id).exists())

    def test_notice_admin_actions_forbidden_for_teacher(self):
        self.client.force_login(self.teacher)

        # Attempting create
        res_create = self.client.post(reverse('notice_create'), {
            'title': 'Teacher Announcement',
            'category': Notice.Category.ACADEMIC,
            'content': 'Unauthorized notice.',
        })
        self.assertEqual(res_create.status_code, 302)  # redirected by admin_required

        # Attempting edit
        res_edit = self.client.get(reverse('notice_edit', args=[self.notice1.id]))
        self.assertEqual(res_edit.status_code, 302)

        # Attempting delete
        res_delete = self.client.get(reverse('notice_delete', args=[self.notice1.id]))
        self.assertEqual(res_delete.status_code, 302)
        self.assertTrue(Notice.objects.filter(id=self.notice1.id).exists())


class MultiTenantProvisioningAndRegistrationTests(TestCase):
    def test_provision_new_school_service(self):
        school, admin_user = provision_new_school(
            school_name="Willow Creek Academy",
            slug="willowcreek",
            admin_name="Dr. Alice Smith",
            admin_username="willow_admin",
            admin_email="alice@willowcreek.edu",
            admin_password="Password123!",
            phone="+880 1711-998877",
            address="Gulshan 2, Dhaka",
            motto="Empowering Minds, Inspiring Futures",
        )

        self.assertIsNotNone(school.id)
        self.assertEqual(school.slug, "willowcreek")
        self.assertEqual(school.name, "Willow Creek Academy")
        self.assertTrue(school.is_active)

        # Admin user
        self.assertEqual(admin_user.school, school)
        self.assertEqual(admin_user.role, User.Role.ADMIN)
        self.assertTrue(admin_user.check_password("Password123!"))

        # Pre-configured classes & Section A
        classes = ClassLevel.objects.filter(school=school)
        self.assertEqual(classes.count(), 5)
        for cl in classes:
            self.assertTrue(Section.objects.filter(class_level=cl, name="A").exists())

        # Pre-configured NCTB subjects
        subjects = Subject.objects.filter(school=school)
        self.assertGreaterEqual(subjects.count(), 9)

        # Pre-configured Session & Term
        sessions = AcademicSession.objects.filter(school=school, is_current=True)
        self.assertEqual(sessions.count(), 1)
        self.assertEqual(AcademicTerm.objects.filter(session=sessions.first()).count(), 1)

        # Welcome Notice
        notices = Notice.objects.filter(school=school)
        self.assertEqual(notices.count(), 1)
        self.assertIn("Welcome", notices.first().title)

    def test_school_register_view_get(self):
        res = self.client.get(reverse('school_register'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'core/school_register.html')
        self.assertContains(res, "Register Your School Institution")
        # Ensure autofill protection is in place
        self.assertContains(res, 'autocomplete="off"')
        self.assertContains(res, 'autocomplete="new-password"')

    def test_school_register_view_post_success(self):
        post_data = {
            'school_name': 'Horizon International School',
            'slug': 'horizon-intl',
            'motto': 'Excellence in Global Learning',
            'phone': '+880 1711-554433',
            'address': 'Uttara, Dhaka',
            'admin_name': 'Principal David Miller',
            'admin_username': 'horizon_admin',
            'admin_email': 'miller@horizon.edu',
            'admin_password': 'SafePassword123!',
            'admin_password_confirm': 'SafePassword123!',
        }
        res = self.client.post(reverse('school_register'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        # Check school created in PENDING status
        school = School.objects.get(slug='horizon-intl')
        self.assertEqual(school.name, 'Horizon International School')
        self.assertEqual(school.status, School.Status.PENDING)
        self.assertFalse(school.is_active)

        # Check admin created inactive and NOT logged in
        user = User.objects.get(username='horizon_admin')
        self.assertEqual(user.school, school)
        self.assertFalse(user.is_active)
        self.assertNotIn('_auth_user_id', self.client.session)
        self.assertTemplateUsed(res, 'core/registration_pending.html')
        self.assertContains(res, "Application Submitted for Review")
        self.assertContains(res, "Pending Website Admin Approval")

    def test_superuser_direct_provisioning_is_immediately_approved(self):
        superuser = User.objects.create_superuser(username="super_onboarder", password="password123")
        self.client.force_login(superuser)
        post_data = {
            'school_name': 'Master Provisioned School',
            'slug': 'master-prov',
            'motto': 'Master School Motto',
            'phone': '+880 1711-000111',
            'address': 'Dhanmondi, Dhaka',
            'admin_name': 'Principal Master',
            'admin_username': 'prov_admin',
            'admin_email': 'master@prov.edu',
            'admin_password': 'SafePassword123!',
            'admin_password_confirm': 'SafePassword123!',
        }
        res = self.client.post(reverse('school_register'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertRedirects(res, reverse('platform_dashboard'))
        school = School.objects.get(slug='master-prov')
        self.assertEqual(school.status, School.Status.APPROVED)
        self.assertTrue(school.is_active)
        user = User.objects.get(username='prov_admin')
        self.assertTrue(user.is_active)

    def test_platform_admin_approves_school_activates_admin_login(self):
        # Create a pending school with inactive admin
        school, admin_user = provision_new_school(
            school_name="Pinecrest Academy",
            slug="pinecrest",
            admin_name="Dr. Pine",
            admin_username="pine_admin",
            admin_email="pine@pinecrest.edu",
            admin_password="Password123!",
            status=School.Status.PENDING,
            is_active=False,
        )
        self.assertEqual(school.status, School.Status.PENDING)
        self.assertFalse(school.is_active)
        self.assertFalse(admin_user.is_active)

        # Superadmin approves the school
        superuser = User.objects.create_superuser(username="super_approver", password="password123")
        self.client.force_login(superuser)

        res = self.client.get(reverse('platform_approve_school', args=[school.id]))
        self.assertRedirects(res, reverse('platform_dashboard'))

        school.refresh_from_db()
        admin_user.refresh_from_db()
        self.assertEqual(school.status, School.Status.APPROVED)
        self.assertTrue(school.is_active)
        self.assertIsNotNone(school.approved_at)
        self.assertTrue(admin_user.is_active)

    def test_platform_admin_rejects_school_with_reason(self):
        # Create a pending school with inactive admin
        school, admin_user = provision_new_school(
            school_name="Declined High School",
            slug="declined-high",
            admin_name="Dr. Decliner",
            admin_username="declined_admin",
            admin_email="dec@declined.edu",
            admin_password="Password123!",
            status=School.Status.PENDING,
            is_active=False,
        )
        superuser = User.objects.create_superuser(username="super_rejector", password="password123")
        self.client.force_login(superuser)

        post_data = {'rejection_reason': 'Incomplete institutional accreditation documentation.'}
        res = self.client.post(reverse('platform_reject_school', args=[school.id]), post_data)
        self.assertRedirects(res, reverse('platform_dashboard'))

        school.refresh_from_db()
        admin_user.refresh_from_db()
        self.assertEqual(school.status, School.Status.REJECTED)
        self.assertFalse(school.is_active)
        self.assertEqual(school.rejection_reason, 'Incomplete institutional accreditation documentation.')
        self.assertFalse(admin_user.is_active)

    def test_school_register_duplicate_slug_rejected(self):
        School.objects.create(name="Existing High School", slug="existing-slug")
        post_data = {
            'school_name': 'Duplicate Attempt School',
            'slug': 'existing-slug',
            'admin_name': 'Mr. Test',
            'admin_username': 'test_admin_unique',
            'admin_email': 'test@existing.edu',
            'admin_password': 'Password123!',
            'admin_password_confirm': 'Password123!',
        }
        res = self.client.post(reverse('school_register'), post_data)
        self.assertEqual(res.status_code, 200)
        self.assertFormError(res.context['form'], 'slug', "The subdomain 'existing-slug' is already taken by another registered school.")


class MultiTenantDataIsolationTests(TestCase):
    def setUp(self):
        self.school_a = School.objects.create(name="School Alpha", slug="alpha")
        self.school_b = School.objects.create(name="School Beta", slug="beta")

        self.admin_a = User.objects.create_user(
            username="admin_a", password="password123", role=User.Role.ADMIN, school=self.school_a
        )
        self.admin_b = User.objects.create_user(
            username="admin_b", password="password123", role=User.Role.ADMIN, school=self.school_b
        )

        # Notices in School A and School B
        self.notice_a = Notice.objects.create(
            school=self.school_a,
            title="Notice for School Alpha Only",
            category=Notice.Category.ACADEMIC,
            content="Confidential announcement for Alpha.",
            is_active=True
        )
        self.notice_b = Notice.objects.create(
            school=self.school_b,
            title="Notice for School Beta Only",
            category=Notice.Category.ACADEMIC,
            content="Confidential announcement for Beta.",
            is_active=True
        )

        # Same Class Name in both schools (verifies per-school uniqueness)
        self.class_a = ClassLevel.objects.create(school=self.school_a, name="Grade 10", numeric_order=10)
        self.class_b = ClassLevel.objects.create(school=self.school_b, name="Grade 10", numeric_order=10)

        # Same Admission Number in both schools
        self.student_a = Student.objects.create(
            school=self.school_a,
            admission_number="ADM-COMMON-001",
            first_name="Alpha",
            last_name="Student",
            gender="M",
            parent_name="Parent A",
            parent_phone="111-222-333",
            address="Alpha Street"
        )
        self.student_b = Student.objects.create(
            school=self.school_b,
            admission_number="ADM-COMMON-001",
            first_name="Beta",
            last_name="Student",
            gender="F",
            parent_name="Parent B",
            parent_phone="444-555-666",
            address="Beta Avenue"
        )

    def test_same_identifiers_coexist_across_different_schools(self):
        # Both schools have Class 'Grade 10' and Student 'ADM-COMMON-001'
        self.assertEqual(self.class_a.name, self.class_b.name)
        self.assertNotEqual(self.class_a.id, self.class_b.id)
        self.assertEqual(self.student_a.admission_number, self.student_b.admission_number)
        self.assertNotEqual(self.student_a.id, self.student_b.id)

    def test_cross_tenant_access_blocked_by_middleware(self):
        # Login as User of School A
        self.client.force_login(self.admin_a)

        # Request with Host of School B (e.g. beta.localhost) to private portal
        res = self.client.get(reverse('dashboard'), HTTP_HOST="beta.localhost:8000")
        self.assertEqual(res.status_code, 403)
        self.assertIn("Institution Boundary Protection", res.content.decode('utf-8'))

    def test_authenticated_user_can_view_other_school_public_page(self):
        # User of School A visits School B's public homepage via subdomain and path prefix
        self.client.force_login(self.admin_a)

        # Via subdomain
        res_sub = self.client.get(reverse('public_home'), HTTP_HOST="beta.localhost:8000")
        self.assertEqual(res_sub.status_code, 200)

        # Via path prefix
        res_prefix = self.client.get(reverse('school_public_home', kwargs={'slug': 'beta'}))
        self.assertEqual(res_prefix.status_code, 200)

    def test_authenticated_user_blocked_from_other_school_path_prefix_portal(self):
        # User of School A tries to access School B's dashboard via path prefix
        self.client.force_login(self.admin_a)
        res = self.client.get(reverse('school_dashboard', kwargs={'slug': 'beta'}))
        self.assertEqual(res.status_code, 403)
        self.assertIn("Institution Boundary Protection", res.content.decode('utf-8'))

    def test_authenticated_user_generic_host_resolves_own_school(self):
        # Set a stale school slug in session
        session = self.client.session
        session['current_school_slug'] = 'beta'
        session.save()

        # Login as User of School A and request generic /dashboard/
        self.client.force_login(self.admin_a)
        res = self.client.get(reverse('dashboard'), HTTP_HOST="localhost:8000")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.client.session['current_school_slug'], 'alpha')

    def test_directory_lists_active_schools(self):
        # Regular school admin is blocked and redirected to dashboard for privacy
        self.client.force_login(self.admin_a)
        res_admin = self.client.get(reverse('school_explore'))
        self.assertRedirects(res_admin, reverse('dashboard'))

        # Only SuperAdmin can view the platform directory
        superuser = User.objects.create_superuser(username="boss_dir", password="password123")
        self.client.force_login(superuser)
        res = self.client.get(reverse('school_explore'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "School Alpha")
        self.assertContains(res, "School Beta")

    def test_student_list_data_isolation(self):
        self.client.force_login(self.admin_b)
        res = self.client.get(reverse('student_list'), HTTP_HOST="beta.localhost:8000")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Beta")
        self.assertNotContains(res, "Alpha")

    def test_notice_list_data_isolation(self):
        self.client.force_login(self.admin_b)
        res = self.client.get(reverse('notice_list'), HTTP_HOST="beta.localhost:8000")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Notice for School Beta Only")
        self.assertNotContains(res, "Notice for School Alpha Only")

    def test_school_public_page_via_subdomain(self):
        # Alpha school public website
        res_a = self.client.get(reverse('public_home'), HTTP_HOST="alpha.localhost:8000")
        self.assertEqual(res_a.status_code, 200)
        self.assertContains(res_a, "School Alpha")
        self.assertNotContains(res_a, "School Beta")

        # Beta school public website
        res_b = self.client.get(reverse('public_home'), HTTP_HOST="beta.localhost:8000")
        self.assertEqual(res_b.status_code, 200)
        self.assertContains(res_b, "School Beta")
        self.assertNotContains(res_b, "School Alpha")

    def test_school_public_page_via_path_prefix(self):
        # Access School Alpha via /s/alpha/
        res_a = self.client.get(reverse('school_public_home', args=['alpha']))
        self.assertEqual(res_a.status_code, 200)
        self.assertContains(res_a, "School Alpha")
        self.assertNotContains(res_a, "School Beta")

        # Access School Beta via /s/beta/
        res_b = self.client.get(reverse('school_public_home', args=['beta']))
        self.assertEqual(res_b.status_code, 200)
        self.assertContains(res_b, "School Beta")
        self.assertNotContains(res_b, "School Alpha")


class PlatformSuperadminTests(TestCase):
    def setUp(self):
        self.superuser = User.objects.create_superuser(username="platform_boss", password="password123")
        self.regular_admin = User.objects.create_user(username="regular_principal", password="password123", role=User.Role.ADMIN)
        self.school = School.objects.create(name="Starlight Academy", slug="starlight", is_active=True)

    def test_platform_dashboard_restricted_from_regular_admin(self):
        self.client.force_login(self.regular_admin)
        res = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res.status_code, 302)  # Redirects away because not superuser

    def test_platform_dashboard_accessible_by_superuser(self):
        self.client.force_login(self.superuser)
        res = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'core/platform_dashboard.html')
        self.assertContains(res, "Starlight Academy")
        self.assertContains(res, "uSkill Platform Dashboard")

    def test_superuser_redirected_to_platform_dashboard_from_default_dashboard(self):
        self.client.force_login(self.superuser)
        res = self.client.get(reverse('dashboard'))
        self.assertRedirects(res, reverse('platform_dashboard'))

    def test_platform_toggle_school_suspension(self):
        self.client.force_login(self.superuser)
        self.assertTrue(self.school.is_active)

        # Suspend
        res = self.client.get(reverse('platform_toggle_school', args=[self.school.id]))
        self.assertRedirects(res, reverse('platform_dashboard'))
        self.school.refresh_from_db()
        self.assertFalse(self.school.is_active)

        # Reactivate
        res2 = self.client.get(reverse('platform_toggle_school', args=[self.school.id]))
        self.assertRedirects(res2, reverse('platform_dashboard'))
        self.school.refresh_from_db()
        self.assertTrue(self.school.is_active)

    def test_platform_delete_school_restricted_from_regular_admin(self):
        self.client.force_login(self.regular_admin)
        res = self.client.post(reverse('platform_delete_school', args=[self.school.id]))
        self.assertEqual(res.status_code, 302)  # Denied & redirected
        self.assertTrue(School.objects.filter(id=self.school.id).exists())

    def test_platform_delete_school_can_delete_last_remaining_school(self):
        self.client.force_login(self.superuser)
        # Ensure only 1 school exists
        School.objects.exclude(id=self.school.id).delete()
        self.assertEqual(School.objects.count(), 1)

        res = self.client.post(reverse('platform_delete_school', args=[self.school.id]))
        self.assertRedirects(res, reverse('platform_dashboard'))
        self.assertFalse(School.objects.filter(id=self.school.id).exists())
        self.assertEqual(School.objects.count(), 0)
        messages = list(get_messages(res.wsgi_request))
        self.assertTrue(any("permanently removed" in str(m) for m in messages))

    def test_platform_delete_school_successful_by_superuser(self):
        self.client.force_login(self.superuser)
        # Create a second school so total schools > 1
        second_school = School.objects.create(name="Secondary Academy", slug="secondary", is_active=True)
        self.assertGreaterEqual(School.objects.count(), 2)

        # Delete secondary school via POST
        res = self.client.post(reverse('platform_delete_school', args=[second_school.id]))
        self.assertRedirects(res, reverse('platform_dashboard'))
        self.assertFalse(School.objects.filter(id=second_school.id).exists())
        self.assertTrue(School.objects.filter(id=self.school.id).exists())

    def test_platform_delete_school_confirm_param_successful(self):
        self.client.force_login(self.superuser)
        third_school = School.objects.create(name="Third Academy", slug="third", is_active=True)
        self.assertGreaterEqual(School.objects.count(), 2)

        # Delete via GET with confirm=1
        res = self.client.get(reverse('platform_delete_school', args=[third_school.id]) + '?confirm=1')
        self.assertRedirects(res, reverse('platform_dashboard'))
        self.assertFalse(School.objects.filter(id=third_school.id).exists())

    def test_platform_dashboard_and_public_home_render_with_zero_schools(self):
        self.client.force_login(self.superuser)
        School.objects.all().delete()
        self.assertEqual(School.objects.count(), 0)

        # Platform dashboard should render cleanly
        res = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "No schools found")

        # Public home should render cleanly with default fallback
        res_public = self.client.get(reverse('public_home'))
        self.assertEqual(res_public.status_code, 200)

    def test_platform_dashboard_shows_admin_login_info(self):
        self.client.force_login(self.superuser)
        # Create an admin user for the school with initial_password
        admin_user = User.objects.create_user(
            username="starlight_admin",
            password="secret_password123",
            role=User.Role.ADMIN,
            school=self.school
        )
        admin_user.initial_password = "secret_password123"
        admin_user.save()

        res = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "@starlight_admin")
        self.assertContains(res, "secret_password123")
        self.assertContains(res, "Login as Admin")

    def test_platform_login_as_school_admin_and_return_to_master(self):
        self.client.force_login(self.superuser)

        # 1. Click 'Login as School Admin'
        res = self.client.get(reverse('platform_login_as_school_admin', args=[self.school.id]))
        self.assertRedirects(res, reverse('school_dashboard', kwargs={'slug': self.school.slug}))
        self.assertEqual(self.client.session.get('login_role'), 'school_admin')
        self.assertEqual(self.client.session.get('current_school_slug'), self.school.slug)

        # 2. In school_admin mode, Platform Master should be blocked
        res_blocked = self.client.get(reverse('platform_dashboard'))
        self.assertRedirects(res_blocked, reverse('dashboard'))

        # 3. Return to master
        res_return = self.client.get(reverse('platform_return_to_master'))
        self.assertRedirects(res_return, reverse('platform_dashboard'))
        self.assertEqual(self.client.session.get('login_role'), 'website_admin')

        # 4. Now platform dashboard is accessible again
        res_ok = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res_ok.status_code, 200)

    def test_platform_reset_school_admin_password_auto_generates_password(self):
        self.client.force_login(self.superuser)
        admin_user = User.objects.create_user(
            username="school_admin_reset_test",
            password="initialPassword123!",
            role=User.Role.ADMIN,
            school=self.school
        )

        res = self.client.post(reverse('platform_reset_school_admin_password', args=[self.school.id]), {
            'custom_password': ''
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertRedirects(res, reverse('platform_dashboard'))

        admin_user.refresh_from_db()
        self.assertFalse(admin_user.check_password('initialPassword123!'))
        self.assertIsNotNone(admin_user.initial_password)
        self.assertTrue(admin_user.check_password(admin_user.initial_password))
        self.assertTrue(admin_user.must_change_password)

    def test_platform_reset_school_admin_password_custom_password(self):
        self.client.force_login(self.superuser)
        admin_user = User.objects.create_user(
            username="school_admin_custom_test",
            password="initialPassword123!",
            role=User.Role.ADMIN,
            school=self.school
        )

        res = self.client.post(reverse('platform_reset_school_admin_password', args=[self.school.id]), {
            'custom_password': 'SpecificMasterPassword99!'
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertRedirects(res, reverse('platform_dashboard'))

        admin_user.refresh_from_db()
        self.assertTrue(admin_user.check_password('SpecificMasterPassword99!'))
        self.assertEqual(admin_user.initial_password, 'SpecificMasterPassword99!')
        self.assertTrue(admin_user.must_change_password)

    def test_platform_reset_school_admin_password_forbidden_for_regular_admin(self):
        self.client.force_login(self.regular_admin)
        res = self.client.post(reverse('platform_reset_school_admin_password', args=[self.school.id]), {
            'custom_password': 'HackedPassword123!'
        })
        self.assertEqual(res.status_code, 302)


class MultiTabSessionTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="MultiTab High School", slug="multitab", is_active=True)
        self.user_tab1 = User.objects.create_user(
            username="user_tab1",
            password="password123",
            role=User.Role.ADMIN,
            is_superuser=True
        )
        self.user_tab2 = User.objects.create_user(
            username="user_tab2",
            password="password123",
            role=User.Role.ADMIN,
            school=self.school
        )

    def test_multi_tab_session_isolation_different_users(self):
        from django.test import RequestFactory
        from django.contrib.auth import login
        from django.contrib.auth.middleware import AuthenticationMiddleware
        from django.http import HttpResponse, HttpResponseRedirect
        from core.middleware import MultiTabSessionMiddleware

        rf = RequestFactory()
        session_mw = MultiTabSessionMiddleware(lambda r: HttpResponse('ok'))
        auth_mw = AuthenticationMiddleware(lambda r: HttpResponse('ok'))
        browser_cookies = {}

        # 1. Login user 1 in Tab 1 (tab=t1)
        req1 = rf.get('/login/?tab=t1')
        req1.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1)
        auth_mw.process_request(req1)
        login(req1, self.user_tab1)
        resp1 = HttpResponseRedirect('/dashboard/')
        resp1 = session_mw.process_response(req1, resp1)
        for c, morsel in resp1.cookies.items():
            browser_cookies[c] = morsel.value

        self.assertIn('sessionid_t1', browser_cookies)
        self.assertIn('tab=t1', resp1['Location'])

        # 2. Login user 2 in Tab 2 (tab=t2)
        req2 = rf.get('/login/?tab=t2')
        req2.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2)
        auth_mw.process_request(req2)
        login(req2, self.user_tab2)
        resp2 = HttpResponseRedirect('/dashboard/')
        resp2 = session_mw.process_response(req2, resp2)
        for c, morsel in resp2.cookies.items():
            browser_cookies[c] = morsel.value

        self.assertIn('sessionid_t2', browser_cookies)
        self.assertIn('tab=t2', resp2['Location'])

        # 3. Request in Tab 1 retrieves user 1
        req1_sub = rf.get('/dashboard/?tab=t1')
        req1_sub.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1_sub)
        auth_mw.process_request(req1_sub)
        self.assertEqual(req1_sub.user.id, self.user_tab1.id)
        self.assertEqual(req1_sub.tab_id, 't1')

        # 4. Request in Tab 2 retrieves user 2
        req2_sub = rf.get('/dashboard/?tab=t2')
        req2_sub.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2_sub)
        auth_mw.process_request(req2_sub)
        self.assertEqual(req2_sub.user.id, self.user_tab2.id)
        self.assertEqual(req2_sub.tab_id, 't2')

    def test_multi_tab_session_logout_isolation(self):
        from django.test import RequestFactory
        from django.contrib.auth import login, logout
        from django.contrib.auth.middleware import AuthenticationMiddleware
        from django.http import HttpResponse, HttpResponseRedirect
        from core.middleware import MultiTabSessionMiddleware

        rf = RequestFactory()
        session_mw = MultiTabSessionMiddleware(lambda r: HttpResponse('ok'))
        auth_mw = AuthenticationMiddleware(lambda r: HttpResponse('ok'))
        browser_cookies = {}

        # Login Tab 1
        req1 = rf.get('/login/?tab=t1')
        req1.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1)
        auth_mw.process_request(req1)
        login(req1, self.user_tab1)
        resp1 = session_mw.process_response(req1, HttpResponseRedirect('/dashboard/'))
        for c, morsel in resp1.cookies.items():
            browser_cookies[c] = morsel.value

        # Login Tab 2
        req2 = rf.get('/login/?tab=t2')
        req2.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2)
        auth_mw.process_request(req2)
        login(req2, self.user_tab2)
        resp2 = session_mw.process_response(req2, HttpResponseRedirect('/dashboard/'))
        for c, morsel in resp2.cookies.items():
            browser_cookies[c] = morsel.value

        # Logout in Tab 1
        req1_logout = rf.get('/logout/?tab=t1')
        req1_logout.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1_logout)
        auth_mw.process_request(req1_logout)
        logout(req1_logout)
        resp1_logout = session_mw.process_response(req1_logout, HttpResponseRedirect('/login/'))
        for c, morsel in resp1_logout.cookies.items():
            if morsel.value == '':
                browser_cookies.pop(c, None)

        self.assertNotIn('sessionid_t1', browser_cookies)
        self.assertIn('sessionid_t2', browser_cookies)

        # Tab 2 remains authenticated as user_tab2
        req2_check = rf.get('/dashboard/?tab=t2')
        req2_check.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2_check)
        auth_mw.process_request(req2_check)
        self.assertTrue(req2_check.user.is_authenticated)
        self.assertEqual(req2_check.user.id, self.user_tab2.id)

    def test_multi_tab_session_fallback_without_tab_param(self):
        from django.test import RequestFactory
        from django.contrib.auth import login
        from django.contrib.auth.middleware import AuthenticationMiddleware
        from django.http import HttpResponse, HttpResponseRedirect
        from core.middleware import MultiTabSessionMiddleware

        rf = RequestFactory()
        session_mw = MultiTabSessionMiddleware(lambda r: HttpResponse('ok'))
        auth_mw = AuthenticationMiddleware(lambda r: HttpResponse('ok'))

        req = rf.get('/dashboard/')
        session_mw.process_request(req)
        auth_mw.process_request(req)
        self.assertIsNone(req.tab_id)
        self.assertEqual(req.session_cookie_name, settings.SESSION_COOKIE_NAME)

    def test_new_session_tab_option_visible_only_for_website_admin(self):
        # 1. As regular school admin, New Session Tab is NOT visible in navbar
        self.client.force_login(self.user_tab2)
        res_school = self.client.get(reverse('dashboard'))
        self.assertEqual(res_school.status_code, 200)
        self.assertNotContains(res_school, "New Session Tab")

        # 2. As superuser (Website Admin), New Session Tab IS visible
        self.client.force_login(self.user_tab1)
        res_master = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res_master.status_code, 200)
        self.assertContains(res_master, "New Session Tab")

    def test_multi_tab_session_forking_and_reload_isolation(self):
        from django.test import RequestFactory
        from django.contrib.auth import login
        from django.contrib.auth.middleware import AuthenticationMiddleware
        from django.http import HttpResponse
        from core.middleware import MultiTabSessionMiddleware, TenantMiddleware

        rf = RequestFactory()
        school_a = School.objects.create(name="School Alpha", slug="school_a", is_active=True)
        school_b = School.objects.create(name="School Beta", slug="school_b", is_active=True)
        school_c = School.objects.create(name="School Gamma", slug="school_c", is_active=True)

        session_mw = MultiTabSessionMiddleware(lambda r: HttpResponse('ok'))
        auth_mw = AuthenticationMiddleware(lambda r: HttpResponse('ok'))
        tenant_mw = TenantMiddleware(lambda r: HttpResponse('ok'))
        browser_cookies = {}

        # 1. Base login in Tab 1 (tab=t1) as superuser
        req1 = rf.get('/login/?tab=t1')
        req1.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1)
        auth_mw.process_request(req1)
        login(req1, self.user_tab1)
        req1.session['current_school_slug'] = school_a.slug
        req1.session['login_role'] = 'school_admin'
        req1.session.save()
        resp1 = HttpResponse('ok')
        session_mw.process_response(req1, resp1)
        if 'sessionid_t1' in resp1.cookies:
            browser_cookies['sessionid_t1'] = resp1.cookies['sessionid_t1'].value

        # 2. Open Tab 2 forking from Tab 1 (tab=t2&from_tab=t1)
        req2 = rf.get('/s/school_b/dashboard/?tab=t2&from_tab=t1')
        req2.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2)
        auth_mw.process_request(req2)
        tenant_mw.process_request(req2)
        # Tab 2 switches its active school to school_b
        req2.session['current_school_slug'] = school_b.slug
        req2.session.save()
        resp2 = HttpResponse('ok')
        session_mw.process_response(req2, resp2)
        if 'sessionid_t2' in resp2.cookies:
            browser_cookies['sessionid_t2'] = resp2.cookies['sessionid_t2'].value

        # 3. Open Tab 3 forking from Tab 1 (tab=t3&from_tab=t1)
        req3 = rf.get('/s/school_c/dashboard/?tab=t3&from_tab=t1')
        req3.COOKIES = dict(browser_cookies)
        session_mw.process_request(req3)
        auth_mw.process_request(req3)
        tenant_mw.process_request(req3)
        # Tab 3 switches its active school to school_c
        req3.session['current_school_slug'] = school_c.slug
        req3.session.save()
        resp3 = HttpResponse('ok')
        session_mw.process_response(req3, resp3)
        if 'sessionid_t3' in resp3.cookies:
            browser_cookies['sessionid_t3'] = resp3.cookies['sessionid_t3'].value

        # 4. Now RELOAD Tab 1 on generic /dashboard/?tab=t1
        req1_reload = rf.get('/dashboard/?tab=t1')
        req1_reload.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1_reload)
        auth_mw.process_request(req1_reload)
        tenant_mw.process_request(req1_reload)
        self.assertEqual(req1_reload.session.get('current_school_slug'), 'school_a')
        self.assertEqual(req1_reload.school.slug, 'school_a')

        # 5. RELOAD Tab 2 on generic /dashboard/?tab=t2
        req2_reload = rf.get('/dashboard/?tab=t2')
        req2_reload.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2_reload)
        auth_mw.process_request(req2_reload)
        tenant_mw.process_request(req2_reload)
        self.assertEqual(req2_reload.session.get('current_school_slug'), 'school_b')
        self.assertEqual(req2_reload.school.slug, 'school_b')

        # 6. RELOAD Tab 3 on generic /dashboard/?tab=t3
        req3_reload = rf.get('/dashboard/?tab=t3')
        req3_reload.COOKIES = dict(browser_cookies)
        session_mw.process_request(req3_reload)
        auth_mw.process_request(req3_reload)
        tenant_mw.process_request(req3_reload)
        self.assertEqual(req3_reload.session.get('current_school_slug'), 'school_c')
        self.assertEqual(req3_reload.school.slug, 'school_c')

        # 7. RELOAD Tab 1 AGAIN to guarantee no collapse occurred
        req1_reload2 = rf.get('/dashboard/?tab=t1')
        req1_reload2.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1_reload2)
        auth_mw.process_request(req1_reload2)
        tenant_mw.process_request(req1_reload2)
        self.assertEqual(req1_reload2.session.get('current_school_slug'), 'school_a')
        self.assertEqual(req1_reload2.school.slug, 'school_a')

    def test_three_schools_multi_tab_live_simulation(self):
        from django.test import RequestFactory
        from django.contrib.auth import login
        from django.contrib.auth.middleware import AuthenticationMiddleware
        from django.http import HttpResponse
        from core.middleware import MultiTabSessionMiddleware, TenantMiddleware
        from core.views import dashboard
        from students.views import student_list

        rf = RequestFactory()
        school_1 = School.objects.create(name="Asiya Bari High School", slug="asiyabarihighschool", is_active=True)
        school_2 = School.objects.create(name="Matkhola ML High School", slug="matkholamlhighschool", is_active=True)
        school_3 = School.objects.create(name="uSkill English Medium School", slug="uskill", is_active=True)

        session_mw = MultiTabSessionMiddleware(lambda r: HttpResponse('ok'))
        auth_mw = AuthenticationMiddleware(lambda r: HttpResponse('ok'))
        tenant_mw = TenantMiddleware(lambda r: HttpResponse('ok'))
        browser_cookies = {}

        # 1. Login Tab 1 as superuser into Asiya Bari High School
        req1 = rf.get('/s/asiyabarihighschool/dashboard/?tab=t_asiya')
        req1.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1)
        auth_mw.process_request(req1)
        tenant_mw.process_request(req1)
        login(req1, self.user_tab1)
        req1.session['current_school_slug'] = school_1.slug
        req1.session['login_role'] = 'school_admin'
        req1.session.save()
        resp1 = HttpResponse('ok')
        session_mw.process_response(req1, resp1)
        if 'sessionid_t_asiya' in resp1.cookies:
            browser_cookies['sessionid_t_asiya'] = resp1.cookies['sessionid_t_asiya'].value

        # 2. Open Tab 2 forked from Tab 1 into Matkhola ML High School
        req2 = rf.get('/s/matkholamlhighschool/dashboard/?tab=t_matkhola&from_tab=t_asiya')
        req2.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2)
        auth_mw.process_request(req2)
        tenant_mw.process_request(req2)
        req2.session['current_school_slug'] = school_2.slug
        req2.session['login_role'] = 'school_admin'
        req2.session.save()
        resp2 = HttpResponse('ok')
        session_mw.process_response(req2, resp2)
        if 'sessionid_t_matkhola' in resp2.cookies:
            browser_cookies['sessionid_t_matkhola'] = resp2.cookies['sessionid_t_matkhola'].value

        # 3. Open Tab 3 forked from Tab 1 into uSkill English Medium School
        req3 = rf.get('/s/uskill/dashboard/?tab=t_uskill&from_tab=t_asiya')
        req3.COOKIES = dict(browser_cookies)
        session_mw.process_request(req3)
        auth_mw.process_request(req3)
        tenant_mw.process_request(req3)
        req3.session['current_school_slug'] = school_3.slug
        req3.session['login_role'] = 'school_admin'
        req3.session.save()
        resp3 = HttpResponse('ok')
        session_mw.process_response(req3, resp3)
        if 'sessionid_t_uskill' in resp3.cookies:
            browser_cookies['sessionid_t_uskill'] = resp3.cookies['sessionid_t_uskill'].value

        # 4. Verify each tab has independent cookie
        self.assertIn('sessionid_t_asiya', browser_cookies)
        self.assertIn('sessionid_t_matkhola', browser_cookies)
        self.assertIn('sessionid_t_uskill', browser_cookies)
        self.assertNotEqual(browser_cookies['sessionid_t_asiya'], browser_cookies['sessionid_t_matkhola'])
        self.assertNotEqual(browser_cookies['sessionid_t_matkhola'], browser_cookies['sessionid_t_uskill'])

        # 5. Reload Tab 1 -> must strictly resolve Asiya Bari
        req1_rel = rf.get('/dashboard/?tab=t_asiya')
        req1_rel.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1_rel)
        auth_mw.process_request(req1_rel)
        tenant_mw.process_request(req1_rel)
        self.assertEqual(req1_rel.school.slug, 'asiyabarihighschool')
        self.assertEqual(req1_rel.session['current_school_slug'], 'asiyabarihighschool')

        # 6. Reload Tab 2 -> must strictly resolve Matkhola
        req2_rel = rf.get('/dashboard/?tab=t_matkhola')
        req2_rel.COOKIES = dict(browser_cookies)
        session_mw.process_request(req2_rel)
        auth_mw.process_request(req2_rel)
        tenant_mw.process_request(req2_rel)
        self.assertEqual(req2_rel.school.slug, 'matkholamlhighschool')
        self.assertEqual(req2_rel.session['current_school_slug'], 'matkholamlhighschool')

        # 7. Reload Tab 3 -> must strictly resolve uSkill
        req3_rel = rf.get('/dashboard/?tab=t_uskill')
        req3_rel.COOKIES = dict(browser_cookies)
        session_mw.process_request(req3_rel)
        auth_mw.process_request(req3_rel)
        tenant_mw.process_request(req3_rel)
        self.assertEqual(req3_rel.school.slug, 'uskill')
        self.assertEqual(req3_rel.session['current_school_slug'], 'uskill')

        # 8. Reload Tab 1 AGAIN after all other tabs were queried
        req1_rel2 = rf.get('/dashboard/?tab=t_asiya')
        req1_rel2.COOKIES = dict(browser_cookies)
        session_mw.process_request(req1_rel2)
        auth_mw.process_request(req1_rel2)
        tenant_mw.process_request(req1_rel2)
        self.assertEqual(req1_rel2.school.slug, 'asiyabarihighschool')
        self.assertEqual(req1_rel2.session['current_school_slug'], 'asiyabarihighschool')

    def test_logout_school_removes_from_active_list_and_dropdown(self):
        self.client.force_login(self.user_tab1)
        school_x = School.objects.create(name="School X", slug="school_x", is_active=True)
        school_y = School.objects.create(name="School Y", slug="school_y", is_active=True)

        # Login to School X and School Y as admin
        self.client.get(reverse('platform_login_as_school_admin', kwargs={'school_id': school_x.id}), follow=True)
        self.client.get(reverse('platform_login_as_school_admin', kwargs={'school_id': school_y.id}), follow=True)

        session = self.client.session
        active_logins = session.get('active_school_logins', {})
        self.assertIn('school_x', active_logins)
        self.assertIn('school_y', active_logins)

        # Logout of School Y
        res_logout_y = self.client.get(reverse('logout_school', kwargs={'slug': 'school_y'}), follow=True)
        self.assertEqual(res_logout_y.status_code, 200)

        session_after = self.client.session
        self.assertNotIn('school_y', session_after.get('active_school_logins', {}))
        self.assertIn('school_x', session_after.get('active_school_logins', {}))

        # Logout of School X (the last active school)
        res_logout_x = self.client.get(reverse('logout_school', kwargs={'slug': 'school_x'}), follow=True)
        self.assertEqual(res_logout_x.status_code, 200)

        session_final = self.client.session
        self.assertNotIn('school_x', session_final.get('active_school_logins', {}))
        self.assertEqual(session_final.get('login_role'), 'website_admin')
        self.assertIsNone(session_final.get('current_school_slug'))

    def test_referer_fallback_resolves_tab_session_when_query_param_missing(self):
        from django.test import RequestFactory
        from django.http import HttpResponse, HttpResponseRedirect
        from core.middleware import MultiTabSessionMiddleware

        rf = RequestFactory()
        session_mw = MultiTabSessionMiddleware(lambda r: HttpResponse('ok'))

        # 1. Simulate an initial request on tab 't_dualmark'
        req1 = rf.get('/examinations/dual-report-card/1/?exam1=1&exam2=2&tab=t_dualmark')
        session_mw.process_request(req1)
        req1.session['user_id'] = 42
        req1.session.save()
        resp1 = HttpResponse('ok')
        session_mw.process_response(req1, resp1)

        cookie_name = f"{settings.SESSION_COOKIE_NAME}_t_dualmark"
        self.assertIn(cookie_name, resp1.cookies)
        tab_session_key = resp1.cookies[cookie_name].value

        # 2. Simulate subsequent request where JavaScript navigated WITHOUT ?tab=,
        # but the browser sends the Referer header from the previous page
        req2 = rf.get(
            '/examinations/dual-report-card/2/?exam1=1&exam2=2',
            HTTP_REFERER='http://testserver/examinations/dual-report-card/1/?exam1=1&exam2=2&tab=t_dualmark'
        )
        req2.COOKIES[cookie_name] = tab_session_key
        session_mw.process_request(req2)

        # Tab ID should be recovered from Referer
        self.assertEqual(req2.tab_id, 't_dualmark')
        self.assertEqual(req2.session_cookie_name, cookie_name)
        self.assertEqual(req2.session.get('user_id'), 42)

        # 3. Simulate redirect from req2 -> should automatically preserve tab parameter
        redirect_resp = HttpResponseRedirect('/some/destination/')
        session_mw.process_response(req2, redirect_resp)
        self.assertIn('tab=t_dualmark', redirect_resp['Location'])

    def test_dual_report_card_student_switch_via_referer_preserves_session(self):
        from examinations.models import Exam
        from core.models import AcademicSession

        # Setup school, session, class, students, exams
        school = School.objects.create(name="Test Dual School", slug="testdualschool", is_active=True)
        session = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        class_lvl = ClassLevel.objects.create(name="Class 9", numeric_order=9)
        section = Section.objects.create(name="A", class_level=class_lvl)

        st1 = Student.objects.create(first_name="Rahim", last_name="Uddin", admission_number="ST001")
        st2 = Student.objects.create(first_name="Karim", last_name="Uddin", admission_number="ST002")
        StudentEnrollment.objects.create(student=st1, session=session, class_level=class_lvl, section=section, roll_number=1)
        StudentEnrollment.objects.create(student=st2, session=session, class_level=class_lvl, section=section, roll_number=2)

        exam1 = Exam.objects.create(name="Mid Term", session=session, start_date=date(2026, 6, 1), end_date=date(2026, 6, 15))
        exam2 = Exam.objects.create(name="Final Exam", session=session, start_date=date(2026, 11, 1), end_date=date(2026, 11, 15))

        # Admin user
        admin_user = User.objects.create_superuser('dual_admin', 'dual@test.com', 'pass123')
        admin_user.school = school
        admin_user.save()

        # Login admin on tab 't_marksheet'
        self.client.force_login(admin_user)
        session_obj = self.client.session
        session_obj['current_school_slug'] = school.slug
        session_obj['login_role'] = 'school_admin'
        session_obj.save()
        self.client.cookies[f"{settings.SESSION_COOKIE_NAME}_t_marksheet"] = self.client.session.session_key

        # Request student 1 marksheet with ?tab=t_marksheet
        url1 = f"{reverse('dual_report_card', args=[st1.id])}?exam1={exam1.id}&exam2={exam2.id}&tab=t_marksheet"
        res1 = self.client.get(url1)
        self.assertEqual(res1.status_code, 200)

        # Switch to student 2 WITHOUT tab in URL, but with HTTP_REFERER matching url1
        url2 = f"{reverse('dual_report_card', args=[st2.id])}?exam1={exam1.id}&exam2={exam2.id}"
        res2 = self.client.get(url2, HTTP_REFERER=f"http://testserver{url1}")

        # MUST NOT redirect to /login/
        self.assertEqual(res2.status_code, 200)
        self.assertEqual(res2.context['student'].id, st2.id)


class SidebarAndTabsContrastTests(TestCase):
    def test_school_dashboard_top_bar_and_tabs_contrast(self):
        school = School.objects.create(
            name="Sunrise High",
            slug="sunrise",
            motto="Learn & Lead",
            is_active=True,
        )
        User = get_user_model()
        admin = User.objects.create_user(
            username="sunrise_admin",
            password="password123",
            role=User.Role.ADMIN,
            school=school,
        )
        self.client.force_login(admin)
        session = self.client.session
        session['current_school_slug'] = school.slug
        session['login_role'] = 'school_admin'
        session.save()

        res = self.client.get(reverse('school_dashboard', kwargs={'slug': school.slug}))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode('utf-8')

        # Desktop .sidebar.offcanvas-md must keep dark background instead of Bootstrap transparent override
        self.assertIn('background-color: #1e293b !important;', html)
        # Top-left school header and nav link stay bright white on dark sidebar
        self.assertIn('class="sidebar-brand-motto d-block mt-1">Learn &amp; Lead</small>', html)
        self.assertIn(f'href="/s/{school.slug}/dashboard/" class="nav-link fw-semibold text-white"', html)

        # Dashboard tabs do not have !important Bootstrap text-* utilities colliding with .active pill bg
        self.assertIn('class="nav-link fw-semibold px-3 py-2 dashboard-tab-students"', html)
        self.assertIn('class="nav-link fw-semibold px-3 py-2 dashboard-tab-staff"', html)
        self.assertIn('class="nav-link fw-semibold px-3 py-2 dashboard-tab-finance"', html)
        self.assertIn('color: #ffffff !important;', html)


class DatabaseMediaStorageTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="Media Test School", slug="media-test")
        self.setting = SchoolSetting.objects.create(school=self.school, school_name="Media Test School")
        self.admin = User.objects.create_user(
            username='media_admin', password='password123', role=User.Role.ADMIN, school=self.school
        )
        self.session = AcademicSession.objects.create(
            school=self.school,
            name="2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True,
        )
        self.class_level = ClassLevel.objects.create(school=self.school, name="Class 9", numeric_order=9)
        self.section = Section.objects.create(class_level=self.class_level, name="A")
        self.client.force_login(self.admin)

    def _sample_png_bytes(self):
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new('RGB', (120, 160), (30, 120, 210)).save(buf, format='PNG')
        return buf.getvalue()

    def test_student_photo_persists_in_db_and_serves_under_production_debug_false(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings
        from core.models import StoredMediaFile

        img_bytes = self._sample_png_bytes()
        photo = SimpleUploadedFile('portrait.png', img_bytes, content_type='image/png')

        res = self.client.post(reverse('student_admission'), {
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 1,
            'group': 'Humanities',
            'admission_number': 'MED-001',
            'first_name': 'Nabil',
            'last_name': 'Hasan',
            'gender': 'M',
            'parent_name': 'Father',
            'parent_phone': '01700000000',
            'parent_relation': 'Father',
            'address': 'Dhaka',
            'photo': photo,
        })
        self.assertEqual(res.status_code, 302)
        st = Student.objects.get(admission_number='MED-001')
        self.assertTrue(bool(st.photo))

        # Stored in database StoredMediaFile table
        stored = StoredMediaFile.objects.filter(name=st.photo.name).first()
        self.assertIsNotNone(stored)
        self.assertEqual(bytes(stored.content), img_bytes)

        # Served via HTTP /media/... even with DEBUG=False
        with override_settings(DEBUG=False):
            media_res = self.client.get(st.photo.url)
            self.assertEqual(media_res.status_code, 200)
            self.assertEqual(media_res.content, img_bytes)

    def test_id_card_pdf_embeds_student_photo_and_logo_from_db_storage(self):
        from django.core.files.base import ContentFile

        img_bytes = self._sample_png_bytes()
        self.setting.logo.save('school_logo_test.png', ContentFile(img_bytes), save=True)

        st_with_photo = Student.objects.create(
            school=self.school,
            admission_number='IDC-PHOTO-1',
            first_name='Tariq',
            last_name='Zaman',
            gender='M',
            parent_name='Parent',
            parent_phone='01711111111',
            address='Dhaka',
        )
        st_with_photo.photo.save('tariq_id.png', ContentFile(img_bytes), save=True)
        StudentEnrollment.objects.create(
            student=st_with_photo,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1,
        )

        # Single ID card PDF renders with embedded Image stream (not placeholder)
        res_pdf = self.client.get(reverse('student_id_card_pdf', args=[st_with_photo.id]))
        self.assertEqual(res_pdf.status_code, 200)
        self.assertEqual(res_pdf['Content-Type'], 'application/pdf')
        self.assertIn(b'/Subtype /Image', res_pdf.content)
        self.assertNotIn(b'(PHOTO) Tj', res_pdf.content)

        # Bulk ID card HTML preview and PDF also render cleanly
        res_html = self.client.get(reverse('bulk_id_cards_view'), {
            'session': self.session.id,
            'class_level': self.class_level.id,
        })
        self.assertEqual(res_html.status_code, 200)
        self.assertContains(res_html, st_with_photo.photo.url)

        res_bulk_pdf = self.client.get(reverse('bulk_id_cards_pdf'), {
            'session': self.session.id,
            'class_level': self.class_level.id,
        })
        self.assertEqual(res_bulk_pdf.status_code, 200)
        self.assertIn(b'/Subtype /Image', res_bulk_pdf.content)


class PlatformSettingsTests(TestCase):
    def setUp(self):
        self.saas_admin = User.objects.create_superuser(
            username='saas_root', email='root@uskill.com', password='password123'
        )
        self.school = School.objects.create(name="Client School", slug="client-s")
        self.school_admin = User.objects.create_user(
            username='c_admin', password='password123', role=User.Role.ADMIN, school=self.school
        )

    def test_non_superuser_cannot_update_platform_settings(self):
        from core.models import PlatformSetting
        self.client.force_login(self.school_admin)
        res = self.client.post(reverse('platform_update_settings'), {
            'brand_name': 'Hacked Brand',
            'short_name': 'Hack',
            'motto': 'Bad',
            'contact_heading': 'Bad',
            'contact_message': 'Bad',
            'support_email': 'bad@example.com',
            'support_phone': '0000',
            'footer_description': 'Bad',
        })
        self.assertEqual(res.status_code, 302)
        self.assertEqual(PlatformSetting.objects.count(), 0)

    def test_saas_admin_updates_public_landing_contact_details(self):
        from core.models import PlatformSetting

        self.client.force_login(self.saas_admin)
        session = self.client.session
        session['login_role'] = 'website_admin'
        session['current_school_slug'] = 'platform'
        session.save()

        # Platform dashboard displays editor button & summary
        res_dash = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res_dash.status_code, 200)
        self.assertContains(res_dash, "Edit Contact Details")

        # Update public contact details as SaaS admin
        res_post = self.client.post(reverse('platform_update_settings'), {
            'brand_name': 'Dhaka EduCloud',
            'short_name': 'EduCloud',
            'motto': 'Bangla School Cloud Platform',
            'contact_heading': 'Talk to Our Dhaka Onboarding Team',
            'contact_message': 'Call or email us Sunday to Thursday for school onboarding support.',
            'support_email': 'hello@dhakaeducloud.com',
            'support_phone': '+880 1711-000999',
            'footer_description': 'Trusted multi-school management cloud across Bangladesh.',
        }, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertContains(res_post, 'hello@dhakaeducloud.com')

        cfg = PlatformSetting.get_solo()
        self.assertEqual(cfg.support_email, 'hello@dhakaeducloud.com')
        self.assertEqual(cfg.support_phone, '+880 1711-000999')

        # Unauthenticated visitor on root public page sees the updated contact details
        self.client.logout()
        res_pub = self.client.get(reverse('public_home'))
        self.assertEqual(res_pub.status_code, 200)
        self.assertContains(res_pub, 'Talk to Our Dhaka Onboarding Team')
        self.assertContains(res_pub, 'Call or email us Sunday to Thursday for school onboarding support.')
        self.assertContains(res_pub, 'hello@dhakaeducloud.com')
        self.assertContains(res_pub, '+880 1711-000999')
        self.assertContains(res_pub, 'Dhaka EduCloud')
        self.assertNotContains(res_pub, 'support@uskill.com')
        self.assertNotContains(res_pub, '+1 (555) 019-2834')









