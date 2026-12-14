"""Modern Windows 11 Fluent-inspired Light & Dark themes for DocRecover."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


def _ensure_check_svg(stroke_color: str, filename: str) -> str:
    """Create a tiny crisp checkmark SVG in %APPDATA%\\DocRecover\\icons and return QSS-safe URI."""
    base = Path(os.environ.get("APPDATA") or os.environ.get("LOCALAPPDATA") or Path.home()) / "DocRecover" / "icons"
    base.mkdir(parents=True, exist_ok=True)
    svg_path = base / filename
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 14 14">'
        f'<path d="M2.5 7.2 L5.6 10.3 L11.5 3.8" fill="none" stroke="{stroke_color}" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    if not svg_path.exists() or svg_path.read_text(encoding="utf-8") != svg:
        svg_path.write_text(svg, encoding="utf-8")
    return svg_path.as_posix()


@dataclass(frozen=True)
class ThemePalette:
    name: str
    is_dark: bool
    bg_canvas: str
    bg_surface: str
    bg_surface_alt: str
    bg_header: str
    bg_hover: str
    bg_selected: str
    border: str
    border_strong: str
    text_primary: str
    text_secondary: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_text: str
    success_bg: str
    success_fg: str
    success_border: str
    warning_bg: str
    warning_fg: str
    warning_border: str
    danger_bg: str
    danger_fg: str
    danger_border: str
    info_bg: str
    info_fg: str
    info_border: str


LIGHT_PALETTE = ThemePalette(
    name="light",
    is_dark=False,
    bg_canvas="#F3F6FA",
    bg_surface="#FFFFFF",
    bg_surface_alt="#F8FAFC",
    bg_header="#FFFFFF",
    bg_hover="#EEF4FB",
    bg_selected="#E6F2FC",
    border="#DCE3EC",
    border_strong="#B8C5D6",
    text_primary="#0F172A",
    text_secondary="#475569",
    text_muted="#64748B",
    accent="#0067C0",
    accent_hover="#0057A3",
    accent_pressed="#004887",
    accent_text="#FFFFFF",
    success_bg="#E8F8F0",
    success_fg="#0B7A4B",
    success_border="#A7E3C6",
    warning_bg="#FEF5E7",
    warning_fg="#A65E00",
    warning_border="#F7D294",
    danger_bg="#FDECEC",
    danger_fg="#B91C1C",
    danger_border="#F5B7B7",
    info_bg="#EAF4FE",
    info_fg="#0B5CAD",
    info_border="#B3D7F9",
)

DARK_PALETTE = ThemePalette(
    name="dark",
    is_dark=True,
    bg_canvas="#14171D",
    bg_surface="#1D212B",
    bg_surface_alt="#242936",
    bg_header="#1A1E27",
    bg_hover="#282E3D",
    bg_selected="#1B3552",
    border="#2E3545",
    border_strong="#455068",
    text_primary="#F1F5F9",
    text_secondary="#B8C4D6",
    text_muted="#8A98AD",
    accent="#4CC2FF",
    accent_hover="#6BCEFF",
    accent_pressed="#33B1F5",
    accent_text="#0A1420",
    success_bg="#133326",
    success_fg="#5CE0A0",
    success_border="#226347",
    warning_bg="#3A2B12",
    warning_fg="#FBBF49",
    warning_border="#6B4F1D",
    danger_bg="#3C1A1D",
    danger_fg="#FF8A8A",
    danger_border="#752E34",
    info_bg="#172E47",
    info_fg="#7AC7FF",
    info_border="#27507A",
)


def get_palette(theme_name: str) -> ThemePalette:
    return DARK_PALETTE if theme_name == "dark" else LIGHT_PALETTE


def build_stylesheet(p: ThemePalette) -> str:
    check_uri = _ensure_check_svg(
        p.accent_text,
        "check_dark.svg" if p.is_dark else "check_light.svg",
    )
    return f"""
    QMainWindow, QDialog {{
        background-color: {p.bg_canvas};
        color: {p.text_primary};
        font-family: "Segoe UI", "Tahoma", sans-serif;
        font-size: 13px;
    }}

    QWidget {{
        color: {p.text_primary};
        font-family: "Segoe UI", "Tahoma", sans-serif;
    }}

    QScrollArea {{
        background: transparent;
        border: none;
    }}
    QScrollArea > QWidget > QWidget {{
        background: transparent;
    }}

    QFrame#TopHeader {{
        background-color: {p.bg_header};
        border-bottom: 1px solid {p.border};
    }}

    QFrame#StepperBar {{
        background-color: {p.bg_surface};
        border-bottom: 1px solid {p.border};
    }}

    QFrame#Card {{
        background-color: {p.bg_surface};
        border: 1px solid {p.border};
        border-radius: 12px;
    }}

    QFrame#BottomActionBar {{
        background-color: {p.bg_surface};
        border-top: 1px solid {p.border};
    }}

    QFrame#DriveCard {{
        background-color: {p.bg_surface};
        border: 1.5px solid {p.border};
        border-radius: 12px;
    }}
    QFrame#DriveCard:hover {{
        background-color: {p.bg_hover};
        border: 1.5px solid {p.border_strong};
    }}
    QFrame#DriveCard[selected="true"] {{
        background-color: {p.bg_selected};
        border: 2px solid {p.accent};
    }}

    QFrame#TypeCard {{
        background-color: {p.bg_surface};
        border: 1.5px solid {p.border};
        border-radius: 12px;
    }}
    QFrame#TypeCard:hover {{
        background-color: {p.bg_hover};
        border: 1.5px solid {p.border_strong};
    }}
    QFrame#TypeCard[selected="true"] {{
        background-color: {p.bg_selected};
        border: 2px solid {p.accent};
    }}

    QFrame#BannerDanger {{
        background-color: {p.danger_bg};
        border: 1.5px solid {p.danger_border};
        border-radius: 10px;
    }}
    QFrame#BannerWarning {{
        background-color: {p.warning_bg};
        border: 1.5px solid {p.warning_border};
        border-radius: 10px;
    }}
    QFrame#BannerSuccess {{
        background-color: {p.success_bg};
        border: 1.5px solid {p.success_border};
        border-radius: 10px;
    }}
    QFrame#BannerInfo {{
        background-color: {p.info_bg};
        border: 1.5px solid {p.info_border};
        border-radius: 10px;
    }}

    QLabel#PageTitle {{
        font-size: 22px;
        font-weight: 700;
        color: {p.text_primary};
    }}
    QLabel#SectionTitle {{
        font-size: 16px;
        font-weight: 700;
        color: {p.text_primary};
    }}
    QLabel#Subtitle {{
        font-size: 13px;
        color: {p.text_secondary};
    }}
    QLabel#MutedLabel {{
        font-size: 12px;
        color: {p.text_muted};
    }}
    QLabel#MetricValue {{
        font-size: 26px;
        font-weight: 700;
        color: {p.text_primary};
    }}
    QLabel#MetricLabel {{
        font-size: 12px;
        font-weight: 600;
        color: {p.text_secondary};
    }}

    /* Buttons */
    QPushButton {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {p.border_strong};
        border-radius: 8px;
        padding: 8px 16px;
        font-size: 13px;
        font-weight: 600;
        min-height: 20px;
    }}
    QPushButton:hover {{
        background-color: {p.bg_hover};
        border-color: {p.accent};
    }}
    QPushButton:pressed {{
        background-color: {p.bg_selected};
    }}
    QPushButton:disabled {{
        color: {p.text_muted};
        background-color: {p.bg_surface_alt};
        border-color: {p.border};
    }}

    QPushButton#PrimaryButton {{
        background-color: {p.accent};
        color: {p.accent_text};
        border: none;
        border-radius: 10px;
        padding: 12px 28px;
        font-size: 15px;
        font-weight: 700;
        min-height: 26px;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {p.accent_hover};
    }}
    QPushButton#PrimaryButton:pressed {{
        background-color: {p.accent_pressed};
    }}
    QPushButton#PrimaryButton:disabled {{
        background-color: {p.border};
        color: {p.text_muted};
    }}

    QPushButton#DangerButton {{
        background-color: {p.danger_bg};
        color: {p.danger_fg};
        border: 1.5px solid {p.danger_border};
        border-radius: 10px;
        padding: 10px 22px;
        font-size: 14px;
        font-weight: 700;
    }}
    QPushButton#DangerButton:hover {{
        background-color: {p.danger_fg};
        color: #FFFFFF;
    }}

    QPushButton#HeaderPill {{
        background-color: {p.bg_surface_alt};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#HeaderPill:hover {{
        background-color: {p.bg_hover};
        border-color: {p.accent};
    }}

    QPushButton#AdminPillActive {{
        background-color: {p.success_bg};
        color: {p.success_fg};
        border: 1px solid {p.success_border};
        border-radius: 8px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#AdminPillLimited {{
        background-color: {p.warning_bg};
        color: {p.warning_fg};
        border: 1px solid {p.warning_border};
        border-radius: 8px;
        padding: 6px 12px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#AdminPillLimited:hover {{
        border-color: {p.warning_fg};
    }}

    QPushButton#TableActionBtn {{
        background-color: {p.bg_surface_alt};
        color: {p.accent};
        border: 1px solid {p.border};
        border-radius: 6px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 600;
        min-height: 18px;
    }}
    QPushButton#TableActionBtn:hover {{
        background-color: {p.bg_selected};
        border-color: {p.accent};
    }}

    QPushButton#QuickDriveChip {{
        background-color: {p.bg_surface_alt};
        color: {p.text_primary};
        border: 1px solid {p.border_strong};
        border-radius: 8px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 600;
    }}
    QPushButton#QuickDriveChip:hover {{
        background-color: {p.bg_selected};
        border-color: {p.accent};
    }}

    /* Inputs */
    QLineEdit, QComboBox, QSpinBox {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {p.border_strong};
        border-radius: 8px;
        padding: 8px 12px;
        font-size: 13px;
        min-height: 20px;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border: 1.5px solid {p.accent};
    }}
    QComboBox::drop-down {{
        border: none;
        width: 24px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {p.border_strong};
        selection-background-color: {p.bg_selected};
        selection-color: {p.text_primary};
        outline: 0;
    }}

    /* Progress Bars */
    QProgressBar {{
        background-color: {p.bg_surface_alt};
        border: 1px solid {p.border};
        border-radius: 7px;
        text-align: center;
        color: {p.text_primary};
        font-weight: 600;
        min-height: 14px;
    }}
    QProgressBar::chunk {{
        background-color: {p.accent};
        border-radius: 6px;
    }}

    QProgressBar#DriveUsageBar {{
        background-color: {p.bg_surface_alt};
        border: none;
        border-radius: 4px;
        max-height: 8px;
        min-height: 8px;
    }}
    QProgressBar#DriveUsageBar::chunk {{
        background-color: {p.accent};
        border-radius: 4px;
    }}

    /* Table */
    QTableWidget {{
        background-color: {p.bg_surface};
        alternate-background-color: {p.bg_surface_alt};
        color: {p.text_primary};
        gridline-color: {p.border};
        border: 1px solid {p.border};
        border-radius: 10px;
        selection-background-color: {p.bg_selected};
        selection-color: {p.text_primary};
        outline: 0;
    }}
    QHeaderView::section {{
        background-color: {p.bg_surface_alt};
        color: {p.text_secondary};
        border: none;
        border-bottom: 1px solid {p.border};
        padding: 10px 10px;
        font-weight: 700;
        font-size: 12px;
    }}
    QTableWidget::item {{
        padding: 6px 8px;
    }}

    QTextBrowser {{
        background-color: {p.bg_surface};
        color: {p.text_primary};
        border: 1px solid {p.border};
        border-radius: 8px;
        padding: 12px;
    }}

    QTabWidget::pane {{
        border: 1px solid {p.border};
        border-radius: 8px;
        background-color: {p.bg_surface};
    }}
    QTabBar::tab {{
        background-color: {p.bg_surface_alt};
        color: {p.text_secondary};
        border: 1px solid {p.border};
        border-bottom: none;
        border-top-left-radius: 6px;
        border-top-right-radius: 6px;
        padding: 7px 14px;
        margin-right: 4px;
        font-weight: 600;
    }}
    QTabBar::tab:selected {{
        background-color: {p.bg_surface};
        color: {p.accent};
    }}

    QCheckBox {{
        spacing: 8px;
        font-size: 13px;
    }}
    QCheckBox::indicator {{
        width: 18px;
        height: 18px;
        border-radius: 4px;
        border: 1.5px solid {p.border_strong};
        background-color: {p.bg_surface};
    }}
    QCheckBox::indicator:checked {{
        background-color: {p.accent};
        border-color: {p.accent};
        image: url("{check_uri}");
    }}

    QScrollBar:vertical {{
        background: transparent;
        width: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:vertical {{
        background: {p.border_strong};
        border-radius: 5px;
        min-height: 28px;
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
        height: 0px;
    }}
    QScrollBar:horizontal {{
        background: transparent;
        height: 10px;
        margin: 2px;
    }}
    QScrollBar::handle:horizontal {{
        background: {p.border_strong};
        border-radius: 5px;
        min-width: 28px;
    }}
    QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{
        width: 0px;
    }}
    """
