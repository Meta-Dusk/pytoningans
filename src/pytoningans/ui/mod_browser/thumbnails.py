"""Thumbnail loading, remote image URL validation, and pack sub-mod preview helpers."""
from __future__ import annotations

import hashlib, ipaddress, json
import urllib.error
import urllib.parse
import urllib.request

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QImage, QPixmap

from ...core.constants import EntityType
from ...utils.paths import get_thumbnail_cache_directory

if TYPE_CHECKING:
    from .models import CommunityModItem


_MAX_REMOTE_IMAGE_BYTES: int = 5 * 1024 * 1024
_DEFAULT_TIMEOUT_SEC: float = 5.0
ICON_FILENAMES: tuple[str, ...] = ("icon.png", "icon.webp", "icon.jpg", "icon.jpeg")
BANNER_FILENAMES: tuple[str, ...] = (
    "banner.png",
    "banner.webp",
    "banner.jpg",
    "banner.jpeg",
)
_LOCAL_THUMB_CACHE: dict[tuple[str, int, int], QPixmap] = {}
_LOCAL_BANNER_CACHE: dict[tuple[str, int, int, int], QPixmap] = {}
_REMOTE_THUMB_CACHE: dict[tuple[str, int, int], QPixmap] = {}

_TYPE_SORT_ORDER: dict[str, int] = {
    EntityType.ENTITY: 0,
    EntityType.ITEM: 1,
    EntityType.STRUCTURE: 2,
}


@dataclass(frozen=True, slots=True, kw_only=True)
class ImageUrlCheckResult:
    """Result of validating and optionally fetching a remote thumbnail image URL."""

    valid: bool
    message: str
    pixmap: Optional[QPixmap] = None
    image: Optional[QImage] = None
    content_type: str = ""
    size_bytes: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class PackSubModPreview:
    """Metadata and optional local path for a sub-mod displayed inside a pack card."""

    name: str
    entity_type: EntityType | str
    folder_path: Optional[Path] = None


def clear_thumbnail_caches() -> None:
    """Clears in-memory local and remote thumbnail caches."""
    _LOCAL_THUMB_CACHE.clear()
    _LOCAL_BANNER_CACHE.clear()
    _REMOTE_THUMB_CACHE.clear()


def _is_blocked_host(host: str) -> bool:
    clean: str = host.strip().lower().rstrip(".")
    if not clean or clean in ("localhost", "localhost.localdomain"):
        return True
    try:
        ip = ipaddress.ip_address(clean)
        return (
            ip.is_private or
            ip.is_loopback or
            ip.is_link_local or
            ip.is_multicast or
            ip.is_reserved or
            ip.is_unspecified
        )
    except ValueError:
        return False


def validate_image_url_syntax(url: str) -> tuple[bool, str]:
    """Validates that a URL is a public HTTP/HTTPS image link."""
    cleaned: str = url.strip()
    if not cleaned:
        return False, "Image URL is empty."
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        return False, "Thumbnail URL must use http:// or https://."
    if not parsed.hostname:
        return False, "Thumbnail URL is missing a valid host name."
    if _is_blocked_host(parsed.hostname):
        return False, "Local or private network URLs are not allowed."
    return True, "URL syntax is valid."


