import re
from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone
from accounts.models import User
from .models import School, SchoolSetting, AcademicSession, AcademicTerm, Notice, PlatformSetting

class SchoolSettingForm(forms.ModelForm):
    class Meta:
        model = SchoolSetting
        fields = ['school_name', 'school_motto', 'address', 'phone', 'email', 'logo']
        widgets = {
            'school_name': forms.TextInput(attrs={'placeholder': 'e.g. uSkill International Academy'}),
            'school_motto': forms.TextInput(attrs={'placeholder': 'e.g. Excellence & Integrity'}),
            'address': forms.Textarea(attrs={'rows': 2, 'placeholder': 'Campus address...'}),
            'phone': forms.TextInput(attrs={'placeholder': '+1 234 567 8900'}),
            'email': forms.EmailInput(attrs={'placeholder': 'info@school.edu'}),
        }


class AcademicSessionForm(forms.ModelForm):
    class Meta:
        model = AcademicSession
        fields = ['name', 'start_date', 'end_date', 'is_current']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. 2026-2027'}),
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'end_date': forms.DateInput(attrs={'type': 'date'}),
        }


class AcademicTermForm(forms.ModelForm):
    class Meta:
        model = AcademicTerm
        fields = ['session', 'name', 'is_current']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'e.g. First Term / Fall Semester'}),
        }


class NoticeForm(forms.ModelForm):
    published_date = forms.DateField(
        required=False,
        widget=forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
        initial=timezone.localdate
    )

    class Meta:
        model = Notice
        fields = ['title', 'category', 'published_date', 'is_pinned', 'is_active', 'file_attachment', 'content']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Annual Sports Day 2026 Schedule'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'is_pinned': forms.CheckboxInput(attrs={'class': 'form-check-input', 'role': 'switch'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input', 'role': 'switch'}),
            'file_attachment': forms.FileInput(attrs={'class': 'form-control'}),
            'content': forms.Textarea(attrs={'class': 'form-control', 'rows': 5, 'placeholder': 'Write the detailed notice circular content...'}),
        }

    def clean_published_date(self):
        val = self.cleaned_data.get('published_date')
        if not val:
            return timezone.localdate()
        return val


class SchoolRegistrationForm(forms.Form):
    """
    Self-service registration form for new school onboarding.
    Allows 100+ schools to register their institution and immediately launch their portal.
    """
    # School details
    school_name = forms.CharField(
        max_length=200,
        widget=forms.TextInput(attrs={'class': 'form-control form-control-lg', 'placeholder': 'e.g. Greenwood International High School'})
    )
    slug = forms.CharField(
        max_length=50,
        help_text="Your unique portal subdomain or code",
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. greenwood'})
    )
    motto = forms.CharField(
        max_length=255,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Inspiring Excellence, Fostering Innovation'})
    )
    phone = forms.CharField(
        max_length=50,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+880 1711-234567'})
    )
    address = forms.CharField(
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Campus street address and city...'}),
        required=False
    )

    # Administrator details
    admin_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Dr. Robert Frost', 'autocomplete': 'off'})
    )
    admin_username = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. greenwood_admin', 'autocomplete': 'off'})
    )
    admin_email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'admin@greenwood.edu', 'autocomplete': 'off'})
    )
    admin_password = forms.CharField(
        min_length=6,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Minimum 6 characters', 'autocomplete': 'new-password'})
    )
    admin_password_confirm = forms.CharField(
        min_length=6,
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm password', 'autocomplete': 'new-password'})
    )

    def clean_slug(self):
        slug = self.cleaned_data.get('slug', '').strip().lower()
        if not re.match(r'^[a-z0-9][a-z0-9\-]*[a-z0-9]$', slug):
            raise ValidationError("Subdomain can only contain lowercase letters, numbers, and hyphens (min 2 chars).")
        reserved = {'www', 'app', 'admin', 'api', 'platform', 'mail', 'static', 'media', 'test'}
        if slug in reserved:
            raise ValidationError(f"The subdomain '{slug}' is reserved for platform operations. Please pick another.")
        if School.objects.filter(slug__iexact=slug).exists():
            raise ValidationError(f"The subdomain '{slug}' is already taken by another registered school.")
        return slug

    def clean_admin_username(self):
        username = self.cleaned_data.get('admin_username', '').strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError(f"Username '{username}' is already taken. Please choose another username.")
        return username

    def clean(self):
        cleaned_data = super().clean()
        p1 = cleaned_data.get('admin_password')
        p2 = cleaned_data.get('admin_password_confirm')
        if p1 and p2 and p1 != p2:
            self.add_error('admin_password_confirm', "Passwords do not match.")
        return cleaned_data


class SchoolTenantEditForm(forms.ModelForm):
    """Allows administrators to edit their school tenant profile."""
    class Meta:
        model = School
        fields = ['name', 'motto', 'address', 'phone', 'email', 'logo', 'domain']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'motto': forms.TextInput(attrs={'class': 'form-control'}),
            'address': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'logo': forms.FileInput(attrs={'class': 'form-control'}),
            'domain': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. portal.myschool.edu'}),
        }


class PlatformSettingForm(forms.ModelForm):
    """Allows the SaaS Platform Admin to customize public landing branding & contact details."""
    class Meta:
        model = PlatformSetting
        fields = [
            'brand_name',
            'short_name',
            'motto',
            'contact_heading',
            'contact_message',
            'support_email',
            'support_phone',
            'footer_description',
        ]
        labels = {
            'brand_name': 'Platform Name',
            'short_name': 'Short Brand Name',
            'motto': 'Platform Tagline',
            'contact_heading': 'Contact Section Heading',
            'contact_message': 'Contact Message',
            'support_email': 'Support Email',
            'support_phone': 'Support Phone',
            'footer_description': 'Footer Description',
        }
        widgets = {
            'brand_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. uSkill School Management System'}),
            'short_name': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. uSkill'}),
            'motto': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Enterprise Multi-School Cloud Platform'}),
            'contact_heading': forms.TextInput(attrs={'class': 'form-control'}),
            'contact_message': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'support_email': forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'support@yourdomain.com'}),
            'support_phone': forms.TextInput(attrs={'class': 'form-control', 'placeholder': '+880 1700-000000'}),
            'footer_description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }


