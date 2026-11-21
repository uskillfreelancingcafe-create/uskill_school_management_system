from django.test import TestCase, RequestFactory
from django.contrib.auth import get_user_model
from django.contrib.messages.storage.fallback import FallbackStorage
from django.http import HttpResponse
from django.urls import reverse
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
        self.assertEqual(response.url, reverse('dashboard'))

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
