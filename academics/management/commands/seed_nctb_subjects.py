from django.core.management.base import BaseCommand
from academics.services import seed_nctb_subjects_for_school


class Command(BaseCommand):
    help = "Seeds standard NCTB high school classes and subjects with CQ/MCQ/Practical mark schemes"

    def handle(self, *args, **options):
        count = seed_nctb_subjects_for_school(
            school=None,
            stdout=self.stdout,
            style=self.style,
        )
        self.stdout.write(self.style.SUCCESS(f"Successfully configured {count} NCTB subjects!"))
