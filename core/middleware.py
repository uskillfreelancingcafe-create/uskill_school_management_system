import threading
from django.http import HttpResponseForbidden
from django.utils.deprecation import MiddlewareMixin
from .models import School

_thread_locals = threading.local()

def get_current_school():
    """Returns the current School tenant from the active thread context."""
    return getattr(_thread_locals, 'school', None)

def set_current_school(school):
    """Sets the current School tenant in the active thread context."""
    _thread_locals.school = school


class TenantMiddleware(MiddlewareMixin):
    """
    Host-agnostic Multi-Tenant Middleware for 100+ schools.
    
    Resolves the active School tenant via:
      1. Subdomain (e.g. 'greenwood.domain.com' or 'greenwood.localhost:8000')
      2. Custom Domain (e.g. 'portal.greenwoodschool.edu')
      3. URL Path prefix ('/s/<slug>/')
      4. Authenticated User's bound school (request.user.school)
      5. Fallback to default active school
      
    Guarantees strict data isolation: prevents authenticated users from School A
    from viewing or modifying records of School B.
    """

    RESERVED_SUBDOMAINS = {'www', 'app', 'admin', 'api', 'platform', 'mail', 'static', 'media'}

    def process_request(self, request):
        school = None
        host = request.get_host().split(':')[0].lower()

        # 1. Check Custom Domain
        school = School.objects.filter(domain__iexact=host, is_active=True).first()

        # 2. Check Subdomain
        if not school:
            parts = host.split('.')
            if len(parts) >= 2:
                # E.g. 'greenwood.localhost' or 'greenwood.edumanage.com'
                potential_subdomain = parts[0]
                if potential_subdomain not in self.RESERVED_SUBDOMAINS:
                    school = School.objects.filter(slug__iexact=potential_subdomain, is_active=True).first()

        # 3. Check Path Prefix '/s/<slug>/'
        if not school:
            path_segments = [p for p in request.path.split('/') if p]
            if len(path_segments) >= 2 and path_segments[0] == 's':
                slug_candidate = path_segments[1]
                school = School.objects.filter(slug__iexact=slug_candidate, is_active=True).first()

        # 3b. Check Session School Slug (bound via School Admin login or tenant selection)
        if not school and hasattr(request, 'session') and request.session.get('current_school_slug'):
            school = School.objects.filter(slug__iexact=request.session['current_school_slug'], is_active=True).first()

        # 4. Check Authenticated User's Bound School
        user = getattr(request, 'user', None)
        if user and user.is_authenticated and getattr(user, 'school', None):
            user_school = user.school
            if user_school.is_active:
                # Security Check: Cross-Tenant Breach Prevention
                if school and school.id != user_school.id and not user.is_superuser:
                    return HttpResponseForbidden(
                        "<h3>403 Access Denied: Institution Boundary Protection</h3>"
                        "<p>You are logged into another school and cannot access this institution's portal.</p>"
                    )
                school = user_school

        # 5. Fallback to Default / First Active School
        if not school:
            school = School.objects.filter(slug='default', is_active=True).first()
            if not school:
                school = School.objects.filter(is_active=True).first()

        # Attach to request and thread-local
        request.school = school
        set_current_school(school)

    def process_response(self, request, response):
        set_current_school(None)
        return response
