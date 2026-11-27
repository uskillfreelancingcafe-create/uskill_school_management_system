from datetime import date
from decimal import Decimal
from django.db import transaction
from django.utils import timezone
from .models import School, AcademicSession, AcademicTerm, Notice
from accounts.models import User
from academics.models import ClassLevel, Section, Subject
from examinations.models import GradeScale
from finance.models import FeeCategory


def provision_new_school(
    school_name,
    slug,
    admin_name,
    admin_username,
    admin_email,
    admin_password,
    phone=None,
    address=None,
    motto=None,
    domain=None,
    status=School.Status.APPROVED,
    is_active=True,
):
    """
    Provisions a completely isolated, fully-configured new School tenant.
    
    Automated initialization:
      1. Creates School tenant record
      2. Creates School Administrator account bound to this School
      3. Creates active Academic Session & First Term
      4. Creates standard NCTB Classes (Class 6 - 10) and Section A
      5. Configures core NCTB Subjects
      6. Configures standard GPA 5.0 Grading Scale
      7. Configures starter Fee Categories (Tuition, Admission, Exam Fee)
      8. Publishes a Welcome Notice to the school's notice board
      
    Returns:
      (school, admin_user)
    """
    clean_slug = str(slug or '').strip().lower()

    with transaction.atomic():
        # 1. School Tenant Record
        school = School.objects.create(
            name=school_name.strip(),
            slug=clean_slug,
            domain=domain.strip() if domain else None,
            motto=motto.strip() if motto else "Knowledge, Integrity, Excellence",
            address=address.strip() if address else "Main Campus",
            phone=phone.strip() if phone else "",
            email=admin_email.strip() if admin_email else "",
            is_active=is_active,
            status=status,
            approved_at=timezone.now() if status == School.Status.APPROVED else None,
        )

        # 2. Administrator User
        name_parts = admin_name.strip().split()
        first_name = name_parts[0] if name_parts else "Administrator"
        last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""

        admin_user = User.objects.create_user(
            username=admin_username.strip(),
            email=admin_email.strip() if admin_email else f"{clean_slug}_admin@school.internal",
            first_name=first_name,
            last_name=last_name,
            password=admin_password,
            role=User.Role.ADMIN,
            school=school,
            is_active=is_active,
        )
        admin_user.initial_password = admin_password
        admin_user.save(update_fields=['initial_password'])

        # 3. Academic Session & Term
        current_year = timezone.now().year
        session = AcademicSession.objects.create(
            school=school,
            name=f"{current_year}-{current_year + 1}",
            start_date=date(current_year, 1, 1),
            end_date=date(current_year, 12, 31),
            is_current=True,
        )
        AcademicTerm.objects.create(
            session=session,
            name="First Term",
            is_current=True,
        )

        # 4. Standard Classes & Section A
        classes_data = [
            ("Class 6", 6),
            ("Class 7", 7),
            ("Class 8", 8),
            ("Class 9", 9),
            ("Class 10", 10),
        ]
        created_classes = []
        for c_name, order in classes_data:
            cl = ClassLevel.objects.create(
                school=school,
                name=c_name,
                numeric_order=order,
            )
            Section.objects.create(
                class_level=cl,
                name="A",
                capacity=50,
            )
            created_classes.append(cl)

        # 5. Core NCTB Subjects
        core_subjects = [
            ("Bangla 1st Paper", "101", 70, 30, 0, 100, 33),
            ("Bangla 2nd Paper", "102", 70, 30, 0, 100, 33),
            ("English 1st Paper", "107", 100, 0, 0, 100, 33),
            ("English 2nd Paper", "108", 100, 0, 0, 100, 33),
            ("Mathematics", "109", 70, 30, 0, 100, 33),
            ("Science", "127", 70, 30, 0, 100, 33),
            ("ICT", "154", 25, 25, 0, 50, 17),
            ("Bangladesh & Global Studies", "150", 70, 30, 0, 100, 33),
            ("Islam & Moral Education", "111", 70, 30, 0, 100, 33),
        ]
        for s_name, code, cq, mcq, prac, full, pss in core_subjects:
            subj = Subject.objects.create(
                school=school,
                name=s_name,
                code=code,
                has_cq=cq > 0,
                cq_full_marks=Decimal(str(cq)),
                cq_pass_marks=Decimal(str(round(cq * 0.33, 2))),
                has_mcq=mcq > 0,
                mcq_full_marks=Decimal(str(mcq)),
                mcq_pass_marks=Decimal(str(round(mcq * 0.33, 2))),
                has_practical=prac > 0,
                practical_full_marks=Decimal(str(prac)),
                practical_pass_marks=Decimal(str(round(prac * 0.33, 2))),
                full_marks=Decimal(str(full)),
                pass_marks=Decimal(str(pss)),
            )
            subj.classes.set(created_classes)

        # 6. Grading Scale (GPA 5.0)
        grade_scales = [
            ("A+", 80, 100, 5.00, "Outstanding"),
            ("A", 70, 79.99, 4.00, "Excellent"),
            ("A-", 60, 69.99, 3.50, "Very Good"),
            ("B", 50, 59.99, 3.00, "Good"),
            ("C", 40, 49.99, 2.00, "Satisfactory"),
            ("D", 33, 39.99, 1.00, "Pass"),
            ("F", 0, 32.99, 0.00, "Fail"),
        ]
        for g_name, mn, mx, gp, rmk in grade_scales:
            GradeScale.objects.create(
                school=school,
                grade_name=g_name,
                min_score=Decimal(str(mn)),
                max_score=Decimal(str(mx)),
                grade_point=Decimal(str(gp)),
                remark=rmk,
            )

        # 7. Starter Fee Categories
        FeeCategory.objects.create(
            school=school,
            name="Monthly Tuition Fee",
            frequency="MONTHLY",
            is_tuition=True,
            description="Regular monthly academic tuition fee",
        )
        FeeCategory.objects.create(
            school=school,
            name="Annual Admission & Session Fee",
            frequency="ANNUAL",
            is_tuition=False,
            description="Yearly session and admission development fee",
        )
        FeeCategory.objects.create(
            school=school,
            name="Examination Fee",
            frequency="PER_TERM",
            is_tuition=False,
            description="Term examination and assessment fee",
        )

        # 8. Welcome Notice
        Notice.objects.create(
            school=school,
            title=f"Welcome to {school.name} Online Management Portal!",
            category=Notice.Category.ACADEMIC,
            content=(
                f"Welcome faculty, students, and guardians to the official digital portal of {school.name}.\n\n"
                "Our portal is equipped with student records, attendance tracking, marksheet generation, "
                "fee billing, and notices. For any administrative assistance, please contact the school office."
            ),
            is_pinned=True,
            is_active=True,
        )

        # 9. Starter Departments, Designations & Administrator Staff Profile
        from staff.models import Department, Designation, StaffProfile
        admin_dept = Department.objects.create(
            school=school,
            name="Administration & Management",
            description="Institutional leadership, office administration and governance"
        )
        academic_dept = Department.objects.create(
            school=school,
            name="Academic & Teaching",
            description="Faculty educators and curriculum instructors"
        )
        accounts_dept = Department.objects.create(
            school=school,
            name="Accounts & Finance",
            description="Financial accounting, fees collection, and payroll"
        )

        principal_desig = Designation.objects.create(
            school=school,
            title="Head Teacher / Principal",
            department=admin_dept
        )
        Designation.objects.create(
            school=school,
            title="Assistant Headmaster / Vice Principal",
            department=admin_dept
        )
        Designation.objects.create(
            school=school,
            title="Senior Teacher",
            department=academic_dept
        )
        Designation.objects.create(
            school=school,
            title="Assistant Teacher",
            department=academic_dept
        )
        Designation.objects.create(
            school=school,
            title="Accountant",
            department=accounts_dept
        )

        StaffProfile.objects.create(
            school=school,
            user=admin_user,
            employee_id="EMP-001",
            department=admin_dept,
            designation=principal_desig,
            gender="M",
            date_of_joining=date(current_year, 1, 1),
            qualification="M.Ed / M.A.",
            basic_salary=Decimal("50000.00"),
            emergency_contact=phone.strip() if phone else "+880 1711-000000",
            is_active=True,
        )

        return school, admin_user
