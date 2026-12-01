import re
from functools import lru_cache
from pathlib import Path

from django import template
from django.conf import settings
from django.utils import timezone
from django.utils.html import format_html
from django.utils.safestring import mark_safe

register = template.Library()
ICON_DIR = Path(settings.BASE_DIR) / "static" / "icons"


@lru_cache(maxsize=128)
def _icon_svg(name):
    path = ICON_DIR / f"{name}.svg"
    if not path.exists():
        return ""
    svg = path.read_text()
    svg = re.sub(r"<!--.*?-->", "", svg, flags=re.S).strip()
    svg = re.sub(r'\s(width|height)="24"', "", svg)
    svg = re.sub(r'class="[^"]*"', 'class="icon" aria-hidden="true" focusable="false"', svg, count=1)
    return re.sub(r"\s+", " ", svg)


@register.simple_tag
def icon(name, extra_class=""):
    svg = _icon_svg(name)
    if extra_class:
        svg = svg.replace('class="icon"', f'class="icon {extra_class}"', 1)
    return mark_safe(svg)


@register.simple_tag
def ring(percent, size=56, stroke=6, label=None):
    """Progress ring as inline SVG (no inline styles, so it works under the strict security policy)."""
    if percent is None:
        return format_html('<span class="ring ring--empty" aria-label="No result yet">–</span>')
    p = max(0, min(100, int(percent)))
    r = (size - stroke) / 2
    c = 2 * 3.14159265 * r
    tone = "good" if p >= 70 else "mid" if p >= 50 else "low"
    return format_html(
        '<span class="ring ring--{tone}" role="img" aria-label="{p} percent">'
        '<svg viewBox="0 0 {s} {s}" width="{s}" height="{s}">'
        '<circle class="ring__track" cx="{h}" cy="{h}" r="{r}" stroke-width="{w}" fill="none"/>'
        '<circle class="ring__value" cx="{h}" cy="{h}" r="{r}" stroke-width="{w}" fill="none" '
        'stroke-dasharray="{d} {c}" transform="rotate(-90 {h} {h})" stroke-linecap="round"/></svg>'
        '<span class="ring__label">{lab}</span></span>',
        tone=tone, p=p, s=size, h=size / 2, r=round(r, 2), w=stroke, d=round(c * p / 100, 2), c=round(c, 2),
        lab=label if label is not None else f"{p}%")


@register.simple_tag
def sparkline(values, width=220, height=56):
    """Trend line of percentages (0-100) across the term, e.g. Mock 1 -> Mock 2 -> Final."""
    vals = [v for v in values if v is not None]
    if len(vals) < 2:
        return ""
    pad = 6
    step = (width - 2 * pad) / (len(vals) - 1)
    pts = [(pad + i * step, pad + (100 - v) / 100 * (height - 2 * pad)) for i, v in enumerate(vals)]
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    dots = "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5"/>' for x, y in pts)
    up = vals[-1] >= vals[0]
    return mark_safe(
        f'<svg class="spark spark--{"up" if up else "down"}" viewBox="0 0 {width} {height}" width="{width}" '
        f'height="{height}" role="img" aria-label="Trend from {vals[0]}% to {vals[-1]}%">'
        f'<polyline points="{poly}" fill="none" stroke-width="2.5" stroke-linejoin="round" '
        f'stroke-linecap="round"/>{dots}</svg>')


@register.simple_tag
def avatar(user, size="md"):
    return format_html('<span class="avatar avatar--{}" aria-hidden="true">{}</span>', size,
                       getattr(user, "initials", "?"))


@register.filter
def filesize(n):
    n = n or 0
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


@register.filter
def due_label(dt):
    if not dt:
        return ""
    now = timezone.now()
    delta = dt - now
    local = timezone.localtime(dt)
    if delta.total_seconds() < 0:
        return f"Was due {local:%a %d %b}"
    days = delta.days
    if days == 0:
        return f"Due today {local:%H:%M}"
    if days == 1:
        return f"Due tomorrow {local:%H:%M}"
    if days < 7:
        return f"Due {local:%A %H:%M}"
    return f"Due {local:%d %b}"


@register.filter
def get_item(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None
