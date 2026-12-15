from decimal import Decimal
from django.db import models
from django.utils import timezone


class School(models.Model):
    """
    Tenant institution model for multi-school SaaS.
    Allows 100+ schools to operate on the same deployment with full data isolation.
    """
    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending Approval'
        APPROVED = 'APPROVED', 'Approved'
        REJECTED = 'REJECTED', 'Rejected'

    name = models.CharField(max_length=200, help_text="Official institution name")
    slug = models.SlugField(max_length=60, unique=True, help_text="Unique subdomain or identifier (e.g. greenwood)")
    domain = models.CharField(max_length=150, unique=True, blank=True, null=True, help_text="Optional custom domain (e.g. portal.greenwood.edu)")
    motto = models.CharField(max_length=255, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    phone = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    logo = models.ImageField(upload_to='school_logos/', blank=True, null=True)
    is_active = models.BooleanField(default=True, help_text="If inactive, users of this school cannot log in")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.APPROVED,
        help_text="Registration approval status"
    )
    rejection_reason = models.TextField(blank=True, null=True, help_text="Reason provided if the registration was rejected")
    approved_at = models.DateTimeField(blank=True, null=True, help_text="Timestamp when the school was approved by Website Admin")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        verbose_name = "School Tenant"
        verbose_name_plural = "School Tenants"

    def __str__(self):
        return f"{self.name} ({self.slug})"

    @property
    def school_name(self):
        return self.name

    @property
    def school_motto(self):
        return self.motto


class TenantQuerySet(models.QuerySet):
    def for_school(self, school):
        if not school:
            return self
        return self.filter(get_tenant_school_filter(school))


def get_tenant_school_filter(school, prefix=''):
    """
    Returns a Q object for filtering querysets by school tenant.
    For the 'default' school, also includes legacy unassigned records (school__isnull=True).
    For all registered tenant schools, strictly isolates to school=school.
    prefix: optional field prefix, e.g. 'student__' or 'invoice__'
    """
    from django.db.models import Q
    if not school:
        return Q()
    field = f"{prefix}school"
    if getattr(school, 'slug', None) == 'default':
        return Q(**{field: school}) | Q(**{f"{field}__isnull": True})
    return Q(**{field: school})


class TenantManager(models.Manager):
    def get_queryset(self):
        qs = super().get_queryset()
        from core.middleware import get_current_school
        school = get_current_school()
        if school:
            return qs.filter(get_tenant_school_filter(school))
        return qs


class TenantModelMixin(models.Model):
    """
    Abstract mixin for tenant-scoped models.
    Automatically assigns school from active thread context on save() if not specified.
    """
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if hasattr(self, 'school_id') and not self.school_id:
            from core.middleware import get_current_school
            curr = get_current_school()
            if curr:
                self.school = curr
        super().save(*args, **kwargs)


class SchoolSetting(models.Model):
    """General school identity details used on report cards, fee slips, etc."""
    school = models.OneToOneField(School, on_delete=models.CASCADE, null=True, blank=True, related_name='setting')
    school_name = models.CharField(max_length=200, default="My School")
    school_motto = models.CharField(max_length=255, blank=True, null=True)
    address = models.TextField(blank=True, null=True)
    phone = models.CharField(max_length=50, blank=True, null=True)
    email = models.EmailField(blank=True, null=True)
    logo = models.ImageField(upload_to='school_logo/', blank=True, null=True)

    def __str__(self):
        return self.school_name

    @property
    def name(self):
        return self.school_name

    @property
    def slug(self):
        return self.school.slug if self.school else None

    class Meta:
        verbose_name = "School Setting"
        verbose_name_plural = "School Settings"


class AcademicSession(TenantModelMixin, models.Model):
    """E.g., 2026-2027"""
    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='academic_sessions')
    name = models.CharField(max_length=50, help_text="e.g. 2026-2027")
    start_date = models.DateField()
    end_date = models.DateField()
    is_current = models.BooleanField(default=False, help_text="Only one session should be active at a time per school")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['school', 'name'], name='unique_school_academic_session')
        ]
        ordering = ['-start_date']

    def save(self, *args, **kwargs):
        # Ensure only one session is marked as current per school
        if self.is_current:
            qs = AcademicSession.objects.filter(is_current=True).exclude(pk=self.pk)
            if self.school_id:
                qs = qs.filter(school_id=self.school_id)
            qs.update(is_current=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} {'(Current)' if self.is_current else ''}"


