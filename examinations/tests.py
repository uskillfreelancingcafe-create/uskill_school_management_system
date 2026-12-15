import re
from datetime import date
from decimal import Decimal
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession, AcademicTerm
from academics.models import ClassLevel, Section, Subject
from students.models import Student, StudentEnrollment
from examinations.models import (
    GradeScale, Exam, ExamSubject, StudentMark,
    get_subject_order_priority, get_subject_religion_type,
    is_student_applicable_for_subject, is_student_applicable_for_subject_group,
    prepare_marksheet_marks, get_short_subject_name, get_tabulation_subject_short_name,
    get_tabulation_column_group, build_tabulation_columns,
    ensure_exam_subjects_for_class, get_student_marksheet_marks,
    compute_merit_sort_key, passing_student_merit_key, failing_student_merit_key,
    extract_bangla_1st_marks
)

User = get_user_model()

class ExaminationModelTests(TestCase):
    def setUp(self):
        # Setup grade scales
        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00, remark='Outstanding')
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00, remark='Very Good')
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=69.99, grade_point=3.00, remark='Good')
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00, remark='Fail')

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        self.subject = Subject.objects.create(name="Mathematics", code="MTH10")
        self.exam = Exam.objects.create(
            name="Annual Exam 2026",
            session=self.session,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 15)
        )
        self.exam_subject = ExamSubject.objects.create(
            exam=self.exam,
            class_level=self.class_level,
            subject=self.subject,
            full_marks=100.00,
            pass_marks=50.00
        )
        self.student = Student.objects.create(
            admission_number="ADM-EXAM-01",
            first_name="Isaac",
            last_name="Newton",
            gender="M",
            date_of_birth=date(2010, 1, 4),
            parent_name="Isaac Newton Sr",
            parent_phone="555-1643",
            address="Woolsthorpe Manor"
        )

    def test_student_mark_passing_grade_and_point(self):
        mark = StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=88.50
        )
        self.assertEqual(mark.percentage, 88.50)
        self.assertTrue(mark.is_passed)
        self.assertEqual(mark.get_grade(), 'A+')
        self.assertEqual(float(mark.get_grade_point()), 5.00)

    def test_student_mark_failing_grade(self):
        mark = StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=42.00
        )
        self.assertEqual(mark.percentage, 42.00)
        self.assertFalse(mark.is_passed)
        self.assertEqual(mark.get_grade(), 'F')
        self.assertEqual(float(mark.get_grade_point()), 0.00)

    def test_student_mark_absent(self):
        mark = StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=0.00,
            is_absent=True
        )
        self.assertFalse(mark.is_passed)
        self.assertEqual(mark.get_grade(), 'Absent')
        self.assertEqual(float(mark.get_grade_point()), 0.00)


class ExaminationViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_exam', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00)
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=79.99, grade_point=3.00)
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        self.section = Section.objects.create(class_level=self.class_level, name="A")
        self.subject = Subject.objects.create(name="Physics", code="PHY10", group="Science only")
        self.subject.classes.add(self.class_level)

        self.exam = Exam.objects.create(
            name="Mid-Term Exam",
            session=self.session,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 10),
            is_published=False
        )
        self.exam_subject = ExamSubject.objects.create(
            exam=self.exam,
            class_level=self.class_level,
            subject=self.subject,
            full_marks=100.00,
            pass_marks=50.00
        )
        self.student = Student.objects.create(
            admission_number="ADM-EXAM-02",
            first_name="Galileo",
            last_name="Galilei",
            gender="M",
            date_of_birth=date(2010, 2, 15),
            parent_name="Vincenzo Galilei",
            parent_phone="555-1564",
            address="Pisa, Italy"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1,
            group="Science"
        )

    def test_exam_list_and_toggle_publish(self):
        res = self.client.get(reverse('exam_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Mid-Term Exam")

        # Toggle publish
        toggle_url = reverse('toggle_publish_exam', args=[self.exam.id])
        toggle_res = self.client.post(toggle_url, follow=True)
        self.assertEqual(toggle_res.status_code, 200)
        self.exam.refresh_from_db()
        self.assertTrue(self.exam.is_published)

    def test_marks_entry_get_and_post(self):
        params = {
            'session': self.session.id,
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
            'subject': self.subject.id,
        }
        res_get = self.client.get(reverse('marks_entry'), params)
        self.assertEqual(res_get.status_code, 200)
        self.assertContains(res_get, "Galileo Galilei")

        # Save marks via POST
        post_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"
        post_data = {
            f'marks_{self.student.id}': '92.50',
            f'remarks_{self.student.id}': 'Top in class',
        }
        res_post = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)

        mark = StudentMark.objects.filter(exam_subject=self.exam_subject, student=self.student).first()
        self.assertIsNotNone(mark)
        self.assertEqual(float(mark.marks_obtained), 92.50)
        self.assertEqual(mark.remarks, 'Top in class')

    def test_separate_component_pass_fail_cq_mcq_practical(self):
        # Configure Physics: CQ 50 (pass 16.5), MCQ 25 (pass 8.25), Practical 25 (pass 8.25)
        self.exam_subject.has_cq = True
        self.exam_subject.cq_full_marks = 50.00
        self.exam_subject.cq_pass_marks = 16.50
        self.exam_subject.has_mcq = True
        self.exam_subject.mcq_full_marks = 25.00
        self.exam_subject.mcq_pass_marks = 8.25
        self.exam_subject.has_practical = True
        self.exam_subject.practical_full_marks = 25.00
        self.exam_subject.practical_pass_marks = 8.25
        self.exam_subject.full_marks = 100.00
        self.exam_subject.pass_marks = 33.00
        self.exam_subject.save()

        # Case A: Passes all components separately
        mark = StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            cq_marks=42.00,
            mcq_marks=20.00,
            practical_marks=22.00
        )
        self.assertEqual(float(mark.marks_obtained), 84.00)
        self.assertTrue(mark.is_passed)
        self.assertEqual(mark.get_grade(), 'A+')
        self.assertEqual(float(mark.get_grade_point()), 5.00)

        # Case B: High total (72/100) but fails practical (7 < 8.25) -> Must Fail (Grade F)
        mark.cq_marks = 45.00
        mark.mcq_marks = 20.00
        mark.practical_marks = 7.00 # FAILED practical
        mark.save()
        self.assertFalse(mark.is_passed)
        self.assertEqual(mark.get_grade(), 'F')
        self.assertEqual(float(mark.get_grade_point()), 0.00)
        self.assertIn("Failed Practical", mark.failure_reasons[0])

        # Case C: High practical & MCQ but fails CQ (15 < 16.5) -> Must Fail (Grade F)
        mark.cq_marks = 15.00 # FAILED CQ
        mark.mcq_marks = 22.00
        mark.practical_marks = 23.00
        mark.save()
        self.assertFalse(mark.is_passed)
        self.assertEqual(mark.get_grade(), 'F')
        self.assertEqual(float(mark.get_grade_point()), 0.00)
        self.assertIn("Failed CQ", mark.failure_reasons[0])

    def test_quick_mark_entry_single_ajax_save(self):
        post_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"
        ajax_data = {
            'action': 'save_single',
            'ajax': '1',
            'roll_number': 1,
            'cq_marks': '40.00',
            'mcq_marks': '20.00',
            'practical_marks': '20.00',
        }
        res = self.client.post(post_url, data=ajax_data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res.status_code, 200)
        json_res = res.json()
        self.assertTrue(json_res['success'])
        self.assertEqual(json_res['marks_obtained'], 80.0)
        self.assertEqual(json_res['grade'], 'A+')

    def test_quick_mark_entry_single_ajax_save_absent(self):
        post_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"
        ajax_data = {
            'action': 'save_single',
            'ajax': '1',
            'roll_number': 1,
            'is_absent': 'true',
            'cq_marks': '',
            'mcq_marks': '',
            'practical_marks': '',
        }
        res = self.client.post(post_url, data=ajax_data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res.status_code, 200)
        json_res = res.json()
        self.assertTrue(json_res['success'])
        self.assertTrue(json_res['is_absent'])
        self.assertEqual(json_res['grade'], 'Absent')

    def test_marks_entry_template_absent_navigation_and_selection(self):
        get_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"
        res = self.client.get(get_url)
        self.assertEqual(res.status_code, 200)
        content = res.content.decode('utf-8')
        self.assertIn('focusAndSelect', content)
        self.assertIn('attachSelectOnFocus', content)
        self.assertIn('cell-absent', content)
        # Ensure HUD returns focus to roll number field after each mark entry without blocking spinner or Leave site prompt
        self.assertIn('focusAndSelect(hudRollInput)', content)
        self.assertIn('processSaveQueue', content)
        self.assertIn('findNextRoll', content)
        self.assertNotIn('spinner-border spinner-border-sm me-1"></span> Saving...', content)
        self.assertNotIn("addEventListener('beforeunload'", content)
        self.assertIn('clearQuickMarksQueue', content)
        self.assertIn('flushQuickMarksQueue', content)

    def test_quick_mark_entry_max_marks_validation(self):
        self.exam_subject.has_cq = True
        self.exam_subject.cq_full_marks = 50.00
        self.exam_subject.save()

        post_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"
        ajax_data = {
            'action': 'save_single',
            'ajax': '1',
            'roll_number': 1,
            'cq_marks': '65.00', # Exceeds 50
        }
        res = self.client.post(post_url, data=ajax_data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res.status_code, 400)
        json_res = res.json()
        self.assertFalse(json_res['success'])
        self.assertIn("exceeds full marks", json_res['error'])

    def test_bulk_mark_entry_grid_validation(self):
        self.exam_subject.has_cq = True
        self.exam_subject.cq_full_marks = 50.00
        self.exam_subject.has_mcq = True
        self.exam_subject.mcq_full_marks = 25.00
        self.exam_subject.has_practical = True
        self.exam_subject.practical_full_marks = 25.00
        self.exam_subject.save()

        post_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"

        # 1. Bulk save with CQ exceeding 50.00
        bad_cq_data = {
            f'cq_{self.student.id}': '55.00', # Exceeds 50
            f'mcq_{self.student.id}': '20.00',
            f'practical_{self.student.id}': '20.00',
        }
        res_bad_cq = self.client.post(post_url, data=bad_cq_data, follow=True)
        self.assertEqual(res_bad_cq.status_code, 200)
        # Verify mark was not created
        mark = StudentMark.objects.filter(exam_subject=self.exam_subject, student=self.student).first()
        self.assertIsNone(mark)
        # Message should contain error info
        messages_list = list(res_bad_cq.context['messages'])
        self.assertTrue(any('exceeds full marks' in str(m) for m in messages_list))

        # 2. Bulk save with negative mark
        bad_neg_data = {
            f'cq_{self.student.id}': '40.00',
            f'mcq_{self.student.id}': '-5.00', # Negative
            f'practical_{self.student.id}': '20.00',
        }
        res_bad_neg = self.client.post(post_url, data=bad_neg_data, follow=True)
        self.assertEqual(res_bad_neg.status_code, 200)
        mark = StudentMark.objects.filter(exam_subject=self.exam_subject, student=self.student).first()
        self.assertIsNone(mark)

        # 3. Bulk save via AJAX with MCQ exceeding 25.00
        bad_ajax_data = {
            f'cq_{self.student.id}': '40.00',
            f'mcq_{self.student.id}': '30.00', # Exceeds 25
            f'practical_{self.student.id}': '20.00',
        }
        res_bad_ajax = self.client.post(post_url, data=bad_ajax_data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(res_bad_ajax.status_code, 400)
        json_bad = res_bad_ajax.json()
        self.assertFalse(json_bad['success'])
        self.assertIn('MCQ marks (30.00) exceeds full marks (25.00)', json_bad['error'])

        # 4. Valid bulk save saves properly
        valid_data = {
            f'cq_{self.student.id}': '45.00',
            f'mcq_{self.student.id}': '20.00',
            f'practical_{self.student.id}': '22.00',
        }
        res_valid = self.client.post(post_url, data=valid_data, follow=True)
        self.assertEqual(res_valid.status_code, 200)
        mark = StudentMark.objects.filter(exam_subject=self.exam_subject, student=self.student).first()
        self.assertIsNotNone(mark)
        self.assertEqual(float(mark.cq_marks), 45.00)
        self.assertEqual(float(mark.mcq_marks), 20.00)
        self.assertEqual(float(mark.practical_marks), 22.00)
        self.assertEqual(float(mark.marks_obtained), 87.00)

    def test_marks_entry_template_validation_features(self):
        self.exam_subject.has_cq = True
        self.exam_subject.cq_full_marks = 70.00
        self.exam_subject.save()
        get_url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}&subject={self.subject.id}"
        res = self.client.get(get_url)
        self.assertEqual(res.status_code, 200)
        content = res.content.decode('utf-8')
        self.assertIn('validateMarkInput', content)
        self.assertIn('bulkMarksForm', content)
        self.assertIn('data-max="70.00"', content)
        self.assertIn('is-invalid', content)


    def test_report_card_view(self):
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=95.00
        )
        url = reverse('report_card', args=[self.student.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/report_card.html')
        self.assertContains(res, "Galileo Galilei")
        self.assertContains(res, "Mid-Term Exam")
        self.assertContains(res, "95")
        self.assertContains(res, "5.00") # GPA
        self.assertContains(res, "Back to Tabulation Sheet")
        self.assertNotContains(res, "Back to Student Profile")

    def test_tabulation_sheet_and_export_csv(self):
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=85.00
        )
        params = {
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
        }
        res_tab = self.client.get(reverse('tabulation_sheet'), params)
        self.assertEqual(res_tab.status_code, 200)
        self.assertContains(res_tab, "Galileo Galilei")
        self.assertContains(res_tab, "85")

        # Verify View Results button is wrapped in mb-3 for alignment with crispy fields
        html_tab = res_tab.content.decode('utf-8')
        self.assertRegex(html_tab, r'<div class="mb-3">\s*<button type="submit"[^>]*>\s*<i[^>]*></i>\s*View Results')

        # Export CSV
        res_csv = self.client.get(reverse('export_tabulation_csv'), params)
        self.assertEqual(res_csv.status_code, 200)
        self.assertEqual(res_csv['Content-Type'], 'text/csv')
        content = res_csv.content.decode('utf-8')
        self.assertIn("Galileo Galilei", content)
        self.assertIn("85.0", content)

    def test_tabulation_sheet_print_layout_and_landscape_styling(self):
        """
        Verify that tabulation_sheet.html includes print styles for A4 landscape,
        compact print statistics bar, official signature blocks, column sizing classes,
        and excludes non-printable elements like summary stat cards and action buttons.
        """
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=88.00
        )
        params = {
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id,
        }
        res = self.client.get(reverse('tabulation_sheet'), params)
        self.assertEqual(res.status_code, 200)
        html = res.content.decode('utf-8')

        # 1. Landscape A4 Page setup
        self.assertIn("size: A4 landscape;", html)
        self.assertIn("@media print", html)

        # 2. Print-specific header stats bar and signature rows
        self.assertIn("print-stats-bar", html)
        self.assertIn("print-signatures-row", html)
        self.assertIn("Class Teacher", html)
        self.assertIn("Head of Examinations / Committee", html)
        self.assertIn("Principal / Headmaster", html)

        # 3. Non-printable summary cards and control buttons
        self.assertIn("no-print", html)
        self.assertIn("btn-outline-dark", html)
        self.assertIn('onclick="window.print()"', html)

        # 4. Printable table column classes and cell padding all around
        self.assertIn("col-rank", html)
        self.assertIn("col-roll", html)
        self.assertIn("col-name", html)
        self.assertIn("padding-left: 6px", html)
        self.assertIn("col-adm", html)
        self.assertIn("col-sub", html)
        self.assertIn("col-tot", html)
        self.assertIn("Marks cells padding all around in print", html)
        self.assertIn("col-pct", html)
        self.assertIn("col-gpa", html)
        self.assertIn("col-grd", html)
        self.assertIn("col-stat", html)
        self.assertIn("col-action", html)

    def test_numeric_nctb_subject_codes_handling(self):
        """
        Verify that official 3-digit NCTB subject codes (101, 102, 107, 108, 109,
        150, 154, 111, 112, 126, 136, 137, 138) are correctly handled across
        combined subject detection, religion classification, ordering, and tabulation column grouping.
        """
        from examinations.models import (
            get_combined_subject_type,
            get_subject_religion_type,
            get_subject_order_priority,
            get_short_subject_name,
            get_tabulation_subject_short_name,
            get_tabulation_column_group,
        )

        # 1. Combined subject detection
        self.assertEqual(get_combined_subject_type('101', 'BANGLA 1ST PAPER'), ('BANGLA', 1))
        self.assertEqual(get_combined_subject_type('102', 'BANGLA 2ND PAPER'), ('BANGLA', 2))
        self.assertEqual(get_combined_subject_type('102J', 'BANGLA 2ND PAPER'), ('BANGLA', 2))
        self.assertEqual(get_combined_subject_type('107', 'ENGLISH 1ST PAPER'), ('ENGLISH', 1))
        self.assertEqual(get_combined_subject_type('108', 'ENGLISH 2ND PAPER'), ('ENGLISH', 2))
        self.assertEqual(get_combined_subject_type('108J', 'ENGLISH 2ND PAPER'), ('ENGLISH', 2))

        # 2. Religion classification
        class MockSub:
            def __init__(self, name, code, group=""):
                self.name = name
                self.code = code
                self.group = group

        sub_isl = MockSub('ISLAM AND MORAL EDUCATION', '111', 'Islam only')
        sub_hin = MockSub('HINDU RELIGION AND MORAL EDUCATION', '112', 'Hindu only')
        self.assertEqual(get_subject_religion_type(sub_isl), 'islam')
        self.assertEqual(get_subject_religion_type(sub_hin), 'hindu')

        # 3. Subject order priority
        sub_ban1 = MockSub('BANGLA 1ST PAPER', '101')
        sub_eng1 = MockSub('ENGLISH 1ST PAPER', '107')
        sub_math = MockSub('MATHEMATICS', '109')
        sub_hmath = MockSub('HIGHER MATHEMATICS', '126')
        sub_phy = MockSub('PHYSICS', '136')
        sub_bgs = MockSub('BANGLADESH AND GLOBAL STUDIES', '150')
        sub_ict = MockSub('INFORMATION AND COMMUNICATION TECHNOLOGY (ICT)', '154')

        self.assertEqual(get_subject_order_priority(sub_ban1)[0], 1)
        self.assertEqual(get_subject_order_priority(sub_eng1)[0], 2)
        self.assertEqual(get_subject_order_priority(sub_math)[:2], (3, 1))
        self.assertEqual(get_subject_order_priority(sub_hmath)[:2], (3, 2))
        self.assertEqual(get_subject_order_priority(sub_isl)[0], 4)
        self.assertEqual(get_subject_order_priority(sub_phy)[0], 5)
        self.assertEqual(get_subject_order_priority(sub_bgs)[0], 6)
        self.assertEqual(get_subject_order_priority(sub_ict)[0], 8)

        # 4. Tabulation shortened names
        self.assertEqual(get_tabulation_subject_short_name(sub_phy), 'Phy')
        self.assertEqual(get_tabulation_subject_short_name(MockSub('CHEMISTRY', '137')), 'Chem')
        self.assertEqual(get_tabulation_subject_short_name(MockSub('BIOLOGY', '138')), 'Bio')
        self.assertEqual(get_tabulation_subject_short_name(sub_hmath), 'H.Math')
        self.assertEqual(get_tabulation_subject_short_name(sub_bgs), 'BGDS')
        self.assertEqual(get_tabulation_subject_short_name(sub_ict), 'ICT')
        self.assertEqual(get_tabulation_subject_short_name(sub_isl), 'Islam')
        self.assertEqual(get_tabulation_subject_short_name(sub_hin), 'Hindu')
        self.assertEqual(get_tabulation_subject_short_name(sub_ban1), 'Ban 1st')
        self.assertEqual(get_tabulation_subject_short_name(MockSub('BANGLA 2ND PAPER', '102')), 'Ban 2nd')
        self.assertEqual(get_tabulation_subject_short_name(sub_eng1), 'Eng 1st')
        self.assertEqual(get_tabulation_subject_short_name(MockSub('ENGLISH 2ND PAPER', '108')), 'Eng 2nd')
        self.assertEqual(get_tabulation_subject_short_name(sub_math), 'Math')

        # 5. Tabulation column grouping in senior classes
        senior_cl = self.class_level
        self.assertEqual(get_tabulation_column_group(sub_isl, senior_cl)[0], 'RELIGION')
        self.assertEqual(get_tabulation_column_group(sub_hin, senior_cl)[0], 'RELIGION')
        self.assertEqual(get_tabulation_column_group(sub_bgs, senior_cl)[0], 'SCI_BGDS')
        self.assertEqual(get_tabulation_column_group(sub_phy, senior_cl)[0], 'PHY_HIS_ACC')
        self.assertEqual(get_tabulation_column_group(MockSub('CHEMISTRY', '137'), senior_cl)[0], 'CHE_GEO_FIN')
        self.assertEqual(get_tabulation_column_group(MockSub('BIOLOGY', '138'), senior_cl)[0], 'BIO_CIV_BUE')
        self.assertEqual(get_tabulation_column_group(sub_hmath, senior_cl)[0], 'HMATH_AGR')

    def test_report_card_pdf_view(self):
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.student,
            marks_obtained=95.00
        )
        url = reverse('report_card_pdf', args=[self.student.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertIn(f"report_card_{self.student.admission_number}", res['Content-Disposition'])
        self.assertTrue(res.content.startswith(b'%PDF-'))
        self.assertGreater(len(res.content), 1000)

    def test_exam_list_has_custom_create_exam_link(self):
        res = self.client.get(reverse('exam_list'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/exam_list.html')
        self.assertContains(res, reverse('exam_create'))
        self.assertNotContains(res, '/admin/examinations/exam/add/')

    def test_exam_create_get(self):
        res = self.client.get(reverse('exam_create'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/exam_form.html')
        self.assertContains(res, 'Create New Examination')

    def test_exam_create_post_success(self):
        post_data = {
            'name': 'Final Term Exam 2026',
            'session': self.session.id,
            'start_date': '2026-11-20',
            'end_date': '2026-12-05',
            'is_published': False,
        }
        res = self.client.post(reverse('exam_create'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/exam_list.html')
        self.assertContains(res, 'Final Term Exam 2026')
        new_exam = Exam.objects.filter(name='Final Term Exam 2026').first()
        self.assertIsNotNone(new_exam)
        self.assertEqual(new_exam.session, self.session)

    def test_exam_create_post_invalid_dates(self):
        post_data = {
            'name': 'Invalid Date Exam',
            'session': self.session.id,
            'start_date': '2026-12-10',
            'end_date': '2026-12-01', # End before start
        }
        res = self.client.post(reverse('exam_create'), data=post_data)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/exam_form.html')
        self.assertFormError(res.context['form'], 'end_date', 'End date cannot be earlier than start date.')
        self.assertFalse(Exam.objects.filter(name='Invalid Date Exam').exists())

    def test_exam_edit_get_and_post(self):
        # GET
        res_get = self.client.get(reverse('exam_edit', args=[self.exam.id]))
        self.assertEqual(res_get.status_code, 200)
        self.assertTemplateUsed(res_get, 'examinations/exam_form.html')
        self.assertContains(res_get, self.exam.name)

        # POST
        post_data = {
            'name': 'Mid-Term Exam (Updated)',
            'session': self.session.id,
            'start_date': '2026-06-01',
            'end_date': '2026-06-15',
            'is_published': True,
        }
        res_post = self.client.post(reverse('exam_edit', args=[self.exam.id]), data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.exam.refresh_from_db()
        self.assertEqual(self.exam.name, 'Mid-Term Exam (Updated)')
        self.assertTrue(self.exam.is_published)

    def test_exam_delete_post(self):
        temp_exam = Exam.objects.create(
            name="Temporary Exam",
            session=self.session,
            start_date=date(2026, 8, 1),
            end_date=date(2026, 8, 10)
        )
        url = reverse('exam_delete', args=[temp_exam.id])
        res = self.client.post(url, follow=True)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(Exam.objects.filter(id=temp_exam.id).exists())

    def test_marks_filter_form_filters_subjects_by_class(self):
        from examinations.forms import MarksFilterForm
        grade6 = ClassLevel.objects.create(name="Grade 6", numeric_order=6)
        sub_general_science = Subject.objects.create(name="General Science", code="GSCI06")
        sub_general_science.classes.add(grade6)

        # Form with Grade 10: offers Physics, does NOT offer General Science
        form_g10 = MarksFilterForm(data={'class_level': self.class_level.id})
        g10_subjects = list(form_g10.fields['subject'].queryset)
        self.assertIn(self.subject, g10_subjects)
        self.assertNotIn(sub_general_science, g10_subjects)

        # Form with Grade 6: offers General Science, does NOT offer Physics
        form_g6 = MarksFilterForm(data={'class_level': grade6.id})
        g6_subjects = list(form_g6.fields['subject'].queryset)
        self.assertIn(sub_general_science, g6_subjects)
        self.assertNotIn(self.subject, g6_subjects)

    def test_marks_filter_form_rejects_invalid_subject_for_class(self):
        from examinations.forms import MarksFilterForm
        grade6 = ClassLevel.objects.create(name="Grade 6", numeric_order=6)
        sub_general_science = Subject.objects.create(name="General Science", code="GSCI06")
        sub_general_science.classes.add(grade6)

        # Attempt to submit Physics (Grade 10 subject) for Grade 6
        invalid_data = {
            'session': self.session.id,
            'exam': self.exam.id,
            'class_level': grade6.id,
            'subject': self.subject.id, # Physics is invalid for Grade 6
        }
        form = MarksFilterForm(data=invalid_data)
        self.assertFalse(form.is_valid())
        self.assertIn('subject', form.errors)

    def test_marks_entry_context_contains_filter_mappings(self):
        res = self.client.get(reverse('marks_entry'))
        self.assertEqual(res.status_code, 200)
        self.assertIn('class_subjects_json', res.context)
        self.assertIn('class_sections_json', res.context)
        self.assertIn('session_exams_json', res.context)

    def test_api_class_subjects_endpoint(self):
        grade6 = ClassLevel.objects.create(name="Grade 6", numeric_order=6)
        sub_general_science = Subject.objects.create(name="General Science", code="GSCI06")
        sub_general_science.classes.add(grade6)

        url = f"{reverse('api_class_subjects')}?class_level={grade6.id}"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertIn('subjects', data)
        sub_ids = [s['id'] for s in data['subjects']]
        self.assertIn(sub_general_science.id, sub_ids)
        self.assertNotIn(self.subject.id, sub_ids)

    def test_marks_filter_form_filters_by_group(self):
        from examinations.forms import MarksFilterForm
        sub_accounting = Subject.objects.create(name="Accounting", code="ACC10", group="Business Studies only")
        sub_accounting.classes.add(self.class_level)

        sub_history = Subject.objects.create(name="History", code="HIS10", group="Humanities only")
        sub_history.classes.add(self.class_level)

        sub_math = Subject.objects.create(name="General Math", code="MTH10", group="General")
        sub_math.classes.add(self.class_level)

        # 1. Filter by Science
        form_sci = MarksFilterForm(data={'class_level': self.class_level.id, 'group': 'Science'})
        sci_subs = list(form_sci.fields['subject'].queryset)
        self.assertIn(self.subject, sci_subs) # Physics
        self.assertIn(sub_math, sci_subs) # General compulsory
        self.assertNotIn(sub_accounting, sci_subs) # Accounting excluded
        self.assertNotIn(sub_history, sci_subs) # History excluded

        # 2. Filter by Business Studies
        form_bus = MarksFilterForm(data={'class_level': self.class_level.id, 'group': 'Business Studies'})
        bus_subs = list(form_bus.fields['subject'].queryset)
        self.assertIn(sub_accounting, bus_subs)
        self.assertIn(sub_math, bus_subs)
        self.assertNotIn(self.subject, bus_subs) # Physics excluded
        self.assertNotIn(sub_history, bus_subs) # History excluded

        # 3. Filter by Humanities
        form_hum = MarksFilterForm(data={'class_level': self.class_level.id, 'group': 'Humanities'})
        hum_subs = list(form_hum.fields['subject'].queryset)
        self.assertIn(sub_history, hum_subs)
        self.assertIn(sub_math, hum_subs)
        self.assertNotIn(self.subject, hum_subs)
        self.assertNotIn(sub_accounting, hum_subs)

        # 4. Rejection when submitting subject not matching group
        invalid_post = {
            'session': self.session.id,
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'group': 'Science',
            'subject': sub_accounting.id,
        }
        form_inv = MarksFilterForm(data=invalid_post)
        self.assertFalse(form_inv.is_valid())
        self.assertIn('subject', form_inv.errors)

    def test_api_class_subjects_with_group_filter(self):
        sub_accounting = Subject.objects.create(name="Accounting", code="ACC10B", group="Business Studies only")
        sub_accounting.classes.add(self.class_level)

        url = f"{reverse('api_class_subjects')}?class_level={self.class_level.id}&group=Business Studies"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data['has_groups'])
        self.assertEqual(data['group'], 'Business Studies')
        sub_ids = [s['id'] for s in data['subjects']]
        self.assertIn(sub_accounting.id, sub_ids)
        self.assertNotIn(self.subject.id, sub_ids) # Physics excluded

    def test_groups_restricted_exclusively_to_grades_9_and_10(self):
        from examinations.forms import MarksFilterForm

        # 1. Verify ClassLevel.has_groups property
        grade6 = ClassLevel.objects.create(name="Grade 6 Junior", numeric_order=6)
        grade7 = ClassLevel.objects.create(name="Grade 7 Junior", numeric_order=7)
        grade8 = ClassLevel.objects.create(name="Grade 8 Junior", numeric_order=8)
        grade9 = ClassLevel.objects.create(name="Grade 9 Senior", numeric_order=9)
        grade10 = ClassLevel.objects.create(name="Grade 10 Senior", numeric_order=10)

        self.assertFalse(grade6.has_groups)
        self.assertFalse(grade7.has_groups)
        self.assertFalse(grade8.has_groups)
        self.assertTrue(grade9.has_groups)
        self.assertTrue(grade10.has_groups)

        # 2. Form behavior for junior grades (Grade 6)
        sub_accounting_jr = Subject.objects.create(name="Junior Commerce", code="JCOM6", group="Business Studies only")
        sub_accounting_jr.classes.add(grade6)

        sub_sci_jr = Subject.objects.create(name="Junior Science", code="JSCI6", group="Science only")
        sub_sci_jr.classes.add(grade6)

        form_jr = MarksFilterForm(data={'class_level': grade6.id, 'group': 'Science'})
        self.assertTrue(form_jr.fields['group'].widget.attrs.get('disabled'))
        jr_subs = list(form_jr.fields['subject'].queryset)
        # For junior grades, group filtering is NOT applied, both subjects remain available
        self.assertIn(sub_accounting_jr, jr_subs)
        self.assertIn(sub_sci_jr, jr_subs)

        # 3. Clean validation for junior grades ignores group and does not raise validation error
        valid_jr_post = {
            'session': self.session.id,
            'exam': self.exam.id,
            'class_level': grade6.id,
            'group': 'Science', # Even if sent, it gets cleared
            'subject': sub_accounting_jr.id,
        }
        form_jr_valid = MarksFilterForm(data=valid_jr_post)
        self.assertTrue(form_jr_valid.is_valid(), form_jr_valid.errors)
        self.assertEqual(form_jr_valid.cleaned_data['group'], '')

        # 4. API endpoint behavior for junior grades
        url_jr = f"{reverse('api_class_subjects')}?class_level={grade6.id}&group=Science"
        res_jr = self.client.get(url_jr)
        self.assertEqual(res_jr.status_code, 200)
        data_jr = res_jr.json()
        self.assertFalse(data_jr['has_groups'])
        self.assertEqual(data_jr['group'], '')
        jr_api_sub_ids = [s['id'] for s in data_jr['subjects']]
        self.assertIn(sub_accounting_jr.id, jr_api_sub_ids)
        self.assertIn(sub_sci_jr.id, jr_api_sub_ids)

        # 5. marks_entry context includes classes_with_groups_json
        res_marks = self.client.get(reverse('marks_entry'))
        self.assertEqual(res_marks.status_code, 200)
        self.assertIn('classes_with_groups_json', res_marks.context)
        import json
        classes_with_groups = json.loads(res_marks.context['classes_with_groups_json'])
        self.assertIn(self.class_level.id, classes_with_groups) # numeric_order=10
        self.assertIn(grade9.id, classes_with_groups)
        self.assertIn(grade10.id, classes_with_groups)
        self.assertNotIn(grade6.id, classes_with_groups)
        self.assertNotIn(grade7.id, classes_with_groups)
        self.assertNotIn(grade8.id, classes_with_groups)

    def test_junior_cq_mcq_passes_not_mandatory_while_senior_remains_mandatory(self):
        grade6 = ClassLevel.objects.create(name="Class 6 Test", numeric_order=6)
        grade10 = ClassLevel.objects.create(name="Class 10 Test", numeric_order=10)

        sub_math = Subject.objects.create(
            name="Mathematics Junior",
            code="MATH_JR",
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )

        es_jr = ExamSubject.objects.create(
            exam=self.exam, class_level=grade6, subject=sub_math,
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )
        es_sr = ExamSubject.objects.create(
            exam=self.exam, class_level=grade10, subject=sub_math,
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )

        # Student scores CQ=15 (failed CQ < 23) and MCQ=25 (passed MCQ), Total=40 >= 33
        mark_jr = StudentMark.objects.create(
            exam_subject=es_jr, student=self.student,
            cq_marks=15.00, mcq_marks=25.00
        )
        # For junior class (Grade 6), separate CQ/MCQ pass is NOT mandatory -> Must PASS
        self.assertTrue(mark_jr.is_passed)
        self.assertNotEqual(mark_jr.get_grade(), 'F')
        self.assertGreater(float(mark_jr.get_grade_point()), 0.00)
        self.assertEqual(mark_jr.failure_reasons, [])

        # For senior class (Grade 10), separate CQ pass IS mandatory -> Must FAIL
        mark_sr = StudentMark.objects.create(
            exam_subject=es_sr, student=self.student,
            cq_marks=15.00, mcq_marks=25.00
        )
        self.assertFalse(mark_sr.is_passed)
        self.assertEqual(mark_sr.get_grade(), 'F')
        self.assertEqual(float(mark_sr.get_grade_point()), 0.00)
        self.assertIn("Failed CQ", mark_sr.failure_reasons[0])

    def test_junior_bangla_combined_pass_and_fail(self):
        grade7 = ClassLevel.objects.create(name="Class 7 Test", numeric_order=7)

        sub_b1 = Subject.objects.create(
            name="BANGLA 1ST PAPER", code="BAN101_T",
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )
        sub_b2 = Subject.objects.create(
            name="BANGLA 2ND PAPER", code="BAN102J_T",
            has_cq=True, cq_full_marks=35.00, cq_pass_marks=12.00,
            has_mcq=True, mcq_full_marks=15.00, mcq_pass_marks=5.00,
            full_marks=50.00, pass_marks=17.00
        )

        es_b1 = ExamSubject.objects.create(
            exam=self.exam, class_level=grade7, subject=sub_b1,
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )
        es_b2 = ExamSubject.objects.create(
            exam=self.exam, class_level=grade7, subject=sub_b2,
            has_cq=True, cq_full_marks=35.00, cq_pass_marks=12.00,
            has_mcq=True, mcq_full_marks=15.00, mcq_pass_marks=5.00,
            full_marks=50.00, pass_marks=17.00
        )

        # Student 1: Bangla 1st = 30 (fails individual 33), Bangla 2nd = 25
        # Total = 55 >= 50.00 -> Both must PASS combined
        mark1_b1 = StudentMark.objects.create(
            exam_subject=es_b1, student=self.student,
            cq_marks=20.00, mcq_marks=10.00
        )
        mark1_b2 = StudentMark.objects.create(
            exam_subject=es_b2, student=self.student,
            cq_marks=15.00, mcq_marks=10.00
        )

        self.assertTrue(mark1_b1.is_passed)
        self.assertTrue(mark1_b2.is_passed)
        self.assertEqual(mark1_b1.percentage, 36.67) # 55 / 150 * 100
        self.assertEqual(mark1_b2.percentage, 36.67)
        self.assertNotEqual(mark1_b1.get_grade(), 'F')
        self.assertNotEqual(mark1_b2.get_grade(), 'F')
        self.assertGreater(float(mark1_b1.get_grade_point()), 0.00)
        self.assertGreater(float(mark1_b2.get_grade_point()), 0.00)
        self.assertEqual(mark1_b1.failure_reasons, [])

        # Student 2: Bangla 1st = 30, Bangla 2nd = 10
        # Total = 40 < 50.00 -> Both must FAIL combined
        student2 = Student.objects.create(
            admission_number="ADM-EXAM-03", first_name="Albert", last_name="Einstein",
            gender="M", date_of_birth=date(2011, 3, 14),
            parent_name="Hermann Einstein", parent_phone="555-1879"
        )
        mark2_b1 = StudentMark.objects.create(
            exam_subject=es_b1, student=student2,
            cq_marks=20.00, mcq_marks=10.00
        )
        mark2_b2 = StudentMark.objects.create(
            exam_subject=es_b2, student=student2,
            cq_marks=5.00, mcq_marks=5.00
        )

        self.assertFalse(mark2_b1.is_passed)
        self.assertFalse(mark2_b2.is_passed)
        self.assertEqual(mark2_b1.get_grade(), 'F')
        self.assertEqual(mark2_b2.get_grade(), 'F')
        self.assertEqual(float(mark2_b1.get_grade_point()), 0.00)
        self.assertIn("Failed Combined Bangla", mark2_b1.failure_reasons[0])
        self.assertIn("Failed Combined Bangla", mark2_b2.failure_reasons[0])

    def test_bangla_combined_total_cq_mcq_unhalved_and_halved_rounded_total(self):
        """
        Verify that for combined Bangla papers:
        - Total CQ is the direct sum (CQ1 + CQ2), NOT divided by 2.
        - Total MCQ is the direct sum (MCQ1 + MCQ2), NOT divided by 2.
        - Only the total marks are divided by 2 and rounded up (math.ceil).
        - Grade and GradePoint reflect the rounded-up total marks on 100-mark scale.
        """
        import math
        grade9 = ClassLevel.objects.create(name="Class 9 Test Combined", numeric_order=9)

        sub_b1 = Subject.objects.create(
            name="BANGLA 1ST PAPER", code="101_TC",
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )
        sub_b2 = Subject.objects.create(
            name="BANGLA 2ND PAPER", code="102_TC",
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )

        es_b1 = ExamSubject.objects.create(
            exam=self.exam, class_level=grade9, subject=sub_b1,
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )
        es_b2 = ExamSubject.objects.create(
            exam=self.exam, class_level=grade9, subject=sub_b2,
            has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00,
            full_marks=100.00, pass_marks=33.00
        )

        # Paper 1: CQ 63.00, MCQ 28.20 -> Total 91.20
        # Paper 2: CQ 60.00, MCQ 27.00 -> Total 87.00
        m1 = StudentMark.objects.create(
            exam_subject=es_b1, student=self.student,
            cq_marks=Decimal('63.00'), mcq_marks=Decimal('28.20')
        )
        m2 = StudentMark.objects.create(
            exam_subject=es_b2, student=self.student,
            cq_marks=Decimal('60.00'), mcq_marks=Decimal('27.00')
        )

        ctx = m1.get_combined_context()
        self.assertIsNotNone(ctx)

        # 1. Total CQ must NOT be divided by two: 63.00 + 60.00 = 123.00
        self.assertEqual(ctx['combined_cq'], Decimal('123.00'))
        self.assertEqual(m1.combined_cq, Decimal('123.00'))
        self.assertEqual(m2.combined_cq, Decimal('123.00'))

        # 2. Total MCQ must NOT be divided by two: 28.20 + 27.00 = 55.20
        self.assertEqual(ctx['combined_mcq'], Decimal('55.20'))
        self.assertEqual(m1.combined_mcq, Decimal('55.20'))
        self.assertEqual(m2.combined_mcq, Decimal('55.20'))

        # 3. Only total marks are divided by 2 and rounded up:
        # Total score = 91.20 + 87.00 = 178.20
        # Halved = 178.20 / 2 = 89.10 -> math.ceil = 90
        expected_total_halved = Decimal(str(math.ceil(float(Decimal('178.20')) / 2.0)))
        self.assertEqual(expected_total_halved, Decimal('90'))
        self.assertEqual(ctx['combined_total_halved'], Decimal('90'))
        self.assertEqual(m1.combined_total_halved, Decimal('90'))

        # 4. Grade is resolved from the 100-mark normalized total (90 -> A+, GP 5.00)
        self.assertEqual(ctx['grade'], 'A+')
        self.assertEqual(ctx['grade_point'], Decimal('5.00'))
        self.assertEqual(m1.get_grade(), 'A+')
        self.assertEqual(m1.get_grade_point(), Decimal('5.00'))

        # Test odd total rounding up: e.g. combined score = 159 -> 159 / 2 = 79.5 -> ceil = 80 (A+)
        m1.cq_marks = Decimal('55.00')
        m1.mcq_marks = Decimal('25.00') # 80.00
        m1.save()
        m2.cq_marks = Decimal('54.00')
        m2.mcq_marks = Decimal('25.00') # 79.00
        m2.save()
        # Clear cached context
        m1._combined_cache = None
        m2._combined_cache = None

        ctx_odd = m1.get_combined_context()
        # Total CQ = 55 + 54 = 109.00 (NOT divided by 2)
        self.assertEqual(ctx_odd['combined_cq'], Decimal('109.00'))
        # Total MCQ = 25 + 25 = 50.00 (NOT divided by 2)
        self.assertEqual(ctx_odd['combined_mcq'], Decimal('50.00'))
        # Total = 80 + 79 = 159 -> 159 / 2 = 79.5 -> rounded up to 80
        self.assertEqual(ctx_odd['combined_total_halved'], Decimal('80'))
        self.assertEqual(ctx_odd['grade'], 'A+')
        self.assertEqual(ctx_odd['grade_point'], Decimal('5.00'))

    def test_junior_english_combined_pass(self):
        grade8 = ClassLevel.objects.create(name="Class 8 Test", numeric_order=8)

        sub_e1 = Subject.objects.create(
            name="ENGLISH 1ST PAPER", code="ENG101_T",
            has_cq=True, cq_full_marks=100.00, cq_pass_marks=33.00,
            has_mcq=False, mcq_full_marks=0.00, mcq_pass_marks=0.00,
            full_marks=100.00, pass_marks=33.00
        )
        sub_e2 = Subject.objects.create(
            name="ENGLISH 2ND PAPER", code="ENG102J_T",
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=False, mcq_full_marks=0.00, mcq_pass_marks=0.00,
            full_marks=50.00, pass_marks=17.00
        )

        es_e1 = ExamSubject.objects.create(
            exam=self.exam, class_level=grade8, subject=sub_e1,
            has_cq=True, cq_full_marks=100.00, cq_pass_marks=33.00,
            has_mcq=False, mcq_full_marks=0.00, mcq_pass_marks=0.00,
            full_marks=100.00, pass_marks=33.00
        )
        es_e2 = ExamSubject.objects.create(
            exam=self.exam, class_level=grade8, subject=sub_e2,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=False, mcq_full_marks=0.00, mcq_pass_marks=0.00,
            full_marks=50.00, pass_marks=17.00
        )

        # 50 in 1st Paper + 35 in 2nd Paper = 85 / 150 = 56.67%
        mark_e1 = StudentMark.objects.create(
            exam_subject=es_e1, student=self.student, marks_obtained=50.00
        )
        mark_e2 = StudentMark.objects.create(
            exam_subject=es_e2, student=self.student, marks_obtained=35.00
        )

        self.assertTrue(mark_e1.is_passed)
        self.assertTrue(mark_e2.is_passed)
        self.assertEqual(mark_e1.percentage, 56.67)
        self.assertEqual(mark_e2.percentage, 56.67)
        self.assertEqual(mark_e1.get_grade(), 'B')
        self.assertEqual(mark_e2.get_grade(), 'B')
        self.assertEqual(float(mark_e1.get_grade_point()), 3.00)

    def test_junior_gpa_deduplicates_combined_subjects_in_report_card(self):
        grade6 = ClassLevel.objects.create(name="Class 6 GPA Test", numeric_order=6)
        sec = Section.objects.create(class_level=grade6, name="A")
        jr_student = Student.objects.create(
            admission_number="ADM-JR-01", first_name="Junior", last_name="Student",
            gender="M", date_of_birth=date(2012, 1, 1),
            parent_name="Parent", parent_phone="555-0000"
        )
        enr = StudentEnrollment.objects.create(
            student=jr_student, session=self.session, class_level=grade6, section=sec, roll_number=10
        )

        sub_b1 = Subject.objects.create(name="BANGLA 1ST PAPER", code="BAN101_G", full_marks=100.00, pass_marks=33.00)
        sub_b2 = Subject.objects.create(name="BANGLA 2ND PAPER", code="BAN102J_G", full_marks=50.00, pass_marks=17.00)
        sub_m = Subject.objects.create(name="MATHEMATICS", code="MATH_G", full_marks=100.00, pass_marks=33.00)

        es_b1 = ExamSubject.objects.create(exam=self.exam, class_level=grade6, subject=sub_b1, full_marks=100.00, pass_marks=33.00)
        es_b2 = ExamSubject.objects.create(exam=self.exam, class_level=grade6, subject=sub_b2, full_marks=50.00, pass_marks=17.00)
        es_m = ExamSubject.objects.create(exam=self.exam, class_level=grade6, subject=sub_m, full_marks=100.00, pass_marks=33.00)

        # Bangla 1st: 70, Bangla 2nd: 35 -> Combined 105 / 150 = 70.0% -> GradeScale 'A' / GP 4.00
        # Math: 85 -> GradeScale 'A+' / GP 5.00
        StudentMark.objects.create(exam_subject=es_b1, student=jr_student, marks_obtained=70.00)
        StudentMark.objects.create(exam_subject=es_b2, student=jr_student, marks_obtained=35.00)
        StudentMark.objects.create(exam_subject=es_m, student=jr_student, marks_obtained=85.00)

        url = reverse('report_card', args=[jr_student.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        # With test grade scale (A+=5.0 for >=80%, B=3.0 for 50-79.99%):
        # Bangla (70%) -> GP 3.00, Math (85%) -> GP 5.00
        # GPA must be averaged over 2 unique curriculum subjects: (3.00 + 5.00) / 2 = 4.00
        # (If Bangla were not deduplicated, it would be (3.00 + 3.00 + 5.00) / 3 = 3.67)
        self.assertEqual(res.context['gpa'], 4.00)
        self.assertContains(res, "Combined Bangla")

    def test_junior_grade_6_to_8_combined_bangla_and_english_150_marks_logic(self):
        """
        Verify that for junior classes (Grade 6 to 8):
        - Bangla 1st (100) + Bangla 2nd (50) is evaluated as a combined 150-mark paper.
        - Percentage is calculated strictly on the total 150 marks:
          e.g. 60 (Bangla 1st) + 30 (Bangla 2nd) = 90 / 150 -> 60.00%.
        - English 1st (100) + English 2nd (50) is evaluated as a combined 150-mark paper:
          e.g. 80 (English 1st) + 40 (English 2nd) = 120 / 150 -> 80.00% (A+).
        - Pass threshold is 50.00 (33% of 150, rounded up).
        - In GPA calculation, combined papers count as 1 curriculum subject each.
        """
        grade7 = ClassLevel.objects.create(name="Class 7", numeric_order=7)
        sec7 = Section.objects.create(class_level=grade7, name="A")
        std7 = Student.objects.create(
            admission_number="ADM-G7-01", first_name="Rahim", last_name="Uddin",
            gender="M", date_of_birth=date(2013, 5, 5),
            parent_name="Parent R", parent_phone="01700000001"
        )
        StudentEnrollment.objects.create(
            student=std7, session=self.session, class_level=grade7, section=sec7, roll_number=1
        )

        # Fetch or create NCTB junior subjects
        sub_ban1, _ = Subject.objects.get_or_create(code="BAN101", defaults={"name": "BANGLA 1ST PAPER", "full_marks": 100.00, "pass_marks": 33.00})
        sub_ban2, _ = Subject.objects.get_or_create(code="BAN102J", defaults={"name": "BANGLA 2ND PAPER", "full_marks": 50.00, "pass_marks": 17.00})
        sub_eng1, _ = Subject.objects.get_or_create(code="ENG101", defaults={"name": "ENGLISH 1ST PAPER", "full_marks": 100.00, "pass_marks": 33.00})
        sub_eng2, _ = Subject.objects.get_or_create(code="ENG102J", defaults={"name": "ENGLISH 2ND PAPER", "full_marks": 50.00, "pass_marks": 17.00})
        sub_math, _ = Subject.objects.get_or_create(code="MATH101", defaults={"name": "MATHEMATICS", "full_marks": 100.00, "pass_marks": 33.00})

        es_b1 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_ban1, full_marks=100.00, pass_marks=33.00)
        es_b2 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_ban2, full_marks=50.00, pass_marks=17.00)
        es_e1 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_eng1, full_marks=100.00, pass_marks=33.00)
        es_e2 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_eng2, full_marks=50.00, pass_marks=17.00)
        es_m = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_math, full_marks=100.00, pass_marks=33.00)

        # Marks entry:
        # Bangla: 60/100 + 30/50 = 90 / 150 = 60.00% -> Grade B / GP 3.00
        # English: 80/100 + 40/50 = 120 / 150 = 80.00% -> Grade A+ / GP 5.00
        # Math: 85/100 = 85.00% -> Grade A+ / GP 5.00
        m_b1 = StudentMark.objects.create(exam_subject=es_b1, student=std7, marks_obtained=60.00)
        m_b2 = StudentMark.objects.create(exam_subject=es_b2, student=std7, marks_obtained=30.00)
        m_e1 = StudentMark.objects.create(exam_subject=es_e1, student=std7, marks_obtained=80.00)
        m_e2 = StudentMark.objects.create(exam_subject=es_e2, student=std7, marks_obtained=40.00)
        m_m = StudentMark.objects.create(exam_subject=es_m, student=std7, marks_obtained=85.00)

        # Verify combined context on StudentMark
        ctx_b = m_b1.get_combined_context()
        self.assertIsNotNone(ctx_b)
        self.assertEqual(ctx_b['combined_score'], Decimal('90.00'))
        self.assertEqual(ctx_b['combined_full'], Decimal('150.00'))
        self.assertEqual(ctx_b['combined_pass'], Decimal('50.00'))
        self.assertEqual(ctx_b['percentage'], 60.00) # (90/150)*100
        self.assertTrue(ctx_b['is_passed'])
        self.assertEqual(m_b1.percentage, 60.00)
        self.assertEqual(m_b2.percentage, 60.00)

        ctx_e = m_e1.get_combined_context()
        self.assertIsNotNone(ctx_e)
        self.assertEqual(ctx_e['combined_score'], Decimal('120.00'))
        self.assertEqual(ctx_e['combined_full'], Decimal('150.00'))
        self.assertEqual(ctx_e['percentage'], 80.00) # (120/150)*100
        self.assertEqual(ctx_e['grade'], 'A+')
        self.assertEqual(ctx_e['grade_point'], Decimal('5.00'))

        # Report card view assertions:
        url = reverse('report_card', args=[std7.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        # 3 unique curriculum subjects: Bangla (3.00) + English (5.00) + Math (5.00) = 13.00 / 3 = 4.33
        self.assertEqual(res.context['gpa'], 4.33)
        # In test setUp, grade scales are A+ (5.0), B (3.0), F (0.0). Since 4.33 < 5.0, it maps to 'B'
        self.assertEqual(res.context['overall_grade'], 'B')
        self.assertTrue(res.context['all_passed'])

        # Check template displays combined note and 150-mark base
        self.assertContains(res, "Combined Bangla (90/150)")
        self.assertContains(res, "Combined English (120/150)")

    def test_report_card_shows_cq_mcq_practical_and_total_grade(self):
        """
        Verify that report_card web view displays:
        - CQ marks (Written)
        - MCQ marks
        - Practical marks
        - Total Marks Obtained
        - Letter Grade and Grade Point per subject
        - Grand Total Obtained and Overall GPA
        - Overall Total Grade (A+, A, etc.)
        """
        self.exam_subject.delete()
        self.class_level.offered_subjects.clear()
        phy_sub = Subject.objects.create(
            name="PHYSICS", code="PHY_TEST",
            full_marks=100.00, pass_marks=33.00,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=True, mcq_full_marks=25.00, mcq_pass_marks=8.00,
            has_practical=True, practical_full_marks=25.00, practical_pass_marks=8.00
        )
        phy_sub.classes.add(self.class_level)
        phy_es = ExamSubject.objects.create(
            exam=self.exam, class_level=self.class_level, subject=phy_sub,
            full_marks=100.00, pass_marks=33.00,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=True, mcq_full_marks=25.00, mcq_pass_marks=8.00,
            has_practical=True, practical_full_marks=25.00, practical_pass_marks=8.00
        )
        StudentMark.objects.create(
            exam_subject=phy_es,
            student=self.student,
            cq_marks=42.00,
            mcq_marks=20.00,
            practical_marks=22.00
        )

        url = reverse('report_card', args=[self.student.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/report_card.html')

        # Check breakdown columns exist in output
        self.assertContains(res, "CQ / Written")
        self.assertContains(res, "MCQ")
        self.assertContains(res, "Practical")
        self.assertContains(res, "42")   # CQ obtained
        self.assertContains(res, "20")   # MCQ obtained
        self.assertContains(res, "22")   # Practical obtained
        self.assertContains(res, "84")   # Total marks obtained
        self.assertContains(res, "Letter Grade")
        self.assertContains(res, "Grade Point")
        self.assertContains(res, "Total Grade")
        self.assertContains(res, "PASSED")

        # Context assertions
        self.assertEqual(res.context['total_cq_obtained'], Decimal('42.00'))
        self.assertEqual(res.context['total_mcq_obtained'], Decimal('20.00'))
        self.assertEqual(res.context['total_practical_obtained'], Decimal('22.00'))
        self.assertEqual(res.context['total_obtained'], Decimal('84.00'))
        self.assertEqual(res.context['overall_grade'], 'A+')
        self.assertEqual(res.context['gpa'], 5.00)

    def test_report_card_pdf_contains_component_marks(self):
        """
        Verify that report_card_pdf generates valid PDF bytes containing
        component breakdown table headers and values.
        """
        chem_sub = Subject.objects.create(
            name="CHEMISTRY", code="CHE_TEST",
            full_marks=100.00, pass_marks=33.00,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=True, mcq_full_marks=25.00, mcq_pass_marks=8.00,
            has_practical=True, practical_full_marks=25.00, practical_pass_marks=8.00
        )
        chem_es = ExamSubject.objects.create(
            exam=self.exam, class_level=self.class_level, subject=chem_sub,
            full_marks=100.00, pass_marks=33.00,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=True, mcq_full_marks=25.00, mcq_pass_marks=8.00,
            has_practical=True, practical_full_marks=25.00, practical_pass_marks=8.00
        )
        StudentMark.objects.create(
            exam_subject=chem_es,
            student=self.student,
            cq_marks=40.00,
            mcq_marks=21.00,
            practical_marks=23.00
        )

        url = reverse('report_card_pdf', args=[self.student.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        self.assertTrue(res.content.startswith(b'%PDF-'))
        self.assertGreater(len(res.content), 2000)
        pdf_pages = len(re.findall(rb'/Type\s*/Page\b', res.content))
        self.assertEqual(pdf_pages, 1, "Report card PDF must fit strictly on 1 vertical page.")

    def test_tabulation_sheet_detailed_components_and_ranking(self):
        """
        Verify tabulation_sheet view calculates component breakdown,
        ranks students properly, and provides grade distribution.
        """
        student2 = Student.objects.create(
            admission_number="ADM-RANK-02", first_name="Isaac", last_name="Newton",
            gender="M", date_of_birth=date(2010, 2, 2),
            parent_name="Parent 2", parent_phone="555-0002"
        )
        StudentEnrollment.objects.create(
            student=student2, session=self.session, class_level=self.class_level, section=self.section, roll_number=2, group="Science"
        )

        StudentMark.objects.create(
            exam_subject=self.exam_subject, student=self.student,
            cq_marks=60.00, mcq_marks=25.00, practical_marks=0.00
        )
        StudentMark.objects.create(
            exam_subject=self.exam_subject, student=student2,
            cq_marks=45.00, mcq_marks=15.00, practical_marks=0.00
        )

        # Student 3 with no marks entered (incomplete/unmarked)
        student3 = Student.objects.create(
            admission_number="ADM-RANK-03", first_name="Johannes", last_name="Kepler",
            gender="M", date_of_birth=date(2010, 3, 3),
            parent_name="Parent 3", parent_phone="555-0003"
        )
        StudentEnrollment.objects.create(
            student=student3, session=self.session, class_level=self.class_level, section=self.section, roll_number=3, group="Science"
        )

        params = {'exam': self.exam.id, 'class_level': self.class_level.id, 'section': self.section.id}
        res = self.client.get(reverse('tabulation_sheet'), params)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/tabulation_sheet.html')

        rows = res.context['student_rows']
        self.assertEqual(len(rows), 3)
        # Student 1 (Galileo, 85 marks, A+) is ranked 1
        galileo_row = next(r for r in rows if r['student'].id == self.student.id)
        newton_row = next(r for r in rows if r['student'].id == student2.id)
        kepler_row = next(r for r in rows if r['student'].id == student3.id)
        self.assertEqual(galileo_row['rank'], 1)
        self.assertEqual(newton_row['rank'], 2)
        self.assertEqual(kepler_row['rank'], '-')
        self.assertFalse(kepler_row['is_passed'])
        self.assertEqual(kepler_row['overall_grade'], 'F')
        self.assertEqual(galileo_row['overall_grade'], 'A+')

        # Average GPA should calculate without TypeError when students with no marks are present
        self.assertIn('avg_gpa', res.context['stats'])
        self.assertEqual(res.context['stats']['avg_gpa'], 2.67)

        # Grade distribution check
        self.assertIn('grade_distribution', res.context['stats'])

    def test_export_tabulation_csv_with_components(self):
        """
        Verify export_tabulation_csv outputs CQ, MCQ, Practical, GP, Total Grade, and Merit Rank columns.
        """
        StudentMark.objects.create(
            exam_subject=self.exam_subject, student=self.student,
            cq_marks=55.00, mcq_marks=25.00, practical_marks=0.00
        )
        params = {'exam': self.exam.id, 'class_level': self.class_level.id, 'section': self.section.id}
        res = self.client.get(reverse('export_tabulation_csv'), params)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv')

        content = res.content.decode('utf-8')
        self.assertIn("Merit Rank", content)
        self.assertIn("Total Obtained", content)
        self.assertIn("Galileo Galilei", content)
        self.assertIn("80.0", content)

    def test_result_sheet_view_and_export_csv(self):
        """
        Verify result_sheet gazette view and export_result_sheet_csv work seamlessly.
        """
        StudentMark.objects.create(
            exam_subject=self.exam_subject, student=self.student,
            cq_marks=65.00, mcq_marks=28.00, practical_marks=0.00
        )

        params = {'exam': self.exam.id, 'class_level': self.class_level.id, 'section': self.section.id}
        res = self.client.get(reverse('result_sheet'), params)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/result_sheet.html')
        self.assertContains(res, "Official Result Gazette")
        self.assertContains(res, "Galileo Galilei")
        self.assertContains(res, "93.0")
        self.assertContains(res, "PASSED")
        # Passed student has no verbose "Passed All Subjects" text
        self.assertNotContains(res, "Passed All Subjects")

        # Create a second student who fails 2 subjects
        failed_student = Student.objects.create(
            admission_number="ADM-FAIL-RS", first_name="Failed", last_name="Two",
            gender="M", date_of_birth=date(2010, 1, 1),
            parent_name="Parent F", parent_phone="555-0005"
        )
        StudentEnrollment.objects.create(
            student=failed_student, session=self.session, class_level=self.class_level,
            section=self.section, roll_number=2, group="Science"
        )
        # Create second subject
        sub2 = Subject.objects.create(
            name="SCIENCE TEST", code="SCI_TEST", full_marks=100.00, pass_marks=33.00
        )
        es2 = ExamSubject.objects.create(
            exam=self.exam, class_level=self.class_level, subject=sub2,
            full_marks=100.00, pass_marks=33.00
        )
        # Pass Galileo in second subject too
        StudentMark.objects.create(exam_subject=es2, student=self.student, marks_obtained=80.00)
        # Fail both subjects for failed_student
        StudentMark.objects.create(exam_subject=self.exam_subject, student=failed_student, marks_obtained=20.00)
        StudentMark.objects.create(exam_subject=es2, student=failed_student, marks_obtained=15.00)

        res2 = self.client.get(reverse('result_sheet'), params)
        self.assertEqual(res2.status_code, 200)
        # Check failed number F2 is rendered in the Remarks/Failed In column
        self.assertContains(res2, "F2")
        self.assertContains(res2, "FAILED")
        self.assertNotContains(res2, "Passed All Subjects")

        # Test CSV export
        res_csv = self.client.get(reverse('export_result_sheet_csv'), params)
        self.assertEqual(res_csv.status_code, 200)
        self.assertEqual(res_csv['Content-Type'], 'text/csv')
        csv_content = res_csv.content.decode('utf-8')
        self.assertIn("Merit Rank", csv_content)
        self.assertIn("Galileo Galilei", csv_content)
        self.assertIn("173.0", csv_content)
        self.assertIn("PASSED", csv_content)
        self.assertIn("F2", csv_content)

    def test_batch_report_cards_and_tabulation_subject_summaries(self):
        """
        Verify that:
        1. batch_report_cards renders all student marksheets in one view with page breaks
        2. tabulation_sheet includes subject_summaries (highest, average, pass/fail count)
        3. result_sheet and tabulation sheet render top merit medals
        """
        StudentMark.objects.create(
            exam_subject=self.exam_subject, student=self.student,
            cq_marks=65.00, mcq_marks=28.00, practical_marks=0.00
        )

        # 1. Batch report cards view
        batch_url = reverse('batch_report_cards', args=[self.exam.id, self.class_level.id])
        res_batch = self.client.get(f"{batch_url}?section={self.section.id}")
        self.assertEqual(res_batch.status_code, 200)
        self.assertTemplateUsed(res_batch, 'examinations/batch_report_cards.html')
        self.assertContains(res_batch, "Batch Marksheets")
        self.assertContains(res_batch, "Galileo Galilei")
        self.assertContains(res_batch, "page-break")

        # 2. Tabulation sheet subject summaries & medal
        tab_url = reverse('tabulation_sheet')
        res_tab = self.client.get(tab_url, {'exam': self.exam.id, 'class_level': self.class_level.id, 'section': self.section.id})
        self.assertEqual(res_tab.status_code, 200)
        self.assertIn('subject_summaries', res_tab.context)
        self.assertTrue(len(res_tab.context['subject_summaries']) > 0)
        self.assertContains(res_tab, "Highest")
        self.assertContains(res_tab, "#1 🥇")

        # 3. Result sheet top rank medal
        rs_url = reverse('result_sheet')
        res_rs = self.client.get(rs_url, {'exam': self.exam.id, 'class_level': self.class_level.id, 'section': self.section.id})
        self.assertEqual(res_rs.status_code, 200)
        self.assertContains(res_rs, "#1 🥇")

    def test_failed_student_total_grade_and_status(self):
        """
        Verify that a student who fails CQ receives overall status FAILED and Grade F.
        """
        senior_class = ClassLevel.objects.create(name="Class 10 Fail Test", numeric_order=10)
        sec = Section.objects.create(class_level=senior_class, name="A")
        fail_student = Student.objects.create(
            admission_number="ADM-FAIL-01", first_name="Failed", last_name="Student",
            gender="M", date_of_birth=date(2010, 1, 1),
            parent_name="Parent F", parent_phone="555-0005"
        )
        enr = StudentEnrollment.objects.create(
            student=fail_student, session=self.session, class_level=senior_class, section=sec, roll_number=5
        )
        math_sub = Subject.objects.create(
            name="HIGHER MATH", code="HMATH_F", full_marks=100.00, pass_marks=33.00,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=True, mcq_full_marks=25.00, mcq_pass_marks=8.00,
            has_practical=True, practical_full_marks=25.00, practical_pass_marks=8.00
        )
        math_es = ExamSubject.objects.create(
            exam=self.exam, class_level=senior_class, subject=math_sub,
            full_marks=100.00, pass_marks=33.00,
            has_cq=True, cq_full_marks=50.00, cq_pass_marks=17.00,
            has_mcq=True, mcq_full_marks=25.00, mcq_pass_marks=8.00,
            has_practical=True, practical_full_marks=25.00, practical_pass_marks=8.00
        )
        # CQ 10 < 17 -> Fails CQ!
        StudentMark.objects.create(
            exam_subject=math_es, student=fail_student,
            cq_marks=10.00, mcq_marks=20.00, practical_marks=20.00
        )

        url = reverse('report_card', args=[fail_student.id, self.exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.context['all_passed'])
        self.assertEqual(res.context['overall_grade'], 'F')
        self.assertContains(res, "FAILED")

    def test_report_card_single_page_vertical_layout(self):
        """
        Verify that both HTML print stylesheet and PDF generator format the marksheet
        in vertical portrait A4 and compact it to strictly fit onto 1 single page.
        """
        # 1. Verify HTML print stylesheet contains vertical A4 portrait directives
        html_url = reverse('report_card', args=[self.student.id, self.exam.id])
        html_res = self.client.get(html_url)
        self.assertEqual(html_res.status_code, 200)
        self.assertContains(html_res, "size: A4 portrait;")
        self.assertContains(html_res, "page-break-inside: avoid")
        self.assertContains(html_res, "page-break-after: avoid")
        self.assertContains(html_res, "marksheet-card")
        self.assertContains(html_res, "marksheet-table")
        self.assertContains(html_res, "summary-card")
        self.assertContains(html_res, "signature-row")

        # 2. Verify PDF generation with a heavy curriculum load (14 subjects)
        multi_student = Student.objects.create(
            admission_number="ADM-PAGETEST", first_name="Tariq", last_name="Rahman",
            gender="M", date_of_birth=date(2009, 5, 10),
            parent_name="Parent Rahman", parent_phone="01700000000"
        )
        StudentEnrollment.objects.create(
            student=multi_student, session=self.session,
            class_level=self.class_level, section=self.section, roll_number=50
        )
        # Create 14 subjects with marks
        for i in range(14):
            subj, _ = Subject.objects.get_or_create(
                code=f"SUBJ_P{i+1}",
                defaults={
                    "name": f"Secondary Subject {i+1}",
                    "full_marks": Decimal("100.00"),
                    "pass_marks": Decimal("33.00"),
                    "has_cq": True, "cq_full_marks": Decimal("70.00"), "cq_pass_marks": Decimal("23.00"),
                    "has_mcq": True, "mcq_full_marks": Decimal("30.00"), "mcq_pass_marks": Decimal("10.00"),
                }
            )
            es, _ = ExamSubject.objects.get_or_create(
                exam=self.exam, class_level=self.class_level, subject=subj,
                defaults={
                    "full_marks": Decimal("100.00"), "pass_marks": Decimal("33.00"),
                    "has_cq": True, "cq_full_marks": Decimal("70.00"), "cq_pass_marks": Decimal("23.00"),
                    "has_mcq": True, "mcq_full_marks": Decimal("30.00"), "mcq_pass_marks": Decimal("10.00"),
                }
            )
            StudentMark.objects.create(
                exam_subject=es, student=multi_student,
                cq_marks=Decimal("55.00"), mcq_marks=Decimal("25.00")
            )

        pdf_url = reverse('report_card_pdf', args=[multi_student.id, self.exam.id])
        pdf_res = self.client.get(pdf_url)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res['Content-Type'], 'application/pdf')
        
        pdf_pages = len(re.findall(rb'/Type\s*/Page\b', pdf_res.content))
        self.assertEqual(pdf_pages, 1, f"Report card PDF for 14 subjects must generate exactly 1 page, got {pdf_pages}")

        # 3. Verify HTML print output with Chrome headless fits on exactly 1 page
        chrome_bin = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        import os, subprocess
        if os.path.exists(chrome_bin):
            tmp_html = "/tmp/test_single_page_verify.html"
            tmp_pdf = "/tmp/test_single_page_verify.pdf"
            with open(tmp_html, "w", encoding="utf-8") as f:
                f.write(html_res.content.decode("utf-8"))
            cmd = [
                chrome_bin,
                "--headless",
                "--disable-gpu",
                "--no-pdf-header-footer",
                f"--print-to-pdf={tmp_pdf}",
                tmp_html
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            with open(tmp_pdf, "rb") as f:
                chrome_pages = len(re.findall(rb"/Type\s*/Page\b", f.read()))
            self.assertEqual(chrome_pages, 1, f"Web print output in Chrome must fit onto exactly 1 page, got {chrome_pages}")

    def test_merged_grades_rows_for_bangla_and_english_papers(self):
        """
        Verify that in Marksheet (both HTML report card and PDF),
        the grades rows (Letter Grade, Grade Point, Status) for Bangla and English
        companion papers are merged across the two rows (rowspan=2 in HTML and SPAN in PDF).
        """
        grade7 = ClassLevel.objects.create(name="Class 7 Merge Test", numeric_order=7)
        sec7 = Section.objects.create(class_level=grade7, name="A")
        std_m = Student.objects.create(
            admission_number="ADM-MERGE-01", first_name="Sadia", last_name="Afrin",
            gender="F", date_of_birth=date(2013, 3, 15),
            parent_name="Parent Afrin", parent_phone="01711223344"
        )
        StudentEnrollment.objects.create(
            student=std_m, session=self.session, class_level=grade7, section=sec7, roll_number=5
        )

        sub_b1 = Subject.objects.create(name="BANGLA 1ST PAPER", code="BAN101_M", full_marks=100.00, pass_marks=33.00)
        sub_b2 = Subject.objects.create(name="BANGLA 2ND PAPER", code="BAN102J_M", full_marks=50.00, pass_marks=17.00)
        sub_e1 = Subject.objects.create(name="ENGLISH 1ST PAPER", code="ENG101_M", full_marks=100.00, pass_marks=33.00)
        sub_e2 = Subject.objects.create(name="ENGLISH 2ND PAPER", code="ENG102J_M", full_marks=50.00, pass_marks=17.00)
        sub_math = Subject.objects.create(name="MATHEMATICS", code="MTH_M", full_marks=100.00, pass_marks=33.00)

        es_b1 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_b1, full_marks=100.00, pass_marks=33.00)
        es_b2 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_b2, full_marks=50.00, pass_marks=17.00)
        es_e1 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_e1, full_marks=100.00, pass_marks=33.00)
        es_e2 = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_e2, full_marks=50.00, pass_marks=17.00)
        es_m = ExamSubject.objects.create(exam=self.exam, class_level=grade7, subject=sub_math, full_marks=100.00, pass_marks=33.00)

        # Marks
        StudentMark.objects.create(exam_subject=es_b1, student=std_m, marks_obtained=70.00)
        StudentMark.objects.create(exam_subject=es_b2, student=std_m, marks_obtained=35.00)
        StudentMark.objects.create(exam_subject=es_e1, student=std_m, marks_obtained=80.00)
        StudentMark.objects.create(exam_subject=es_e2, student=std_m, marks_obtained=40.00)
        StudentMark.objects.create(exam_subject=es_m, student=std_m, marks_obtained=95.00)

        # 1. Verify HTML Report Card
        html_url = reverse('report_card', args=[std_m.id, self.exam.id])
        res = self.client.get(html_url)
        self.assertEqual(res.status_code, 200)

        marks = res.context['marks']
        self.assertEqual(len(marks), 5)

        # Verify spanning metadata
        b1_mark = next(m for m in marks if m.exam_subject.subject.code == 'BAN101_M')
        b2_mark = next(m for m in marks if m.exam_subject.subject.code == 'BAN102J_M')
        e1_mark = next(m for m in marks if m.exam_subject.subject.code == 'ENG101_M')
        e2_mark = next(m for m in marks if m.exam_subject.subject.code == 'ENG102J_M')
        m_mark = next(m for m in marks if m.exam_subject.subject.code == 'MTH_M')

        self.assertTrue(b1_mark.is_combined_head)
        self.assertFalse(b1_mark.is_combined_companion)
        self.assertEqual(b1_mark.combined_rowspan, 2)

        self.assertFalse(b2_mark.is_combined_head)
        self.assertTrue(b2_mark.is_combined_companion)
        self.assertEqual(b2_mark.combined_rowspan, 0)

        self.assertTrue(e1_mark.is_combined_head)
        self.assertFalse(e1_mark.is_combined_companion)
        self.assertEqual(e1_mark.combined_rowspan, 2)

        self.assertFalse(e2_mark.is_combined_head)
        self.assertTrue(e2_mark.is_combined_companion)
        self.assertEqual(e2_mark.combined_rowspan, 0)

        self.assertFalse(m_mark.is_combined_head)
        self.assertFalse(m_mark.is_combined_companion)
        self.assertEqual(m_mark.combined_rowspan, 1)

        # Check HTML contains rowspan="2" for both Bangla and English grade rows
        html_content = res.content.decode('utf-8')
        rowspan_count = html_content.count('rowspan="2"')
        # 3 columns (Grade, GP, Status) * 2 combined pairs (Bangla, English) = 6 rowspan="2" occurrences in marks table
        # plus the 6 rowspan="2" occurrences in table thead = at least 12
        self.assertGreaterEqual(rowspan_count, 12)
        self.assertIn("Combined Bangla", html_content)
        self.assertIn("Combined English", html_content)

        # 2. Verify PDF generation executes without error and generates 1 portrait page
        pdf_url = reverse('report_card_pdf', args=[std_m.id, self.exam.id])
        pdf_res = self.client.get(pdf_url)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res['Content-Type'], 'application/pdf')
        pdf_pages = len(re.findall(rb'/Type\s*/Page\b', pdf_res.content))
        self.assertEqual(pdf_pages, 1)


class SubjectSortingAndReligionFilteringTests(TestCase):
    """
    Tests for canonical NCTB subject sorting order:
    Bangla, English, Maths, Religion, Science, Bangladesh and global studies, Arts and Crafts, ICT.
    And student religion-based filtering (Islam for Muslim, Hindu for Hindu, etc.).
    """
    def setUp(self):
        self.user = User.objects.create_superuser(username="admin_sort", password="password", email="admin_sort@example.com")
        self.client = Client()
        self.client.login(username="admin_sort", password="password")

        # Standard grade scale
        for g, min_s, max_s, gp in [
            ('A+', 80, 100, 5.00), ('A', 70, 79.99, 4.00), ('A-', 60, 69.99, 3.50),
            ('B', 50, 59.99, 3.00), ('C', 40, 49.99, 2.00), ('D', 33, 39.99, 1.00),
            ('F', 0, 32.99, 0.00)
        ]:
            GradeScale.objects.create(grade_name=g, min_score=Decimal(str(min_s)), max_score=Decimal(str(max_s)), grade_point=Decimal(str(gp)))

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        self.section = Section.objects.create(name="A", class_level=self.class_level)
        self.exam = Exam.objects.create(
            name="Final Examination 2026",
            session=self.session,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 20)
        )

        # Canonical subjects
        def make_sub(code, name, **kwargs):
            s, _ = Subject.objects.update_or_create(code=code, defaults={'name': name, **kwargs})
            return s

        self.sub_b1 = make_sub(code="BAN101", name="Bangla 1st Paper")
        self.sub_b2 = make_sub(code="BAN102J", name="Bangla 2nd Paper")
        self.sub_e1 = make_sub(code="ENG101", name="English 1st Paper")
        self.sub_e2 = make_sub(code="ENG102J", name="English 2nd Paper")
        self.sub_math = make_sub(code="MTH101", name="Mathematics")
        self.sub_isl = make_sub(code="ISL101", name="Islam and Morality Education")
        self.sub_hin = make_sub(code="HIN101", name="Hindu and Morality Education")
        self.sub_sci = make_sub(code="SCI101", name="General Science")
        self.sub_bgs = make_sub(code="BGS101", name="Bangladesh and Global Studies")
        self.sub_art = make_sub(code="ART101", name="Arts and Crafts")
        self.sub_ict = make_sub(code="ICT101", name="Information and Communication Technology")

        # Students: one Muslim, one Hindu, one without religion set
        self.muslim_student = Student.objects.create(
            admission_number="ADM-MUSLIM-01",
            first_name="Rahim",
            last_name="Uddin",
            gender="M",
            religion="Islam",
            date_of_birth=date(2011, 5, 10),
            parent_name="Parent Uddin",
            parent_phone="01700000001",
        )
        self.enr_muslim = StudentEnrollment.objects.create(
            student=self.muslim_student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1
        )

        self.hindu_student = Student.objects.create(
            admission_number="ADM-HINDU-01",
            first_name="Anik",
            last_name="Roy",
            gender="M",
            religion="Hinduism",
            date_of_birth=date(2011, 6, 12),
            parent_name="Parent Roy",
            parent_phone="01700000002",
        )
        self.enr_hindu = StudentEnrollment.objects.create(
            student=self.hindu_student,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=2
        )

    def test_canonical_subject_sorting_order(self):
        """
        Verify subjects are sorted in the exact requested order:
        Bangla, English, Maths, Religion, Science, Bangladesh and global studies, Arts and Crafts, ICT.
        Specifically verify Bangladesh and Global Studies does NOT precede English or Maths.
        """
        shuffled = [
            self.sub_ict, self.sub_art, self.sub_bgs, self.sub_sci,
            self.sub_hin, self.sub_isl, self.sub_math,
            self.sub_e2, self.sub_e1, self.sub_b2, self.sub_b1
        ]
        sorted_subs = sorted(shuffled, key=get_subject_order_priority)

        expected_names = [
            "Bangla 1st Paper",
            "Bangla 2nd Paper",
            "English 1st Paper",
            "English 2nd Paper",
            "Mathematics",
            "Islam and Morality Education",
            "Hindu and Morality Education",
            "General Science",
            "Bangladesh and Global Studies",
            "Arts and Crafts",
            "Information and Communication Technology"
        ]
        actual_names = [s.name for s in sorted_subs]
        self.assertEqual(actual_names, expected_names)

    def test_student_religion_applicability(self):
        """
        Test that is_student_applicable_for_subject accurately identifies applicability:
        - Islam is applicable for Islam/Muslim students, not for Hindu.
        - Hindu is applicable for Hindu students, not for Muslim.
        - General subjects are applicable for all students.
        - If religion is unset, all subjects remain applicable.
        """
        self.assertEqual(get_subject_religion_type(self.sub_isl), 'islam')
        self.assertEqual(get_subject_religion_type(self.sub_hin), 'hindu')
        self.assertIsNone(get_subject_religion_type(self.sub_math))
        self.assertIsNone(get_subject_religion_type(self.sub_bgs))

        # Muslim student
        self.assertTrue(is_student_applicable_for_subject(self.muslim_student, self.sub_isl))
        self.assertFalse(is_student_applicable_for_subject(self.muslim_student, self.sub_hin))
        self.assertTrue(is_student_applicable_for_subject(self.muslim_student, self.sub_math))

        # Hindu student
        self.assertTrue(is_student_applicable_for_subject(self.hindu_student, self.sub_hin))
        self.assertFalse(is_student_applicable_for_subject(self.hindu_student, self.sub_isl))
        self.assertTrue(is_student_applicable_for_subject(self.hindu_student, self.sub_bgs))

        # Unspecified religion student
        neutral_student = Student.objects.create(
            admission_number="ADM-NEUT-01",
            first_name="Sam",
            last_name="Doe",
            gender="M",
            religion="",
            date_of_birth=date(2011, 1, 1),
            parent_name="Parent Doe",
            parent_phone="01700000003",
        )
        self.assertTrue(is_student_applicable_for_subject(neutral_student, self.sub_isl))
        self.assertTrue(is_student_applicable_for_subject(neutral_student, self.sub_hin))

    def test_report_card_view_and_pdf_filters_religion_and_sorts_canonical(self):
        """
        Test report card view and PDF:
        - Shows only student's matching religion subject
        - Sorts subjects canonically
        - Excludes other religions from marksheet, total obtained, and total full marks
        """
        # Create exam subjects for all subjects
        es_map = {}
        for sub in [self.sub_b1, self.sub_b2, self.sub_e1, self.sub_e2, self.sub_math,
                    self.sub_isl, self.sub_hin, self.sub_sci, self.sub_bgs, self.sub_art, self.sub_ict]:
            full_m = Decimal('50.00') if sub.code in ('BAN102J', 'ENG102J', 'ICT101', 'ART101') else Decimal('100.00')
            pass_m = round(full_m * Decimal('0.33'), 2)
            es_map[sub.code] = ExamSubject.objects.create(
                exam=self.exam,
                class_level=self.class_level,
                subject=sub,
                full_marks=full_m,
                pass_marks=pass_m
            )

        # Create marks for Muslim student (all subjects except Hindu)
        for code, es in es_map.items():
            if code == 'HIN101':
                continue
            # give 80% marks
            score = round(Decimal(str(es.full_marks)) * Decimal('0.80'), 2)
            StudentMark.objects.create(
                student=self.muslim_student,
                exam_subject=es,
                marks_obtained=score,
            )

        # Create marks for Hindu student (all subjects except Islam)
        for code, es in es_map.items():
            if code == 'ISL101':
                continue
            score = round(Decimal(str(es.full_marks)) * Decimal('0.85'), 2)
            StudentMark.objects.create(
                student=self.hindu_student,
                exam_subject=es,
                marks_obtained=score,
            )

        # 1. Check Muslim student report card
        url_muslim = reverse('report_card', args=[self.muslim_student.id, self.exam.id])
        res_m = self.client.get(url_muslim)
        self.assertEqual(res_m.status_code, 200)

        m_marks = res_m.context['marks']
        m_names = [m.exam_subject.subject.name for m in m_marks]
        self.assertIn("Islam and Morality Education", m_names)
        self.assertNotIn("Hindu and Morality Education", m_names)

        # Verify canonical ordering in context marks
        expected_m_order = [
            "Bangla 1st Paper",
            "Bangla 2nd Paper",
            "English 1st Paper",
            "English 2nd Paper",
            "Mathematics",
            "Islam and Morality Education",
            "General Science",
            "Bangladesh and Global Studies",
            "Arts and Crafts",
            "Information and Communication Technology"
        ]
        self.assertEqual(m_names, expected_m_order)

        # 2. Check Hindu student report card
        url_hindu = reverse('report_card', args=[self.hindu_student.id, self.exam.id])
        res_h = self.client.get(url_hindu)
        self.assertEqual(res_h.status_code, 200)

        h_marks = res_h.context['marks']
        h_names = [m.exam_subject.subject.name for m in h_marks]
        self.assertIn("Hindu and Morality Education", h_names)
        self.assertNotIn("Islam and Morality Education", h_names)

        expected_h_order = [
            "Bangla 1st Paper",
            "Bangla 2nd Paper",
            "English 1st Paper",
            "English 2nd Paper",
            "Mathematics",
            "Hindu and Morality Education",
            "General Science",
            "Bangladesh and Global Studies",
            "Arts and Crafts",
            "Information and Communication Technology"
        ]
        self.assertEqual(h_names, expected_h_order)

        # 3. Verify PDF generation for both students succeeds
        pdf_res_m = self.client.get(reverse('report_card_pdf', args=[self.muslim_student.id, self.exam.id]))
        self.assertEqual(pdf_res_m.status_code, 200)
        self.assertEqual(pdf_res_m['Content-Type'], 'application/pdf')

        pdf_res_h = self.client.get(reverse('report_card_pdf', args=[self.hindu_student.id, self.exam.id]))
        self.assertEqual(pdf_res_h.status_code, 200)
        self.assertEqual(pdf_res_h['Content-Type'], 'application/pdf')

    def test_tabulation_sheet_and_result_sheet_multi_religion_handling(self):
        """
        Verify that tabulation sheet and result sheet:
        - Show N/A for non-applicable religion subjects
        - Do not fail students for non-applicable religion subjects
        - Compute percentages using each student's applicable full marks
        - Export CSV accurately with N/A
        """
        # Create exam subjects for Islam and Hindu + Maths
        es_math = ExamSubject.objects.create(
            exam=self.exam, class_level=self.class_level, subject=self.sub_math,
            full_marks=100.00, pass_marks=33.00
        )
        es_isl = ExamSubject.objects.create(
            exam=self.exam, class_level=self.class_level, subject=self.sub_isl,
            full_marks=100.00, pass_marks=33.00
        )
        es_hin = ExamSubject.objects.create(
            exam=self.exam, class_level=self.class_level, subject=self.sub_hin,
            full_marks=100.00, pass_marks=33.00
        )

        # Muslim student has Math=80, Islam=85 (no entry for Hindu)
        StudentMark.objects.create(student=self.muslim_student, exam_subject=es_math, marks_obtained=Decimal('80.00'))
        StudentMark.objects.create(student=self.muslim_student, exam_subject=es_isl, marks_obtained=Decimal('85.00'))

        # Hindu student has Math=75, Hindu=90 (no entry for Islam)
        StudentMark.objects.create(student=self.hindu_student, exam_subject=es_math, marks_obtained=Decimal('75.00'))
        StudentMark.objects.create(student=self.hindu_student, exam_subject=es_hin, marks_obtained=Decimal('90.00'))

        # Christian student with no matching religion subject in this exam (tests N/A in combined religion column)
        christian_student = Student.objects.create(
            admission_number="ADM-CHR-01",
            first_name="Paul",
            last_name="Christian",
            gender="M",
            religion="Christianity",
            date_of_birth=date(2012, 1, 1),
            parent_name="Parent C",
            parent_phone="555-0003"
        )
        StudentEnrollment.objects.create(
            student=christian_student, session=self.session, class_level=self.class_level,
            section=self.section, roll_number=3
        )
        StudentMark.objects.create(student=christian_student, exam_subject=es_math, marks_obtained=Decimal('70.00'))

        # 1. Tabulation Sheet web view
        url = reverse('tabulation_sheet')
        res = self.client.get(url, {
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id
        })
        self.assertEqual(res.status_code, 200)
        rows = res.context['student_rows']
        self.assertEqual(len(rows), 3)

        # Muslim row: Math and combined Religion column
        row_m = next(r for r in rows if r['student'].id == self.muslim_student.id)
        self.assertTrue(row_m['is_passed'])
        self.assertEqual(row_m['overall_grade'], 'A+')
        self.assertEqual(row_m['total_obtained'], Decimal('165.00'))
        self.assertEqual(row_m['percentage'], 82.5)

        # Religion column for Muslim student displays Islam
        rel_in_m = row_m['sub_marks'][1] # Religion column is 2nd column
        self.assertFalse(rel_in_m.get('not_applicable'))
        self.assertEqual(rel_in_m['score'], Decimal('85.00'))
        self.assertEqual(rel_in_m['subject_short'], 'Islam')

        # Hindu row: Math and combined Religion column
        row_h = next(r for r in rows if r['student'].id == self.hindu_student.id)
        self.assertTrue(row_h['is_passed'])
        self.assertEqual(row_h['gpa'], 4.50)
        self.assertEqual(row_h['overall_grade'], 'A')
        self.assertEqual(row_h['total_obtained'], Decimal('165.00'))
        self.assertEqual(row_h['percentage'], 82.5)

        # Religion column for Hindu student displays Hindu
        rel_in_h = row_h['sub_marks'][1] # Religion column is 2nd column
        self.assertFalse(rel_in_h.get('not_applicable'))
        self.assertEqual(rel_in_h['score'], Decimal('90.00'))
        self.assertEqual(rel_in_h['subject_short'], 'Hindu')

        # Christian student has N/A in combined Religion column (since neither Islam nor Hinduism applies)
        row_c = next(r for r in rows if r['student'].id == christian_student.id)
        rel_in_c = row_c['sub_marks'][1]
        self.assertTrue(rel_in_c.get('not_applicable'))
        self.assertEqual(rel_in_c['score'], 'N/A')

        # Verify HTML rendered N/A badge and religion names
        html = res.content.decode('utf-8')
        self.assertIn("N/A", html)
        self.assertIn("Islam", html)
        self.assertIn("Hindu", html)

        # 2. Tabulation CSV Export
        csv_url = reverse('export_tabulation_csv')
        csv_res = self.client.get(csv_url, {
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id
        })
        self.assertEqual(csv_res.status_code, 200)
        csv_content = csv_res.content.decode('utf-8')
        self.assertIn("N/A", csv_content)
        self.assertIn("Islam", csv_content)
        self.assertIn("Hinduism", csv_content)
        self.assertIn("PASSED", csv_content)
        self.assertNotIn("FAILED", csv_content)

        # 3. Result Sheet View
        rs_url = reverse('result_sheet')
        rs_res = self.client.get(rs_url, {
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id
        })
        self.assertEqual(rs_res.status_code, 200)
        rs_rows = rs_res.context['student_rows']
        self.assertEqual(len(rs_rows), 3)
        self.assertTrue(all(r['is_passed'] for r in rs_rows))

        # 4. Result Sheet CSV Export
        rs_csv_url = reverse('export_result_sheet_csv')
        rs_csv_res = self.client.get(rs_csv_url, {
            'exam': self.exam.id,
            'class_level': self.class_level.id,
            'section': self.section.id
        })
        self.assertEqual(rs_csv_res.status_code, 200)
        rs_csv_content = rs_csv_res.content.decode('utf-8')
        self.assertIn("PASSED", rs_csv_content)
        self.assertNotIn("FAILED", rs_csv_content)


class SSCGradingSystemTests(TestCase):
    """
    Test suite directly validating the SSC (Classes 9 and 10) grading specifications
    from grading.txt:
    - Combined papers (Bangla 1st+2nd / English 1st+2nd out of 200)
    - Separate component passing (CQ >= 23, MCQ >= 10; Prac 17/8/8; ICT 8/8)
    - Section 9 Worked Examples:
        - 9.1: Science student all passed -> GPA 4.17 (A), 804/1150 marks
        - 9.2: Same student, Chemistry MCQ=7 -> Chemistry F, GPA 0.00 (F)
        - 9.3: Incomplete compulsory mark -> Result Incomplete, GPA '-'
    - 4th / Optional subject bonus rule (points above 2.00, not in divisor, failure does not fail student)
    """

    def setUp(self):
        from django.contrib.auth import get_user_model
        User = get_user_model()
        self.user = User.objects.create_superuser('admin_ssc', 'ssc@example.com', 'password123')
        self.client.force_login(self.user)

        self.session = AcademicSession.objects.create(
            name="2026",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.term = AcademicTerm.objects.create(name="Final Exam", session=self.session)
        self.exam = Exam.objects.create(
            name="SSC Model Test",
            session=self.session,
            term=self.term,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 15)
        )
        self.class10 = ClassLevel.objects.create(name="Class 10", numeric_order=10)
        self.section = Section.objects.create(class_level=self.class10, name="A")

        self.student = Student.objects.create(
            admission_number="ADM-SSC-001",
            first_name="Rahim",
            last_name="Uddin",
            gender="M",
            religion="Islam",
            date_of_birth=date(2009, 1, 1),
            parent_name="Karim Uddin",
            parent_phone="01700000000",
            address="Matkhola"
        )
        self.enrollment = StudentEnrollment.objects.create(
            student=self.student,
            session=self.session,
            class_level=self.class10,
            section=self.section,
            roll_number=1,
            group="Science"
        )

        # Create Standard SSC Science Subjects
        # 1. Bangla 1st (100) CQ 70 + MCQ 30 (Pass 23, 10)
        self.sub_ban1 = Subject.objects.create(
            name="BANGLA 1ST PAPER", code="BAN101",
            has_cq=True, cq_full_marks=Decimal('70.00'), cq_pass_marks=Decimal('23.00'),
            has_mcq=True, mcq_full_marks=Decimal('30.00'), mcq_pass_marks=Decimal('10.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 2. Bangla 2nd (100) CQ 70 + MCQ 30 (Pass 23, 10)
        self.sub_ban2 = Subject.objects.create(
            name="BANGLA 2ND PAPER", code="BAN102",
            has_cq=True, cq_full_marks=Decimal('70.00'), cq_pass_marks=Decimal('23.00'),
            has_mcq=True, mcq_full_marks=Decimal('30.00'), mcq_pass_marks=Decimal('10.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 3. English 1st (100) Written 100
        self.sub_eng1 = Subject.objects.create(
            name="ENGLISH 1ST PAPER", code="ENG101",
            has_cq=True, cq_full_marks=Decimal('100.00'), cq_pass_marks=Decimal('0.00'),
            has_mcq=False, mcq_full_marks=Decimal('0.00'), mcq_pass_marks=Decimal('0.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 4. English 2nd (100) Written 100
        self.sub_eng2 = Subject.objects.create(
            name="ENGLISH 2ND PAPER", code="ENG102",
            has_cq=True, cq_full_marks=Decimal('100.00'), cq_pass_marks=Decimal('0.00'),
            has_mcq=False, mcq_full_marks=Decimal('0.00'), mcq_pass_marks=Decimal('0.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 5. Mathematics (100) CQ 70 + MCQ 30
        self.sub_math = Subject.objects.create(
            name="MATHEMATICS", code="MATH101",
            has_cq=True, cq_full_marks=Decimal('70.00'), cq_pass_marks=Decimal('23.00'),
            has_mcq=True, mcq_full_marks=Decimal('30.00'), mcq_pass_marks=Decimal('10.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 6. ICT (50) CQ 25 + MCQ 25 (Pass 8, 8)
        self.sub_ict = Subject.objects.create(
            name="ICT", code="ICT101",
            has_cq=True, cq_full_marks=Decimal('25.00'), cq_pass_marks=Decimal('8.00'),
            has_mcq=True, mcq_full_marks=Decimal('25.00'), mcq_pass_marks=Decimal('8.00'),
            full_marks=Decimal('50.00'), pass_marks=Decimal('17.00'), is_optional=False
        )
        # 7. Islam (100) CQ 70 + MCQ 30
        self.sub_isl = Subject.objects.create(
            name="ISLAM AND MORALITY EDUCATION", code="ISL101",
            has_cq=True, cq_full_marks=Decimal('70.00'), cq_pass_marks=Decimal('23.00'),
            has_mcq=True, mcq_full_marks=Decimal('30.00'), mcq_pass_marks=Decimal('10.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 8. BGS (100) CQ 70 + MCQ 30
        self.sub_bgs = Subject.objects.create(
            name="BANGLADESH AND GLOBAL STUDIES", code="BGS101",
            has_cq=True, cq_full_marks=Decimal('70.00'), cq_pass_marks=Decimal('23.00'),
            has_mcq=True, mcq_full_marks=Decimal('30.00'), mcq_pass_marks=Decimal('10.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 9. Physics (100) CQ 50 + MCQ 25 + Prac 25 (Pass 17, 8, 8)
        self.sub_phy = Subject.objects.create(
            name="PHYSICS", code="PHY101",
            has_cq=True, cq_full_marks=Decimal('50.00'), cq_pass_marks=Decimal('17.00'),
            has_mcq=True, mcq_full_marks=Decimal('25.00'), mcq_pass_marks=Decimal('8.00'),
            has_practical=True, practical_full_marks=Decimal('25.00'), practical_pass_marks=Decimal('8.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 10. Chemistry (100) CQ 50 + MCQ 25 + Prac 25 (Pass 17, 8, 8)
        self.sub_che = Subject.objects.create(
            name="CHEMISTRY", code="CHE101",
            has_cq=True, cq_full_marks=Decimal('50.00'), cq_pass_marks=Decimal('17.00'),
            has_mcq=True, mcq_full_marks=Decimal('25.00'), mcq_pass_marks=Decimal('8.00'),
            has_practical=True, practical_full_marks=Decimal('25.00'), practical_pass_marks=Decimal('8.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 11. Biology (100) CQ 50 + MCQ 25 + Prac 25 (Pass 17, 8, 8)
        self.sub_bio = Subject.objects.create(
            name="BIOLOGY", code="BIO101",
            has_cq=True, cq_full_marks=Decimal('50.00'), cq_pass_marks=Decimal('17.00'),
            has_mcq=True, mcq_full_marks=Decimal('25.00'), mcq_pass_marks=Decimal('8.00'),
            has_practical=True, practical_full_marks=Decimal('25.00'), practical_pass_marks=Decimal('8.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=False
        )
        # 12. Higher Maths (100) - OPTIONAL 4th Subject (Pass 17, 8, 8)
        self.sub_hmath = Subject.objects.create(
            name="HIGHER MATHS", code="HMATH101",
            has_cq=True, cq_full_marks=Decimal('50.00'), cq_pass_marks=Decimal('17.00'),
            has_mcq=True, mcq_full_marks=Decimal('25.00'), mcq_pass_marks=Decimal('8.00'),
            has_practical=True, practical_full_marks=Decimal('25.00'), practical_pass_marks=Decimal('8.00'),
            full_marks=Decimal('100.00'), pass_marks=Decimal('33.00'), is_optional=True
        )

        self.all_subs = [
            self.sub_ban1, self.sub_ban2, self.sub_eng1, self.sub_eng2,
            self.sub_math, self.sub_ict, self.sub_isl, self.sub_bgs,
            self.sub_phy, self.sub_che, self.sub_bio, self.sub_hmath
        ]
        self.exam_subs = {}
        for s in self.all_subs:
            self.exam_subs[s.code] = ExamSubject.objects.create(
                exam=self.exam, class_level=self.class10, subject=s,
                has_cq=s.has_cq, cq_full_marks=s.cq_full_marks, cq_pass_marks=s.cq_pass_marks,
                has_mcq=s.has_mcq, mcq_full_marks=s.mcq_full_marks, mcq_pass_marks=s.mcq_pass_marks,
                has_practical=s.has_practical, practical_full_marks=s.practical_full_marks,
                practical_pass_marks=s.practical_pass_marks,
                full_marks=s.full_marks, pass_marks=s.pass_marks
            )

    def test_ssc_example_9_1_science_all_passed(self):
        """
        Verify Worked Example 9.1 from grading.txt:
        Compulsory:
          Bangla: 150/200 -> 75% -> A (4.00)
          English: 130/200 -> 65% -> A- (3.50)
          Mathematics: 82/100 -> 82% -> A+ (5.00)
          ICT: 40/50 -> 80% -> A+ (5.00)
          Islam: 71/100 -> 71% -> A (4.00)
          BGS: 66/100 -> 66% -> A- (3.50)
          Physics: 60/100 -> 60% -> A- (3.50)
          Chemistry: 55/100 -> 55% -> B (3.00)
          Biology: 72/100 -> 72% -> A (4.00)
        Optional:
          Higher Maths: 78/100 -> 78% -> A (4.00)

        Expected:
          Compulsory points sum = 35.50 across 9 compulsory units
          Optional bonus = 4.00 - 2.00 = 2.00
          GPA = (35.50 + 2.00) / 9 = 4.17 -> A
          Total Marks = 804 / 1150
        """
        from examinations.models import calculate_student_exam_result

        # Bangla: 150/200 (75 in 1st, 75 in 2nd)
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN101'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN102'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        # English: 130/200 (65 in 1st, 65 in 2nd)
        StudentMark.objects.create(exam_subject=self.exam_subs['ENG101'], student=self.student, cq_marks=65.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['ENG102'], student=self.student, cq_marks=65.00)
        # Mathematics: 82/100
        StudentMark.objects.create(exam_subject=self.exam_subs['MATH101'], student=self.student, cq_marks=58.00, mcq_marks=24.00)
        # ICT: 40/50
        StudentMark.objects.create(exam_subject=self.exam_subs['ICT101'], student=self.student, cq_marks=20.00, mcq_marks=20.00)
        # Islam: 71/100
        StudentMark.objects.create(exam_subject=self.exam_subs['ISL101'], student=self.student, cq_marks=50.00, mcq_marks=21.00)
        # BGS: 66/100
        StudentMark.objects.create(exam_subject=self.exam_subs['BGS101'], student=self.student, cq_marks=46.00, mcq_marks=20.00)
        # Physics: 60/100
        StudentMark.objects.create(exam_subject=self.exam_subs['PHY101'], student=self.student, cq_marks=30.00, mcq_marks=15.00, practical_marks=15.00)
        # Chemistry: 55/100 (Passes: CQ 32 >= 17, MCQ 11 >= 8, Prac 12 >= 8)
        StudentMark.objects.create(exam_subject=self.exam_subs['CHE101'], student=self.student, cq_marks=32.00, mcq_marks=11.00, practical_marks=12.00)
        # Biology: 72/100
        StudentMark.objects.create(exam_subject=self.exam_subs['BIO101'], student=self.student, cq_marks=38.00, mcq_marks=17.00, practical_marks=17.00)
        # Higher Maths (OPTIONAL): 78/100
        StudentMark.objects.create(exam_subject=self.exam_subs['HMATH101'], student=self.student, cq_marks=42.00, mcq_marks=18.00, practical_marks=18.00)

        marks = list(StudentMark.objects.filter(student=self.student, exam_subject__exam=self.exam))
        res = calculate_student_exam_result(self.student, marks, self.class10)

        self.assertTrue(res['all_passed'])
        self.assertFalse(res['is_incomplete'])
        self.assertEqual(res['compulsory_count'], 9)
        self.assertEqual(res['optional_bonus'], Decimal('2.00'))
        self.assertEqual(res['gpa'], 4.17)
        self.assertEqual(res['overall_grade'], 'A')
        self.assertEqual(res['total_obtained'], Decimal('804.00'))
        self.assertEqual(res['total_full_marks'], Decimal('1150.00'))

        # Also verify via Report Card view
        url = reverse('report_card', args=[self.student.id, self.exam.id])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['gpa'], 4.17)
        self.assertEqual(response.context['overall_grade'], 'A')
        self.assertEqual(response.context['total_obtained'], Decimal('804.00'))
        self.assertTrue(response.context['all_passed'])

    def test_ssc_example_9_2_chemistry_failed_part(self):
        """
        Verify Worked Example 9.2 from grading.txt:
        Chemistry total is 55 (CQ 40, MCQ 7, Practical 8).
        MCQ pass mark is 8 -> Chemistry grades F!
        Overall Result: GPA 0.00, Grade F, reason Chemistry named.
        """
        from examinations.models import calculate_student_exam_result

        # Bangla (150/200)
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN101'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN102'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        # English (130/200)
        StudentMark.objects.create(exam_subject=self.exam_subs['ENG101'], student=self.student, cq_marks=65.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['ENG102'], student=self.student, cq_marks=65.00)
        # Maths
        StudentMark.objects.create(exam_subject=self.exam_subs['MATH101'], student=self.student, cq_marks=58.00, mcq_marks=24.00)
        # ICT
        StudentMark.objects.create(exam_subject=self.exam_subs['ICT101'], student=self.student, cq_marks=20.00, mcq_marks=20.00)
        # Islam
        StudentMark.objects.create(exam_subject=self.exam_subs['ISL101'], student=self.student, cq_marks=50.00, mcq_marks=21.00)
        # BGS
        StudentMark.objects.create(exam_subject=self.exam_subs['BGS101'], student=self.student, cq_marks=46.00, mcq_marks=20.00)
        # Physics
        StudentMark.objects.create(exam_subject=self.exam_subs['PHY101'], student=self.student, cq_marks=30.00, mcq_marks=15.00, practical_marks=15.00)
        # Chemistry: CQ 40, MCQ 7 (< 8), Practical 8 -> Fails MCQ!
        che_mark = StudentMark.objects.create(
            exam_subject=self.exam_subs['CHE101'], student=self.student,
            cq_marks=40.00, mcq_marks=7.00, practical_marks=8.00
        )
        self.assertFalse(che_mark.is_passed)
        self.assertEqual(che_mark.get_grade(), 'F')
        self.assertIn("Failed MCQ", che_mark.failure_reasons[0])

        # Biology
        StudentMark.objects.create(exam_subject=self.exam_subs['BIO101'], student=self.student, cq_marks=38.00, mcq_marks=17.00, practical_marks=17.00)
        # Higher Maths (OPTIONAL)
        StudentMark.objects.create(exam_subject=self.exam_subs['HMATH101'], student=self.student, cq_marks=42.00, mcq_marks=18.00, practical_marks=18.00)

        marks = list(StudentMark.objects.filter(student=self.student, exam_subject__exam=self.exam))
        res = calculate_student_exam_result(self.student, marks, self.class10)

        self.assertFalse(res['all_passed'])
        self.assertEqual(res['gpa'], Decimal('0.00'))
        self.assertEqual(res['overall_grade'], 'F')
        self.assertIn("CHEMISTRY", res['failed_subjects'])

    def test_ssc_optional_subject_failing_does_not_fail_student(self):
        """
        Verify Section 6 rule:
        Optional (4th) subject failing adds 0.00 bonus and CANNOT fail the student.
        """
        from examinations.models import calculate_student_exam_result

        # Pass all 9 compulsory units
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN101'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN102'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['ENG101'], student=self.student, cq_marks=65.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['ENG102'], student=self.student, cq_marks=65.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['MATH101'], student=self.student, cq_marks=58.00, mcq_marks=24.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['ICT101'], student=self.student, cq_marks=20.00, mcq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['ISL101'], student=self.student, cq_marks=50.00, mcq_marks=21.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['BGS101'], student=self.student, cq_marks=46.00, mcq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['PHY101'], student=self.student, cq_marks=30.00, mcq_marks=15.00, practical_marks=15.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['CHE101'], student=self.student, cq_marks=32.00, mcq_marks=11.00, practical_marks=12.00)
        StudentMark.objects.create(exam_subject=self.exam_subs['BIO101'], student=self.student, cq_marks=38.00, mcq_marks=17.00, practical_marks=17.00)

        # Higher Maths (OPTIONAL 4th Subject) FAILS: CQ 10 < 17, MCQ 5 < 8
        hmath_mark = StudentMark.objects.create(
            exam_subject=self.exam_subs['HMATH101'], student=self.student,
            cq_marks=10.00, mcq_marks=5.00, practical_marks=15.00
        )
        self.assertFalse(hmath_mark.is_passed)
        self.assertEqual(hmath_mark.get_grade(), 'F')

        marks = list(StudentMark.objects.filter(student=self.student, exam_subject__exam=self.exam))
        res = calculate_student_exam_result(self.student, marks, self.class10)

        # Student MUST STILL PASS!
        self.assertTrue(res['all_passed'])
        self.assertEqual(res['optional_bonus'], Decimal('0.00'))
        # 35.50 / 9 = 3.94 -> A-
        self.assertEqual(res['gpa'], 3.94)
        self.assertEqual(res['overall_grade'], 'A-')

    def test_ssc_incomplete_result_shows_dash_and_not_ranked(self):
        """
        Verify Worked Example 9.3 from grading.txt:
        If a compulsory subject mark is not yet entered (companion paper or component missing),
        the whole result is INCOMPLETE -> GPA '-', Grade '-', not ranked.
        """
        from examinations.models import calculate_student_exam_result

        # Only Bangla 1st is entered; Bangla 2nd is not entered yet
        StudentMark.objects.create(exam_subject=self.exam_subs['BAN101'], student=self.student, cq_marks=55.00, mcq_marks=20.00)
        # Chemistry, Biology, etc. are entered
        StudentMark.objects.create(exam_subject=self.exam_subs['CHE101'], student=self.student, cq_marks=32.00, mcq_marks=11.00, practical_marks=12.00)

        marks = list(StudentMark.objects.filter(student=self.student, exam_subject__exam=self.exam))
        res = calculate_student_exam_result(self.student, marks, self.class10)

        self.assertTrue(res['is_incomplete'])
        self.assertIsNone(res['gpa'])
        self.assertEqual(res['overall_grade'], '-')

    def test_ssc_bangla_component_separate_passing(self):
        """
        Verify that in SSC (Grades 9 & 10), Bangla 1st and 2nd papers enforce
        separate component passing:
        E.g. Bangla 1st CQ 60 (passed) + MCQ 8 (FAILED < 10) = 68/100.
        Bangla 2nd CQ 50 + MCQ 20 = 70/100.
        Combined score is 138/200 (> 66), but Bangla MUST FAIL due to 1st Paper MCQ!
        """
        b1 = StudentMark.objects.create(
            exam_subject=self.exam_subs['BAN101'], student=self.student,
            cq_marks=60.00, mcq_marks=8.00 # MCQ failed (< 10)
        )
        b2 = StudentMark.objects.create(
            exam_subject=self.exam_subs['BAN102'], student=self.student,
            cq_marks=50.00, mcq_marks=20.00
        )
        ctx = b1.get_combined_context()
        self.assertFalse(ctx['is_passed'])
        self.assertEqual(ctx['grade'], 'F')
        self.assertEqual(float(ctx['grade_point']), 0.00)
        self.assertIn("Failed Bangla 1st Paper MCQ", ctx['failure_reasons'][0])

    def test_ssc_english_combined_passing(self):
        """
        Verify that in SSC (Grades 9 & 10), English papers pass at 0 per part
        and only fail if combined total < 66 out of 200 (33%):
        E.g. English 1st = 25 (would fail 33 individually) + English 2nd = 45.
        Combined = 70/200 (35%) -> PASSES (Grade D, GP 1.00)!
        """
        e1 = StudentMark.objects.create(
            exam_subject=self.exam_subs['ENG101'], student=self.student,
            cq_marks=25.00
        )
        e2 = StudentMark.objects.create(
            exam_subject=self.exam_subs['ENG102'], student=self.student,
            cq_marks=45.00
        )
        ctx = e1.get_combined_context()
        self.assertTrue(ctx['is_passed'])
        self.assertEqual(ctx['grade'], 'D')
        self.assertEqual(float(ctx['grade_point']), 1.00)


class MarksEntryGroupEnforcementAndRefreshTests(TestCase):
    """
    Test suite for:
    1. Group applicability enforcement across senior and junior classes.
    2. Single AJAX save rejection when student's group does not match the subject.
    3. Bulk save rejection when a student is not in the subject's group.
    4. Marks entry table and HUD filtering by academic group.
    5. 'Load Marks Sheet' button state (disabled without subject) and auto-refresh on subject change.
    """

    def setUp(self):
        self.client = Client()
        self.user = User.objects.create_superuser(username='staff_admin', password='password123', email='admin@school.com')
        self.client.login(username='staff_admin', password='password123')

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00)
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00)
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=32.99, grade_point=0.00)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )

        self.grade10 = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        self.grade7 = ClassLevel.objects.create(name="Grade 7", numeric_order=7)

        self.sec10 = Section.objects.create(class_level=self.grade10, name="A")
        self.sec7 = Section.objects.create(class_level=self.grade7, name="A")

        self.exam = Exam.objects.create(
            name="SSC Model Test 2026",
            session=self.session,
            start_date=date(2026, 6, 1),
            end_date=date(2026, 6, 15)
        )

        # Subjects
        self.sub_phy = Subject.objects.create(name="Physics", code="PHY101", group="Science only", full_marks=100.00, pass_marks=33.00)
        self.sub_his = Subject.objects.create(name="History", code="HIS101", group="Humanities only", full_marks=100.00, pass_marks=33.00)
        self.sub_acc = Subject.objects.create(name="Accounting", code="ACC101", group="Business Studies only", full_marks=100.00, pass_marks=33.00)
        self.sub_agr = Subject.objects.create(name="Agriculture", code="AGR101", group="Humanities and Business Studies only", full_marks=100.00, pass_marks=33.00)
        self.sub_mth = Subject.objects.create(name="Mathematics", code="MTH101", group="General", full_marks=100.00, pass_marks=33.00)

        for s in [self.sub_phy, self.sub_his, self.sub_acc, self.sub_agr, self.sub_mth]:
            s.classes.add(self.grade10)

        self.es_phy = ExamSubject.objects.create(exam=self.exam, class_level=self.grade10, subject=self.sub_phy, full_marks=100.00, pass_marks=33.00)
        self.es_mth = ExamSubject.objects.create(exam=self.exam, class_level=self.grade10, subject=self.sub_mth, full_marks=100.00, pass_marks=33.00)

        # Students in Grade 10: Science, Humanities, Business Studies
        self.std_sci = Student.objects.create(
            admission_number="ADM-SCI-01", first_name="Isaac", last_name="Newton",
            gender="M", date_of_birth=date(2010, 1, 4), parent_name="Parent Newton", parent_phone="01711111111"
        )
        self.enr_sci = StudentEnrollment.objects.create(
            student=self.std_sci, session=self.session, class_level=self.grade10, section=self.sec10, roll_number=1, group="Science"
        )

        self.std_hum = Student.objects.create(
            admission_number="ADM-HUM-01", first_name="Plato", last_name="Philosopher",
            gender="M", date_of_birth=date(2010, 5, 1), parent_name="Parent Plato", parent_phone="01722222222"
        )
        self.enr_hum = StudentEnrollment.objects.create(
            student=self.std_hum, session=self.session, class_level=self.grade10, section=self.sec10, roll_number=2, group="Humanities"
        )

        self.std_bus = Student.objects.create(
            admission_number="ADM-BUS-01", first_name="Adam", last_name="Smith",
            gender="M", date_of_birth=date(2010, 6, 5), parent_name="Parent Smith", parent_phone="01733333333"
        )
        self.enr_bus = StudentEnrollment.objects.create(
            student=self.std_bus, session=self.session, class_level=self.grade10, section=self.sec10, roll_number=3, group="Business Studies"
        )

        # Student in Grade 7 (Junior)
        self.std_jr = Student.objects.create(
            admission_number="ADM-JR-701", first_name="Junior", last_name="Kid",
            gender="M", date_of_birth=date(2013, 2, 2), parent_name="Parent Jr", parent_phone="01744444444"
        )
        self.enr_jr = StudentEnrollment.objects.create(
            student=self.std_jr, session=self.session, class_level=self.grade7, section=self.sec7, roll_number=1, group=""
        )

    def test_group_applicability_rules(self):
        """Test academic group matching logic for subjects in senior vs junior classes."""
        # Science student
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_sci, self.sub_phy))
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_sci, self.sub_his))
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_sci, self.sub_acc))
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_sci, self.sub_agr))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_sci, self.sub_mth))

        # Humanities student
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_hum, self.sub_phy))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_hum, self.sub_his))
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_hum, self.sub_acc))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_hum, self.sub_agr))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_hum, self.sub_mth))

        # Business Studies student
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_bus, self.sub_phy))
        self.assertFalse(is_student_applicable_for_subject_group(self.enr_bus, self.sub_his))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_bus, self.sub_acc))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_bus, self.sub_agr))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_bus, self.sub_mth))

        # Junior class (Grade 7): groups do not apply
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_jr, self.sub_phy))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_jr, self.sub_his))
        self.assertTrue(is_student_applicable_for_subject_group(self.enr_jr, self.sub_mth))

    def test_save_single_rejects_student_not_in_group(self):
        """Single AJAX save must return HTTP 400 when student is not in the subject's group."""
        url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.grade10.id}&section={self.sec10.id}&subject={self.sub_phy.id}"

        # 1. Humanities student attempted for Physics (Science only)
        res_fail = self.client.post(url, {
            'action': 'save_single',
            'student_id': self.std_hum.id,
            'cq_marks': '50',
            'mcq_marks': '20',
            'practical_marks': '20',
            'ajax': '1',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(res_fail.status_code, 400)
        data_fail = res_fail.json()
        self.assertFalse(data_fail['success'])
        self.assertIn("not in their academic group", data_fail['error'])
        self.assertIn("Humanities", data_fail['error'])

        # Confirm mark was NOT saved
        self.assertFalse(StudentMark.objects.filter(exam_subject=self.es_phy, student=self.std_hum).exists())

        # 2. Science student saved for Physics (Science only) succeeds
        res_ok = self.client.post(url, {
            'action': 'save_single',
            'student_id': self.std_sci.id,
            'cq_marks': '45',
            'mcq_marks': '22',
            'practical_marks': '23',
            'ajax': '1',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(res_ok.status_code, 200)
        data_ok = res_ok.json()
        self.assertTrue(data_ok['success'])
        self.assertTrue(StudentMark.objects.filter(exam_subject=self.es_phy, student=self.std_sci).exists())

    def test_bulk_save_rejects_student_not_in_group(self):
        """Bulk save must reject submission if any student belongs to a different academic group."""
        url = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.grade10.id}&section={self.sec10.id}&subject={self.sub_phy.id}"

        res = self.client.post(url, {
            f'cq_{self.std_sci.id}': '40',
            f'mcq_{self.std_sci.id}': '20',
            f'practical_{self.std_sci.id}': '20',
            f'cq_{self.std_hum.id}': '35',
            f'mcq_{self.std_hum.id}': '18',
            f'practical_{self.std_hum.id}': '18',
            'ajax': '1',
        }, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

        self.assertEqual(res.status_code, 400)
        data = res.json()
        self.assertFalse(data['success'])
        self.assertIn("Subject 'Physics' is not in student's academic group", data['error'])

        # Neither mark was persisted due to atomic validation
        self.assertFalse(StudentMark.objects.filter(exam_subject=self.es_phy, student=self.std_hum).exists())

    def test_marks_entry_table_filters_students_by_group(self):
        """Marks entry table and client-side students_dict must only include students belonging to the subject's group."""
        # 1. Physics (Science only): only Science student (Newton) appears
        url_phy = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.grade10.id}&section={self.sec10.id}&subject={self.sub_phy.id}"
        res_phy = self.client.get(url_phy)
        self.assertEqual(res_phy.status_code, 200)

        rows_phy = res_phy.context['student_rows']
        self.assertEqual(len(rows_phy), 1)
        self.assertEqual(rows_phy[0]['student'], self.std_sci)

        dict_phy = res_phy.context['students_dict']
        self.assertIn('1', dict_phy) # Roll 1 (Science)
        self.assertNotIn('2', dict_phy) # Roll 2 (Humanities)
        self.assertNotIn('3', dict_phy) # Roll 3 (Business Studies)

        # 2. Mathematics (General): all students appear
        url_mth = f"{reverse('marks_entry')}?session={self.session.id}&exam={self.exam.id}&class_level={self.grade10.id}&section={self.sec10.id}&subject={self.sub_mth.id}"
        res_mth = self.client.get(url_mth)
        self.assertEqual(res_mth.status_code, 200)

        rows_mth = res_mth.context['student_rows']
        self.assertEqual(len(rows_mth), 3)

        dict_mth = res_mth.context['students_dict']
        self.assertIn('1', dict_mth)
        self.assertIn('2', dict_mth)
        self.assertIn('3', dict_mth)

    def test_marks_entry_template_load_button_and_refresh_js(self):
        """Verify the template contains loadMarksBtn, updateLoadButtonState, and auto-refresh on subject change."""
        url = reverse('marks_entry')
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        content = res.content.decode('utf-8')
        # Button ID
        self.assertIn('id="loadMarksBtn"', content)
        # JS helper to disable button when subject is empty
        self.assertIn('updateLoadButtonState', content)
        # JS auto-submit on subject dropdown change
        self.assertIn('subjectSelect.addEventListener(\'change\'', content)
        self.assertIn('filterForm.submit()', content)
        # Form submit prevention if subject is unselected
        self.assertIn('filterForm.addEventListener(\'submit\'', content)
        # Informative HUD notice for group mismatch
        self.assertIn("Student not found or not in this subject's group", content)


class TabulationColumnConsolidationTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_tabcol', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00)
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00)
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=69.99, grade_point=3.00)
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00)

        self.session = AcademicSession.objects.create(
            name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.class10 = ClassLevel.objects.create(name="Class 10", numeric_order=10)
        self.class7 = ClassLevel.objects.create(name="Class 7", numeric_order=7)
        self.section = Section.objects.create(class_level=self.class10, name="A")

    def test_get_short_subject_name(self):
        """Verify get_short_subject_name shortens long NCTB subject names properly."""
        test_cases = [
            ("BANGLA 1ST PAPER", "BAN101", "Bangla 1st"),
            ("BANGLA 2ND PAPER", "BAN102", "Bangla 2nd"),
            ("ENGLISH 1ST PAPER", "ENG101", "English 1st"),
            ("ENGLISH 2ND PAPER", "ENG102", "English 2nd"),
            ("MATHEMATICS", "MATH101", "Mathematics"),
            ("HIGHER MATHS", "HMATH101", "Higher Maths"),
            ("ISLAM AND MORALITY EDUCATION", "ISL101", "Islam"),
            ("HINDU AND MORALITY EDUCATION", "HIN101", "Hinduism"),
            ("ICT", "ICT101", "ICT"),
            ("SCIENCE", "SCI101", "Science"),
            ("BANGLADESH AND GLOBAL STUDIES", "BGS101", "BGDS"),
            ("PHYSICS", "PHY101", "Physics"),
            ("HISTORY OF BANGLADESH AND WORLD CIVILIZATION", "HIS101", "History"),
            ("ACCOUNTING", "ACC101", "Accounting"),
            ("CHEMISTRY", "CHE101", "Chemistry"),
            ("GEOGRAPHY", "GEO101", "Geography"),
            ("FINANCE AND BANKING", "FIN101", "Finance & Banking"),
            ("BIOLOGY", "BIO101", "Biology"),
            ("CIVICS AND CITIZENSHIP", "CIV101", "Civics & Citizenship"),
            ("BUSINESS ENTREPRENEURSHIP", "BUE101", "Business Entrepreneurship"),
            ("AGRICULTURE", "AGR101", "Agriculture"),
        ]
        for name, code, expected in test_cases:
            sub = Subject(name=name, code=code)
            self.assertEqual(get_short_subject_name(sub), expected, f"Failed for {name} ({code})")

    def test_get_tabulation_subject_short_name(self):
        """Verify get_tabulation_subject_short_name returns compact abbreviations for tabulation."""
        test_cases = [
            ("BANGLA 1ST PAPER", "BAN101", "Ban 1st"),
            ("BANGLA 2ND PAPER", "BAN102", "Ban 2nd"),
            ("ENGLISH 1ST PAPER", "ENG101", "Eng 1st"),
            ("ENGLISH 2ND PAPER", "ENG102", "Eng 2nd"),
            ("MATHEMATICS", "MATH101", "Math"),
            ("HIGHER MATHS", "HMATH101", "H.Math"),
            ("ISLAM AND MORALITY EDUCATION", "ISL101", "Islam"),
            ("HINDU AND MORALITY EDUCATION", "HIN101", "Hindu"),
            ("ICT", "ICT101", "ICT"),
            ("SCIENCE", "SCI101", "Sci"),
            ("BANGLADESH AND GLOBAL STUDIES", "BGS101", "BGDS"),
            ("PHYSICS", "PHY101", "Phy"),
            ("HISTORY OF BANGLADESH AND WORLD CIVILIZATION", "HIS101", "Hist"),
            ("ACCOUNTING", "ACC101", "Acc"),
            ("CHEMISTRY", "CHE101", "Chem"),
            ("GEOGRAPHY", "GEO101", "Geo"),
            ("FINANCE AND BANKING", "FIN101", "Fin"),
            ("BIOLOGY", "BIO101", "Bio"),
            ("CIVICS AND CITIZENSHIP", "CIV101", "Civ"),
            ("BUSINESS ENTREPRENEURSHIP", "BUE101", "B.Ent"),
            ("AGRICULTURE", "AGR101", "Agri"),
        ]
        for name, code, expected in test_cases:
            sub = Subject(name=name, code=code)
            self.assertEqual(get_tabulation_subject_short_name(sub), expected, f"Failed for {name} ({code})")

    def test_get_tabulation_column_group_senior_vs_junior(self):
        """Verify subject grouping differentiates senior and junior classes."""
        # 1. Senior (Class 10)
        sub_isl = Subject(name="ISLAM AND MORALITY EDUCATION", code="ISL101")
        sub_hin = Subject(name="HINDU AND MORALITY EDUCATION", code="HIN101")
        sub_sci = Subject(name="SCIENCE", code="SCI101")
        sub_bgs = Subject(name="BANGLADESH AND GLOBAL STUDIES", code="BGS101")
        sub_phy = Subject(name="PHYSICS", code="PHY101")
        sub_his = Subject(name="HISTORY OF BANGLADESH AND WORLD CIVILIZATION", code="HIS101")
        sub_acc = Subject(name="ACCOUNTING", code="ACC101")
        sub_che = Subject(name="CHEMISTRY", code="CHE101")
        sub_geo = Subject(name="GEOGRAPHY", code="GEO101")
        sub_fin = Subject(name="FINANCE AND BANKING", code="FIN101")
        sub_bio = Subject(name="BIOLOGY", code="BIO101")
        sub_civ = Subject(name="CIVICS AND CITIZENSHIP", code="CIV101")
        sub_bue = Subject(name="BUSINESS ENTREPRENEURSHIP", code="BUE101")
        sub_hmath = Subject(name="HIGHER MATHS", code="HMATH101")
        sub_agr = Subject(name="AGRICULTURE", code="AGR101")
        sub_ban1 = Subject(name="BANGLA 1ST PAPER", code="BAN101")

        # In Senior classes, all 6 groups match
        self.assertEqual(get_tabulation_column_group(sub_isl, self.class10)[1], 'Religion')
        self.assertEqual(get_tabulation_column_group(sub_hin, self.class10)[1], 'Religion')
        self.assertEqual(get_tabulation_column_group(sub_sci, self.class10)[1], 'Science/BGDS')
        self.assertEqual(get_tabulation_column_group(sub_bgs, self.class10)[1], 'Science/BGDS')
        self.assertEqual(get_tabulation_column_group(sub_phy, self.class10)[1], 'Physics/History/Accounting')
        self.assertEqual(get_tabulation_column_group(sub_his, self.class10)[1], 'Physics/History/Accounting')
        self.assertEqual(get_tabulation_column_group(sub_acc, self.class10)[1], 'Physics/History/Accounting')
        self.assertEqual(get_tabulation_column_group(sub_che, self.class10)[1], 'Chemistry/Geography/Finance&Banking')
        self.assertEqual(get_tabulation_column_group(sub_geo, self.class10)[1], 'Chemistry/Geography/Finance&Banking')
        self.assertEqual(get_tabulation_column_group(sub_fin, self.class10)[1], 'Chemistry/Geography/Finance&Banking')
        self.assertEqual(get_tabulation_column_group(sub_bio, self.class10)[1], 'Biology/Civics&Citizenship/Business Entrepreneurship')
        self.assertEqual(get_tabulation_column_group(sub_civ, self.class10)[1], 'Biology/Civics&Citizenship/Business Entrepreneurship')
        self.assertEqual(get_tabulation_column_group(sub_bue, self.class10)[1], 'Biology/Civics&Citizenship/Business Entrepreneurship')
        self.assertEqual(get_tabulation_column_group(sub_hmath, self.class10)[1], 'Highermaths/Agriculture')
        self.assertEqual(get_tabulation_column_group(sub_agr, self.class10)[1], 'Highermaths/Agriculture')
        self.assertIsNone(get_tabulation_column_group(sub_ban1, self.class10))

        # In Junior classes (Class 7), only Religion combines; Science and BGS are standalone!
        self.assertEqual(get_tabulation_column_group(sub_isl, self.class7)[1], 'Religion')
        self.assertEqual(get_tabulation_column_group(sub_hin, self.class7)[1], 'Religion')
        self.assertIsNone(get_tabulation_column_group(sub_sci, self.class7))
        self.assertIsNone(get_tabulation_column_group(sub_bgs, self.class7))

    def test_build_tabulation_columns_senior_structure(self):
        """Verify building tabulation columns for senior classes produces 12 canonical columns."""
        exam = Exam.objects.create(name="SSC Test", session=self.session, start_date=date(2026, 11, 1), end_date=date(2026, 11, 15))

        subjects_data = [
            ("BANGLA 1ST PAPER", "BAN101", "General", 100),
            ("BANGLA 2ND PAPER", "BAN102", "General", 100),
            ("ENGLISH 1ST PAPER", "ENG101", "General", 100),
            ("ENGLISH 2ND PAPER", "ENG102", "General", 100),
            ("MATHEMATICS", "MATH101", "General", 100),
            ("ISLAM AND MORALITY EDUCATION", "ISL101", "Islam only", 100),
            ("HINDU AND MORALITY EDUCATION", "HIN101", "Hindu only", 100),
            ("ICT", "ICT101", "General", 50),
            ("SCIENCE", "SCI101", "Humanities and Business Studies only", 100),
            ("BANGLADESH AND GLOBAL STUDIES", "BGS101", "Science only", 100),
            ("PHYSICS", "PHY101", "Science only", 100),
            ("HISTORY OF BANGLADESH AND WORLD CIVILIZATION", "HIS101", "Humanities only", 100),
            ("ACCOUNTING", "ACC101", "Business Studies only", 100),
            ("CHEMISTRY", "CHE101", "Science only", 100),
            ("GEOGRAPHY", "GEO101", "Humanities only", 100),
            ("FINANCE AND BANKING", "FIN101", "Business Studies only", 100),
            ("BIOLOGY", "BIO101", "Science only", 100),
            ("CIVICS AND CITIZENSHIP", "CIV101", "Humanities only", 100),
            ("BUSINESS ENTREPRENEURSHIP", "BUE101", "Business Studies only", 100),
            ("HIGHER MATHS", "HMATH101", "Science only", 100),
            ("AGRICULTURE", "AGR101", "Humanities and Business Studies only", 100),
        ]
        exam_subjects = []
        for name, code, group, full in subjects_data:
            s, _ = Subject.objects.get_or_create(code=code, defaults={'name': name, 'group': group, 'full_marks': full})
            es = ExamSubject.objects.create(exam=exam, class_level=self.class10, subject=s, full_marks=full, pass_marks=33)
            exam_subjects.append(es)

        cols = build_tabulation_columns(exam_subjects, self.class10)
        self.assertEqual(len(cols), 12)
        col_names = [c['name'] for c in cols]
        expected_names = [
            'Bangla 1st',
            'Bangla 2nd',
            'English 1st',
            'English 2nd',
            'Mathematics',
            'Religion',
            'ICT',
            'Science/BGDS',
            'Physics/History/Accounting',
            'Chemistry/Geography/Finance&Banking',
            'Biology/Civics&Citizenship/Business Entrepreneurship',
            'Highermaths/Agriculture'
        ]
        self.assertEqual(col_names, expected_names)

        expected_short_names = [
            'Ban 1st',
            'Ban 2nd',
            'Eng 1st',
            'Eng 2nd',
            'Math',
            'Religion',
            'ICT',
            'Sci/BGDS',
            'Phy/Hist/Acc',
            'Chem/Geo/Fin',
            'Bio/Civ/B.Ent',
            'H.Math/Agri'
        ]
        self.assertEqual([c['short_name'] for c in cols], expected_short_names)

    def test_tabulation_sheet_and_csv_export_multi_group_students(self):
        """
        Verify that in tabulation sheet and CSV export:
        - Students from Science, Humanities, and Business Studies align into the same 12 columns
        - Each student's cell displays their specific subject (e.g. Physics vs History vs Accounting)
        - No column shows 'N/A' for enrolled students sitting their track's subject
        """
        exam = Exam.objects.create(name="Annual Exam Class 10", session=self.session, start_date=date(2026, 11, 1), end_date=date(2026, 11, 15))

        # Subjects
        subjects_spec = [
            ("BANGLA 1ST PAPER", "BAN101", "General", 100, 70, 30, 0),
            ("MATHEMATICS", "MATH101", "General", 100, 70, 30, 0),
            ("ISLAM AND MORALITY EDUCATION", "ISL101", "Islam only", 100, 70, 30, 0),
            ("HINDU AND MORALITY EDUCATION", "HIN101", "Hindu only", 100, 70, 30, 0),
            ("SCIENCE", "SCI101", "Humanities and Business Studies only", 100, 70, 30, 0),
            ("BANGLADESH AND GLOBAL STUDIES", "BGS101", "Science only", 100, 70, 30, 0),
            ("PHYSICS", "PHY101", "Science only", 100, 50, 25, 25),
            ("HISTORY OF BANGLADESH AND WORLD CIVILIZATION", "HIS101", "Humanities only", 100, 70, 30, 0),
            ("ACCOUNTING", "ACC101", "Business Studies only", 100, 70, 30, 0),
            ("HIGHER MATHS", "HMATH101", "Science only", 100, 50, 25, 25),
            ("AGRICULTURE", "AGR101", "Humanities and Business Studies only", 100, 50, 25, 25),
        ]
        es_dict = {}
        for name, code, grp, full, cq, mcq, pr in subjects_spec:
            s, _ = Subject.objects.get_or_create(code=code, defaults={
                'name': name, 'group': grp, 'full_marks': full,
                'has_cq': cq > 0, 'cq_full_marks': cq,
                'has_mcq': mcq > 0, 'mcq_full_marks': mcq,
                'has_practical': pr > 0, 'practical_full_marks': pr,
            })
            es = ExamSubject.objects.create(
                exam=exam, class_level=self.class10, subject=s, full_marks=full, pass_marks=33,
                has_cq=cq > 0, cq_full_marks=cq, has_mcq=mcq > 0, mcq_full_marks=mcq,
                has_practical=pr > 0, practical_full_marks=pr
            )
            es_dict[code] = es

        # Student 1: Science, Muslim
        s_sci = Student.objects.create(
            admission_number="ADM-SCI-01", first_name="Albert", last_name="Einstein",
            gender="M", religion="Islam", date_of_birth=date(2010, 1, 1),
            parent_name="P1", parent_phone="555-001"
        )
        StudentEnrollment.objects.create(
            student=s_sci, session=self.session, class_level=self.class10,
            section=self.section, roll_number=1, group="Science"
        )
        StudentMark.objects.create(student=s_sci, exam_subject=es_dict['BAN101'], marks_obtained=80, cq_marks=55, mcq_marks=25)
        StudentMark.objects.create(student=s_sci, exam_subject=es_dict['MATH101'], marks_obtained=90, cq_marks=65, mcq_marks=25)
        StudentMark.objects.create(student=s_sci, exam_subject=es_dict['ISL101'], marks_obtained=85, cq_marks=60, mcq_marks=25)
        StudentMark.objects.create(student=s_sci, exam_subject=es_dict['BGS101'], marks_obtained=75, cq_marks=50, mcq_marks=25)
        StudentMark.objects.create(student=s_sci, exam_subject=es_dict['PHY101'], marks_obtained=88, cq_marks=45, mcq_marks=21, practical_marks=22)
        StudentMark.objects.create(student=s_sci, exam_subject=es_dict['HMATH101'], marks_obtained=92, cq_marks=48, mcq_marks=22, practical_marks=22)

        # Student 2: Humanities, Hindu
        s_hum = Student.objects.create(
            admission_number="ADM-HUM-01", first_name="Rabindranath", last_name="Tagore",
            gender="M", religion="Hinduism", date_of_birth=date(2010, 2, 2),
            parent_name="P2", parent_phone="555-002"
        )
        StudentEnrollment.objects.create(
            student=s_hum, session=self.session, class_level=self.class10,
            section=self.section, roll_number=2, group="Humanities"
        )
        StudentMark.objects.create(student=s_hum, exam_subject=es_dict['BAN101'], marks_obtained=95, cq_marks=68, mcq_marks=27)
        StudentMark.objects.create(student=s_hum, exam_subject=es_dict['MATH101'], marks_obtained=60, cq_marks=40, mcq_marks=20)
        StudentMark.objects.create(student=s_hum, exam_subject=es_dict['HIN101'], marks_obtained=88, cq_marks=62, mcq_marks=26)
        StudentMark.objects.create(student=s_hum, exam_subject=es_dict['SCI101'], marks_obtained=70, cq_marks=48, mcq_marks=22)
        StudentMark.objects.create(student=s_hum, exam_subject=es_dict['HIS101'], marks_obtained=82, cq_marks=57, mcq_marks=25)
        StudentMark.objects.create(student=s_hum, exam_subject=es_dict['AGR101'], marks_obtained=80, cq_marks=42, mcq_marks=19, practical_marks=19)

        # Student 3: Business Studies, Muslim
        s_bus = Student.objects.create(
            admission_number="ADM-BUS-01", first_name="Warren", last_name="Buffett",
            gender="M", religion="Islam", date_of_birth=date(2010, 3, 3),
            parent_name="P3", parent_phone="555-003"
        )
        StudentEnrollment.objects.create(
            student=s_bus, session=self.session, class_level=self.class10,
            section=self.section, roll_number=3, group="Business Studies"
        )
        StudentMark.objects.create(student=s_bus, exam_subject=es_dict['BAN101'], marks_obtained=75, cq_marks=50, mcq_marks=25)
        StudentMark.objects.create(student=s_bus, exam_subject=es_dict['MATH101'], marks_obtained=85, cq_marks=60, mcq_marks=25)
        StudentMark.objects.create(student=s_bus, exam_subject=es_dict['ISL101'], marks_obtained=80, cq_marks=55, mcq_marks=25)
        StudentMark.objects.create(student=s_bus, exam_subject=es_dict['SCI101'], marks_obtained=68, cq_marks=45, mcq_marks=23)
        StudentMark.objects.create(student=s_bus, exam_subject=es_dict['ACC101'], marks_obtained=94, cq_marks=68, mcq_marks=26)
        StudentMark.objects.create(student=s_bus, exam_subject=es_dict['AGR101'], marks_obtained=78, cq_marks=40, mcq_marks=19, practical_marks=19)

        # Request Tabulation Sheet
        params = {'exam': exam.id, 'class_level': self.class10.id, 'section': self.section.id}
        res = self.client.get(reverse('tabulation_sheet'), params)
        self.assertEqual(res.status_code, 200)

        cols = res.context['tabulation_columns']
        col_names = [c['name'] for c in cols]
        self.assertIn('Religion', col_names)
        self.assertIn('Science/BGDS', col_names)
        self.assertIn('Physics/History/Accounting', col_names)
        self.assertIn('Highermaths/Agriculture', col_names)

        rows = res.context['student_rows']
        self.assertEqual(len(rows), 3)

        row_sci = next(r for r in rows if r['student'].id == s_sci.id)
        row_hum = next(r for r in rows if r['student'].id == s_hum.id)
        row_bus = next(r for r in rows if r['student'].id == s_bus.id)

        # Find column indices
        idx_rel = col_names.index('Religion')
        idx_sci_bgs = col_names.index('Science/BGDS')
        idx_phy_his_acc = col_names.index('Physics/History/Accounting')
        idx_hmath_agr = col_names.index('Highermaths/Agriculture')

        # Check Science student's subjects in combined columns
        self.assertEqual(row_sci['sub_marks'][idx_rel]['subject_short'], 'Islam')
        self.assertEqual(row_sci['sub_marks'][idx_rel]['score'], 85)
        self.assertEqual(row_sci['sub_marks'][idx_sci_bgs]['subject_short'], 'BGDS')
        self.assertEqual(row_sci['sub_marks'][idx_sci_bgs]['score'], 75)
        self.assertEqual(row_sci['sub_marks'][idx_phy_his_acc]['subject_short'], 'Phy')
        self.assertEqual(row_sci['sub_marks'][idx_phy_his_acc]['score'], 88)
        self.assertEqual(row_sci['sub_marks'][idx_hmath_agr]['subject_short'], 'H.Math')
        self.assertEqual(row_sci['sub_marks'][idx_hmath_agr]['score'], 92)

        # Check Humanities student's subjects in combined columns
        self.assertEqual(row_hum['sub_marks'][idx_rel]['subject_short'], 'Hindu')
        self.assertEqual(row_hum['sub_marks'][idx_rel]['score'], 88)
        self.assertEqual(row_hum['sub_marks'][idx_sci_bgs]['subject_short'], 'Sci')
        self.assertEqual(row_hum['sub_marks'][idx_sci_bgs]['score'], 70)
        self.assertEqual(row_hum['sub_marks'][idx_phy_his_acc]['subject_short'], 'Hist')
        self.assertEqual(row_hum['sub_marks'][idx_phy_his_acc]['score'], 82)
        self.assertEqual(row_hum['sub_marks'][idx_hmath_agr]['subject_short'], 'Agri')
        self.assertEqual(row_hum['sub_marks'][idx_hmath_agr]['score'], 80)

        # Check Business Studies student's subjects in combined columns
        self.assertEqual(row_bus['sub_marks'][idx_rel]['subject_short'], 'Islam')
        self.assertEqual(row_bus['sub_marks'][idx_rel]['score'], 80)
        self.assertEqual(row_bus['sub_marks'][idx_sci_bgs]['subject_short'], 'Sci')
        self.assertEqual(row_bus['sub_marks'][idx_sci_bgs]['score'], 68)
        self.assertEqual(row_bus['sub_marks'][idx_phy_his_acc]['subject_short'], 'Acc')
        self.assertEqual(row_bus['sub_marks'][idx_phy_his_acc]['score'], 94)
        self.assertEqual(row_bus['sub_marks'][idx_hmath_agr]['subject_short'], 'Agri')
        self.assertEqual(row_bus['sub_marks'][idx_hmath_agr]['score'], 78)

        # None of the enrolled students should have N/A for their group subjects
        for r in [row_sci, row_hum, row_bus]:
            for sm in r['sub_marks']:
                self.assertNotEqual(sm['score'], 'N/A')

        # Check HTML renders shortened names for headers and keeps grid cells clean
        html = res.content.decode('utf-8')
        self.assertIn("Phy/Hist/Acc", html)
        self.assertIn("H.Math/Agri", html)
        self.assertIn("Sci/BGDS", html)
        # Verify subject name badges inside the grid cells are removed (only column headings remain)
        self.assertNotIn('<div class="badge bg-light text-secondary border mb-1"', html)
        # Cell retains title / data-subject attributes for accessibility/tooltips
        self.assertIn('data-subject="Phy"', html)
        self.assertIn('data-subject="Hist"', html)
        self.assertIn('data-subject="Acc"', html)
        self.assertIn('data-subject="H.Math"', html)
        self.assertIn('data-subject="Agri"', html)
        self.assertIn('data-subject="Sci"', html)
        self.assertIn('data-subject="Hindu"', html)
        self.assertIn('data-subject="Islam"', html)

        # Check CSV Export
        csv_res = self.client.get(reverse('export_tabulation_csv'), params)
        self.assertEqual(csv_res.status_code, 200)
        csv_content = csv_res.content.decode('utf-8')

        # Headers
        self.assertIn("Physics/History/Accounting Subject", csv_content)
        self.assertIn("Religion Subject", csv_content)
        self.assertIn("Science/BGDS Subject", csv_content)
        self.assertIn("Highermaths/Agriculture Subject", csv_content)

        # Rows have student names and their respective subjects
        self.assertIn("Albert Einstein", csv_content)
        self.assertIn("Physics", csv_content)
        self.assertIn("Rabindranath Tagore", csv_content)
        self.assertIn("History", csv_content)
        self.assertIn("Warren Buffett", csv_content)
        self.assertIn("Accounting", csv_content)

    def test_tabulation_with_all_subjects_whether_marks_inserted_or_not(self):
        """
        Verify that tabulation sheet automatically creates/includes all subjects offered
        to a class even if marks have not been inserted for some or all subjects.
        """
        exam = Exam.objects.create(
            name="Term Exam All Subjects", session=self.session,
            start_date=date(2026, 11, 1), end_date=date(2026, 11, 15)
        )

        # 21 NCTB subjects
        subjects_spec = [
            ("BANGLA 1ST PAPER", "BAN101", "General", 100),
            ("BANGLA 2ND PAPER", "BAN102", "General", 100),
            ("ENGLISH 1ST PAPER", "ENG101", "General", 100),
            ("ENGLISH 2ND PAPER", "ENG102", "General", 100),
            ("MATHEMATICS", "MATH101", "General", 100),
            ("ISLAM AND MORALITY EDUCATION", "ISL101", "Islam only", 100),
            ("HINDU AND MORALITY EDUCATION", "HIN101", "Hindu only", 100),
            ("ICT", "ICT101", "General", 50),
            ("SCIENCE", "SCI101", "Humanities and Business Studies only", 100),
            ("BANGLADESH AND GLOBAL STUDIES", "BGS101", "Science only", 100),
            ("PHYSICS", "PHY101", "Science only", 100),
            ("HISTORY OF BANGLADESH AND WORLD CIVILIZATION", "HIS101", "Humanities only", 100),
            ("ACCOUNTING", "ACC101", "Business Studies only", 100),
            ("CHEMISTRY", "CHE101", "Science only", 100),
            ("GEOGRAPHY", "GEO101", "Humanities only", 100),
            ("FINANCE AND BANKING", "FIN101", "Business Studies only", 100),
            ("BIOLOGY", "BIO101", "Science only", 100),
            ("CIVICS AND CITIZENSHIP", "CIV101", "Humanities only", 100),
            ("BUSINESS ENTREPRENEURSHIP", "BUE101", "Business Studies only", 100),
            ("HIGHER MATHS", "HMATH101", "Science only", 100),
            ("AGRICULTURE", "AGR101", "Humanities and Business Studies only", 100),
        ]
        all_subs = []
        for name, code, grp, full in subjects_spec:
            s, _ = Subject.objects.get_or_create(code=code, defaults={
                'name': name, 'group': grp, 'full_marks': full
            })
            all_subs.append(s)

        # Assign all 21 subjects to Class 10 offered_subjects
        self.class10.offered_subjects.set(all_subs)

        # Verify NO ExamSubjects exist yet for this exam
        self.assertEqual(ExamSubject.objects.filter(exam=exam, class_level=self.class10).count(), 0)

        # Enrolled student
        student = Student.objects.create(
            admission_number="ADM-PARTIAL-01", first_name="Marie", last_name="Curie",
            gender="F", religion="Islam", date_of_birth=date(2010, 5, 5),
            parent_name="Parent Curie", parent_phone="555-999"
        )
        StudentEnrollment.objects.create(
            student=student, session=self.session, class_level=self.class10,
            section=self.section, roll_number=1, group="Science"
        )

        # Only insert mark for BAN101 (Bangla 1st Paper), leave all 20 other subjects UNINSERTED
        sub_ban1 = next(s for s in all_subs if s.code == 'BAN101')
        es_ban1 = ExamSubject.objects.create(
            exam=exam, class_level=self.class10, subject=sub_ban1,
            full_marks=100, pass_marks=33, has_cq=True, cq_full_marks=70, has_mcq=True, mcq_full_marks=30
        )
        StudentMark.objects.create(student=student, exam_subject=es_ban1, marks_obtained=85, cq_marks=60, mcq_marks=25)

        # Request Tabulation Sheet
        params = {'exam': exam.id, 'class_level': self.class10.id, 'section': self.section.id}
        res = self.client.get(reverse('tabulation_sheet'), params)
        self.assertEqual(res.status_code, 200)

        # All 21 subjects now have ExamSubjects created automatically
        self.assertEqual(ExamSubject.objects.filter(exam=exam, class_level=self.class10).count(), 21)

        # Tabulation columns must contain all 12 consolidated columns
        cols = res.context['tabulation_columns']
        self.assertEqual(len(cols), 12)
        col_names = [c['name'] for c in cols]
        self.assertIn("Bangla 1st", col_names)
        self.assertIn("Physics/History/Accounting", col_names)
        self.assertIn("Chemistry/Geography/Finance&Banking", col_names)
        self.assertIn("Biology/Civics&Citizenship/Business Entrepreneurship", col_names)
        self.assertIn("Highermaths/Agriculture", col_names)

        # Marie Curie's row has 12 sub_marks
        rows = res.context['student_rows']
        self.assertEqual(len(rows), 1)
        marie_sub_marks = rows[0]['sub_marks']
        self.assertEqual(len(marie_sub_marks), 12)

        # Bangla 1st has entered score 85
        idx_ban1 = col_names.index("Bangla 1st")
        self.assertEqual(marie_sub_marks[idx_ban1]['score'], 85)

        # Uninserted subjects have '-' as score, but identify her track subject (Physics, Chemistry, etc.)
        idx_phy = col_names.index("Physics/History/Accounting")
        self.assertEqual(marie_sub_marks[idx_phy]['score'], '-')
        self.assertEqual(marie_sub_marks[idx_phy]['subject_short'], 'Phy')

        idx_che = col_names.index("Chemistry/Geography/Finance&Banking")
        self.assertEqual(marie_sub_marks[idx_che]['score'], '-')
        self.assertEqual(marie_sub_marks[idx_che]['subject_short'], 'Chem')

        idx_bio = col_names.index("Biology/Civics&Citizenship/Business Entrepreneurship")
        self.assertEqual(marie_sub_marks[idx_bio]['score'], '-')
        self.assertEqual(marie_sub_marks[idx_bio]['subject_short'], 'Bio')

        idx_hmath = col_names.index("Highermaths/Agriculture")
        self.assertEqual(marie_sub_marks[idx_hmath]['score'], '-')
        self.assertEqual(marie_sub_marks[idx_hmath]['subject_short'], 'H.Math')

        # Tabulation page HTML renders shortened headers
        tab_html = res.content.decode('utf-8')
        self.assertIn("Phy/Hist/Acc", tab_html)
        self.assertIn("Chem/Geo/Fin", tab_html)
        self.assertIn("Bio/Civ/B.Ent", tab_html)
        self.assertIn("H.Math/Agri", tab_html)
        self.assertIn("Sci/BGDS", tab_html)
        self.assertIn("Math", tab_html)
        self.assertIn("Phy", tab_html)
        self.assertIn("Chem", tab_html)
        self.assertIn("Bio", tab_html)
        self.assertIn("H.Math", tab_html)

        # CSV export also outputs all 12 consolidated columns
        csv_res = self.client.get(reverse('export_tabulation_csv'), params)
        self.assertEqual(csv_res.status_code, 200)
        csv_content = csv_res.content.decode('utf-8')
        self.assertIn("Physics/History/Accounting Subject", csv_content)
        self.assertIn("Chemistry/Geography/Finance&Banking Subject", csv_content)
        self.assertIn("Marie Curie", csv_content)

    def test_marksheet_web_and_pdf_include_all_applicable_curriculum_subjects(self):
        """
        Tests that both web report card and PDF report card display all applicable
        curriculum subjects (filtered by student religion and group), whether marks
        are entered or not, with shortened names, '-' for unentered marks, and fitting on 1 A4 page.
        """
        exam = Exam.objects.create(
            name="Final Examination 2026",
            session=self.session,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 15),
            is_published=True
        )
        cl9 = ClassLevel.objects.create(name="Class 9 Tests", numeric_order=9)
        sec9 = Section.objects.create(class_level=cl9, name="Science-A")

        subs_def = [
            ("BAN101", "BANGLA 1ST PAPER", False, False, "General"),
            ("BAN102", "BANGLA 2ND PAPER", False, False, "General"),
            ("ENG101", "ENGLISH 1ST PAPER", False, False, "General"),
            ("ENG102", "ENGLISH 2ND PAPER", False, False, "General"),
            ("MATH101", "MATHEMATICS", False, False, "General"),
            ("ISL101", "ISLAM AND MORALITY EDUCATION", False, False, "Islam only"),
            ("HIN101", "HINDU AND MORALITY EDUCATION", False, False, "Hindu only"),
            ("ICT101", "ICT", False, False, "General"),
            ("BGS101", "BANGLADESH AND GLOBAL STUDIES", False, False, "Science only"),
            ("PHY101", "PHYSICS", True, False, "Science only"),
            ("CHE101", "CHEMISTRY", True, False, "Science only"),
            ("BIO101", "BIOLOGY", True, False, "Science only"),
            ("HMATH101", "HIGHER MATHS", True, True, "Science only"),
            ("HIS101", "HISTORY OF BANGLADESH AND WORLD CIVILIZATION", False, False, "Humanities only"),
        ]

        created_subs = {}
        for code, name, has_pr, is_opt, grp in subs_def:
            s = Subject.objects.create(
                name=name, code=code, group=grp,
                full_marks=50.00 if code == 'ICT101' else 100.00,
                pass_marks=17.00 if code == 'ICT101' else 33.00,
                has_cq=not (code == 'ICT101'),
                cq_full_marks=50.00 if has_pr else 70.00,
                cq_pass_marks=17.00 if has_pr else 23.00,
                has_mcq=True,
                mcq_full_marks=25.00 if has_pr else 30.00,
                mcq_pass_marks=8.00 if has_pr else 10.00,
                has_practical=has_pr,
                practical_full_marks=25.00 if has_pr else 0.00,
                practical_pass_marks=8.00 if has_pr else 0.00,
                is_optional=is_opt
            )
            s.classes.add(cl9)
            created_subs[code] = s

        # Student 1: Muslim Science student
        std_sci = Student.objects.create(
            admission_number="ADM-SCI-01",
            first_name="Rahim",
            last_name="Uddin",
            religion="Islam",
            gender="M",
            date_of_birth=date(2010, 1, 1)
        )
        enr_sci = StudentEnrollment.objects.create(
            student=std_sci, session=self.session, class_level=cl9,
            section=sec9, roll_number=1, group="Science"
        )

        # Enter marks for ONLY Bangla 1st & 2nd
        es_ban1 = ExamSubject.objects.create(
            exam=exam, class_level=cl9, subject=created_subs['BAN101'],
            full_marks=100.00, pass_marks=33.00, has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00
        )
        es_ban2 = ExamSubject.objects.create(
            exam=exam, class_level=cl9, subject=created_subs['BAN102'],
            full_marks=100.00, pass_marks=33.00, has_cq=True, cq_full_marks=70.00, cq_pass_marks=23.00,
            has_mcq=True, mcq_full_marks=30.00, mcq_pass_marks=10.00
        )
        StudentMark.objects.create(
            exam_subject=es_ban1, student=std_sci,
            cq_marks=55.00, mcq_marks=25.00, marks_obtained=80.00
        )
        StudentMark.objects.create(
            exam_subject=es_ban2, student=std_sci,
            cq_marks=58.00, mcq_marks=26.00, marks_obtained=84.00
        )

        # 1. Test get_student_marksheet_marks
        ms_marks = get_student_marksheet_marks(std_sci, exam, class_level=cl9)
        self.assertEqual(len(ms_marks), 12)
        short_names = [m.short_name for m in ms_marks]
        self.assertIn("Bangla 1st", short_names)
        self.assertIn("Bangla 2nd", short_names)
        self.assertIn("English 1st", short_names)
        self.assertIn("Mathematics", short_names)
        self.assertIn("Islam", short_names)
        self.assertNotIn("Hinduism", short_names)
        self.assertNotIn("History", short_names)
        self.assertIn("Physics", short_names)
        self.assertIn("Higher Maths", short_names)

        # 2. Test Web Report Card
        url = reverse('report_card', args=[std_sci.id, exam.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.context['marks']), 12)
        self.assertTrue(res.context['is_incomplete'])
        self.assertEqual(res.context['overall_grade'], '-')
        self.assertContains(res, "Bangla 1st")
        self.assertContains(res, "Physics")
        self.assertContains(res, "Higher Maths")
        self.assertContains(res, "Pending")
        self.assertContains(res, "INCOMPLETE")

        # 3. Test PDF Report Card
        pdf_url = reverse('report_card_pdf', args=[std_sci.id, exam.id])
        pdf_res = self.client.get(pdf_url)
        self.assertEqual(pdf_res.status_code, 200)
        self.assertEqual(pdf_res['Content-Type'], 'application/pdf')
        pages = re.findall(rb'/Type\s*/Page\b', pdf_res.content)
        self.assertEqual(len(pages), 1)

        # 4. Test Hindu student gets Hinduism and not Islam
        std_hin = Student.objects.create(
            admission_number="ADM-SCI-02",
            first_name="Priya",
            last_name="Devi",
            religion="Hinduism",
            gender="F",
            date_of_birth=date(2010, 5, 5)
        )
        StudentEnrollment.objects.create(
            student=std_hin, session=self.session, class_level=cl9,
            section=sec9, roll_number=2, group="Science"
        )
        hin_marks = get_student_marksheet_marks(std_hin, exam, class_level=cl9)
        hin_short_names = [m.short_name for m in hin_marks]
        self.assertIn("Hinduism", hin_short_names)
        self.assertNotIn("Islam", hin_short_names)
        self.assertEqual(len(hin_marks), 12)


class MarksheetNavigationAndSearchTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(
            username='admin_nav_test',
            password='password',
            role=User.Role.ADMIN
        )
        self.client.force_login(self.admin)

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00)
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=79.99, grade_point=3.00)
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00)

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Class 9", numeric_order=9)
        self.section = Section.objects.create(name="Section A", class_level=self.class_level)

        self.subject = Subject.objects.create(
            name="Bangla 1st Paper",
            code="BAN101",
            full_marks=100.00,
            pass_marks=33.00,
            group="General"
        )
        self.subject.classes.add(self.class_level)

        self.exam = Exam.objects.create(
            name="Annual Exam 2026",
            session=self.session,
            start_date=date(2026, 11, 1),
            end_date=date(2026, 11, 20),
            is_published=True
        )

        self.exam_subject = ExamSubject.objects.create(
            exam=self.exam,
            class_level=self.class_level,
            subject=self.subject,
            full_marks=100.00,
            pass_marks=33.00,
            has_cq=True,
            cq_full_marks=70.00,
            cq_pass_marks=23.00,
            has_mcq=True,
            mcq_full_marks=30.00,
            mcq_pass_marks=10.00
        )

        # Create 3 enrolled students in Section A
        self.std1 = Student.objects.create(
            admission_number="ADM-001",
            first_name="Alice",
            last_name="Alom",
            religion="Islam",
            gender="F",
            date_of_birth=date(2010, 1, 10)
        )
        self.enr1 = StudentEnrollment.objects.create(
            student=self.std1,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=1,
            group="Science"
        )
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.std1,
            marks_obtained=85.00,
            cq_marks=60.00,
            mcq_marks=25.00
        )

        self.std2 = Student.objects.create(
            admission_number="ADM-002",
            first_name="Bob",
            last_name="Barua",
            religion="Islam",
            gender="M",
            date_of_birth=date(2010, 2, 15)
        )
        self.enr2 = StudentEnrollment.objects.create(
            student=self.std2,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=2,
            group="Science"
        )
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.std2,
            marks_obtained=75.00,
            cq_marks=50.00,
            mcq_marks=25.00
        )

        self.std3 = Student.objects.create(
            admission_number="ADM-003",
            first_name="Charlie",
            last_name="Chowdhury",
            religion="Islam",
            gender="M",
            date_of_birth=date(2010, 3, 20)
        )
        self.enr3 = StudentEnrollment.objects.create(
            student=self.std3,
            session=self.session,
            class_level=self.class_level,
            section=self.section,
            roll_number=3,
            group="Science"
        )
        StudentMark.objects.create(
            exam_subject=self.exam_subject,
            student=self.std3,
            marks_obtained=65.00,
            cq_marks=45.00,
            mcq_marks=20.00
        )

    def test_sequential_navigation_first_middle_last_students(self):
        """
        Verify prev_student, next_student, current_student_index, and total_nav_students
        correctly reflect order by roll number for first, middle, and last students.
        """
        # First student (Roll 1)
        res1 = self.client.get(reverse('report_card', args=[self.std1.id, self.exam.id]))
        self.assertEqual(res1.status_code, 200)
        self.assertIsNone(res1.context['prev_student'])
        self.assertIsNotNone(res1.context['next_student'])
        self.assertEqual(res1.context['next_student']['id'], self.std2.id)
        self.assertEqual(res1.context['current_student_index'], 1)
        self.assertEqual(res1.context['total_nav_students'], 3)

        # Middle student (Roll 2)
        res2 = self.client.get(reverse('report_card', args=[self.std2.id, self.exam.id]))
        self.assertEqual(res2.status_code, 200)
        self.assertIsNotNone(res2.context['prev_student'])
        self.assertEqual(res2.context['prev_student']['id'], self.std1.id)
        self.assertIsNotNone(res2.context['next_student'])
        self.assertEqual(res2.context['next_student']['id'], self.std3.id)
        self.assertEqual(res2.context['current_student_index'], 2)
        self.assertEqual(res2.context['total_nav_students'], 3)

        # Last student (Roll 3)
        res3 = self.client.get(reverse('report_card', args=[self.std3.id, self.exam.id]))
        self.assertEqual(res3.status_code, 200)
        self.assertIsNotNone(res3.context['prev_student'])
        self.assertEqual(res3.context['prev_student']['id'], self.std2.id)
        self.assertIsNone(res3.context['next_student'])
        self.assertEqual(res3.context['current_student_index'], 3)
        self.assertEqual(res3.context['total_nav_students'], 3)

    def test_navigation_html_elements_and_print_exclusion(self):
        """
        Verify that report_card.html renders navigation buttons, select list, search input,
        and ensures no-print classes and styles are applied.
        """
        res1 = self.client.get(reverse('report_card', args=[self.std1.id, self.exam.id]))
        self.assertEqual(res1.status_code, 200)

        # Toolbar must carry no-print
        self.assertContains(res1, 'student-nav-toolbar')
        self.assertContains(res1, 'no-print student-nav-toolbar')

        # First student: disabled Prev button, enabled Next button
        self.assertContains(res1, '<button class="btn btn-outline-secondary fw-semibold d-inline-flex align-items-center gap-1" disabled id="btnPrevStudent">')
        next_url = reverse('report_card', args=[self.std2.id, self.exam.id])
        self.assertContains(res1, f'href="{next_url}"')

        # Search box with datalist and select dropdown
        self.assertContains(res1, 'id="studentSearchInput"')
        self.assertContains(res1, 'id="studentsSearchDatalist"')
        self.assertContains(res1, 'id="studentSelectNav"')
        self.assertContains(res1, 'Alice Alom')
        self.assertContains(res1, 'Bob Barua')
        self.assertContains(res1, 'Charlie Chowdhury')

        # Position indicator
        self.assertContains(res1, 'Roll #1')
        self.assertContains(res1, '(1 of 3)')

        # Third student: disabled Next button
        res3 = self.client.get(reverse('report_card', args=[self.std3.id, self.exam.id]))
        self.assertContains(res3, '<button class="btn btn-outline-secondary fw-semibold d-inline-flex align-items-center gap-1" disabled id="btnNextStudent">')
        prev_url = reverse('report_card', args=[self.std2.id, self.exam.id])
        self.assertContains(res3, f'href="{prev_url}"')

    def test_student_role_security_and_hidden_navigation(self):
        """
        Verify that when a student is logged in:
        1. They can access their own published report card.
        2. Navigation controls and search are hidden (cannot navigate to other students).
        3. Access to another student's report card is blocked with a redirect.
        4. If exam is not published, accessing report card is blocked.
        """
        student_user = User.objects.create_user(
            username='student_alice',
            password='password',
            role=User.Role.STUDENT
        )
        self.std1.user = student_user
        self.std1.save()

        # Log in as Alice
        self.client.force_login(student_user)

        # 1. Alice views her own published report card -> Allowed, but NO navigation toolbar
        res = self.client.get(reverse('report_card', args=[self.std1.id, self.exam.id]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['nav_students'], [])
        self.assertIsNone(res.context['prev_student'])
        self.assertIsNone(res.context['next_student'])
        self.assertNotContains(res, 'student-nav-toolbar')
        self.assertNotContains(res, 'id="studentSearchInput"')

        # 2. Alice tries to view Bob's report card -> Redirected to student portal
        res_bob = self.client.get(reverse('report_card', args=[self.std2.id, self.exam.id]))
        self.assertEqual(res_bob.status_code, 302)
        self.assertRedirects(res_bob, reverse('student_portal'))

        # 3. Unpublished exam -> Redirected
        self.exam.is_published = False
        self.exam.save()
        res_unpub = self.client.get(reverse('report_card', args=[self.std1.id, self.exam.id]))
        self.assertEqual(res_unpub.status_code, 302)
        self.assertRedirects(res_unpub, reverse('student_portal'))

    def test_single_student_in_section(self):
        """
        When there is only one student in a section, navigation handles it gracefully:
        Prev and Next are both None, and both buttons are disabled.
        """
        single_class = ClassLevel.objects.create(name="Class 8 Single", numeric_order=8)
        single_sec = Section.objects.create(name="Section S", class_level=single_class)
        solo_std = Student.objects.create(
            admission_number="ADM-SOLO",
            first_name="Solo",
            last_name="Student",
            religion="Islam",
            gender="M",
            date_of_birth=date(2011, 4, 1)
        )
        StudentEnrollment.objects.create(
            student=solo_std,
            session=self.session,
            class_level=single_class,
            section=single_sec,
            roll_number=1
        )
        es_solo = ExamSubject.objects.create(
            exam=self.exam,
            class_level=single_class,
            subject=self.subject,
            full_marks=100.00,
            pass_marks=33.00
        )
        StudentMark.objects.create(
            exam_subject=es_solo,
            student=solo_std,
            marks_obtained=80.00
        )

        res = self.client.get(reverse('report_card', args=[solo_std.id, self.exam.id]))
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(res.context['prev_student'])
        self.assertIsNone(res.context['next_student'])
        self.assertEqual(res.context['current_student_index'], 1)
        self.assertEqual(res.context['total_nav_students'], 1)
        self.assertContains(res, '<button class="btn btn-outline-secondary fw-semibold d-inline-flex align-items-center gap-1" disabled id="btnPrevStudent">')
        self.assertContains(res, '<button class="btn btn-outline-secondary fw-semibold d-inline-flex align-items-center gap-1" disabled id="btnNextStudent">')


class DualReportCardViewTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser('admin_dual', 'admin_dual@test.com', 'password123')
        self.client.login(username='admin_dual', password='password123')

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00, remark='Outstanding')
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00, remark='Very Good')
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=69.99, grade_point=3.00, remark='Good')
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00, remark='Fail')

        self.session = AcademicSession.objects.create(
            name="2026-2027",
            start_date=date(2026, 1, 1),
            end_date=date(2026, 12, 31),
            is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Grade 6", numeric_order=6)
        self.section = Section.objects.create(name="A", class_level=self.class_level)

        self.sub_bangla = Subject.objects.create(name="Bangla", code="101", full_marks=100.00, pass_marks=33.00)
        self.sub_english = Subject.objects.create(name="English", code="107", full_marks=100.00, pass_marks=33.00)
        self.class_level.offered_subjects.add(self.sub_bangla, self.sub_english)

        self.exam1 = Exam.objects.create(
            name="Half Yearly Exam",
            session=self.session,
            start_date=date(2026, 6, 15),
            end_date=date(2026, 6, 30),
            is_published=True
        )
        self.exam2 = Exam.objects.create(
            name="Annual Exam",
            session=self.session,
            start_date=date(2026, 11, 15),
            end_date=date(2026, 11, 30),
            is_published=True
        )

        # Exam 1 subjects
        self.es1_bangla = ExamSubject.objects.create(
            exam=self.exam1, class_level=self.class_level, subject=self.sub_bangla, full_marks=100.00, pass_marks=33.00
        )
        self.es1_english = ExamSubject.objects.create(
            exam=self.exam1, class_level=self.class_level, subject=self.sub_english, full_marks=100.00, pass_marks=33.00
        )

        # Exam 2 subjects
        self.es2_bangla = ExamSubject.objects.create(
            exam=self.exam2, class_level=self.class_level, subject=self.sub_bangla, full_marks=100.00, pass_marks=33.00
        )
        self.es2_english = ExamSubject.objects.create(
            exam=self.exam2, class_level=self.class_level, subject=self.sub_english, full_marks=100.00, pass_marks=33.00
        )

        # Students 1 & 2
        self.student1 = Student.objects.create(
            admission_number="ADM-D01", first_name="Amina", last_name="Rahman",
            religion="Islam", gender="F", date_of_birth=date(2013, 2, 10)
        )
        self.enr1 = StudentEnrollment.objects.create(
            student=self.student1, session=self.session, class_level=self.class_level, section=self.section, roll_number=1
        )

        self.student2 = Student.objects.create(
            admission_number="ADM-D02", first_name="Tanvir", last_name="Ahmed",
            religion="Islam", gender="M", date_of_birth=date(2013, 5, 14)
        )
        self.enr2 = StudentEnrollment.objects.create(
            student=self.student2, session=self.session, class_level=self.class_level, section=self.section, roll_number=2
        )

        # Marks for Student 1 in Exam 1 (85, 75 -> GPA 4.5)
        StudentMark.objects.create(exam_subject=self.es1_bangla, student=self.student1, cq_marks=85.00)
        StudentMark.objects.create(exam_subject=self.es1_english, student=self.student1, cq_marks=75.00)

        # Marks for Student 1 in Exam 2 (90, 85 -> GPA 5.0)
        StudentMark.objects.create(exam_subject=self.es2_bangla, student=self.student1, cq_marks=90.00)
        StudentMark.objects.create(exam_subject=self.es2_english, student=self.student1, cq_marks=85.00)

    def test_dual_report_card_view_default_exams(self):
        url = reverse('dual_report_card', args=[self.student1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/dual_report_card.html')

        # Check context
        self.assertEqual(res.context['student'], self.student1)
        self.assertEqual(res.context['exam1'], self.exam1)
        self.assertEqual(res.context['exam2'], self.exam2)

        # Check marksheets
        ms1 = res.context['marksheet1']
        ms2 = res.context['marksheet2']
        self.assertIsNotNone(ms1)
        self.assertIsNotNone(ms2)
        self.assertEqual(ms1['total_obtained'], Decimal('160.00'))
        self.assertEqual(ms2['total_obtained'], Decimal('175.00'))
        self.assertEqual(ms1['gpa'], 4.5)
        self.assertEqual(ms2['gpa'], 5.0)

        # Progression diff
        self.assertEqual(res.context['gpa_diff'], 0.5)
        self.assertEqual(res.context['marks_diff'], 15.0)

        # Navigation
        self.assertEqual(res.context['current_student_index'], 1)
        self.assertEqual(res.context['total_nav_students'], 2)
        self.assertIsNone(res.context['prev_student'])
        self.assertEqual(res.context['next_student']['id'], self.student2.id)

        # Check rendered content contains key landscape elements
        self.assertContains(res, 'Dual Exam Marksheet (Landscape)')
        self.assertContains(res, 'size: A4 landscape')
        self.assertContains(res, 'Amina Rahman')
        self.assertContains(res, 'Half Yearly Exam')
        self.assertContains(res, 'Annual Exam')

    def test_dual_report_card_view_explicit_exam_ids(self):
        url = reverse('dual_report_card_exams', args=[self.student1.id, self.exam2.id, self.exam1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['exam1'], self.exam2)
        self.assertEqual(res.context['exam2'], self.exam1)
        # Reversed progression diff
        self.assertEqual(res.context['gpa_diff'], -0.5)

    def test_dual_report_card_student_role_security(self):
        # Create student user linked to student1
        student_user = User.objects.create_user('student_user', 'st@test.com', 'pass123')
        student_user.role = User.Role.STUDENT
        student_user.save()
        self.student1.user = student_user
        self.student1.save()

        self.client.login(username='student_user', password='pass123')

        # Accessing own dual report card -> 200 OK
        own_res = self.client.get(reverse('dual_report_card', args=[self.student1.id]))
        self.assertEqual(own_res.status_code, 200)

        # Accessing another student's dual report card -> redirect with error message
        other_res = self.client.get(reverse('dual_report_card', args=[self.student2.id]))
        self.assertEqual(other_res.status_code, 302)
        self.assertRedirects(other_res, reverse('student_portal'))

    def test_subject_level_delta_and_class_highest_in_dual_marksheet(self):
        url = reverse('dual_report_card', args=[self.student1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        ms2 = res.context['marksheet2']
        # Exam 2 vs Exam 1 for student1:
        # Bangla: 90 vs 85 -> diff = +5.0
        # English: 85 vs 75 -> diff = +10.0
        m2_bangla = next(m for m in ms2['marks'] if m.exam_subject.subject.code == '101')
        m2_english = next(m for m in ms2['marks'] if m.exam_subject.subject.code == '107')
        self.assertEqual(m2_bangla.subject_marks_diff, 5.0)
        self.assertEqual(m2_english.subject_marks_diff, 10.0)

        # Class highest check
        self.assertEqual(m2_bangla.class_highest, Decimal('90.00'))
        self.assertEqual(m2_english.class_highest, Decimal('85.00'))

    def test_batch_dual_report_cards_view(self):
        url = reverse('batch_dual_report_cards', args=[self.exam1.id, self.exam2.id, self.class_level.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/batch_dual_report_cards.html')
        self.assertEqual(res.context['total_students'], 2)
        self.assertEqual(len(res.context['student_cards']), 2)
        self.assertContains(res, 'Batch Dual Marksheets (Landscape)')
        self.assertContains(res, 'Amina Rahman')
        self.assertContains(res, 'Tanvir Ahmed')

        # Student cannot access batch report cards
        student_user = User.objects.create_user('st_batch_usr', 'stb@test.com', 'pass123')
        student_user.role = User.Role.STUDENT
        student_user.save()
        self.client.login(username='st_batch_usr', password='pass123')
        st_res = self.client.get(url)
        self.assertEqual(st_res.status_code, 302)
        self.assertRedirects(st_res, reverse('student_portal'))

    def test_dual_report_card_combined_bangla_display(self):
        """
        Verify that Dual Report Card displays combined Bangla companion papers with:
        - Total CQ (summed, not divided by 2)
        - Total MCQ (summed, not divided by 2)
        - Halved & rounded total marks
        - Combined Grade & GP merged with rowspan=2
        """
        # Add Bangla 2nd paper to curriculum
        sub_b2 = Subject.objects.create(
            name="Bangla 2nd Paper", code="102J",
            has_cq=True, cq_full_marks=35.00, cq_pass_marks=12.00,
            has_mcq=True, mcq_full_marks=15.00, mcq_pass_marks=5.00,
            full_marks=50.00, pass_marks=17.00
        )
        self.class_level.offered_subjects.add(sub_b2)
        es1_b2 = ExamSubject.objects.create(
            exam=self.exam1, class_level=self.class_level, subject=sub_b2,
            has_cq=True, cq_full_marks=35.00, cq_pass_marks=12.00,
            has_mcq=True, mcq_full_marks=15.00, mcq_pass_marks=5.00,
            full_marks=50.00, pass_marks=17.00
        )
        # Update es1_bangla to have CQ and MCQ flags
        self.es1_bangla.has_cq = True
        self.es1_bangla.cq_full_marks = 70.00
        self.es1_bangla.cq_pass_marks = 23.00
        self.es1_bangla.has_mcq = True
        self.es1_bangla.mcq_full_marks = 30.00
        self.es1_bangla.mcq_pass_marks = 10.00
        self.es1_bangla.save()

        # Update student1 marks: Bangla 1st (CQ 60, MCQ 25 = 85)
        m1 = StudentMark.objects.filter(exam_subject=self.es1_bangla, student=self.student1).first()
        m1.cq_marks = Decimal('60.00')
        m1.mcq_marks = Decimal('25.00')
        m1.marks_obtained = Decimal('85.00')
        m1.save()

        # Add Bangla 2nd mark for student1: CQ 30, MCQ 13 = 43
        StudentMark.objects.create(
            exam_subject=es1_b2, student=self.student1,
            cq_marks=Decimal('30.00'), mcq_marks=Decimal('13.00'),
            marks_obtained=Decimal('43.00')
        )

        self.client.login(username='admin_dual', password='password123')
        url = reverse('dual_report_card', args=[self.student1.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        # Expected:
        # Total CQ: 60 + 30 = 90
        # Total MCQ: 25 + 13 = 38
        # Halved & Rounded Total: ceil((85 + 43) / 2) = ceil(128 / 2) = 64
        self.assertContains(res, 'Comb: CQ 90 + MCQ 38 &rarr; Tot 64')
        self.assertContains(res, 'rowspan="2"')


class AnnualPromotionSheetTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_superuser('admin_promo', 'admin_promo@test.com', 'password123')
        self.client.login(username='admin_promo', password='password123')

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00, remark='Outstanding')
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00, remark='Very Good')
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=69.99, grade_point=3.00, remark='Good')
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00, remark='Fail')

        self.session = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        self.class_level = ClassLevel.objects.create(name="Grade 7", numeric_order=7)
        self.section = Section.objects.create(name="A", class_level=self.class_level)

        self.sub_bangla = Subject.objects.create(name="Bangla", code="101", full_marks=100.00, pass_marks=33.00)
        self.sub_math = Subject.objects.create(name="Math", code="109", full_marks=100.00, pass_marks=33.00)
        self.class_level.offered_subjects.add(self.sub_bangla, self.sub_math)

        self.exam1 = Exam.objects.create(name="Half Yearly Exam", session=self.session, start_date=date(2026, 6, 15), end_date=date(2026, 6, 30), is_published=True)
        self.exam2 = Exam.objects.create(name="Annual Exam", session=self.session, start_date=date(2026, 11, 15), end_date=date(2026, 11, 30), is_published=True)

        self.es1_b = ExamSubject.objects.create(exam=self.exam1, class_level=self.class_level, subject=self.sub_bangla, full_marks=100.00, pass_marks=33.00)
        self.es1_m = ExamSubject.objects.create(exam=self.exam1, class_level=self.class_level, subject=self.sub_math, full_marks=100.00, pass_marks=33.00)

        self.es2_b = ExamSubject.objects.create(exam=self.exam2, class_level=self.class_level, subject=self.sub_bangla, full_marks=100.00, pass_marks=33.00)
        self.es2_m = ExamSubject.objects.create(exam=self.exam2, class_level=self.class_level, subject=self.sub_math, full_marks=100.00, pass_marks=33.00)

        # Student 1: passes both (Amina)
        self.st1 = Student.objects.create(admission_number="ADM-P01", first_name="Amina", last_name="Pass", religion="Islam", gender="F")
        StudentEnrollment.objects.create(student=self.st1, session=self.session, class_level=self.class_level, section=self.section, roll_number=1)
        StudentMark.objects.create(exam_subject=self.es1_b, student=self.st1, cq_marks=80.00)
        StudentMark.objects.create(exam_subject=self.es1_m, student=self.st1, cq_marks=85.00)
        StudentMark.objects.create(exam_subject=self.es2_b, student=self.st1, cq_marks=85.00)
        StudentMark.objects.create(exam_subject=self.es2_m, student=self.st1, cq_marks=90.00)

        # Student 2: fails in math (Fahim)
        self.st2 = Student.objects.create(admission_number="ADM-P02", first_name="Fahim", last_name="Fail", religion="Islam", gender="M")
        StudentEnrollment.objects.create(student=self.st2, session=self.session, class_level=self.class_level, section=self.section, roll_number=2)
        StudentMark.objects.create(exam_subject=self.es1_b, student=self.st2, cq_marks=70.00)
        StudentMark.objects.create(exam_subject=self.es1_m, student=self.st2, cq_marks=20.00)
        StudentMark.objects.create(exam_subject=self.es2_b, student=self.st2, cq_marks=75.00)
        StudentMark.objects.create(exam_subject=self.es2_m, student=self.st2, cq_marks=25.00)

    def test_annual_promotion_sheet_view(self):
        url = reverse('annual_promotion_sheet') + f"?class_level={self.class_level.id}&exam1={self.exam1.id}&exam2={self.exam2.id}&weight_ratio=50-50"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'examinations/annual_promotion_sheet.html')

        records = res.context['records']
        self.assertEqual(len(records), 2)

        # Student 1 is PROMOTED
        r1 = next(r for r in records if r['student'].id == self.st1.id)
        self.assertEqual(r1['status'], 'PROMOTED')
        self.assertEqual(r1['final_grade'], 'A+')
        self.assertEqual(r1['merit_rank'], 1)

        # Student 2 has 1 failure -> CONDITIONAL
        r2 = next(r for r in records if r['student'].id == self.st2.id)
        self.assertEqual(r2['status'], 'CONDITIONAL')
        self.assertEqual(r2['failed_count'], 1)

        self.assertContains(res, 'Annual Promotion &amp; Final Evaluation Gazette')
        self.assertContains(res, 'Amina Pass')
        self.assertContains(res, 'Fahim Fail')

    def test_export_promotion_sheet_csv(self):
        url = reverse('export_promotion_sheet_csv') + f"?class_level={self.class_level.id}&exam1={self.exam1.id}&exam2={self.exam2.id}&weight_ratio=50-50"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'text/csv; charset=utf-8')
        content = res.content.decode('utf-8-sig')
        self.assertIn("Merit Rank,Roll No,Student Name", content)
        self.assertIn("Amina Pass", content)
        self.assertIn("Promoted", content)


class MeritRankingTieBreakerTests(TestCase):
    def setUp(self):
        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00, remark='Outstanding')
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00, remark='Very Good')
        GradeScale.objects.create(grade_name='A-', min_score=60.00, max_score=69.99, grade_point=3.50, remark='Good')
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=59.99, grade_point=3.00, remark='Satisfactory')
        GradeScale.objects.create(grade_name='C', min_score=40.00, max_score=49.99, grade_point=2.00, remark='Pass')
        GradeScale.objects.create(grade_name='D', min_score=33.00, max_score=39.99, grade_point=1.00, remark='Barely Pass')
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=32.99, grade_point=0.00, remark='Fail')

        self.session = AcademicSession.objects.create(
            name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.class_level = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        self.section = Section.objects.create(name="A", class_level=self.class_level)

        self.exam = Exam.objects.create(
            name="Annual Exam 2026", session=self.session,
            start_date=date(2026, 11, 1), end_date=date(2026, 11, 20), is_published=True
        )

        self.sub_ban1 = Subject.objects.create(name="BANGLA 1ST PAPER", code="101", full_marks=100, pass_marks=33)
        self.sub_ban2 = Subject.objects.create(name="BANGLA 2ND PAPER", code="102", full_marks=100, pass_marks=33)
        self.sub_math = Subject.objects.create(name="MATHEMATICS", code="109", full_marks=100, pass_marks=33)
        self.sub_eng = Subject.objects.create(name="ENGLISH 1ST PAPER", code="107", full_marks=100, pass_marks=33)

        self.es_ban1 = ExamSubject.objects.create(exam=self.exam, subject=self.sub_ban1, class_level=self.class_level, full_marks=100, pass_marks=33)
        self.es_ban2 = ExamSubject.objects.create(exam=self.exam, subject=self.sub_ban2, class_level=self.class_level, full_marks=100, pass_marks=33)
        self.es_math = ExamSubject.objects.create(exam=self.exam, subject=self.sub_math, class_level=self.class_level, full_marks=100, pass_marks=33)
        self.es_eng = ExamSubject.objects.create(exam=self.exam, subject=self.sub_eng, class_level=self.class_level, full_marks=100, pass_marks=33)

        self.admin = User.objects.create_user(username="merit_admin", password="password123", role=User.Role.ADMIN)

    def test_passing_students_sort_key_logic(self):
        """
        Passing students:
        1. Highest GPA
        2. If same GPA -> Total marks
        3. If same Total marks -> Highest marks in Bangla 1st paper
        4. If same Bangla 1st marks -> Previous roll (ascending)
        """
        # S1 vs S2: Same GPA (5.00), same Total (350), S2 has higher Bangla 1st (90 vs 85)
        s1 = {'is_passed': True, 'gpa': 5.00, 'total': 350.0, 'bangla_1st_marks': 85.0, 'roll': 1}
        s2 = {'is_passed': True, 'gpa': 5.00, 'total': 350.0, 'bangla_1st_marks': 90.0, 'roll': 2}
        self.assertLess(passing_student_merit_key(s2), passing_student_merit_key(s1))

        # S3: Same GPA (5.00), higher Total (360), lower Bangla 1st (75) -> S3 ranks #1
        s3 = {'is_passed': True, 'gpa': 5.00, 'total': 360.0, 'bangla_1st_marks': 75.0, 'roll': 3}
        self.assertLess(passing_student_merit_key(s3), passing_student_merit_key(s2))

        # S4 vs S1: Same GPA (5.00), same Total (350), same Bangla 1st (85), S1 roll 1 vs S4 roll 5 -> S1 ranks higher
        s4 = {'is_passed': True, 'gpa': 5.00, 'total': 350.0, 'bangla_1st_marks': 85.0, 'roll': 5}
        self.assertLess(passing_student_merit_key(s1), passing_student_merit_key(s4))

        # Full sort check
        cohort = [s1, s2, s3, s4]
        cohort.sort(key=passing_student_merit_key)
        self.assertEqual(cohort, [s3, s2, s1, s4])

    def test_failing_students_sort_key_logic(self):
        """
        Failing students:
        1. Less failing subjects (ascending)
        2. If same failed subjects -> Total marks (descending)
        3. If same Total marks -> Bangla 1st paper marks (descending)
        4. If same Bangla 1st marks -> Previous roll (ascending)
        """
        # f1: 1 fail, total 250, bangla 1st 60, roll 10
        f1 = {'is_passed': False, 'failed_count': 1, 'total': 250.0, 'bangla_1st_marks': 60.0, 'roll': 10}
        # f2: 2 fails, total 300, bangla 1st 70, roll 2 (higher total, but more fails -> ranks lower)
        f2 = {'is_passed': False, 'failed_count': 2, 'total': 300.0, 'bangla_1st_marks': 70.0, 'roll': 2}
        self.assertLess(failing_student_merit_key(f1), failing_student_merit_key(f2))

        # f3: 1 fail, higher total 270 -> ranks above f1
        f3 = {'is_passed': False, 'failed_count': 1, 'total': 270.0, 'bangla_1st_marks': 50.0, 'roll': 12}
        self.assertLess(failing_student_merit_key(f3), failing_student_merit_key(f1))

        # f4: 1 fail, same total 250, higher bangla 1st 75 -> ranks above f1
        f4 = {'is_passed': False, 'failed_count': 1, 'total': 250.0, 'bangla_1st_marks': 75.0, 'roll': 15}
        self.assertLess(failing_student_merit_key(f4), failing_student_merit_key(f1))

        # f5: 1 fail, same total 250, same bangla 1st 60, higher roll 20 -> f1 (roll 10) ranks above f5
        f5 = {'is_passed': False, 'failed_count': 1, 'total': 250.0, 'bangla_1st_marks': 60.0, 'roll': 20}
        self.assertLess(failing_student_merit_key(f1), failing_student_merit_key(f5))

        # Full sort check
        failed_cohort = [f2, f5, f1, f3, f4]
        failed_cohort.sort(key=failing_student_merit_key)
        self.assertEqual(failed_cohort, [f3, f4, f1, f5, f2])

    def test_result_sheet_view_merit_ranking_with_bangla_1st_tie_breaker(self):
        """
        Verify that in the published Result Sheet:
        - Students with same GPA and same total are tie-broken by Bangla 1st Paper marks.
        - Failing students appear sorted by less failing subjects, total, Bangla 1st, roll.
        """
        # Student A: Roll 10, GPA 5.00, Total 340, Bangla 1st: 80
        st_a = Student.objects.create(admission_number="ST-A", first_name="Amina", last_name="Pass", gender="F")
        enr_a = StudentEnrollment.objects.create(student=st_a, session=self.session, class_level=self.class_level, section=self.section, roll_number=10)
        StudentMark.objects.create(exam_subject=self.es_ban1, student=st_a, marks_obtained=Decimal('80.00'))
        StudentMark.objects.create(exam_subject=self.es_ban2, student=st_a, marks_obtained=Decimal('80.00'))
        StudentMark.objects.create(exam_subject=self.es_math, student=st_a, marks_obtained=Decimal('90.00'))
        StudentMark.objects.create(exam_subject=self.es_eng, student=st_a, marks_obtained=Decimal('90.00'))

        # Student B: Roll 20, GPA 5.00, Total 340, Bangla 1st: 90 (Should rank #1 due to higher Bangla 1st!)
        st_b = Student.objects.create(admission_number="ST-B", first_name="Bob", last_name="TopBangla", gender="M")
        enr_b = StudentEnrollment.objects.create(student=st_b, session=self.session, class_level=self.class_level, section=self.section, roll_number=20)
        StudentMark.objects.create(exam_subject=self.es_ban1, student=st_b, marks_obtained=Decimal('90.00'))
        StudentMark.objects.create(exam_subject=self.es_ban2, student=st_b, marks_obtained=Decimal('70.00'))
        StudentMark.objects.create(exam_subject=self.es_math, student=st_b, marks_obtained=Decimal('90.00'))
        StudentMark.objects.create(exam_subject=self.es_eng, student=st_b, marks_obtained=Decimal('90.00'))

        # Student C: Roll 5, 1 Failed subject (Math 20), Total 240, Bangla 1st: 70
        st_c = Student.objects.create(admission_number="ST-C", first_name="Charlie", last_name="OneFail", gender="M")
        enr_c = StudentEnrollment.objects.create(student=st_c, session=self.session, class_level=self.class_level, section=self.section, roll_number=5)
        StudentMark.objects.create(exam_subject=self.es_ban1, student=st_c, marks_obtained=Decimal('70.00'))
        StudentMark.objects.create(exam_subject=self.es_ban2, student=st_c, marks_obtained=Decimal('70.00'))
        StudentMark.objects.create(exam_subject=self.es_math, student=st_c, marks_obtained=Decimal('20.00'))
        StudentMark.objects.create(exam_subject=self.es_eng, student=st_c, marks_obtained=Decimal('80.00'))

        # Student D: Roll 2, 2 Failed subjects (Math 20, Eng 20), Total 250, Bangla 1st: 85
        st_d = Student.objects.create(admission_number="ST-D", first_name="David", last_name="TwoFails", gender="M")
        enr_d = StudentEnrollment.objects.create(student=st_d, session=self.session, class_level=self.class_level, section=self.section, roll_number=2)
        StudentMark.objects.create(exam_subject=self.es_ban1, student=st_d, marks_obtained=Decimal('85.00'))
        StudentMark.objects.create(exam_subject=self.es_ban2, student=st_d, marks_obtained=Decimal('75.00'))
        StudentMark.objects.create(exam_subject=self.es_math, student=st_d, marks_obtained=Decimal('20.00'))
        StudentMark.objects.create(exam_subject=self.es_eng, student=st_d, marks_obtained=Decimal('20.00'))

        self.client.force_login(self.admin)
        url = reverse('result_sheet') + f"?exam={self.exam.id}&class_level={self.class_level.id}&section={self.section.id}"
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)

        rows = res.context['student_rows']
        self.assertEqual(len(rows), 4)

        # 1st: Bob (GPA 5.00, Total 340, Bangla 1st: 90) -> Rank 1
        self.assertEqual(rows[0]['student'].id, st_b.id)
        self.assertEqual(rows[0]['rank'], 1)

        # 2nd: Amina (GPA 5.00, Total 340, Bangla 1st: 80) -> Rank 2
        self.assertEqual(rows[1]['student'].id, st_a.id)
        self.assertEqual(rows[1]['rank'], 2)

        # 3rd in list: Charlie (1 fail) -> Rank '-', but ordered before David (2 fails)
        self.assertEqual(rows[2]['student'].id, st_c.id)
        self.assertEqual(rows[2]['rank'], '-')

        # 4th in list: David (2 fails) -> Rank '-'
        self.assertEqual(rows[3]['student'].id, st_d.id)
        self.assertEqual(rows[3]['rank'], '-')


