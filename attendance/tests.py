from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession
from academics.models import ClassLevel, Section
from students.models import Student, StudentEnrollment
from staff.models import StaffProfile, Department
from attendance.models import StudentAttendance, StaffAttendance

User = get_user_model()

class AttendanceModelTests(TestCase):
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
            admission_number="ADM-ATT-01",
            first_name="Charles",
            last_name="Dickens",
            gender="M",
            date_of_birth=date(2010, 2, 7),
            parent_name="John Dickens",
            parent_phone="555-0123",
            address="Portsmouth"
        )
        self.teacher_user = User.objects.create_user(username='mr_pickwick', password='password', role=User.Role.TEACHER)
        self.dept = Department.objects.create(name="Literature")
        self.staff = StaffProfile.objects.create(
            user=self.teacher_user,
            employee_id="EMP-ATT-01",
            department=self.dept,
            gender="M",
            date_of_joining=date(2024, 1, 1)
        )

    def test_student_attendance_str_and_save(self):
        att = StudentAttendance.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            date=date(2026, 3, 10),
            status='PRESENT'
        )
        self.assertEqual(str(att), f"Charles Dickens - 2026-03-10 (PRESENT)")

    def test_staff_attendance_str_and_save(self):
        att = StaffAttendance.objects.create(
            staff=self.staff,
            date=date(2026, 3, 10),
            status='PRESENT'
        )
        self.assertIn("EMP-ATT-01", str(att))
        self.assertIn("2026-03-10", str(att))


class AttendanceViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_att', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 6", numeric_order=6)
        self.section = Section.objects.create(class_level=self.class_level, name="A")

        self.student = Student.objects.create(
            admission_number="ADM-ATT-02",
            first_name="Emily",
            last_name="Bronte",
            gender="F",
            date_of_birth=date(2012, 7, 30),
            parent_name="Patrick Bronte",
            parent_phone="555-1818",
            address="Haworth"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1
        )

    def test_student_attendance_get_and_post_roll_call(self):
        params = {
            'date': '2026-04-05',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
        }
        # GET with filter params
        res = self.client.get(reverse('student_attendance'), params)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Emily Bronte")

        # POST roll call
        post_url = f"{reverse('student_attendance')}?date=2026-04-05&session={self.session.id}&class_level={self.class_level.id}&section={self.section.id}"
        post_data = {
            f'status_{self.student.id}': 'PRESENT',
            f'note_{self.student.id}': 'On time',
        }
        res_post = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)

        record = StudentAttendance.objects.filter(student=self.student, date=date(2026, 4, 5)).first()
        self.assertIsNotNone(record)
        self.assertEqual(record.status, 'PRESENT')
        self.assertEqual(record.note, 'On time')

    def test_student_attendance_report(self):
        # Create 2 attendance days
        StudentAttendance.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            date=date(2026, 4, 1),
            status='PRESENT'
        )
        StudentAttendance.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            date=date(2026, 4, 2),
            status='ABSENT'
        )

        params = {
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
        }
        res = self.client.get(reverse('student_attendance_report'), params)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Emily Bronte")
        # 1 present out of 2 = 50.0%
        self.assertContains(res, "50.0%")

    def test_export_attendance_csv(self):
        StudentAttendance.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            date=date(2026, 4, 1),
            status='PRESENT'
        )
        params = {
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
        }
        res = self.client.get(reverse('export_attendance_csv'), params)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv')
        content = res.content.decode('utf-8')
        self.assertIn("Emily Bronte", content)
        self.assertIn("100.0%", content)

    def test_attendance_scanner_view(self):
        res = self.client.get(reverse('attendance_scanner'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'attendance/attendance_scanner.html')
        self.assertContains(res, "Attendance Scanner Station")
        self.assertIn('stats', res.context)

    def test_attendance_scan_api_valid_checkin(self):
        import json
        payload = json.dumps({'code': self.student.admission_number, 'status': 'PRESENT'})
        res = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'])
        self.assertFalse(data['already_marked'])
        self.assertEqual(data['student']['name'], "Emily Bronte")
        self.assertEqual(data['record']['status'], 'PRESENT')

        # Check in DB
        from django.utils import timezone
        today = timezone.localdate()
        rec = StudentAttendance.objects.filter(student=self.student, date=today).first()
        self.assertIsNotNone(rec)
        self.assertEqual(rec.status, 'PRESENT')

    def test_attendance_scan_api_duplicate_scan(self):
        import json
        payload = json.dumps({'code': self.student.admission_number, 'status': 'PRESENT'})
        # First scan
        res1 = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res1.status_code, 200)
        # Duplicate scan
        res2 = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res2.status_code, 200)
        data2 = res2.json()
        self.assertTrue(data2['success'])
        self.assertTrue(data2['already_marked'])
        self.assertIn("already marked", data2['message'])

    def test_attendance_scan_api_late_scan(self):
        import json
        payload = json.dumps({'code': self.student.admission_number, 'status': 'LATE'})
        res = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['success'])
        self.assertEqual(data['record']['status'], 'LATE')

    def test_attendance_scan_api_not_found(self):
        import json
        payload = json.dumps({'code': 'INVALID-CODE-999'})
        res = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 404)
        data = res.json()
        self.assertFalse(data['success'])
        self.assertIn("Unrecognized ID", data['error'])

    def test_attendance_scan_api_inactive_student(self):
        import json
        self.student.is_active = False
        self.student.save()
        payload = json.dumps({'code': self.student.admission_number})
        res = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 403)
        data = res.json()
        self.assertFalse(data['success'])
        self.assertIn("Inactive Student", data['error'])

    def test_attendance_scan_api_empty_code(self):
        import json
        payload = json.dumps({'code': ''})
        res = self.client.post(reverse('attendance_scan_api'), data=payload, content_type='application/json')
        self.assertEqual(res.status_code, 400)
        data = res.json()
        self.assertFalse(data['success'])
