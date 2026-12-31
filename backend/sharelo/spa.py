"""The pages of the site: the landing page at `/` for people who are not signed in (085), and the
app's one page for everything else."""

import re
from dataclasses import dataclass
from html import escape

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.middleware.csrf import get_token
from django.views import View

from accounts.services.access import can_register, guest_ids

APP = "/groups"
PREVIEW = "/landing/preview.png"


@dataclass(frozen=True)
class Page:
    title: str
    description: str


ANY_PAGE = Page(
    "Sharelo",
    "Sharelo shows who paid, who owes whom, and where the money goes. Free, no ads.",
)
# The only pages a search engine may keep (sharelo/headers.py).
PAGES = {
    "/": Page("Sharelo — share expenses without the arguing", ANY_PAGE.description),
    "/privacy": Page(
        "Privacy — Sharelo", "What Sharelo stores, who can read it, and for how long."
    ),
    "/terms": Page("Terms — Sharelo", "What you agree to when you use Sharelo."),
}


def _file(name: str) -> str:
    """Read per request: the files are small and a cache would leak one directory's answer into
    another's (tests, or a rebuild while running)."""
    return (settings.FRONTEND_DIST / name).read_text(encoding="utf-8")


def _with_head(html: str, request) -> str:
    """Title, description and what a messenger shows for a link. The same words for every address
    that is not in PAGES: a join link must not say the group's name."""
    page = PAGES.get(request.path)
    said = page or ANY_PAGE
    origin = request.build_absolute_uri("/").rstrip("/")
    # A private address (a join link holds a key) is not repeated in the page.
    address = origin + (request.path if page else "/")
    tags = [
        ("name", "description", said.description),
        ("property", "og:site_name", "Sharelo"),
        ("property", "og:type", "website"),
        ("property", "og:title", said.title),
        ("property", "og:description", said.description),
        ("property", "og:url", address),
        ("property", "og:image", origin + PREVIEW),
        ("property", "og:image:width", "1200"),
        ("property", "og:image:height", "630"),
        ("name", "twitter:card", "summary_large_image"),
    ]
    head = "".join(
        f'<meta {kind}="{name}" content="{escape(text)}" />' for kind, name, text in tags
    )
    if page:
        head += f'<link rel="canonical" href="{escape(address)}" />'
        html = re.sub(r"<title>.*?</title>", f"<title>{escape(said.title)}</title>", html, count=1)
    return html.replace("</head>", head + "</head>", 1)


def _without(html: str, part: str) -> str:
    """Cuts out `<!--part-->…<!--/part-->`, so that a button nobody may use is never sent."""
    return re.sub(rf"<!--{part}-->.*?<!--/{part}-->", "", html, flags=re.DOTALL)


def _answer(html: str, request) -> HttpResponse:
    response = HttpResponse(_with_head(html, request), content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response


class SpaIndexView(View):
    """The app shell for client-side routes."""

    def get(self, request, *args, **kwargs):
        try:
            html = _file("index.html")
        except FileNotFoundError:
            raise Http404("frontend not built") from None
        return _answer(html, request)


class FrontPageView(View):
    """`/`. Decided here and not in the browser, so that nobody who is signed in ever gets the
    landing page, not even for a moment."""

    def get(self, request, *args, **kwargs):
        if request.user.is_authenticated or guest_ids(request):
            response = HttpResponseRedirect(APP)
            response["Cache-Control"] = "no-store"
            return response
        try:
            html = _file("landing.html")
        except FileNotFoundError:  # a build from before 085, or none
            return SpaIndexView.as_view()(request)
        if not can_register(request):
            html = _without(html, "sign-up")
        if settings.DEMO_OPEN:
            get_token(request)  # sets the cookie that starting a demo needs
        else:
            html = _without(html, "demo")
        return _answer(html, request)
