from schools.models import Membership, School, Status


class CurrentSchoolMiddleware:
    """Works out which school the signed-in person is looking at (people can belong to several, e.g. a
    guardian with children at two schools) and their roles there."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.school = None
        request.roles = set()
        request.schools = []
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            mems = list(Membership.objects.filter(user=user, status=Status.ACTIVE, school__is_active=True)
                        .select_related("school"))
            schools = {}
            for m in mems:
                schools.setdefault(m.school_id, m.school)
            request.schools = sorted(schools.values(), key=lambda s: s.name)
            sid = request.session.get("school_id")
            if sid not in schools and schools:
                sid = request.schools[0].pk
                request.session["school_id"] = sid
            if sid in schools:
                request.school = schools[sid]
                request.roles = {m.role for m in mems if m.school_id == sid}
        return self.get_response(request)


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=(self)")
        response.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
            "script-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; "
            "form-action 'self'; base-uri 'self'; object-src 'none'")
        return response