class FourthSubjectApplicabilityAndGPATests(TestCase):
    def setUp(self):
        from core.models import School
        self.school = School.objects.create(name="Exam 4th School", slug="exam-4th")
        self.admin = User.objects.create_user(
            username='exam4_admin', password='password123', role=User.Role.ADMIN, school=self.school
        )
        self.session = AcademicSession.objects.create(
            school=self.school, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.class10 = ClassLevel.objects.create(school=self.school, name="Class 10", numeric_order=10)
        self.sec10 = Section.objects.create(class_level=self.class10, name="A")

        self.sub_math = Subject.objects.create(
            school=self.school, name="MATHEMATICS", code="109", group="General", is_optional=False,
            has_cq=True, cq_full_marks=70, cq_pass_marks=23,
            has_mcq=True, mcq_full_marks=30, mcq_pass_marks=10,
            has_practical=False, full_marks=100, pass_marks=33
        )
        self.sub_math.classes.add(self.class10)

        self.sub_hm = Subject.objects.create(
            school=self.school, name="HIGHER MATHEMATICS", code="126", group="Science only", is_optional=True,
            has_cq=True, cq_full_marks=50, cq_pass_marks=17,
            has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=100, pass_marks=33
        )
        self.sub_hm.classes.add(self.class10)

        self.sub_agr = Subject.objects.create(
            school=self.school, name="AGRICULTURE", code="134", group="Humanities and Business Studies only", is_optional=True,
            has_cq=True, cq_full_marks=50, cq_pass_marks=17,
            has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=100, pass_marks=33
        )
        self.sub_agr.classes.add(self.class10)

        self.exam = Exam.objects.create(
            school=self.school, name="Test Exam", session=self.session,
            start_date=date(2026, 5, 1), end_date=date(2026, 5, 15)
        )
        self.es_math = ExamSubject.objects.create(
            exam=self.exam, subject=self.sub_math, class_level=self.class10,
            has_cq=True, cq_full_marks=70, cq_pass_marks=23,
            has_mcq=True, mcq_full_marks=30, mcq_pass_marks=10,
            has_practical=False, full_marks=100, pass_marks=33
        )
        self.es_hm = ExamSubject.objects.create(
            exam=self.exam, subject=self.sub_hm, class_level=self.class10,
            has_cq=True, cq_full_marks=50, cq_pass_marks=17,
            has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=100, pass_marks=33
        )
        self.es_agr = ExamSubject.objects.create(
            exam=self.exam, subject=self.sub_agr, class_level=self.class10,
            has_cq=True, cq_full_marks=50, cq_pass_marks=17,
            has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=100, pass_marks=33
        )

        self.std_sci_agr = Student.objects.create(
            school=self.school, admission_number="S-AGR", first_name="Sci", last_name="Agr", gender="M"
        )
        self.enr_sci_agr = StudentEnrollment.objects.create(
            student=self.std_sci_agr, session=self.session, class_level=self.class10,
            section=self.sec10, roll_number=1, group="Science", fourth_subject=self.sub_agr
        )

        self.std_sci_hm = Student.objects.create(
            school=self.school, admission_number="S-HM", first_name="Sci", last_name="Hm", gender="F"
        )
        self.enr_sci_hm = StudentEnrollment.objects.create(
            student=self.std_sci_hm, session=self.session, class_level=self.class10,
            section=self.sec10, roll_number=2, group="Science", fourth_subject=self.sub_hm
        )

        self.client.force_login(self.admin)

    def test_applicability_and_marks_entry_respect_selected_fourth_subject(self):
        from examinations.models import is_student_applicable_for_subject

        self.assertTrue(is_student_applicable_for_subject(self.enr_sci_agr, self.sub_agr, class_level=self.class10))
        self.assertFalse(is_student_applicable_for_subject(self.enr_sci_agr, self.sub_hm, class_level=self.class10))

        self.assertTrue(is_student_applicable_for_subject(self.enr_sci_hm, self.sub_hm, class_level=self.class10))
        self.assertFalse(is_student_applicable_for_subject(self.enr_sci_hm, self.sub_agr, class_level=self.class10))

        # Quick marks entry rejects Higher Maths for Science student who chose Agriculture
        url = (
            reverse('marks_entry')
            + f"?session={self.session.id}&exam={self.exam.id}&class_level={self.class10.id}&section={self.sec10.id}&subject={self.sub_hm.id}"
        )
        res_bad = self.client.post(url, {
            'action': 'save_single',
            'student_id': self.std_sci_agr.id,
            'cq_marks': '40',
            'mcq_marks': '20',
            'practical_marks': '22',
        })
        self.assertEqual(res_bad.status_code, 400)
        self.assertIn("AGRICULTURE", res_bad.json()['error'])

        # Allows Agriculture for that Science student
        url_agr = (
            reverse('marks_entry')
            + f"?session={self.session.id}&exam={self.exam.id}&class_level={self.class10.id}&section={self.sec10.id}&subject={self.sub_agr.id}"
        )
        res_ok = self.client.post(url_agr, {
            'action': 'save_single',
            'student_id': self.std_sci_agr.id,
            'cq_marks': '45',
            'mcq_marks': '22',
            'practical_marks': '23',
        })
        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.json()['success'])

    def test_gpa_bonus_and_tabulation_use_selected_fourth_subject(self):
        from examinations.models import calculate_student_exam_result

        # Science+Agriculture student gets Grade A (4.00) in Math and A+ (5.00) in Agriculture -> GPA = (4.00 + (5.00 - 2.00)) / 1 = 5.00 (capped)
        m_math = StudentMark.objects.create(
            exam_subject=self.es_math, student=self.std_sci_agr,
            cq_marks=Decimal('50'), mcq_marks=Decimal('22')
        )
        m_agr = StudentMark.objects.create(
            exam_subject=self.es_agr, student=self.std_sci_agr,
            cq_marks=Decimal('45'), mcq_marks=Decimal('22'), practical_marks=Decimal('23')
        )
        # Even if an accidental stray Higher Maths mark existed, applicability ignores it
        m_stray_hm = StudentMark.objects.create(
            exam_subject=self.es_hm, student=self.std_sci_agr,
            cq_marks=Decimal('20'), mcq_marks=Decimal('10'), practical_marks=Decimal('10')
        )

        res = calculate_student_exam_result(self.std_sci_agr, [m_math, m_agr, m_stray_hm], self.class10)
        self.assertEqual(res['optional_bonus'], Decimal('3.00'))
        self.assertEqual(res['gpa'], 5.00)
        self.assertEqual(len(res['units']), 2)

        # Tabulation sheet renders cleanly with Agriculture for Roll 1
        res_tab = self.client.get(reverse('tabulation_sheet'), {
            'exam': self.exam.id,
            'class_level': self.class10.id,
            'section': self.sec10.id,
        })
        self.assertEqual(res_tab.status_code, 200)
        self.assertContains(res_tab, "Sci Agr")


