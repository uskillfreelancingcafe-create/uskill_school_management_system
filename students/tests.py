import json
from datetime import date
from django.test import TestCase, Client
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession, Notice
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
        Notice.objects.create(
            title="School Foundation Day Gala",
            category=Notice.Category.EVENT,
            content="All students are cordially invited to participate.",
            is_active=True
        )
        self.client.force_login(self.student_user)
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'students/student_portal.html')
        self.assertContains(res, "Leo Tolstoy")
        self.assertNotContains(res, "Administrator Preview Mode")
        self.assertIn('notices', res.context)
        self.assertContains(res, "School Foundation Day Gala")
        # Verify sidebar nav tab links and JS synchronization support
        self.assertContains(res, 'data-tab-target="#tabResults"')
        self.assertContains(res, 'data-tab-target="#tabAttendance"')
        self.assertContains(res, 'data-tab-target="#tabFees"')
        self.assertContains(res, 'data-tab-target="#tabRoutine"')
        self.assertContains(res, 'data-tab-target="#tabProfile"')
        self.assertContains(res, 'data-tab-target="#tabNotices"')
        self.assertContains(res, 'activateTabByTarget')

    def test_student_portal_preview_mode_for_admin(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Administrator Preview Mode")
        self.assertContains(res, "Leo Tolstoy")
        # Verify sidebar student portal preview navigation for staff
        self.assertContains(res, "Student Portal (Preview)")
        self.assertContains(res, "Exit Student Preview")
        self.assertContains(res, f"?student_id={self.student.id}#tabAttendance")

    def test_export_students_csv(self):
        res = self.client.get(reverse('export_students_csv'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv')
        self.assertIn('attachment; filename="student_directory.csv"', res['Content-Disposition'])
        content = res.content.decode('utf-8')
        self.assertIn("roll_number,admission_number,first_name,last_name,class_level,section", content)
        self.assertIn("ADM-8001,Leo,Tolstoy", content)

    def test_student_id_card_pdf_by_admin(self):
        self.client.force_login(self.admin)
        url = reverse('student_id_card_pdf', args=[self.student.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertIn('student_id_ADM-8001.pdf', res['Content-Disposition'])
        self.assertTrue(res.content.startswith(b'%PDF'))

    def test_student_id_card_pdf_by_student_owner(self):
        self.client.force_login(self.student_user)
        url = reverse('student_id_card_pdf', args=[self.student.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertTrue(res.content.startswith(b'%PDF'))

    def test_student_id_card_pdf_unauthorized_student(self):
        other_user = User.objects.create_user(username='other_stu', password='password', role=User.Role.STUDENT)
        other_student = Student.objects.create(
            user=other_user,
            admission_number="ADM-8099",
            first_name="Other",
            last_name="Student",
            gender="M",
            date_of_birth=date(2012, 1, 1),
            parent_name="Parent",
            parent_phone="555-0000",
            address="Other St"
        )
        StudentEnrollment.objects.create(
            student=other_student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=99
        )
        self.client.force_login(other_user)
        url = reverse('student_id_card_pdf', args=[self.student.id])
        res = self.client.get(url, follow=True)
        self.assertRedirects(res, reverse('student_portal'))
        self.assertContains(res, "You do not have permission")

    def test_bulk_id_cards_view(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('bulk_id_cards_view'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'students/bulk_id_cards.html')
        self.assertContains(res, "Official Student ID Cards")
        self.assertContains(res, "Leo Tolstoy")
        self.assertContains(res, "ADM-8001")

    def test_bulk_id_cards_pdf(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('bulk_id_cards_pdf'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertTrue(res.content.startswith(b'%PDF'))

    def test_bulk_id_cards_pdf_empty_redirect(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('bulk_id_cards_pdf') + '?class_level=9999', follow=True)
        self.assertRedirects(res, reverse('bulk_id_cards_view'))
        self.assertContains(res, "No students found")

    def test_qr_code_svg_generation(self):
        from students.id_card_generator import get_student_qr_svg
        svg = get_student_qr_svg(self.student.admission_number, size=64)
        self.assertTrue(svg.startswith('<svg'))
        self.assertTrue(svg.endswith('</svg>\n') or svg.endswith('</svg>'))

    def test_student_portal_attendance_qr_modal(self):
        self.client.force_login(self.student_user)
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Digital Attendance Badge")
        self.assertContains(res, 'id="qrModal"')
        self.assertIn('qr_svg', res.context)

    def test_student_detail_attendance_qr(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('student_detail', args=[self.student.id]))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Attendance QR Code")
        self.assertIn('qr_svg', res.context)

    def test_student_list_session_filter(self):
        # Create second session and enroll student in higher grade
        session2 = AcademicSession.objects.create(
            name="2027-2028",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            is_current=False
        )
        grade9 = ClassLevel.objects.create(name="Grade 9", numeric_order=9)
        sec_a = Section.objects.create(class_level=grade9, name="A")
        StudentEnrollment.objects.create(
            student=self.student,
            session=session2,
            class_level=grade9,
            section=sec_a,
            roll_number=1
        )

        # Default query shows current session (Grade 8)
        res_def = self.client.get(reverse('student_list'))
        self.assertEqual(res_def.status_code, 200)
        self.assertContains(res_def, "Grade 8")

        # Explicit filter by session 2 shows Grade 9
        res_s2 = self.client.get(reverse('student_list'), {'session': session2.id})
        self.assertEqual(res_s2.status_code, 200)
        self.assertContains(res_s2, "Grade 9")
        self.assertContains(res_s2, "2027-2028")

    def test_download_admission_template_csv(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('download_admission_template_csv'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv; charset=utf-8')
        self.assertIn('student_admission_template.csv', res['Content-Disposition'])
        content = res.content.decode('utf-8')
        self.assertIn("roll_number,admission_number,first_name,last_name", content)
        self.assertIn("Rahim,Chowdhury", content)

    def test_bulk_student_admission_get(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('bulk_student_admission'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'students/bulk_admission.html')
        self.assertContains(res, "Multiple Students Admission")
        self.assertContains(res, "Fast Interactive Grid Entry")
        # Ensure multi-tab session submit handler uses getAttribute('action') so <input name="action"> does not shadow form.action
        self.assertContains(res, "form.getAttribute('action')")
        self.assertNotContains(res, "new URL(form.action")

    def test_bulk_student_admission_grid_success(self):
        self.client.force_login(self.admin)
        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': ['10', '11'],
            'admission_number': ['ADM-BULK-01', 'ADM-BULK-02'],
            'first_name': ['Hasan', 'Fatima'],
            'last_name': ['Mahmud', 'Zahra'],
            'gender': ['M', 'F'],
            'date_of_birth': ['2012-05-10', '2012-08-15'],
            'blood_group': ['B+', 'O+'],
            'religion': ['Islam', 'Islam'],
            'parent_name': ['Kamal Mahmud', 'Tariq Zahra'],
            'parent_phone': ['01711000001', '01711000002'],
            'parent_email': ['kamal@example.com', 'tariq@example.com'],
            'parent_relation': ['Father', 'Father'],
            'address': ['Mirpur, Dhaka', 'Gulshan, Dhaka'],
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Successfully admitted and enrolled 2 students")

        s1 = Student.objects.filter(admission_number='ADM-BULK-01').first()
        self.assertIsNotNone(s1)
        self.assertEqual(s1.first_name, 'Hasan')
        self.assertEqual(s1.blood_group, 'B+')
        self.assertEqual(s1.enrollments.first().roll_number, 10)

        s2 = Student.objects.filter(admission_number='ADM-BULK-02').first()
        self.assertIsNotNone(s2)
        self.assertEqual(s2.first_name, 'Fatima')
        self.assertEqual(s2.gender, 'F')
        self.assertEqual(s2.enrollments.first().roll_number, 11)

    def test_bulk_student_admission_grid_duplicate_roll_error(self):
        self.client.force_login(self.admin)
        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            # Roll 5 already belongs to self.student
            'roll_number': ['5'],
            'admission_number': ['ADM-BULK-FAIL'],
            'first_name': ['Duplicate'],
            'last_name': ['Roll'],
            'gender': ['M'],
            'date_of_birth': ['2012-01-01'],
            'blood_group': ['A+'],
            'religion': ['Islam'],
            'parent_name': ['Parent'],
            'parent_phone': ['01700000000'],
            'parent_email': [''],
            'parent_relation': ['Father'],
            'address': ['Dhaka'],
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "already taken in Grade 8 - Section B")
        self.assertFalse(Student.objects.filter(admission_number='ADM-BULK-FAIL').exists())

    def test_bulk_student_admission_csv_success(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.admin)

        csv_content = (
            "roll_number,admission_number,first_name,last_name,gender,date_of_birth,blood_group,religion,parent_name,parent_phone,parent_email,parent_relation,address\n"
            "20,ADM-CSV-01,Kabir,Khan,Male,2012-04-01,AB+,Islam,Nader Khan,01811111111,nader@example.com,Father,Uttara Dhaka\n"
            "21,ADM-CSV-02,Sadia,Afrin,Female,2012-06-12,A+,Islam,Rezaul Karim,01822222222,rezaul@example.com,Father,Banani Dhaka\n"
        )
        csv_file = SimpleUploadedFile("students.csv", csv_content.encode('utf-8'), content_type="text/csv")

        post_data = {
            'action': 'csv_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'csv_file': csv_file,
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Successfully admitted and enrolled 2 students via CSV upload")

        self.assertTrue(Student.objects.filter(admission_number='ADM-CSV-01').exists())
        self.assertTrue(Student.objects.filter(admission_number='ADM-CSV-02').exists())
        s = Student.objects.get(admission_number='ADM-CSV-01')
        self.assertEqual(s.enrollments.first().roll_number, 20)

    def test_generate_next_admission_number_utility(self):
        from students.utils import generate_next_admission_number
        # Base check for Grade 8
        adm1 = generate_next_admission_number(class_level=self.class_level, session=self.session)
        self.assertEqual(adm1, "20268001")

        # Create student with 20268001
        Student.objects.create(
            admission_number=adm1,
            first_name="First",
            last_name="Student",
            gender="M",
            date_of_birth=date(2012, 1, 1),
            parent_name="Parent",
            parent_phone="01711111111",
            address="Address"
        )
        adm2 = generate_next_admission_number(class_level=self.class_level, session=self.session)
        self.assertEqual(adm2, "20268002")

        # With in-batch tracking
        adm3 = generate_next_admission_number(class_level=self.class_level, session=self.session, existing_in_batch=[adm2])
        self.assertEqual(adm3, "20268003")

    def test_api_next_admission_number(self):
        self.client.force_login(self.admin)
        url = reverse('api_next_admission_number') + f"?session={self.session.id}&class_level={self.class_level.id}"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn("admission_number", data)
        self.assertEqual(data['admission_number'], "20268001")
        self.assertEqual(data['prefix'], "20268")
        self.assertEqual(data['next_seq'], 1)

        # When a student with 20268001 exists, next_seq should be 2
        Student.objects.create(
            admission_number="20268001",
            first_name="Test",
            last_name="Student",
            gender="M",
            parent_name="Parent",
            parent_phone="01700000000",
            parent_relation="Father",
            address="Dhaka"
        )
        res2 = self.client.get(url)
        data2 = res2.json()
        self.assertEqual(data2['admission_number'], "20268002")
        self.assertEqual(data2['next_seq'], 2)

    def test_student_admission_auto_generates_admission_number(self):
        self.client.force_login(self.admin)
        post_data = {
            'admission_number': '',  # Left blank to trigger auto-generation
            'first_name': 'Charles',
            'last_name': 'Dickens',
            'gender': 'M',
            'date_of_birth': '2012-02-07',
            'blood_group': 'O+',
            'parent_name': 'John Dickens',
            'parent_phone': '555-1812',
            'parent_relation': 'Father',
            'address': 'Portsmouth, UK',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 35,
        }
        res = self.client.post(reverse('student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        new_student = Student.objects.filter(first_name='Charles', last_name='Dickens').first()
        self.assertIsNotNone(new_student)
        self.assertTrue(new_student.admission_number.startswith('20268'))
        self.assertEqual(new_student.admission_number, '20268001')

    def test_bulk_student_admission_auto_generates_admission_numbers(self):
        self.client.force_login(self.admin)
        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': ['50', '51'],
            'admission_number': ['', ''],  # Both empty
            'first_name': ['StudentOne', 'StudentTwo'],
            'last_name': ['Auto', 'Auto'],
            'gender': ['M', 'F'],
            'date_of_birth': ['2012-01-01', '2012-02-02'],
            'blood_group': ['A+', 'B+'],
            'religion': ['Islam', 'Islam'],
            'parent_name': ['Parent One', 'Parent Two'],
            'parent_phone': ['01711111111', '01722222222'],
            'parent_email': ['', ''],
            'parent_relation': ['Father', 'Mother'],
            'address': ['Dhaka', 'Dhaka'],
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        s1 = Student.objects.filter(first_name='StudentOne').first()
        s2 = Student.objects.filter(first_name='StudentTwo').first()
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s2)
        self.assertTrue(s1.admission_number.startswith('20268'))
        self.assertTrue(s2.admission_number.startswith('20268'))
        self.assertNotEqual(s1.admission_number, s2.admission_number)
        self.assertNotEqual(s1.admission_number, s2.admission_number)

    def test_api_class_enrollment_status_counting(self):
        self.client.force_login(self.admin)
        # self.student is in Grade 8, Section B, Roll 5
        url = reverse('api_class_enrollment_status') + f"?session={self.session.id}&class_level={self.class_level.id}&section={self.section.id}"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['count'], 1)
        self.assertEqual(data['highest_roll'], 5)
        self.assertEqual(data['next_roll'], 6)
        self.assertEqual(len(data['students']), 1)
        self.assertEqual(data['students'][0]['roll_number'], 5)
        self.assertEqual(data['students'][0]['name'], "Leo Tolstoy")

        # Now add a second student with Roll 6 to Grade 8
        s2 = Student.objects.create(
            admission_number="ADM-8002",
            first_name="Fyodor",
            last_name="Dostoevsky",
            gender="M",
            date_of_birth=date(2012, 11, 11),
            parent_name="Mikhail",
            parent_phone="555-1821",
            address="Moscow"
        )
        StudentEnrollment.objects.create(
            student=s2,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=6
        )

        res2 = self.client.get(url)
        self.assertEqual(res2.status_code, 200)
        data2 = res2.json()
        self.assertEqual(data2['count'], 2)
        self.assertEqual(data2['highest_roll'], 6)
        self.assertEqual(data2['next_roll'], 7)
        self.assertEqual(len(data2['students']), 2)

    def test_student_list_displays_class_counts(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('student_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Grade 8")
        self.assertIn('total_students_count', res.context)
        self.assertEqual(res.context['total_students_count'], 1)

    def test_bulk_student_admission_grid_with_photos(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.admin)

        tiny_gif = b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        photo_file = SimpleUploadedFile('student_hasan.gif', tiny_gif, content_type='image/gif')

        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'row_id': ['1', '2'],
            'roll_number': ['21', '22'],
            'admission_number': ['ADM-PHOTO-01', 'ADM-PHOTO-02'],
            'first_name': ['Hasan', 'Fatima'],
            'last_name': ['Mahmud', 'Zahra'],
            'gender': ['M', 'F'],
            'date_of_birth': ['2012-05-10', '2012-08-15'],
            'blood_group': ['B+', 'O+'],
            'religion': ['Islam', 'Islam'],
            'parent_name': ['Kamal Mahmud', 'Tariq Zahra'],
            'parent_phone': ['01711000001', '01711000002'],
            'parent_email': ['kamal@example.com', 'tariq@example.com'],
            'parent_relation': ['Father', 'Father'],
            'address': ['Mirpur, Dhaka', 'Gulshan, Dhaka'],
            'photo_1': photo_file,  # Photo for row 1 only
        }

        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        s1 = Student.objects.filter(admission_number='ADM-PHOTO-01').first()
        s2 = Student.objects.filter(admission_number='ADM-PHOTO-02').first()
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s2)
        self.assertTrue(bool(s1.photo))
        self.assertIn('student_hasan', s1.photo.name)
        self.assertFalse(bool(s2.photo))

    def test_bulk_student_admission_grid_with_zip_photos(self):
        import io
        import zipfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.admin)

        tiny_gif = b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr('ADM-ZIP-01.gif', tiny_gif)
            zf.writestr('roll_62.gif', tiny_gif)
        zip_buffer.seek(0)
        zip_file = SimpleUploadedFile('students_photos.zip', zip_buffer.read(), content_type='application/zip')

        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'row_id': ['1', '2'],
            'roll_number': ['61', '62'],
            'admission_number': ['ADM-ZIP-01', 'ADM-ZIP-02'],
            'first_name': ['Tariq', 'Zayan'],
            'last_name': ['Rahman', 'Alom'],
            'gender': ['M', 'M'],
            'date_of_birth': ['2012-05-10', '2012-08-15'],
            'blood_group': ['B+', 'O+'],
            'religion': ['Islam', 'Islam'],
            'parent_name': ['Parent One', 'Parent Two'],
            'parent_phone': ['01711000001', '01711000002'],
            'parent_email': ['', ''],
            'parent_relation': ['Father', 'Father'],
            'address': ['Dhaka', 'Dhaka'],
            'photos_zip': zip_file,
        }

        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        s1 = Student.objects.filter(admission_number='ADM-ZIP-01').first()
        s2 = Student.objects.filter(admission_number='ADM-ZIP-02').first()
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s2)
        # s1 matched by admission number
        self.assertTrue(bool(s1.photo))
        # s2 matched by roll number 62
        self.assertTrue(bool(s2.photo))

    def test_bulk_student_admission_csv_with_zip_photos(self):
        import io
        import zipfile
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.admin)

        tiny_gif = b'GIF89a\x01\x00\x01\x00\x80\x00\x00\xff\xff\xff\x00\x00\x00!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;'
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w') as zf:
            zf.writestr('ADM-CSV-P01.gif', tiny_gif)
            zf.writestr('sultan_ahmed.gif', tiny_gif)
        zip_buffer.seek(0)
        zip_file = SimpleUploadedFile('csv_photos.zip', zip_buffer.read(), content_type='application/zip')

        csv_content = (
            "roll_number,admission_number,first_name,last_name,gender,date_of_birth,blood_group,religion,parent_name,parent_phone,parent_email,parent_relation,address\n"
            "71,ADM-CSV-P01,Anis,Zaman,Male,2012-03-15,B+,Islam,M. Zaman,01711223344,zaman@example.com,Father,Banani Dhaka\n"
            "72,ADM-CSV-P02,Sultan,Ahmed,Male,2012-07-20,A+,Islam,K. Ahmed,01711223355,ahmed@example.com,Father,Uttara Dhaka\n"
        )
        csv_file = SimpleUploadedFile("students_with_photos.csv", csv_content.encode('utf-8'), content_type="text/csv")

        post_data = {
            'action': 'csv_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'csv_file': csv_file,
            'photos_zip': zip_file,
        }

        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)

        s1 = Student.objects.filter(admission_number='ADM-CSV-P01').first()
        s2 = Student.objects.filter(admission_number='ADM-CSV-P02').first()
        self.assertIsNotNone(s1)
        self.assertIsNotNone(s2)
        # s1 matched by admission number
        self.assertTrue(bool(s1.photo))
        # s2 matched by full name sultan_ahmed
        self.assertTrue(bool(s2.photo))

    def test_student_edit_get(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('student_edit', kwargs={'student_id': self.student.id}))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'students/student_edit.html')
        self.assertContains(res, self.student.full_name)
        self.assertContains(res, self.student.admission_number)
        expected_dob_val = f'value="{self.student.date_of_birth.strftime("%Y-%m-%d")}"'
        self.assertIn(expected_dob_val, res.content.decode())
        # Religion select list verification
        self.assertContains(res, '<select name="religion"')
        self.assertContains(res, '<option value="Islam"')
        self.assertContains(res, '<option value="Hinduism"')
        self.assertContains(res, '<option value="Christianity"')
        self.assertContains(res, '<option value="Buddhism"')

    def test_bulk_student_admission_without_date_of_birth(self):
        self.client.force_login(self.admin)
        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'row_id': ['1'],
            'roll_number': ['88'],
            'admission_number': ['ADM-NO-DOB-01'],
            'first_name': ['Nabil'],
            'last_name': ['Hasan'],
            'gender': ['M'],
            'date_of_birth': [''],  # Left empty
            'blood_group': ['B+'],
            'religion': ['Islam'],
            'parent_name': ['M. Hasan'],
            'parent_phone': ['01711998877'],
            'parent_email': [''],
            'parent_relation': ['Father'],
            'address': ['Dhaka'],
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Successfully admitted and enrolled 1 students")

        st = Student.objects.filter(admission_number='ADM-NO-DOB-01').first()
        self.assertIsNotNone(st)
        self.assertIsNone(st.date_of_birth)

        # Now check edit record for this student
        edit_res = self.client.get(reverse('student_edit', kwargs={'student_id': st.id}))
        self.assertEqual(edit_res.status_code, 200)
        self.assertIn('<input type="date" name="date_of_birth" id="id_date_of_birth" class="form-control" value="">', edit_res.content.decode())

    def test_student_edit_post_success(self):
        self.client.force_login(self.admin)
        post_data = {
            'admission_number': self.student.admission_number,
            'first_name': 'Lev',
            'last_name': 'Tolstoy-Updated',
            'gender': 'M',
            'date_of_birth': '2012-08-28',
            'blood_group': 'O+',
            'religion': 'Christianity',
            'is_active': 'on',
            'parent_name': 'Nikolay Tolstoy',
            'parent_phone': '+8801999888777',
            'parent_email': 'nikolay@example.com',
            'parent_relation': 'Father',
            'address': 'Yasnaya Polyana, Estate',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 99,
        }
        res = self.client.post(
            reverse('student_edit', kwargs={'student_id': self.student.id}),
            data=post_data,
            follow=True
        )
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Record for Lev Tolstoy-Updated updated successfully!")

        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, 'Lev')
        self.assertEqual(self.student.last_name, 'Tolstoy-Updated')
        self.assertEqual(self.student.blood_group, 'O+')
        self.assertEqual(self.student.parent_phone, '+8801999888777')

        enr = self.student.enrollments.filter(session=self.session).first()
        self.assertIsNotNone(enr)
        self.assertEqual(enr.roll_number, 99)

    def test_student_edit_post_roll_conflict_fails(self):
        self.client.force_login(self.admin)

        s2 = Student.objects.create(
            admission_number="ADM-OTHER-01",
            first_name="Alexander",
            last_name="Pushkin",
            gender="M",
            date_of_birth=date(2012, 6, 6),
            parent_name="Sergey",
            parent_phone="01711223399",
            address="Moscow"
        )
        StudentEnrollment.objects.create(
            student=s2,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=15
        )

        post_data = {
            'admission_number': self.student.admission_number,
            'first_name': self.student.first_name,
            'last_name': self.student.last_name,
            'gender': self.student.gender,
            'date_of_birth': str(self.student.date_of_birth),
            'parent_name': self.student.parent_name,
            'parent_phone': self.student.parent_phone,
            'parent_relation': 'Father',
            'address': self.student.address,
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 15,
        }
        res = self.client.post(
            reverse('student_edit', kwargs={'student_id': self.student.id}),
            data=post_data,
            follow=True
        )
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "already assigned to Alexander Pushkin")

    def test_student_edit_permission_denied_for_student_user(self):
        from accounts.models import User
        student_user = User.objects.create_user(
            username='student_user',
            password='password123',
            role=User.Role.STUDENT
        )
        self.client.force_login(student_user)
        res = self.client.get(reverse('student_edit', kwargs={'student_id': self.student.id}), follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "You do not have permission to edit student records.")


class PhotoRepositionTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        self.section = Section.objects.create(class_level=self.class_level, name="A")
        self.admin = User.objects.create_user(
            username='admin_reposition',
            password='password123',
            role=User.Role.ADMIN
        )
        self.student_user = User.objects.create_user(
            username='student_reposition',
            password='password123',
            role=User.Role.STUDENT
        )
        self.student = Student.objects.create(
            admission_number="20268001",
            first_name="Rahim",
            last_name="Chowdhury",
            gender="M",
            date_of_birth=date(2012, 5, 10),
            parent_name="Kamal Chowdhury",
            parent_phone="01711000000",
            address="Dhaka"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1
        )
        self.client = Client()

    def _create_sample_image_bytes(self, format="JPEG", size=(300, 400), color=(100, 150, 200)):
        import io
        from PIL import Image
        img = Image.new("RGB", size, color)
        buf = io.BytesIO()
        img.save(buf, format=format)
        return buf.getvalue()

    def _create_sample_base64(self, format="JPEG"):
        import base64
        raw = self._create_sample_image_bytes(format=format)
        b64 = base64.b64encode(raw).decode('utf-8')
        return f"data:image/{format.lower()};base64,{b64}"

    def test_process_repositioned_image_file(self):
        import io
        from students.utils import process_repositioned_image
        buf = io.BytesIO(self._create_sample_image_bytes())
        output = process_repositioned_image(file_obj=buf)
        self.assertTrue(len(output) > 0)
        from PIL import Image
        im = Image.open(io.BytesIO(output))
        self.assertEqual(im.format, "JPEG")

    def test_process_repositioned_image_base64(self):
        import io
        from students.utils import process_repositioned_image
        b64 = self._create_sample_base64()
        output = process_repositioned_image(base64_str=b64)
        self.assertTrue(len(output) > 0)
        from PIL import Image
        im = Image.open(io.BytesIO(output))
        self.assertEqual(im.format, "JPEG")

    def test_process_repositioned_image_invalid(self):
        from students.utils import process_repositioned_image
        with self.assertRaises(ValueError):
            process_repositioned_image()
        with self.assertRaises(ValueError):
            process_repositioned_image(base64_str="not_valid_base64_image_content")

    def test_save_repositioned_student_photo(self):
        from students.utils import save_repositioned_student_photo
        b64 = self._create_sample_base64()
        url = save_repositioned_student_photo(self.student, base64_str=b64)
        self.student.refresh_from_db()
        self.assertTrue(bool(self.student.photo))
        self.assertTrue(self.student.photo.name.endswith(".jpg"))

    def test_student_reposition_photo_view_file_post(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.admin)
        uploaded = SimpleUploadedFile(
            "test_photo.jpg",
            self._create_sample_image_bytes(),
            content_type="image/jpeg"
        )
        url = reverse('student_reposition_photo', kwargs={'student_id': self.student.id})
        res = self.client.post(url, {'photo': uploaded})
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'success')
        self.student.refresh_from_db()
        self.assertTrue(bool(self.student.photo))

    def test_student_reposition_photo_view_base64_json(self):
        self.client.force_login(self.admin)
        b64 = self._create_sample_base64()
        url = reverse('student_reposition_photo', kwargs={'student_id': self.student.id})
        res = self.client.post(
            url,
            data=json.dumps({'photo_base64': b64}),
            content_type='application/json'
        )
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['status'], 'success')
        self.student.refresh_from_db()
        self.assertTrue(bool(self.student.photo))

    def test_student_reposition_photo_permission_denied(self):
        self.client.force_login(self.student_user)
        url = reverse('student_reposition_photo', kwargs={'student_id': self.student.id})
        res = self.client.post(url, {'photo_base64': self._create_sample_base64()})
        self.assertEqual(res.status_code, 403)

    def test_student_reposition_photo_method_not_allowed(self):
        self.client.force_login(self.admin)
        url = reverse('student_reposition_photo', kwargs={'student_id': self.student.id})
        res = self.client.get(url)
        self.assertEqual(res.status_code, 405)

    def test_student_edit_with_repositioned_photo_base64(self):
        self.client.force_login(self.admin)
        b64 = self._create_sample_base64()
        post_data = {
            'admission_number': self.student.admission_number,
            'first_name': 'UpdatedRahim',
            'last_name': self.student.last_name,
            'gender': self.student.gender,
            'date_of_birth': str(self.student.date_of_birth),
            'parent_name': self.student.parent_name,
            'parent_phone': self.student.parent_phone,
            'parent_relation': 'Father',
            'address': self.student.address,
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 1,
            'repositioned_photo_base64': b64
        }
        res = self.client.post(
            reverse('student_edit', kwargs={'student_id': self.student.id}),
            data=post_data,
            follow=True
        )
        self.assertEqual(res.status_code, 200)
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, 'UpdatedRahim')
        self.assertTrue(bool(self.student.photo))

    def test_student_admission_with_repositioned_photo_base64(self):
        self.client.force_login(self.admin)
        b64 = self._create_sample_base64()
        post_data = {
            'admission_number': '20268099',
            'first_name': 'Karim',
            'last_name': 'Khan',
            'gender': 'M',
            'date_of_birth': '2012-07-15',
            'parent_name': 'Babul Khan',
            'parent_phone': '01811000000',
            'parent_relation': 'Father',
            'address': 'Chittagong',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 2,
            'repositioned_photo_base64': b64
        }
        res = self.client.post(
            reverse('student_admission'),
            data=post_data,
            follow=True
        )
        self.assertEqual(res.status_code, 200)
        new_student = Student.objects.filter(admission_number='20268099').first()
        self.assertIsNotNone(new_student)
        self.assertTrue(bool(new_student.photo))


class StudentPrivilegeTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_priv', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 8", numeric_order=8)
        self.section = Section.objects.create(class_level=self.class_level, name="A")

        self.student_regular = Student.objects.create(
            admission_number="20268001",
            first_name="Alice",
            last_name="Smith",
            gender="F",
            privilege="REGULAR",
            parent_name="Bob Smith",
            parent_phone="01711111111",
            address="Dhaka"
        )
        StudentEnrollment.objects.create(
            student=self.student_regular,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1
        )

        self.student_scholarship = Student.objects.create(
            admission_number="20268002",
            first_name="Farhan",
            last_name="Ahmed",
            gender="M",
            privilege="SCHOLARSHIP",
            parent_name="Kamal Ahmed",
            parent_phone="01722222222",
            address="Dhaka"
        )
        StudentEnrollment.objects.create(
            student=self.student_scholarship,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=2
        )

    def test_default_privilege_is_regular(self):
        student = Student.objects.create(
            admission_number="20268003",
            first_name="Charlie",
            last_name="Brown",
            gender="M",
            parent_name="Dan Brown",
            parent_phone="01733333333",
            address="Dhaka"
        )
        self.assertEqual(student.privilege, 'REGULAR')
        self.assertEqual(student.get_privilege_display(), 'Regular')

    def test_normalize_privilege_helper(self):
        from students.views import _normalize_privilege
        self.assertEqual(_normalize_privilege('Regular'), 'REGULAR')
        self.assertEqual(_normalize_privilege('scholarship'), 'SCHOLARSHIP')
        self.assertEqual(_normalize_privilege('Donor Family'), 'DONOR_FAMILY')
        self.assertEqual(_normalize_privilege('donor-family'), 'DONOR_FAMILY')
        self.assertEqual(_normalize_privilege('Half Tuition Fee'), 'HALF_TUITION')
        self.assertEqual(_normalize_privilege('50% tuition'), 'HALF_TUITION')
        self.assertEqual(_normalize_privilege('Special Waiver'), 'SPECIAL_WAIVER')
        self.assertEqual(_normalize_privilege(''), 'REGULAR')
        self.assertEqual(_normalize_privilege(None), 'REGULAR')
        self.assertEqual(_normalize_privilege('invalid_xyz'), 'REGULAR')

    def test_filter_by_privilege_in_student_list(self):
        # All students
        res = self.client.get(reverse('student_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Alice Smith")
        self.assertContains(res, "Farhan Ahmed")

        # Filter by SCHOLARSHIP
        res_sch = self.client.get(reverse('student_list'), {'privilege': 'SCHOLARSHIP'})
        self.assertEqual(res_sch.status_code, 200)
        self.assertContains(res_sch, "Farhan Ahmed")
        self.assertNotContains(res_sch, "Alice Smith")

        # Filter by REGULAR
        res_reg = self.client.get(reverse('student_list'), {'privilege': 'REGULAR'})
        self.assertEqual(res_reg.status_code, 200)
        self.assertContains(res_reg, "Alice Smith")
        self.assertNotContains(res_reg, "Farhan Ahmed")

    def test_student_admission_with_privilege(self):
        post_data = {
            'admission_number': '20268010',
            'first_name': 'Daisy',
            'last_name': 'Miller',
            'gender': 'F',
            'privilege': 'DONOR_FAMILY',
            'parent_name': 'Henry Miller',
            'parent_phone': '01744444444',
            'parent_relation': 'Father',
            'address': 'Gulshan, Dhaka',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 3,
        }
        res = self.client.post(reverse('student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        new_student = Student.objects.filter(admission_number='20268010').first()
        self.assertIsNotNone(new_student)
        self.assertEqual(new_student.privilege, 'DONOR_FAMILY')

    def test_student_edit_privilege(self):
        post_data = {
            'admission_number': self.student_regular.admission_number,
            'first_name': self.student_regular.first_name,
            'last_name': self.student_regular.last_name,
            'gender': self.student_regular.gender,
            'privilege': 'HALF_TUITION',
            'parent_name': self.student_regular.parent_name,
            'parent_phone': self.student_regular.parent_phone,
            'parent_relation': 'Father',
            'address': self.student_regular.address,
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 1,
            'is_active': True,
        }
        res = self.client.post(
            reverse('student_edit', kwargs={'student_id': self.student_regular.id}),
            data=post_data,
            follow=True
        )
        self.assertEqual(res.status_code, 200)
        self.student_regular.refresh_from_db()
        self.assertEqual(self.student_regular.privilege, 'HALF_TUITION')

    def test_bulk_grid_admission_with_privilege(self):
        post_data = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'row_id': ['1', '2'],
            'roll_number': ['10', '11'],
            'admission_number': ['20268020', '20268021'],
            'first_name': ['GridOne', 'GridTwo'],
            'last_name': ['Student', 'Student'],
            'gender': ['M', 'F'],
            'date_of_birth': ['', ''],
            'blood_group': ['', ''],
            'religion': ['Islam', 'Hinduism'],
            'privilege': ['SCHOLARSHIP', 'DONOR_FAMILY'],
            'parent_name': ['Parent One', 'Parent Two'],
            'parent_phone': ['01755555555', '01766666666'],
            'parent_email': ['', ''],
            'parent_relation': ['Father', 'Mother'],
            'address': ['Dhaka', 'Chittagong'],
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        st1 = Student.objects.filter(admission_number='20268020').first()
        st2 = Student.objects.filter(admission_number='20268021').first()
        self.assertIsNotNone(st1)
        self.assertIsNotNone(st2)
        self.assertEqual(st1.privilege, 'SCHOLARSHIP')
        self.assertEqual(st2.privilege, 'DONOR_FAMILY')

    def test_bulk_csv_admission_with_privilege(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_content = (
            "roll_number,admission_number,first_name,last_name,gender,privilege,parent_name,parent_phone,address\n"
            "15,20268030,CSVUser1,Test,Male,Scholarship,Parent CSV,01777777777,Banani\n"
            "16,20268031,CSVUser2,Test,Female,Half Tuition Fee,Parent CSV,01788888888,Uttara\n"
        )
        csv_file = SimpleUploadedFile("admissions.csv", csv_content.encode('utf-8'), content_type="text/csv")

        post_data = {
            'action': 'csv_admission',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'csv_file': csv_file,
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        st1 = Student.objects.filter(admission_number='20268030').first()
        st2 = Student.objects.filter(admission_number='20268031').first()
        self.assertIsNotNone(st1)
        self.assertIsNotNone(st2)
        self.assertEqual(st1.privilege, 'SCHOLARSHIP')
        self.assertEqual(st2.privilege, 'HALF_TUITION')

    def test_export_students_csv_contains_privilege(self):
        res = self.client.get(reverse('export_students_csv'))
        self.assertEqual(res.status_code, 200)
        content = res.content.decode('utf-8')
        self.assertIn('privilege', content)
        self.assertIn('Scholarship', content)
        self.assertIn('Regular', content)

    def test_download_template_csv_contains_privilege(self):
        res = self.client.get(reverse('download_admission_template_csv'))
        self.assertEqual(res.status_code, 200)
        content = res.content.decode('utf-8')
        self.assertIn('privilege', content)
        self.assertIn('Scholarship', content)

    def test_csv_template_and_export_schema_identical(self):
        """Verify CSV template and student export share the exact same 17 column headers in same order."""
        res_tpl = self.client.get(reverse('download_admission_template_csv'))
        res_exp = self.client.get(reverse('export_students_csv'))
        self.assertEqual(res_tpl.status_code, 200)
        self.assertEqual(res_exp.status_code, 200)

        header_tpl = res_tpl.content.decode('utf-8').splitlines()[0].strip()
        header_exp = res_exp.content.decode('utf-8').splitlines()[0].strip()
        self.assertEqual(header_tpl, header_exp)
        columns = header_tpl.split(',')
        self.assertEqual(len(columns), 17)
        self.assertEqual(columns, [
            'roll_number', 'admission_number', 'first_name', 'last_name',
            'class_level', 'section', 'gender', 'date_of_birth',
            'blood_group', 'religion', 'privilege', 'parent_name',
            'parent_phone', 'parent_email', 'parent_relation', 'address', 'status'
        ])

    def test_exported_csv_backup_can_be_imported_and_restored(self):
        """Export students, update database, and re-import exported CSV with update_existing=1."""
        self.client.force_login(self.admin)
        res_exp = self.client.get(reverse('export_students_csv'))
        self.assertEqual(res_exp.status_code, 200)
        csv_bytes = res_exp.content

        # Upload exported CSV directly into bulk_student_admission with update_existing enabled
        csv_file = SimpleUploadedFile(
            'student_backup.csv',
            csv_bytes,
            content_type='text/csv'
        )
        post_data = {
            'action': 'csv_admission',
            'session': self.session.id,
            'update_existing': '1',
            'csv_file': csv_file,
        }
        res_import = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res_import.status_code, 200)
        self.assertContains(res_import, "Successfully")

    def test_student_edit_navigation_prev_and_next(self):
        self.client.force_login(self.admin)

        s1 = Student.objects.create(
            admission_number="ADM-NAV-01", first_name="Alice", last_name="Walker",
            gender="F", address="Street 1"
        )
        s2 = Student.objects.create(
            admission_number="ADM-NAV-02", first_name="Bob", last_name="Dylan",
            gender="M", address="Street 2"
        )
        s3 = Student.objects.create(
            admission_number="ADM-NAV-03", first_name="Charlie", last_name="Chaplin",
            gender="M", address="Street 3"
        )

        StudentEnrollment.objects.create(student=s1, session=self.session, class_level=self.class_level, section=self.section, roll_number=10)
        StudentEnrollment.objects.create(student=s2, session=self.session, class_level=self.class_level, section=self.section, roll_number=11)
        StudentEnrollment.objects.create(student=s3, session=self.session, class_level=self.class_level, section=self.section, roll_number=12)

        # Edit s2 (middle student)
        res = self.client.get(reverse('student_edit', kwargs={'student_id': s2.id}))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['prev_student'], s1)
        self.assertEqual(res.context['next_student'], s3)
        self.assertContains(res, reverse('student_edit', kwargs={'student_id': s1.id}))
        self.assertContains(res, reverse('student_edit', kwargs={'student_id': s3.id}))

        # Edit s1 (first student) -> next student should be s2
        res_s1 = self.client.get(reverse('student_edit', kwargs={'student_id': s1.id}))
        self.assertEqual(res_s1.status_code, 200)
        self.assertEqual(res_s1.context['next_student'], s2)

    def test_student_edit_save_and_next(self):
        self.client.force_login(self.admin)

        s_first = Student.objects.create(
            admission_number="ADM-SN-01", first_name="David", last_name="Bowie",
            gender="M", address="London"
        )
        s_second = Student.objects.create(
            admission_number="ADM-SN-02", first_name="Elton", last_name="John",
            gender="M", address="London"
        )

        StudentEnrollment.objects.create(student=s_first, session=self.session, class_level=self.class_level, section=self.section, roll_number=20)
        StudentEnrollment.objects.create(student=s_second, session=self.session, class_level=self.class_level, section=self.section, roll_number=21)

        post_data = {
            'admission_number': s_first.admission_number,
            'first_name': 'David-Updated',
            'last_name': 'Bowie',
            'gender': 'M',
            'is_active': 'on',
            'parent_name': 'Parent Bowie',
            'parent_phone': '01811223344',
            'parent_relation': 'Father',
            'address': 'London UK',
            'session': self.session.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'roll_number': 20,
            'save_action': 'save_and_next',
        }
        res = self.client.post(reverse('student_edit', kwargs={'student_id': s_first.id}), data=post_data)
        self.assertEqual(res.status_code, 302)
        self.assertIn(reverse('student_edit', kwargs={'student_id': s_second.id}), res.url)

        s_first.refresh_from_db()
        self.assertEqual(s_first.first_name, 'David-Updated')

    def test_bulk_csv_admission_with_group_and_default_parent_info(self):
        self.client.force_login(self.admin)
        from django.core.files.uploadedfile import SimpleUploadedFile

        c9 = ClassLevel.objects.create(name="Class 9", numeric_order=9)
        Section.objects.create(class_level=c9, name="A")

        csv_content = (
            "roll_number,admission_number,first_name,last_name,class_level,section,group,gender,religion\n"
            "1,20269001,Samia,Putul,Class 9,A,Science,Female,Islam\n"
            "2,20269002,Afroza,Akter,Class 9,A,Humanities,Female,Islam\n"
        )
        csv_file = SimpleUploadedFile("grade9_import.csv", csv_content.encode('utf-8'), content_type="text/csv")

        post_data = {
            'action': 'csv_admission',
            'session': self.session.id,
            'csv_file': csv_file,
            'update_existing': '1',
        }
        res = self.client.post(reverse('bulk_student_admission'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Successfully")

        enr1 = StudentEnrollment.objects.filter(student__admission_number='20269001').first()
        self.assertIsNotNone(enr1)
        self.assertEqual(enr1.group, 'Science')

        enr2 = StudentEnrollment.objects.filter(student__admission_number='20269002').first()
        self.assertIsNotNone(enr2)
        self.assertEqual(enr2.group, 'Humanities')


class StudentPortalAndTeacherRoleTests(TestCase):
    def setUp(self):
        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        self.section = Section.objects.create(class_level=self.class_level, name="A")

        self.admin = User.objects.create_user(username='admin_test2', password='password123', role=User.Role.ADMIN)
        self.teacher = User.objects.create_user(username='teacher_test2', password='password123', role=User.Role.TEACHER)

        self.student = Student.objects.create(
            admission_number="ADM-TEST-001",
            first_name="Rahim",
            last_name="Uddin",
            gender="M",
            date_of_birth=date(2012, 5, 20),
            parent_name="Karim Uddin",
            parent_phone="01711000000",
            address="Dhaka"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1
        )

    def test_bulk_create_student_accounts(self):
        from students.account_services import bulk_create_student_accounts
        self.assertIsNone(self.student.user)
        created = bulk_create_student_accounts(default_password='student123')
        self.assertEqual(created, 1)
        self.student.refresh_from_db()
        self.assertIsNotNone(self.student.user)
        self.assertEqual(self.student.user.role, User.Role.STUDENT)
        self.assertTrue(self.student.user.check_password('student123'))

    def test_generate_student_accounts_view(self):
        self.client.force_login(self.admin)
        res = self.client.get(reverse('generate_student_accounts'), follow=True)
        self.assertEqual(res.status_code, 200)
        self.student.refresh_from_db()
        self.assertIsNotNone(self.student.user)

    def test_export_student_credentials_csv(self):
        from students.account_services import bulk_create_student_accounts
        bulk_create_student_accounts()
        self.client.force_login(self.admin)
        res = self.client.get(reverse('export_student_credentials_csv'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv')
        self.student.refresh_from_db()
        self.assertIn(self.student.user.initial_password, res.content.decode())
        self.assertIn('ADM-TEST-001', res.content.decode())

    def test_student_portal_profile_and_password_change(self):
        from students.account_services import create_or_link_student_account
        user, _, _ = create_or_link_student_account(self.student, default_password='student123')
        self.client.force_login(user)

        # 1. View portal
        res = self.client.get(reverse('student_portal'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Academic Enrollment Details")
        self.assertContains(res, "Class 8")
        self.assertContains(res, "Rahim Uddin")

        # 2. Change password
        post_data = {
            'action': 'change_password',
            'current_password': 'student123',
            'new_password': 'newsecretpassword',
            'confirm_password': 'newsecretpassword',
        }
        res_pw = self.client.post(reverse('student_portal'), post_data, follow=True)
        self.assertEqual(res_pw.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password('newsecretpassword'))

    def test_teacher_dashboard_and_marks_entry(self):
        from academics.models import Subject, ClassSubject
        sub = Subject.objects.create(name="General Science", code="GSCI01")
        ClassSubject.objects.create(class_level=self.class_level, subject=sub, teacher=self.teacher)

        self.client.force_login(self.teacher)

        # 1. Teacher Dashboard
        res_dash = self.client.get(reverse('dashboard'))
        self.assertEqual(res_dash.status_code, 200)
        self.assertTemplateUsed(res_dash, 'core/teacher_dashboard.html')
        self.assertContains(res_dash, "General Science")

        # 2. Marks Entry access
        res_marks = self.client.get(reverse('marks_entry'))
        self.assertEqual(res_marks.status_code, 200)
        self.assertContains(res_marks, "My Assigned Subjects")

    def test_student_dashboard_redirects_to_portal(self):
        from students.account_services import create_or_link_student_account
        user, _, _ = create_or_link_student_account(self.student, default_password='student123')
        self.client.force_login(user)
        res = self.client.get(reverse('dashboard'))
        self.assertRedirects(res, reverse('student_portal'))

    def test_admin_quick_reset_student_password(self):
        from students.account_services import create_or_link_student_account
        user, _, _ = create_or_link_student_account(self.student, default_password='customoldpassword')
        self.client.force_login(self.admin)

        # GET request triggers quick reset with a fresh random password
        res = self.client.get(reverse('reset_student_account', args=[self.student.id]), follow=True)
        self.assertEqual(res.status_code, 200)
        user.refresh_from_db()
        self.assertNotEqual(user.initial_password, 'customoldpassword')
        self.assertTrue(user.check_password(user.initial_password))
        self.assertTrue(user.must_change_password)

    def test_admin_update_student_credentials_custom(self):
        from students.account_services import create_or_link_student_account
        user, _, _ = create_or_link_student_account(self.student, default_password='student123')
        self.client.force_login(self.admin)

        # POST request with custom username, custom password, and active status
        post_data = {
            'username': 'rahim_updated',
            'password': 'customNewPassword99',
            'is_active': 'on'
        }
        res = self.client.post(reverse('reset_student_account', args=[self.student.id]), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.username, 'rahim_updated')
        self.assertTrue(user.check_password('customNewPassword99'))
        self.assertTrue(user.is_active)


class FourthSubjectSelectionTests(TestCase):
    def setUp(self):
        from core.models import School
        from academics.models import Subject

        self.school = School.objects.create(name="Sample High School", slug="shs-4th")
        self.admin = User.objects.create_user(
            username='admin_4th', password='password123', role=User.Role.ADMIN, school=self.school
        )
        self.session = AcademicSession.objects.create(
            school=self.school,
            name="2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.next_session = AcademicSession.objects.create(
            school=self.school,
            name="2027",
            start_date=date(2027, 1, 1),
            end_date=date(2027, 12, 31),
            is_current=False
        )
        self.class8 = ClassLevel.objects.create(school=self.school, name="Class 8", numeric_order=8)
        self.sec8 = Section.objects.create(class_level=self.class8, name="A")
        self.class9 = ClassLevel.objects.create(school=self.school, name="Class 9", numeric_order=9)
        self.sec9 = Section.objects.create(class_level=self.class9, name="A")

        self.sub_hm = Subject.objects.create(
            school=self.school,
            name="HIGHER MATHEMATICS",
            code="126",
            group="Science only",
            is_optional=True
        )
        self.sub_hm.classes.add(self.class9)

        self.sub_agr = Subject.objects.create(
            school=self.school,
            name="AGRICULTURE",
            code="134",
            group="Humanities and Business Studies only",
            is_optional=True
        )
        self.sub_agr.classes.add(self.class9)
        self.client.force_login(self.admin)

    def _base_admission_payload(self, adm_no, roll, cl, sec, group='', fourth_id=''):
        return {
            'session': self.session.id,
            'class_level': cl.id,
            'section': sec.id,
            'roll_number': roll,
            'group': group,
            'fourth_subject': fourth_id,
            'admission_number': adm_no,
            'first_name': 'Test',
            'last_name': adm_no,
            'gender': 'M',
            'parent_name': 'Guardian',
            'parent_phone': '01700000000',
            'parent_relation': 'Father',
            'address': 'Dhaka',
        }

    def test_science_student_can_choose_higher_maths_or_agriculture(self):
        # Science + Higher Maths
        res1 = self.client.post(
            reverse('student_admission'),
            self._base_admission_payload('SCI-HM', 1, self.class9, self.sec9, 'Science', self.sub_hm.id)
        )
        self.assertEqual(res1.status_code, 302)
        enr1 = StudentEnrollment.objects.get(student__admission_number='SCI-HM')
        self.assertEqual(enr1.group, 'Science')
        self.assertEqual(enr1.fourth_subject, self.sub_hm)

        # Science + Agriculture
        res2 = self.client.post(
            reverse('student_admission'),
            self._base_admission_payload('SCI-AGR', 2, self.class9, self.sec9, 'Science', self.sub_agr.id)
        )
        self.assertEqual(res2.status_code, 302)
        enr2 = StudentEnrollment.objects.get(student__admission_number='SCI-AGR')
        self.assertEqual(enr2.group, 'Science')
        self.assertEqual(enr2.fourth_subject, self.sub_agr)

        # Science without choosing 4th subject fails form validation when both exist
        res3 = self.client.post(
            reverse('student_admission'),
            self._base_admission_payload('SCI-NONE', 3, self.class9, self.sec9, 'Science', '')
        )
        self.assertEqual(res3.status_code, 200)
        self.assertFalse(StudentEnrollment.objects.filter(student__admission_number='SCI-NONE').exists())

    def test_humanities_and_business_auto_select_agriculture_and_reject_higher_maths(self):
        # Humanities with blank fourth_subject auto-assigns Agriculture
        res_hum = self.client.post(
            reverse('student_admission'),
            self._base_admission_payload('HUM-1', 1, self.class9, self.sec9, 'Humanities', '')
        )
        self.assertEqual(res_hum.status_code, 302)
        enr_hum = StudentEnrollment.objects.get(student__admission_number='HUM-1')
        self.assertEqual(enr_hum.group, 'Humanities')
        self.assertEqual(enr_hum.fourth_subject, self.sub_agr)

        # Business Studies trying to pick Higher Maths fails validation
        res_bus_bad = self.client.post(
            reverse('student_admission'),
            self._base_admission_payload('BUS-BAD', 2, self.class9, self.sec9, 'Business Studies', self.sub_hm.id)
        )
        self.assertEqual(res_bus_bad.status_code, 200)
        self.assertFalse(StudentEnrollment.objects.filter(student__admission_number='BUS-BAD').exists())

    def test_junior_class_clears_fourth_subject(self):
        res_jr = self.client.post(
            reverse('student_admission'),
            self._base_admission_payload('JR-8', 1, self.class8, self.sec8, 'Science', self.sub_hm.id)
        )
        self.assertEqual(res_jr.status_code, 302)
        enr_jr = StudentEnrollment.objects.get(student__admission_number='JR-8')
        self.assertIsNone(enr_jr.group)
        self.assertIsNone(enr_jr.fourth_subject)

    def test_bulk_grid_and_csv_fourth_subject_handling(self):
        # Grid submission
        grid_post = {
            'action': 'grid_admission',
            'session': self.session.id,
            'class_level': self.class9.id,
            'section': self.sec9.id,
            'row_id': ['1', '2'],
            'roll_number': ['10', '11'],
            'admission_number': ['GRID-SCI', 'GRID-BUS'],
            'first_name': ['Rafi', 'Sadia'],
            'last_name': ['Hasan', 'Karim'],
            'gender': ['M', 'F'],
            'date_of_birth': ['', ''],
            'blood_group': ['', ''],
            'religion': ['Islam', 'Islam'],
            'privilege': ['REGULAR', 'REGULAR'],
            'group': ['Science', 'Business Studies'],
            'fourth_subject': [str(self.sub_agr.id), ''],
            'parent_name': ['P1', 'P2'],
            'parent_phone': ['01711111111', '01722222222'],
            'parent_email': ['', ''],
            'parent_relation': ['Father', 'Mother'],
            'address': ['Dhaka', 'Dhaka'],
        }
        res_grid = self.client.post(reverse('bulk_student_admission'), grid_post, follow=True)
        self.assertEqual(res_grid.status_code, 200)
        self.assertEqual(
            StudentEnrollment.objects.get(student__admission_number='GRID-SCI').fourth_subject,
            self.sub_agr
        )
        self.assertEqual(
            StudentEnrollment.objects.get(student__admission_number='GRID-BUS').fourth_subject,
            self.sub_agr
        )

        # CSV rejecting Higher Maths for Humanities
        bad_csv = (
            "roll_number,admission_number,first_name,last_name,class_level,section,group,fourth_subject,gender\n"
            "20,CSV-BAD,Nila,Akter,Class 9,A,Humanities,Higher Mathematics,Female\n"
        )
        csv_file = SimpleUploadedFile("bad_4th.csv", bad_csv.encode('utf-8'), content_type="text/csv")
        res_bad = self.client.post(reverse('bulk_student_admission'), {
            'action': 'csv_admission',
            'session': self.session.id,
            'csv_file': csv_file,
        }, follow=True)
        self.assertEqual(res_bad.status_code, 200)
        self.assertFalse(Student.objects.filter(admission_number='CSV-BAD').exists())

        # CSV accepting Science + Agriculture & Humanities auto-Agriculture
        good_csv = (
            "roll_number,admission_number,first_name,last_name,class_level,section,group,fourth_subject,gender\n"
            "21,CSV-SCI,Tarek,Rahman,Class 9,A,Science,Agriculture,Male\n"
            "22,CSV-HUM,Mina,Begum,Class 9,A,Humanities,,Female\n"
        )
        csv_good = SimpleUploadedFile("good_4th.csv", good_csv.encode('utf-8'), content_type="text/csv")
        res_good = self.client.post(reverse('bulk_student_admission'), {
            'action': 'csv_admission',
            'session': self.session.id,
            'csv_file': csv_good,
        }, follow=True)
        self.assertEqual(res_good.status_code, 200)
        self.assertEqual(StudentEnrollment.objects.get(student__admission_number='CSV-SCI').fourth_subject, self.sub_agr)
        self.assertEqual(StudentEnrollment.objects.get(student__admission_number='CSV-HUM').fourth_subject, self.sub_agr)

    def test_promotion_into_class9_assigns_group_and_fourth_subject(self):
        st1 = Student.objects.create(
            school=self.school, admission_number='PR-1', first_name='One', last_name='Stu',
            gender='M', parent_name='P1', parent_phone='01700', address='Dhaka'
        )
        st2 = Student.objects.create(
            school=self.school, admission_number='PR-2', first_name='Two', last_name='Stu',
            gender='F', parent_name='P2', parent_phone='01700', address='Dhaka'
        )
        StudentEnrollment.objects.create(
            student=st1, session=self.session, class_level=self.class8, section=self.sec8, roll_number=1
        )
        StudentEnrollment.objects.create(
            student=st2, session=self.session, class_level=self.class8, section=self.sec8, roll_number=2
        )

        url = (
            reverse('student_promotion')
            + f"?from_session={self.session.id}&from_class={self.class8.id}&to_session={self.next_session.id}&to_class={self.class9.id}"
        )
        res = self.client.post(url, {
            f'action_{st1.id}': 'PROMOTE',
            f'section_{st1.id}': self.sec9.id,
            f'roll_{st1.id}': '1',
            f'group_{st1.id}': 'Science',
            f'fourth_subject_{st1.id}': str(self.sub_agr.id),
            f'action_{st2.id}': 'PROMOTE',
            f'section_{st2.id}': self.sec9.id,
            f'roll_{st2.id}': '2',
            f'group_{st2.id}': 'Humanities',
            f'fourth_subject_{st2.id}': '',
        }, follow=True)
        self.assertEqual(res.status_code, 200)

        p1 = StudentEnrollment.objects.get(student=st1, session=self.next_session)
        p2 = StudentEnrollment.objects.get(student=st2, session=self.next_session)
        self.assertEqual(p1.group, 'Science')
        self.assertEqual(p1.fourth_subject, self.sub_agr)
        self.assertEqual(p2.group, 'Humanities')
        self.assertEqual(p2.fourth_subject, self.sub_agr)

    def test_student_edit_updates_and_validates_fourth_subject(self):
        st = Student.objects.create(
            school=self.school, admission_number='ED-4TH', first_name='Edit', last_name='Student',
            gender='M', parent_name='Guardian', parent_phone='01700', address='Dhaka'
        )
        enr = StudentEnrollment.objects.create(
            student=st, session=self.session, class_level=self.class9, section=self.sec9,
            roll_number=31, group='Science', fourth_subject=self.sub_hm
        )
        url = reverse('student_edit', args=[st.id])

        # Invalid: switching to Business Studies with Higher Maths fails
        res_bad = self.client.post(url, {
            'session': self.session.id,
            'class_level': self.class9.id,
            'section': self.sec9.id,
            'roll_number': 31,
            'group': 'Business Studies',
            'fourth_subject': self.sub_hm.id,
            'admission_number': 'ED-4TH',
            'first_name': 'Edit',
            'last_name': 'Student',
            'gender': 'M',
            'parent_name': 'Guardian',
            'parent_phone': '01700',
            'parent_relation': 'Father',
            'address': 'Dhaka',
            'is_active': 'on',
        })
        self.assertEqual(res_bad.status_code, 200)
        enr.refresh_from_db()
        self.assertEqual(enr.fourth_subject, self.sub_hm)

        # Valid: Science choosing Agriculture updates cleanly
        res_ok = self.client.post(url, {
            'session': self.session.id,
            'class_level': self.class9.id,
            'section': self.sec9.id,
            'roll_number': 31,
            'group': 'Science',
            'fourth_subject': self.sub_agr.id,
            'admission_number': 'ED-4TH',
            'first_name': 'Edit',
            'last_name': 'Student',
            'gender': 'M',
            'parent_name': 'Guardian',
            'parent_phone': '01700',
            'parent_relation': 'Father',
            'address': 'Dhaka',
            'is_active': 'on',
        })
        self.assertEqual(res_ok.status_code, 302)
        enr.refresh_from_db()
        self.assertEqual(enr.fourth_subject, self.sub_agr)


class BulkStudentEditTests(TestCase):
    def setUp(self):
        from core.models import School
        from academics.models import Subject

        self.school = School.objects.create(name="Bulk Edit School", slug="bulk-edit-school")
        self.admin = User.objects.create_user(
            username='admin_be', password='password123', role=User.Role.ADMIN, school=self.school
        )
        self.session = AcademicSession.objects.create(
            school=self.school,
            name="2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class9 = ClassLevel.objects.create(school=self.school, name="Class 9", numeric_order=9)
        self.sec9 = Section.objects.create(class_level=self.class9, name="A")

        self.sub_hm = Subject.objects.create(
            school=self.school, name="HIGHER MATHEMATICS", code="126", group="Science only", is_optional=True
        )
        self.sub_agr = Subject.objects.create(
            school=self.school, name="AGRICULTURE", code="134", group="Humanities and Business Studies only", is_optional=True
        )

        self.st1 = Student.objects.create(
            school=self.school, admission_number='BE-1', first_name='Hasan', last_name='Ali',
            gender='M', parent_name='Karim', parent_phone='01711111111', address='Dhaka'
        )
        self.st2 = Student.objects.create(
            school=self.school, admission_number='BE-2', first_name='Nila', last_name='Begum',
            gender='F', parent_name='Rahim', parent_phone='01722222222', address='Gazipur'
        )
        self.enr1 = StudentEnrollment.objects.create(
            student=self.st1, session=self.session, class_level=self.class9, section=self.sec9,
            roll_number=1, group='Science', fourth_subject=self.sub_hm
        )
        self.enr2 = StudentEnrollment.objects.create(
            student=self.st2, session=self.session, class_level=self.class9, section=self.sec9,
            roll_number=2, group='Science', fourth_subject=self.sub_hm
        )
        self.client.force_login(self.admin)

    def test_column_filter_updates_only_selected_columns(self):
        # GET with filtered columns
        res_get = self.client.get(reverse('bulk_student_edit'), {'cols': 'parent_phone,first_name'})
        self.assertEqual(res_get.status_code, 200)
        self.assertEqual(res_get.context['active_columns'], ['parent_phone', 'first_name'])
        self.assertContains(res_get, "Filter Columns to Edit")

        # POST editing ONLY parent_phone: other fields (first_name, group, roll_number) are preserved untouched
        res_post = self.client.post(reverse('bulk_student_edit'), {
            'filter_session': self.session.id,
            'filter_class_level': self.class9.id,
            'visible_columns': ['parent_phone'],
            'enrollment_id': [self.enr1.id, self.enr2.id],
            f'parent_phone_{self.enr1.id}': '01899999991',
            f'parent_phone_{self.enr2.id}': '01899999992',
        }, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.st1.refresh_from_db()
        self.st2.refresh_from_db()
        self.enr1.refresh_from_db()
        self.assertEqual(self.st1.parent_phone, '01899999991')
        self.assertEqual(self.st2.parent_phone, '01899999992')
        self.assertEqual(self.st1.first_name, 'Hasan')
        self.assertEqual(self.enr1.group, 'Science')
        self.assertEqual(self.enr1.fourth_subject, self.sub_hm)

    def test_bulk_edit_roll_swap_and_fourth_subject_and_photo(self):
        import io
        from PIL import Image
        from core.models import StoredMediaFile

        buf = io.BytesIO()
        Image.new('RGB', (60, 80), (10, 80, 150)).save(buf, format='PNG')
        photo = SimpleUploadedFile('bulk_p.png', buf.getvalue(), content_type='image/png')

        res = self.client.post(reverse('bulk_student_edit'), {
            'filter_session': self.session.id,
            'visible_columns': ['roll_number', 'group', 'fourth_subject', 'photo'],
            'enrollment_id': [self.enr1.id, self.enr2.id],
            f'roll_number_{self.enr1.id}': '2',
            f'roll_number_{self.enr2.id}': '1',
            f'group_{self.enr1.id}': 'Science',
            f'fourth_subject_{self.enr1.id}': str(self.sub_agr.id),
            f'group_{self.enr2.id}': 'Humanities',
            f'fourth_subject_{self.enr2.id}': '',
            f'photo_{self.enr1.id}': photo,
        }, follow=True)
        self.assertEqual(res.status_code, 200)

        self.enr1.refresh_from_db()
        self.enr2.refresh_from_db()
        self.st1.refresh_from_db()
        self.assertEqual(self.enr1.roll_number, 2)
        self.assertEqual(self.enr2.roll_number, 1)
        self.assertEqual(self.enr1.fourth_subject, self.sub_agr)
        self.assertEqual(self.enr2.group, 'Humanities')
        self.assertEqual(self.enr2.fourth_subject, self.sub_agr)
        self.assertTrue(bool(self.st1.photo))
        self.assertTrue(StoredMediaFile.objects.filter(name=self.st1.photo.name).exists())

    def test_bulk_edit_rejects_invalid_fourth_subject_and_unauthorized_student(self):
        # Humanities + Higher Maths must fail validation cleanly
        res_bad = self.client.post(reverse('bulk_student_edit'), {
            'filter_session': self.session.id,
            'visible_columns': ['group', 'fourth_subject'],
            'enrollment_id': [self.enr2.id],
            f'group_{self.enr2.id}': 'Humanities',
            f'fourth_subject_{self.enr2.id}': str(self.sub_hm.id),
        }, follow=True)
        self.assertEqual(res_bad.status_code, 200)
        self.enr2.refresh_from_db()
        self.assertEqual(self.enr2.group, 'Science')

        # Student user cannot access bulk_student_edit
        st_user = User.objects.create_user(
            username='stu_be', password='password123', role=User.Role.STUDENT, school=self.school
        )
        self.client.force_login(st_user)
        res_denied = self.client.get(reverse('bulk_student_edit'))
        self.assertEqual(res_denied.status_code, 302)

    def test_bulk_edit_accepts_large_class_over_1000_fields(self):
        # Create 78+ students (over 1,000 form fields when all columns are posted) -> must not 400 TooManyFieldsSent
        extra_enrs = [self.enr1, self.enr2]
        for idx in range(3, 82):
            st = Student.objects.create(
                school=self.school,
                admission_number=f'BE-{idx}',
                first_name=f'First{idx}',
                last_name=f'Last{idx}',
                gender='M',
                parent_name=f'Parent{idx}',
                parent_phone=f'0170000{idx:04d}',
                address='Dhaka'
            )
            enr = StudentEnrollment.objects.create(
                student=st,
                session=self.session,
                class_level=self.class9,
                section=self.sec9,
                roll_number=idx,
                group='Science',
                fourth_subject=self.sub_hm
            )
            extra_enrs.append(enr)

        post_data = {
            'filter_session': self.session.id,
            'visible_columns': ['roll_number', 'first_name', 'last_name', 'gender', 'religion',
                                'parent_name', 'parent_phone', 'parent_relation', 'address',
                                'blood_group', 'date_of_birth', 'privilege', 'parent_email', 'admission_number'],
            'enrollment_id': [e.id for e in extra_enrs],
        }
        for e in extra_enrs:
            st = e.student
            post_data[f'roll_number_{e.id}'] = str(e.roll_number)
            post_data[f'first_name_{e.id}'] = st.first_name
            post_data[f'last_name_{e.id}'] = st.last_name
            post_data[f'gender_{e.id}'] = st.gender
            post_data[f'religion_{e.id}'] = st.religion or ''
            post_data[f'parent_name_{e.id}'] = st.parent_name
            post_data[f'parent_phone_{e.id}'] = '01911111111' if e.roll_number == 81 else st.parent_phone
            post_data[f'parent_relation_{e.id}'] = st.parent_relation
            post_data[f'address_{e.id}'] = st.address
            post_data[f'blood_group_{e.id}'] = ''
            post_data[f'date_of_birth_{e.id}'] = ''
            post_data[f'privilege_{e.id}'] = st.privilege
            post_data[f'parent_email_{e.id}'] = ''
            post_data[f'admission_number_{e.id}'] = st.admission_number

        self.assertGreater(len(post_data), 1000)
        res = self.client.post(reverse('bulk_student_edit'), post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        last_st = extra_enrs[-1].student
        last_st.refresh_from_db()
        self.assertEqual(last_st.parent_phone, '01911111111')





