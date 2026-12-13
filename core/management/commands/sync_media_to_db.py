import mimetypes
import os

from django.conf import settings
from django.core.management.base import BaseCommand

from accounts.models import User
from core.models import Notice, School, SchoolSetting, StoredMediaFile
from finance.models import Expense
from students.models import Student


class Command(BaseCommand):
    help = "Syncs existing local MEDIA_ROOT files referenced in database models into StoredMediaFile."

    def add_arguments(self, parser):
        parser.add_argument(
            '--all',
            action='store_true',
            help="Upload every file found under MEDIA_ROOT even if unreferenced by active models.",
        )

    def _save_disk_file(self, rel_name):
        norm = '/'.join(
            p for p in str(rel_name or '').replace('\\', '/').lstrip('/').split('/')
            if p and p not in ('.', '..')
        )
        if not norm:
            return False
        full_path = os.path.join(settings.MEDIA_ROOT, norm)
        if not os.path.isfile(full_path):
            return False

        with open(full_path, 'rb') as f:
            data = f.read()

        ctype, _ = mimetypes.guess_type(norm)
        StoredMediaFile.objects.update_or_create(
            name=norm,
            defaults={
                'content': data,
                'content_type': ctype or 'application/octet-stream',
                'size': len(data),
            }
        )
        return True

    def handle(self, *args, **options):
        synced = 0
        missing = 0

        if options.get('all'):
            if os.path.isdir(settings.MEDIA_ROOT):
                for root, _, files in os.walk(settings.MEDIA_ROOT):
                    for fn in files:
                        abs_p = os.path.join(root, fn)
                        rel_p = os.path.relpath(abs_p, settings.MEDIA_ROOT)
                        if self._save_disk_file(rel_p):
                            synced += 1
            self.stdout.write(self.style.SUCCESS(f"Synced {synced} files from MEDIA_ROOT into StoredMediaFile."))
            return

        refs = []
        for s in School.objects.exclude(logo='').exclude(logo__isnull=True):
            refs.append(s.logo.name)
        for ss in SchoolSetting.objects.exclude(logo='').exclude(logo__isnull=True):
            refs.append(ss.logo.name)
        for n in Notice.objects.exclude(file_attachment='').exclude(file_attachment__isnull=True):
            refs.append(n.file_attachment.name)
        for st in Student.objects.exclude(photo='').exclude(photo__isnull=True):
            refs.append(st.photo.name)
        for u in User.objects.exclude(profile_picture='').exclude(profile_picture__isnull=True):
            refs.append(u.profile_picture.name)
        for ex in Expense.objects.exclude(bill_attachment='').exclude(bill_attachment__isnull=True):
            refs.append(ex.bill_attachment.name)

        for rel in set(refs):
            if self._save_disk_file(rel):
                synced += 1
            elif not StoredMediaFile.objects.filter(name=rel).exists():
                missing += 1

        self.stdout.write(
            self.style.SUCCESS(f"Synced {synced} referenced media files into StoredMediaFile (missing on disk: {missing}).")
        )
