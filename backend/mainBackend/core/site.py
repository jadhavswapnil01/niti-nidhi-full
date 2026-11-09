"""Serves the built authority dashboard (Gov-Admin-Dashboard/dist) at the site root, so one public address
serves everything: the dashboard at /, the API at /api/..., and (through ngrok) the phone line at /ivr/...

Build it with `npm run build` in Gov-Admin-Dashboard; run/start-backend.ps1 does that when the source changed.
For dashboard development the Vite dev server (http://localhost:5173) still works as before.
"""
import mimetypes
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponse
from django.views.decorators.http import require_safe

# Windows can map .js to text/plain in its registry, and browsers refuse module scripts served like that
for _type, _ext in [('text/javascript', '.js'), ('text/css', '.css'), ('image/svg+xml', '.svg'),
                    ('application/manifest+json', '.webmanifest'), ('application/json', '.json')]:
    mimetypes.add_type(_type, _ext)

NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>Dashboard not built</title>
<body style="font-family:system-ui;max-width:40rem;margin:4rem auto;padding:0 1rem">
<h1>The dashboard is not built yet</h1>
<p>In <code>Gov-Admin-Dashboard</code> run <code>npm run build</code>, then reload this page.
<code>run\\start-backend.ps1</code> does this for you.</p></body>"""


def _file(path, cache):
    response = FileResponse(open(path, 'rb'), content_type=mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
    response['Cache-Control'] = cache
    return response


@require_safe
def dashboard(request, path=''):
    root = Path(settings.DASHBOARD_DIST).resolve()
    index = root / 'index.html'
    if not index.is_file():
        return HttpResponse(NOT_BUILT, status=503)
    if path:
        target = (root / path).resolve()
        if target.is_file() and target.is_relative_to(root):
            # file names under assets/ change with every build, so browsers may keep them
            return _file(target, 'public, max-age=31536000, immutable' if path.startswith('assets/') else 'no-cache')
        if Path(path).suffix:  # a missing file (old asset, typo) is a 404, not the app
            raise Http404
    # every page of the app (/login, /zilla-parishad/complaints, ...) is index.html; the app picks the page
    return _file(index, 'no-cache')
