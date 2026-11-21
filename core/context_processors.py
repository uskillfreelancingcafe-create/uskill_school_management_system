from .models import SchoolSetting, AcademicSession

def school_context(request):
    """
    Makes the institutional profile and current academic session
    globally available across all templates.
    """
    setting = SchoolSetting.objects.first()
    if not setting:
        setting = SchoolSetting(
            school_name="EduManage International School",
            school_motto="Inspiring Excellence, Fostering Innovation",
            email="info@edumanage.edu",
            phone="+1 (555) 019-2834",
            address="100 Academic Way, Education City",
        )

    current_session = AcademicSession.objects.filter(is_current=True).first()

    return {
        'school': setting,
        'active_session': current_session,
    }
