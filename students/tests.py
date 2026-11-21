from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from students.models import Student, StudentEnrollment

User = get_user_model()

class StudentModelTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        self.section = Section.objects.create(class_level=self.class_level, name="A")
        self.student = Student.objects.create(
            admission_number="ADM-2026-001",
            first_name="Arthur",
            last_name="Pendelton",
            gender="M",
            date_of_birth=date(2011, 4, 12),
            blood_group="O+",
            parent_name="Robert Pendelton",
            parent_phone="555-8888",
            address="Camelot Castle"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1
        )

    def test_student_str_and_full_name(self):
        self.assertEqual(self.student.full_name, "Arthur Pendelton")
        self.assertEqual(str(self.student), "Arthur Pendelton (ADM-2026-001)")

    def test_enrollment_str(self):
        self.assertIn("Arthur Pendelton", str(self.enrollment))
        self.assertIn("Grade 10-A", str(self.enrollment))
        self.assertIn("Roll: 1", str(self.enrollment))


class StudentViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_stu', password='password', role=User.Role.ADMIN)
        self.student_user = User.objects.create_user(username='student_u1', password='password', role=User.Role.STUDENT)
        self.client.force_login(self.admin)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 8", numeric_order=8)
        self.section = Section.objects.create(class_level=self.class_level, name="B")

        self.student = Student.objects.create(
            user=self.student_user,
            admission_number="ADM-8001",
            first_name="Leo",
            last_name="Tolstoy",
            gender="M",
            date_of_birth=date(2012, 9, 9),
            parent_name="Count Tolstoy",
            parent_phone="555-1828",
            address="Yasnaya Polyana"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=5
        )

    def test_student_list_and_search(self):
        res = self.client.get(reverse('student_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Leo Tolstoy")
        self.assertContains(res, "ADM-8001")

        # Search query
        res_search = self.client.get(reverse('student_list'), {'q': 'Tolstoy'})
        self.assertEqual(res_search.status_code, 200)
        self.assertContains(res_search, "Leo Tolstoy")

        # Non-matching search
        res_none = self.client.get(reverse('student_list'), {'q': 'NonExistent'})
        self.assertEqual(res_none.status_code, 200)
        self.assertNotContains(res_none, "Leo Tolstoy")

    def test_student_admission_post(self):
        post_data = {
            'admission_number': 'ADM-8002',
            'first_name': 'Victor',
            'last_name': 'Hugo',
            'gender': 'M',
            'date_of_birth': '2012-02-26',
            'blood_group': 'A+',
            'parent_name': 'Joseph Hugo',
            'parent_phone': '555-1802',
            'parent_relation': 'Father',
            'address': 'Place des Vosges, Paris',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 6,
        }
        res = self.client.post(reverse('student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        new_student = Student.objects.filter(admission_number='ADM-8002').first()
        self.assertIsNotNone(new_student)
        self.assertEqual(new_student.first_name, 'Victor')
        self.assertEqual(new_student.enrollments.count(), 1)
        self.assertEqual(new_student.enrollments.first().roll_number, 6)

    def test_student_detail_view(self):
        url = reverse('student_detail', args=[self.student.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Leo Tolstoy")
        self.assertContains(res, "ADM-8001")

    def test_student_portal_view_by_student_user(self):
        self.client.force_login(self.student_user)
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'students/student_portal.html')
        self.assertContains(res, "Leo Tolstoy")
        self.assertNotContains(res, "Administrator Preview Mode")

    def test_student_portal_preview_mode_for_admin(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Administrator Preview Mode")
        self.assertContains(res, "Leo Tolstoy")

    def test_export_students_csv(self):
        res = self.client.get(reverse('export_students_csv'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv')
        self.assertIn('attachment; filename="student_directory.csv"', res['Content-Disposition'])
        content = res.content.decode('utf-8')
        self.assertIn("Admission No,Full Name,Class Level", content)
        self.assertIn("ADM-8001,Leo Tolstoy", content)
