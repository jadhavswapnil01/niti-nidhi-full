"""Private files citizens send (complaint photos, resumes), reached through signed links that expire.

The dashboard shows photos in <img> tags and opens resumes in a viewer or a new tab; neither sends the officer's
login header. So the API hands out links like /api/files/<signed name>/ instead of the file's /media/ address: the
signature proves the server made the link (nobody can make one for another file), and it stops working after
LINK_HOURS. Images and PDFs open in place (inline, and the dashboard may show them in a frame); other files download.
"""
import mimetypes
from pathlib import Path

from django.conf import settings
from django.core import signing
from django.http import FileResponse, Http404
from django.views.decorators.clickjacking import xframe_options_sameorigin

SALT = 'nitinidhi-private-files'
LINK_HOURS = 12


def content_type(name):
    return mimetypes.guess_type(str(name))[0] or 'application/octet-stream'


def sign(name):
    return signing.dumps(str(name), salt=SALT, compress=True)


def url_for(request, field_file):
    """Absolute signed link for a stored file (None when there is no file)."""
    if not field_file or not getattr(field_file, 'name', ''):
        return None
    path = f'/api/files/{sign(field_file.name)}/'
    return request.build_absolute_uri(path) if request is not None else path


@xframe_options_sameorigin
def serve(request, token):
    try:
        name = signing.loads(token, salt=SALT, max_age=LINK_HOURS * 3600)
    except signing.BadSignature:  # also expired
        raise Http404('This link is not valid any more. Open the page again for a new one.')
    root = Path(settings.MEDIA_ROOT).resolve()
    path = (root / name).resolve()
    if root not in path.parents or not path.is_file():
        raise Http404('File not found.')
    ctype = content_type(path.name)
    inline = ctype.startswith('image/') or ctype == 'application/pdf'
    response = FileResponse(open(path, 'rb'), content_type=ctype, as_attachment=not inline, filename=path.name)
    response['Cache-Control'] = 'private, max-age=3600'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
