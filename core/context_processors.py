from .models import School, SchoolSetting, AcademicSession, PlatformSetting


class PlatformCompanyBrand:
    """
    Dedicated SaaS Platform Master Identity:
    Ensures Website Admin sees the service company branding (from PlatformSetting)
    rather than any single client school.
    """
    slug = "platform"
    is_active = True
    is_platform = True

    def __init__(self, platform_setting=None):
        cfg = platform_setting or PlatformSetting.get_solo()
        self.name = cfg.brand_name
        self.school_name = cfg.brand_name
        self.short_name = cfg.short_name
        self.school_motto = cfg.motto
        self.motto = cfg.motto
        self.email = cfg.support_email
        self.phone = cfg.support_phone

    def __str__(self):
        return self.name


def school_context(request):
    """
    Makes the current School tenant profile (or Platform Master brand for Website Admin
    and public/unauthenticated visitors) globally available across all templates.
    """
    plat_cfg = PlatformSetting.get_solo()
    if request is None:
        setting = SchoolSetting.objects.first()
        if setting:
            school = setting
        else:
            school = PlatformCompanyBrand(plat_cfg)
        active_session = AcademicSession.objects.filter(is_current=True).first()
        from django.urls import reverse
        return {
            'school': school,
            'current_school': school,
            'current_school_public_url': reverse('public_home'),
            'platform_setting': plat_cfg,
            'platform_brand_name': plat_cfg.brand_name,
            'platform_short_name': plat_cfg.short_name,
            'is_website_admin_mode': False,
            'is_public_mode': True,
            'show_top_bar': False,
            'active_session': active_session,
            'active_school_logins': {},
            'active_school_logins_list': [],
            'has_multiple_schools': False,
            'current_school_slug': '',
            'current_tab_id': None,
        }

    session = getattr(request, 'session', None)
    login_role = session.get('login_role', '') if session else ''
    current_school_slug = session.get('current_school_slug', '') if session else ''
    user = getattr(request, 'user', None)
    is_authenticated = bool(user and user.is_authenticated)
    is_master = bool(is_authenticated and user.is_superuser)

    path = getattr(request, 'path', '')
    scoped_school = getattr(request, 'school', None)
    has_explicit_school_scope = bool(
        scoped_school and (
            path.startswith('/s/') or getattr(request, '_has_subdomain_scope', False)
        )
    )

    is_website_admin_mode = bool(
        (login_role == 'website_admin') or
        (is_master and current_school_slug == 'platform') or
        (is_master and path.startswith('/platform/'))
    )

    is_public_mode = bool(
        not is_authenticated
        or (path in ('/', '/home/', '/home') and not has_explicit_school_scope and not is_website_admin_mode)
        or (getattr(request, 'GET', {}).get('public') == '1')
    )

    active_logins = session.get('active_school_logins', {}) if session else {}
    active_school_logins_list = [v for k, v in active_logins.items() if k != 'platform'] if is_master else []

    if is_website_admin_mode or (is_public_mode and not has_explicit_school_scope):
        school = PlatformCompanyBrand(plat_cfg)
        active_session = None
    else:
        school = getattr(request, 'school', None)
        if not school and is_authenticated and getattr(user, 'school', None):
            school = user.school
        if not school and has_explicit_school_scope:
            school = School.objects.filter(is_active=True).first()

        if not school:
            setting = SchoolSetting.objects.first()
            if not setting:
                setting = SchoolSetting(
                    school_name="uSkill School Management System",
                    school_motto="Enterprise Multi-School Cloud Platform",
                    email="support@uskill.com",
                    phone="+1 (555) 019-2834",
                    address="uSkill Headquarters",
                )
            school = setting

        active_session = None
        if isinstance(school, School):
            active_session = AcademicSession.objects.filter(school=school, is_current=True).first()
        if not active_session:
            active_session = AcademicSession.objects.filter(is_current=True).first()

    from django.urls import reverse

    # Resolve public URL:
    # 1. Unauthenticated visitors on generic paths (/, /login/, /dashboard/) always point to root SaaS landing (/)
    # 2. Website Admin always points to root SaaS landing (/)
    # 3. Only authenticated School users or visitors on an explicitly scoped school tenant (/s/<slug>/) point to /s/<slug>/
    current_school_public_url = reverse('public_home')
    if is_authenticated and not is_website_admin_mode:
        active_slug = None
        if isinstance(school, School) and getattr(school, 'slug', None) != 'platform':
            active_slug = school.slug
        elif hasattr(user, 'school') and getattr(user, 'school', None):
            active_slug = getattr(user.school, 'slug', None)
        elif current_school_slug and current_school_slug != 'platform':
            active_slug = current_school_slug
        elif getattr(request, 'school', None) and getattr(request.school, 'slug', None) != 'platform':
            active_slug = getattr(request.school, 'slug', None)

        if active_slug and active_slug != 'platform':
            try:
                current_school_public_url = reverse('school_public_home', kwargs={'slug': active_slug})
            except Exception:
                current_school_public_url = reverse('public_home')
    elif not is_authenticated and has_explicit_school_scope and scoped_school:
        try:
            current_school_public_url = reverse('school_public_home', kwargs={'slug': scoped_school.slug})
        except Exception:
            current_school_public_url = reverse('public_home')

    return {
        'school': school,
        'current_school': school,
        'current_school_public_url': current_school_public_url,
        'platform_setting': plat_cfg,
        'platform_brand_name': plat_cfg.brand_name,
        'platform_short_name': plat_cfg.short_name,
        'is_website_admin_mode': is_website_admin_mode,
        'is_public_mode': is_public_mode,
        'has_explicit_school_scope': has_explicit_school_scope,
        'show_top_bar': False if is_public_mode else True,
        'active_session': active_session,
        'active_school_logins': active_logins if is_master else {},
        'active_school_logins_list': active_school_logins_list,
        'has_multiple_schools': len(active_school_logins_list) > 1,
        'current_school_slug': current_school_slug,
        'current_tab_id': getattr(request, 'tab_id', None),
    }
