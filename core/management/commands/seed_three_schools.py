import uuid
import math
from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import User
from academics.models import ClassLevel, Section, Subject, ClassSubject
from core.models import School, SchoolSetting, AcademicSession, AcademicTerm, Notice
from examinations.models import GradeScale, Exam, ExamSubject, StudentMark
from finance.models import (
    FeeCategory, FeeStructure, PrivilegeWaiverRule,
    FeeInvoice, FeeInvoiceItem, FeePayment,
    IncomeCategory, Income, ExpenseCategory, Expense
)
from staff.models import Department, Designation, StaffProfile
from students.models import Student, StudentEnrollment


class Command(BaseCommand):
    help = "Seeds demo data into the 3 provisioned schools: 50 students, 10 teachers, 1 admin, 1 accountant, 4 peons, 10 transactions, 2 exams, all NCTB subjects."

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Reset student, transaction, and exam data for target schools before seeding'
        )

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Starting demo data seeding for 3 provisioned schools..."))

        # Clean up any stray orphan students (school_id is None)
        orphans = Student.objects.filter(school__isnull=True)
        if orphans.exists():
            cnt = orphans.count()
            orphans.delete()
            self.stdout.write(f"Removed {cnt} orphan students with null school.")

        # Ensure global PrivilegeWaiverRules exist
        PrivilegeWaiverRule.objects.get_or_create(
            privilege='SCHOLARSHIP',
            defaults={
                'tuition_discount_percent': Decimal('100.00'),
                'other_discount_percent': Decimal('50.00'),
                'description': 'Full Academic Scholarship'
            }
        )
        PrivilegeWaiverRule.objects.get_or_create(
            privilege='HALF_TUITION',
            defaults={
                'tuition_discount_percent': Decimal('50.00'),
                'other_discount_percent': Decimal('0.00'),
                'description': 'Half Tuition Fee Waiver'
            }
        )
        PrivilegeWaiverRule.objects.get_or_create(
            privilege='SPECIAL_WAIVER',
            defaults={
                'tuition_discount_percent': Decimal('75.00'),
                'other_discount_percent': Decimal('25.00'),
                'description': 'Special Financial Aid'
            }
        )

        schools_config = [
            {
                "slug": "asiyabarihighschool",
                "code": "ABHS",
                "prefix": "abhs",
                "motto": "Knowledge, Faith, and Prosperity",
                "address": "Asiya Bari, Tangail, Dhaka, Bangladesh",
                "phone": "+880 1711-223344",
                "admin_username": "headteacher_nurealom",
                "admin_name": "Md. Nure Alom",
                "admin_email": "headteacher@asiyabari.edu.bd",
            },
            {
                "slug": "matkholamlhighschool",
                "code": "MMLHS",
                "prefix": "mml",
                "motto": "Excellence in Learning & Character Building",
                "address": "Matkhola, Kishoreganj, Dhaka, Bangladesh",
                "phone": "+880 1712-334455",
                "admin_username": "matkholamlhighschool",
                "admin_name": "Md. Asaduzzaman Khan",
                "admin_email": "asaduzzaman@gmail.com",
            },
            {
                "slug": "uskill",
                "code": "USMS",
                "prefix": "us",
                "motto": "Innovating Education for Tomorrow's Leaders",
                "address": "House 42, Road 11, Dhanmondi, Dhaka-1209, Bangladesh",
                "phone": "+880 1713-445566",
                "admin_username": "masumkhan",
                "admin_name": "Masum Khan",
                "admin_email": "masumkhan@uskillschool.edu.bd",
            },
        ]

        for cfg in schools_config:
            school = School.objects.filter(slug=cfg["slug"]).first()
            if not school:
                self.stdout.write(self.style.WARNING(f"School with slug '{cfg['slug']}' not found! Skipping."))
                continue

            self.stdout.write(self.style.HTTP_INFO(f"\n=================================================="))
            self.stdout.write(self.style.HTTP_INFO(f"Seeding Data for: {school.name} ({school.slug}, ID: {school.id})"))
            self.stdout.write(self.style.HTTP_INFO(f"=================================================="))

            with transaction.atomic():
                self.seed_school(school, cfg)

        self.stdout.write(self.style.SUCCESS("\nAll 3 schools successfully seeded and verified!"))

    def seed_school(self, school, cfg):
        # 1. School Setting, Session & Terms
        session, term1, term2 = self.ensure_core_settings(school, cfg)

        # 2. Classes & Sections (6 to 10; Section A & B)
        classes_map, sections_map = self.ensure_classes_and_sections(school)

        # 3. All 23 NCTB Subjects & Class mappings
        subjects_map = self.ensure_nctb_subjects(school, classes_map)

        # 4. Grading Scales (A+ down to F)
        self.ensure_grade_scales(school)

        # 5. Staff: 1 Admin, 10 Teachers, 1 Accountant, 4 Peons
        admin_user, teachers, accountant, peons = self.seed_staff(school, cfg)

        # 6. Assign Class Subjects to Teachers
        self.assign_class_subjects(classes_map, sections_map, subjects_map, teachers)

        # 7. 50 Students & Enrollments (10 per class: 5 in Sec A, 5 in Sec B)
        students_by_class = self.seed_students(school, session, classes_map, sections_map, cfg)

        # 8. 10 Financial Transactions (6 Fee Invoices + 6 Fee Payments, 2 Incomes, 2 Expenses)
        self.seed_finance(school, session, classes_map, students_by_class, accountant, admin_user)

        # 9. 2 Exams (Half Yearly & Final) with Subjects and Marks
        self.seed_examinations(school, session, term1, term2, classes_map, subjects_map, students_by_class)

    def ensure_core_settings(self, school, cfg):
        # School Setting
        setting, _ = SchoolSetting.objects.get_or_create(
            school=school,
            defaults={
                "school_name": school.name,
                "school_motto": cfg["motto"],
                "address": cfg["address"],
                "phone": cfg["phone"],
                "email": cfg["admin_email"],
            }
        )
        if not setting.address:
            setting.address = cfg["address"]
            setting.save()

        # Academic Session 2026-2027
        session, _ = AcademicSession.objects.get_or_create(
            school=school,
            name="2026-2027",
            defaults={
                "start_date": date(2026, 1, 1),
                "end_date": date(2026, 12, 31),
                "is_current": True,
            }
        )
        if not session.is_current:
            AcademicSession.objects.filter(school=school).exclude(id=session.id).update(is_current=False)
            session.is_current = True
            session.save()

        # Terms
        term1, _ = AcademicTerm.objects.get_or_create(
            session=session,
            name="First Term",
            defaults={"is_current": True}
        )
        term2, _ = AcademicTerm.objects.get_or_create(
            session=session,
            name="Second Term",
            defaults={"is_current": False}
        )

        return session, term1, term2

    def ensure_classes_and_sections(self, school):
        class_data = [
            ("Class 6", 6),
            ("Class 7", 7),
            ("Class 8", 8),
            ("Class 9", 9),
            ("Class 10", 10),
        ]
        classes_map = {}
        sections_map = {}

        for c_name, order in class_data:
            cl, _ = ClassLevel.objects.get_or_create(
                school=school,
                numeric_order=order,
                defaults={"name": c_name}
            )
            classes_map[order] = cl

            sec_a, _ = Section.objects.get_or_create(
                class_level=cl,
                name="A",
                defaults={"capacity": 50}
            )
            sec_b, _ = Section.objects.get_or_create(
                class_level=cl,
                name="B",
                defaults={"capacity": 50}
            )
            sections_map[order] = {"A": sec_a, "B": sec_b}

        return classes_map, sections_map

    def ensure_nctb_subjects(self, school, classes_map):
        junior_classes = [classes_map[6], classes_map[7], classes_map[8]]
        senior_classes = [classes_map[9], classes_map[10]]
        all_classes = [classes_map[6], classes_map[7], classes_map[8], classes_map[9], classes_map[10]]

        nctb_defs = [
            {
                "name": "Bangla 1st Paper", "code": "101", "classes": all_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Bangla 2nd Paper", "code": "102", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Bangla 2nd Paper", "code": "102J", "classes": junior_classes,
                "has_cq": True, "cq_full": Decimal('35.00'), "cq_pass": Decimal('12.00'),
                "has_mcq": True, "mcq_full": Decimal('15.00'), "mcq_pass": Decimal('5.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('50.00'), "pass": Decimal('17.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "English 1st Paper", "code": "107", "classes": all_classes,
                "has_cq": True, "cq_full": Decimal('100.00'), "cq_pass": Decimal('33.00'),
                "has_mcq": False, "mcq_full": Decimal('0.00'), "mcq_pass": Decimal('0.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "English 2nd Paper", "code": "108", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('100.00'), "cq_pass": Decimal('33.00'),
                "has_mcq": False, "mcq_full": Decimal('0.00'), "mcq_pass": Decimal('0.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "English 2nd Paper", "code": "108J", "classes": junior_classes,
                "has_cq": True, "cq_full": Decimal('50.00'), "cq_pass": Decimal('17.00'),
                "has_mcq": False, "mcq_full": Decimal('0.00'), "mcq_pass": Decimal('0.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('50.00'), "pass": Decimal('17.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Mathematics", "code": "109", "classes": all_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Islam and Moral Education", "code": "111", "classes": all_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Hindu Religion and Moral Education", "code": "112", "classes": all_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Information and Communication Technology (ICT)", "code": "154", "classes": all_classes,
                "has_cq": True, "cq_full": Decimal('25.00'), "cq_pass": Decimal('8.00'),
                "has_mcq": True, "mcq_full": Decimal('25.00'), "mcq_pass": Decimal('8.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('50.00'), "pass": Decimal('17.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Science", "code": "127", "classes": junior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            {
                "name": "Bangladesh and Global Studies", "code": "150", "classes": junior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": False,
            },
            # Senior Science subjects
            {
                "name": "Physics", "code": "136", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('50.00'), "cq_pass": Decimal('17.00'),
                "has_mcq": True, "mcq_full": Decimal('25.00'), "mcq_pass": Decimal('8.00'),
                "has_prac": True, "prac_full": Decimal('25.00'), "prac_pass": Decimal('8.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Science", "is_opt": False,
            },
            {
                "name": "Chemistry", "code": "137", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('50.00'), "cq_pass": Decimal('17.00'),
                "has_mcq": True, "mcq_full": Decimal('25.00'), "mcq_pass": Decimal('8.00'),
                "has_prac": True, "prac_full": Decimal('25.00'), "prac_pass": Decimal('8.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Science", "is_opt": False,
            },
            {
                "name": "Biology", "code": "138", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('50.00'), "cq_pass": Decimal('17.00'),
                "has_mcq": True, "mcq_full": Decimal('25.00'), "mcq_pass": Decimal('8.00'),
                "has_prac": True, "prac_full": Decimal('25.00'), "prac_pass": Decimal('8.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Science", "is_opt": False,
            },
            {
                "name": "Higher Mathematics", "code": "126", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('50.00'), "cq_pass": Decimal('17.00'),
                "has_mcq": True, "mcq_full": Decimal('25.00'), "mcq_pass": Decimal('8.00'),
                "has_prac": True, "prac_full": Decimal('25.00'), "prac_pass": Decimal('8.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Science", "is_opt": True,
            },
            # Senior Humanities subjects
            {
                "name": "History of Bangladesh and World Civilization", "code": "153", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Humanities", "is_opt": False,
            },
            {
                "name": "Geography", "code": "110", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Humanities", "is_opt": False,
            },
            {
                "name": "Civics and Citizenship", "code": "140", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Humanities", "is_opt": False,
            },
            # Senior Business Studies subjects
            {
                "name": "Accounting", "code": "146", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Business Studies", "is_opt": False,
            },
            {
                "name": "Finance and Banking", "code": "152", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Business Studies", "is_opt": False,
            },
            {
                "name": "Business Entrepreneurship", "code": "143", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('70.00'), "cq_pass": Decimal('23.00'),
                "has_mcq": True, "mcq_full": Decimal('30.00'), "mcq_pass": Decimal('10.00'),
                "has_prac": False, "prac_full": Decimal('0.00'), "prac_pass": Decimal('0.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "Business Studies", "is_opt": False,
            },
            {
                "name": "Agriculture", "code": "134", "classes": senior_classes,
                "has_cq": True, "cq_full": Decimal('50.00'), "cq_pass": Decimal('17.00'),
                "has_mcq": True, "mcq_full": Decimal('25.00'), "mcq_pass": Decimal('8.00'),
                "has_prac": True, "prac_full": Decimal('25.00'), "prac_pass": Decimal('8.00'),
                "full": Decimal('100.00'), "pass": Decimal('33.00'), "group": "General", "is_opt": True,
            },
        ]

        subjects_map = {}
        for s_def in nctb_defs:
            target_classes = s_def["classes"]
            subj, _ = Subject.objects.update_or_create(
                school=school,
                code=s_def["code"],
                defaults={
                    "name": s_def["name"],
                    "has_cq": s_def["has_cq"],
                    "cq_full_marks": s_def["cq_full"],
                    "cq_pass_marks": s_def["cq_pass"],
                    "has_mcq": s_def["has_mcq"],
                    "mcq_full_marks": s_def["mcq_full"],
                    "mcq_pass_marks": s_def["mcq_pass"],
                    "has_practical": s_def["has_prac"],
                    "practical_full_marks": s_def["prac_full"],
                    "practical_pass_marks": s_def["prac_pass"],
                    "full_marks": s_def["full"],
                    "pass_marks": s_def["pass"],
                    "group": s_def["group"],
                    "is_optional": s_def["is_opt"],
                }
            )
            subj.classes.set(target_classes)
            subjects_map[s_def["code"]] = subj

        return subjects_map

    def ensure_grade_scales(self, school):
        scales = [
            ("A+", Decimal("80.00"), Decimal("100.00"), Decimal("5.00"), "Outstanding"),
            ("A", Decimal("70.00"), Decimal("79.99"), Decimal("4.00"), "Excellent"),
            ("A-", Decimal("60.00"), Decimal("69.99"), Decimal("3.50"), "Very Good"),
            ("B", Decimal("50.00"), Decimal("59.99"), Decimal("3.00"), "Good"),
            ("C", Decimal("40.00"), Decimal("49.99"), Decimal("2.00"), "Satisfactory"),
            ("D", Decimal("33.00"), Decimal("39.99"), Decimal("1.00"), "Pass"),
            ("F", Decimal("0.00"), Decimal("32.99"), Decimal("0.00"), "Fail"),
        ]
        for gname, min_s, max_s, gp, rem in scales:
            GradeScale.objects.get_or_create(
                school=school,
                grade_name=gname,
                defaults={
                    "min_score": min_s,
                    "max_score": max_s,
                    "grade_point": gp,
                    "remark": rem,
                }
            )

    def seed_staff(self, school, cfg):
        # 1. Departments
        dept_specs = [
            ("Administration & Management", "Leadership, Institutional Governance & Records"),
            ("Academic & Teaching", "General Instruction, Curriculum & Classroom Delivery"),
            ("Science", "Physics, Chemistry, Biology & Laboratory Practice"),
            ("Humanities", "History, Civics, Geography & Social Studies"),
            ("Languages", "Bangla & English Literature, Grammar & Communication"),
            ("Commerce", "Accounting, Finance & Business Entrepreneurship"),
            ("Accounts & Finance", "Billing, Collections, Cash Management & Payroll"),
            ("Support Services", "Campus Security, Maintenance & Facility Logistics"),
        ]
        depts = {}
        for dname, desc in dept_specs:
            d, _ = Department.objects.get_or_create(
                school=school,
                name=dname,
                defaults={"description": desc}
            )
            depts[dname] = d

        # 2. Designations
        desig_specs = [
            ("Head Teacher / Principal", depts["Administration & Management"]),
            ("Senior Teacher", depts["Academic & Teaching"]),
            ("Assistant Teacher", depts["Academic & Teaching"]),
            ("Accountant / Cashier", depts["Accounts & Finance"]),
            ("Senior Peon / Office Attendant", depts["Administration & Management"]),
            ("Security Guard", depts["Support Services"]),
            ("Cleaning Staff", depts["Support Services"]),
            ("Lab Attendant", depts["Academic & Teaching"]),
        ]
        desigs = {}
        for title, d in desig_specs:
            desig, _ = Designation.objects.get_or_create(
                school=school,
                title=title,
                defaults={"department": d}
            )
            desigs[title] = desig

        # 3. 1 Admin / Principal
        admin_user = User.objects.filter(username=cfg["admin_username"]).first()
        if not admin_user:
            admin_user = User.objects.filter(school=school, role=User.Role.ADMIN).first()
        if not admin_user:
            admin_user = User.objects.create_user(
                username=cfg["admin_username"],
                email=cfg["admin_email"],
                password="admin1234password",
                role=User.Role.ADMIN,
                school=school,
                first_name=cfg["admin_name"].split()[0],
                last_name=" ".join(cfg["admin_name"].split()[1:]),
            )
        else:
            admin_user.role = User.Role.ADMIN
            admin_user.school = school
            admin_user.save()

        # Ensure StaffProfile for Admin
        StaffProfile.objects.update_or_create(
            user=admin_user,
            defaults={
                "school": school,
                "employee_id": f"{cfg['code']}-EMP-001",
                "department": depts["Administration & Management"],
                "designation": desigs["Head Teacher / Principal"],
                "gender": "M",
                "date_of_birth": date(1975, 4, 12),
                "date_of_joining": date(2018, 1, 1),
                "qualification": "M.Sc, M.Ed (1st Class)",
                "basic_salary": Decimal("65000.00"),
                "emergency_contact": cfg["phone"],
                "is_active": True,
            }
        )

        # 4. 10 Teachers
        teacher_names = [
            ("Jewel", "Rana", "M", "M.Sc in Mathematics", Decimal("42000.00"), depts["Science"], desigs["Senior Teacher"]),
            ("Farhana", "Akter", "F", "M.A in English Literature", Decimal("40000.00"), depts["Languages"], desigs["Senior Teacher"]),
            ("Md. Zahirul", "Islam", "M", "M.A in Bangla Literature", Decimal("38000.00"), depts["Languages"], desigs["Senior Teacher"]),
            ("Nasrin", "Sultana", "F", "M.Sc in Physics", Decimal("40000.00"), depts["Science"], desigs["Senior Teacher"]),
            ("Kamrul", "Hasan", "M", "M.Sc in Chemistry", Decimal("36000.00"), depts["Science"], desigs["Assistant Teacher"]),
            ("Tania", "Khatun", "F", "M.Sc in Botany / Biology", Decimal("35000.00"), depts["Science"], desigs["Assistant Teacher"]),
            ("Mahfuzur", "Rahman", "M", "M.Com in Accounting", Decimal("37000.00"), depts["Commerce"], desigs["Assistant Teacher"]),
            ("Salma", "Begum", "F", "M.A in History & Civilizations", Decimal("35000.00"), depts["Humanities"], desigs["Assistant Teacher"]),
            ("Shariful", "Alam", "M", "B.Sc in Computer Science & Engineering", Decimal("38000.00"), depts["Academic & Teaching"], desigs["Assistant Teacher"]),
            ("Nurul", "Huda", "M", "M.A in Islamic Studies", Decimal("34000.00"), depts["Academic & Teaching"], desigs["Assistant Teacher"]),
        ]

        teachers = []
        for idx, (fn, ln, gen, qual, sal, dept, desig) in enumerate(teacher_names, start=1):
            if cfg["slug"] == "asiyabarihighschool" and idx == 1:
                uname = "teacher_jewel"
            else:
                uname = f"{cfg['prefix']}_teacher_{idx}"

            t_user, created = User.objects.get_or_create(
                username=uname,
                defaults={
                    "email": f"{uname}@{cfg['slug']}.edu.bd",
                    "first_name": fn,
                    "last_name": ln,
                    "role": User.Role.TEACHER,
                    "school": school,
                    "is_active": True,
                }
            )
            if not created:
                t_user.role = User.Role.TEACHER
                t_user.school = school
                t_user.first_name = fn
                t_user.last_name = ln
                t_user.save()
            t_user.set_password("teacher123")
            t_user.initial_password = "teacher123"
            t_user.save()

            StaffProfile.objects.update_or_create(
                user=t_user,
                defaults={
                    "school": school,
                    "employee_id": f"{cfg['code']}-EMP-{idx+1:03d}",
                    "department": dept,
                    "designation": desig,
                    "gender": gen,
                    "date_of_birth": date(1985 + (idx % 10), (idx % 12) + 1, 10),
                    "date_of_joining": date(2020 + (idx % 4), 1, 15),
                    "qualification": qual,
                    "basic_salary": sal,
                    "emergency_contact": f"+880 1711-88{idx:02d}99",
                    "is_active": True,
                }
            )
            teachers.append(t_user)

        # 5. 1 Accountant
        acc_uname = f"{cfg['prefix']}_accountant"
        acc_user, _ = User.objects.get_or_create(
            username=acc_uname,
            defaults={
                "email": f"{acc_uname}@{cfg['slug']}.edu.bd",
                "first_name": "Kawsar",
                "last_name": "Ahmed",
                "role": User.Role.ACCOUNTANT,
                "school": school,
                "is_active": True,
            }
        )
        acc_user.role = User.Role.ACCOUNTANT
        acc_user.school = school
        acc_user.set_password("accountant123")
        acc_user.initial_password = "accountant123"
        acc_user.save()

        StaffProfile.objects.update_or_create(
            user=acc_user,
            defaults={
                "school": school,
                "employee_id": f"{cfg['code']}-EMP-012",
                "department": depts["Accounts & Finance"],
                "designation": desigs["Accountant / Cashier"],
                "gender": "M",
                "date_of_birth": date(1989, 7, 24),
                "date_of_joining": date(2021, 3, 1),
                "qualification": "B.B.A (Finance & Banking)",
                "basic_salary": Decimal("32000.00"),
                "emergency_contact": "+880 1711-998877",
                "is_active": True,
            }
        )

        # 6. 4 Peons / Support Staff
        peon_specs = [
            ("Mokbul", "Hossain", "M", "Senior Peon / Office Attendant", depts["Administration & Management"], Decimal("20000.00")),
            ("Abul", "Kalam", "M", "Security Guard", depts["Support Services"], Decimal("18000.00")),
            ("Fatema", "Bibi", "F", "Cleaning Staff", depts["Support Services"], Decimal("16000.00")),
            ("Shahjahan", "Mia", "M", "Lab Attendant", depts["Academic & Teaching"], Decimal("19000.00")),
        ]

        peons = []
        for p_idx, (p_fn, p_ln, p_gen, p_title, p_dept, p_sal) in enumerate(peon_specs, start=1):
            p_uname = f"{cfg['prefix']}_peon_{p_idx}"
            p_user, _ = User.objects.get_or_create(
                username=p_uname,
                defaults={
                    "email": f"{p_uname}@{cfg['slug']}.internal",
                    "first_name": p_fn,
                    "last_name": p_ln,
                    "role": User.Role.TEACHER, # Staff account without admin/finance privileges
                    "school": school,
                    "is_active": True,
                }
            )
            p_user.role = User.Role.TEACHER
            p_user.school = school
            p_user.set_password("support123")
            p_user.initial_password = "support123"
            p_user.save()

            StaffProfile.objects.update_or_create(
                user=p_user,
                defaults={
                    "school": school,
                    "employee_id": f"{cfg['code']}-EMP-{12+p_idx:03d}",
                    "department": p_dept,
                    "designation": desigs[p_title],
                    "gender": p_gen,
                    "date_of_birth": date(1980 + p_idx, 5, 10),
                    "date_of_joining": date(2020, 2, 1),
                    "qualification": "SSC / Eighth Grade Pass",
                    "basic_salary": p_sal,
                    "emergency_contact": f"+880 1712-44{p_idx:02d}88",
                    "is_active": True,
                }
            )
            peons.append(p_user)

        self.stdout.write(f"  Staff configured: 1 Admin, {len(teachers)} Teachers, 1 Accountant, {len(peons)} Support Staff.")
        return admin_user, teachers, acc_user, peons

    def assign_class_subjects(self, classes_map, sections_map, subjects_map, teachers):
        # Clean existing class subject assignments
        for cl in classes_map.values():
            ClassSubject.objects.filter(class_level=cl).delete()

        # Subject assignment mapping by specialty
        teacher_subject_preference = {
            "109": teachers[0], # Math -> Jewel / Teacher 1
            "126": teachers[0], # Higher Math -> Jewel
            "107": teachers[1], # English 1 -> Farhana
            "108": teachers[1], # English 2 -> Farhana
            "108J": teachers[1],
            "101": teachers[2], # Bangla 1 -> Zahirul
            "102": teachers[2], # Bangla 2 -> Zahirul
            "102J": teachers[2],
            "136": teachers[3], # Physics -> Nasrin
            "127": teachers[3], # Science -> Nasrin
            "137": teachers[4], # Chemistry -> Kamrul
            "138": teachers[5], # Biology -> Tania
            "146": teachers[6], # Accounting -> Mahfuzur
            "152": teachers[6], # Finance -> Mahfuzur
            "143": teachers[6], # Business -> Mahfuzur
            "150": teachers[7], # BGS -> Salma
            "153": teachers[7], # History -> Salma
            "110": teachers[7], # Geography -> Salma
            "140": teachers[7], # Civics -> Salma
            "154": teachers[8], # ICT -> Shariful
            "134": teachers[8], # Agriculture -> Shariful
            "111": teachers[9], # Islam -> Nurul Huda
            "112": teachers[9], # Hindu -> Nurul Huda
        }

        count = 0
        for order, cl in classes_map.items():
            for sec_name, sec in sections_map[order].items():
                for subj in cl.offered_subjects.all():
                    t = teacher_subject_preference.get(subj.code, teachers[count % len(teachers)])
                    ClassSubject.objects.create(
                        class_level=cl,
                        section=sec,
                        subject=subj,
                        teacher=t
                    )
                    count += 1

        self.stdout.write(f"  Assigned {count} ClassSubject schedule slots to teachers.")

    def seed_students(self, school, session, classes_map, sections_map, cfg):
        # Clean existing students for this school to avoid duplicates/stray enrollments
        existing_stds = Student.objects.filter(school=school)
        for s in existing_stds:
            if s.user:
                s.user.delete()
        existing_stds.delete()

        # 50 Bangladeshi student names (25 Male, 25 Female)
        first_names_m = [
            "Abrar", "Tanvir", "Sakib", "Naimur", "Rafiqul", "Arifur", "Mahbub", "Shahadat", "Mehedi", "Imran",
            "Jahid", "Sazzad", "Farhan", "Ashik", "Rakib", "Salman", "Fahim", "Sohel", "Tahsin", "Mustafiz",
            "Shamim", "Rayhan", "Tariqul", "Asif", "Zubair"
        ]
        first_names_f = [
            "Sadia", "Fatema", "Nusrat", "Jannatul", "Sumaiya", "Farhana", "Afrin", "Sabina", "Tasnim", "Samia",
            "Sanjida", "Lamia", "Sharmin", "Tanzila", "Bristi", "Nadia", "Ritu", "Meherun", "Jesmin", "Afroza",
            "Rumana", "Shaila", "Khadija", "Tania", "Roxana"
        ]
        last_names = [
            "Rahman", "Islam", "Ahmed", "Hasan", "Chowdhury", "Hossain", "Khan", "Ali", "Mahmud", "Alam",
            "Haque", "Sikder", "Mollah", "Sarkar", "Bhuiyan", "Akter", "Khatun", "Begum", "Jahan", "Sultana",
            "Paul", "Das", "Biswas", "Roy", "Dhar"
        ]
        blood_groups = ["A+", "A-", "B+", "B-", "O+", "O-", "AB+"]

        students_by_class = {}
        all_students = []
        global_idx = 1

        for order in [6, 7, 8, 9, 10]:
            cl = classes_map[order]
            students_by_class[order] = []

            for sec_letter in ["A", "B"]:
                sec = sections_map[order][sec_letter]

                for roll in range(1, 6):
                    adm_num = f"{cfg['code']}-2026-{global_idx:03d}"
                    is_female = (global_idx % 2 == 0)
                    fn = first_names_f[(global_idx // 2) % len(first_names_f)] if is_female else first_names_m[(global_idx // 2) % len(first_names_m)]
                    ln = last_names[(global_idx * 3) % len(last_names)]
                    gen = "F" if is_female else "M"
                    religion = "Hinduism" if (global_idx % 9 == 0) else "Islam"

                    # Privilege assignment
                    if global_idx % 15 == 1:
                        priv = "SCHOLARSHIP"
                    elif global_idx % 15 == 4:
                        priv = "HALF_TUITION"
                    elif global_idx % 25 == 7:
                        priv = "SPECIAL_WAIVER"
                    else:
                        priv = "REGULAR"

                    # Group for Class 9 and 10
                    st_group = None
                    if order in [9, 10]:
                        if sec_letter == "A":
                            st_group = "Science" if roll <= 3 else "Business Studies"
                        else:
                            st_group = "Humanities" if roll <= 3 else "Science"

                    # Create Student record
                    st = Student.objects.create(
                        school=school,
                        admission_number=adm_num,
                        first_name=fn,
                        last_name=ln,
                        gender=gen,
                        date_of_birth=date(2014 - (order - 6), (global_idx % 12) + 1, (global_idx % 28) + 1),
                        blood_group=blood_groups[global_idx % len(blood_groups)],
                        religion=religion,
                        privilege=priv,
                        date_of_admission=date(2026, 1, 5),
                        parent_name=f"Md. {ln} Ullah" if gen == "M" else f"Begum {ln}",
                        parent_phone=f"+880 1711-{global_idx:03d}{order:02d}0",
                        parent_email=f"parent_{adm_num.lower().replace('-', '_')}@gmail.com",
                        parent_relation="Father" if not is_female else "Mother",
                        address=f"Village & Post: {school.name.split()[0]}, District: Dhaka",
                        is_active=True,
                    )

                    # Create linked Student User Account
                    u_name = f"{cfg['prefix']}_std_{global_idx:03d}"
                    u = User.objects.create_user(
                        username=u_name,
                        email=f"{u_name}@{cfg['slug']}.internal",
                        first_name=fn,
                        last_name=ln,
                        role=User.Role.STUDENT,
                        school=school,
                        is_active=True,
                    )
                    u.set_password("student123")
                    u.initial_password = "student123"
                    u.must_change_password = False
                    u.save()

                    st.user = u
                    st.save(update_fields=['user'])

                    # Create Enrollment
                    StudentEnrollment.objects.create(
                        student=st,
                        session=session,
                        class_level=cl,
                        section=sec,
                        roll_number=roll,
                        group=st_group,
                    )

                    students_by_class[order].append(st)
                    all_students.append(st)
                    global_idx += 1

        self.stdout.write(f"  Enrolled {len(all_students)} students (10 per class across Class 6-10).")
        return students_by_class

    def seed_finance(self, school, session, classes_map, students_by_class, accountant, admin_user):
        # 1. Clean existing invoices, payments, incomes, expenses for this school
        FeePayment.objects.filter(school=school).delete()
        FeeInvoice.objects.filter(school=school).delete()
        Income.objects.filter(school=school).delete()
        Expense.objects.filter(school=school).delete()

        # 2. Fee Categories
        fc_tuition, _ = FeeCategory.objects.get_or_create(
            school=school,
            name="Monthly Tuition Fee",
            defaults={"frequency": "MONTHLY", "is_tuition": True, "description": "Monthly instructional & academic fee"}
        )
        fc_session, _ = FeeCategory.objects.get_or_create(
            school=school,
            name="Annual Admission & Session Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Annual institutional development fee"}
        )
        fc_exam, _ = FeeCategory.objects.get_or_create(
            school=school,
            name="Examination Fee",
            defaults={"frequency": "PER_TERM", "is_tuition": False, "description": "Term assessment & exam question printing"}
        )
        fc_ict, _ = FeeCategory.objects.get_or_create(
            school=school,
            name="ICT & Computer Lab Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Computer laboratory maintenance"}
        )
        fc_sports, _ = FeeCategory.objects.get_or_create(
            school=school,
            name="Sports & Cultural Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Annual athletics & cultural events"}
        )

        # 3. Fee Structures
        rates = {
            6: {"tuition": Decimal("1500.00"), "session": Decimal("3000.00"), "exam": Decimal("800.00")},
            7: {"tuition": Decimal("1600.00"), "session": Decimal("3200.00"), "exam": Decimal("800.00")},
            8: {"tuition": Decimal("1800.00"), "session": Decimal("3500.00"), "exam": Decimal("900.00")},
            9: {"tuition": Decimal("2200.00"), "session": Decimal("4000.00"), "exam": Decimal("1000.00")},
            10: {"tuition": Decimal("2500.00"), "session": Decimal("4500.00"), "exam": Decimal("1200.00")},
        }
        for order, cl in classes_map.items():
            r = rates[order]
            FeeStructure.objects.update_or_create(session=session, class_level=cl, category=fc_tuition, defaults={"amount": r["tuition"]})
            FeeStructure.objects.update_or_create(session=session, class_level=cl, category=fc_session, defaults={"amount": r["session"]})
            FeeStructure.objects.update_or_create(session=session, class_level=cl, category=fc_exam, defaults={"amount": r["exam"]})
            FeeStructure.objects.update_or_create(session=session, class_level=cl, category=fc_ict, defaults={"amount": Decimal("500.00")})
            FeeStructure.objects.update_or_create(session=session, class_level=cl, category=fc_sports, defaults={"amount": Decimal("400.00")})

        collector = accountant or admin_user

        # 4. 6 Invoices & 6 Payments
        invoice_specs = [
            (6, 0, "January 2026 Tuition Fee", Decimal("1500.00"), Decimal("1500.00"), "CASH", "TRX-CSH-001", date(2026, 1, 10)),
            (7, 1, "January 2026 Tuition Fee", Decimal("1600.00"), Decimal("1600.00"), "MOBILE", "BKASH9928172", date(2026, 1, 12)),
            (8, 0, "Annual Admission & Session Fee", Decimal("3500.00"), Decimal("3500.00"), "BANK", "SB-TXN-48201", date(2026, 1, 15)),
            (9, 2, "January 2026 Tuition & Lab Fee", Decimal("2200.00"), Decimal("2200.00"), "CASH", "TRX-CSH-002", date(2026, 1, 18)),
            (10, 0, "First Term Examination Fee", Decimal("1200.00"), Decimal("1200.00"), "MOBILE", "NAGAD7726190", date(2026, 2, 5)),
            (6, 3, "February 2026 Tuition Fee", Decimal("1500.00"), Decimal("1000.00"), "CASH", "TRX-CSH-003", date(2026, 2, 10)), # Partial
        ]

        payment_count = 0
        for cl_order, st_idx, title, tot_amt, pay_amt, p_method, txn_id, p_date in invoice_specs:
            st = students_by_class[cl_order][st_idx]
            inv = FeeInvoice.objects.create(
                school=school,
                invoice_number=f"INV-{uuid.uuid4().hex[:8].upper()}",
                student=st,
                session=session,
                title=f"{title} - {st.full_name}",
                total_amount=tot_amt,
                due_date=p_date,
                status="UNPAID",
            )
            FeeInvoiceItem.objects.create(
                invoice=inv,
                category=fc_tuition if "Tuition" in title else (fc_session if "Session" in title else fc_exam),
                description=title,
                unit_price=tot_amt,
                quantity=Decimal("1.00"),
                discount_amount=Decimal("0.00"),
                total_amount=tot_amt,
            )
            FeePayment.objects.create(
                school=school,
                receipt_number=f"REC-{uuid.uuid4().hex[:8].upper()}",
                invoice=inv,
                amount_paid=pay_amt,
                payment_method=p_method,
                payment_date=p_date,
                transaction_id=txn_id,
                received_by=collector,
            )
            payment_count += 1

        # 5. 2 Incomes
        inc_cat1, _ = IncomeCategory.objects.get_or_create(school=school, name="Donations & Grants")
        inc_cat2, _ = IncomeCategory.objects.get_or_create(school=school, name="Events & Sponsorships")

        Income.objects.create(
            school=school,
            title="Institutional Development Grant / Community Donation",
            category=inc_cat1,
            amount=Decimal("25000.00"),
            date=date(2026, 2, 15),
            receipt_reference="GRANT-2026-001",
            description="Contribution received for ICT lab infrastructure upgrade.",
        )
        Income.objects.create(
            school=school,
            title="Annual Sports & Cultural Festival Sponsorship",
            category=inc_cat2,
            amount=Decimal("12000.00"),
            date=date(2026, 3, 1),
            receipt_reference="SPON-2026-002",
            description="Corporate sponsorship for inter-class athletics tournament.",
        )

        # 6. 2 Expenses
        exp_cat1, _ = ExpenseCategory.objects.get_or_create(school=school, name="Utilities & Electricity")
        exp_cat2, _ = ExpenseCategory.objects.get_or_create(school=school, name="Exam Printing & Supplies")

        Expense.objects.create(
            school=school,
            title="Campus Electricity & Power Bill (Jan-Feb 2026)",
            category=exp_cat1,
            amount=Decimal("7800.00"),
            date=date(2026, 2, 28),
            paid_to="DESCO",
            description="Main campus academic building electricity supply billing.",
        )
        Expense.objects.create(
            school=school,
            title="Term Assessment Answer Scripts & Printing",
            category=exp_cat2,
            amount=Decimal("4500.00"),
            date=date(2026, 3, 10),
            paid_to="Classic Printing Press",
            description="Printing 1,500 security-sealed answer scripts & question papers.",
        )

        total_txns = payment_count + 2 + 2 # 6 fee payments + 2 incomes + 2 expenses = 10
        self.stdout.write(f"  Finance configured: 6 Invoices & Payments + 2 Incomes + 2 Expenses = {total_txns} Transactions.")

    def seed_examinations(self, school, session, term1, term2, classes_map, subjects_map, students_by_class):
        # 1. Clean existing exams for this school
        Exam.objects.filter(school=school).delete()

        # 2. 2 Exams
        exam_half = Exam.objects.create(
            school=school,
            name="Half Yearly Examination 2026",
            session=session,
            term=term1,
            start_date=date(2026, 6, 15),
            end_date=date(2026, 6, 30),
            is_published=True,
        )

        exam_final = Exam.objects.create(
            school=school,
            name="Final Examination 2026",
            session=session,
            term=term2,
            start_date=date(2026, 11, 15),
            end_date=date(2026, 11, 30),
            is_published=True,
        )

        # 3. Create ExamSubjects for each exam and class
        for target_exam, e_date in [(exam_half, date(2026, 6, 20)), (exam_final, date(2026, 11, 20))]:
            total_marks_created = 0
            for order, cl in classes_map.items():
                for subj in cl.offered_subjects.all():
                    es, _ = ExamSubject.objects.get_or_create(
                        exam=target_exam,
                        class_level=cl,
                        subject=subj,
                        defaults={
                            "exam_date": e_date,
                            "has_cq": subj.has_cq,
                            "cq_full_marks": subj.cq_full_marks,
                            "cq_pass_marks": subj.cq_pass_marks,
                            "has_mcq": subj.has_mcq,
                            "mcq_full_marks": subj.mcq_full_marks,
                            "mcq_pass_marks": subj.mcq_pass_marks,
                            "has_practical": subj.has_practical,
                            "practical_full_marks": subj.practical_full_marks,
                            "practical_pass_marks": subj.practical_pass_marks,
                            "full_marks": subj.full_marks,
                            "pass_marks": subj.pass_marks,
                        }
                    )

                    # Enter marks for students taking this subject
                    for st in students_by_class[order]:
                        enrollment = StudentEnrollment.objects.filter(student=st, session=session).first()
                        st_group = enrollment.group if enrollment else None

                        # Check group relevance for senior classes
                        if order in [9, 10] and subj.group and subj.group not in ["General", "Islam only", "Hindu only"]:
                            if st_group and subj.group != st_group:
                                continue # Student not taking this group subject

                        # Check religion relevance
                        if subj.code == "111" and st.religion != "Islam":
                            continue
                        if subj.code == "112" and st.religion != "Hinduism":
                            continue

                        # Score factor based on roll number
                        roll = enrollment.roll_number if enrollment else 1
                        if roll == 1:
                            cq_pct, mcq_pct, prac_pct = 0.90, 0.94, 0.95
                        elif roll == 2:
                            cq_pct, mcq_pct, prac_pct = 0.82, 0.86, 0.90
                        elif roll == 3:
                            cq_pct, mcq_pct, prac_pct = 0.72, 0.76, 0.80
                        elif roll == 4:
                            cq_pct, mcq_pct, prac_pct = 0.58, 0.62, 0.70
                        else:
                            # Roll 5: test lower marks; fail in Higher Math or Physics to test F grade
                            if subj.code in ["126", "136"]:
                                cq_pct, mcq_pct, prac_pct = 0.15, 0.20, 0.25
                            else:
                                cq_pct, mcq_pct, prac_pct = 0.45, 0.50, 0.55

                        # Apply natural, independent variation for companion papers so 2nd papers are not exact 50% fractions
                        if subj.code in ["102", "102J"]:
                            cq_pct = max(0.20, cq_pct - 0.05)
                            mcq_pct = min(0.98, mcq_pct + 0.02)
                        elif subj.code in ["108", "108J"]:
                            cq_pct = max(0.20, cq_pct - 0.03)

                        # Calculate component marks as clean whole numbers
                        cq_m = min(es.cq_full_marks, Decimal(str(math.ceil(float(es.cq_full_marks) * cq_pct)))) if es.has_cq else Decimal('0.00')
                        mcq_m = min(es.mcq_full_marks, Decimal(str(math.ceil(float(es.mcq_full_marks) * mcq_pct)))) if es.has_mcq else Decimal('0.00')
                        prac_m = min(es.practical_full_marks, Decimal(str(math.ceil(float(es.practical_full_marks) * prac_pct)))) if es.has_practical else Decimal('0.00')

                        StudentMark.objects.create(
                            exam_subject=es,
                            student=st,
                            cq_marks=cq_m if es.has_cq else None,
                            mcq_marks=mcq_m if es.has_mcq else None,
                            practical_marks=prac_m if es.has_practical else None,
                            is_absent=False,
                            remarks="Good performance" if roll <= 2 else "Satisfactory",
                        )
                        total_marks_created += 1

            self.stdout.write(f"  {target_exam.name}: populated {total_marks_created} student mark entries.")
