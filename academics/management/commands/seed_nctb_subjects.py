from decimal import Decimal
from django.core.management.base import BaseCommand
from academics.models import ClassLevel, Subject

class Command(BaseCommand):
    help = "Seeds standard NCTB high school classes and subjects with CQ/MCQ/Practical mark schemes"

    def handle(self, *args, **options):
        # 1. Ensure Classes 6 through 10 exist
        class_data = [
            ("Class 6", 6),
            ("Class 7", 7),
            ("Class 8", 8),
            ("Class 9", 9),
            ("Class 10", 10),
        ]
        classes_map = {}
        for name, order in class_data:
            # Check by name or numeric_order
            cl = ClassLevel.objects.filter(numeric_order=order).first()
            if not cl:
                cl = ClassLevel.objects.create(name=name, numeric_order=order)
                self.stdout.write(self.style.SUCCESS(f"Created {name}"))
            classes_map[order] = cl

        # Also map Grade 6 / Grade 7 if they existed
        for cl in ClassLevel.objects.all():
            if cl.numeric_order in classes_map:
                # Include them as valid target classes
                pass

        # 2. Define the Subjects (Junior 6-8 and Senior 9-10)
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
                "has_cq": True, "cq_full_marks": Decimal('35.00'), "cq_pass_marks": Decimal('11.55'),
                "has_mcq": True, "mcq_full_marks": Decimal('15.00'), "mcq_pass_marks": Decimal('4.95'),
                "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
                "full_marks": Decimal('50.00'), "pass_marks": Decimal('16.50'),
                "group": "General",
                "is_optional": False,
            },
            {
                "name": "ENGLISH 1ST PAPER",
                "code": "107",
                "classes": all_classes,
                "has_cq": True, "cq_full_marks": Decimal('100.00'), "cq_pass_marks": Decimal('33.00'), # WRITTEN 100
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
                "has_cq": True, "cq_full_marks": Decimal('100.00'), "cq_pass_marks": Decimal('33.00'), # WRITTEN 100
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
                "has_cq": True, "cq_full_marks": Decimal('50.00'), "cq_pass_marks": Decimal('16.50'), # WRITTEN 50
                "has_mcq": False, "mcq_full_marks": Decimal('0.00'), "mcq_pass_marks": Decimal('0.00'),
                "has_practical": False, "practical_full_marks": Decimal('0.00'), "practical_pass_marks": Decimal('0.00'),
                "full_marks": Decimal('50.00'), "pass_marks": Decimal('16.50'),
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
                "full_marks": Decimal('50.00'), "pass_marks": Decimal('16.50'),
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
                "is_optional": True, # 4th subject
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
                "is_optional": True, # 4th subject
            },
        ]

        count = 0
        for s_data in subjects_data:
            target_classes = s_data.pop("classes")
            subject, created = Subject.objects.update_or_create(
                code=s_data["code"],
                defaults=s_data
            )
            subject.classes.set(target_classes)
            count += 1
            action = "Created" if created else "Updated"
            self.stdout.write(f"  {action} {subject.name} ({subject.code}): {subject.breakdown_display}")

        # 3. Synchronize any existing ExamSubjects for junior classes (Grades 6-8)
        try:
            from examinations.models import ExamSubject
            junior_ban = Subject.objects.filter(code__in=["102J", "BAN102J"]).first()
            if junior_ban:
                ExamSubject.objects.filter(
                    subject__code__in=["102", "BAN102"],
                    class_level__numeric_order__in=[6, 7, 8]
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

            junior_eng = Subject.objects.filter(code__in=["108J", "ENG102J"]).first()
            if junior_eng:
                ExamSubject.objects.filter(
                    subject__code__in=["108", "ENG102"],
                    class_level__numeric_order__in=[6, 7, 8]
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

        self.stdout.write(self.style.SUCCESS(f"Successfully configured {count} NCTB subjects!"))
