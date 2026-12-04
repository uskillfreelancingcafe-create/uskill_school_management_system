import re
import time
import threading
import urllib.parse
from django.conf import settings
from django.contrib.sessions.middleware import SessionMiddleware
from django.contrib.sessions.backends.base import UpdateError
from django.contrib.sessions.exceptions import SessionInterrupted
from django.http import HttpResponseForbidden
from django.http.response import HttpResponseRedirectBase
from django.utils.deprecation import MiddlewareMixin
from django.utils.http import http_date
from django.utils.cache import patch_vary_headers
from .models import School

_thread_locals = threading.local()

def get_current_school():
    """Returns the current School tenant from the active thread context."""
    return getattr(_thread_locals, 'school', None)

def set_current_school(school):
    """Sets the current School tenant in the active thread context."""
    _thread_locals.school = school


class MultiTabSessionMiddleware(SessionMiddleware):
    """
    Enables multiple independent user sessions across different tabs on the same browser.

    Mechanisms:
      1. Tab Isolation: If a request carries a 'tab' identifier (via GET, POST, or X-Tab-ID header),
         its session and CSRF cookies are scoped to that tab:
         'sessionid_<tab>' and 'csrftoken_<tab>'.
      2. Redirect Preservation: Internal HTTP redirects automatically preserve the 'tab' parameter.
      3. Backward Compatibility: Requests without a 'tab' parameter gracefully fall back to
         standard 'sessionid' and 'csrftoken'.
    """

    TAB_PARAM = 'tab'
    TAB_RE = re.compile(r'^[a-zA-Z0-9_\-]{1,32}$')

    def process_request(self, request):
        tab_id = (
            request.GET.get(self.TAB_PARAM)
            or request.POST.get(self.TAB_PARAM)
            or request.headers.get('X-Tab-ID')
        )
        if tab_id and not self.TAB_RE.match(tab_id):
            tab_id = None

        request._tab_id_from_referer = False

        # Fallback to Referer header if tab is missing from current request parameters:
        # Handles cases where JavaScript (e.g. dropdown onchange, location.href)
        # navigated without appending ?tab=..., but the originating page was on this tab.
        if not tab_id and request.headers.get('Referer'):
            try:
                ref = request.headers.get('Referer')
                parsed_ref = urllib.parse.urlparse(ref)
                ref_host = parsed_ref.netloc.split(':')[0].lower()
                cur_host = request.get_host().split(':')[0].lower()
                if not ref_host or ref_host == cur_host:
                    ref_query = urllib.parse.parse_qs(parsed_ref.query)
                    ref_tab = ref_query.get(self.TAB_PARAM, [None])[0]
                    if ref_tab and self.TAB_RE.match(ref_tab):
                        tab_cookie_name = f"{settings.SESSION_COOKIE_NAME}_{ref_tab}"
                        if tab_cookie_name in request.COOKIES:
                            tab_id = ref_tab
                            request._tab_id_from_referer = True
            except Exception:
                pass

        if tab_id and self.TAB_RE.match(tab_id):
            request.tab_id = tab_id
            session_cookie_name = f"{settings.SESSION_COOKIE_NAME}_{tab_id}"
            csrf_cookie_name = f"{settings.CSRF_COOKIE_NAME}_{tab_id}"
            if csrf_cookie_name in request.COOKIES:
                request.COOKIES[settings.CSRF_COOKIE_NAME] = request.COOKIES[csrf_cookie_name]
        else:
            request.tab_id = None
            session_cookie_name = settings.SESSION_COOKIE_NAME
            csrf_cookie_name = settings.CSRF_COOKIE_NAME

        request.session_cookie_name = session_cookie_name
        request.csrf_cookie_name = csrf_cookie_name

        session_key = request.COOKIES.get(session_cookie_name)
        if not session_key and tab_id:
            # Fork from parent tab ONLY when explicitly requested via from_tab or parent_tab
            from_tab = request.GET.get('from_tab') or request.GET.get('parent_tab')
            if from_tab:
                parent_cookie = f"{settings.SESSION_COOKIE_NAME}_{from_tab}"
                source_key = (
                    request.COOKIES.get(parent_cookie)
                    or request.COOKIES.get(settings.SESSION_COOKIE_NAME)
                )
                if source_key:
                    source_session = self.SessionStore(source_key)
                    if not source_session.is_empty():
                        forked_session = self.SessionStore()
                        for k, v in source_session.items():
                            forked_session[k] = v
                        forked_session.save()
                        request.session = forked_session
                        request.session.modified = True
                        request._tab_session_forked = True
                        return

        request.session = self.SessionStore(session_key)

    def process_response(self, request, response):
        try:
            accessed = request.session.accessed
            modified = request.session.modified
            empty = request.session.is_empty()
        except AttributeError:
            return response

        cookie_name = getattr(request, 'session_cookie_name', settings.SESSION_COOKIE_NAME)
        csrf_cookie_name = getattr(request, 'csrf_cookie_name', settings.CSRF_COOKIE_NAME)

        need_vary_cookie = False
        if empty:
            if cookie_name in request.COOKIES:
                response.delete_cookie(
                    cookie_name,
                    path=settings.SESSION_COOKIE_PATH,
                    domain=settings.SESSION_COOKIE_DOMAIN,
                    samesite=settings.SESSION_COOKIE_SAMESITE,
                )
                need_vary_cookie = True
            if settings.SESSION_COOKIE_NAME in request.COOKIES and cookie_name != settings.SESSION_COOKIE_NAME:
                response.delete_cookie(
                    settings.SESSION_COOKIE_NAME,
                    path=settings.SESSION_COOKIE_PATH,
                    domain=settings.SESSION_COOKIE_DOMAIN,
                    samesite=settings.SESSION_COOKIE_SAMESITE,
                )
                need_vary_cookie = True
        else:
            need_vary_cookie = accessed
            if (modified or settings.SESSION_SAVE_EVERY_REQUEST or getattr(request, '_tab_session_forked', False)) and not empty:
                if request.session.get_expire_at_browser_close():
                    max_age = None
                    expires = None
                else:
                    max_age = request.session.get_expiry_age()
                    expires_time = time.time() + max_age
                    expires = http_date(expires_time)
                if response.status_code < 500:
                    try:
                        request.session.save()
                    except UpdateError:
                        raise SessionInterrupted(
                            "The request's session was deleted before the "
                            "request completed. The user may have logged "
                            "out in a concurrent request, for example."
                        )
                    response.set_cookie(
                        cookie_name,
                        request.session.session_key,
                        max_age=max_age,
                        expires=expires,
                        domain=settings.SESSION_COOKIE_DOMAIN,
                        path=settings.SESSION_COOKIE_PATH,
                        secure=settings.SESSION_COOKIE_SECURE or None,
                        httponly=settings.SESSION_COOKIE_HTTPONLY or None,
                        samesite=settings.SESSION_COOKIE_SAMESITE,
                    )
                    need_vary_cookie = True

        # Synchronize tab-scoped CSRF cookie if standard CSRF cookie was set on response
        if getattr(request, 'tab_id', None) and settings.CSRF_COOKIE_NAME in response.cookies:
            csrf_cookie_val = response.cookies[settings.CSRF_COOKIE_NAME].value
            response.set_cookie(
                csrf_cookie_name,
                csrf_cookie_val,
                max_age=settings.CSRF_COOKIE_AGE,
                domain=settings.CSRF_COOKIE_DOMAIN,
                path=settings.CSRF_COOKIE_PATH,
                secure=settings.CSRF_COOKIE_SECURE or None,
                httponly=settings.CSRF_COOKIE_HTTPONLY or None,
                samesite=settings.CSRF_COOKIE_SAMESITE,
            )

        # Automatically preserve tab parameter on internal redirects
        if isinstance(response, HttpResponseRedirectBase):
            tab_id = getattr(request, 'tab_id', None)
            if tab_id and response.has_header('Location'):
                loc = response['Location']
                is_internal = False
                parsed = urllib.parse.urlparse(loc)
                if loc.startswith('/') and not loc.startswith('//'):
                    is_internal = True
                elif parsed.netloc:
                    loc_host = parsed.netloc.split(':')[0].lower()
                    cur_host = request.get_host().split(':')[0].lower()
                    if loc_host == cur_host:
                        is_internal = True

                if is_internal:
                    query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
                    if self.TAB_PARAM not in query:
                        query[self.TAB_PARAM] = [tab_id]
                    school_param = request.GET.get('school')
                    if school_param and 'school' not in query:
                        query['school'] = [school_param]
                    new_query = urllib.parse.urlencode(query, doseq=True)
                    response['Location'] = urllib.parse.urlunparse(parsed._replace(query=new_query))

        if need_vary_cookie:
            patch_vary_headers(response, ("Cookie",))
        return response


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
        path = request.path
        school = None
        host = request.get_host().split(':')[0].lower()

        # 1. Check Custom Domain
        is_custom_domain = False
        school = School.objects.filter(domain__iexact=host, is_active=True).first()
        if school:
            is_custom_domain = True

        # 2. Check Subdomain
        has_subdomain = False
        if not school:
            parts = host.split('.')
            if len(parts) >= 2:
                # E.g. 'greenwood.localhost' or 'greenwood.edumanage.com'
                potential_subdomain = parts[0]
                if potential_subdomain not in self.RESERVED_SUBDOMAINS:
                    school = School.objects.filter(slug__iexact=potential_subdomain, is_active=True).first()
                    if school:
                        has_subdomain = True

        # 3. Check Path Prefix '/s/<slug>/'
        path_segments = [p for p in path.split('/') if p]
        is_path_prefix = False
        if not school:
            if len(path_segments) >= 2 and path_segments[0] == 's':
                slug_candidate = path_segments[1]
                path_school = School.objects.filter(slug__iexact=slug_candidate, is_active=True).first()
                if path_school:
                    school = path_school
                    is_path_prefix = True

        # 3b. Check Query Parameter '?school=<slug>'
        is_query_tenant = False
        if not school:
            query_school_slug = request.GET.get('school')
            if query_school_slug:
                query_school = School.objects.filter(slug__iexact=query_school_slug, is_active=True).first()
                if query_school:
                    school = query_school
                    is_query_tenant = True

        is_scoped_tenant = is_custom_domain or has_subdomain or is_path_prefix or is_query_tenant
        session = getattr(request, 'session', None)
        active_logins = session.get('active_school_logins', {}) if session else {}
        user = getattr(request, 'user', None)

        # Multi-Tenant Session: Auto-seed active_school_logins for authenticated user if empty
        if user and user.is_authenticated and not active_logins and session:
            u_school = getattr(user, 'school', None)
            u_slug = u_school.slug if u_school else ('platform' if user.is_superuser else 'default')
            u_name = u_school.name if u_school else ('Platform Control' if user.is_superuser else 'School')
            u_role = session.get('login_role', 'school_admin' if not user.is_superuser else 'website_admin')
            active_logins = {
                u_slug: {
                    'user_id': user.id,
                    'username': user.username,
                    'school_name': u_name,
                    'school_slug': u_slug,
                    'role': u_role,
                    'role_display': u_role.replace('_', ' ').title(),
                    'full_name': user.get_full_name() or user.username,
                }
            }
            session['active_school_logins'] = active_logins

        # If the request is for a platform route (/platform/...)
        if path.startswith('/platform/'):
            if 'platform' in active_logins:
                plat_id = active_logins['platform']['user_id']
                if not user or not user.is_authenticated or user.id != plat_id:
                    from accounts.models import User
                    p_user = User.objects.filter(id=plat_id, is_active=True, is_superuser=True).first()
                    if p_user:
                        request.user = p_user
                        user = p_user
                        if session:
                            session['login_role'] = 'website_admin'

        # If school was resolved from URL/query and user is logged into that school in multi-school session
        if school and user and user.is_authenticated:
            if school.slug in active_logins:
                s_login = active_logins[school.slug]
                s_user_id = s_login.get('user_id')
                if s_user_id and user.id != s_user_id:
                    from accounts.models import User
                    t_user = User.objects.filter(id=s_user_id, is_active=True).first()
                    if t_user:
                        request.user = t_user
                        user = t_user
                if session:
                    session['login_role'] = s_login.get('role', 'school_admin')
                    session['current_school_slug'] = school.slug
            elif is_scoped_tenant and session:
                if user.is_superuser and request.session.get('login_role') == 'school_admin':
                    session['current_school_slug'] = school.slug

        # 4. Handle Authenticated User's Bound School
        if user and user.is_authenticated:
            user_school = getattr(user, 'school', None)
            # If the URL is NOT scoped to a specific school (e.g. generic /dashboard/, /portal/, /finance/),
            # check active session school or fall back to user's bound school.
            if not is_scoped_tenant:
                if not user.is_superuser and user_school and user_school.is_active:
                    # Regular school users (teachers, school admins, students) are STRICTLY bound to their own school!
                    school = user_school
                    if session:
                        session['current_school_slug'] = user_school.slug
                elif session and session.get('current_school_slug'):
                    curr_slug = session['current_school_slug']
                    s_obj = School.objects.filter(slug__iexact=curr_slug, is_active=True).first()
                    if s_obj:
                        school = s_obj
                        if curr_slug in active_logins:
                            curr_user_id = active_logins[curr_slug].get('user_id')
                            if curr_user_id and user.id != curr_user_id:
                                from accounts.models import User
                                c_user = User.objects.filter(id=curr_user_id, is_active=True).first()
                                if c_user:
                                    request.user = c_user
                                    user = c_user
                if not school and user_school and user_school.is_active:
                    school = user_school
                    if session and not user.is_superuser:
                        session['current_school_slug'] = user_school.slug
            else:
                # The URL is scoped to a specific school (custom domain, subdomain or /s/<slug>/)
                if school and not user.is_superuser:
                    # Check if user has authenticated access to this school
                    has_access = (
                        (user_school and user_school.id == school.id)
                        or (school.slug in active_logins)
                    )
                    if not has_access:
                        # Allow public, informational, and auth entry paths without 403 blocks:
                        # e.g. /s/<slug>/ (home), /s/<slug>/home/, /s/<slug>/login/, /login/, /logout/, /register-school/
                        if is_path_prefix:
                            remaining_segments = path_segments[2:]
                            is_public_or_auth = (
                                not remaining_segments
                                or (len(remaining_segments) == 1 and remaining_segments[0] in ('home', 'login'))
                            )
                        else:
                            is_public_or_auth = (
                                not path_segments
                                or (len(path_segments) == 1 and path_segments[0] in ('home', 'login', 'logout', 'register-school', 'schools'))
                            )

                        if any(path.startswith(p) for p in ('/login/', '/logout/', '/static/', '/media/')):
                            is_public_or_auth = True

                        if not is_public_or_auth:
                            # Private portal route cross-tenant breach (e.g. /dashboard/, /portal/, /students/, etc.)
                            user_school_name = user_school.name if user_school else "another school"
                            user_school_slug = user_school.slug if user_school else ""
                            return HttpResponseForbidden(
                                f"<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"UTF-8\">"
                                f"<meta name=\"viewport\" content=\"width=device-width, initial-scale=1.0\">"
                                f"<title>Institution Boundary Protection - uSkill</title>"
                                f"<link href=\"https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css\" rel=\"stylesheet\">"
                                f"<link href=\"https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css\" rel=\"stylesheet\">"
                                f"</head><body class=\"bg-light d-flex align-items-center justify-content-center\" style=\"min-height: 100vh;\">"
                                f"<div class=\"container\"><div class=\"row justify-content-center\"><div class=\"col-md-7 col-lg-6\">"
                                f"<div class=\"card border-0 shadow-lg rounded-4 p-4 p-md-5 text-center bg-white\">"
                                f"<div class=\"mb-3\"><span class=\"badge bg-danger-subtle text-danger p-3 rounded-circle fs-1\"><i class=\"bi bi-shield-lock-fill\"></i></span></div>"
                                f"<h3 class=\"fw-bold text-dark mb-2\">Institution Boundary Protection</h3>"
                                f"<p class=\"text-muted mb-4\">You are logged into <strong>{user_school_name}</strong> and have not authenticated for <strong>{school.name}</strong>'s private institutional portal.</p>"
                                f"<div class=\"d-grid gap-2\">"
                                + (f"<a href=\"/s/{user_school_slug}/dashboard/\" class=\"btn btn-primary rounded-pill py-2 fw-semibold\"><i class=\"bi bi-arrow-right-circle me-1\"></i> Go to My School Portal ({user_school_name})</a>" if user_school_slug else "")
                                + f"<a href=\"/s/{school.slug}/login/\" class=\"btn btn-outline-primary rounded-pill py-2 fw-semibold\"><i class=\"bi bi-key me-1\"></i> Sign In to {school.name} (Add to Session)</a>"
                                f"<a href=\"/s/{school.slug}/\" class=\"btn btn-light border rounded-pill py-2\"><i class=\"bi bi-globe me-1\"></i> View {school.name} Public Website</a>"
                                f"<form method=\"post\" action=\"/logout/\" class=\"d-inline w-100\"><input type=\"hidden\" name=\"csrfmiddlewaretoken\" value=\"{request.COOKIES.get('csrftoken', '')}\">"
                                f"<button type=\"submit\" class=\"btn btn-outline-danger rounded-pill py-2 w-100\"><i class=\"bi bi-box-arrow-right me-1\"></i> Sign Out to Switch Account</button></form>"
                                f"</div></div></div></div></div></body></html>"
                            )
                        # For allowed public pages, let request.school remain the target school so they see that school's public website
        else:
            # For unauthenticated visitors on a scoped tenant URL or superuser with explicit selection
            if is_scoped_tenant and not school and hasattr(request, 'session') and request.session.get('current_school_slug'):
                school = School.objects.filter(slug__iexact=request.session['current_school_slug'], is_active=True).first()

        # 5. Fallback to Default / First Active School
        # STRICT RULE: ONLY apply fallback for authenticated regular school users who lack an explicit school assignment.
        # NEVER apply fallback to unauthenticated visitors or superusers in platform mode.
        # Unauthenticated requests on generic paths (/, /login/, /dashboard/) must have request.school = None
        # so the public SaaS platform pages remain strictly unbranded by any single client school.
        if not school and user and user.is_authenticated and not user.is_superuser:
            school = getattr(user, 'school', None)
            if not school:
                school = School.objects.filter(slug='default', is_active=True).first()
                if not school:
                    school = School.objects.filter(is_active=True).first()

        # Attach to request and thread-local
        request.school = school
        request._has_subdomain_scope = has_subdomain
        request._is_scoped_tenant = is_scoped_tenant
        set_current_school(school)

    def process_response(self, request, response):
        set_current_school(None)
        return response
