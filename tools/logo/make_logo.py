"""NitiNidhi logo: every size and format from one geometry.

The mark: a navy square holding a white "N" drawn as one rising path (up, across, up again) that ends at a saffron
dot, a route that reaches its goal. Drawn with Pillow at 4x and scaled down, so edges stay smooth at every size.

    python tools/logo/make_logo.py --preview OUT_DIR   # only a preview sheet to look at
    python tools/logo/make_logo.py --install           # write it into the app, the Android build and the dashboard
"""
import argparse
import io
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / 'niti-nidhi-app' / 'Nitinidhi'
RES = APP / 'android' / 'app' / 'src' / 'main' / 'res'
DASH = ROOT / 'Gov-Admin-Dashboard'
BACKEND = ROOT / 'backend' / 'mainBackend'

NAVY = (30, 58, 138)       # app primary #1E3A8A
NAVY_DEEP = (23, 37, 84)   # #172554
SAFFRON = (249, 115, 22)   # #F97316, the dashboard's accent
WHITE = (255, 255, 255)

# the mark inside a unit box (0..1): path points, stroke width, dot
PATH = [(0.30, 0.72), (0.30, 0.28), (0.70, 0.72), (0.70, 0.43)]
STROKE = 0.115
DOT = (0.70, 0.245, 0.072)  # centre x, centre y, radius
SS = 4  # supersampling


def _mark(draw, box, scale, path_colour, dot_colour):
    """Draw the mark into the square box (x, y, size) at supersampled scale."""
    x0, y0, size = box
    pts = [((x0 + px * size) * scale, (y0 + py * size) * scale) for px, py in PATH]
    r = STROKE * size * scale / 2
    # each stretch as an exact band, with a circle at every point: round ends and round corners, no seams
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        length = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
        nx, ny = -(by - ay) / length * r, (bx - ax) / length * r
        draw.polygon([(ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny)], fill=path_colour)
    for px, py in pts:
        draw.ellipse([px - r, py - r, px + r, py + r], fill=path_colour)
    cx, cy, cr = DOT
    cx, cy, cr = (x0 + cx * size) * scale, (y0 + cy * size) * scale, cr * size * scale
    draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=dot_colour)


