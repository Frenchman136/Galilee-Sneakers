"""Photo pipeline: one upload -> a tidy square crop in five WebP sizes + a stored source for re-cropping.

Matches section 15 of the pseudocode:
  - EXIF rotation fixed, all metadata removed (the re-encode drops it)
  - refuses files that are too small, too heavy or not jpg/png/webp
  - square crop around a focus point (admin can re-crop later)
  - sizes 200/400/800/1200/1600 px, never upscaled
  - a tiny average colour of the photo's edges, used as the loading placeholder
"""
import io

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from PIL import Image, ImageOps

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
SOURCE_MAX_SIDE = 2400


def open_upload(fileobj):
    """Validate an uploaded file and return a normalised RGB PIL image (rotated upright)."""
    size = getattr(fileobj, "size", None)
    if size is not None and size > settings.IMAGE_MAX_BYTES:
        raise ValidationError(f"This photo is {size / 1_048_576:.1f} MB. Please keep it under {settings.IMAGE_MAX_BYTES // 1_048_576} MB.")
    try:
        fileobj.seek(0)
        probe = Image.open(fileobj)
        probe.verify()
        fileobj.seek(0)
        img = Image.open(fileobj)
        fmt = img.format
        img.load()
    except Exception as exc:  # noqa: BLE001
        raise ValidationError("That file is not a photo we can read. Use a JPG, PNG or WebP.") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ValidationError("Use a JPG, PNG or WebP photo.")
    img = ImageOps.exif_transpose(img)
    if img.width < settings.IMAGE_MIN_WIDTH or img.height < settings.IMAGE_MIN_WIDTH:
        raise ValidationError(
            f"This photo is {img.width}x{img.height}px. Please upload one at least "
            f"{settings.IMAGE_MIN_WIDTH}px wide and tall - take it closer to a window and hold the phone steady."
        )
    return _to_rgb(img)


def _to_rgb(img):
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        background = Image.new("RGB", rgba.size, (255, 255, 255))
        background.paste(rgba, mask=rgba.split()[-1])
        return background
    return img.convert("RGB")


def limit_source(img):
    longest = max(img.size)
    if longest <= SOURCE_MAX_SIDE:
        return img
    ratio = SOURCE_MAX_SIDE / longest
    return img.resize((round(img.width * ratio), round(img.height * ratio)), Image.LANCZOS)


def square_crop(img, focus_x=50, focus_y=50, zoom=100):
    """Largest square around the focus point (percentages), tightened by zoom (100 = whole short side)."""
    width, height = img.size
    side = min(width, height) / max(zoom, 100) * 100
    cx, cy = focus_x / 100 * width, focus_y / 100 * height
    left = min(max(cx - side / 2, 0), width - side)
    top = min(max(cy - side / 2, 0), height - side)
    return img.crop((round(left), round(top), round(left + side), round(top + side)))


def edge_color(img):
    """Average colour of the picture's border: the background, which is what a placeholder should match."""
    thumb = img.resize((24, 24), Image.BILINEAR)
    px = thumb.load()
    edge = [px[x, y] for x in range(24) for y in (0, 23)] + [px[x, y] for y in range(24) for x in (0, 23)]
    r, g, b = (sum(p[i] for p in edge) // len(edge) for i in range(3))
    return f"#{r:02x}{g:02x}{b:02x}"


def encode_webp(img, quality):
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue()


def render_variants(img, focus_x=50, focus_y=50, zoom=100):
    """Return (files, meta). files = {path_suffix: bytes}; meta = widths and placeholder colour."""
    crop = square_crop(img, focus_x, focus_y, zoom)
    widths = [w for w in settings.IMAGE_WIDTHS if w <= crop.width] or [crop.width]
    files = {}
    for w in widths:
        resized = crop if crop.width == w else crop.resize((w, w), Image.LANCZOS)
        files[f"-{w}w.webp"] = encode_webp(resized, settings.IMAGE_WEBP_QUALITY)
    return files, {"widths": widths, "placeholder_color": edge_color(crop)}


def store(path, data):
    default_storage.delete(path)  # idempotent; makes sure the name is not changed on a clash
    default_storage.save(path, ContentFile(data))


def read_stored(path):
    with default_storage.open(path, "rb") as fh:
        return Image.open(io.BytesIO(fh.read())).convert("RGB")
