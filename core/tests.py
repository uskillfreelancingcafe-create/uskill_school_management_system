from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import SchoolSetting, AcademicSession, AcademicTerm
from core.context_processors import school_context
from students.models import Student
from staff.models import StaffProfile

User = get_user_model()

class CoreModelsAndContextTests(TestCase):
    def test_school_context_fallback_when_empty(self):
        # Empty DB
        context = school_context(None)
        self.assertIn('school', context)
        self.assertEqual(context['school'].school_name, "EduManage International School")
        self.assertIsNone(context['active_session'])

    def test_school_context_with_database_entry(self):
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


