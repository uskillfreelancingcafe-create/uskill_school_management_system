from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from academics.models import ClassLevel, Section, Subject, ClassSubject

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