def _scale_image(
    img: QImage, size: int, max_height: Optional[int] = None
) -> QImage:
    target_h: int = max_height if max_height is not None else size
    return img.scaled(
        size,
        target_h,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


def _scale_image_to_pixmap(
    img: QImage, size: int, max_height: Optional[int] = None
) -> QPixmap:
    return QPixmap.fromImage(_scale_image(img, size, max_height))


def resolve_result_pixmap(
    url: str,
    size: int,
    result: ImageUrlCheckResult,
    *,
    max_height: Optional[int] = None,
) -> Optional[QPixmap]:
    """Converts a worker `ImageUrlCheckResult` to a cached `QPixmap` on the GUI thread."""
    if not result.valid:
        return None
    if result.pixmap is not None and not result.pixmap.isNull():
        return result.pixmap
    if result.image is None or result.image.isNull():
        return None
    target_h: int = max_height if max_height is not None else size
    pix = QPixmap.fromImage(result.image)
    if not pix.isNull():
        _REMOTE_THUMB_CACHE[(url.strip(), size, target_h)] = pix
    return pix


def _disk_cache_path(url: str) -> Path:
    digest: str = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return get_thumbnail_cache_directory() / f"{digest}.img"


def fetch_and_verify_image_url(
    url: str,
    *,
    size: int = 64,
    max_height: Optional[int] = None,
    max_bytes: int = _MAX_REMOTE_IMAGE_BYTES,
    timeout: float = _DEFAULT_TIMEOUT_SEC,
    decode_pixmap: bool = True,
) -> ImageUrlCheckResult:
    """Fetches a remote URL and verifies its Content-Type and image payload."""
    cleaned: str = url.strip()
    ok, reason = validate_image_url_syntax(cleaned)
    if not ok:
        return ImageUrlCheckResult(valid=False, message=reason)

    target_h: int = max_height if max_height is not None else size
    mem_key: tuple[str, int, int] = (cleaned, size, target_h)
    if decode_pixmap:
        cached_pix: Optional[QPixmap] = _REMOTE_THUMB_CACHE.get(mem_key)
        if cached_pix is not None and not cached_pix.isNull():
            return ImageUrlCheckResult(
                valid=True,
                message="Loaded from thumbnail cache.",
                pixmap=cached_pix,
                content_type="image/*",
            )

    cache_file: Path = _disk_cache_path(cleaned)
    if cache_file.is_file():
        try:
            raw: bytes = cache_file.read_bytes()
            img = QImage.fromData(raw)
            if not img.isNull():
                if not decode_pixmap:
                    return ImageUrlCheckResult(
                        valid=True,
                        message="Loaded from disk cache.",
                        image=_scale_image(img, size, target_h),
                        content_type="image/*",
                        size_bytes=len(raw),
                    )
                pix: QPixmap = _scale_image_to_pixmap(img, size, target_h)
                _REMOTE_THUMB_CACHE[mem_key] = pix
                return ImageUrlCheckResult(
                    valid=True,
                    message="Loaded from disk cache.",
                    pixmap=pix,
                    content_type="image/*",
                    size_bytes=len(raw),
                )
        except OSError:
            pass

    req = urllib.request.Request(
        cleaned,
        headers={"User-Agent": "PyToNingans/1.0 ThumbnailVerifier"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content_type: str = str(resp.headers.get("Content-Type", "")).split(";")[0]
            content_type = content_type.strip().lower()
            if not content_type.startswith("image/"):
                return ImageUrlCheckResult(
                    valid=False,
                    message=f"URL did not return an image (got '{content_type or 'unknown'}').",
                    content_type=content_type,
                )
            data = resp.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        return ImageUrlCheckResult(
            valid=False, message=f"Failed to fetch image (HTTP {exc.code})."
        )
    except Exception as exc:
        return ImageUrlCheckResult(valid=False, message=f"Failed to fetch image: {exc}")

    if len(data) > max_bytes:
        limit_mb: float = max_bytes / (1024 * 1024)
        return ImageUrlCheckResult(
            valid=False,
            message=f"Image exceeds the {limit_mb:.1f} MB thumbnail limit.",
            content_type=content_type,
            size_bytes=len(data),
        )

    img = QImage.fromData(data)
    if img.isNull():
        return ImageUrlCheckResult(
            valid=False,
            message="Downloaded content could not be decoded as a valid image.",
            content_type=content_type,
            size_bytes=len(data),
        )

    try:
        cache_file.write_bytes(data)
    except OSError:
        pass

    if not decode_pixmap:
        return ImageUrlCheckResult(
            valid=True,
            message=f"Verified image ({content_type}, {img.width()}x{img.height()}).",
            image=_scale_image(img, size, target_h),
            content_type=content_type,
            size_bytes=len(data),
        )

    pix: QPixmap = _scale_image_to_pixmap(img, size, target_h)
    _REMOTE_THUMB_CACHE[mem_key] = pix
    return ImageUrlCheckResult(
        valid=True,
        message=f"Verified image ({content_type}, {img.width()}x{img.height()}).",
        pixmap=pix,
        content_type=content_type,
        size_bytes=len(data),
    )


def _load_single_sprite_frame(folder_path: Path, size: int) -> QPixmap:
    sheet_path: Path = folder_path / "sprite_sheet.png"
    if not sheet_path.is_file():
        return QPixmap()
    try:
        mtime_ns: int = sheet_path.stat().st_mtime_ns
    except OSError:
        mtime_ns = 0

    key: tuple[str, int, int] = (str(sheet_path), size, mtime_ns)
    cached: Optional[QPixmap] = _LOCAL_THUMB_CACHE.get(key)
    if cached is not None:
        return cached

    sheet = QPixmap(str(sheet_path))
    if sheet.isNull():
        return QPixmap()

    rows, cols = 1, 1
    cfg_path: Path = folder_path / "config.json"
    if cfg_path.is_file():
        try:
            data: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
            rows: int = max(1, int(data.get("rows", 1) or 1))
            cols: int = max(1, int(data.get("columns", 1) or 1))
        except Exception:
            rows, cols = 1, 1

    frame_w: int = max(1, sheet.width() // cols)
    frame_h: int = max(1, sheet.height() // rows)
    scaled: QPixmap = sheet.copy(0, 0, frame_w, frame_h).scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    _LOCAL_THUMB_CACHE[key] = scaled
    return scaled


def _iter_pack_submod_dirs(pack_dir: Path) -> list[tuple[Path, EntityType]]:
    pairs: list[tuple[Path, EntityType]] = []
    mapping: tuple[tuple[str, EntityType], ...] = (
        ("entities", EntityType.ENTITY),
        ("items", EntityType.ITEM),
        ("structures", EntityType.STRUCTURE),
    )
    for folder_name, etype in mapping:
        category_dir: Path = pack_dir / folder_name
        if not category_dir.is_dir():
            continue
        for child in category_dir.iterdir():
            if not child.is_dir() or child.name.startswith(("_", ".")):
                continue
            if (
                (child / "sprite_sheet.png").is_file() or
                (child / "config.json").is_file()
            ):
                pairs.append((child, etype))
    return pairs


def _load_icon_file(folder_path: Path, size: int) -> QPixmap:
    """Loads a root-level icon file (e.g. `icon.png`) if present."""
    for fname in ICON_FILENAMES:
        icon_path: Path = folder_path / fname
        if not icon_path.is_file():
            continue
        try:
            mtime_ns: int = icon_path.stat().st_mtime_ns
        except OSError:
            mtime_ns = 0
        key: tuple[str, int, int] = (str(icon_path), size, mtime_ns)
        cached: Optional[QPixmap] = _LOCAL_THUMB_CACHE.get(key)
        if cached is not None:
            return cached
        pix = QPixmap(str(icon_path))
        if pix.isNull():
            continue
        scaled: QPixmap = pix.scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        _LOCAL_THUMB_CACHE[key] = scaled
        return scaled
    return QPixmap()


def export_default_icon_png(folder_path: Path, size: int = 128) -> Optional[Path]:
    """Exports frame 0 of a mod's sprite sheet as `icon.png` if no root icon exists."""
    if not folder_path.is_dir():
        return None
    if any((folder_path / fname).is_file() for fname in ICON_FILENAMES):
        return None

    source_dirs: list[Path] = (
        [sub_dir for sub_dir, _ in _iter_pack_submod_dirs(folder_path)]
        if (folder_path / "pack.json").is_file()
        else [folder_path]
    )

    for src_dir in source_dirs:
        sheet_path: Path = src_dir / "sprite_sheet.png"
        if not sheet_path.is_file():
            continue
        img = QImage(str(sheet_path))
        if img.isNull():
            continue

        rows, cols = 1, 1
        cfg_path: Path = src_dir / "config.json"
        if cfg_path.is_file():
            try:
                data: dict[str, Any] = json.loads(cfg_path.read_text(encoding="utf-8"))
                rows = max(1, int(data.get("rows", 1) or 1))
                cols = max(1, int(data.get("columns", 1) or 1))
            except Exception:
                rows, cols = 1, 1

        frame_w: int = max(1, img.width() // cols)
        frame_h: int = max(1, img.height() // rows)
        frame: QImage = img.copy(0, 0, frame_w, frame_h).scaled(
            size,
            size,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation,
        )
        out_path: Path = folder_path / "icon.png"
        if frame.save(str(out_path)):
            return out_path
    return None


def find_local_mod_banner_path(folder_path: Path) -> Optional[Path]:
    """Returns the root-level banner preview file path if present."""
    if not folder_path.is_dir():
        return None
    for fname in BANNER_FILENAMES:
        banner_path: Path = folder_path / fname
        if banner_path.is_file():
            return banner_path
    return None


def load_local_mod_banner(
    folder_path: Path,
    *,
    max_width: int = 760,
    max_height: int = 160,
) -> QPixmap:
    """Loads and caches a root-level banner image scaled within max dimensions."""
    banner_path: Optional[Path] = find_local_mod_banner_path(folder_path)
    if banner_path is None:
        return QPixmap()
    try:
        mtime_ns: int = banner_path.stat().st_mtime_ns
    except OSError:
        mtime_ns = 0
    key: tuple[str, int, int, int] = (
        str(banner_path),
        max_width,
        max_height,
        mtime_ns,
    )
    cached: Optional[QPixmap] = _LOCAL_BANNER_CACHE.get(key)
    if cached is not None:
        return cached
    pix = QPixmap(str(banner_path))
    if pix.isNull():
        return QPixmap()
    scaled: QPixmap = pix.scaled(
        max_width,
        max_height,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )
    _LOCAL_BANNER_CACHE[key] = scaled
    return scaled


def load_local_mod_thumbnail(folder_path: Path, size: int = 64) -> QPixmap:
    """Loads root icon file if present, otherwise frame 0 from a mod or pack sub-mod."""
    if not folder_path.is_dir():
        return QPixmap()
    icon_pix: QPixmap = _load_icon_file(folder_path, size)
    if not icon_pix.isNull():
        return icon_pix
    if (folder_path / "pack.json").is_file():
        for sub_dir, _ in _iter_pack_submod_dirs(folder_path):
            pix: QPixmap = _load_single_sprite_frame(sub_dir, size)
            if not pix.isNull():
                return pix
        return QPixmap()
    return _load_single_sprite_frame(folder_path, size)


def _sort_previews(items: list[PackSubModPreview]) -> list[PackSubModPreview]:
    return sorted(
        items,
        key=lambda p: (
            _TYPE_SORT_ORDER.get(str(p.entity_type).lower(), 99),
            p.name.lower(),
        ),
    )


def resolve_pack_submod_previews(
    mod_item: CommunityModItem, mods_dir: Optional[Path]
) -> list[PackSubModPreview]:
    """Resolves and sorts pack sub-mod previews by entity type then name."""
    if mods_dir is not None:
        pack_dir: Path = mods_dir / mod_item.id
        if pack_dir.is_dir() and (pack_dir / "pack.json").is_file():
            previews: list[PackSubModPreview] = []
            for sub_dir, default_type in _iter_pack_submod_dirs(pack_dir):
                name: str = sub_dir.name
                etype: str = default_type
                cfg_path: Path = sub_dir / "config.json"
                if cfg_path.is_file():
                    try:
                        data: dict[str, Any] = json.loads(
                            cfg_path.read_text(encoding="utf-8")
                        )
                        name = str(data.get("name") or sub_dir.name)
                        etype = str(data.get("entity_type") or default_type).lower()
                    except Exception:
                        pass
                previews.append(
                    PackSubModPreview(
                        name=name,
                        entity_type=etype,
                        folder_path=sub_dir,
                    )
                )
            if previews:
                return _sort_previews(previews)

    fallback: list[PackSubModPreview] = [
        PackSubModPreview(name=str(name), entity_type="other", folder_path=None)
        for name in mod_item.contained_entities
    ]
    return _sort_previews(fallback)


class RemoteThumbnailWorker(QThread):
    """Background worker verifying and downloading a remote thumbnail image URL."""

    result_ready = Signal(object)

    def __init__(
        self,
        url: str,
        *,
        size: int = 64,
        max_height: Optional[int] = None,
        parent: Optional[Any] = None,
    ) -> None:
        super().__init__(parent)
        self.url: str = url
        self.size: int = size
        self.max_height: Optional[int] = max_height

    def run(self) -> None:
        result: ImageUrlCheckResult = fetch_and_verify_image_url(
            self.url,
            size=self.size,
            max_height=self.max_height,
            decode_pixmap=False,
        )
        self.result_ready.emit(result)
