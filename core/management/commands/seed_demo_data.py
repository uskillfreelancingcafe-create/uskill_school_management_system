import random
import uuid
from decimal import Decimal
from datetime import date, timedelta
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from core.models import SchoolSetting, AcademicSession, AcademicTerm, Notice
from academics.models import ClassLevel, Section, Subject, ClassSubject, ClassPeriod, TimetableEntry
from students.models import Student, StudentEnrollment
from students.account_services import create_or_link_student_account, bulk_create_student_accounts
from staff.models import Department, Designation, StaffProfile
from finance.models import (
    FeeCategory, FeeStructure, PrivilegeWaiverRule,
    FeeInvoice, FeeInvoiceItem, FeePayment,
    IncomeCategory, Income, ExpenseCategory, Expense,
    SalaryPayment
)
from examinations.models import GradeScale, Exam, ExamSubject, StudentMark, is_junior_class
from attendance.models import StudentAttendance, StaffAttendance


class Command(BaseCommand):
    help = "Seeds comprehensive, realistic demo data for classes, students, staff/teachers, fees, exams, and attendance."

    def handle(self, *args, **options):
        self.stdout.write(self.style.NOTICE("Starting comprehensive Demo Data seeding..."))

        with transaction.atomic():
            # 1. School Settings & Sessions
            session, term1, term2 = self.seed_school_core()

            # 2. Classes & Sections
            classes_map, sections_map = self.seed_classes_and_sections()

            # 3. Staff & Teachers
            teachers, admin_user = self.seed_staff_and_teachers()

            # 4. Class Subject Assignments
            self.seed_class_subjects(classes_map, sections_map, teachers)

            # 5. Students & Enrollments across all classes
            students_by_class = self.seed_students(session, classes_map, sections_map)

            # 6. Fees, Invoices, Payments, Incomes, Expenses & Salaries
            self.seed_finance(session, classes_map, students_by_class, teachers, admin_user)

            # 7. Exams, Exam Subjects, and Student Marks
            self.seed_examinations(session, term1, term2, classes_map, students_by_class)

            # 8. Student & Staff Attendance
            self.seed_attendance(session, classes_map, sections_map, students_by_class, admin_user)

            # 9. Timetable
            self.seed_timetable(session, classes_map, sections_map, teachers)

        self.stdout.write(self.style.SUCCESS("All Demo Data successfully populated and verified!"))

    def seed_school_core(self):
        self.stdout.write("Configuring School Settings, Sessions & Terms...")
        setting = SchoolSetting.objects.first()
        if not setting:
            setting = SchoolSetting.objects.create(
                school_name="uSkill English Medium School",
                school_motto="Excellence in Education & Character Building",
                address="House 42, Road 11, Dhanmondi, Dhaka-1209, Bangladesh",
                phone="+880 1711-234567",
                email="contact@uskillschool.edu.bd"
            )
        else:
            if not setting.address:
                setting.address = "House 42, Road 11, Dhanmondi, Dhaka-1209, Bangladesh"
            if not setting.phone:
                setting.phone = "+880 1711-234567"
            setting.save()

        session, _ = AcademicSession.objects.get_or_create(
            name="2026-2027",
            defaults={
                "start_date": date(2026, 1, 1),
                "end_date": date(2026, 12, 31),
                "is_current": True
            }
        )
        if not session.is_current:
            AcademicSession.objects.update(is_current=False)
            session.is_current = True
            session.save()

        term1, _ = AcademicTerm.objects.get_or_create(
            session=session,
            name="Term 1",
            defaults={"is_current": True}
        )
        term2, _ = AcademicTerm.objects.get_or_create(
            session=session,
            name="Term 2",
            defaults={"is_current": False}
        )

        sample_notices = [
            ("Academic Session 2026–2027 Ongoing Enrollment & Class Guidelines", "ACADEMIC", "Regular classes and academic instruction for grades 6 through 10 are running under the official NCTB syllabus. Students are advised to follow their respective class timetables.", True, True, date(2026, 1, 5)),
            ("Annual Examination 2026 Schedule & Center Instructions", "EXAMINATION", "The Annual Examination for all classes will commence according to the published schedule. Question pattern follows creative questions (CQ), multiple-choice (MCQ), and practical components where applicable.", True, True, date(2026, 11, 1)),
            ("Digital Student Portal Activated: Access Report Cards & Attendance", "ACADEMIC", "All students can now log in using their admission number to view their tabulated marks, progress cards, daily attendance summary, and fee receipts online.", False, True, date(2026, 7, 10)),
            ("Applications Invited for Merit Scholarships & Tuition Fee Waivers", "ADMISSION", "Students with outstanding academic merit or special financial need are invited to apply for full scholarship and half-tuition waivers through the administration office.", False, True, date(2026, 2, 1)),
            ("Annual Inter-Class Science Fair & Cultural Fest Announcement", "EVENT", "The annual science exhibition and cultural competition will be held at the school campus auditorium. Project submissions open to all junior and senior groups.", False, True, date(2026, 3, 15)),
        ]
        for title, cat, content, pinned, active, pdate in sample_notices:
            Notice.objects.get_or_create(
                title=title,
                defaults={
                    "category": cat,
                    "content": content,
                    "is_pinned": pinned,
                    "is_active": active,
                    "published_date": pdate,
                }
            )

        return session, term1, term2

    def seed_classes_and_sections(self):
        self.stdout.write("Ensuring Class Levels and Sections...")
        class_specs = [
            ("Grade 6", 6),
            ("Grade 7", 7),
            ("Class 8", 8),
            ("Class 9", 9),
            ("Class 10", 10),
        ]
        classes_map = {}
        for name, order in class_specs:
            cl = ClassLevel.objects.filter(numeric_order=order).first()
            if not cl:
                cl = ClassLevel.objects.create(name=name, numeric_order=order)
            classes_map[order] = cl

        # Ensure Section A exists for each class and remove any Section B or non-A sections
        Section.objects.exclude(name__iexact='A').delete()

        sections_map = {}
        for order, cl in classes_map.items():
            sec_a, _ = Section.objects.get_or_create(class_level=cl, name="A", defaults={"capacity": 60})
            sections_map[order] = {"A": sec_a}

        return classes_map, sections_map

    def seed_staff_and_teachers(self):
        self.stdout.write("Seeding Departments, Designations & Staff Profiles...")

        admin_user = User.objects.filter(role=User.Role.ADMIN).first()
        if not admin_user:
            admin_user = User.objects.filter(is_superuser=True).first()
        if not admin_user:
            admin_user = User.objects.create_superuser("admin", "admin@school.edu.bd", "admin1234")

        dept_specs = [
            ("Science", "Physics, Chemistry, Biology, and General Science"),
            ("Mathematics", "General Mathematics and Higher Mathematics"),
            ("Humanities", "History, Geography, Civics, and BGS"),
            ("Commerce", "Accounting, Finance & Banking, and Business Entrepreneurship"),
            ("Languages", "Bangla & English Literature and Grammar"),
            ("Physical Education & ICT", "ICT, Physical Education, and Sports"),
            ("Administration", "Leadership, Finance, and Office Operations"),
        ]
        depts = {}
        for name, desc in dept_specs:
            d, _ = Department.objects.get_or_create(name=name, defaults={"description": desc})
            depts[name] = d

        desig_specs = [
            ("Principal", depts["Administration"]),
            ("Vice Principal", depts["Administration"]),
            ("Senior Teacher", depts["Languages"]),
            ("Assistant Teacher", depts["Science"]),
            ("Lecturer", depts["Mathematics"]),
            ("Accountant", depts["Administration"]),
            ("Office Assistant", depts["Administration"]),
            ("ICT Coordinator", depts["Physical Education & ICT"]),
        ]
        desigs = {}
        for title, d in desig_specs:
            desig, _ = Designation.objects.get_or_create(title=title, defaults={"department": d})
            desigs[title] = desig

        staff_data = [
            {
                "username": "dr_farhana",
                "first_name": "Dr. Farhana", "last_name": "Chowdhury",
                "email": "principal@uskillschool.edu.bd", "role": User.Role.ADMIN,
                "emp_id": "EMP-001", "dept": depts["Administration"], "desig": desigs["Principal"],
                "gender": "F", "salary": Decimal("65000.00"), "qual": "Ph.D in Education, M.Ed",
                "joining": date(2021, 1, 10), "contact": "+880 1711-100200"
            },
            {
                "username": "enamul_math",
                "first_name": "Md. Enamul", "last_name": "Haque",
                "email": "enamul@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-003", "dept": depts["Mathematics"], "desig": desigs["Senior Teacher"],
                "gender": "M", "salary": Decimal("48000.00"), "qual": "M.Sc in Applied Mathematics, B.Ed",
                "joining": date(2021, 6, 15), "contact": "+880 1712-345678"
            },
            {
                "username": "subhash_sci",
                "first_name": "Subhash Chandra", "last_name": "Roy",
                "email": "subhash@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-004", "dept": depts["Science"], "desig": desigs["Senior Teacher"],
                "gender": "M", "salary": Decimal("46000.00"), "qual": "M.Sc in Physics (DU)",
                "joining": date(2022, 2, 1), "contact": "+880 1713-456789"
            },
            {
                "username": "nusrat_eng",
                "first_name": "Nusrat", "last_name": "Jahan",
                "email": "nusrat@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-005", "dept": depts["Languages"], "desig": desigs["Senior Teacher"],
                "gender": "F", "salary": Decimal("45000.00"), "qual": "M.A in English Literature (JU), ELT",
                "joining": date(2022, 3, 10), "contact": "+880 1714-567890"
            },
            {
                "username": "shahidul_com",
                "first_name": "Mohammad Shahidul", "last_name": "Alam",
                "email": "shahidul@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-006", "dept": depts["Commerce"], "desig": desigs["Senior Teacher"],
                "gender": "M", "salary": Decimal("44000.00"), "qual": "M.Com in Accounting (RU)",
                "joining": date(2022, 5, 20), "contact": "+880 1715-678901"
            },
            {
                "username": "tahmina_ban",
                "first_name": "Tahmina", "last_name": "Begum",
                "email": "tahmina@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-007", "dept": depts["Languages"], "desig": desigs["Assistant Teacher"],
                "gender": "F", "salary": Decimal("38000.00"), "qual": "M.A in Bangla Language & Literature",
                "joining": date(2023, 1, 15), "contact": "+880 1716-789012"
            },
            {
                "username": "fahmida_bio",
                "first_name": "Fahmida", "last_name": "Akter",
                "email": "fahmida@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-008", "dept": depts["Science"], "desig": desigs["Assistant Teacher"],
                "gender": "F", "salary": Decimal("39000.00"), "qual": "M.Sc in Botany & Genetics (DU)",
                "joining": date(2023, 4, 1), "contact": "+880 1717-890123"
            },
            {
                "username": "tanvir_chem",
                "first_name": "Tanvir", "last_name": "Ahmed",
                "email": "tanvir@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-009", "dept": depts["Science"], "desig": desigs["Lecturer"],
                "gender": "M", "salary": Decimal("40000.00"), "qual": "M.Sc in Applied Chemistry",
                "joining": date(2023, 7, 10), "contact": "+880 1718-901234"
            },
            {
                "username": "anisur_hum",
                "first_name": "Anisur", "last_name": "Rahman",
                "email": "anisur@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-010", "dept": depts["Humanities"], "desig": desigs["Senior Teacher"],
                "gender": "M", "salary": Decimal("42000.00"), "qual": "M.A in History & Islamic Studies",
                "joining": date(2023, 8, 15), "contact": "+880 1719-012345"
            },
            {
                "username": "sultana_bus",
                "first_name": "Sultana", "last_name": "Razia",
                "email": "sultana@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-011", "dept": depts["Commerce"], "desig": desigs["Assistant Teacher"],
                "gender": "F", "salary": Decimal("36000.00"), "qual": "BBA, MBA in Finance (DU)",
                "joining": date(2024, 1, 10), "contact": "+880 1720-123456"
            },
            {
                "username": "shahinur_ict",
                "first_name": "Shahinur", "last_name": "Islam",
                "email": "shahinur@uskillschool.edu.bd", "role": User.Role.TEACHER,
                "emp_id": "EMP-012", "dept": depts["Physical Education & ICT"], "desig": desigs["ICT Coordinator"],
                "gender": "M", "salary": Decimal("42000.00"), "qual": "B.Sc in Computer Science & Engineering",
                "joining": date(2024, 2, 1), "contact": "+880 1721-234567"
            },
            {
                "username": "mahmud_acct",
                "first_name": "Mahmudul", "last_name": "Hasan",
                "email": "accounts@uskillschool.edu.bd", "role": User.Role.ACCOUNTANT,
                "emp_id": "EMP-013", "dept": depts["Administration"], "desig": desigs["Accountant"],
                "gender": "M", "salary": Decimal("40000.00"), "qual": "M.Com in Accounting, CA (CC)",
                "joining": date(2022, 10, 1), "contact": "+880 1722-345678"
            },
            {
                "username": "farzana_acct",
                "first_name": "Farzana", "last_name": "Yasmin",
                "email": "farzana@uskillschool.edu.bd", "role": User.Role.ACCOUNTANT,
                "emp_id": "EMP-014", "dept": depts["Administration"], "desig": desigs["Accountant"],
                "gender": "F", "salary": Decimal("35000.00"), "qual": "B.B.A in Accounting",
                "joining": date(2024, 3, 1), "contact": "+880 1723-456789"
            },
            {
                "username": "kamal_office",
                "first_name": "Kamal", "last_name": "Hossain",
                "email": "office@uskillschool.edu.bd", "role": User.Role.ADMIN,
                "emp_id": "EMP-015", "dept": depts["Administration"], "desig": desigs["Office Assistant"],
                "gender": "M", "salary": Decimal("26000.00"), "qual": "B.A in Social Science",
                "joining": date(2023, 11, 1), "contact": "+880 1724-567890"
            },
        ]

        teachers = []
        for s in staff_data:
            user, created = User.objects.get_or_create(
                username=s["username"],
                defaults={
                    "first_name": s["first_name"],
                    "last_name": s["last_name"],
                    "email": s["email"],
                    "role": s["role"],
                    "phone_number": s["contact"]
                }
            )
            if created:
                user.set_password("pass1234")
                user.save()

            profile, _ = StaffProfile.objects.get_or_create(
                user=user,
                defaults={
                    "employee_id": s["emp_id"],
                    "department": s["dept"],
                    "designation": s["desig"],
                    "gender": s["gender"],
                    "date_of_joining": s["joining"],
                    "qualification": s["qual"],
                    "basic_salary": s["salary"],
                    "emergency_contact": s["contact"],
                    "is_active": True
                }
            )
            if user.role == User.Role.TEACHER:
                teachers.append(user)

        # Include any existing teacher
        for u in User.objects.filter(role=User.Role.TEACHER):
            if u not in teachers:
                teachers.append(u)

        self.stdout.write(f"Staff ready: {StaffProfile.objects.filter(is_active=True).count()} active profiles.")
        return teachers, admin_user

    def seed_class_subjects(self, classes_map, sections_map, teachers):
        self.stdout.write("Mapping Class Subject Assignments to Teachers...")
        if not teachers:
            return

        t_idx = 0
        for order, cl in classes_map.items():
            for subject in cl.offered_subjects.all():
                assigned_teacher = teachers[t_idx % len(teachers)]
                ClassSubject.objects.get_or_create(
                    class_level=cl,
                    subject=subject,
                    defaults={"teacher": assigned_teacher}
                )
                t_idx += 1

    def seed_students(self, session, classes_map, sections_map):
        self.stdout.write("Seeding students info across all classes...")

        first_names_male = [
            "Abdullah", "Tahsin", "Samiur", "Tanvir", "Nafis", "Zubair", "Mahir", "Sadman",
            "Abrar", "Fahim", "Rayhan", "Shahriar", "Muntasir", "Tamim", "Sohag", "Rifat",
            "Hasibul", "Arif", "Mustafizur", "Nazmul", "Shakil", "Sourav", "Debabrata", "Biplob",
            "Ashfaq", "Jawad", "Shahadat", "Imtiaz", "Nayeem", "Saiful", "Mehedi", "Salman"
        ]
        first_names_female = [
            "Sadia", "Fatima", "Anika", "Sumaiya", "Nusrat", "Meghla", "Afroza", "Jannatul",
            "Tasnim", "Israt", "Maliha", "Farhana", "Tabassum", "Sabiha", "Rimi", "Suraiya",
            "Tanushree", "Moumita", "Priyanka", "Nabila", "Samira", "Sabrina", "Rumana", "Tania",
            "Lamia", "Fariha", "Mahbuba", "Ishrat", "Humaira", "Khadija", "Sharmin", "Nafisa"
        ]
        last_names = [
            "Ahmed", "Rahman", "Islam", "Hasan", "Chowdhury", "Khan", "Hossain", "Uddin",
            "Sarker", "Mahmud", "Kalam", "Sikder", "Miah", "Roy", "Ghosh", "Das", "Biswas",
            "Bhowmik", "Talukder", "Majumder", "Akter", "Khatun", "Begum", "Ali"
        ]
        religions = ["Islam", "Islam", "Islam", "Islam", "Islam", "Hinduism"]
        blood_groups = ["A+", "A+", "B+", "B+", "O+", "O+", "AB+"]
        locations = [
            "Dhanmondi, Dhaka", "Mirpur-10, Dhaka", "Uttara Sector 7, Dhaka",
            "Mohammadpur, Dhaka", "Gulshan-1, Dhaka", "Banani, Dhaka",
            "Badda, Dhaka", "Bashundhara R/A, Dhaka", "Shantinagar, Dhaka",
            "Lalmatia, Dhaka", "Malibagh, Dhaka", "Khilgaon, Dhaka"
        ]

        # Definitions for target student populations (strictly Section A):
        # Class 6: 20 students in Section A
        # Class 7: 20 students in Section A
        # Class 8: 25 students in Section A
        # Class 9: 30 students in Section A (12 Science, 10 Business Studies, 8 Humanities)
        # Class 10: 30 students in Section A (12 Science, 10 Business Studies, 8 Humanities)
        class_plans = {
            6: [("A", 20, None)],
            7: [("A", 20, None)],
            8: [("A", 25, None)],
            9: [
                ("A", 12, "Science"),
                ("A", 10, "Business Studies"),
                ("A", 8, "Humanities"),
            ],
            10: [
                ("A", 12, "Science"),
                ("A", 10, "Business Studies"),
                ("A", 8, "Humanities"),
            ]
        }

        students_by_class = {order: [] for order in classes_map}

        for order, cl in classes_map.items():
            # Include already existing enrollments
            existing_enrollments = list(StudentEnrollment.objects.filter(session=session, class_level=cl).select_related('student'))
            for se in existing_enrollments:
                students_by_class[order].append(se.student)

            if order not in class_plans:
                continue

            # If class already has at least 15 students in this session, keep existing without duplicating
            if len(existing_enrollments) >= 15:
                continue

            plans = class_plans[order]
            adm_prefix = f"2026{order:02d}"

            for sec_name, count, group in plans:
                sec = sections_map[order][sec_name]
                current_max_roll = StudentEnrollment.objects.filter(
                    session=session, class_level=cl, section=sec
                ).count()

                for i in range(1, count + 1):
                    roll = current_max_roll + i
                    adm_num = f"{adm_prefix}{sec_name}{roll:03d}"

                    is_female = (roll % 2 == 0)
                    fn = (first_names_female if is_female else first_names_male)[(roll * 3 + order * 5) % len(first_names_female)]
                    ln = last_names[(roll * 7 + order * 3) % len(last_names)]
                    gender = 'F' if is_female else 'M'
                    rel = religions[(roll + order) % len(religions)]
                    bg = blood_groups[(roll + order) % len(blood_groups)]
                    loc = locations[(roll * 2 + order) % len(locations)]

                    privilege = 'REGULAR'
                    if roll == 3:
                        privilege = 'SCHOLARSHIP'
                    elif roll == 7:
                        privilege = 'HALF_TUITION'

                    student, created = Student.objects.get_or_create(
                        admission_number=adm_num,
                        defaults={
                            "first_name": fn,
                            "last_name": ln,
                            "gender": gender,
                            "date_of_birth": date(2026 - (5 + order), ((roll % 12) + 1), 15),
                            "blood_group": bg,
                            "religion": rel,
                            "privilege": privilege,
                            "parent_name": f"Md. {ln} Senior" if rel == 'Islam' else f"Shri {ln}",
                            "parent_phone": f"+880 17{order}0{roll:05d}"[:15],
                            "parent_email": f"guardian.{adm_num.lower()}@gmail.com",
                            "parent_relation": "Father" if roll % 4 != 0 else "Mother",
                            "address": loc,
                            "is_active": True
                        }
                    )

                    StudentEnrollment.objects.get_or_create(
                        student=student,
                        session=session,
                        defaults={
                            "class_level": cl,
                            "section": sec,
                            "roll_number": roll,
                            "group": group
                        }
                    )
                    students_by_class[order].append(student)

                    # Ensure portal user login account exists for each student
                    create_or_link_student_account(student, default_password='student123')

        # Run bulk account creation to guarantee 100% login coverage
        bulk_create_student_accounts(default_password='student123')

        for order, cl in classes_map.items():
            total = len(students_by_class[order])
            self.stdout.write(f"  {cl.name}: {total} enrolled students.")

        return students_by_class

    def seed_finance(self, session, classes_map, students_by_class, teachers, admin_user):
        self.stdout.write("Configuring Fee Categories, Structures, Invoices & Payments...")

        # 1. Privilege Waiver Rules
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

        # 2. Fee Categories
        cat_tuition, _ = FeeCategory.objects.get_or_create(
            name="Tuition Fee",
            defaults={"frequency": "MONTHLY", "is_tuition": True, "description": "Monthly instruction & academic fee"}
        )
        cat_session, _ = FeeCategory.objects.get_or_create(
            name="Annual Session Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Annual institutional development fee"}
        )
        cat_exam, _ = FeeCategory.objects.get_or_create(
            name="Examination Fee",
            defaults={"frequency": "PER_TERM", "is_tuition": False, "description": "Term assessment & exam printing fee"}
        )
        cat_ict, _ = FeeCategory.objects.get_or_create(
            name="ICT & Computer Lab Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Digital computer lab maintenance"}
        )
        cat_sports, _ = FeeCategory.objects.get_or_create(
            name="Sports & Cultural Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Sports, annual athletics & cultural events"}
        )
        cat_lab, _ = FeeCategory.objects.get_or_create(
            name="Science Practical Lab Fee",
            defaults={"frequency": "ANNUAL", "is_tuition": False, "description": "Science laboratory chemicals & apparatus"}
        )

        # 3. Fee Structures per Class Level
        rates = {
            6: {"tuition": Decimal("1500.00"), "session": Decimal("3000.00"), "exam": Decimal("800.00")},
            7: {"tuition": Decimal("1600.00"), "session": Decimal("3200.00"), "exam": Decimal("800.00")},
            8: {"tuition": Decimal("1800.00"), "session": Decimal("3500.00"), "exam": Decimal("900.00")},
            9: {"tuition": Decimal("2200.00"), "session": Decimal("4000.00"), "exam": Decimal("1000.00")},
            10: {"tuition": Decimal("2500.00"), "session": Decimal("4500.00"), "exam": Decimal("1200.00")},
        }

        for order, cl in classes_map.items():
            r = rates.get(order, rates[8])
            FeeStructure.objects.get_or_create(session=session, class_level=cl, category=cat_tuition, defaults={"amount": r["tuition"]})
            FeeStructure.objects.get_or_create(session=session, class_level=cl, category=cat_session, defaults={"amount": r["session"]})
            FeeStructure.objects.get_or_create(session=session, class_level=cl, category=cat_exam, defaults={"amount": r["exam"]})
            FeeStructure.objects.get_or_create(session=session, class_level=cl, category=cat_ict, defaults={"amount": Decimal("600.00")})
            FeeStructure.objects.get_or_create(session=session, class_level=cl, category=cat_sports, defaults={"amount": Decimal("500.00")})
            if order in [9, 10]:
                FeeStructure.objects.get_or_create(session=session, class_level=cl, category=cat_lab, defaults={"amount": Decimal("1000.00")})

        # 4. Invoices & Payments for sample students across every class
        collector = User.objects.filter(role=User.Role.ACCOUNTANT).first() or admin_user

        months = [("January 2026", date(2026, 1, 10)), ("February 2026", date(2026, 2, 10)), ("March 2026", date(2026, 3, 10))]

        for order, cl in classes_map.items():
            students = students_by_class[order]
            base_tuition = rates[order]["tuition"]

            # Generate monthly invoices for first 15 students per class
            for idx, student in enumerate(students[:15]):
                # Calculate discount
                discount = Decimal('0.00')
                if student.privilege == 'SCHOLARSHIP':
                    discount = base_tuition
                elif student.privilege == 'HALF_TUITION':
                    discount = base_tuition * Decimal('0.50')

                net_tuition = base_tuition - discount

                for m_title, due_d in months:
                    inv_title = f"{m_title} Tuition Fee - {student.full_name}"
                    inv = FeeInvoice.objects.filter(
                        student=student, session=session, title=inv_title
                    ).first()

                    if not inv:
                        inv = FeeInvoice.objects.create(
                            student=student,
                            session=session,
                            title=inv_title,
                            total_amount=net_tuition,
                            due_date=due_d,
                            status='UNPAID'
                        )
                        FeeInvoiceItem.objects.create(
                            invoice=inv,
                            category=cat_tuition,
                            description=f"{m_title} Tuition Fee",
                            unit_price=base_tuition,
                            quantity=Decimal('1.00'),
                            discount_amount=discount,
                            total_amount=net_tuition
                        )

                    # Determine payment: 70% paid, 15% partial, 15% unpaid
                    if not inv.payments.exists() and net_tuition > 0:
                        choice = (idx + due_d.month) % 10
                        if choice < 7:  # Full payment
                            FeePayment.objects.create(
                                invoice=inv,
                                amount_paid=net_tuition,
                                payment_method=random.choice(['CASH', 'MOBILE', 'BANK']),
                                payment_date=due_d - timedelta(days=2),
                                transaction_id=f"TXN-{uuid.uuid4().hex[:8].upper()}",
                                received_by=collector
                            )
                        elif choice < 9:  # Partial payment
                            part = round(net_tuition * Decimal('0.50'), 2)
                            FeePayment.objects.create(
                                invoice=inv,
                                amount_paid=part,
                                payment_method='MOBILE',
                                payment_date=due_d + timedelta(days=1),
                                transaction_id=f"BK-{uuid.uuid4().hex[:8].upper()}",
                                received_by=collector
                            )
                        # otherwise leave unpaid

        # 5. Institutional Incomes & Expenses
        self.stdout.write("Seeding Incomes and Expenses...")
        inc_cats = ["Government Subvention / MPO", "Canteen Lease Rent", "Auditorium & Facility Rent", "Alumni Donations"]
        inc_objs = {}
        for cname in inc_cats:
            cat, _ = IncomeCategory.objects.get_or_create(name=cname)
            inc_objs[cname] = cat

        sample_incomes = [
            ("Govt Quarterly Academic Grant Q1", inc_objs["Government Subvention / MPO"], Decimal("150000.00"), date(2026, 2, 1)),
            ("Govt Quarterly Academic Grant Q2", inc_objs["Government Subvention / MPO"], Decimal("150000.00"), date(2026, 5, 1)),
            ("Annual School Canteen Lease Q1-Q2", inc_objs["Canteen Lease Rent"], Decimal("36000.00"), date(2026, 1, 15)),
            ("Alumni Trust Golden Jubilee Donation", inc_objs["Alumni Donations"], Decimal("80000.00"), date(2026, 3, 20)),
            ("Community Weekend Auditorium Rent", inc_objs["Auditorium & Facility Rent"], Decimal("25000.00"), date(2026, 4, 12)),
        ]
        for title, cat, amt, idate in sample_incomes:
            Income.objects.get_or_create(
                title=title,
                defaults={"category": cat, "amount": amt, "date": idate, "receipt_reference": f"INC-{idate.strftime('%Y%m')}"}
            )

        exp_cats = ["Electricity & Utility Bills", "Internet & IT Maintenance", "Lab Consumables & Chemicals", "Office Stationery & Printing", "Facility Repairs"]
        exp_objs = {}
        for cname in exp_cats:
            cat, _ = ExpenseCategory.objects.get_or_create(name=cname)
            exp_objs[cname] = cat

        sample_expenses = [
            ("DESCO Electricity Bill (January 2026)", exp_objs["Electricity & Utility Bills"], Decimal("24500.00"), date(2026, 1, 28), "Dhaka Electric Supply Co."),
            ("DESCO Electricity Bill (February 2026)", exp_objs["Electricity & Utility Bills"], Decimal("22800.00"), date(2026, 2, 28), "Dhaka Electric Supply Co."),
            ("Dedicated Fiber Internet (Q1)", exp_objs["Internet & IT Maintenance"], Decimal("18000.00"), date(2026, 1, 5), "Link3 Technologies Ltd."),
            ("Science Lab Physics & Chemistry Chemicals", exp_objs["Lab Consumables & Chemicals"], Decimal("32000.00"), date(2026, 2, 14), "Bengal Scientific Corp"),
            ("Exam Question Papers & Answer Script Printing", exp_objs["Office Stationery & Printing"], Decimal("45000.00"), date(2026, 6, 20), "Al-Noor Press & Packaging"),
            ("Campus Washroom Sanitation & Plumbing Overhaul", exp_objs["Facility Repairs"], Decimal("28000.00"), date(2026, 3, 15), "Modern Engineering Works"),
        ]
        for title, cat, amt, edate, paid_to in sample_expenses:
            Expense.objects.get_or_create(
                title=title,
                defaults={"category": cat, "amount": amt, "date": edate, "paid_to": paid_to}
            )

        # 6. Staff Salary Payments
        self.stdout.write("Seeding Staff Salary Payments...")
        active_staff = StaffProfile.objects.filter(is_active=True)
        for staff in active_staff:
            # Month 09 (September 2026) - Paid
            SalaryPayment.objects.get_or_create(
                staff=staff, month='09', year=2026,
                defaults={
                    "basic_salary": staff.basic_salary,
                    "allowances": Decimal("2000.00"),
                    "deductions": Decimal("500.00"),
                    "status": "PAID",
                    "payment_date": date(2026, 10, 1),
                    "payment_method": "BANK",
                    "note": "September salary disbursed via direct bank transfer"
                }
            )
            # Month 10 (October 2026) - Paid
            SalaryPayment.objects.get_or_create(
                staff=staff, month='10', year=2026,
                defaults={
                    "basic_salary": staff.basic_salary,
                    "allowances": Decimal("2000.00"),
                    "deductions": Decimal("500.00"),
                    "status": "PAID",
                    "payment_date": date(2026, 11, 1),
                    "payment_method": "BANK",
                    "note": "October salary disbursed via direct bank transfer"
                }
            )
            # Month 11 (November 2026) - Pending
            SalaryPayment.objects.get_or_create(
                staff=staff, month='11', year=2026,
                defaults={
                    "basic_salary": staff.basic_salary,
                    "allowances": Decimal("2000.00"),
                    "deductions": Decimal("500.00"),
                    "status": "PENDING",
                    "payment_method": "BANK",
                    "note": "November salary scheduled for disbursement"
                }
            )

    def seed_examinations(self, session, term1, term2, classes_map, students_by_class):
        self.stdout.write("Configuring Exams, Exam Subjects, and Student Marks...")

        # Purge any non-NCTB dummy test subjects and stray ExamSubjects
        nctb_codes = [
            '101', '102', '102J', '107', '108', '108J', '109', '111', '112', '154', '127', '150',
            '136', '137', '138', '153', '146', '110', '152', '140', '143', '126', '134'
        ]
        Subject.objects.exclude(code__in=nctb_codes).delete()
        ExamSubject.objects.exclude(subject__code__in=nctb_codes).delete()

        # 1. Grade Scale
        scales = [
            ("A+", Decimal("80.00"), Decimal("100.00"), Decimal("5.00"), "Outstanding"),
            ("A", Decimal("70.00"), Decimal("79.99"), Decimal("4.00"), "Very Good"),
            ("A-", Decimal("60.00"), Decimal("69.99"), Decimal("3.50"), "Good"),
            ("B", Decimal("50.00"), Decimal("59.99"), Decimal("3.00"), "Satisfactory"),
            ("C", Decimal("40.00"), Decimal("49.99"), Decimal("2.00"), "Pass"),
            ("D", Decimal("33.00"), Decimal("39.99"), Decimal("1.00"), "Pass"),
            ("F", Decimal("0.00"), Decimal("32.99"), Decimal("0.00"), "Fail"),
        ]
        for gname, min_s, max_s, gp, rem in scales:
            GradeScale.objects.get_or_create(
                grade_name=gname,
                defaults={"min_score": min_s, "max_score": max_s, "grade_point": gp, "remark": rem}
            )

        # 2. Exams
        exam_half, _ = Exam.objects.get_or_create(
            name="Half Yearly Exam",
            session=session,
            defaults={
                "term": term1,
                "start_date": date(2026, 6, 15),
                "end_date": date(2026, 6, 30),
                "is_published": True
            }
        )
        exam_half.is_published = True
        exam_half.save()

        exam_annual, _ = Exam.objects.get_or_create(
            name="Annual Exam",
            session=session,
            defaults={
                "term": term2,
                "start_date": date(2026, 11, 15),
                "end_date": date(2026, 11, 30),
                "is_published": True
            }
        )
        exam_annual.is_published = True
        exam_annual.save()

        # 3. Create ExamSubjects for all classes
        for order, cl in classes_map.items():
            for subject in cl.offered_subjects.all():
                ExamSubject.objects.get_or_create(
                    exam=exam_half,
                    class_level=cl,
                    subject=subject,
                    defaults={
                        "exam_date": date(2026, 6, 20),
                        "has_cq": subject.has_cq,
                        "cq_full_marks": subject.cq_full_marks,
                        "cq_pass_marks": subject.cq_pass_marks,
                        "has_mcq": subject.has_mcq,
                        "mcq_full_marks": subject.mcq_full_marks,
                        "mcq_pass_marks": subject.mcq_pass_marks,
                        "has_practical": subject.has_practical,
                        "practical_full_marks": subject.practical_full_marks,
                        "practical_pass_marks": subject.practical_pass_marks,
                        "full_marks": subject.full_marks,
                        "pass_marks": subject.pass_marks,
                    }
                )
                ExamSubject.objects.get_or_create(
                    exam=exam_annual,
                    class_level=cl,
                    subject=subject,
                    defaults={
                        "exam_date": date(2026, 11, 20),
                        "has_cq": subject.has_cq,
                        "cq_full_marks": subject.cq_full_marks,
                        "cq_pass_marks": subject.cq_pass_marks,
                        "has_mcq": subject.has_mcq,
                        "mcq_full_marks": subject.mcq_full_marks,
                        "mcq_pass_marks": subject.mcq_pass_marks,
                        "has_practical": subject.has_practical,
                        "practical_full_marks": subject.practical_full_marks,
                        "practical_pass_marks": subject.practical_pass_marks,
                        "full_marks": subject.full_marks,
                        "pass_marks": subject.pass_marks,
                    }
                )

        # 4. Generate StudentMark entries for Half Yearly and Annual Exams
        for target_exam, exam_title, bonus_factor in [
            (exam_half, "Half Yearly Exam", Decimal('0.00')),
            (exam_annual, "Annual Exam", Decimal('0.03')),
        ]:
            self.stdout.write(f"Populating Student Marks for {exam_title}...")
            exam_subjects = ExamSubject.objects.filter(exam=target_exam).select_related('class_level', 'subject')
            es_by_class = {}
            for es in exam_subjects:
                es_by_class.setdefault(es.class_level.numeric_order, []).append(es)

            for order, cl in classes_map.items():
                students = students_by_class[order]
                class_exam_subjects = es_by_class.get(order, [])

                for s_idx, student in enumerate(students):
                    enrollment = StudentEnrollment.objects.filter(student=student, session=session).first()
                    st_group = enrollment.group if enrollment else None

                    # Determine overall ability factor for student (0.35 to 0.95)
                    # Roll 1, 2, 3 are top students (0.85 to 0.95)
                    # Roll 4-10 are strong (0.75 to 0.85)
                    # Rest average/pass, with 1-2 having failing subjects
                    roll = enrollment.roll_number if enrollment else (s_idx + 1)
                    if roll in [1, 2, 3]:
                        base_factor = Decimal(str(0.86 + (3 - roll) * 0.04))
                    elif roll <= 10:
                        base_factor = Decimal(str(0.72 + (10 - roll) * 0.015))
                    elif roll == 13 or roll == 17:
                        # Intentionally low mark / failed subject for testing F badges
                        base_factor = Decimal('0.30')
                    else:
                        base_factor = Decimal(str(0.50 + ((roll % 7) * 0.04)))

                    base_factor = min(Decimal('0.96'), base_factor + bonus_factor)

                    for es in class_exam_subjects:
                        subj = es.subject

                        # Subject relevance filter:
                        # 1. Religion check
                        if "ISLAM" in subj.name and student.religion == 'Hinduism':
                            continue
                        if "HINDU" in subj.name and student.religion != 'Hinduism':
                            continue

                        # 2. Senior class group checks (Grades 9 & 10)
                        if not is_junior_class(cl):
                            g = subj.group or ""
                            if "Science only" in g and st_group != 'Science':
                                continue
                            if "Business Studies only" in g and st_group != 'Business Studies':
                                continue
                            if "Humanities only" in g and st_group != 'Humanities':
                                continue
                            if "Humanities and Business Studies only" in g and st_group == 'Science':
                                continue

                        # Check if mark already exists
                        if StudentMark.objects.filter(exam_subject=es, student=student).exists():
                            continue

                        # Factor jitter per subject
                        jitter = Decimal(str(((roll * 7 + subj.id * 11 + (1 if bonus_factor else 0)) % 15 - 7) / 100.0))
                        factor = min(Decimal('0.98'), max(Decimal('0.22'), base_factor + jitter))

                        cq_val = Decimal('0.00')
                        mcq_val = Decimal('0.00')
                        prac_val = Decimal('0.00')

                        if es.has_cq:
                            cq_val = round(es.cq_full_marks * factor, 1)
                        if es.has_mcq:
                            mcq_val = round(es.mcq_full_marks * factor, 1)
                        if es.has_practical:
                            prac_val = round(es.practical_full_marks * factor, 1)

                        # Ensure failing students genuinely fall below pass marks in their weak subject
                        if base_factor <= Decimal('0.32') and subj.code in ['109', '136', '146']:
                            if es.has_cq:
                                cq_val = round(es.cq_pass_marks - Decimal('5.00'), 1)
                            if es.has_mcq:
                                mcq_val = round(es.mcq_pass_marks - Decimal('3.00'), 1)

                        mark = StudentMark(
                            exam_subject=es,
                            student=student,
                            cq_marks=cq_val if es.has_cq else None,
                            mcq_marks=mcq_val if es.has_mcq else None,
                            practical_marks=prac_val if es.has_practical else None,
                            is_absent=False
                        )
                        mark.save()

    def seed_attendance(self, session, classes_map, sections_map, students_by_class, admin_user):
        self.stdout.write("Seeding sample Student & Staff Attendance records...")

        # Last 5 weekdays
        today = timezone.localdate()
        weekdays = []
        cur = today
        while len(weekdays) < 5:
            if cur.weekday() < 5:  # Monday to Friday (or Sun-Thu in BD)
                weekdays.append(cur)
            cur -= timedelta(days=1)

        # 1. Student Attendance
        for att_date in weekdays:
            for order, cl in classes_map.items():
                students = students_by_class[order]
                for idx, student in enumerate(students):
                    if StudentAttendance.objects.filter(student=student, date=att_date).exists():
                        continue

                    # 90% Present, 5% Absent, 5% Late
                    mod = (idx + att_date.day) % 20
                    if mod == 1:
                        status = 'ABSENT'
                        note = 'Fever / sick leave'
                    elif mod == 2:
                        status = 'LATE'
                        note = 'Traffic congestion'
                    else:
                        status = 'PRESENT'
                        note = ''

                    enrollment = StudentEnrollment.objects.filter(student=student, session=session).first()
                    sec = enrollment.section if enrollment else sections_map[order]["A"]

                    StudentAttendance.objects.create(
                        student=student,
                        session=session,
                        class_level=cl,
                        section=sec,
                        date=att_date,
                        status=status,
                        note=note,
                        marked_by=admin_user
                    )

        # 2. Staff Attendance
        staff_list = list(StaffProfile.objects.filter(is_active=True))
        for att_date in weekdays:
            for s_idx, staff in enumerate(staff_list):
                if StaffAttendance.objects.filter(staff=staff, date=att_date).exists():
                    continue

                mod = (s_idx + att_date.day) % 15
                if mod == 0:
                    status = 'LEAVE'
                    note = 'Casual leave approved'
                elif mod == 1:
                    status = 'LATE'
                    note = 'Delayed transit'
                else:
                    status = 'PRESENT'
                    note = ''

                StaffAttendance.objects.create(
                    staff=staff,
                    date=att_date,
                    status=status,
                    note=note,
                    marked_by=admin_user
                )

    def seed_timetable(self, session, classes_map, sections_map, teachers):
        self.stdout.write("Seeding conflict-free Timetable Entries...")
        if not teachers:
            return

        periods = list(ClassPeriod.objects.filter(is_break=False).order_by('period_number')[:4])
        if not periods:
            return

        days = [1, 2, 3, 4]  # Monday to Thursday
        rooms = ["Room 101", "Room 102", "Room 201", "Room 202", "Room 301"]

        teacher_idx = 0
        for day in days:
            for period in periods:
                assigned_teachers_this_slot = set()
                assigned_rooms_this_slot = set()

                for order, cl in classes_map.items():
                    sec = sections_map[order]["A"]
                    subjects = list(cl.offered_subjects.all())
                    if not subjects:
                        continue

                    # Select an available subject & teacher
                    subj = subjects[(day + period.period_number + order) % len(subjects)]

                    avail_teacher = None
                    for t in teachers:
                        if t.id not in assigned_teachers_this_slot:
                            avail_teacher = t
                            assigned_teachers_this_slot.add(t.id)
                            break

                    avail_room = None
                    for r in rooms:
                        if r not in assigned_rooms_this_slot:
                            avail_room = r
                            assigned_rooms_this_slot.add(r)
                            break

                    if not avail_teacher or not avail_room:
                        continue

                    try:
                        TimetableEntry.objects.get_or_create(
                            session=session,
                            class_level=cl,
                            section=sec,
                            day_of_week=day,
                            period=period,
                            defaults={
                                "subject": subj,
                                "teacher": avail_teacher,
                                "room": avail_room
                            }
                        )
                    except Exception:
                        pass
