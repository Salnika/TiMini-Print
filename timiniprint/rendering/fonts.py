import os
import subprocess
from functools import lru_cache
from typing import Optional, Tuple

from PIL import ImageFont

FACE_INDEX_SEPARATOR = "#"

# Bold sans-serif for receipts, Helvetica Bold first (macOS). The style selects
# the face inside a font collection (.ttc); None means a single-face file.
RECEIPT_FONT_CANDIDATES = (
    ("/System/Library/Fonts/Helvetica.ttc", "Bold"),
    ("/System/Library/Fonts/HelveticaNeue.ttc", "Bold"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf", None),
    ("/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf", None),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", None),
    ("C:\\Windows\\Fonts\\arialbd.ttf", None),
)


@lru_cache(maxsize=1)
def find_receipt_font() -> Optional[str]:
    """Helvetica Bold on macOS, a similar bold sans-serif elsewhere ("path#index" for a .ttc face)."""
    for path, style in RECEIPT_FONT_CANDIDATES:
        if not os.path.isfile(path):
            continue
        if style is None:
            return path
        index = _find_face_index(path, style)
        if index is not None:
            return f"{path}{FACE_INDEX_SEPARATOR}{index}"
    return find_monospace_bold_font()


def _find_face_index(path: str, style: str) -> Optional[int]:
    for index in range(32):
        try:
            font = ImageFont.truetype(path, 12, index=index)
        except OSError:
            return None
        if font.getname()[1] == style:
            return index
    return None


# Cached: the lookup spawns fc-match, and a print server renders many jobs.
@lru_cache(maxsize=1)
def find_monospace_bold_font() -> Optional[str]:
    fc_match = _find_fc_match()
    if fc_match:
        return fc_match
    return _find_common_monospace()


def _find_fc_match() -> Optional[str]:
    if not _has_executable("fc-match"):
        return None
    try:
        result = subprocess.run(
            ["fc-match", "-f", "%{file}\n", "monospace:style=Bold"],
            check=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    except OSError:
        return None
    path = (result.stdout or "").strip()
    if path and os.path.isfile(path):
        return path
    return None


def _has_executable(name: str) -> bool:
    for path in os.environ.get("PATH", "").split(os.pathsep):
        candidate = os.path.join(path, name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return True
    return False


def _find_common_monospace() -> Optional[str]:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeMonoBold.ttf",
        "/usr/share/fonts/truetype/ubuntu/UbuntuMono-B.ttf",
        "/Library/Fonts/Andale Mono.ttf",
        "/Library/Fonts/Menlo.ttc",
        "C:\\Windows\\Fonts\\consolab.ttf",
        "C:\\Windows\\Fonts\\courbd.ttf",
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return None


def load_font(path: Optional[str], size: int) -> ImageFont.FreeTypeFont:
    """Load a font file; "path#index" selects a face inside a collection (.ttc)."""
    if path:
        file_path, index = split_face_index(path)
        return ImageFont.truetype(file_path, size, index=index)
    return ImageFont.load_default()


def split_face_index(path: str) -> Tuple[str, int]:
    base, separator, index = path.rpartition(FACE_INDEX_SEPARATOR)
    if separator and index.isdigit() and not os.path.isfile(path):
        return base, int(index)
    return path, 0
