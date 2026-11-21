from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from core.models import AcademicSession
from academics.models import ClassLevel, Section, Subject, ClassSubject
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
        }
        res_post = self.client.post(post_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.assertContains(res_post, "Academic Transition Executed")

        # Verify enrollments: historical s1 enrollment preserved, s2 target enrollment created
        self.assertEqual(StudentEnrollment.objects.filter(student=student).count(), 2)
        
        enr_s1 = StudentEnrollment.objects.get(student=student, session=s1)
        self.assertEqual(enr_s1.class_level, c9)
        self.assertEqual(enr_s1.roll_number, 1)

        enr_s2 = StudentEnrollment.objects.get(student=student, session=s2)
        self.assertEqual(enr_s2.class_level, c10)
        self.assertEqual(enr_s2.section, sec10)
        self.assertEqual(enr_s2.roll_number, 2)

