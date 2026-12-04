from django.test import TestCase, RequestFactory, override_settings
from django.core import mail
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.http import HttpResponse
from django.urls import reverse
from django.contrib.auth.tokens import default_token_generator
from django.utils.http import urlsafe_base64_encode
from django.utils.encoding import force_bytes
from core.models import School
from students.models import Student
from accounts.decorators import admin_required, teacher_required, accountant_required, staff_required

User = get_user_model()

class UserModelTests(TestCase):
    def test_create_admin_user(self):
        user = User.objects.create_user(
            username='admin_test',
            password='testpassword123',
            role=User.Role.ADMIN
        )
        self.assertTrue(user.is_school_admin)
        self.assertFalse(user.is_teacher)
        self.assertFalse(user.is_student)
        self.assertEqual(str(user), "admin_test (Admin / Principal)")

    def test_create_teacher_user(self):
        user = User.objects.create_user(
            username='teacher_test',
            password='testpassword123',
            role=User.Role.TEACHER
        )
        self.assertFalse(user.is_school_admin)
        self.assertTrue(user.is_teacher)
        self.assertFalse(user.is_student)

    def test_create_student_user(self):
        user = User.objects.create_user(
            username='student_test',
            password='testpassword123',
            role=User.Role.STUDENT
        )
        self.assertFalse(user.is_school_admin)
        self.assertTrue(user.is_student)

    def test_superuser_is_school_admin(self):
        user = User.objects.create_superuser(
            username='super_test',
            password='testpassword123',
            role=User.Role.TEACHER # Even if role is TEACHER, is_superuser makes them admin
        )
        self.assertTrue(user.is_school_admin)


class RBACDecoratorTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.admin = User.objects.create_user(username='admin_u', password='pw', role=User.Role.ADMIN)
        self.teacher = User.objects.create_user(username='teacher_u', password='pw', role=User.Role.TEACHER)
        self.accountant = User.objects.create_user(username='acct_u', password='pw', role=User.Role.ACCOUNTANT)
        self.student = User.objects.create_user(username='student_u', password='pw', role=User.Role.STUDENT)

    def _setup_request(self, user):
        request = self.factory.get('/dummy/')
        request.user = user
        # Attach message storage for messages.error
        setattr(request, 'session', 'session')
        messages = FallbackStorage(request)
        setattr(request, '_messages', messages)
        return request

    def test_admin_required_allows_admin(self):
        @admin_required
        def dummy_view(request):
            return HttpResponse("Access Granted")

        req = self._setup_request(self.admin)
        response = dummy_view(req)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content.decode(), "Access Granted")

    def test_admin_required_blocks_teacher_and_redirects(self):
        @admin_required
        def dummy_view(request):
            return HttpResponse("Access Granted")

        req = self._setup_request(self.teacher)
        response = dummy_view(req)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('teacher_portal'))

    def test_admin_required_redirects_student_to_portal(self):
        @admin_required
        def dummy_view(request):
            return HttpResponse("Access Granted")

        req = self._setup_request(self.student)
        response = dummy_view(req)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse('student_portal'))

    def test_teacher_required_allows_teacher_and_admin(self):
        @teacher_required
        def dummy_view(request):
            return HttpResponse("Access Granted")

        req_teacher = self._setup_request(self.teacher)
        req_admin = self._setup_request(self.admin)
        req_accountant = self._setup_request(self.accountant)

        self.assertEqual(dummy_view(req_teacher).status_code, 200)
        self.assertEqual(dummy_view(req_admin).status_code, 200)
        self.assertEqual(dummy_view(req_accountant).status_code, 302)

    def test_accountant_required_allows_accountant_and_admin(self):
        @accountant_required
        def dummy_view(request):
            return HttpResponse("Access Granted")

        req_acct = self._setup_request(self.accountant)
        req_admin = self._setup_request(self.admin)
        req_teacher = self._setup_request(self.teacher)

        self.assertEqual(dummy_view(req_acct).status_code, 200)
        self.assertEqual(dummy_view(req_admin).status_code, 200)
        self.assertEqual(dummy_view(req_teacher).status_code, 302)
        self.assertEqual(dummy_view(req_teacher).url, reverse('teacher_portal'))


class ModernUserManagementTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='admin_boss', password='password123', role=User.Role.ADMIN)
        self.teacher = User.objects.create_user(username='teacher_bob', password='password123', role=User.Role.TEACHER)
        self.student = User.objects.create_user(username='student_alice', password='password123', role=User.Role.STUDENT)

    def test_user_list_view_admin_access(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('user_list'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/user_list.html')
        self.assertContains(res, "User & Role Management")
        self.assertContains(res, "admin_boss")
        self.assertContains(res, "teacher_bob")
        self.assertContains(res, "student_alice")

    def test_user_list_view_search_and_role_filter(self):
        self.client.force_login(self.admin)
        # Search for teacher
        res_search = self.client.get(reverse('user_list') + '?q=bob')
        self.assertContains(res_search, "teacher_bob")
        self.assertNotContains(res_search, "student_alice")

        # Filter by role
        res_role = self.client.get(reverse('user_list') + '?role=STUDENT')
        self.assertContains(res_role, "student_alice")
        self.assertNotContains(res_role, "teacher_bob")

    def test_user_list_blocked_for_non_admin(self):
        self.client.force_login(self.teacher)
        res = self.client.get(reverse('user_list'))
        self.assertEqual(res.status_code, 302)

    def test_user_create_post(self):
        self.client.force_login(self.admin)
        post_data = {
            'username': 'new_teacher_habib',
            'password': 'teacherPassword123',
            'first_name': 'Habib',
            'last_name': 'Khan',
            'email': 'habib@school.edu.bd',
            'phone_number': '01711223344',
            'role': User.Role.TEACHER,
            'is_active': 'on'
        }
        res = self.client.post(reverse('user_create'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        created_user = User.objects.filter(username='new_teacher_habib').first()
        self.assertIsNotNone(created_user)
        self.assertEqual(created_user.role, User.Role.TEACHER)
        self.assertTrue(created_user.check_password('teacherPassword123'))
        self.assertTrue(created_user.is_active)

    def test_user_edit_post(self):
        self.client.force_login(self.admin)
        post_data = {
            'username': 'teacher_bob_updated',
            'first_name': 'Robert',
            'last_name': 'Smith',
            'email': 'robert@school.edu.bd',
            'phone_number': '01999888777',
            'role': User.Role.TEACHER,
            'is_active': 'on'
        }
        res = self.client.post(reverse('user_edit', args=[self.teacher.id]), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.username, 'teacher_bob_updated')
        self.assertEqual(self.teacher.first_name, 'Robert')

    def test_user_change_password_post(self):
        self.client.force_login(self.admin)
        post_data = {
            'password': 'brandNewSecretPassword!'
        }
        res = self.client.post(reverse('user_change_password', args=[self.student.id]), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.student.refresh_from_db()
        self.assertTrue(self.student.check_password('brandNewSecretPassword!'))

    def test_user_toggle_status(self):
        self.client.force_login(self.admin)
        self.assertTrue(self.teacher.is_active)
        res = self.client.get(reverse('user_toggle_status', args=[self.teacher.id]), follow=True)
        self.assertEqual(res.status_code, 200)
        self.teacher.refresh_from_db()
        self.assertFalse(self.teacher.is_active)

        # Self-deactivation prevented
        res_self = self.client.get(reverse('user_toggle_status', args=[self.admin.id]), follow=True)
        self.assertEqual(res_self.status_code, 200)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_user_create_with_auto_generated_password(self):
        self.client.force_login(self.admin)
        post_data = {
            'username': 'random_pwd_teacher',
            'password': '',  # Blank: should auto-generate
            'first_name': 'Random',
            'last_name': 'Teacher',
            'email': 'rand_t@school.edu.bd',
            'role': User.Role.TEACHER,
            'is_active': 'on'
        }
        res = self.client.post(reverse('user_create'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        u = User.objects.get(username='random_pwd_teacher')
        self.assertIsNotNone(u.initial_password)
        self.assertEqual(len(u.initial_password), 8)
        self.assertTrue(u.check_password(u.initial_password))
        self.assertTrue(u.must_change_password)

    def test_user_reset_password_view(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('user_reset_password', args=[self.teacher.id]), follow=True)
        self.assertEqual(res.status_code, 200)
        self.teacher.refresh_from_db()
        self.assertIsNotNone(self.teacher.initial_password)
        self.assertTrue(self.teacher.check_password(self.teacher.initial_password))
        self.assertTrue(self.teacher.must_change_password)

    def test_change_my_password_clears_initial_password(self):
        self.teacher.initial_password = 'tempPassword1'
        self.teacher.must_change_password = True
        self.teacher.set_password('tempPassword1')
        self.teacher.save()

        self.client.force_login(self.teacher)
        post_data = {
            'old_password': 'tempPassword1',
            'new_password1': 'NewCustomSecret123!',
            'new_password2': 'NewCustomSecret123!'
        }
        res = self.client.post(reverse('change_my_password'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.teacher.refresh_from_db()
        self.assertTrue(self.teacher.check_password('NewCustomSecret123!'))
        self.assertIsNone(self.teacher.initial_password)
        self.assertFalse(self.teacher.must_change_password)

    def test_login_page_renders_role_options(self):
        res = self.client.get(reverse('login'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "School Admin")
        self.assertContains(res, "Student / Parent")
        self.assertContains(res, "Website Admin")
        self.assertContains(res, "See as Public")

    def test_login_with_valid_credentials(self):
        post_data = {
            'username': self.admin.username,
            'password': 'password123'
        }
        res = self.client.post(reverse('login'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.context['user'].is_authenticated)
        self.assertEqual(res.context['user'].username, self.admin.username)

    def test_login_with_invalid_credentials_fails(self):
        post_data = {
            'username': self.admin.username,
            'password': 'wrongpassword'
        }
        res = self.client.post(reverse('login'), post_data)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(res.context['form'], None, "Please enter a correct username and password. Note that both fields may be case-sensitive.")

    def test_public_website_accessible_without_login(self):
        res = self.client.get(reverse('public_home'))
        self.assertEqual(res.status_code, 200)


class RoleBasedAuthenticationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(username='school_admin_user', password='password123', role=User.Role.ADMIN)
        self.teacher = User.objects.create_user(username='teacher_user', password='password123', role=User.Role.TEACHER)
        self.student = User.objects.create_user(username='student_user', password='password123', role=User.Role.STUDENT)
        self.parent = User.objects.create_user(username='parent_user', password='password123', role=User.Role.PARENT)
        self.superuser = User.objects.create_superuser(username='master_super', password='password123')

    def test_student_cannot_login_as_school_admin(self):
        res = self.client.post(reverse('login'), {
            'username': self.student.username,
            'password': 'password123',
            'role': 'school_admin'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(res.context['form'], None, "Access Denied: A Student or Parent account cannot sign in as a School Administrator. Please select the 'Student / Parent' portal to sign in.")

    def test_parent_cannot_login_as_school_admin(self):
        res = self.client.post(reverse('login'), {
            'username': self.parent.username,
            'password': 'password123',
            'role': 'school_admin'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(res.context['form'], None, "Access Denied: A Student or Parent account cannot sign in as a School Administrator. Please select the 'Student / Parent' portal to sign in.")

    def test_school_admin_cannot_login_as_student(self):
        res = self.client.post(reverse('login'), {
            'username': self.admin.username,
            'password': 'password123',
            'role': 'student'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(res.context['form'], None, "Access Denied: School staff and administrator accounts cannot sign in through the Student / Parent portal. Please select the 'School Admin' portal to sign in.")

    def test_teacher_cannot_login_as_student(self):
        res = self.client.post(reverse('login'), {
            'username': self.teacher.username,
            'password': 'password123',
            'role': 'student'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(res.context['form'], None, "Access Denied: School staff and administrator accounts cannot sign in through the Student / Parent portal. Please select the 'School Admin' portal to sign in.")

    def test_teacher_cannot_login_as_school_admin(self):
        res = self.client.post(reverse('login'), {
            'username': self.teacher.username,
            'password': 'password123',
            'role': 'school_admin'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(
            res.context['form'],
            None,
            "Access Denied: Only the Principal / Head Teacher can access the School Admin portal. Teachers must sign in via the Teacher / Faculty portal."
        )

    def test_teacher_login_via_teacher_portal_succeeds(self):
        res = self.client.post(reverse('login'), {
            'username': self.teacher.username,
            'password': 'password123',
            'role': 'teacher'
        })
        self.assertEqual(res.status_code, 302)
        self.assertRedirects(res, reverse('teacher_portal'))

    def test_teacher_blocked_from_school_settings(self):
        self.client.force_login(self.teacher)
        res = self.client.get(reverse('school_settings'))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, reverse('teacher_portal'))

    def test_teacher_blocked_from_staff_management(self):
        self.client.force_login(self.teacher)
        res = self.client.get(reverse('staff_list'))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, reverse('teacher_portal'))

    def test_teacher_blocked_from_finance(self):
        self.client.force_login(self.teacher)
        res = self.client.get(reverse('invoice_list'))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, reverse('teacher_portal'))

    def test_regular_admin_cannot_login_as_website_admin(self):
        res = self.client.post(reverse('login'), {
            'username': self.admin.username,
            'password': 'password123',
            'role': 'website_admin'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertFormError(res.context['form'], None, "Access Denied: Only Platform Website Administrators (SuperAdmins) can access the Website Admin portal.")

    def test_website_admin_logging_in_as_school_admin_cannot_access_platform_features(self):
        # Website Admin logs in under 'school_admin' role
        res = self.client.post(reverse('login'), {
            'username': self.superuser.username,
            'password': 'password123',
            'role': 'school_admin'
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.context['user'].is_authenticated)
        self.assertEqual(self.client.session.get('login_role'), 'school_admin')

        # Navbar should NOT show Platform Master or Manage Schools
        self.assertNotContains(res, "Platform Master")
        self.assertNotContains(res, "Manage Schools")

        # Directly navigating to /platform/ should be blocked
        res_platform = self.client.get(reverse('platform_dashboard'))
        self.assertRedirects(res_platform, reverse('dashboard'))

        # Directly navigating to /schools/ directory should be blocked
        res_explore = self.client.get(reverse('school_explore'))
        self.assertRedirects(res_explore, reverse('dashboard'))

    def test_website_admin_logging_in_as_website_admin_has_platform_access(self):
        # Website Admin logs in under 'website_admin' role
        res = self.client.post(reverse('login'), {
            'username': self.superuser.username,
            'password': 'password123',
            'role': 'website_admin'
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.context['user'].is_authenticated)
        self.assertEqual(self.client.session.get('login_role'), 'website_admin')
        self.assertTemplateUsed(res, 'core/platform_dashboard.html')

        # Navigating to platform dashboard works
        res_platform = self.client.get(reverse('platform_dashboard'))
        self.assertEqual(res_platform.status_code, 200)
        self.assertContains(res_platform, "uSkill Platform Dashboard")

    def test_student_logging_in_as_student_redirects_to_student_portal(self):
        res = self.client.post(reverse('login'), {
            'username': self.student.username,
            'password': 'password123',
            'role': 'student'
        }, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.context['user'].is_authenticated)
        self.assertEqual(self.client.session.get('login_role'), 'student')
        template_names = [t.name for t in res.templates]
        self.assertTrue('students/student_portal.html' in template_names or 'students/no_profile.html' in template_names)

    def test_multi_school_login_and_switching(self):
        # Create schools
        school_a = School.objects.create(name="School Alpha High", slug="alpha_high")
        self.admin.school = school_a
        self.admin.save()

        school_b = School.objects.create(name="School Beta High", slug="beta_high")
        admin_b = User.objects.create_user(
            username="admin_beta_high",
            password="password123",
            role=User.Role.ADMIN,
            school=school_b
        )

        # 1. Login as School A admin
        res_a = self.client.post(reverse('login'), {
            'username': self.admin.username,
            'password': 'password123',
            'role': 'school_admin'
        }, follow=True)
        self.assertEqual(res_a.status_code, 200)
        # School Admin must NEVER see a School Switcher dropdown!
        self.assertNotContains(res_a, "Managed Schools")
        self.assertNotContains(res_a, "Website Admin School Switcher")

        # 2. School Admin cannot switch schools
        res_switch = self.client.get(reverse('switch_active_school', kwargs={'slug': school_b.slug}), follow=True)
        self.assertEqual(res_switch.status_code, 200)
        self.assertContains(res_switch, "Permission denied")

    def test_website_admin_multi_school_management(self):
        school_a = School.objects.create(name="School Alpha", slug="alpha")
        school_b = School.objects.create(name="School Beta", slug="beta")

        # 1. Login as Website Admin
        res_super = self.client.post(reverse('login'), {
            'username': self.superuser.username,
            'password': 'password123',
            'role': 'website_admin'
        }, follow=True)
        self.assertEqual(res_super.status_code, 200)
        self.assertIn('platform', self.client.session.get('active_school_logins', {}))

        # 2. Login as School Admin for School A
        res_admin_a = self.client.get(reverse('platform_login_as_school_admin', kwargs={'school_id': school_a.id}), follow=True)
        self.assertEqual(res_admin_a.status_code, 200)
        self.assertIn(school_a.slug, self.client.session.get('active_school_logins', {}))
        self.assertIn('platform', self.client.session.get('active_school_logins', {}))

        # 3. Login as School Admin for School B
        res_admin_b = self.client.get(reverse('platform_login_as_school_admin', kwargs={'school_id': school_b.id}), follow=True)
        self.assertEqual(res_admin_b.status_code, 200)
        active_logins = self.client.session.get('active_school_logins', {})
        self.assertIn(school_a.slug, active_logins)
        self.assertIn(school_b.slug, active_logins)
        self.assertIn('platform', active_logins)

        # 4. Both school dashboards and platform dashboard work simultaneously
        self.assertEqual(self.client.get(reverse('school_dashboard', kwargs={'slug': school_a.slug})).status_code, 200)
        self.assertEqual(self.client.get(reverse('school_dashboard', kwargs={'slug': school_b.slug})).status_code, 200)

        # 5. Switch back to Website Admin platform master
        res_master = self.client.get(reverse('switch_active_school', kwargs={'slug': 'platform'}), follow=True)
        self.assertEqual(res_master.status_code, 200)
        self.assertEqual(self.client.session.get('login_role'), 'website_admin')

    def test_pending_school_admin_cannot_login_and_sees_pending_message(self):
        school_pending = School.objects.create(
            name="Pending Academy",
            slug="pending-acad",
            status=School.Status.PENDING,
            is_active=False
        )
        pending_admin = User.objects.create_user(
            username="pending_admin_u",
            password="password123",
            role=User.Role.ADMIN,
            school=school_pending,
            is_active=False
        )
        res = self.client.post(reverse('login'), {
            'username': pending_admin.username,
            'password': 'password123',
            'role': 'school_admin'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertContains(res, "Access Pending: Your school registration for &#x27;Pending Academy&#x27; is currently pending review &amp; approval")

    def test_rejected_school_admin_cannot_login_and_sees_rejected_message(self):
        school_rejected = School.objects.create(
            name="Rejected Academy",
            slug="rejected-acad",
            status=School.Status.REJECTED,
            rejection_reason="Unverified EIIN credentials.",
            is_active=False
        )
        rejected_admin = User.objects.create_user(
            username="rejected_admin_u",
            password="password123",
            role=User.Role.ADMIN,
            school=school_rejected,
            is_active=False
        )
        res = self.client.post(reverse('login'), {
            'username': rejected_admin.username,
            'password': 'password123',
            'role': 'school_admin'
        })
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['user'].is_authenticated)
        self.assertContains(res, "Access Declined: The registration for &#x27;Rejected Academy&#x27; was not approved")
        self.assertContains(res, "Unverified EIIN credentials.")

    def test_approved_school_admin_can_login_and_manage_passwords(self):
        # 1. Approved school
        school_ok = School.objects.create(
            name="Emerald Heights",
            slug="emerald",
            status=School.Status.APPROVED,
            is_active=True
        )
        emerald_admin = User.objects.create_user(
            username="emerald_principal",
            password="password123",
            role=User.Role.ADMIN,
            school=school_ok,
            is_active=True
        )
        # Teacher in same school
        emerald_teacher = User.objects.create_user(
            username="emerald_teacher_1",
            password="old_password_1",
            role=User.Role.TEACHER,
            school=school_ok,
            is_active=True
        )

        # 2. Login as School Admin
        login_res = self.client.post(reverse('login'), {
            'username': emerald_admin.username,
            'password': 'password123',
            'role': 'school_admin'
        }, follow=True)
        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.context['user'].is_authenticated)

        # 3. School admin resets teacher's password
        reset_res = self.client.post(reverse('user_change_password', args=[emerald_teacher.id]), {
            'password': 'NewTeacherPassword2026!'
        }, follow=True)
        self.assertEqual(reset_res.status_code, 200)
        emerald_teacher.refresh_from_db()
        self.assertTrue(emerald_teacher.check_password('NewTeacherPassword2026!'))


class PasswordResetTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name="St. Mary School", slug="st-mary", is_active=True)
        self.other_school = School.objects.create(name="Northwood High", slug="northwood", is_active=True)
        self.admin = User.objects.create_user(
            username="st_mary_principal",
            email="principal@stmary.edu",
            password="oldPassword123!",
            role=User.Role.ADMIN,
            school=self.school
        )
        self.teacher = User.objects.create_user(
            username="st_mary_teacher",
            email="teacher@stmary.edu",
            password="teacherPassword123!",
            role=User.Role.TEACHER,
            school=self.school
        )
        self.student_user = User.objects.create_user(
            username="st_mary_student",
            email="",
            password="studentPassword123!",
            role=User.Role.STUDENT,
            school=self.school
        )
        self.student_profile = Student.objects.create(
            school=self.school,
            user=self.student_user,
            admission_number="ADM-2026-0001",
            first_name="Ayaan",
            last_name="Rahman",
            gender="M",
            parent_name="Tariq Rahman",
            parent_phone="01700000001",
            parent_email="guardian@stmary.edu",
            address="Dhaka",
        )
        self.student_no_email = User.objects.create_user(
            username="no_email_student",
            email="",
            password="studentPassword123!",
            role=User.Role.STUDENT,
            school=self.school
        )
        self.other_admin = User.objects.create_user(
            username="northwood_principal",
            email="principal@northwood.edu",
            password="otherPassword123!",
            role=User.Role.ADMIN,
            school=self.other_school
        )

    def test_password_reset_request_view_get(self):
        res = self.client.get(reverse('password_reset_request'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_request.html')
        self.assertContains(res, "Reset Account Password")

    def test_school_scoped_password_reset_request_get(self):
        res = self.client.get(reverse('school_password_reset_request', kwargs={'slug': 'st-mary'}))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_request.html')
        self.assertContains(res, "St. Mary School")

    def test_password_reset_request_post_with_admin_username(self):
        res = self.client.post(reverse('password_reset_request'), {
            'identifier': 'st_mary_principal'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_sent.html')
        self.assertContains(res, "Check Your Email")
        self.assertContains(res, "p*******l@stmary.edu")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['principal@stmary.edu'])

    def test_password_reset_request_post_with_admin_email(self):
        res = self.client.post(reverse('password_reset_request'), {
            'identifier': 'principal@stmary.edu'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_sent.html')
        self.assertContains(res, "Check Your Email")
        self.assertEqual(len(mail.outbox), 1)

    def test_password_reset_request_post_teacher(self):
        res = self.client.post(reverse('password_reset_request'), {
            'identifier': 'st_mary_teacher'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_sent.html')
        self.assertContains(res, "t*****r@stmary.edu")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['teacher@stmary.edu'])

    def test_password_reset_request_post_student_falls_back_to_parent_email(self):
        res = self.client.post(reverse('password_reset_request'), {
            'identifier': 'ADM-2026-0001'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_sent.html')
        self.assertContains(res, "Check Your Email")
        self.assertContains(res, "g******n@stmary.edu")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['guardian@stmary.edu'])

    @override_settings(DEBUG=False)
    def test_password_reset_request_post_without_email_on_file(self):
        res = self.client.post(reverse('password_reset_request'), {
            'identifier': 'no_email_student'
        })
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_sent.html')
        self.assertContains(res, "No Email Address Registered")
        self.assertEqual(len(mail.outbox), 0)

    def test_school_scoped_password_reset_filters_other_school(self):
        res = self.client.post(
            reverse('school_password_reset_request', kwargs={'slug': 'st-mary'}),
            {'identifier': 'northwood_principal'},
        )
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_sent.html')
        self.assertEqual(len(mail.outbox), 0)

    def test_password_reset_confirm_successful_password_update(self):
        token = default_token_generator.make_token(self.admin)
        uidb64 = urlsafe_base64_encode(force_bytes(self.admin.pk))

        # GET confirm page
        get_res = self.client.get(reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': token}))
        self.assertEqual(get_res.status_code, 200)
        self.assertTemplateUsed(get_res, 'accounts/password_reset_confirm.html')
        self.assertContains(get_res, "st_mary_principal")

        # POST new password
        post_res = self.client.post(reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': token}), {
            'password1': 'BrandNewPassword2026!',
            'password2': 'BrandNewPassword2026!'
        }, follow=True)
        self.assertEqual(post_res.status_code, 200)

        # Verify password updated in DB
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password('BrandNewPassword2026!'))
        self.assertFalse(self.admin.check_password('oldPassword123!'))

        # Verify school admin can immediately log in with new password
        login_res = self.client.post(reverse('login'), {
            'username': 'st_mary_principal',
            'password': 'BrandNewPassword2026!',
            'role': 'school_admin'
        }, follow=True)
        self.assertEqual(login_res.status_code, 200)
        self.assertTrue(login_res.context['user'].is_authenticated)

    def test_password_reset_confirm_invalid_token(self):
        uidb64 = urlsafe_base64_encode(force_bytes(self.admin.pk))
        res = self.client.get(reverse('password_reset_confirm', kwargs={'uidb64': uidb64, 'token': 'invalid-token-123'}))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'accounts/password_reset_invalid.html')
        self.assertContains(res, "Reset Link Expired or Invalid")