class AcademicTerm(models.Model):
    """E.g., 1st Term, Mid-Term, Final Term"""
    session = models.ForeignKey(AcademicSession, on_delete=models.CASCADE, related_name='terms')
    name = models.CharField(max_length=50, help_text="e.g. First Term, Second Term")
    is_current = models.BooleanField(default=False)

    def save(self, *args, **kwargs):
        if self.is_current:
            AcademicTerm.objects.filter(session=self.session, is_current=True).exclude(pk=self.pk).update(is_current=False)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} - {self.session.name}"


class Notice(TenantModelMixin, models.Model):
    class Category(models.TextChoices):
        ACADEMIC = 'ACADEMIC', 'Academic'
        EXAMINATION = 'EXAMINATION', 'Examination'
        ADMISSION = 'ADMISSION', 'Admission'
        EVENT = 'EVENT', 'Event & Sports'
        HOLIDAY = 'HOLIDAY', 'Holiday'

    school = models.ForeignKey(School, on_delete=models.CASCADE, null=True, blank=True, related_name='notices')
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=30, choices=Category.choices, default=Category.ACADEMIC)
    content = models.TextField()
    published_date = models.DateField(default=timezone.localdate)
    is_pinned = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    file_attachment = models.FileField(upload_to='notices/', blank=True, null=True)

    class Meta:
        ordering = ['-is_pinned', '-published_date', '-id']

    def __str__(self):
        return self.title


class StoredMediaFile(models.Model):
    """
    Persistent database-backed storage for user-uploaded media files (student photos,
    school logos, attachments) so uploads survive ephemeral container restarts/redeploys.
    """
    name = models.CharField(max_length=255, unique=True, db_index=True)
    content = models.BinaryField()
    content_type = models.CharField(max_length=120, default='application/octet-stream')
    size = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def __str__(self):
        return f"{self.name} ({self.size} bytes)"


class PlatformSetting(models.Model):
    """
    Singleton configuration for the SaaS platform's public master landing page
    and global platform branding, editable by the SaaS Admin (/platform/).
    """
    brand_name = models.CharField(
        max_length=200,
        default="uSkill School Management System",
        help_text="Full platform title shown in header, footer, and page title."
    )
    short_name = models.CharField(
        max_length=60,
        default="uSkill",
        help_text="Short brand name shown in compact navigation bars."
    )
    motto = models.CharField(
        max_length=255,
        default="Enterprise Multi-School Cloud Platform",
        help_text="Platform tagline shown on the SaaS landing page and footer."
    )
    contact_heading = models.CharField(
        max_length=200,
        default="Need Assistance or Custom Onboarding?",
        help_text="Headline above the support contact details on the public landing page."
    )
    contact_message = models.CharField(
        max_length=350,
        default="Our platform engineers are here to assist your school's transition to the cloud.",
        help_text="Support description displayed on the public landing page."
    )
    support_email = models.EmailField(
        max_length=150,
        default="support@uskill.com",
        help_text="Public support/sales contact email address."
    )
    support_phone = models.CharField(
        max_length=60,
        default="+1 (555) 019-2834",
        help_text="Public support/sales contact phone number."
    )
    footer_description = models.TextField(
        default=(
            "The premier multi-tenant school management cloud platform. "
            "Dedicated isolated institutional portals, NCTB evaluation, fee collections, and conflict-free timetables."
        ),
        help_text="Short description shown in the footer of the public SaaS landing page."
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Platform Setting"
        verbose_name_plural = "Platform Settings"

    def __str__(self):
        return f"{self.brand_name} ({self.support_email})"

    @classmethod
    def get_solo(cls):
        """Returns the persisted PlatformSetting row, or an unsaved default instance safely."""
        try:
            obj = cls.objects.order_by('id').first()
            if obj:
                return obj
        except Exception:
            pass
        return cls()
