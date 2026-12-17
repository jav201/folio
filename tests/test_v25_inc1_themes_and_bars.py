"""FL-1 tests: 5x3 adaptive literal themes, Alt+T polarity cycling, and DATAVIZ bar laws."""
from __future__ import annotations

import colorsys
from pathlib import Path

import pytest

from folio.app import FolioApp
from folio.themes import (
    ALL_PALETTE_NAMES,
    BAR_FORMS,
    LANGUAGE_ORDER,
    NATIVE_MODE,
    PALETTE_ORDER,
    PALETTES,
    POLARITY_MODES,
    THEMES,
    next_language_key,
    next_polarity_key,
    parse_palette_key,
    render_bar,
    resolve_palette_key,
)


def _rel_luminance(hx: str) -> float:
    h = hx.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast_ratio(a: str, b: str) -> float:
    l1, l2 = sorted((_rel_luminance(a), _rel_luminance(b)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def _hls(hx: str) -> tuple[float, float, float]:
    h = hx.lstrip("#")
    r, g, b = (int(h[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
    hh, ll, ss = colorsys.rgb_to_hls(r, g, b)
    return hh * 360.0, ll, ss


def test_fifteen_adaptive_themes_wcag_hls_hue_and_carbon_nesting() -> None:
    assert len(LANGUAGE_ORDER) == 5
    assert PALETTE_ORDER == ("corgi", "darkside", "ledger", "workbench", "blueprint")
    assert len(THEMES) == 15
    assert len(ALL_PALETTE_NAMES) == 15

    # 1:1 variable parity across all 15 themes
    expected_keys = set(THEMES[0].variables.keys())
    for th in THEMES:
        assert set(th.variables.keys()) == expected_keys, f"Variable parity drift in {th.name}"
        t = th.variables
        is_hc = th.name.endswith("-hc")
        fg_floor = 7.0 if is_hc else 4.5
        bc_floor = 4.5 if is_hc else 3.0

        # Carbon 3-layer surface nesting: ground != panel != elevated
        assert len({th.background, th.surface, th.panel}) == 3, f"Surface collapse in {th.name}"
        assert th.background == t["ground"]
        assert th.surface == t["panel"]
        assert th.panel == t["elevated"]

        # AA / HC AAA contrast across all 4 surfaces and all 7 foreground roles
        for role in ("ink", "dim", "text-muted", "accent", "source", "ready", "warn", "alert"):
            for bg in ("ground", "panel", "elevated", "selected"):
                cr = _contrast_ratio(t[role], t[bg])
                assert cr >= fg_floor, f"{th.name}: {role} on {bg} CR={cr:.2f} < {fg_floor}"

        # Control border contrast >= 3.0:1 (HC >= 4.5:1)
        bcr = _contrast_ratio(t["border-control"], t["panel"])
        assert bcr >= bc_floor, f"{th.name}: border-control CR={bcr:.2f} < {bc_floor}"

        # Zero Rich 256-color HLS grey cliff (0.005 < s < 0.15)
        for k, hx in t.items():
            _, _, s = _hls(hx)
            assert not (0.005 < s < 0.15), f"{th.name}: {k}={hx} falls into HLS grey cliff (s={s:.3f})"

        # >= 20 deg hue separation across chromatic roles
        roles = ("accent", "source", "ready", "warn", "alert")
        hues = {r: _hls(t[r])[0] for r in roles}
        for i, a in enumerate(roles):
            for b in roles[i + 1 :]:
                diff = abs(hues[a] - hues[b])
                diff = min(diff, 360.0 - diff)
                assert diff >= 20.0, f"{th.name}: {a} vs {b} hue diff {diff:.1f} < 20"


def test_palette_navigation_helpers_roundtrip() -> None:
    assert next_language_key("corgi") == "darkside"
    assert next_language_key("corgi-light") == "darkside"
    assert next_language_key("blueprint-hc") == "corgi"

    # Polarity cycles dark -> light -> hc -> dark per language
    assert next_polarity_key("corgi") == "corgi-light"
    assert next_polarity_key("corgi-light") == "corgi-hc"
    assert next_polarity_key("corgi-hc") == "corgi"

    assert next_polarity_key("ledger") == "ledger-hc"
    assert next_polarity_key("ledger-hc") == "ledger-dark"
    assert next_polarity_key("ledger-dark") == "ledger"

    for lang in LANGUAGE_ORDER:
        for mode in POLARITY_MODES:
            key = resolve_palette_key(lang, mode)
            assert key in PALETTES
            assert parse_palette_key(key) == (lang, mode)
        assert resolve_palette_key(lang, NATIVE_MODE[lang]) == lang


def test_render_bar_obeys_dataviz_laws_1_3_4() -> None:
    for form in BAR_FORMS:
        # Law 4: zero and empty range draw full-width inked unlit track (never spaces)
        z = render_bar(0, 100, form, 10, "#FF7A26", "#474747").plain
        z_max = render_bar(10, 0, form, 10, "#FF7A26", "#474747").plain
        assert len(z) == 10 and z == z_max and " " not in z

        # Law 3: microbar floor — tiny positive nonzero value MUST NOT render identical to zero
        tiny = render_bar(1, 100_000, form, 10, "#FF7A26", "#474747").plain
        assert len(tiny) == 10
        assert tiny != z, f"{form}: tiny positive value vanished into zero track ({tiny!r})"

        # Law 1: greyscale carries data — 0%, 50%, 100% must have distinct plain glyphs
        mid = render_bar(50, 100, form, 10, "#FF7A26", "#474747").plain
        full = render_bar(100, 100, form, 10, "#FF7A26", "#474747").plain
        assert len({z, mid, full}) == 3, f"{form}: greyscale collision {(z, mid, full)!r}"

    # Braille specific: unlit track must be quarter-cell `⣀`, never full `⣿`
    assert render_bar(0, 100, "braille", 8, "#FF7A26", "#474747").plain == "⣀" * 8
    assert render_bar(100, 100, "braille", 8, "#FF7A26", "#474747").plain == "⣿" * 8


@pytest.mark.asyncio
async def test_pilot_alt_t_polarity_cycle_and_persistence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folio_home = tmp_path / "_isolated_folio_home"
    folio_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("FOLIO_HOME", str(folio_home))
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "demo.py").write_text("print('hi')\n", encoding="utf-8")
    bm = folio_home / "bookmarks.json"

    app = FolioApp(initial_path=ws, bookmarks_path=bm, fs_watch_enabled=False, no_plugins=True)
    async with app.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app.palette_name == "corgi"
        assert not app.screen.has_class("hc-mode")

        # Alt+T cycles corgi -> corgi-light -> corgi-hc -> corgi
        await pilot.press("alt+t")
        await pilot.pause()
        assert app.palette_name == "corgi-light"
        assert app.theme == "corgi-light"
        assert not app.screen.has_class("hc-mode")

        await pilot.press("alt+t")
        await pilot.pause()
        assert app.palette_name == "corgi-hc"
        assert app.theme == "corgi-hc"
        assert app.screen.has_class("hc-mode")

        # `t` from corgi-hc advances cleanly to darkside and clears hc-mode
        await pilot.press("t")
        await pilot.pause()
        assert app.palette_name == "darkside"
        assert not app.screen.has_class("hc-mode")

    # Saved palette persists across restarts (including polarity keys)
    app2 = FolioApp(initial_path=ws, bookmarks_path=bm, fs_watch_enabled=False, no_plugins=True)
    async with app2.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app2.palette_name == "darkside"
        await pilot.press("alt+t")
        await pilot.pause()
        assert app2.palette_name == "darkside-light"

    app3 = FolioApp(initial_path=ws, bookmarks_path=bm, fs_watch_enabled=False, no_plugins=True)
    async with app3.run_test(size=(120, 34), notifications=False) as pilot:
        await pilot.pause()
        assert app3.palette_name == "darkside-light"
