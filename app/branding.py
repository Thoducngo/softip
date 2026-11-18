"""Shared SoftIP visual identity. Approved Ribbon S icon across the application."""
import base64
from pathlib import Path
from app_version import APP_VERSION

APP_NAME = "SoftIP"
DESIGN_CREDIT = "design by Thod.Ngo"
DEFAULT_UI = "glass-desk"
UI_DIR = Path(__file__).resolve().parent / "ui"


def brand_image() -> str:
    raw = (UI_DIR.parent / "assets" / "softip-brand.png").read_bytes()
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def decorate_page(html: str, *, dashboard: bool = False) -> str:
    html = html.replace("__APP_VERSION__", APP_VERSION)
    icon_uri = brand_image()
    logo = f'<img class="softip-brand-icon" src="{icon_uri}" alt="SoftIP" width="32" height="32">'
    html = html.replace('<h1 class="focus-brand">SoftIP</h1>', f'<h1 class="focus-brand" aria-label="SoftIP">{logo}</h1>')
    html = html.replace("</head>", f'<link rel="icon" type="image/png" href="{icon_uri}"></head>', 1)
    html = html.replace("Chọn người nhận từ HAVIP Assistant 3.1", "Chọn người nhận thư")
    css = (UI_DIR / "focus.css").read_text(encoding="utf-8")
    css += (UI_DIR / "glass-desk.css").read_text(encoding="utf-8")
    css += (UI_DIR / "glass-reference.css").read_text(encoding="utf-8")
    css += (UI_DIR / "glass-enhancements.css").read_text(encoding="utf-8")
    css += (UI_DIR / "theme.css").read_text(encoding="utf-8")
    css += (UI_DIR / "balanced-workspace.css").read_text(encoding="utf-8")
    if dashboard:
        css += (UI_DIR / "home-launcher.css").read_text(encoding="utf-8")
    script = (UI_DIR / "focus.js").read_text(encoding="utf-8")
    script += "\n" + (UI_DIR / "glass-desk.js").read_text(encoding="utf-8")
    script += "\n" + (UI_DIR / "glass-enhancements.js").read_text(encoding="utf-8")
    script += "\n" + (UI_DIR / "theme.js").read_text(encoding="utf-8")
    if not dashboard:
        css += (UI_DIR / "task-feedback.css").read_text(encoding="utf-8")
        script += "\n" + (UI_DIR / "task-feedback.js").read_text(encoding="utf-8")
    if dashboard:
        html = html.replace("<html ", '<html data-softip-theme="__SOFTIP_THEME__" ', 1)
    bootstrap = (UI_DIR / "theme-bootstrap.js").read_text(encoding="utf-8")
    html = html.replace("<head>", '<head><script>' + bootstrap + '</script>', 1)
    html = html.replace("</head>", '<meta name="color-scheme" content="light dark"></head>', 1)
    html = html.replace("</style>", css + "</style>", 1)
    page_class = "softip-dashboard" if dashboard else "softip-module"
    html = html.replace("<body>", f'<body class="{page_class} glass-desk">', 1)
    if dashboard:
        html = html.replace("__SOFTIP_LOGO__", "")
        gate_brand = f'<div class="softip-gate-brand">{logo}<span>{DESIGN_CREDIT}</span></div>'
        html = html.replace('<div class="gate-card">', '<div class="gate-card">' + gate_brand, 1)
    else:
        html = html.replace("</main>", f'<footer class="softip-credit">{DESIGN_CREDIT}</footer></main>', 1)
    return html.replace("</body>", "<script>" + script + "</script></body>", 1)
