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

    return {
        'school': school,
        'current_school': school,
        'active_session': active_session,
    }
