"""Crisp programmatic HiDPI vector icons rendered with QPainter (zero external icon deps)."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from docrecover.models import DriveMediaType, FileCategory, RecoveryStatus


def _make_canvas(size: int) -> tuple[QPixmap, QPainter]:
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    return pm, p


def app_logo_pixmap(size: int = 36) -> QPixmap:
    """Modern shield + document recovery brand icon."""
    pm, p = _make_canvas(size)
    s = float(size)
    try:
        grad = QLinearGradient(0, 0, s, s)
        grad.setColorAt(0.0, QColor("#0078D4"))
        grad.setColorAt(1.0, QColor("#005A9E"))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(grad))
        p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.24, s * 0.24)

        # Stylized document inside
        doc_x, doc_y = s * 0.26, s * 0.20
        doc_w, doc_h = s * 0.48, s * 0.60
        fold = s * 0.14
        path = QPainterPath()
        path.moveTo(doc_x, doc_y)
        path.lineTo(doc_x + doc_w - fold, doc_y)
        path.lineTo(doc_x + doc_w, doc_y + fold)
        path.lineTo(doc_x + doc_w, doc_y + doc_h)
        path.lineTo(doc_x, doc_y + doc_h)
        path.closeSubpath()

        p.setBrush(QColor("#FFFFFF"))
        p.drawPath(path)

        # Document lines
        p.setPen(QPen(QColor("#0078D4"), max(1.4, s * 0.055), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(doc_x + s * 0.09, doc_y + s * 0.26), QPointF(doc_x + doc_w - s * 0.09, doc_y + s * 0.26))
        p.drawLine(QPointF(doc_x + s * 0.09, doc_y + s * 0.38), QPointF(doc_x + doc_w - s * 0.14, doc_y + s * 0.38))

        # Green recovery check badge in bottom-right corner
        bx, by, br = s * 0.68, s * 0.68, s * 0.20
        p.setPen(QPen(QColor("#FFFFFF"), max(1.4, s * 0.05)))
        p.setBrush(QColor("#10B981"))
        p.drawEllipse(QPointF(bx, by), br, br)

        p.setPen(QPen(QColor("#FFFFFF"), max(1.6, s * 0.06), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawLine(QPointF(bx - br * 0.42, by + br * 0.02), QPointF(bx - br * 0.08, by + br * 0.36))
        p.drawLine(QPointF(bx - br * 0.08, by + br * 0.36), QPointF(bx + br * 0.46, by - br * 0.30))
    finally:
        p.end()
    return pm


def app_logo_icon() -> QIcon:
    icon = QIcon()
    for sz in (16, 24, 32, 48, 64):
        icon.addPixmap(app_logo_pixmap(sz))
    return icon


def drive_pixmap(media_type: DriveMediaType, accent: str = "#0067C0", dark: bool = False, size: int = 40) -> QPixmap:
    """Draw a clean icon representing NVMe/SSD, HDD, USB, External, Network, or Optical drive."""
    pm, p = _make_canvas(size)
    s = float(size)
    bg = QColor("#1E3A5F" if dark else "#E8F3FC")
    fg = QColor("#60CDFF" if dark else accent)

    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bg)
    p.drawRoundedRect(QRectF(1, 1, s - 2, s - 2), s * 0.25, s * 0.25)

    pen = QPen(fg, max(1.8, s * 0.05), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if media_type == DriveMediaType.USB_FLASH:
        # USB connector + body
        p.drawRoundedRect(QRectF(s * 0.36, s * 0.18, s * 0.28, s * 0.18), 2, 2)
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.36, s * 0.44, s * 0.44), 5, 5)
        p.drawLine(QPointF(s * 0.43, s * 0.24), QPointF(s * 0.43, s * 0.30))
        p.drawLine(QPointF(s * 0.57, s * 0.24), QPointF(s * 0.57, s * 0.30))
    elif media_type in (DriveMediaType.NVME_SSD, DriveMediaType.SSD):
        # Sleek SSD drive enclosure with lightning/chip accent
        p.drawRoundedRect(QRectF(s * 0.20, s * 0.26, s * 0.60, s * 0.48), 5, 5)
        p.drawLine(QPointF(s * 0.20, s * 0.56), QPointF(s * 0.80, s * 0.56))
        p.setBrush(fg)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(s * 0.68, s * 0.65), s * 0.045, s * 0.045)
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.36, s * 0.24, s * 0.12), 2, 2)
    elif media_type == DriveMediaType.OPTICAL:
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.28, s * 0.28)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.08, s * 0.08)
    elif media_type == DriveMediaType.NETWORK:
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.34), 4, 4)
        p.drawLine(QPointF(s * 0.50, s * 0.56), QPointF(s * 0.50, s * 0.76))
        p.drawLine(QPointF(s * 0.26, s * 0.76), QPointF(s * 0.74, s * 0.76))
    else:
        # Classic HDD / External / Virtual drive chassis
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.20, s * 0.56, s * 0.60), 5, 5)
        p.drawEllipse(QPointF(s * 0.50, s * 0.44), s * 0.14, s * 0.14)
        p.drawLine(QPointF(s * 0.32, s * 0.70), QPointF(s * 0.68, s * 0.70))

    p.end()
    return pm


CATEGORY_COLORS: dict[FileCategory, tuple[str, str]] = {
    FileCategory.WORD: ("#185ABD", "W"),
    FileCategory.EXCEL: ("#107C41", "X"),
    FileCategory.PDF: ("#D13438", "PDF"),
    FileCategory.POWERPOINT: ("#C43E1C", "P"),
}


def category_badge_pixmap(category: FileCategory | None, size: int = 34) -> QPixmap:
    """Crisp colored document badge for Word, Excel, PDF, PowerPoint, or All Documents."""
    pm, p = _make_canvas(size)
    s = float(size)

    if category is None:
        # "All Supported Documents" stacked multicolor badge
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#0067C0"))
        p.drawRoundedRect(QRectF(s * 0.08, s * 0.08, s * 0.84, s * 0.84), s * 0.22, s * 0.22)
        # 4 colored mini squares inside
        gap = s * 0.06
        sq = s * 0.24
        start = s * 0.23
        colors = ("#4DA3FF", "#34D399", "#F87171", "#FB923C")
        coords = ((0, 0), (1, 0), (0, 1), (1, 1))
        for color, (gx, gy) in zip(colors, coords):
            p.setBrush(QColor(color))
            p.drawRoundedRect(
                QRectF(start + gx * (sq + gap), start + gy * (sq + gap), sq, sq),
                s * 0.06,
                s * 0.06,
            )
        p.end()
        return pm

    color_hex, label = CATEGORY_COLORS[category]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(color_hex))
    p.drawRoundedRect(QRectF(s * 0.08, s * 0.08, s * 0.84, s * 0.84), s * 0.22, s * 0.22)

    p.setPen(QColor("#FFFFFF"))
    font = QFont("Segoe UI", int(s * (0.28 if len(label) > 1 else 0.44)), QFont.Weight.Bold)
    p.setFont(font)
    p.drawText(QRectF(0, 0, s, s), Qt.AlignmentFlag.AlignCenter, label)
    p.end()
    return pm


def status_icon_pixmap(status: RecoveryStatus, size: int = 16) -> QPixmap:
    pm, p = _make_canvas(size)
    s = float(size)
    p.setPen(Qt.PenStyle.NoPen)
    if status == RecoveryStatus.FULLY_RECOVERED:
        p.setBrush(QColor("#10B981"))
        p.drawEllipse(QRectF(1, 1, s - 2, s - 2))
        p.setPen(QPen(QColor("#FFFFFF"), max(1.6, s * 0.12), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.drawLine(QPointF(s * 0.28, s * 0.52), QPointF(s * 0.44, s * 0.68))
        p.drawLine(QPointF(s * 0.44, s * 0.68), QPointF(s * 0.74, s * 0.34))
    elif status == RecoveryStatus.PARTIALLY_RECOVERED:
        p.setBrush(QColor("#F59E0B"))
        p.drawEllipse(QRectF(1, 1, s - 2, s - 2))
        p.setPen(QPen(QColor("#FFFFFF"), max(1.6, s * 0.12), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(s * 0.50, s * 0.28), QPointF(s * 0.50, s * 0.56))
        p.drawPoint(QPointF(s * 0.50, s * 0.72))
    else:
        p.setBrush(QColor("#EF4444"))
        p.drawEllipse(QRectF(1, 1, s - 2, s - 2))
        p.setPen(QPen(QColor("#FFFFFF"), max(1.6, s * 0.12), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(s * 0.33, s * 0.33), QPointF(s * 0.67, s * 0.67))
        p.drawLine(QPointF(s * 0.67, s * 0.33), QPointF(s * 0.33, s * 0.67))
    p.end()
    return pm


def ui_glyph_icon(kind: str, color: str = "#1A202C", size: int = 18) -> QIcon:
    """Clean minimal stroke icons for toolbar buttons (sun, moon, globe, gear, folder, eye, refresh, shield)."""
    pm, p = _make_canvas(size)
    s = float(size)
    c = QColor(color)
    pen = QPen(c, max(1.6, s * 0.095), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "sun":
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.18, s * 0.18)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (0.7, -0.7), (-0.7, 0.7), (0.7, 0.7), (-0.7, -0.7)):
            p.drawLine(QPointF(s * 0.5 + dx * s * 0.28, s * 0.5 + dy * s * 0.28),
                       QPointF(s * 0.5 + dx * s * 0.38, s * 0.5 + dy * s * 0.38))
    elif kind == "moon":
        path = QPainterPath()
        path.addEllipse(QPointF(s * 0.50, s * 0.50), s * 0.30, s * 0.30)
        cut = QPainterPath()
        cut.addEllipse(QPointF(s * 0.62, s * 0.38), s * 0.26, s * 0.26)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPath(path.subtracted(cut))
    elif kind == "globe":
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.34, s * 0.34)
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.16, s * 0.34)
        p.drawLine(QPointF(s * 0.18, s * 0.5), QPointF(s * 0.82, s * 0.5))
    elif kind == "gear":
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.16, s * 0.16)
        p.drawEllipse(QPointF(s * 0.5, s * 0.5), s * 0.32, s * 0.32)
    elif kind == "folder":
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.28)
        path.lineTo(s * 0.42, s * 0.28)
        path.lineTo(s * 0.50, s * 0.38)
        path.lineTo(s * 0.86, s * 0.38)
        path.lineTo(s * 0.86, s * 0.78)
        path.lineTo(s * 0.14, s * 0.78)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "eye":
        path = QPainterPath()
        path.moveTo(s * 0.12, s * 0.50)
        path.quadTo(s * 0.50, s * 0.16, s * 0.88, s * 0.50)
        path.quadTo(s * 0.50, s * 0.84, s * 0.12, s * 0.50)
        p.drawPath(path)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), s * 0.12, s * 0.12)
    elif kind == "refresh":
        p.drawArc(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64), 35 * 16, 285 * 16)
        p.drawLine(QPointF(s * 0.72, s * 0.16), QPointF(s * 0.82, s * 0.34))
        p.drawLine(QPointF(s * 0.64, s * 0.34), QPointF(s * 0.82, s * 0.34))
    elif kind == "shield":
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.14)
        path.lineTo(s * 0.82, s * 0.26)
        path.lineTo(s * 0.82, s * 0.52)
        path.quadTo(s * 0.82, s * 0.76, s * 0.50, s * 0.88)
        path.quadTo(s * 0.18, s * 0.76, s * 0.18, s * 0.52)
        path.lineTo(s * 0.18, s * 0.26)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "warning":
        path = QPainterPath()
        path.moveTo(s * 0.50, s * 0.16)
        path.lineTo(s * 0.88, s * 0.82)
        path.lineTo(s * 0.12, s * 0.82)
        path.closeSubpath()
        p.drawPath(path)
        p.drawLine(QPointF(s * 0.50, s * 0.42), QPointF(s * 0.50, s * 0.60))
        p.drawPoint(QPointF(s * 0.50, s * 0.72))

    p.end()
    return QIcon(pm)