def render(size, *, bg=NAVY, rounded=0.0, mark_scale=1.0, path_colour=WHITE, dot_colour=SAFFRON, transparent=False):
    """One square image. rounded: corner radius as a share of the size (0 = full square, for iOS and launchers that
    cut their own shape). mark_scale shrinks the mark into the middle (adaptive icons keep a safe zone)."""
    big = size * SS
    img = Image.new('RGBA', (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if not transparent:
        if rounded:
            d.rounded_rectangle([0, 0, big - 1, big - 1], radius=round(rounded * big), fill=bg + (255,))
        else:
            d.rectangle([0, 0, big, big], fill=bg + (255,))
    inner = size * mark_scale
    off = (size - inner) / 2
    _mark(d, (off, off, inner), SS, path_colour + (255,), dot_colour + (255,))
    return img.resize((size, size), Image.LANCZOS)


def svg(rounded=0.22, size=512):
    pts = ' '.join(f'{px * size:.1f},{py * size:.1f}' for px, py in PATH)
    cx, cy, cr = DOT
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" role="img" aria-label="NitiNidhi">'
            f'<rect width="{size}" height="{size}" rx="{rounded * size:.0f}" fill="#1E3A8A"/>'
            f'<polyline points="{pts}" fill="none" stroke="#FFFFFF" stroke-width="{STROKE * size:.1f}" '
            f'stroke-linecap="round" stroke-linejoin="round"/>'
            f'<circle cx="{cx * size:.1f}" cy="{cy * size:.1f}" r="{cr * size:.1f}" fill="#F97316"/></svg>\n')


# ---------------------------------------------------------------- outputs
def icon(size=1024):  # iOS / store icon: full square, the system rounds it
    return render(size)


def adaptive_foreground(size=1024):  # Android keeps the middle 66%; the mark sits in it
    return render(size, transparent=True, mark_scale=0.62)


def adaptive_background(size=1024):
    return render(size, transparent=False, mark_scale=0.0001, path_colour=NAVY, dot_colour=NAVY)


def monochrome(size=1024):  # themed icons (Android 13+): the system colours this silhouette
    return render(size, transparent=True, mark_scale=0.62, dot_colour=WHITE)


def notification(size=96):  # status bar: white silhouette on nothing
    return render(size, transparent=True, mark_scale=1.15, dot_colour=WHITE)


def splash(size=1024):  # centred on the splash background
    return render(size, rounded=0.22, mark_scale=1.0)


def legacy(size, round_icon=False):  # launchers without adaptive icons
    img = render(size, rounded=0.5 if round_icon else 0.18, mark_scale=0.92)
    return img


def preview(out):
    out.mkdir(parents=True, exist_ok=True)
    W, H = 1500, 760
    sheet = Image.new('RGB', (W, H), (243, 244, 246))
    d = ImageDraw.Draw(sheet)
    d.rectangle([W // 2, 0, W, H], fill=(17, 24, 39))
    x = 40
    for s in (256, 128, 64, 48, 32):
        img = render(s, rounded=0.22)
        sheet.paste(img, (x, 60), img)
        dark = render(s, rounded=0.22)
        sheet.paste(dark, (W // 2 + x, 60), dark)
        x += s + 28
    # Android adaptive icon in a circle mask, monochrome, notification
    fg = Image.alpha_composite(adaptive_background(256), adaptive_foreground(256))
    mask = Image.new('L', (256, 256), 0)
    ImageDraw.Draw(mask).ellipse([0, 0, 255, 255], fill=255)
    sheet.paste(fg, (40, 400), mask)
    mono = monochrome(256)
    tile = Image.new('RGBA', (256, 256), (0, 0, 0, 0))
    ImageDraw.Draw(tile).ellipse([0, 0, 255, 255], fill=(214, 227, 255, 255))
    ink = Image.new('RGBA', (256, 256), (40, 60, 110, 255))
    tile.paste(ink, (0, 0), mono)
    sheet.paste(tile, (330, 400), tile)
    n = notification(96)
    sheet.paste(n, (W // 2 + 60, 460), n)
    nn = notification(48)
    sheet.paste(nn, (W // 2 + 190, 484), nn)
    sp = splash(256)
    sheet.paste(sp, (W // 2 + 300, 400), sp)
    path = out / 'logo-preview.png'
    sheet.save(path)
    (out / 'logo.svg').write_text(svg(), encoding='utf-8')
    return path


DENSITY = {'mdpi': 1, 'hdpi': 1.5, 'xhdpi': 2, 'xxhdpi': 3, 'xxxhdpi': 4}


def _webp(img, path):
    img.save(path, 'WEBP', lossless=True, quality=100, method=6)


def install():
    written = []

    def put(img, path, fmt=None):
        path.parent.mkdir(parents=True, exist_ok=True)
        if fmt == 'webp':
            _webp(img, path)
        else:
            img.save(path)
        written.append(path.relative_to(ROOT))

    images = APP / 'assets' / 'images'
    put(icon(), images / 'icon.png')
    put(adaptive_foreground(), images / 'android-icon-foreground.png')
    put(adaptive_background(), images / 'android-icon-background.png')
    put(monochrome(), images / 'android-icon-monochrome.png')
    put(splash(), images / 'splash-icon.png')
    put(render(196, rounded=0.22), images / 'favicon.png')
    put(render(512, rounded=0.22), images / 'logo.png')  # shown inside the app (header, sign-in)
    put(notification(96), images / 'notification-icon.png')

    if RES.exists():  # the committed Android project (expo prebuild output) is built directly
        for name, k in DENSITY.items():
            launcher, adaptive = round(48 * k), round(108 * k)
            put(legacy(launcher), RES / f'mipmap-{name}' / 'ic_launcher.webp', 'webp')
            put(legacy(launcher, round_icon=True), RES / f'mipmap-{name}' / 'ic_launcher_round.webp', 'webp')
            put(adaptive_foreground(adaptive), RES / f'mipmap-{name}' / 'ic_launcher_foreground.webp', 'webp')
            put(adaptive_background(adaptive), RES / f'mipmap-{name}' / 'ic_launcher_background.webp', 'webp')
            put(monochrome(adaptive), RES / f'mipmap-{name}' / 'ic_launcher_monochrome.webp', 'webp')
            put(splash(round(200 * k)), RES / f'drawable-{name}' / 'splashscreen_logo.png')
            put(notification(round(24 * k)), RES / f'drawable-{name}' / 'notification_icon.png')

    put(render(512, rounded=0.22), DASH / 'public' / 'logo.png')
    (DASH / 'public' / 'logo.svg').write_text(svg(), encoding='utf-8')
    written.append((DASH / 'public' / 'logo.svg').relative_to(ROOT))
    buf = io.BytesIO()
    render(256, rounded=0.22).save(buf, format='ICO', sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (256, 256)])
    (DASH / 'public' / 'favicon.ico').write_bytes(buf.getvalue())
    written.append((DASH / 'public' / 'favicon.ico').relative_to(ROOT))
    put(render(256, rounded=0.22), BACKEND / 'core' / 'static' / 'core' / 'logo.png')  # certificates, verify page
    return written


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--preview', type=Path)
    ap.add_argument('--install', action='store_true')
    a = ap.parse_args()
    if a.preview:
        print(preview(a.preview))
    if a.install:
        for p in install():
            print(p)
