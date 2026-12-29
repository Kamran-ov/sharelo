"""`/demo/api/…` is the same API inside the visitor's demo (085). Before the session middleware."""

from django.conf import settings
from django.contrib.auth.models import User
from django.http import HttpResponse, JsonResponse

from accounts.api.errors import STATUS, api_not_found, error_body
from accounts.services.access import sign_up_open
from ledger.errors import LedgerError
from sharelo.demo import demos, household, rules, schemas

PREFIX = "/demo"
API = PREFIX + "/api/"
START = "/api/demo/start"


def _refusal(code: str, detail: str) -> JsonResponse:
    return JsonResponse(error_body(code, detail), status=STATUS[code])


class DemoMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.demo = None
        # Only the start is outside a demo and still belongs to it.
        request.starts_demo = False
        if not request.path_info.startswith(API):
            return self.get_response(request)
        request.path_info = request.path_info.removeprefix(PREFIX)
        request.path = request.path.removeprefix(PREFIX)
        # Whoever is signed in to the real app is nobody here, and their session is not touched.
        request.COOKIES.pop(settings.SESSION_COOKIE_NAME, None)
        if request.path_info == START:
            request.starts_demo = True
            return self.get_response(request)
        demo = demos.find(request.COOKIES.get(demos.COOKIE))
        if demo is None:
            return _refusal("demo_ended", "This demo has ended.")
        # Asked here: the switch is in the real tables.
        request.sign_up_open = sign_up_open()
        with schemas.inside(demo.schema):
            request.demo = demo
            response = self.get_response(request)
            if response.streaming:
                response = _finished(response)
        return response

    def process_view(self, request, view, args, kwargs):
        if request.demo is None:
            return None
        user = User.objects.select_related("profile").get(username=household.VISITOR)
        # Replaces the lazy one of AuthenticationMiddleware, which would ask the session.
        request.user = user
        route = request.resolver_match.route.removeprefix("api/")
        if view is api_not_found:
            return None
        try:
            rules.check(request.method, route, kwargs, user.profile.id)
        except LedgerError as refused:
            return _refusal(refused.code, str(refused.message))
        return None


def _finished(response) -> HttpResponse:
    """An answer that is still being written reads the database after the middleware: inside it
    would be the demo's, after it the real one."""
    whole = HttpResponse(b"".join(response.streaming_content), status=response.status_code)
    for name, value in response.items():
        whole[name] = value
    whole.cookies = response.cookies
    # Not response.close(): that says the request is over, and Django closes the connection.
    whole._resource_closers.extend(response._resource_closers)
    return whole
