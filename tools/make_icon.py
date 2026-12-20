"""Generate the application icon from the theme's own accent colour.

Run once and commit the result; the app and the installer read the committed files, so building
the product never depends on this script or on Qt being importable at package time.

The mark is deliberately simple — a rounded tile with a check — because the size that matters
most is 16x16 in a taskbar and a Windows title bar, where anything detailed turns to mush. It is
honest placeholder craft, not a designed identity: a real brand mark should replace it before
launch, and the format and wiring will not need to change when it does.

Usage:  python tools/make_icon.py
"""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QGuiApplication,
    QImage,
    QImageWriter,
    QPainter,
    QPainterPath,
    QPen,
)

#: Matches "accent.default" in the light theme, so the icon belongs to the product.
_ACCENT = QColor("#0072B2")
_GLYPH = QColor("#FFFFFF")

#: Windows uses the small sizes constantly and the large one in the installer and Explorer.
_SIZES = (16, 24, 32, 48, 64, 128, 256)

_REPO_ROOT = Path(__file__).resolve().parents[1]
_ASSET_DIR = _REPO_ROOT / "src" / "importdoctor" / "ui" / "assets"


def render(size: int) -> QImage:
    """Draw the mark at ``size`` pixels square."""
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)

    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    # Rounded tile. The inset keeps the shape off the very edge so it does not look clipped
    # when Windows draws it against a same-coloured background.
    inset = max(1.0, size * 0.06)
    radius = size * 0.22
    tile = QRectF(inset, inset, size - 2 * inset, size - 2 * inset)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(_ACCENT))
    painter.drawRoundedRect(tile, radius, radius)

    # A check, drawn as a stroked path so it scales cleanly and stays legible at 16px.
    check = QPainterPath()
    check.moveTo(QPointF(size * 0.29, size * 0.52))
    check.lineTo(QPointF(size * 0.44, size * 0.67))
    check.lineTo(QPointF(size * 0.72, size * 0.34))
    pen = QPen(_GLYPH)
    pen.setWidthF(max(1.5, size * 0.11))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawPath(check)

    painter.end()
    return image


def png_bytes(image: QImage) -> bytes:
    # The QByteArray must outlive the QBuffer that points at it; passing a temporary here
    # crashes the interpreter once Python collects it mid-write.
    store = QByteArray()
    buffer = QBuffer(store)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # QImageWriter rather than QImage.save: PySide6 6.11 stubs type save()'s format as bytes,
    # but the binding only accepts str at runtime, so no call to save() satisfies both.
    QImageWriter(buffer, b"PNG").write(image)
    buffer.close()
    return bytes(store.data())


def build_ico(images: dict[int, bytes]) -> bytes:
    """Assemble a PNG-compressed .ico.

    Vista and later read PNG payloads directly, which keeps the file small and avoids the
    hand-rolled BMP-with-AND-mask encoding the old format required.
    """
    entries, payloads = b"", b""
    offset = 6 + 16 * len(images)
    for size in sorted(images):
        data = images[size]
        # 0 in the width/height byte means 256.
        dimension = 0 if size >= 256 else size
        entries += struct.pack(
            "<BBBBHHII", dimension, dimension, 0, 0, 1, 32, len(data), offset + len(payloads)
        )
        payloads += data
    header = struct.pack("<HHH", 0, 1, len(images))  # reserved, type=icon, count
    return header + entries + payloads


def main() -> None:
    # Bound to a local so the application outlives the painting below.
    _app = QGuiApplication([])  # a QImage/QPainter needs a GUI application to exist
    _ASSET_DIR.mkdir(parents=True, exist_ok=True)

    images = {size: png_bytes(render(size)) for size in _SIZES}
    (_ASSET_DIR / "app.ico").write_bytes(build_ico(images))
    (_ASSET_DIR / "app-256.png").write_bytes(images[256])
    (_ASSET_DIR / "app-64.png").write_bytes(images[64])

    print(f"wrote {_ASSET_DIR / 'app.ico'} ({len(_SIZES)} sizes)")
    print(f"wrote {_ASSET_DIR / 'app-256.png'}")
    print(f"wrote {_ASSET_DIR / 'app-64.png'}")


if __name__ == "__main__":
    main()
