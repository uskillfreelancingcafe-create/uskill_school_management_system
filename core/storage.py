import io
import mimetypes
import os
from urllib.parse import urljoin

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from django.db import transaction
from django.utils.deconstruct import deconstructible
from django.utils.encoding import filepath_to_uri


@deconstructible
class DatabaseMediaStorage(Storage):
    """
    Django Storage backend that persists uploaded media files in the database
    (`core.StoredMediaFile`) and transparently falls back to `MEDIA_ROOT` on
    disk when reading legacy files not yet in the database.
    """

    def _normalize_name(self, name):
        clean = str(name or '').replace('\\', '/').lstrip('/')
        # Prevent directory traversal components
        parts = [p for p in clean.split('/') if p and p not in ('.', '..')]
        return '/'.join(parts)

    def _disk_path(self, name):
        return os.path.join(settings.MEDIA_ROOT, self._normalize_name(name))

    def _open(self, name, mode='rb'):
        norm = self._normalize_name(name)
        from core.models import StoredMediaFile

        record = StoredMediaFile.objects.filter(name=norm).first()
        if record is not None:
            return ContentFile(bytes(record.content), name=norm)

        disk_path = self._disk_path(norm)
        if os.path.isfile(disk_path):
            with open(disk_path, 'rb') as f:
                return ContentFile(f.read(), name=norm)

        raise FileNotFoundError(f"Media file '{norm}' does not exist.")

    def _save(self, name, content):
        norm = self._normalize_name(name)
        from core.models import StoredMediaFile

        if hasattr(content, 'seek'):
            try:
                content.seek(0)
            except Exception:
                pass
        raw_bytes = content.read()
        if isinstance(raw_bytes, str):
            raw_bytes = raw_bytes.encode('utf-8')

        guessed_type, _ = mimetypes.guess_type(norm)
        content_type = (
            getattr(content, 'content_type', None)
            or guessed_type
            or 'application/octet-stream'
        )

        with transaction.atomic():
            StoredMediaFile.objects.update_or_create(
                name=norm,
                defaults={
                    'content': raw_bytes,
                    'content_type': content_type[:120],
                    'size': len(raw_bytes),
                }
            )
        return norm

    def exists(self, name):
        norm = self._normalize_name(name)
        if not norm:
            return False
        from core.models import StoredMediaFile

        if StoredMediaFile.objects.filter(name=norm).exists():
            return True
        return os.path.isfile(self._disk_path(norm))

    def delete(self, name):
        norm = self._normalize_name(name)
        if not norm:
            return
        from core.models import StoredMediaFile

        StoredMediaFile.objects.filter(name=norm).delete()
        disk_path = self._disk_path(norm)
        if os.path.isfile(disk_path):
            try:
                os.remove(disk_path)
            except OSError:
                pass

    def size(self, name):
        norm = self._normalize_name(name)
        from core.models import StoredMediaFile

        record = StoredMediaFile.objects.filter(name=norm).only('size').first()
        if record is not None:
            return record.size
        disk_path = self._disk_path(norm)
        if os.path.isfile(disk_path):
            return os.path.getsize(disk_path)
        return 0

    def url(self, name):
        if not name:
            return ''
        norm = self._normalize_name(name)
        base_url = settings.MEDIA_URL or '/media/'
        if not base_url.endswith('/'):
            base_url += '/'
        return urljoin(base_url, filepath_to_uri(norm))


def open_image_for_reportlab(field_file):
    """
    Reads an ImageFieldFile from any configured storage backend (DatabaseMediaStorage,
    FileSystemStorage, or remote storage) and returns a seeked BytesIO buffer ready
    for ReportLab's `ImageReader(...)` or `platypus.Image(...)`.
    Returns None if missing or unreadable.
    """
    if not field_file or not getattr(field_file, 'name', None):
        return None

    raw_bytes = None
    try:
        with field_file.open('rb') as f:
            raw_bytes = f.read()
    except Exception:
        try:
            path = field_file.path
            if path and os.path.isfile(path):
                with open(path, 'rb') as f:
                    raw_bytes = f.read()
        except Exception:
            raw_bytes = None

    if not raw_bytes:
        return None

    # Normalize image formats ReportLab handles inconsistently (e.g. WEBP, RGBA PNG, P)
    try:
        from PIL import Image as PILImage

        with PILImage.open(io.BytesIO(raw_bytes)) as img:
            fmt = (img.format or '').upper()
            if fmt in ('JPEG', 'JPG') and img.mode in ('RGB', 'L'):
                return io.BytesIO(raw_bytes)
            if fmt == 'PNG' and img.mode in ('RGB', 'RGBA', 'L'):
                return io.BytesIO(raw_bytes)

            # Convert WEBP / GIF / CMYK / Palette to clean PNG or RGB JPEG
            out = io.BytesIO()
            if img.mode in ('RGBA', 'LA'):
                bg = PILImage.new('RGB', img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[-1])
                bg.save(out, format='JPEG', quality=92)
            elif img.mode == 'P':
                rgba = img.convert('RGBA')
                bg = PILImage.new('RGB', rgba.size, (255, 255, 255))
                bg.paste(rgba, mask=rgba.split()[-1])
                bg.save(out, format='JPEG', quality=92)
            else:
                img.convert('RGB').save(out, format='JPEG', quality=92)
            out.seek(0)
            return out
    except Exception:
        return io.BytesIO(raw_bytes)
