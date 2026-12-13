from datetime import date
from django.test import TestCase, Client
from django.urls import reverse
from django.contrib.auth import get_user_model
from staff.models import Department, Designation, StaffProfile

User = get_user_model()

class StaffModelTests(TestCase):
    def setUp(self):
        self.dept = Department.objects.create(name="Science", description="Science Faculty")
        self.desig = Designation.objects.create(title="Senior Physics Teacher", department=self.dept)
        self.user = User.objects.create_user(
            username='dr_einstein',
            password='password123',
            first_name='Albert',
            last_name='Einstein',
            role=User.Role.TEACHER
        )
        self.staff = StaffProfile.objects.create(
            user=self.user,
            employee_id="EMP-101",
            department=self.dept,
            designation=self.desig,
            gender="M",
            date_of_joining=date(2025, 1, 15),
            basic_salary=4500.00
        )

    def test_department_and_designation_str(self):
        self.assertEqual(str(self.dept), "Science")
        self.assertEqual(str(self.desig), "Senior Physics Teacher")

    def test_staff_profile_str(self):
        self.assertEqual(str(self.staff), "Albert Einstein (EMP-101)")


class StaffViewsTests(TestCase):
    def setUp(self):
        self.client = Client()
        self.admin = User.objects.create_user(username='admin_staff', password='password', role=User.Role.ADMIN)
        self.client.force_login(self.admin)

        self.dept = Department.objects.create(name="Humanities")
        self.desig = Designation.objects.create(title="Lecturer", department=self.dept)
        self.teacher_user = User.objects.create_user(
            username='john_keats',
            first_name='John',
            last_name='Keats',
            password='password',
            role=User.Role.TEACHER
        )
        self.staff = StaffProfile.objects.create(
            user=self.teacher_user,
            employee_id="EMP-202",
            department=self.dept,
            designation=self.desig,
            gender="M",
            date_of_joining=date(2025, 3, 1),
            basic_salary=3200.00
        )

    def test_staff_list_get_and_filter(self):
        # List all
        res = self.client.get(reverse('staff_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "John Keats")
        self.assertContains(res, "EMP-202")

        # Department filter
        res_dept = self.client.get(reverse('staff_list'), {'department': self.dept.id})
        self.assertEqual(res_dept.status_code, 200)
        self.assertContains(res_dept, "EMP-202")

        # Search query
        res_search = self.client.get(reverse('staff_list'), {'q': 'Keats'})
        self.assertEqual(res_search.status_code, 200)
        self.assertContains(res_search, "John Keats")

    def test_staff_detail_view(self):
        url = reverse('staff_detail', args=[self.staff.id])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertTemplateUsed(res, 'staff/staff_detail.html')
        self.assertContains(res, "EMP-202")
        # Ensure Edit Profile button points to in-app edit view, never Django admin
        self.assertContains(res, reverse('staff_edit', args=[self.staff.id]))
        self.assertNotContains(res, '/admin/staff/staffprofile/')

    def test_staff_edit_get_and_post(self):
        edit_url = reverse('staff_edit', args=[self.staff.id])
        # GET
        res_get = self.client.get(edit_url)
        self.assertEqual(res_get.status_code, 200)
        self.assertTemplateUsed(res_get, 'staff/staff_form.html')
        self.assertContains(res_get, "Edit Staff Member")

        # POST update
        post_data = {
            'first_name': 'Johnathan',
            'last_name': 'Keats',
            'username': 'john_keats',
            'email': 'j_keats@school.edu',
            'role': User.Role.TEACHER,
            'password': '',  # Keep existing password
            'employee_id': 'EMP-202',
            'department': self.dept.id,
            'designation': self.desig.id,
            'gender': 'M',
            'date_of_joining': '2025-03-01',
            'qualification': 'M.A. in Literature, B.Ed (Distinction)',
            'emergency_contact': '+880 1711-554433',
            'basic_salary': '3500.00',
            'is_active': True,
        }
        res_post = self.client.post(edit_url, data=post_data, follow=True)
        self.assertEqual(res_post.status_code, 200)
        self.staff.refresh_from_db()
        self.staff.user.refresh_from_db()
        self.assertEqual(self.staff.user.first_name, 'Johnathan')
        self.assertEqual(self.staff.qualification, 'M.A. in Literature, B.Ed (Distinction)')
        self.assertEqual(self.staff.emergency_contact, '+880 1711-554433')
        self.assertTrue(self.staff.user.check_password('password'))

    def test_staff_create_post(self):
        post_data = {
            'first_name': 'Marie',
            'last_name': 'Curie',
            'username': 'm_curie',
            'email': 'curie@school.edu',
            'role': User.Role.TEACHER,
            'password': 'safePassword99',
            'employee_id': 'EMP-303',
            'department': self.dept.id,
            'designation': self.desig.id,
            'gender': 'F',
            'date_of_joining': '2026-01-10',
            'basic_salary': '5000.00',
            'is_active': True,
        }
        res = self.client.post(reverse('staff_create'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        new_staff = StaffProfile.objects.filter(employee_id='EMP-303').first()
        self.assertIsNotNone(new_staff)
        self.assertEqual(new_staff.user.username, 'm_curie')
        self.assertTrue(new_staff.user.check_password('safePassword99'))

    def test_staff_create_with_auto_generated_password(self):
        post_data = {
            'first_name': 'Isaac',
            'last_name': 'Newton',
            'username': 'i_newton',
            'email': 'newton@school.edu',
            'role': User.Role.TEACHER,
            'password': '',  # Blank: should auto-generate random password
            'employee_id': 'EMP-404',
            'department': self.dept.id,
            'designation': self.desig.id,
            'gender': 'M',
            'date_of_joining': '2026-02-01',
            'basic_salary': '6000.00',
            'is_active': True,
        }
        res = self.client.post(reverse('staff_create'), data=post_data, follow=True)
        self.assertEqual(res.status_code, 200)
        staff_newton = StaffProfile.objects.filter(employee_id='EMP-404').first()
        self.assertIsNotNone(staff_newton)
        self.assertIsNotNone(staff_newton.user.initial_password)
        self.assertEqual(len(staff_newton.user.initial_password), 8)
        self.assertTrue(staff_newton.user.check_password(staff_newton.user.initial_password))
        self.assertTrue(staff_newton.user.must_change_password)

    def test_reset_staff_account(self):
        res = self.client.get(reverse('reset_staff_account', args=[self.staff.id]), follow=True)
        self.assertEqual(res.status_code, 200)
        self.staff.user.refresh_from_db()
        self.assertIsNotNone(self.staff.user.initial_password)
        self.assertEqual(len(self.staff.user.initial_password), 8)
        self.assertTrue(self.staff.user.check_password(self.staff.user.initial_password))
        self.assertTrue(self.staff.user.must_change_password)

    def test_department_list_get_and_post_actions(self):
        # GET
        res = self.client.get(reverse('department_list'))
        self.assertEqual(res.status_code, 200)

        # POST add department
        res_dept = self.client.post(reverse('department_list'), data={
            'action': 'add_department',
            'name': 'Mathematics',
            'description': 'Pure and Applied Mathematics'
        }, follow=True)
        self.assertEqual(res_dept.status_code, 200)
        self.assertTrue(Department.objects.filter(name='Mathematics').exists())

        # POST add designation
        math_dept = Department.objects.get(name='Mathematics')
        res_desig = self.client.post(reverse('department_list'), data={
            'action': 'add_designation',
            'title': 'Head of Mathematics',
            'department': math_dept.id
        }, follow=True)
        self.assertEqual(res_desig.status_code, 200)
        self.assertTrue(Designation.objects.filter(title='Head of Mathematics').exists())

    def test_staff_photo_upload_edit_clear_and_display(self):
        import io
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile
        from core.models import StoredMediaFile

        buf = io.BytesIO()
        Image.new('RGB', (80, 80), (20, 90, 160)).save(buf, format='PNG')
        img_bytes = buf.getvalue()
        uploaded = SimpleUploadedFile('staff_avatar.png', img_bytes, content_type='image/png')

        # Create staff with photo
        res_create = self.client.post(reverse('staff_create'), data={
            'first_name': 'Nadia',
            'last_name': 'Islam',
            'username': 'nadia_staff',
            'email': 'nadia@school.edu',
            'role': User.Role.TEACHER,
            'phone_number': '01700001111',
            'profile_picture': uploaded,
            'employee_id': 'EMP-PIC-1',
            'department': self.dept.id,
            'designation': self.desig.id,
            'gender': 'F',
            'date_of_joining': '2026-01-10',
            'basic_salary': '25000.00',
            'is_active': True,
        }, follow=True)
        self.assertEqual(res_create.status_code, 200)

        staff_nadia = StaffProfile.objects.get(employee_id='EMP-PIC-1')
        self.assertTrue(bool(staff_nadia.user.profile_picture))
        self.assertTrue(StoredMediaFile.objects.filter(name=staff_nadia.user.profile_picture.name).exists())

        # Photo renders on staff_list and staff_detail, and HTTP /media/... serves 200
        res_list = self.client.get(reverse('staff_list'))
        self.assertContains(res_list, staff_nadia.user.profile_picture.url)

        res_detail = self.client.get(reverse('staff_detail', args=[staff_nadia.id]))
        self.assertContains(res_detail, staff_nadia.user.profile_picture.url)

        res_media = self.client.get(staff_nadia.user.profile_picture.url)
        self.assertEqual(res_media.status_code, 200)
        self.assertEqual(res_media.content, img_bytes)

        # Clear photo via staff_edit
        res_clear = self.client.post(reverse('staff_edit', args=[staff_nadia.id]), data={
            'first_name': 'Nadia',
            'last_name': 'Islam',
            'username': 'nadia_staff',
            'email': 'nadia@school.edu',
            'role': User.Role.TEACHER,
            'phone_number': '01700001111',
            'clear_photo': '1',
            'employee_id': 'EMP-PIC-1',
            'department': self.dept.id,
            'designation': self.desig.id,
            'gender': 'F',
            'date_of_joining': '2026-01-10',
            'basic_salary': '25000.00',
            'is_active': True,
        }, follow=True)
        self.assertEqual(res_clear.status_code, 200)
        staff_nadia.user.refresh_from_db()
        self.assertFalse(bool(staff_nadia.user.profile_picture))

    def test_staff_id_cards_single_and_bulk_views_and_pdfs(self):
        import io
        from PIL import Image
        from django.core.files.base import ContentFile

        buf = io.BytesIO()
        Image.new('RGB', (100, 120), (40, 140, 90)).save(buf, format='PNG')
        self.staff.user.profile_picture.save('einstein.png', ContentFile(buf.getvalue()), save=True)

        # Single Staff ID Card PDF embeds photo from storage
        res_single = self.client.get(reverse('staff_id_card_pdf', args=[self.staff.id]))
        self.assertEqual(res_single.status_code, 200)
        self.assertEqual(res_single['Content-Type'], 'application/pdf')
        self.assertIn(f"staff_id_{self.staff.employee_id}.pdf", res_single['Content-Disposition'])
        self.assertIn(b'/Subtype /Image', res_single.content)

        # Bulk Staff ID Cards HTML preview
        res_bulk_html = self.client.get(reverse('bulk_staff_id_cards_view'))
        self.assertEqual(res_bulk_html.status_code, 200)
        self.assertContains(res_bulk_html, self.staff.employee_id)
        self.assertContains(res_bulk_html, self.staff.user.profile_picture.url)

        # Bulk Staff ID Cards A4 PDF Sheet
        res_bulk_pdf = self.client.get(reverse('bulk_staff_id_cards_pdf'))
        self.assertEqual(res_bulk_pdf.status_code, 200)
        self.assertEqual(res_bulk_pdf['Content-Type'], 'application/pdf')
        self.assertIn(b'/Subtype /Image', res_bulk_pdf.content)

        # Filtered bulk view (non-existent search shows empty state without crashing)
        res_empty = self.client.get(reverse('bulk_staff_id_cards_view'), {'q': 'NONEXISTENT_999'})
        self.assertEqual(res_empty.status_code, 200)
        self.assertContains(res_empty, "No Active Staff Found")

        # Permission check: staff member can download own ID card, blocked from bulk admin sheet
        self.client.force_login(self.staff.user)
        res_own = self.client.get(reverse('staff_id_card_pdf', args=[self.staff.id]))
        self.assertEqual(res_own.status_code, 200)
        self.assertEqual(res_own['Content-Type'], 'application/pdf')

        res_bulk_denied = self.client.get(reverse('bulk_staff_id_cards_view'))
        self.assertNotEqual(res_bulk_denied.status_code, 200)