class ExcelCsvMarksUploadTests(TestCase):
    def setUp(self):
        from core.models import School
        self.school = School.objects.create(name="Excel School", slug="excel-school")
        self.admin = User.objects.create_user(
            username='excel_admin', password='password123', role=User.Role.ADMIN, school=self.school
        )
        self.session = AcademicSession.objects.create(
            school=self.school, name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True
        )
        self.class9 = ClassLevel.objects.create(school=self.school, name="Class 9", numeric_order=9)
        self.sec_a = Section.objects.create(class_level=self.class9, name="A")

        self.sub_bangla1 = Subject.objects.create(
            school=self.school, name="BANGLA 1ST PAPER", code="101", group="General",
            has_cq=True, cq_full_marks=70, cq_pass_marks=23,
            has_mcq=True, mcq_full_marks=30, mcq_pass_marks=10,
            has_practical=False, full_marks=100, pass_marks=33
        )
        self.sub_eng1 = Subject.objects.create(
            school=self.school, name="ENGLISH 1ST PAPER", code="107", group="General",
            has_cq=True, cq_full_marks=100, cq_pass_marks=33,
            has_mcq=False, has_practical=False, full_marks=100, pass_marks=33
        )
        self.sub_physics = Subject.objects.create(
            school=self.school, name="PHYSICS", code="136", group="Science only",
            has_cq=True, cq_full_marks=50, cq_pass_marks=17,
            has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=100, pass_marks=33
        )
        self.sub_ict = Subject.objects.create(
            school=self.school, name="ICT", code="154", group="General",
            has_cq=False, has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=50, pass_marks=17
        )
        for s in (self.sub_bangla1, self.sub_eng1, self.sub_physics, self.sub_ict):
            s.classes.add(self.class9)

        self.exam = Exam.objects.create(
            school=self.school, name="Annual Exam", session=self.session,
            start_date=date(2026, 6, 1), end_date=date(2026, 6, 15)
        )

        self.s1 = Student.objects.create(
            school=self.school, admission_number="E1", first_name="Samia", last_name="Putul", gender="F"
        )
        self.s2 = Student.objects.create(
            school=self.school, admission_number="E2", first_name="Afroza", last_name="Akter", gender="F"
        )
        self.s3 = Student.objects.create(
            school=self.school, admission_number="E3", first_name="Hasan", last_name="Mia", gender="M"
        )

        self.enr1 = StudentEnrollment.objects.create(
            student=self.s1, session=self.session, class_level=self.class9,
            section=self.sec_a, roll_number=1, group="Science"
        )
        self.enr2 = StudentEnrollment.objects.create(
            student=self.s2, session=self.session, class_level=self.class9,
            section=self.sec_a, roll_number=2, group="Science"
        )
        self.enr3 = StudentEnrollment.objects.create(
            student=self.s3, session=self.session, class_level=self.class9,
            section=self.sec_a, roll_number=3, group="Humanities"
        )
        self.client.force_login(self.admin)

    def _build_provided_format_xlsx(self, banner, headers, rows):
        import io, zipfile
        from xml.sax.saxutils import escape
        from examinations.excel_marks import _index_to_col_letters

        row_xml = [f'<row r="1"><c r="A1" t="inlineStr"><is><t>{escape(banner)}</t></is></c></row>']
        hdr_cells = ''.join(
            f'<c r="{_index_to_col_letters(i)}2" t="inlineStr"><is><t>{escape(h)}</t></is></c>'
            for i, h in enumerate(headers)
        )
        row_xml.append(f'<row r="2">{hdr_cells}</row>')

        for r_idx, row in enumerate(rows, start=3):
            cells = []
            for c_idx, val in enumerate(row):
                if val is None or val == '':
                    continue
                ref = f'{_index_to_col_letters(c_idx)}{r_idx}'
                if isinstance(val, (int, float, Decimal)):
                    cells.append(f'<c r="{ref}"><v>{val}</v></c>')
                else:
                    cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{escape(str(val))}</t></is></c>')
            row_xml.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{"".join(row_xml)}</sheetData>'
            '</worksheet>'
        )
        out = io.BytesIO()
        with zipfile.ZipFile(out, 'w') as zf:
            zf.writestr('[Content_Types].xml',
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                '</Types>'
            )
            zf.writestr('_rels/.rels',
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                '</Relationships>'
            )
            zf.writestr('xl/workbook.xml',
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Marks" sheetId="1" r:id="rId1"/></sheets>'
                '</workbook>'
            )
            zf.writestr('xl/_rels/workbook.xml.rels',
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                '</Relationships>'
            )
            zf.writestr('xl/worksheets/sheet1.xml', sheet_xml)
        return out.getvalue()

    def _marks_url(self, subject):
        return (
            reverse('marks_entry')
            + f"?session={self.session.id}&exam={self.exam.id}&class_level={self.class9.id}&section={self.sec_a.id}&subject={subject.id}"
        )

    def test_upload_xlsx_cq_mcq_preserves_blank_rows_and_absent(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        # Pre-populate Student 2 mark to ensure empty row in Excel does not overwrite it
        es_b1 = ExamSubject.objects.create(
            exam=self.exam, subject=self.sub_bangla1, class_level=self.class9,
            has_cq=True, cq_full_marks=70, cq_pass_marks=23,
            has_mcq=True, mcq_full_marks=30, mcq_pass_marks=10,
            has_practical=False, full_marks=100, pass_marks=33
        )
        StudentMark.objects.create(
            exam_subject=es_b1, student=self.s2,
            cq_marks=Decimal('55'), mcq_marks=Decimal('22')
        )

        banner = (
            "BANGLA 1ST PAPER — Class 9 - A — the marks entered so far. "
            "Correct a box and upload this file to change that mark. "
            "An empty box is a mark not yet entered and uploading it changes nothing; "
            "A is absent. Do not change the Roll column."
        )
        xlsx_bytes = self._build_provided_format_xlsx(
            banner,
            ['Roll', 'Name', 'Group', 'CQ (70)', 'MCQ (30)', 'Total (100)'],
            [
                [1, 'Samia Putul', 'Science', 60, 25, 85],
                [2, 'Afroza Akter', 'Science', '', '', ''],   # blank -> unchanged
                [3, 'Hasan Mia', 'Humanities', 'A', 'A', 'A'], # absent -> is_absent=True
            ],
        )
        upload = SimpleUploadedFile(
            'Class 9 - A — BANGLA 1ST PAPER — marks entered.xlsx',
            xlsx_bytes,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        res = self.client.post(self._marks_url(self.sub_bangla1), {
            'action': 'upload_marks_file',
            'marks_file': upload,
        })
        self.assertEqual(res.status_code, 302)

        m1 = StudentMark.objects.get(exam_subject=es_b1, student=self.s1)
        self.assertEqual(m1.cq_marks, Decimal('60'))
        self.assertEqual(m1.mcq_marks, Decimal('25'))
        self.assertFalse(m1.is_absent)

        m2 = StudentMark.objects.get(exam_subject=es_b1, student=self.s2)
        self.assertEqual(m2.cq_marks, Decimal('55'))
        self.assertEqual(m2.mcq_marks, Decimal('22'))

        m3 = StudentMark.objects.get(exam_subject=es_b1, student=self.s3)
        self.assertTrue(m3.is_absent)
        self.assertEqual(m3.cq_marks, Decimal('0'))
        self.assertEqual(m3.mcq_marks, Decimal('0'))

    def test_upload_xlsx_written_and_ict_formats(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        # ENGLISH 1ST PAPER -> WRITTEN (100)
        xlsx_eng = self._build_provided_format_xlsx(
            "ENGLISH 1ST PAPER — Class 9 - A — the marks entered so far.",
            ['Roll', 'Name', 'Group', 'WRITTEN (100)', 'Total (100)'],
            [
                [1, 'Samia Putul', 'Science', 90, 90],
                [2, 'Afroza Akter', 'Science', 78, 78],
            ],
        )
        res_eng = self.client.post(self._marks_url(self.sub_eng1), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('eng1.xlsx', xlsx_eng),
        })
        self.assertEqual(res_eng.status_code, 302)
        es_eng = ExamSubject.objects.get(exam=self.exam, subject=self.sub_eng1, class_level=self.class9)
        self.assertEqual(StudentMark.objects.get(exam_subject=es_eng, student=self.s1).cq_marks, Decimal('90'))

        # ICT -> MCQ (25) + PRACTICAL (25)
        xlsx_ict = self._build_provided_format_xlsx(
            "ICT — Class 9 - A — the marks entered so far.",
            ['Roll', 'Name', 'Group', 'MCQ (25)', 'PRACTICAL (25)', 'Total (50)'],
            [
                [1, 'Samia Putul', 'Science', 17, 20, 37],
            ],
        )
        res_ict = self.client.post(self._marks_url(self.sub_ict), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('ict.xlsx', xlsx_ict),
        })
        self.assertEqual(res_ict.status_code, 302)
        es_ict = ExamSubject.objects.get(exam=self.exam, subject=self.sub_ict, class_level=self.class9)
        m_ict = StudentMark.objects.get(exam_subject=es_ict, student=self.s1)
        self.assertEqual(m_ict.mcq_marks, Decimal('17'))
        self.assertEqual(m_ict.practical_marks, Decimal('20'))

    def test_upload_validation_rejects_out_of_range_wrong_group_and_subject_mismatch(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        # 1. Wrong subject banner (Bangla 1st uploaded to Bangla/English 1st)
        wrong_banner_xlsx = self._build_provided_format_xlsx(
            "PHYSICS — Class 9 - A — the marks entered so far.",
            ['Roll', 'Name', 'Group', 'CQ (50)', 'MCQ (25)', 'PRACTICAL (25)', 'Total (100)'],
            [[1, 'Samia Putul', 'Science', 40, 20, 20, 80]],
        )
        self.client.post(self._marks_url(self.sub_ict), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('physics.xlsx', wrong_banner_xlsx),
        })
        self.assertFalse(StudentMark.objects.filter(exam_subject__subject=self.sub_ict).exists())

        # 2. Humanities student given marks in Physics (Science only) + out-of-range CQ -> atomic rollback
        bad_physics_xlsx = self._build_provided_format_xlsx(
            "PHYSICS — Class 9 - A — the marks entered so far.",
            ['Roll', 'Name', 'Group', 'CQ (50)', 'MCQ (25)', 'PRACTICAL (25)', 'Total (100)'],
            [
                [1, 'Samia Putul', 'Science', 45, 20, 24, 89],
                [3, 'Hasan Mia', 'Humanities', 40, 15, 20, 75],
            ],
        )
        self.client.post(self._marks_url(self.sub_physics), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('phys_bad_grp.xlsx', bad_physics_xlsx),
        })
        self.assertFalse(StudentMark.objects.filter(exam_subject__subject=self.sub_physics).exists())

        out_of_range_xlsx = self._build_provided_format_xlsx(
            "PHYSICS — Class 9 - A — the marks entered so far.",
            ['Roll', 'Name', 'Group', 'CQ (50)', 'MCQ (25)', 'PRACTICAL (25)', 'Total (100)'],
            [
                [1, 'Samia Putul', 'Science', 55, 20, 24, 99],  # 55 > 50 max CQ!
            ],
        )
        self.client.post(self._marks_url(self.sub_physics), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('phys_bad_max.xlsx', out_of_range_xlsx),
        })
        self.assertFalse(StudentMark.objects.filter(exam_subject__subject=self.sub_physics).exists())

    def test_download_xlsx_and_csv_round_trip(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        es_phys = ExamSubject.objects.create(
            exam=self.exam, subject=self.sub_physics, class_level=self.class9,
            has_cq=True, cq_full_marks=50, cq_pass_marks=17,
            has_mcq=True, mcq_full_marks=25, mcq_pass_marks=8,
            has_practical=True, practical_full_marks=25, practical_pass_marks=8,
            full_marks=100, pass_marks=33
        )
        StudentMark.objects.create(
            exam_subject=es_phys, student=self.s1,
            cq_marks=Decimal('44'), mcq_marks=Decimal('18'), practical_marks=Decimal('25')
        )
        StudentMark.objects.create(
            exam_subject=es_phys, student=self.s2,
            is_absent=True
        )

        # Download .xlsx
        res_xlsx = self.client.get(self._marks_url(self.sub_physics) + "&download=xlsx")
        self.assertEqual(res_xlsx.status_code, 200)
        self.assertIn('.xlsx', res_xlsx['Content-Disposition'])

        # Round-trip re-upload downloaded .xlsx
        res_reup = self.client.post(self._marks_url(self.sub_physics), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('roundtrip.xlsx', res_xlsx.content),
        })
        self.assertEqual(res_reup.status_code, 302)
        m1 = StudentMark.objects.get(exam_subject=es_phys, student=self.s1)
        m2 = StudentMark.objects.get(exam_subject=es_phys, student=self.s2)
        self.assertEqual(m1.cq_marks, Decimal('44'))
        self.assertEqual(m1.mcq_marks, Decimal('18'))
        self.assertEqual(m1.practical_marks, Decimal('25'))
        self.assertTrue(m2.is_absent)

        # Download .csv and edit in CSV then upload
        res_csv = self.client.get(self._marks_url(self.sub_physics) + "&download=csv")
        self.assertEqual(res_csv.status_code, 200)
        csv_text = res_csv.content.decode('utf-8-sig')
        self.assertIn('PHYSICS', csv_text)
        self.assertIn('CQ (50)', csv_text)
        self.assertIn('PRACTICAL (25)', csv_text)
        updated_csv = csv_text.replace(',44,18,25,87', ',46,20,25,91')
        res_csv_up = self.client.post(self._marks_url(self.sub_physics), {
            'action': 'upload_marks_file',
            'marks_file': SimpleUploadedFile('updated.csv', updated_csv.encode('utf-8')),
        })
        self.assertEqual(res_csv_up.status_code, 302)
        m1.refresh_from_db()
        self.assertEqual(m1.cq_marks, Decimal('46'))
        self.assertEqual(m1.mcq_marks, Decimal('20'))
        self.assertEqual(m1.practical_marks, Decimal('25'))


















