"""Import pictures once and keep self-contained copies in cable projects."""

from base64 import b64decode, b64encode
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PIL import Image, ImageGrab, ImageOps


MAX_CAPTION = 120
_MAX_INPUT = 20 * 1024 * 1024
_MAX_PIXELS = 40_000_000
_MAX_EDGE = 1800
_MAX_EMBEDDED = 1024 * 1024
_INPUT_FORMATS = ("PNG", "JPEG", "WEBP", "BMP")


def _download(url):
    request = Request(url, headers={"User-Agent": "Kabal", "Accept": "image/*"})
    deadline = monotonic() + 20
    with urlopen(request, timeout=10) as response:
        if urlsplit(response.geturl()).scheme not in ("https", "http"):
            raise ValueError("Use a direct HTTP or HTTPS image URL.")
        data = bytearray()
        while len(data) <= _MAX_INPUT:
            if monotonic() >= deadline:
                raise ValueError("Image download timed out.")
            chunk = response.read1(64 * 1024)
            if not chunk:
                break
            data.extend(chunk)
        return data


def _read_image(source):
    if source is None:
        pasted = ImageGrab.grabclipboard()
        if isinstance(pasted, Image.Image):
            return pasted, ""
        if isinstance(pasted, list) and len(pasted) == 1:
            source = pasted[0]
        else:
            raise ValueError("Copy a picture or one image file to the clipboard first.")

    source = str(source).strip()
    if source.lower().startswith(("http://", "https://")):
        raw = _download(source)
    else:
        if "://" in source:
            raise ValueError("Use a local file path or an HTTP or HTTPS image URL.")
        path = Path(source).expanduser().absolute()
        with path.open("rb") as stream:
            raw = stream.read(_MAX_INPUT + 1)
        source = str(path)
    if len(raw) > _MAX_INPUT:
        raise ValueError("Choose an image no larger than 20 MiB.")
    return Image.open(BytesIO(raw), formats=_INPUT_FORMATS), source


def _encode(image):
    if image.width * image.height > _MAX_PIXELS:
        raise ValueError("Choose an image no larger than 40 megapixels.")
    image.thumbnail((_MAX_EDGE, _MAX_EDGE), Image.Resampling.LANCZOS)
    image = ImageOps.exif_transpose(image)
    alpha = image.has_transparency_data
    image = image.convert("RGBA" if alpha else "RGB")
    image.info.clear()  # Do not embed camera location or source metadata.
    # Prefer lossless compression for diagrams, JPEG for larger photographs.
    while True:
        encoded = BytesIO()
        image.save(encoded, format="PNG")
        if not alpha and encoded.tell() > 256 * 1024:
            encoded = BytesIO()
            image.save(encoded, format="JPEG", quality=90)
        if encoded.tell() <= _MAX_EMBEDDED:
            return b64encode(encoded.getvalue()).decode("ascii")
        size = tuple(max(1, edge * 3 // 4) for edge in image.size)
        image = image.resize(size, Image.Resampling.LANCZOS)


def import_image(source, width):
    """Import a local path, HTTP(S) URL or clipboard image (source=None)."""
    if type(width) is not int or not 40 <= width <= 832:
        raise ValueError("Image width must be between 40 and 832.")
    try:
        image, reference = _read_image(source)
        with image:
            data = _encode(image)
    except Image.DecompressionBombError as error:
        raise ValueError("Choose an image no larger than 40 megapixels.") from error
    except Image.UnidentifiedImageError as error:
        raise ValueError("Choose a PNG, JPEG, WebP or BMP image.") from error
    except (OSError, HTTPException, SyntaxError, RuntimeError) as error:
        raise ValueError(f"Could not import the image. {error}") from error
    return {"data": data, "source": reference, "width": width, "caption": ""}


def decode_image(record):
    """Decode only the embedded bytes. Never fetch a saved source on open."""
    data = record["data"]
    if len(data) > 4 * ((_MAX_EMBEDDED + 2) // 3):
        raise ValueError("Embedded image exceeds the size limit.")
    try:
        raw = b64decode(data, validate=True)
        if len(raw) > _MAX_EMBEDDED:
            raise ValueError("Embedded image exceeds the size limit.")
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG")) as image:
            if max(image.size) > _MAX_EDGE:
                raise ValueError("Embedded image dimensions exceed the size limit.")
            return image.convert("RGBA" if image.has_transparency_data else "RGB")
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as error:
        raise ValueError("The drawing contains a damaged or invalid image.") from error


def validate_images(value, connector=False):
    if not isinstance(value, list) or (connector and len(value) > 1):
        raise ValueError("Invalid image list. Each connector can have one image.")
    maximum = 186 if connector else 832
    result = []
    for record in value:
        if (not isinstance(record, dict)
                or any(not isinstance(record.get(k), str) for k in ("data", "source", "caption"))
                or type(record.get("width")) is not int or not 40 <= record["width"] <= maximum):
            raise ValueError(f"Invalid image record. Width must be between 40 and {maximum}.")
        if len(record["caption"]) > MAX_CAPTION or any(c in record["caption"] for c in "\r\n"):
            raise ValueError(f"Use one line of up to {MAX_CAPTION} characters for the caption.")
        decode_image(record).close()
        result.append({key: record[key] for key in ("data", "source", "width", "caption")})
    return result
