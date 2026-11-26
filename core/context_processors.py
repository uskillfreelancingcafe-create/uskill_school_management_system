from .models import School, SchoolSetting, AcademicSession

def school_context(request):
    """
    Makes the current School tenant profile and current academic session
    globally available across all templates.
    """
    school = getattr(request, 'school', None)
    if not school:
        school = School.objects.filter(is_active=True).first()

    if not school:
        setting = SchoolSetting.objects.first()
        if not setting:
            setting = SchoolSetting(
                school_name="EduManage International School",
                school_motto="Inspiring Excellence, Fostering Innovation",
                email="info@edumanage.edu",
                phone="+1 (555) 019-2834",
                address="100 Academic Way, Education City",
            )
        school = setting

    active_session = None
    if isinstance(school, School):
        active_session = AcademicSession.objects.filter(school=school, is_current=True).first()
    if not active_session:
        active_session = AcademicSession.objects.filter(is_current=True).first()

    session = getattr(request, 'session', None)
    active_logins = session.get('active_school_logins', {}) if session else {}
    current_school_slug = session.get('current_school_slug', '') if session else ''
    
    # Restrict multi-school switcher context exclusively to Website Admin (SuperAdmin)
    user = getattr(request, 'user', None)
    is_master = bool(user and user.is_authenticated and user.is_superuser)
    active_school_logins_list = list(active_logins.values()) if is_master else []

    return {
        'school': school,
        'current_school': school,
        'active_session': active_session,
        'active_school_logins': active_logins if is_master else {},
        'active_school_logins_list': active_school_logins_list,
        'has_multiple_schools': len(active_school_logins_list) > 1,
        'current_school_slug': current_school_slug,
    }
