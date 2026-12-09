"""Colour and typography tokens shared by every UnStickCode widget.

Widgets must read colours from the active :class:`Palette` instead of hard-coding
hex values, so the dark ("Graphite") and light ("Paper") themes stay consistent.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields


@dataclass(frozen=True)
class SyntaxColors:
    text: str
    keyword: str
    builtin: str
    function: str
    string: str
    number: str
    constant: str
    comment: str
    operator: str
    bracket: str
    error: str


@dataclass(frozen=True)
class Palette:
    name: str
    is_dark: bool

    # surfaces (darkest/lightest first)
    bg_app: str          # window background behind panels, activity bar
    bg_base: str         # editor and canvases
    bg_panel: str        # side bars and tool windows
    bg_elevated: str     # cards, popups, menus, tooltips
    bg_hover: str
    bg_selected: str
    bg_input: str

    border: str
    border_strong: str

    text_primary: str
    text_secondary: str
    text_muted: str
    text_disabled: str
    text_on_accent: str

    accent: str          # brand amber: primary actions, current execution line, focus
    accent_hover: str
    accent_soft: str     # translucent accent for backgrounds (#AARRGGBB)
    success: str
    success_soft: str
    error: str
    error_soft: str
    warning: str
    warning_soft: str
    info: str
    info_soft: str

    # editor specifics
    editor_current_line: str
    editor_selection: str
    editor_line_number: str
    editor_line_number_active: str
    editor_exec_line: str      # background of the line about to run
    editor_prev_line: str      # background of the line that just ran
    editor_inline_value: str   # ghost text showing variable values while debugging

    # visualizer specifics
    viz_frame: str
    viz_frame_active: str
    viz_frame_header: str
    viz_object: str
    viz_cell: str
    viz_cell_border: str
    viz_arrow: str
    viz_read: str              # list cell that was just read
    viz_write: str             # list cell that was just written
    viz_changed: str           # flash colour for a variable that changed

    syntax: SyntaxColors = field(default=None)  # type: ignore[assignment]

    def as_dict(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if isinstance(value, str):
                out[f.name] = value
        for f in fields(self.syntax):
            out[f"syntax_{f.name}"] = getattr(self.syntax, f.name)
        return out


GRAPHITE = Palette(
    name="Graphite",
    is_dark=True,
    bg_app="#121418",
    bg_base="#17191E",
    bg_panel="#1C1F25",
    bg_elevated="#23272E",
    bg_hover="#2A2F37",
    bg_selected="#323843",
    bg_input="#14161A",
    border="#2A2E35",
    border_strong="#3A3F48",
    text_primary="#E4E6EA",
    text_secondary="#A9AFB9",
    text_muted="#757C88",
    text_disabled="#4C525C",
    text_on_accent="#1A1407",
    accent="#F0A441",
    accent_hover="#F5B562",
    accent_soft="#2EF0A441",
    success="#6CC28A",
    success_soft="#246CC28A",
    error="#EF6B5E",
    error_soft="#26EF6B5E",
    warning="#E7C35A",
    warning_soft="#24E7C35A",
    info="#6AA8E8",
    info_soft="#246AA8E8",
    editor_current_line="#1D2026",
    editor_selection="#2C4462",
    editor_line_number="#4A505A",
    editor_line_number_active="#A9AFB9",
    editor_exec_line="#24F0A441",
    editor_prev_line="#146CC28A",
    editor_inline_value="#8A8F99",
    viz_frame="#1F2329",
    viz_frame_active="#262B33",
    viz_frame_header="#2B3038",
    viz_object="#20242A",
    viz_cell="#272C34",
    viz_cell_border="#3A404A",
    viz_arrow="#8E96A3",
    viz_read="#6AA8E8",
    viz_write="#F0A441",
    viz_changed="#F0A441",
    syntax=SyntaxColors(
        text="#DADDE2",
        keyword="#E59A62",
        builtin="#E2C08D",
        function="#7FB4E8",
        string="#9CCB7E",
        number="#D7A0E8",
        constant="#D7A0E8",
        comment="#6B7380",
        operator="#C3C8D0",
        bracket="#AEB4BE",
        error="#EF6B5E",
    ),
)

PAPER = Palette(
    name="Paper",
    is_dark=False,
    bg_app="#ECE9E2",
    bg_base="#FBFAF7",
    bg_panel="#F4F2ED",
    bg_elevated="#FFFFFF",
    bg_hover="#E9E5DC",
    bg_selected="#DFDACE",
    bg_input="#FFFFFF",
    border="#DEDAD0",
    border_strong="#C9C3B6",
    text_primary="#1F2328",
    text_secondary="#4F5863",
    text_muted="#858C95",
    text_disabled="#B4B8BD",
    text_on_accent="#FFFFFF",
    accent="#C47612",
    accent_hover="#AD670E",
    accent_soft="#26C47612",
    success="#2F8F57",
    success_soft="#1F2F8F57",
    error="#C8402F",
    error_soft="#1FC8402F",
    warning="#A87A00",
    warning_soft="#1FA87A00",
    info="#2E6DB4",
    info_soft="#1F2E6DB4",
    editor_current_line="#F3F0E8",
    editor_selection="#CFE0F5",
    editor_line_number="#B2B0A8",
    editor_line_number_active="#4F5863",
    editor_exec_line="#2EC47612",
    editor_prev_line="#1A2F8F57",
    editor_inline_value="#8C8A82",
    viz_frame="#FFFFFF",
    viz_frame_active="#FFFDF7",
    viz_frame_header="#F1EEE6",
    viz_object="#FFFFFF",
    viz_cell="#FAF8F3",
    viz_cell_border="#CFC9BC",
    viz_arrow="#6F7782",
    viz_read="#2E6DB4",
    viz_write="#C47612",
    viz_changed="#C47612",
    syntax=SyntaxColors(
        text="#1F2328",
        keyword="#B0521A",
        builtin="#8A6100",
        function="#1F5FA6",
        string="#3B7D2A",
        number="#8E3FB0",
        constant="#8E3FB0",
        comment="#8A919A",
        operator="#4F5863",
        bracket="#5A626C",
        error="#C8402F",
    ),
)

THEMES: dict[str, Palette] = {"graphite": GRAPHITE, "paper": PAPER}


@dataclass(frozen=True)
class Typography:
    ui_family: str = "Inter"
    code_family: str = "JetBrains Mono"
    ui_fallbacks: tuple[str, ...] = ("Segoe UI", "SF Pro Text", "Helvetica Neue", "Arial")
    code_fallbacks: tuple[str, ...] = ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "monospace")
    ui_size: int = 13          # px, body text
    ui_small: int = 11         # px, captions, badges
    ui_title: int = 15         # px, panel titles
    ui_heading: int = 20       # px, page headings (lessons, progress)
    code_size: int = 14        # px, editor default
    radius_small: int = 4
    radius: int = 6
    radius_large: int = 10
    spacing: int = 8           # base grid unit is 4px; most gaps are 8px


TYPOGRAPHY = Typography()

_current: Palette = GRAPHITE


def current_palette() -> Palette:
    """Return the palette of the active theme."""
    return _current


def set_current_palette(palette: Palette) -> None:
    global _current
    _current = palette
