from decimal import Decimal
from datetime import date, time
from django.test import TestCase, Client
from django.urls import reverse
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from core.models import AcademicSession
from academics.models import ClassLevel, Section, Subject, ClassSubject, ClassPeriod, TimetableEntry
from academics.forms import PromotionFilterForm
from students.models import Student, StudentEnrollment

User = get_user_model()

class AcademicsModelTests(TestCase):
    def setUp(self):
        self.class_level = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        self.section = Section.objects.create(class_level=self.class_level, name="A", capacity=35)
        self.subject = Subject.objects.create(name="Mathematics", code="MATH101", is_optional=False)

    def test_class_level_string_and_ordering(self):
        cl7 = ClassLevel.objects.create(name="Grade 7", numeric_order=7)
        self.assertEqual(str(self.class_level), "Grade 10")
        classes = list(ClassLevel.objects.all())
        self.assertEqual(classes[0], cl7)
        self.assertEqual(classes[1], self.class_level)

    def test_section_string_and_relation(self):
        self.assertEqual(str(self.section), "Grade 10 - Section A")
        self.assertIn(self.section, self.class_level.sections.all())

    def test_subject_string(self):
        self.assertEqual(str(self.subject), "Mathematics (MATH101)")

    def test_class_subject_assignment(self):
        teacher = User.objects.create_user(username='math_prof', password='password', role=User.Role.TEACHER)
        cs = ClassSubject.objects.create(
            class_level=self.class_level,
            section=self.section,
            subject=self.subject,
            teacher=teacher
        )
        self.assertEqual(str(cs), "Grade 10 (A) - Mathematics")
        self.assertEqual(cs.teacher, teacher)

    def test_class_period_str_and_ordering(self):
        p1 = ClassPeriod.objects.create(name="Period 1", period_number=1, start_time=time(8, 30), end_time=time(9, 15))
        p2 = ClassPeriod.objects.create(name="Recess", period_number=2, start_time=time(9, 15), end_time=time(9, 45), is_break=True)
        self.assertIn("Period 1", str(p1))
        self.assertIn("(Break)", str(p2))

    def test_timetable_entry_conflicts(self):
        session = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        cl2 = ClassLevel.objects.create(name="Grade 11", numeric_order=11)
        sec2 = Section.objects.create(class_level=cl2, name="A")
        period = ClassPeriod.objects.create(name="Period 1", period_number=1, start_time=time(8, 30), end_time=time(9, 15))
        teacher = User.objects.create_user(username='prof_conflict', password='password', role=User.Role.TEACHER)

        # Slot 1 in Grade 10
        t1 = TimetableEntry(
            session=session,
            class_level=self.class_level,
            section=self.section,
            day_of_week=1, # Monday
            period=period,
            subject=self.subject,
            teacher=teacher,
            room="Room 101"
        )
        t1.save()

        # Slot 2 in Grade 11 with same teacher on same day & period -> Must raise teacher conflict
        t2_teacher_conflict = TimetableEntry(
            session=session,
            class_level=cl2,
            section=sec2,
            day_of_week=1, # Monday
            period=period,
            subject=self.subject,
            teacher=teacher,
            room="Room 202"
        )
        with self.assertRaises(ValidationError) as ctx:
            t2_teacher_conflict.save()
        self.assertIn("Teacher conflict", str(ctx.exception))

        # Slot 3 in Grade 11 with different teacher but same room -> Must raise room conflict
        other_teacher = User.objects.create_user(username='prof_other', password='password', role=User.Role.TEACHER)
        t3_room_conflict = TimetableEntry(
            session=session,
            class_level=cl2,
            section=sec2,
            day_of_week=1, # Monday
            period=period,
            subject=self.subject,
            teacher=other_teacher,
            room="Room 101" # Same room as t1
        )
        with self.assertRaises(ValidationError) as ctx:
            t3_room_conflict.save()
        self.assertIn("Room conflict", str(ctx.exception))



class AcademicsViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_acad', password='password', role=User.Role.ADMIN)
        self.teacher = User.objects.create_user(username='teacher_acad', password='password', role=User.Role.TEACHER)
        self.client.force_login(self.admin)
        self.class_level = ClassLevel.objects.create(name="Grade 9", numeric_order=9)

    def test_class_list_get(self):
        response = self.client.get(reverse('class_list'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'academics/class_list.html')
        self.assertContains(response, "Grade 9")

    def test_class_list_post_add_class(self):
        post_data = {
            'action': 'add_class',
            'name': 'Grade 11',
            'numeric_order': 11,
        }
        response = self.client.post(reverse('class_list'), data=post_data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(ClassLevel.objects.filter(name='Grade 11').exists())

    def test_class_list_post_add_section(self):
        post_data = {
            'action': 'add_section',
            'class_level': self.class_level.id,
            'name': 'B',
            'capacity': 40,
        }
        response = self.client.post(reverse('class_list'), data=post_data, follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(Section.objects.filter(class_level=self.class_level, name='B').exists())

    def test_subject_list_get_and_post(self):
        # GET
        get_res = self.client.get(reverse('subject_list'))
        self.assertEqual(get_res.status_code, 200)
        self.assertTemplateUsed(get_res, 'academics/subject_list.html')

        # POST
        post_data = {
            'name': 'Biology',
            'code': 'BIO101',
            'is_optional': False,
        }
        post_res = self.client.post(reverse('subject_list'), data=post_data, follow=True)
        self.assertEqual(post_res.status_code, 200)
        self.assertTrue(Subject.objects.filter(code='BIO101').exists())

    def test_subject_assignment_create_and_delete(self):
        subject = Subject.objects.create(name='Physics', code='PHY101')
        post_data = {
            'class_level': self.class_level.id,
            'subject': subject.id,
            'teacher': self.teacher.id,
        }
        # POST create assignment
        response = self.client.post(reverse('subject_assignment_list'), data=post_data, follow=True)
        self.assertEqual(response.status_code, 200)
        cs = ClassSubject.objects.filter(class_level=self.class_level, subject=subject).first()
        self.assertIsNotNone(cs)

        # POST delete assignment
        del_url = reverse('delete_assignment', args=[cs.id])
        del_res = self.client.post(del_url, follow=True)
        self.assertEqual(del_res.status_code, 200)
        self.assertFalse(ClassSubject.objects.filter(id=cs.id).exists())

    def test_promotion_filter_form_validation(self):
        s1 = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        s2 = AcademicSession.objects.create(name="2027-2028", start_date=date(2027, 1, 1), end_date=date(2027, 12, 31))
        cl1 = self.class_level
        cl2 = ClassLevel.objects.create(name="Grade 10", numeric_order=10)

        # Same session must fail validation
        form_invalid = PromotionFilterForm(data={
            'from_session': s1.id,
            'from_class': cl1.id,
            'to_session': s1.id,
            'to_class': cl2.id,
        })
        self.assertFalse(form_invalid.is_valid())
        self.assertIn("Destination Academic Session must be different", str(form_invalid.errors))

        # Different session must pass
        form_valid = PromotionFilterForm(data={
            'from_session': s1.id,
            'from_class': cl1.id,
            'to_session': s2.id,
            'to_class': cl2.id,
        })
        self.assertTrue(form_valid.is_valid())

    def test_student_promotion_view_permissions_and_execution(self):
        s1 = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        s2 = AcademicSession.objects.create(name="2027-2028", start_date=date(2027, 1, 1), end_date=date(2027, 12, 31))
        
        c9 = self.class_level # Grade 9
        c10 = ClassLevel.objects.create(name="Grade 10", numeric_order=10)
        sec9 = Section.objects.create(class_level=c9, name="A")
        sec10 = Section.objects.create(class_level=c10, name="A")

        student = Student.objects.create(
            admission_number="ADM-PROMO-01",
            first_name="Charles",
            last_name="Darwin",
            gender="M",
            date_of_birth=date(2011, 2, 12),
            parent_name="Robert Darwin",
            parent_phone="555-1809",
            address="Shrewsbury"
        )
        StudentEnrollment.objects.create(
            student=student,
            session=s1,
            class_level=c9,
            section=sec9,
            roll_number=1
        )

        # 1. Non-admin access check
        self.client.force_login(self.teacher)
        res_teacher = self.client.get(reverse('student_promotion'))
        self.assertEqual(res_teacher.status_code, 302) # Redirected

        # 2. Admin access check & GET with params
        self.client.force_login(self.admin)
        get_params = {
            'from_session': s1.id,
            'from_class': c9.id,
            'from_section': sec9.id,
            'to_session': s2.id,
            'to_class': c10.id,
            'to_section': sec10.id,
        }
        res_get = self.client.get(reverse('student_promotion'), get_params)
        self.assertEqual(res_get.status_code, 200)
        self.assertTemplateUsed(res_get, 'academics/promotion.html')
        self.assertContains(res_get, "Charles Darwin")
        self.assertContains(res_get, "ADM-PROMO-01")

        # 3. POST execution: Promote student to Grade 10
        post_url = f"{reverse('student_promotion')}?from_session={s1.id}&from_class={c9.id}&from_section={sec9.id}&to_session={s2.id}&to_class={c10.id}&to_section={sec10.id}"
        post_data = {
            f'action_{student.id}': 'PROMOTE',
            f'section_{student.id}': sec10.id,
            f'roll_{student.id}': '2',
            'make_target_current': 'on',
        }
        res_post = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertContains(res_post, "Academic Transition Executed")

        # Verify target session is now active current
        s2.refresh_from_db()
        self.assertTrue(s2.is_current)

        # Verify enrollments: historical s1 enrollment preserved, s2 target enrollment created
        self.assertEqual(StudentEnrollment.objects.filter(student=student).count(), 2)
        
        enr_s1 = StudentEnrollment.objects.get(student=student, session=s1)
        self.assertEqual(enr_s1.class_level, c9)
        self.assertEqual(enr_s1.roll_number, 1)

        enr_s2 = StudentEnrollment.objects.get(student=student, session=s2)
        self.assertEqual(enr_s2.class_level, c10)
        self.assertEqual(enr_s2.section, sec10)
        self.assertEqual(enr_s2.roll_number, 2)

    def test_student_promotion_merit_rank_assigned_as_new_roll(self):
        """
        Verify that student merit ranking (GPA, marks, pass eligibility) determines
        the default new roll number upon promotion to the new academic session/class.
        Student with higher marks gets Rank 1 -> Roll 1, even if previous roll was higher.
        """
        from examinations.models import Exam, ExamSubject, StudentMark, GradeScale
        from decimal import Decimal

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00)
        GradeScale.objects.create(grade_name='A', min_score=70.00, max_score=79.99, grade_point=4.00)
        GradeScale.objects.create(grade_name='B', min_score=50.00, max_score=69.99, grade_point=3.00)
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00)

        s1 = AcademicSession.objects.create(name="2026-Session", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        s2 = AcademicSession.objects.create(name="2027-Session", start_date=date(2027, 1, 1), end_date=date(2027, 12, 31))

        c6 = ClassLevel.objects.create(name="Grade 6", numeric_order=6)
        c7 = ClassLevel.objects.create(name="Grade 7", numeric_order=7)
        sec6 = Section.objects.create(class_level=c6, name="A")
        sec7 = Section.objects.create(class_level=c7, name="A")

        sub = Subject.objects.create(name="Science", code="SCI-6", full_marks=100, pass_marks=33)

        # Student A: Old Roll 1, but lower score (65 marks, Grade B)
        st_a = Student.objects.create(
            admission_number="ADM-A", first_name="Alice", last_name="Low",
            gender="F", date_of_birth=date(2013, 1, 1), parent_phone="01711111111"
        )
        StudentEnrollment.objects.create(
            student=st_a, session=s1, class_level=c6, section=sec6, roll_number=1
        )

        # Student B: Old Roll 2, but top score (95 marks, Grade A+)
        st_b = Student.objects.create(
            admission_number="ADM-B", first_name="Bob", last_name="High",
            gender="M", date_of_birth=date(2013, 2, 2), parent_phone="01722222222"
        )
        StudentEnrollment.objects.create(
            student=st_b, session=s1, class_level=c6, section=sec6, roll_number=2
        )

        # Create an Exam with ExamSubject
        exam = Exam.objects.create(name="Annual Exam 2026", session=s1, start_date=date(2026, 11, 1), end_date=date(2026, 11, 15))
        es = ExamSubject.objects.create(exam=exam, subject=sub, class_level=c6, full_marks=100, pass_marks=33)

        StudentMark.objects.create(exam_subject=es, student=st_a, marks_obtained=Decimal('65.00'))
        StudentMark.objects.create(exam_subject=es, student=st_b, marks_obtained=Decimal('95.00'))

        self.client.force_login(self.admin)
        get_params = {
            'from_session': s1.id,
            'from_class': c6.id,
            'from_section': sec6.id,
            'to_session': s2.id,
            'to_class': c7.id,
            'to_section': sec7.id,
        }
        res_get = self.client.get(reverse('student_promotion'), get_params)
        self.assertEqual(res_get.status_code, 200)

        # Verify student rows ordering: Bob (Rank 1) must be first, Alice (Rank 2) must be second
        rows = res_get.context['student_rows']
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['student'].id, st_b.id)
        self.assertEqual(rows[0]['class_merit_rank'], 1)
        self.assertEqual(rows[0]['default_roll'], 1) # Merit rank 1 is assigned as new roll

        self.assertEqual(rows[1]['student'].id, st_a.id)
        self.assertEqual(rows[1]['class_merit_rank'], 2)
        self.assertEqual(rows[1]['default_roll'], 2) # Merit rank 2 is assigned as new roll

        # Execute POST promotion using the merit-assigned default rolls
        post_url = f"{reverse('student_promotion')}?from_session={s1.id}&from_class={c6.id}&from_section={sec6.id}&to_session={s2.id}&to_class={c7.id}&to_section={sec7.id}"
        post_data = {
            f'action_{st_b.id}': 'PROMOTE',
            f'section_{st_b.id}': sec7.id,
            f'roll_{st_b.id}': str(rows[0]['default_roll']), # Roll 1
            f'action_{st_a.id}': 'PROMOTE',
            f'section_{st_a.id}': sec7.id,
            f'roll_{st_a.id}': str(rows[1]['default_roll']), # Roll 2
        }
        res_post = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)

        # Verify target enrollments in Grade 7
        enr_b = StudentEnrollment.objects.get(student=st_b, session=s2)
        self.assertEqual(enr_b.class_level, c7)
        self.assertEqual(enr_b.roll_number, 1) # Bob got Roll 1!

        enr_a = StudentEnrollment.objects.get(student=st_a, session=s2)
        self.assertEqual(enr_a.class_level, c7)
        self.assertEqual(enr_a.roll_number, 2) # Alice got Roll 2!

        # Test blank roll fallback: when roll input is omitted or empty, fallback to merit rank
        StudentEnrollment.objects.filter(session=s2).delete()
        post_data_blank_rolls = {
            f'action_{st_b.id}': 'PROMOTE',
            f'section_{st_b.id}': sec7.id,
            f'roll_{st_b.id}': '', # Empty input
            f'action_{st_a.id}': 'PROMOTE',
            f'section_{st_a.id}': sec7.id,
            f'roll_{st_a.id}': '', # Empty input
        }
        res_blank = self.client.post(post_url, data=post_data_blank_rolls, follow=True)
        self.assertEqual(res_blank.status_code, 200)

        enr_b2 = StudentEnrollment.objects.get(student=st_b, session=s2)
        self.assertEqual(enr_b2.roll_number, 1) # Automatically assigned Merit Rank 1

        enr_a2 = StudentEnrollment.objects.get(student=st_a, session=s2)
        self.assertEqual(enr_a2.roll_number, 2) # Automatically assigned Merit Rank 2

    def test_student_promotion_failed_students_policy_options(self):
        """
        Verify that administrator can choose whether to promote, retain, or exclude failed students:
        1. Default 'RETAIN' policy: failed students default to 'RETAIN'.
        2. 'PROMOTE' policy: failed students default to 'PROMOTE' (grace promotion).
        3. 'EXCLUDE' policy: failed students default to 'EXCLUDE' (do nothing).
        """
        from examinations.models import Exam, ExamSubject, StudentMark, GradeScale
        from decimal import Decimal

        GradeScale.objects.create(grade_name='A+', min_score=80.00, max_score=100.00, grade_point=5.00)
        GradeScale.objects.create(grade_name='F', min_score=0.00, max_score=49.99, grade_point=0.00)

        s1 = AcademicSession.objects.create(name="2026-Session-Policy", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        s2 = AcademicSession.objects.create(name="2027-Session-Policy", start_date=date(2027, 1, 1), end_date=date(2027, 12, 31))

        c_src = ClassLevel.objects.create(name="Grade 4", numeric_order=4)
        c_dst = ClassLevel.objects.create(name="Grade 5", numeric_order=5)
        sec_src = Section.objects.create(class_level=c_src, name="A")
        sec_dst = Section.objects.create(class_level=c_dst, name="A")

        sub = Subject.objects.create(name="General Science", code="GSCI-4", full_marks=100, pass_marks=33)

        # Passed Student
        st_pass = Student.objects.create(
            admission_number="ADM-P1", first_name="Pass", last_name="Student",
            gender="M", date_of_birth=date(2012, 1, 1), parent_phone="01711111111"
        )
        StudentEnrollment.objects.create(student=st_pass, session=s1, class_level=c_src, section=sec_src, roll_number=1)

        # Failed Student
        st_fail = Student.objects.create(
            admission_number="ADM-F1", first_name="Fail", last_name="Student",
            gender="F", date_of_birth=date(2012, 2, 2), parent_phone="01722222222"
        )
        StudentEnrollment.objects.create(student=st_fail, session=s1, class_level=c_src, section=sec_src, roll_number=2)

        exam = Exam.objects.create(name="Annual 2026", session=s1, start_date=date(2026, 11, 1), end_date=date(2026, 11, 15))
        es = ExamSubject.objects.create(exam=exam, subject=sub, class_level=c_src, full_marks=100, pass_marks=33)

        StudentMark.objects.create(exam_subject=es, student=st_pass, marks_obtained=Decimal('85.00'))
        StudentMark.objects.create(exam_subject=es, student=st_fail, marks_obtained=Decimal('20.00')) # Failed!

        self.client.force_login(self.admin)
        base_params = {
            'from_session': s1.id,
            'from_class': c_src.id,
            'from_section': sec_src.id,
            'to_session': s2.id,
            'to_class': c_dst.id,
            'to_section': sec_dst.id,
        }

        # Case 1: Default / 'RETAIN' policy
        res_retain = self.client.get(reverse('student_promotion'), {**base_params, 'failed_action': 'RETAIN'})
        self.assertEqual(res_retain.status_code, 200)
        rows_retain = {r['student'].id: r for r in res_retain.context['student_rows']}
        self.assertEqual(rows_retain[st_pass.id]['default_action'], 'PROMOTE')
        self.assertEqual(rows_retain[st_fail.id]['default_action'], 'RETAIN')
        self.assertTrue(rows_retain[st_fail.id]['is_failed'])

        # Case 2: 'PROMOTE' policy (Grace / Trial Promotion for failed students)
        res_promote = self.client.get(reverse('student_promotion'), {**base_params, 'failed_action': 'PROMOTE'})
        self.assertEqual(res_promote.status_code, 200)
        rows_promote = {r['student'].id: r for r in res_promote.context['student_rows']}
        self.assertEqual(rows_promote[st_pass.id]['default_action'], 'PROMOTE')
        self.assertEqual(rows_promote[st_fail.id]['default_action'], 'PROMOTE')

        # Case 3: 'EXCLUDE' policy (Exclude failed students from transition)
        res_exclude = self.client.get(reverse('student_promotion'), {**base_params, 'failed_action': 'EXCLUDE'})
        self.assertEqual(res_exclude.status_code, 200)
        rows_exclude = {r['student'].id: r for r in res_exclude.context['student_rows']}
        self.assertEqual(rows_exclude[st_pass.id]['default_action'], 'PROMOTE')
        self.assertEqual(rows_exclude[st_fail.id]['default_action'], 'EXCLUDE')

        # Case 4: Execute POST with EXCLUDE on failed student and PROMOTE on passed student
        post_url = f"{reverse('student_promotion')}?from_session={s1.id}&from_class={c_src.id}&from_section={sec_src.id}&to_session={s2.id}&to_class={c_dst.id}&to_section={sec_dst.id}&failed_action=EXCLUDE"
        post_data = {
            f'action_{st_pass.id}': 'PROMOTE',
            f'section_{st_pass.id}': sec_dst.id,
            f'roll_{st_pass.id}': '1',
            f'action_{st_fail.id}': 'EXCLUDE',
            f'section_{st_fail.id}': sec_dst.id,
            f'roll_{st_fail.id}': '2',
        }
        res_post = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertContains(res_post, "1 students excluded")

        # Passed student has Grade 5 enrollment
        self.assertTrue(StudentEnrollment.objects.filter(student=st_pass, session=s2, class_level=c_dst).exists())
        # Failed student was excluded -> no enrollment in s2
        self.assertFalse(StudentEnrollment.objects.filter(student=st_fail, session=s2).exists())

    def test_timetable_views_get_post_and_delete(self):
        session = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        sec = Section.objects.create(class_level=self.class_level, name="A")
        sub = Subject.objects.create(name="Chemistry", code="CHEM1")

        # 1. Admin adds period via POST action='add_period'
        self.client.force_login(self.admin)
        res_period = self.client.post(reverse('timetable_view'), data={
            'action': 'add_period',
            'name': 'Period 1',
            'period_number': 1,
            'start_time': '09:00',
            'end_time': '09:45',
        }, follow=True)
        self.assertEqual(res_period.status_code, 200)
        period = ClassPeriod.objects.get(name="Period 1")

        # 2. Admin schedules slot via POST action='add_entry'
        res_entry = self.client.post(reverse('timetable_view'), data={
            'action': 'add_entry',
            'session': session.id,
            'class_level': self.class_level.id,
            'section': sec.id,
            'day_of_week': 1, # Monday
            'period': period.id,
            'subject': sub.id,
            'teacher': self.teacher.id,
            'room': 'Lab 101',
        }, follow=True)
        self.assertEqual(res_entry.status_code, 200)
        entry = TimetableEntry.objects.filter(session=session, class_level=self.class_level, period=period).first()
        self.assertIsNotNone(entry)
        self.assertEqual(entry.room, 'Lab 101')

        # 3. GET timetable view with filter
        res_matrix = self.client.get(reverse('timetable_view'), {
            'session': session.id,
            'class_level': self.class_level.id,
            'section': sec.id,
        })
        self.assertEqual(res_matrix.status_code, 200)
        self.assertContains(res_matrix, "Chemistry")
        self.assertContains(res_matrix, "Lab 101")

        # 4. Delete timetable entry
        del_url = reverse('delete_timetable_entry', args=[entry.id])
        res_del = self.client.get(del_url, follow=True)
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(TimetableEntry.objects.filter(id=entry.id).exists())

        # 5. Verify initial GET with tab parameter is unbound with zero validation warnings
        if 'sessionid' in self.client.cookies:
            self.client.cookies['sessionid_t_test123'] = self.client.cookies['sessionid'].value
        res_initial = self.client.get(reverse('timetable_view') + '?tab=t_test123')
        self.assertEqual(res_initial.status_code, 200)
        self.assertFalse(res_initial.context['filter_form'].is_bound)
        self.assertNotContains(res_initial, "This field is required.")
        self.assertNotContains(res_initial, "is-invalid")

    def test_teacher_timetable_view(self):
        session = AcademicSession.objects.create(name="2026-2027", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        sec = Section.objects.create(class_level=self.class_level, name="A")
        period = ClassPeriod.objects.create(name="Period 2", period_number=2, start_time=time(9, 45), end_time=time(10, 30))
        sub = Subject.objects.create(name="History", code="HIST1")

        TimetableEntry.objects.create(
            session=session,
            class_level=self.class_level,
            section=sec,
            day_of_week=2, # Tuesday
            period=period,
            subject=sub,
            teacher=self.teacher,
            room="Room 303"
        )

        self.client.force_login(self.teacher)
        res = self.client.get(reverse('teacher_timetable'))
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'academics/teacher_timetable.html')
        self.assertContains(res, "History")
        self.assertContains(res, "Room 303")

    def test_add_period_ajax_continuous(self):
        self.client.force_login(self.admin)
        data = {
            'action': 'add_period',
            'name': 'Period 1',
            'period_number': 1,
            'start_time': '08:30',
            'end_time': '09:15',
            'is_break': False,
        }
        res = self.client.post(
            reverse('timetable_view'),
            data=data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res.status_code, 200)
        json_data = res.json()
        self.assertTrue(json_data['success'])
        self.assertIn("added successfully", json_data['message'])
        self.assertEqual(json_data['period']['name'], 'Period 1')
        self.assertEqual(json_data['period']['period_number'], 1)
        self.assertEqual(json_data['next_period_number'], 2)
        self.assertEqual(json_data['suggested_start_time'], '09:15')
        self.assertEqual(json_data['suggested_name'], 'Period 2')

        # Verify record exists in DB
        self.assertTrue(ClassPeriod.objects.filter(name='Period 1').exists())

    def test_add_period_ajax_validation_error(self):
        self.client.force_login(self.admin)
        data = {
            'action': 'add_period',
            'name': '', # Missing required name
            'period_number': 1,
        }
        res = self.client.post(
            reverse('timetable_view'),
            data=data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res.status_code, 400)
        json_data = res.json()
        self.assertFalse(json_data['success'])
        self.assertIn('errors', json_data)

    def test_delete_period_ajax(self):
        self.client.force_login(self.admin)
        period = ClassPeriod.objects.create(
            name='Assembly',
            period_number=0,
            start_time=time(8, 0),
            end_time=time(8, 30)
        )
        res = self.client.post(
            reverse('timetable_view'),
            data={
                'action': 'delete_period',
                'period_id': period.id,
                'ajax': '1',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res.status_code, 200)
        json_data = res.json()
        self.assertTrue(json_data['success'])
        self.assertEqual(json_data['deleted_id'], period.id)
        self.assertFalse(ClassPeriod.objects.filter(id=period.id).exists())

    def test_edit_period_ajax(self):
        self.client.force_login(self.admin)
        period = ClassPeriod.objects.create(
            name='Period 1',
            period_number=1,
            start_time=time(8, 30),
            end_time=time(9, 15),
            is_break=False
        )
        data = {
            'action': 'edit_period',
            'period_id': period.id,
            'name': 'Period 1 (Extended)',
            'period_number': 1,
            'start_time': '08:30',
            'end_time': '09:25',
            'is_break': False,
        }
        res = self.client.post(
            reverse('timetable_view'),
            data=data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res.status_code, 200)
        json_data = res.json()
        self.assertTrue(json_data['success'])
        self.assertIn("updated successfully", json_data['message'])
        self.assertEqual(json_data['period']['name'], 'Period 1 (Extended)')
        self.assertEqual(json_data['period']['end_time'], '09:25')

        # Verify DB update
        period.refresh_from_db()
        self.assertEqual(period.name, 'Period 1 (Extended)')
        self.assertEqual(period.end_time, time(9, 25))

    def test_edit_period_ajax_not_found(self):
        self.client.force_login(self.admin)
        data = {
            'action': 'edit_period',
            'period_id': 999999,
            'name': 'Ghost Period',
            'period_number': 1,
            'start_time': '08:30',
            'end_time': '09:15',
        }
        res = self.client.post(
            reverse('timetable_view'),
            data=data,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest'
        )
        self.assertEqual(res.status_code, 404)
        json_data = res.json()
        self.assertFalse(json_data['success'])
        self.assertEqual(json_data['error'], 'Period not found.')

    def test_edit_period_standard_post(self):
        self.client.force_login(self.admin)
        period = ClassPeriod.objects.create(
            name='Lunch Break',
            period_number=4,
            start_time=time(12, 0),
            end_time=time(12, 45),
            is_break=True
        )
        data = {
            'action': 'edit_period',
            'period_id': period.id,
            'name': 'Midday Meal & Recess',
            'period_number': 4,
            'start_time': '12:00',
            'end_time': '13:00',
            'is_break': True,
        }
        res = self.client.post(reverse('timetable_view'), data=data, follow=True)
        self.assertEqual(res.status_code, 200)
        period.refresh_from_db()
        self.assertEqual(period.name, 'Midday Meal & Recess')
        self.assertEqual(period.end_time, time(13, 0))

    def test_bangla_and_english_second_paper_marks_scheme_by_grade(self):
        from django.core.management import call_command
        call_command('seed_nctb_subjects')

        cl6 = ClassLevel.objects.get(numeric_order=6)
        cl7 = ClassLevel.objects.get(numeric_order=7)
        cl8 = ClassLevel.objects.get(numeric_order=8)
        cl9 = ClassLevel.objects.get(numeric_order=9)
        cl10 = ClassLevel.objects.get(numeric_order=10)

        # Junior classes (Grades 6 to 8)
        for cl in [cl6, cl7, cl8]:
            ban2 = cl.offered_subjects.get(code='102J')
            self.assertEqual(ban2.name, 'BANGLA 2ND PAPER')
            self.assertEqual(float(ban2.full_marks), 50.00)
            self.assertEqual(float(ban2.pass_marks), 17.00)
            self.assertEqual(float(ban2.cq_full_marks), 35.00)
            self.assertEqual(float(ban2.mcq_full_marks), 15.00)
            self.assertFalse(cl.offered_subjects.filter(code='102').exists())

            eng2 = cl.offered_subjects.get(code='108J')
            self.assertEqual(eng2.name, 'ENGLISH 2ND PAPER')
            self.assertEqual(float(eng2.full_marks), 50.00)
            self.assertEqual(float(eng2.pass_marks), 17.00)
            self.assertEqual(float(eng2.cq_full_marks), 50.00)
            self.assertFalse(eng2.has_mcq)
            self.assertFalse(cl.offered_subjects.filter(code='108').exists())

        # Senior classes (Grades 9 & 10)
        for cl in [cl9, cl10]:
            ban2_sr = cl.offered_subjects.get(code='102')
            self.assertEqual(ban2_sr.name, 'BANGLA 2ND PAPER')
            self.assertEqual(float(ban2_sr.full_marks), 100.00)
            self.assertEqual(float(ban2_sr.pass_marks), 33.00)
            self.assertEqual(float(ban2_sr.cq_full_marks), 70.00)
            self.assertEqual(float(ban2_sr.mcq_full_marks), 30.00)
            self.assertFalse(cl.offered_subjects.filter(code='102J').exists())

            eng2_sr = cl.offered_subjects.get(code='108')
            self.assertEqual(eng2_sr.name, 'ENGLISH 2ND PAPER')
            self.assertEqual(float(eng2_sr.full_marks), 100.00)
            self.assertEqual(float(eng2_sr.pass_marks), 33.00)
            self.assertEqual(float(eng2_sr.cq_full_marks), 100.00)
            self.assertFalse(eng2_sr.has_mcq)
            self.assertFalse(cl.offered_subjects.filter(code='108J').exists())

    def test_nctb_official_subject_codes(self):
        """
        Verify that all official Bangladesh education board / NCTB SSC subject codes
        are correctly configured by seed_nctb_subjects.
        """
        from django.core.management import call_command
        call_command('seed_nctb_subjects')

        expected_codes = {
            '101': 'BANGLA 1ST PAPER',
            '102': 'BANGLA 2ND PAPER',
            '107': 'ENGLISH 1ST PAPER',
            '108': 'ENGLISH 2ND PAPER',
            '109': 'MATHEMATICS',
            '150': 'BANGLADESH AND GLOBAL STUDIES',
            '154': 'INFORMATION AND COMMUNICATION TECHNOLOGY (ICT)',
            '111': 'ISLAM AND MORAL EDUCATION',
            '112': 'HINDU RELIGION AND MORAL EDUCATION',
            '126': 'HIGHER MATHEMATICS',
            '136': 'PHYSICS',
            '137': 'CHEMISTRY',
            '138': 'BIOLOGY',
        }

        for code, expected_name in expected_codes.items():
            sub = Subject.objects.filter(code=code).first()
            self.assertIsNotNone(sub, f"Subject with code {code} must exist.")
            self.assertEqual(sub.name, expected_name)

    def test_student_promotion_merit_ranking_bangla_1st_tie_breaker(self):
        """
        Verify promotion auto-assigns new rolls using:
        - Passing students: GPA desc -> Total desc -> Bangla 1st desc -> Roll asc
        - Failing students: Less failing subjects -> Total desc -> Bangla 1st desc -> Roll asc
        """
        from examinations.models import Exam, ExamSubject, StudentMark
        s1 = AcademicSession.objects.create(name="2025", start_date=date(2025, 1, 1), end_date=date(2025, 12, 31))
        s2 = AcademicSession.objects.create(name="2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31), is_current=True)
        c8 = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        c9 = ClassLevel.objects.create(name="Class 9", numeric_order=9)
        sec8 = Section.objects.create(name="A", class_level=c8)
        sec9 = Section.objects.create(name="A", class_level=c9)

        sub_b1 = Subject.objects.create(name="BANGLA 1ST PAPER", code="101", full_marks=100, pass_marks=33)
        sub_b2 = Subject.objects.create(name="BANGLA 2ND PAPER", code="102J", full_marks=50, pass_marks=17)
        sub_m = Subject.objects.create(name="MATHEMATICS", code="109", full_marks=100, pass_marks=33)

        # Student 1: Old Roll 10, GPA 5.00, Total 230, Bangla 1st 80
        st1 = Student.objects.create(admission_number="ADM-P1", first_name="Amina", last_name="LowerB1", gender="F")
        StudentEnrollment.objects.create(student=st1, session=s1, class_level=c8, section=sec8, roll_number=10)

        # Student 2: Old Roll 20, GPA 5.00, Total 230, Bangla 1st 90 (Should get Rank 1 and New Roll 1!)
        st2 = Student.objects.create(admission_number="ADM-P2", first_name="Bob", last_name="HigherB1", gender="M")
        StudentEnrollment.objects.create(student=st2, session=s1, class_level=c8, section=sec8, roll_number=20)

        # Student 3: Old Roll 5, 1 fail in math (20 marks)
        st3 = Student.objects.create(admission_number="ADM-F1", first_name="Charlie", last_name="OneFail", gender="M")
        StudentEnrollment.objects.create(student=st3, session=s1, class_level=c8, section=sec8, roll_number=5)

        exam = Exam.objects.create(name="Final Exam", session=s1, start_date=date(2025, 11, 1), end_date=date(2025, 11, 20))
        es_b1 = ExamSubject.objects.create(exam=exam, subject=sub_b1, class_level=c8, full_marks=100, pass_marks=33)
        es_b2 = ExamSubject.objects.create(exam=exam, subject=sub_b2, class_level=c8, full_marks=50, pass_marks=17)
        es_m = ExamSubject.objects.create(exam=exam, subject=sub_m, class_level=c8, full_marks=100, pass_marks=33)

        # Marks for Student 1
        StudentMark.objects.create(exam_subject=es_b1, student=st1, marks_obtained=Decimal('80.00'))
        StudentMark.objects.create(exam_subject=es_b2, student=st1, marks_obtained=Decimal('50.00'))
        StudentMark.objects.create(exam_subject=es_m, student=st1, marks_obtained=Decimal('100.00'))

        # Marks for Student 2 (Higher Bangla 1st Paper score: 90 vs 80)
        StudentMark.objects.create(exam_subject=es_b1, student=st2, marks_obtained=Decimal('90.00'))
        StudentMark.objects.create(exam_subject=es_b2, student=st2, marks_obtained=Decimal('40.00'))
        StudentMark.objects.create(exam_subject=es_m, student=st2, marks_obtained=Decimal('100.00'))

        # Marks for Student 3 (Failed math)
        StudentMark.objects.create(exam_subject=es_b1, student=st3, marks_obtained=Decimal('70.00'))
        StudentMark.objects.create(exam_subject=es_b2, student=st3, marks_obtained=Decimal('30.00'))
        StudentMark.objects.create(exam_subject=es_m, student=st3, marks_obtained=Decimal('20.00'))

        self.client.force_login(self.admin)
        get_params = {
            'from_session': s1.id,
            'from_class': c8.id,
            'from_section': sec8.id,
            'to_session': s2.id,
            'to_class': c9.id,
            'to_section': sec9.id,
        }
        res = self.client.get(reverse('student_promotion'), get_params)
        self.assertEqual(res.status_code, 200)

        rows = res.context['student_rows']
        self.assertEqual(len(rows), 3)

        # Bob has higher Bangla 1st -> Merit rank 1, Default new roll 1
        self.assertEqual(rows[0]['student'].id, st2.id)
        self.assertEqual(rows[0]['class_merit_rank'], 1)
        self.assertEqual(rows[0]['default_roll'], 1)

        # Amina -> Merit rank 2, Default new roll 2
        self.assertEqual(rows[1]['student'].id, st1.id)
        self.assertEqual(rows[1]['class_merit_rank'], 2)
        self.assertEqual(rows[1]['default_roll'], 2)

        # Charlie (Failing student) -> Merit rank 3, Default new roll 3
        self.assertEqual(rows[2]['student'].id, st3.id)
        self.assertEqual(rows[2]['class_merit_rank'], 3)
        self.assertEqual(rows[2]['default_roll'], 3)


class SimpleSectionDropdownTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_sec_ui', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)
        self.c8 = ClassLevel.objects.create(name="Class 8", numeric_order=8)
        self.c9 = ClassLevel.objects.create(name="Class 9", numeric_order=9)
        self.sec8_a = Section.objects.create(class_level=self.c8, name="A")
        self.sec9_a = Section.objects.create(class_level=self.c9, name="A")
        self.sec9_b = Section.objects.create(class_level=self.c9, name="B")

    def test_forms_render_simple_section_labels_and_scope_to_class(self):
        from academics.forms import ClassSubjectForm, TimetableFilterForm, PromotionFilterForm
        from attendance.forms import StudentAttendanceFilterForm, StudentAttendanceReportFilterForm
        from students.forms import StudentAdmissionForm
        from examinations.forms import MarksFilterForm, TabulationFilterForm, ResultSheetFilterForm

        single_forms = [
            ClassSubjectForm,
            TimetableFilterForm,
            StudentAttendanceFilterForm,
            StudentAttendanceReportFilterForm,
            StudentAdmissionForm,
            MarksFilterForm,
            TabulationFilterForm,
            ResultSheetFilterForm,
        ]
        for form_cls in single_forms:
            unbound = form_cls()
            self.assertEqual(unbound.fields['section'].queryset.count(), 0)

            bound = form_cls(data={'class_level': self.c9.id})
            qs = bound.fields['section'].queryset
            self.assertEqual(list(qs.values_list('id', flat=True)), [self.sec9_a.id, self.sec9_b.id])
            labels = [bound.fields['section'].label_from_instance(s) for s in qs]
            self.assertEqual(labels, ['A', 'B'])
            html = bound.as_p()
            self.assertNotIn("Class 9 - Section A", html)
            self.assertIn(">A</option>", html)
            self.assertIn(">B</option>", html)

        promo_unbound = PromotionFilterForm()
        self.assertEqual(promo_unbound.fields['from_section'].queryset.count(), 0)
        self.assertEqual(promo_unbound.fields['to_section'].queryset.count(), 0)

        promo_bound = PromotionFilterForm(data={'from_class': self.c8.id, 'to_class': self.c9.id})
        self.assertEqual(list(promo_bound.fields['from_section'].queryset.values_list('id', flat=True)), [self.sec8_a.id])
        self.assertEqual(list(promo_bound.fields['to_section'].queryset.values_list('id', flat=True)), [self.sec9_a.id, self.sec9_b.id])
        promo_html = promo_bound.as_p()
        self.assertNotIn("Class 8 - Section A", promo_html)
        self.assertNotIn("Class 9 - Section A", promo_html)

    def test_views_provide_class_sections_json_and_simple_options(self):
        for url_name in [
            'student_admission',
            'student_attendance',
            'student_attendance_report',
            'student_promotion',
            'timetable_view',
            'subject_assignment_list',
            'marks_entry',
            'tabulation_sheet',
            'result_sheet',
        ]:
            res = self.client.get(reverse(url_name))
            self.assertEqual(res.status_code, 200, f"{url_name} failed")
            raw_json = res.context.get('class_sections_json') or res.context.get('sections_by_class_json')
            self.assertIsNotNone(raw_json, f"{url_name} missing sections JSON")
            html = res.content.decode('utf-8')
            self.assertNotIn("Class 9 - Section A", html)
            if url_name in ('tabulation_sheet', 'result_sheet'):
                self.assertIn("function syncSections()", html)


class SubjectCatalogManagementTests(TestCase):
    def setUp(self):
        from core.models import School
        self.school = School.objects.create(name="Catalog High", slug="catalog-high", is_active=True)
        self.admin = User.objects.create_user(
            username="cat_admin", password="password123", role=User.Role.ADMIN, school=self.school
        )
        self.teacher = User.objects.create_user(
            username="cat_teacher", password="password123", role=User.Role.TEACHER, school=self.school
        )
        self.c6 = ClassLevel.objects.create(school=self.school, name="Class 6", numeric_order=6)
        self.c9 = ClassLevel.objects.create(school=self.school, name="Class 9", numeric_order=9)
        self.c10 = ClassLevel.objects.create(school=self.school, name="Class 10", numeric_order=10)

    def _login(self, user, role):
        self.client.force_login(user)
        sess = self.client.session
        sess['current_school_slug'] = self.school.slug
        sess['login_role'] = role
        sess.save()

    def test_admin_can_create_edit_and_delete_subject_with_full_rules(self):
        self._login(self.admin, 'school_admin')

        # 1. Create subject with CQ/MCQ/Practical, specific classes, group, and 4th subject flag
        res_create = self.client.post(reverse('subject_list'), {
            'full_subject_form': '1',
            'name': 'HIGHER MATHEMATICS',
            'code': '126',
            'classes': [self.c9.id, self.c10.id],
            'group': 'Science only',
            'is_optional': 'on',
            'has_cq': 'on',
            'cq_full_marks': '50',
            'cq_pass_marks': '17',
            'has_mcq': 'on',
            'mcq_full_marks': '25',
            'mcq_pass_marks': '8',
            'has_practical': 'on',
            'practical_full_marks': '25',
            'practical_pass_marks': '8',
            'full_marks': '100',
            'pass_marks': '33',
        }, follow=True)
        self.assertEqual(res_create.status_code, 200)

        sub = Subject.objects.get(school=self.school, code='126')
        self.assertEqual(sub.name, 'HIGHER MATHEMATICS')
        self.assertTrue(sub.is_optional)
        self.assertEqual(sub.group, 'Science only')
        self.assertEqual(sub.full_marks, Decimal('100.00'))
        self.assertEqual(sub.pass_marks, Decimal('33.00'))
        self.assertEqual(list(sub.classes.order_by('numeric_order').values_list('id', flat=True)), [self.c9.id, self.c10.id])

        # 2. Edit subject to ICT 50 marks (CQ 25 + MCQ 25) across Class 6, 9, 10
        res_edit = self.client.post(reverse('subject_edit', args=[sub.id]), {
            'full_subject_form': '1',
            'name': 'ICT',
            'code': '154',
            'classes': [self.c6.id, self.c9.id, self.c10.id],
            'group': 'General',
            'has_cq': 'on',
            'cq_full_marks': '25',
            'cq_pass_marks': '8',
            'has_mcq': 'on',
            'mcq_full_marks': '25',
            'mcq_pass_marks': '8',
            'full_marks': '50',
            'pass_marks': '17',
        }, follow=True)
        self.assertEqual(res_edit.status_code, 200)

        sub.refresh_from_db()
        self.assertEqual(sub.name, 'ICT')
        self.assertEqual(sub.code, '154')
        self.assertFalse(sub.is_optional)
        self.assertFalse(sub.has_practical)
        self.assertEqual(sub.full_marks, Decimal('50.00'))
        self.assertEqual(sub.pass_marks, Decimal('17.00'))
        self.assertEqual(sub.group, 'General')
        self.assertEqual(list(sub.classes.order_by('numeric_order').values_list('id', flat=True)), [self.c6.id, self.c9.id, self.c10.id])

        # 3. Filters on subject_list work cleanly
        res_filter = self.client.get(reverse('subject_list'), {'class_level': self.c6.id, 'q': 'ICT'})
        self.assertContains(res_filter, 'ICT')

        # 4. Delete subject
        res_del = self.client.post(reverse('subject_delete', args=[sub.id]), follow=True)
        self.assertEqual(res_del.status_code, 200)
        self.assertFalse(Subject.objects.filter(id=sub.id).exists())

    def test_seed_nctb_and_teacher_read_only_protection(self):
        # Teacher can view subject_list, but cannot seed, create, edit, or delete
        self._login(self.teacher, 'teacher')
        self.assertEqual(self.client.get(reverse('subject_list')).status_code, 200)

        self.client.post(reverse('subject_list'), {'action': 'seed_nctb'})
        self.assertEqual(Subject.objects.filter(school=self.school).count(), 0)

        # Admin seeds standard NCTB subjects scoped to this school
        self._login(self.admin, 'school_admin')
        res_seed = self.client.post(reverse('subject_list'), {'action': 'seed_nctb'}, follow=True)
        self.assertEqual(res_seed.status_code, 200)
        self.assertEqual(Subject.objects.filter(school=self.school).count(), 23)
        self.assertContains(res_seed, 'with BAN')
        self.assertContains(res_seed, 'with ENG')
        self.assertNotIn('with ICT', res_seed.content.decode('utf-8'))






