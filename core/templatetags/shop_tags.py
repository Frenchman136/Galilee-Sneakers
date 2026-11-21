from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from catalog.colors import color_hex as _color_hex

register = template.Library()


@register.filter
def money(value, currency=""):
    """320000, 'UGX'  ->  'UGX 320,000' (with a non-breaking space so it never wraps)."""
    try:
        number = int(value)
    except (TypeError, ValueError):
        return ""
    return f"{currency} {number:,}".strip(" ")


@register.filter
def color_hex(name):
    return _color_hex(name)


@register.simple_tag
def pimg(image, sizes="100vw", widths="400,800", css="", eager=False, alt=""):
    """Responsive <img> with srcset, intrinsic size, placeholder colour and fade-in hook.

    Usage: {% pimg product.primary_image sizes="(min-width:1024px) 25vw, 50vw" widths="400,800" %}
    """
    if image is None:
        return mark_safe(f'<div class="img-empty {css}" aria-hidden="true"></div>')
    wanted = [int(w) for w in widths.split(",") if w.strip()]
    srcset = image.srcset(wanted)
    src_w = image.best_width(wanted[0])
    attrs = 'loading="eager" fetchpriority="high"' if eager else 'loading="lazy"'
    return format_html(
        '<img src="{}" srcset="{}" sizes="{}" width="{}" height="{}" alt="{}" class="img-fade {}" '
        '{} decoding="async" style="background-color:{}">',
        image.url(src_w),
        srcset,
        sizes,
        src_w,
        src_w,
        alt or image.alt_text,
        css,
        mark_safe(attrs),
        image.placeholder_color,
    )


@register.simple_tag
def wa_link(number, text=""):
    """https://wa.me/<number>?text=..."""
    from urllib.parse import quote

    if not number:
        return ""
    digits = "".join(ch for ch in number if ch.isdigit())
    return f"https://wa.me/{digits}?text={quote(text)}" if text else f"https://wa.me/{digits}"
