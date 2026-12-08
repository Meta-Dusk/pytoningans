import platform
from typing import Optional

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap, QTransform

from .paths import get_asset_path

is_windows: bool = platform.system() == "Windows"

# Store the cached icon privately
_main_window_icon: Optional[QIcon] = None

def get_main_icon() -> QIcon:
    """Lazily loads and caches the main window icon."""
    global _main_window_icon
    if _main_window_icon is None:
        _main_window_icon = QIcon(
            get_asset_path(
                "assets/icon.ico"
                if is_windows else
                "assets/icon.png"
            ).as_posix()
        )
    return _main_window_icon


_google_icon: Optional[QIcon] = None

def get_google_icon() -> QIcon:
    """Lazily loads and caches the Google logo icon."""
    global _google_icon
    if _google_icon is None:
        icon_path = get_asset_path("assets/ui/google_icon.png")
        if icon_path.exists():
            _google_icon = QIcon(icon_path.as_posix())
        else:
            _google_icon = QIcon()
    return _google_icon


_github_icon: Optional[QIcon] = None

def get_github_icon() -> QIcon:
    """Lazily loads and caches the GitHub logo icon."""
    global _github_icon
    if _github_icon is None:
        icon_path = get_asset_path("assets/ui/github_icon.png")
        if icon_path.exists():
            _github_icon = QIcon(icon_path.as_posix())
        else:
            _github_icon = QIcon()
    return _github_icon


_discord_icon: Optional[QIcon] = None

# Official Discord Clyde geometry in its native 127.14 x 96.36 viewBox
_CLYDE_VIEWBOX_W = 127.14
_CLYDE_VIEWBOX_H = 96.36

def _build_clyde_path() -> QPainterPath:
    """Builds the Discord Clyde silhouette with OddEvenFill eye cutouts."""
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)

    # Outer Clyde silhouette
    path.moveTo(107.70, 8.07)
    path.cubicTo(99.31, 4.23, 90.56, 1.54, 81.47, 0.00)
    path.cubicTo(80.30, 2.25, 79.18, 4.53, 78.11, 6.83)
    path.cubicTo(68.40, 5.38, 58.71, 5.38, 49.00, 6.83)
    path.cubicTo(47.93, 4.53, 46.81, 2.25, 45.64, 0.00)
    path.cubicTo(36.55, 1.54, 27.79, 4.24, 19.39, 8.09)
    path.cubicTo(2.79, 32.65, -1.71, 56.60, 0.54, 80.21)
    path.cubicTo(10.34, 87.42, 21.07, 92.81, 32.71, 96.36)
    path.cubicTo(35.16, 92.75, 37.46, 89.04, 39.60, 85.25)
    path.cubicTo(35.90, 83.78, 32.28, 82.05, 28.75, 80.07)
    path.cubicTo(29.66, 79.41, 30.55, 78.73, 31.41, 78.07)
    path.cubicTo(52.85, 87.70, 74.29, 87.70, 95.73, 78.07)
    path.cubicTo(96.60, 78.78, 97.49, 79.46, 98.39, 80.07)
    path.cubicTo(94.86, 82.05, 91.23, 83.78, 87.52, 85.26)
    path.cubicTo(89.66, 89.05, 91.96, 92.75, 94.41, 96.36)
    path.cubicTo(106.05, 92.81, 116.79, 87.42, 126.60, 80.21)
    path.cubicTo(129.24, 52.85, 122.22, 29.10, 107.70, 8.07)
    path.closeSubpath()

    # Left and right eye cutouts
    path.addEllipse(QRectF(30.85, 39.36, 22.90, 25.33))
    path.addEllipse(QRectF(73.39, 39.36, 22.90, 25.33))
    return path


def _render_discord_pixmap(size: int) -> QPixmap:
    """Renders a crisp Discord Blurple badge with the centered Clyde mark at `size` px."""
    pix = QPixmap(size, size)
    pix.fill(Qt.GlobalColor.transparent)

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(Qt.PenStyle.NoPen)

    # Official Discord Blurple rounded badge (#5865F2)
    inset = max(0.5, size * 0.04)
    badge_size = size - (inset * 2.0)
    corner_radius = size * 0.24
    painter.setBrush(QColor("#5865F2"))
    painter.drawRoundedRect(
        QRectF(inset, inset, badge_size, badge_size),
        corner_radius,
        corner_radius,
    )

    # Scale and center Clyde inside the badge
    target_w = size * 0.72
    scale = target_w / _CLYDE_VIEWBOX_W
    target_h = _CLYDE_VIEWBOX_H * scale
    tx = (size - target_w) * 0.5
    ty = (size - target_h) * 0.5

    transform = QTransform()
    transform.translate(tx, ty)
    transform.scale(scale, scale)

    clyde_path = transform.map(_build_clyde_path())
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawPath(clyde_path)
    painter.end()
    return pix


def get_discord_icon() -> QIcon:
    """Lazily loads assets/ui/discord_icon.png or renders a crisp fallback Discord badge."""
    global _discord_icon
    if _discord_icon is None:
        icon_path = get_asset_path("assets/ui/discord_icon.png")
        if icon_path.exists():
            _discord_icon = QIcon(icon_path.as_posix())
        else:
            icon = QIcon()
            for px in (16, 24, 32, 48, 64):
                icon.addPixmap(_render_discord_pixmap(px))
            _discord_icon = icon
    return _discord_icon
