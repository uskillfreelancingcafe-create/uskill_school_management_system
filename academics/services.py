from decimal import Decimal
from academics.models import ClassLevel, Subject


def seed_nctb_subjects_for_school(school=None, stdout=None, style=None):
    """
    Seeds standard NCTB high school classes (Class 6 to Class 10) and 23 subjects
    with CQ/MCQ/Practical mark schemes for a specific school tenant.
    """
    from core.models import get_tenant_school_filter

    class_data = [
        ("Class 6", 6),
        ("Class 7", 7),
        ("Class 8", 8),
        ("Class 9", 9),
        ("Class 10", 10),
    ]
    classes_map = {}
    for name, order in class_data:
        cl = ClassLevel.objects.filter(get_tenant_school_filter(school), numeric_order=order).first()
        if not cl:
            cl = ClassLevel.objects.create(school=school, name=name, numeric_order=order)
            if stdout:
                msg = f"Created {name}"
                stdout.write(style.SUCCESS(msg) if style else msg)
        classes_map[order] = cl

    junior_classes = [classes_map[6], classes_map[7], classes_map[8]]
    senior_classes = [classes_map[9], classes_map[10]]
    all_classes = [classes_map[6], classes_map[7], classes_map[8], classes_map[9], classes_map[10]]

    subjects_data = [
        {
            "name": "BANGLA 1ST PAPER",
            "code": "101",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "BANGLA 2ND PAPER",
            "code": "102",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "BANGLA 2ND PAPER",
            "code": "102J",
            "classes": junior_classes,
            "has_cq": True, "cq_full_marks": Decimal('35.00'), "cq_pass_marks": Decimal('12.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('15.00'), "mcq_pass_marks": Decimal('5.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('50.00'), "pass_marks": Decimal('17.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "ENGLISH 1ST PAPER",
            "code": "107",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('100.00'), "cq_pass_marks": Decimal('33.00'),
            "has_mcq": False, "mcq_full_marks": Decimal('0.00'), "mcq_pass_marks": Decimal('0.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "ENGLISH 2ND PAPER",
            "code": "108",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('100.00'), "cq_pass_marks": Decimal('33.00'),
            "has_mcq": False, "mcq_full_marks": Decimal('0.00'), "mcq_pass_marks": Decimal('0.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "ENGLISH 2ND PAPER",
            "code": "108J",
            "classes": junior_classes,
            "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('17.00'),
            "has_mcq": False, "mcq_full_marks": Decimal('0.00'), "mcq_pass_marks": Decimal('0.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('50.00'), "pass_marks": Decimal('17.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "MATHEMATICS",
            "code": "109",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "ISLAM AND MORAL EDUCATION",
            "code": "111",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Islam only",
            "is_optional": False,
        },
        {
            "name": "HINDU RELIGION AND MORAL EDUCATION",
            "code": "112",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Hindu only",
            "is_optional": False,
        },
        {
            "name": "INFORMATION AND COMMUNICATION TECHNOLOGY (ICT)",
            "code": "154",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('25.00'), "cq_pass_marks": Decimal('8.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('25.00'), "mcq_pass_marks": Decimal('8.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('50.00'), "pass_marks": Decimal('17.00'),
            "group": "General",
            "is_optional": False,
        },
        {
            "name": "SCIENCE",
            "code": "127",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Humanities and Business Studies only",
            "is_optional": False,
        },
        {
            "name": "BANGLADESH AND GLOBAL STUDIES",
            "code": "150",
            "classes": all_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Science only",
            "is_optional": False,
        },
        {
            "name": "PHYSICS",
            "code": "136",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('17.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('25.00'), "mcq_pass_marks": Decimal('8.00'),
            "has_practical": True, "practical_full_marks": Decimal('25.00'), "practical_pass_marks": Decimal('8.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Science only",
            "is_optional": False,
        },
        {
            "name": "HISTORY OF BANGLADESH AND WORLD CIVILIZATION",
            "code": "153",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Humanities only",
            "is_optional": False,
        },
        {
            "name": "ACCOUNTING",
            "code": "146",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Business Studies only",
            "is_optional": False,
        },
        {
            "name": "CHEMISTRY",
            "code": "137",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('17.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('25.00'), "mcq_pass_marks": Decimal('8.00'),
            "has_practical": True, "practical_full_marks": Decimal('25.00'), "practical_pass_marks": Decimal('8.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Science only",
            "is_optional": False,
        },
        {
            "name": "GEOGRAPHY",
            "code": "110",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Humanities only",
            "is_optional": False,
        },
        {
            "name": "FINANCE AND BANKING",
            "code": "152",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Business Studies only",
            "is_optional": False,
        },
        {
            "name": "BIOLOGY",
            "code": "138",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('17.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('25.00'), "mcq_pass_marks": Decimal('8.00'),
            "has_practical": True, "practical_full_marks": Decimal('25.00'), "practical_pass_marks": Decimal('8.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Science only",
            "is_optional": False,
        },
        {
            "name": "CIVICS AND CITIZENSHIP",
            "code": "140",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Humanities only",
            "is_optional": False,
        },
        {
            "name": "BUSINESS ENTREPRENEURSHIP",
            "code": "143",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('70.00'), "cq_pass_marks": Decimal('23.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('30.00'), "mcq_pass_marks": Decimal('10.00'),
            "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Business Studies only",
            "is_optional": False,
        },
        {
            "name": "HIGHER MATHEMATICS",
            "code": "126",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('17.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('25.00'), "mcq_pass_marks": Decimal('8.00'),
            "has_practical": True, "practical_full_marks": Decimal('25.00'), "practical_pass_marks": Decimal('8.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Science only",
            "is_optional": True,
        },
        {
            "name": "AGRICULTURE",
            "code": "134",
            "classes": senior_classes,
            "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('17.00'),
            "has_mcq": True, "mcq_full_marks": Decimal('25.00'), "mcq_pass_marks": Decimal('8.00'),
            "has_practical": True, "practical_full_marks": Decimal('25.00'), "practical_pass_marks": Decimal('8.00'),
            "full_marks": Decimal('100.00'), "pass_marks": Decimal('33.00'),
            "group": "Humanities and Business Studies only",
            "is_optional": True,
        },
    ]

    count = 0
    for s_data in subjects_data:
        target_classes = s_data.pop("classes")
        existing = Subject.objects.filter(get_tenant_school_filter(school), code=s_data["code"]).first()
        if existing:
            for field, val in s_data.items():
                setattr(existing, field, val)
            if school and not existing.school_id:
                existing.school = school
            existing.save()
            subject = existing
            created = False
        else:
            subject = Subject.objects.create(school=school, **s_data)
            created = True
        subject.classes.set(target_classes)
        count += 1
        if stdout:
            action = "Created" if created else "Updated"
            stdout.write(f"  {action} {subject.name} ({subject.code}): {subject.breakdown_display}")

    # Synchronize any existing ExamSubjects for junior classes (Grades 6-8)
    try:
        from examinations.models import ExamSubject
        junior_ban = Subject.objects.filter(get_tenant_school_filter(school), code__in=["102J", "BAN102J"]).first()
        if junior_ban:
            ExamSubject.objects.filter(
                subject__code__in=["102", "BAN102"],
                class_level__in=junior_classes,
            ).update(
                subject=junior_ban,
                has_cq=junior_ban.has_cq,
                cq_full_marks=junior_ban.cq_full_marks,
                cq_pass_marks=junior_ban.cq_pass_marks,
                has_mcq=junior_ban.has_mcq,
                mcq_full_marks=junior_ban.mcq_full_marks,
                mcq_pass_marks=junior_ban.mcq_pass_marks,
                has_practical=junior_ban.has_practical,
                practical_full_marks=junior_ban.practical_full_marks,
                practical_pass_marks=junior_ban.practical_pass_marks,
                full_marks=junior_ban.full_marks,
                pass_marks=junior_ban.pass_marks,
            )

        junior_eng = Subject.objects.filter(get_tenant_school_filter(school), code__in=["108J", "ENG102J"]).first()
        if junior_eng:
            ExamSubject.objects.filter(
                subject__code__in=["108", "ENG102"],
                class_level__in=junior_classes,
            ).update(
                subject=junior_eng,
                has_cq=junior_eng.has_cq,
                cq_full_marks=junior_eng.cq_full_marks,
                cq_pass_marks=junior_eng.cq_pass_marks,
                has_mcq=junior_eng.has_mcq,
                mcq_full_marks=junior_eng.mcq_full_marks,
                mcq_pass_marks=junior_eng.mcq_pass_marks,
                has_practical=junior_eng.has_practical,
                practical_full_marks=junior_eng.practical_full_marks,
                practical_pass_marks=junior_eng.practical_pass_marks,
                full_marks=junior_eng.full_marks,
                pass_marks=junior_eng.pass_marks,
            )
    except Exception:
        pass

    return count
