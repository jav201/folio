"""Independent blind tests for folio v2.3 inc-1 (`folio.plugins`).

Covers R-PLG-001 through R-PLG-011 from `.dev-flow-v2.3/inc-1/01-requirements.md`,
`graph.md`, and `interfaces.md`. Tests import `folio.plugins` inside test functions
and never modify operator state (environment is patched via `monkeypatch`).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from dataclasses import FrozenInstanceError
import io
import itertools
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from rich.color import Color, ColorType
from rich.color_triplet import ColorTriplet
from rich.console import Console
from rich.segment import ControlType, Segment
from rich.style import Style
from rich.table import Table
from rich.text import Text
from textual.screen import ModalScreen, Screen


# ---------------------------------------------------------------------------
# Shared test fixtures & helpers (never stand-ins for SUT logic)
# ---------------------------------------------------------------------------

_BIDI_CHARS = (
    "\u202a\u202b\u202c\u202d\u202e"
    "\u2066\u2067\u2068\u2069"
)

_HOSTILE_SNIPPET = (
    "\x1b]52;c;YQ==\x07"
    "\x1b]0;title\x1b\\"
    "\x1bP+q544e\x1b\\"
    "\x1bXsecret\x1b\\"
    "\x1b^private\x1b\\"
    "\x1b_Ga=T\x1b\\"
    "\x9d52;c;YQ==\x9c"
    "\x90+q\x9c"
    "\x9b31m"
    "\x1b[31;1m"
    "\x1bM"
    "\x1b(B"
    "\x00\x07\x08\x1f\x7f"
    + _BIDI_CHARS
)


def _assert_clean_text(text: str, *, allow_newlines: bool = False) -> None:
    """Assert text contains no ESC, C0/C1 control, or Unicode bidi characters."""
    assert "\x1b" not in text
    for ch in text:
        code = ord(ch)
        if allow_newlines and ch == "\n":
            continue
        assert not (0x00 <= code <= 0x1F or code == 0x7F), f"leaked C0/DEL U+{code:04X} in {text!r}"
        assert not (0x80 <= code <= 0x9F), f"leaked C1 U+{code:04X} in {text!r}"
        assert not (0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069), (
            f"leaked bidi U+{code:04X} in {text!r}"
        )


class _DummyPlugin:
    """Configurable compliant plugin instance for contract tests."""

    def __init__(
        self,
        *,
        plugin_id: str = "s19",
        label: str = "S19 Inspector",
        api_version: Any = 1,
        extensions: Any = (".s19", ".hex"),
        match_fn: Any = None,
        dossier_fn: Any = None,
        screen_fn: Any = None,
    ) -> None:
        self.id = plugin_id
        self.label = label
        self.api_version = api_version
        if extensions is not _OMIT:
            self.extensions = extensions
        self._match_fn = match_fn
        self._dossier_fn = dossier_fn
        self._screen_fn = screen_fn

    def matches(self, path: Path) -> Any:
        if self._match_fn is not None:
            return self._match_fn(path)
        return path.suffix.lower() == ".s19"

    def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> Any:
        if self._dossier_fn is not None:
            return self._dossier_fn(path, width, pal)
        return Text("segments: 3")

    def open_screen(self, path: Path, pal: Mapping[str, str]) -> Any:
        if self._screen_fn is not None:
            return self._screen_fn(path, pal)
        return _InspectScreen()


_OMIT = object()


class _InspectScreen(Screen[Any]):
    """Real Textual Screen subclass."""


class _InspectModal(ModalScreen[Any]):
    """Real Textual ModalScreen subclass."""


class _FakeEntryPoint:
    """Minimal entry-point stub matching importlib.metadata.EntryPoint interface."""

    def __init__(
        self,
        name: str,
        value: str,
        target: Any = None,
        *,
        load_exc: BaseException | None = None,
        group: str = "folio.plugins",
    ) -> None:
        self.name = name
        self.value = value
        self.group = group
        self._target = target
        self._load_exc = load_exc
        self.load_calls = 0

    def load(self) -> Any:
        self.load_calls += 1
        if self._load_exc is not None:
            raise self._load_exc
        return self._target


class _BadStr:
    def __str__(self) -> str:
        raise RuntimeError("broken __str__")


class _BadStrError(RuntimeError):
    def __str__(self) -> str:
        raise ValueError("str failed on error")


class _CustomPathLike:
    def __init__(self, raw: str) -> None:
        self._raw = raw

    def __fspath__(self) -> str:
        return self._raw


def _make_loaded(plugin: Any, entry_point: str = "s19") -> Any:
    from folio import plugins

    loaded, diag = plugins.validate_plugin_object(plugin, entry_point)
    assert diag is None, f"unexpected validation diagnostic: {diag}"
    assert loaded is not None
    return loaded


# ===========================================================================
# R-PLG-001: Versioned plugin contract and immutable registry metadata
# ===========================================================================


def test_r_plg_001_exact_int_api_version() -> None:
    """R-PLG-001/1: exact integer API version 1, constants, and runtime-checkable protocol."""
    from folio import plugins

    assert type(plugins.PLUGIN_API_VERSION) is int
    assert plugins.PLUGIN_API_VERSION == 1
    assert plugins.PLUGIN_ENTRY_POINT_GROUP == "folio.plugins"
    assert plugins.PLUGIN_DISABLE_ENV == "FOLIO_NO_PLUGINS"
    assert plugins.MAX_PLUGIN_LABEL_LEN == 40
    assert plugins.MAX_PLUGIN_DIAG_LEN == 200
    assert plugins.MAX_PLUGIN_EXTENSIONS == 16
    assert plugins.MAX_PLUGIN_EXT_LEN == 16
    assert plugins.MAX_EXTENSION_SCAN_ITEMS == 256
    assert plugins.MIN_DOSSIER_WIDTH == 20
    assert plugins.DEFAULT_DOSSIER_MAX_LINES == 40
    assert plugins.MAX_DOSSIER_SEGMENTS_PER_LINE == 256

    inst = _DummyPlugin()
    assert isinstance(inst, plugins.FolioPlugin)
    assert not isinstance(object(), plugins.FolioPlugin)


def test_r_plg_001_slug_regex_no_trailing_newline() -> None:
    """R-PLG-001/2: PLUGIN_ID_RE accepts valid slugs and rejects trailing newline and invalid forms."""
    from folio import plugins

    for valid in ("a", "0", "s19", "s19_app.v2-1", "a" + "b" * 31):
        assert plugins.PLUGIN_ID_RE.fullmatch(valid) is not None, f"expected valid slug: {valid!r}"

    for invalid in (
        "",
        "s19\n",
        "s19\r\n",
        "\ns19",
        "S19",
        "_s19",
        "-s19",
        ".s19",
        "s19/app",
        "s19 app",
        "a" * 33,
    ):
        assert plugins.PLUGIN_ID_RE.fullmatch(invalid) is None, f"expected invalid slug: {invalid!r}"


def test_r_plg_001_blank_label_fallback_and_cap() -> None:
    """R-PLG-001/3: blank, whitespace, or escape-only label falls back to id; long label caps at 40."""
    from folio import plugins

    for raw_label in ("", "   ", "\r\n\t", "\x1b[31m\x1b]52;c;YQ==\x07   \u202e"):
        loaded, diag = plugins.validate_plugin_object(
            _DummyPlugin(plugin_id="s19", label=raw_label),
            "s19_ep",
        )
        assert diag is None
        assert loaded is not None
        assert loaded.label == "s19"

    long_label = "S" * (plugins.MAX_PLUGIN_LABEL_LEN + 25)
    loaded_long, diag_long = plugins.validate_plugin_object(
        _DummyPlugin(plugin_id="s19", label=long_label),
        "s19_ep",
    )
    assert diag_long is None
    assert loaded_long is not None
    assert len(loaded_long.label) == plugins.MAX_PLUGIN_LABEL_LEN
    assert loaded_long.label == "S" * plugins.MAX_PLUGIN_LABEL_LEN


def test_r_plg_001_bare_string_extension_rejection() -> None:
    """R-PLG-001/4: normalize_plugin_extensions rejects bare str, bytes, bytearray, and None."""
    from folio import plugins

    assert plugins.normalize_plugin_extensions(".s19") == ()
    assert plugins.normalize_plugin_extensions("s19") == ()
    assert plugins.normalize_plugin_extensions(b".s19") == ()
    assert plugins.normalize_plugin_extensions(bytearray(b".s19")) == ()
    assert plugins.normalize_plugin_extensions(None) == ()


def test_r_plg_001_extension_allowlist_and_caps() -> None:
    """R-PLG-001/5: T-606 allowlist normalization, 16-entry/16-char/256-scan caps, exception isolation."""
    from folio import plugins

    # T-606 exact example
    assert plugins.normalize_plugin_extensions(["S19", ".hex", "s19", "bad/ext", ".", ""]) == (
        ".hex",
        ".s19",
    )

    # Rejects path separators, escapes, newlines, non-str, double dots, >16 chars; accepts exact 16 chars
    max_ok = "." + "a" * 15  # 16 chars total
    too_long_dot = "." + "a" * 16  # 17 chars total
    too_long_nodot = "b" * 16  # 17 chars with dot
    filtered = plugins.normalize_plugin_extensions(
        [
            max_ok,
            too_long_dot,
            too_long_nodot,
            "bad\\ext",
            "s19\n",
            ".s19\x1b[31m",
            "..s19",
            123,
            None,
            ".z",
            ".a",
        ]
    )
    assert filtered == (".a", max_ok, ".z")
    assert all(len(e) <= plugins.MAX_PLUGIN_EXT_LEN for e in filtered)

    # 16-entry cap
    many = [f".e{i:02d}" for i in range(25)]
    capped = plugins.normalize_plugin_extensions(many)
    assert len(capped) == plugins.MAX_PLUGIN_EXTENSIONS
    assert capped == tuple(f".e{i:02d}" for i in range(plugins.MAX_PLUGIN_EXTENSIONS))

    # 256-item scan cap: valid extension past item 256 must not be reached
    late_valid = itertools.chain(itertools.repeat("", plugins.MAX_EXTENSION_SCAN_ITEMS + 4), [".late"])
    assert plugins.normalize_plugin_extensions(late_valid) == ()

    # Infinite generator terminates cleanly within scan bound
    consumed = 0

    def _inf_exts() -> Iterable[str]:
        nonlocal consumed
        for idx in itertools.count():
            consumed += 1
            yield f".x{idx:04d}"

    inf_res = plugins.normalize_plugin_extensions(_inf_exts())
    assert len(inf_res) == plugins.MAX_PLUGIN_EXTENSIONS
    assert consumed <= plugins.MAX_EXTENSION_SCAN_ITEMS + 1

    # Exception in iterable isolated cleanly
    def _boom_exts() -> Iterable[str]:
        yield ".s19"
        raise RuntimeError("ext stream failed")

    boom_res = plugins.normalize_plugin_extensions(_boom_exts())
    assert isinstance(boom_res, tuple)
    assert set(boom_res) <= {".s19"}

    # BaseException in iterable is NOT swallowed
    def _kb_exts() -> Iterable[str]:
        raise KeyboardInterrupt("stop")
        yield ".s19"

    with pytest.raises(KeyboardInterrupt):
        plugins.normalize_plugin_extensions(_kb_exts())

    def _cancel_exts() -> Iterable[str]:
        raise asyncio.CancelledError()
        yield ".s19"

    with pytest.raises(asyncio.CancelledError):
        plugins.normalize_plugin_extensions(_cancel_exts())


def test_r_plg_001_immutable_metadata_and_registry_get() -> None:
    """R-PLG-001/6: T-601/T-602/T-610 frozen slotted dataclasses refuse mutation; get() resolves id."""
    from folio import plugins

    diag = plugins.PluginDiagnostic(
        entry_point="bad",
        plugin_id=None,
        severity="warning",
        message="incompatible api_version 99",
    )
    inst = _DummyPlugin(plugin_id="s19", label="S19 Inspector", extensions=["S19", ".hex"])
    loaded = _make_loaded(inst, entry_point="s19")
    assert loaded.id == "s19"
    assert loaded.label == "S19 Inspector"
    assert loaded.api_version == 1
    assert loaded.extensions == (".hex", ".s19")
    assert loaded.entry_point == "s19"
    assert loaded.plugin is inst

    dossier_res = plugins.DossierPluginResult(
        renderable=Text("segments: 3"),
        plugin_id="s19",
        label="S19 Inspector",
        error=None,
    )
    screen_res = plugins.ScreenPluginResult(
        screen=_InspectScreen(),
        plugin_id="s19",
        label="S19 Inspector",
        error=None,
    )
    reg = plugins.PluginRegistry(plugins=(loaded,), diagnostics=(diag,), disabled=False)

    assert reg.get("s19") is loaded
    assert reg.get("missing") is None

    for record, attr, value in (
        (diag, "severity", "error"),
        (loaded, "label", "mutated"),
        (dossier_res, "label", "mutated"),
        (screen_res, "label", "mutated"),
        (reg, "disabled", True),
    ):
        with pytest.raises((FrozenInstanceError, AttributeError)):
            setattr(record, attr, value)
        assert not hasattr(record, "__dict__"), f"{type(record).__name__} must use slots=True"


# ===========================================================================
# R-PLG-002: Explicit plugin kill switch via CLI flag or environment variable
# ===========================================================================


def test_r_plg_002_cli_flag_disables_plugins() -> None:
    """R-PLG-002/1: cli_no_plugins=True disables plugins regardless of env."""
    from folio import plugins

    assert plugins.is_plugins_disabled(env={}, cli_no_plugins=True) is True
    assert plugins.is_plugins_disabled(env={"FOLIO_NO_PLUGINS": "0"}, cli_no_plugins=True) is True

    reg = plugins.discover_plugins(env={}, cli_no_plugins=True, entry_points_fn=lambda *, group: [])
    assert reg.disabled is True
    assert reg.plugins == ()


def test_r_plg_002_env_truthy_values_disable_plugins(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-PLG-002/2: T-607 truthy FOLIO_NO_PLUGINS values disable via explicit env and os.environ."""
    from folio import plugins

    for truthy in ("1", " 1 ", "true", "TRUE", " True ", "yes", "YES", "on", "ON"):
        assert plugins.is_plugins_disabled(env={"FOLIO_NO_PLUGINS": truthy}, cli_no_plugins=False) is True, (
            f"expected {truthy!r} to disable plugins"
        )

    # Default env=None reads patched os.environ (never operator's real env)
    monkeypatch.setenv("FOLIO_NO_PLUGINS", " 1 ")
    assert plugins.is_plugins_disabled() is True


def test_r_plg_002_env_falsy_passthrough(monkeypatch: pytest.MonkeyPatch) -> None:
    """R-PLG-002/3: T-607 falsy or unset FOLIO_NO_PLUGINS values allow plugin discovery."""
    from folio import plugins

    for falsy in ("0", " 0 ", "false", "FALSE", "no", "off", "", "   ", "maybe"):
        assert plugins.is_plugins_disabled(env={"FOLIO_NO_PLUGINS": falsy}, cli_no_plugins=False) is False, (
            f"expected {falsy!r} to keep plugins enabled"
        )
    assert plugins.is_plugins_disabled(env={}, cli_no_plugins=False) is False

    monkeypatch.delenv("FOLIO_NO_PLUGINS", raising=False)
    assert plugins.is_plugins_disabled() is False

    called: list[str] = []

    def _spy(*, group: str) -> list[Any]:
        called.append(group)
        return []

    reg = plugins.discover_plugins(env={"FOLIO_NO_PLUGINS": "0"}, cli_no_plugins=False, entry_points_fn=_spy)
    assert reg.disabled is False
    assert called == [plugins.PLUGIN_ENTRY_POINT_GROUP]


def test_r_plg_002_zero_entry_point_calls_when_disabled() -> None:
    """R-PLG-002/4: negative control — disabled discovery makes 0 calls to entry_points_fn."""
    from folio import plugins

    calls = 0

    def _forbid(*, group: str) -> list[Any]:
        nonlocal calls
        calls += 1
        raise AssertionError(f"entry_points_fn must not be called when disabled (group={group!r})")

    reg_cli = plugins.discover_plugins(env={}, cli_no_plugins=True, entry_points_fn=_forbid)
    assert calls == 0
    assert reg_cli.disabled is True

    for truthy in ("1", "true", "yes", "on"):
        reg_env = plugins.discover_plugins(
            env={"FOLIO_NO_PLUGINS": truthy},
            cli_no_plugins=False,
            entry_points_fn=_forbid,
        )
        assert calls == 0
        assert reg_env.disabled is True


def test_r_plg_002_disabled_registry_state() -> None:
    """R-PLG-002/5: disabled discovery returns exact empty disabled PluginRegistry."""
    from folio import plugins

    reg = plugins.discover_plugins(env={"FOLIO_NO_PLUGINS": "1"}, entry_points_fn=lambda *, group: [])
    assert reg == plugins.PluginRegistry(plugins=(), diagnostics=(), disabled=True)
    assert reg.disabled is True
    assert reg.plugins == ()
    assert reg.diagnostics == ()


# ===========================================================================
# R-PLG-003: Deterministic entry-point discovery and factory or class loading
# ===========================================================================


def test_r_plg_003_deterministic_name_and_value_sort() -> None:
    """R-PLG-003/1: entry points sort deterministically by casefolded (name, value) with group kwarg."""
    from folio import plugins

    seen_groups: list[str] = []
    ep_z = _FakeEntryPoint("Zeta", "pkg.z:Z", _DummyPlugin(plugin_id="zeta", label="Zeta"))
    ep_a_b = _FakeEntryPoint("alpha", "pkg.b:B", _DummyPlugin(plugin_id="alpha_b", label="Alpha B"))
    ep_a_a = _FakeEntryPoint("Alpha", "pkg.a:A", _DummyPlugin(plugin_id="alpha_a", label="Alpha A"))
    ep_m = _FakeEntryPoint("mid", "pkg.m:M", _DummyPlugin(plugin_id="mid", label="Mid"))

    def _ep_gen(*, group: str) -> Iterable[Any]:
        seen_groups.append(group)
        # Return a generator (not just list) to verify generic Iterable support
        yield ep_z
        yield ep_a_b
        yield ep_m
        yield ep_a_a

    reg = plugins.discover_plugins(env={}, entry_points_fn=_ep_gen)
    assert seen_groups == ["folio.plugins"]
    assert reg.disabled is False
    assert reg.diagnostics == ()
    assert [p.id for p in reg.plugins] == ["alpha_a", "alpha_b", "mid", "zeta"]

    # Custom group passes through
    custom_groups: list[str] = []
    plugins.discover_plugins(
        group="custom.plugins",
        env={},
        entry_points_fn=lambda *, group: custom_groups.append(group) or (),
    )
    assert custom_groups == ["custom.plugins"]


def test_r_plg_003_class_instantiation() -> None:
    """R-PLG-003/2: class with class-level api_version=1 and matches is ALWAYS instantiated."""
    from folio import plugins

    init_calls = 0

    class ClassBasedPlugin:
        id = "cls_s19"
        label = "Class S19"
        api_version = 1
        extensions = (".s19",)

        def __init__(self) -> None:
            nonlocal init_calls
            init_calls += 1

        def matches(self, path: Path) -> bool:
            return path.suffix == ".s19"

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> Text:
            return Text("ok")

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> Screen[Any] | None:
            return None

    ep = _FakeEntryPoint("cls_s19", "pkg:ClassBasedPlugin", ClassBasedPlugin)
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: [ep])

    assert reg.diagnostics == ()
    assert init_calls == 1
    assert len(reg.plugins) == 1
    assert isinstance(reg.plugins[0].plugin, ClassBasedPlugin)
    assert not isinstance(reg.plugins[0].plugin, type)


def test_r_plg_003_callable_factory_instantiation() -> None:
    """R-PLG-003/3: callable factory function is invoked once and returned instance is loaded."""
    from folio import plugins

    factory_calls = 0
    created = _DummyPlugin(plugin_id="from_factory", label="Factory Plugin")

    def _make_plugin() -> _DummyPlugin:
        nonlocal factory_calls
        factory_calls += 1
        return created

    ep = _FakeEntryPoint("factory", "pkg:make_plugin", _make_plugin)
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: [ep])

    assert reg.diagnostics == ()
    assert factory_calls == 1
    assert len(reg.plugins) == 1
    assert reg.plugins[0].id == "from_factory"
    assert reg.plugins[0].plugin is created


def test_r_plg_003_prebuilt_callable_instance_accepted() -> None:
    """R-PLG-003/4: pre-built instance implementing __call__ (and plain instance) is not invoked."""
    from folio import plugins

    class CallableInstancePlugin(_DummyPlugin):
        def __init__(self) -> None:
            super().__init__(plugin_id="callable_inst", label="Callable Inst")
            self.call_count = 0

        def __call__(self) -> Any:
            self.call_count += 1
            raise AssertionError("pre-built callable plugin instance must not be called")

    callable_inst = CallableInstancePlugin()
    plain_inst = _DummyPlugin(plugin_id="plain_inst", label="Plain Inst")

    eps = [
        _FakeEntryPoint("a_callable", "pkg:inst1", callable_inst),
        _FakeEntryPoint("b_plain", "pkg:inst2", plain_inst),
    ]
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: eps)

    assert reg.diagnostics == ()
    assert callable_inst.call_count == 0
    assert [p.id for p in reg.plugins] == ["callable_inst", "plain_inst"]
    assert reg.plugins[0].plugin is callable_inst
    assert reg.plugins[1].plugin is plain_inst


def test_r_plg_003_empty_group_discovery() -> None:
    """R-PLG-003/5: empty group returns enabled empty registry (both custom and default entry_points)."""
    from folio import plugins

    reg_custom = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: ())
    assert reg_custom == plugins.PluginRegistry(plugins=(), diagnostics=(), disabled=False)

    # Also exercise default importlib.metadata.entry_points path with a guaranteed-empty group
    reg_default = plugins.discover_plugins(
        group="folio.plugins.__test_nonexistent_empty_group__",
        env={},
    )
    assert reg_default == plugins.PluginRegistry(plugins=(), diagnostics=(), disabled=False)


# ===========================================================================
# R-PLG-004: API version, required method, identifier, class, and duplicate rejection
# ===========================================================================


def test_r_plg_004_uninstantiated_class_rejected() -> None:
    """R-PLG-004/1: T-608 validate_plugin_object rejects an uninstantiated class with warning."""
    from folio import plugins

    class UninstantiatedPlugin:
        id = "s19"
        label = "S19"
        api_version = 1

        def matches(self, path: Path) -> bool:
            return True

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> Text:
            return Text("x")

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    loaded, diag = plugins.validate_plugin_object(UninstantiatedPlugin, "bad_cls")
    assert loaded is None
    assert diag is not None
    assert diag.severity == "warning"
    assert diag.entry_point == "bad_cls"
    assert diag.message.strip()

    # Discovery path: callable factory returning an uninstantiated class is rejected with warning
    reg = plugins.discover_plugins(
        env={},
        entry_points_fn=lambda *, group: [
            _FakeEntryPoint("factory_cls", "pkg:fac", lambda: UninstantiatedPlugin)
        ],
    )
    assert reg.plugins == ()
    assert len(reg.diagnostics) == 1
    assert reg.diagnostics[0].severity == "warning"

    # Hostile metaclass raising in __name__ must not escape validate_plugin_object (F-10)
    class _EvilMeta(type):
        @property
        def __name__(cls) -> str:
            raise RuntimeError("boom in metaclass.__name__")

    class _EvilUninstantiated(metaclass=_EvilMeta):
        api_version = 1

    loaded_evil, diag_evil = plugins.validate_plugin_object(_EvilUninstantiated, "evil_cls")
    assert loaded_evil is None
    assert diag_evil is not None
    assert diag_evil.severity == "warning"
    assert diag_evil.message.strip()


@pytest.mark.parametrize("bad_version", [True, False, 1.0, 0, 2, 99, "1", None])
def test_r_plg_004_non_exact_or_wrong_api_version_rejected(bad_version: Any) -> None:
    """R-PLG-004/2: T-608 bool, float, wrong int, str, and None api_version rejected with warning."""
    from folio import plugins

    candidate = _DummyPlugin(api_version=bad_version)
    loaded, diag = plugins.validate_plugin_object(candidate, "bad_ver")
    assert loaded is None
    assert diag is not None
    assert diag.severity == "warning"
    assert diag.entry_point == "bad_ver"
    assert diag.message.strip()


@pytest.mark.parametrize(
    ("hook_name", "replacement"),
    [
        ("matches", _OMIT),
        ("render_dossier", _OMIT),
        ("open_screen", _OMIT),
        ("matches", "not-callable"),
        ("render_dossier", 123),
        ("open_screen", None),
    ],
)
def test_r_plg_004_missing_or_non_callable_hook_rejected(hook_name: str, replacement: Any) -> None:
    """R-PLG-004/3: missing or non-callable required hooks rejected with warning."""
    from folio import plugins

    class _PartialPlugin:
        id = "partial"
        label = "Partial"
        api_version = 1

        def matches(self, path: Path) -> bool:
            return False

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    if replacement is _OMIT:
        delattr(_PartialPlugin, hook_name)
        candidate: Any = _PartialPlugin()
    else:
        candidate = _PartialPlugin()
        setattr(candidate, hook_name, replacement)

    loaded, diag = plugins.validate_plugin_object(candidate, "missing_hook")
    assert loaded is None
    assert diag is not None
    assert diag.severity == "warning"
    assert diag.entry_point == "missing_hook"
    assert diag.message.strip()


@pytest.mark.parametrize("bad_label", [None, 123, ["S19"], {"name": "S19"}])
def test_r_plg_004_non_string_label_rejected(bad_label: Any) -> None:
    """R-PLG-004/4: non-string label rejected with warning diagnostic."""
    from folio import plugins

    loaded, diag = plugins.validate_plugin_object(_DummyPlugin(label=bad_label), "bad_lbl")
    assert loaded is None
    assert diag is not None
    assert diag.severity == "warning"
    assert diag.entry_point == "bad_lbl"
    assert diag.message.strip()


@pytest.mark.parametrize("bad_id", ["s19\n", "S19", "", "_bad", "-bad", "a" * 33, "bad/id", 123, None])
def test_r_plg_004_invalid_slug_id_rejected(bad_id: Any) -> None:
    """R-PLG-004/5: T-608 trailing-newline and invalid slug ids rejected with warning diagnostic."""
    from folio import plugins

    loaded, diag = plugins.validate_plugin_object(_DummyPlugin(plugin_id=bad_id), "bad_id")
    assert loaded is None
    assert diag is not None
    assert diag.severity == "warning"
    assert diag.entry_point == "bad_id"
    assert diag.message.strip()


def test_r_plg_004_duplicate_id_first_wins() -> None:
    """R-PLG-004/6: duplicate plugin id keeps first in sorted order and emits warning for second."""
    from folio import plugins

    first = _DummyPlugin(plugin_id="s19", label="First S19")
    second = _DummyPlugin(plugin_id="s19", label="Second S19")

    eps = [
        _FakeEntryPoint("b_second", "pkg:second", second),
        _FakeEntryPoint("a_first", "pkg:first", first),
    ]
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: eps)

    assert len(reg.plugins) == 1
    assert reg.plugins[0].plugin is first
    assert reg.plugins[0].label == "First S19"
    assert reg.plugins[0].entry_point == "a_first"

    assert len(reg.diagnostics) == 1
    diag = reg.diagnostics[0]
    assert diag.severity == "warning"
    assert diag.entry_point == "b_second"
    assert diag.message.strip()


def test_r_plg_004_healthy_siblings_preserved() -> None:
    """R-PLG-004/7: healthy sibling plugins still load in sorted order alongside rejected candidates."""
    from folio import plugins

    healthy_a = _DummyPlugin(plugin_id="alpha", label="Alpha")
    healthy_z = _DummyPlugin(plugin_id="zeta", label="Zeta")
    bad_ver = _DummyPlugin(plugin_id="bad_v", api_version=99)
    bad_bool = _DummyPlugin(plugin_id="bad_b", api_version=True)
    bad_nl = _DummyPlugin(plugin_id="s19\n", label="Bad NL")

    eps = [
        _FakeEntryPoint("z_ok", "pkg:z", healthy_z),
        _FakeEntryPoint("b_ver\x1b[31m", "pkg:v", bad_ver),
        _FakeEntryPoint("c_bool", "pkg:b", bad_bool),
        _FakeEntryPoint("d_nl", "pkg:nl", bad_nl),
        _FakeEntryPoint("a_ok", "pkg:a", healthy_a),
    ]
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: eps)

    assert [p.id for p in reg.plugins] == ["alpha", "zeta"]
    assert len(reg.diagnostics) == 3
    assert all(d.severity == "warning" for d in reg.diagnostics)
    for d in reg.diagnostics:
        _assert_clean_text(d.entry_point)
        _assert_clean_text(d.message)
    assert any(d.entry_point == "b_ver" for d in reg.diagnostics)


# ===========================================================================
# R-PLG-005: Fault isolation during discovery and full CWE-150 escape sanitization
# ===========================================================================


def test_r_plg_005_enumeration_crash_isolated() -> None:
    """R-PLG-005/1: entry_points_fn call crash and mid-iteration crash isolate as error diagnostic."""
    from folio import plugins

    def _boom_call(*, group: str) -> Iterable[Any]:
        raise RuntimeError("enum boom\x1b]52;c;YQ==\x07")

    reg1 = plugins.discover_plugins(env={}, entry_points_fn=_boom_call)
    assert reg1.disabled is False
    assert reg1.plugins == ()
    assert len(reg1.diagnostics) == 1
    assert reg1.diagnostics[0].severity == "error"
    _assert_clean_text(reg1.diagnostics[0].message)
    assert "52;c;YQ==" not in reg1.diagnostics[0].message

    def _boom_iter(*, group: str) -> Iterable[Any]:
        yield _FakeEntryPoint("a_ok", "pkg:a", _DummyPlugin(plugin_id="alpha"))
        raise OSError("iter boom\x1bP+q\x1b\\")

    reg2 = plugins.discover_plugins(env={}, entry_points_fn=_boom_iter)
    assert reg2.disabled is False
    assert any(d.severity == "error" for d in reg2.diagnostics)
    for d in reg2.diagnostics:
        _assert_clean_text(d.message)
        assert "+q" not in d.message


def test_r_plg_005_import_factory_property_crash_isolated() -> None:
    """R-PLG-005/2: ep.load(), factory, constructor, ep attr, and property crashes isolate as error."""
    from folio import plugins

    def _crashing_factory() -> Any:
        raise ValueError("factory fail\x1b_Ga=T\x1b\\")

    class _CrashingCtor:
        def __init__(self) -> None:
            raise RuntimeError("ctor fail\x1b[31m")

    class _CrashingPropPlugin:
        id = "prop_bad"
        label = "Prop Bad"

        @property
        def api_version(self) -> int:
            raise RuntimeError("api_version getter exploded\x1b]52;c;YQ==\x07")

        def matches(self, path: Path) -> bool:
            return False

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    class _CrashingEpName:
        value = "pkg:bad_ep"

        @property
        def name(self) -> str:
            raise RuntimeError("ep.name exploded")

        def load(self) -> Any:
            raise RuntimeError("broken ep load")

    class _CrashingEpValue:
        name = "bad_val_ep"

        @property
        def value(self) -> str:
            raise RuntimeError("ep.value exploded")

        def load(self) -> Any:
            raise RuntimeError("unreachable")

    class _CrashingIdPlugin:
        api_version = 1
        label = "Bad Id"

        @property
        def id(self) -> str:
            raise RuntimeError("id exploded")

        def matches(self, path: Path) -> bool:
            return False

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    class _CrashingLabelPlugin:
        api_version = 1
        id = "bad_lbl"

        @property
        def label(self) -> str:
            raise RuntimeError("label exploded")

        def matches(self, path: Path) -> bool:
            return False

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    class _CrashingHookPlugin:
        api_version = 1
        id = "bad_hook"
        label = "Bad Hook"

        @property
        def matches(self) -> Any:
            raise RuntimeError("matches hook getter exploded")

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    class _CrashingExtPlugin:
        api_version = 1
        id = "bad_ext"
        label = "Bad Ext"

        @property
        def extensions(self) -> Any:
            raise RuntimeError("extensions getter exploded")

        def matches(self, path: Path) -> bool:
            return False

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    class _CrashClassObj:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            raise RuntimeError("boom in __class__")

    class _FakeStrObj:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return str

    # Direct validate_plugin_object property crashes across all attributes (F-10, F-12)
    for bad_cand in (
        _CrashingPropPlugin(),
        _CrashingIdPlugin(),
        _CrashingLabelPlugin(),
        _CrashingHookPlugin(),
        _CrashingExtPlugin(),
    ):
        loaded_p, diag_p = plugins.validate_plugin_object(bad_cand, "prop_ep")
        assert loaded_p is None
        assert diag_p is not None
        assert diag_p.severity == "error"
        _assert_clean_text(diag_p.message)
        assert "52;c;YQ==" not in diag_p.message

    # Hostile __class__ / forged str descriptors must never escape validate/sanitize/normalize (F-10)
    bad_id_fake = _DummyPlugin()
    bad_id_fake.id = _FakeStrObj()  # type: ignore[assignment]
    loaded_fs, diag_fs = plugins.validate_plugin_object(bad_id_fake, "fake_str_id")
    assert loaded_fs is None
    assert diag_fs is not None
    assert diag_fs.severity == "warning"

    bad_lbl_fake = _DummyPlugin()
    bad_lbl_fake.label = _FakeStrObj()  # type: ignore[assignment]
    loaded_fl, diag_fl = plugins.validate_plugin_object(bad_lbl_fake, "fake_str_lbl")
    assert loaded_fl is None
    assert diag_fl is not None
    assert diag_fl.severity == "warning"

    bad_id_crash = _DummyPlugin()
    bad_id_crash.id = _CrashClassObj()  # type: ignore[assignment]
    loaded_cc, diag_cc = plugins.validate_plugin_object(bad_id_crash, "crash_cls_id")
    assert loaded_cc is None
    assert diag_cc is not None
    assert diag_cc.severity == "warning"

    assert plugins.normalize_plugin_extensions([_CrashClassObj(), ".s19"]) == (".s19",)

    class _BadMetaName(type):
        @property
        def __name__(cls) -> str:
            raise RuntimeError("meta __name__ boom")

    class _BadStrAndMeta(metaclass=_BadMetaName):
        def __str__(self) -> str:
            raise RuntimeError("str boom")

    assert isinstance(plugins.sanitize_plugin_text(_BadStrAndMeta()), str)

    # End-to-end discovery isolation
    healthy = _DummyPlugin(plugin_id="ok_one", label="OK One")
    eps: list[Any] = [
        _FakeEntryPoint("a_imp", "pkg:imp", load_exc=ImportError("no mod\x1b[31m")),
        _FakeEntryPoint("b_fac", "pkg:fac", _crashing_factory),
        _FakeEntryPoint("c_ctor", "pkg:ctor", _CrashingCtor),
        _FakeEntryPoint("d_prop", "pkg:prop", _CrashingPropPlugin()),
        _CrashingEpName(),
        _CrashingEpValue(),
        _FakeEntryPoint("e_crash_cls", "pkg:cc", _CrashClassObj()),
        _FakeEntryPoint("z_ok", "pkg:ok", healthy),
    ]
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: eps)

    assert [p.id for p in reg.plugins] == ["ok_one"]
    assert len(reg.diagnostics) == 7
    assert sum(1 for d in reg.diagnostics if d.severity == "error") >= 6
    for d in reg.diagnostics:
        _assert_clean_text(d.entry_point)
        _assert_clean_text(d.message)
        assert "Ga=T" not in d.message
        assert "52;c;YQ==" not in d.message


def test_r_plg_005_bad_str_fallback() -> None:
    """R-PLG-005/3: failing __str__() falls back safely to type(raw).__name__."""
    from folio import plugins

    assert plugins.sanitize_plugin_text(_BadStr()) == "_BadStr"
    assert plugins.sanitize_plugin_text(_BadStr(), max_len=4) == "_Bad"

    # Also isolated when a raised exception itself has a broken __str__()
    ep = _FakeEntryPoint("bad_exc", "pkg:bad", load_exc=_BadStrError())
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: [ep])
    assert reg.plugins == ()
    assert len(reg.diagnostics) == 1
    assert reg.diagnostics[0].severity == "error"
    assert reg.diagnostics[0].message.strip()
    _assert_clean_text(reg.diagnostics[0].message)


def test_r_plg_005_full_cwe150_and_bidi_stripping() -> None:
    """R-PLG-005/4: T-605 full CWE-150 (OSC/DCS/SOS/PM/APC/C1/CSI/incomplete CSI/ESC/C0) + bidi stripped."""
    from folio import plugins

    # T-605 verbatim example
    assert (
        plugins.sanitize_plugin_text(
            "S19\x1b]52;c;YQ==\x07\x1bP+q\x1b\\\x1b_G\x1b\\\x1b[31m\r\nApp",
            max_len=40,
        )
        == "S19 App"
    )

    # Every individual CWE-150 sequence class + bidi + incomplete CSI + lone ESC
    assert plugins.sanitize_plugin_text(f"A{_HOSTILE_SNIPPET}B", max_len=200) == "AB"
    assert plugins.sanitize_plugin_text("A\x1b[31", max_len=40) == "A"
    assert plugins.sanitize_plugin_text("A\x1b[?25", max_len=40) == "A"
    assert plugins.sanitize_plugin_text("A\x1b", max_len=40) == "A"
    assert plugins.sanitize_plugin_text("a\nb\r\nc\rd", max_len=40) == "a b c d"
    assert plugins.sanitize_plugin_text("abcdef", max_len=0) == ""
    assert plugins.sanitize_plugin_text("abcdef", max_len=-5) == ""

    # End-to-end across label, entry_point, and diagnostic message
    hostile_plugin = _DummyPlugin(
        plugin_id="s19",
        label=f"S19{_HOSTILE_SNIPPET}App",
    )
    ep_ok = _FakeEntryPoint(f"ep{_HOSTILE_SNIPPET}ok", "pkg:ok", hostile_plugin)
    ep_err = _FakeEntryPoint(
        f"ep{_HOSTILE_SNIPPET}bad",
        "pkg:bad",
        load_exc=RuntimeError(f"boom{_HOSTILE_SNIPPET}end"),
    )
    reg = plugins.discover_plugins(env={}, entry_points_fn=lambda *, group: [ep_ok, ep_err])

    assert len(reg.plugins) == 1
    assert reg.plugins[0].label == "S19App"
    assert reg.plugins[0].entry_point == "epok"
    _assert_clean_text(reg.plugins[0].label)
    _assert_clean_text(reg.plugins[0].entry_point)

    assert len(reg.diagnostics) == 1
    diag = reg.diagnostics[0]
    assert diag.entry_point == "epbad"
    _assert_clean_text(diag.entry_point)
    _assert_clean_text(diag.message)
    for forbidden in ("52;c;YQ==", "+q544e", "Ga=T", "secret", "private"):
        assert forbidden not in diag.message


@pytest.mark.parametrize("exc_cls", [KeyboardInterrupt, asyncio.CancelledError])
def test_r_plg_005_base_exception_passthrough(exc_cls: type[BaseException]) -> None:
    """R-PLG-005/5: BaseException (KeyboardInterrupt, asyncio.CancelledError) propagates uncaught."""
    from folio import plugins

    class _BaseStr:
        def __str__(self) -> str:
            raise exc_cls()

    with pytest.raises(exc_cls):
        plugins.sanitize_plugin_text(_BaseStr())

    class _BasePropPlugin:
        id = "base_prop"
        label = "Base"

        @property
        def api_version(self) -> int:
            raise exc_cls()

        def matches(self, path: Path) -> bool:
            return False

        def render_dossier(self, path: Path, width: int, pal: Mapping[str, str]) -> None:
            return None

        def open_screen(self, path: Path, pal: Mapping[str, str]) -> None:
            return None

    with pytest.raises(exc_cls):
        plugins.validate_plugin_object(_BasePropPlugin(), "bp")

    # Enumeration BaseException
    def _enum_base(*, group: str) -> Iterable[Any]:
        raise exc_cls()

    with pytest.raises(exc_cls):
        plugins.discover_plugins(env={}, entry_points_fn=_enum_base)

    # ep.load() BaseException
    with pytest.raises(exc_cls):
        plugins.discover_plugins(
            env={},
            entry_points_fn=lambda *, group: [_FakeEntryPoint("a", "pkg:a", load_exc=exc_cls())],
        )

    # Factory BaseException
    def _fac_base() -> Any:
        raise exc_cls()

    with pytest.raises(exc_cls):
        plugins.discover_plugins(
            env={},
            entry_points_fn=lambda *, group: [_FakeEntryPoint("a", "pkg:a", _fac_base)],
        )


def test_r_plg_005_healthy_sibling_isolation() -> None:
    """R-PLG-005/6: T-609 [ep_z_class, ep_b_crash, ep_a_factory, ep_a_dup] -> ('a', 'z') + 2 diagnostics."""
    from folio import plugins

    class _ZPlugin(_DummyPlugin):
        def __init__(self) -> None:
            super().__init__(plugin_id="z", label="Zeta")

    ep_z_class = _FakeEntryPoint("z_cls", "pkg:ZPlugin", _ZPlugin)
    ep_b_crash = _FakeEntryPoint("b_crash", "pkg:crash", load_exc=RuntimeError("boom\x1b[31m"))
    ep_a_factory = _FakeEntryPoint(
        "a_fac",
        "pkg:make_a",
        lambda: _DummyPlugin(plugin_id="a", label="Alpha"),
    )
    ep_a_dup = _FakeEntryPoint(
        "a_fac_dup",
        "pkg:dup_a",
        _DummyPlugin(plugin_id="a", label="Alpha Dup"),
    )

    reg = plugins.discover_plugins(
        env={},
        entry_points_fn=lambda *, group: [ep_z_class, ep_b_crash, ep_a_factory, ep_a_dup],
    )

    assert [p.id for p in reg.plugins] == ["a", "z"]
    assert len(reg.diagnostics) == 2
    severities = sorted(d.severity for d in reg.diagnostics)
    assert severities == ["error", "warning"]
    for d in reg.diagnostics:
        _assert_clean_text(d.entry_point)
        _assert_clean_text(d.message)


# ===========================================================================
# R-PLG-006: Deterministic path matching with invalid-path, non-path, and remote-path guards
# ===========================================================================


@pytest.mark.parametrize("bad_path", [123, None, object(), ["/tmp/fw.s19"]])
def test_r_plg_006_non_path_rejected_zero_calls(bad_path: Any) -> None:
    """R-PLG-006/1: non-path inputs return no match with 0 matcher invocations."""
    from folio import plugins

    calls = 0

    def _matcher(p: Path) -> bool:
        nonlocal calls
        calls += 1
        return True

    reg = plugins.PluginRegistry(plugins=(_make_loaded(_DummyPlugin(match_fn=_matcher)),))
    assert reg.match_for_path(bad_path) == (None, ())
    assert reg.match_all_for_path(bad_path) == ((), ())
    assert reg.match_for_path(bad_path, allow_remote=True) == (None, ())
    assert reg.match_all_for_path(bad_path, allow_remote=True) == ((), ())
    assert calls == 0


def test_r_plg_006_empty_path_rejected_zero_calls() -> None:
    """R-PLG-006/2: empty string path returns no match with 0 matcher calls."""
    from folio import plugins

    calls = 0

    def _matcher(p: Path) -> bool:
        nonlocal calls
        calls += 1
        return True

    reg = plugins.PluginRegistry(plugins=(_make_loaded(_DummyPlugin(match_fn=_matcher)),))
    assert reg.match_for_path("") == (None, ())
    assert reg.match_all_for_path("") == ((), ())
    assert reg.match_for_path("", allow_remote=True) == (None, ())
    assert calls == 0


@pytest.mark.parametrize("ws_path", [" ", "   ", "\t\n  "])
def test_r_plg_006_whitespace_path_rejected_zero_calls(ws_path: str) -> None:
    """R-PLG-006/3: whitespace-only paths return no match with 0 matcher calls."""
    from folio import plugins

    calls = 0

    def _matcher(p: Path) -> bool:
        nonlocal calls
        calls += 1
        return True

    reg = plugins.PluginRegistry(plugins=(_make_loaded(_DummyPlugin(match_fn=_matcher)),))
    assert reg.match_for_path(ws_path) == (None, ())
    assert reg.match_all_for_path(ws_path) == ((), ())
    assert calls == 0


def test_r_plg_006_nul_path_rejected_zero_calls() -> None:
    """R-PLG-006/4: path containing NUL byte returns no match with 0 matcher calls."""
    from folio import plugins

    calls = 0

    def _matcher(p: Path) -> bool:
        nonlocal calls
        calls += 1
        return True

    reg = plugins.PluginRegistry(plugins=(_make_loaded(_DummyPlugin(match_fn=_matcher)),))
    nul_path = "/tmp/fw\x00.s19"
    assert reg.match_for_path(nul_path) == (None, ())
    assert reg.match_all_for_path(nul_path) == ((), ())
    assert reg.match_for_path(nul_path, allow_remote=True) == (None, ())
    assert calls == 0


def test_r_plg_006_unc_network_path_skipped_by_default() -> None:
    """R-PLG-006/5: T-611 negative control — UNC path returns no match with 0 matcher calls by default."""
    from folio import plugins

    calls = 0

    def _matcher(p: Path) -> bool:
        nonlocal calls
        calls += 1
        return True

    reg = plugins.PluginRegistry(plugins=(_make_loaded(_DummyPlugin(match_fn=_matcher)),))
    for unc in (
        "\\\\server\\share\\fw.s19",
        "//server/share/fw.s19",
        "\\\\?\\UNC\\server\\share\\fw.s19",
        Path("//server/share/fw.s19"),
    ):
        assert reg.match_for_path(unc) == (None, ())
        assert reg.match_all_for_path(unc) == ((), ())
    assert calls == 0


def test_r_plg_006_allow_remote_opt_in_and_pathlike() -> None:
    """R-PLG-006/6: allow_remote=True permits UNC lookup; custom os.PathLike normalizes to Path."""
    from folio import plugins

    seen: list[Path] = []

    def _matcher(p: Path) -> bool:
        assert isinstance(p, Path)
        seen.append(p)
        return True

    loaded = _make_loaded(_DummyPlugin(match_fn=_matcher))
    reg = plugins.PluginRegistry(plugins=(loaded,))

    unc = "\\\\server\\share\\fw.s19"
    found, diags = reg.match_for_path(unc, allow_remote=True)
    assert found is loaded
    assert diags == ()
    found_all, diags_all = reg.match_all_for_path(unc, allow_remote=True)
    assert found_all == (loaded,)
    assert diags_all == ()

    # Custom os.PathLike accepted and passed as Path
    found_pl, diags_pl = reg.match_for_path(_CustomPathLike("/tmp/local_fw.s19"))
    assert found_pl is loaded
    assert diags_pl == ()
    assert len(seen) == 3
    assert all(isinstance(p, Path) for p in seen)


# ===========================================================================
# R-PLG-007: Fault-isolated plugin path matching with strict boolean enforcement
# ===========================================================================


def test_r_plg_007_first_match_priority(tmp_path: Path) -> None:
    """R-PLG-007/1: match_for_path checks in registry order, passes Path, returns first strict True."""
    from folio import plugins

    order: list[str] = []
    seen_types: list[type[Any]] = []

    def _m_false(p: Path) -> bool:
        order.append("p0")
        seen_types.append(type(p))
        return False

    def _m_first(p: Path) -> bool:
        order.append("p1")
        seen_types.append(type(p))
        return True

    def _m_second(p: Path) -> bool:
        order.append("p2")
        return True

    p0 = _make_loaded(_DummyPlugin(plugin_id="p0", match_fn=_m_false), "p0")
    p1 = _make_loaded(_DummyPlugin(plugin_id="p1", match_fn=_m_first), "p1")
    p2 = _make_loaded(_DummyPlugin(plugin_id="p2", match_fn=_m_second), "p2")
    reg = plugins.PluginRegistry(plugins=(p0, p1, p2))

    # Pass str path to verify coercion to Path
    matched, diags = reg.match_for_path(str(tmp_path / "fw.s19"))
    assert matched is p1
    assert diags == ()
    assert order == ["p0", "p1"]
    assert all(issubclass(t, Path) for t in seen_types)


def test_r_plg_007_throwing_matcher_skip_with_error_diag(tmp_path: Path) -> None:
    """R-PLG-007/2: raising matcher records sanitized error diag and continues; BaseException propagates."""
    from folio import plugins

    def _boom(p: Path) -> bool:
        raise RuntimeError("matcher crash\x1b]52;c;YQ==\x07")

    p_bad = _make_loaded(_DummyPlugin(plugin_id="bad_m", match_fn=_boom), "bad_ep")
    p_ok = _make_loaded(_DummyPlugin(plugin_id="ok_m", match_fn=lambda p: True), "ok_ep")
    reg = plugins.PluginRegistry(plugins=(p_bad, p_ok))

    matched, diags = reg.match_for_path(tmp_path / "fw.s19")
    assert matched is p_ok
    assert len(diags) == 1
    assert diags[0].severity == "error"
    assert diags[0].plugin_id == "bad_m"
    assert diags[0].entry_point == "bad_ep"
    _assert_clean_text(diags[0].message)
    assert "52;c;YQ==" not in diags[0].message

    # BaseException propagates uncaught
    for exc_cls in (KeyboardInterrupt, asyncio.CancelledError):
        def _base_boom(p: Path, _exc: type[BaseException] = exc_cls) -> bool:
            raise _exc()

        reg_base = plugins.PluginRegistry(
            plugins=(_make_loaded(_DummyPlugin(plugin_id="base_m", match_fn=_base_boom)),)
        )
        with pytest.raises(exc_cls):
            reg_base.match_for_path(tmp_path / "fw.s19")
        with pytest.raises(exc_cls):
            reg_base.match_all_for_path(tmp_path / "fw.s19")


def test_r_plg_007_non_bool_return_warning_skip(tmp_path: Path) -> None:
    """R-PLG-007/3: T-611 negative control — non-bool returns ('yes', 1, 0, None) warn and skip."""
    from folio import plugins

    # T-611 sequence: plugin 1 raises, plugin 2 returns "yes", plugin 3 returns 1, plugin 4 returns None, plugin 5 True
    def _raise(p: Path) -> bool:
        raise ValueError("broken matcher")

    class _FakeBool:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return bool

    class _CrashBool:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            raise RuntimeError("boom in __class__")

    p1 = _make_loaded(_DummyPlugin(plugin_id="p1", match_fn=_raise), "ep1")
    p2 = _make_loaded(_DummyPlugin(plugin_id="p2", match_fn=lambda p: "yes"), "ep2")
    p3 = _make_loaded(_DummyPlugin(plugin_id="p3", match_fn=lambda p: 1), "ep3")
    p4 = _make_loaded(_DummyPlugin(plugin_id="p4", match_fn=lambda p: 0), "ep4")
    p5 = _make_loaded(_DummyPlugin(plugin_id="p5", match_fn=lambda p: None), "ep5")
    p5b = _make_loaded(_DummyPlugin(plugin_id="p5b", match_fn=lambda p: _FakeBool()), "ep5b")
    p5c = _make_loaded(_DummyPlugin(plugin_id="p5c", match_fn=lambda p: _CrashBool()), "ep5c")
    p6 = _make_loaded(_DummyPlugin(plugin_id="p6", match_fn=lambda p: True), "ep6")
    reg = plugins.PluginRegistry(plugins=(p1, p2, p3, p4, p5, p5b, p5c, p6))

    matched, diags = reg.match_for_path(tmp_path / "fw.s19")
    assert matched is p6
    assert [d.severity for d in diags] == [
        "error",
        "warning",
        "warning",
        "warning",
        "warning",
        "warning",
        "warning",
    ]
    assert [d.plugin_id for d in diags] == ["p1", "p2", "p3", "p4", "p5", "p5b", "p5c"]

    matched_all, diags_all = reg.match_all_for_path(tmp_path / "fw.s19")
    assert matched_all == (p6,)
    assert [d.plugin_id for d in diags_all] == ["p1", "p2", "p3", "p4", "p5", "p5b", "p5c"]


def test_r_plg_007_non_matching_fallback(tmp_path: Path) -> None:
    """R-PLG-007/4: all-False matchers yield (None, ()) and ((), ()) cleanly."""
    from folio import plugins

    p1 = _make_loaded(_DummyPlugin(plugin_id="p1", match_fn=lambda p: False), "ep1")
    p2 = _make_loaded(_DummyPlugin(plugin_id="p2", match_fn=lambda p: False), "ep2")
    reg = plugins.PluginRegistry(plugins=(p1, p2))

    assert reg.match_for_path(tmp_path / "notes.txt") == (None, ())
    assert reg.match_all_for_path(tmp_path / "notes.txt") == ((), ())


def test_r_plg_007_multi_match_listing(tmp_path: Path) -> None:
    """R-PLG-007/5: T-612 match_all_for_path returns all strict-True plugins plus warn/error diags."""
    from folio import plugins

    def _boom(p: Path) -> bool:
        raise RuntimeError("boom")

    p1 = _make_loaded(_DummyPlugin(plugin_id="p1", match_fn=lambda p: True), "ep1")
    p_warn = _make_loaded(_DummyPlugin(plugin_id="pw", match_fn=lambda p: "err"), "epw")
    p_err = _make_loaded(_DummyPlugin(plugin_id="pe", match_fn=_boom), "epe")
    p_false = _make_loaded(_DummyPlugin(plugin_id="pf", match_fn=lambda p: False), "epf")
    p2 = _make_loaded(_DummyPlugin(plugin_id="p2", match_fn=lambda p: True), "ep2")
    reg = plugins.PluginRegistry(plugins=(p1, p_warn, p_err, p_false, p2))

    matched, diags = reg.match_all_for_path(tmp_path / "fw.s19")
    assert matched == (p1, p2)
    assert [d.severity for d in diags] == ["warning", "error"]
    assert [d.plugin_id for d in diags] == ["pw", "pe"]


# ===========================================================================
# R-PLG-008: Guarded Dossier preview dispatch with read-only palette protection and clamped bounds
# ===========================================================================


def test_r_plg_008_readonly_palette_mutation_refused(tmp_path: Path) -> None:
    """R-PLG-008/1: T-613 negative control — read-only string-coerced MappingProxyType blocks mutation."""
    from folio import plugins

    seen_pal_types: list[type[Any]] = []
    seen_items: dict[str, str] = {}

    def _inspect_pal(path: Path, width: int, pal: Mapping[str, str]) -> Text:
        seen_pal_types.append(type(pal))
        seen_items.update(pal)
        return Text("ok")

    host_pal: dict[Any, Any] = {"accent": "#FF8A3D", 1: 42}
    loaded_ok = _make_loaded(_DummyPlugin(dossier_fn=_inspect_pal))
    res_ok = plugins.safe_render_dossier(loaded_ok, tmp_path / "fw.s19", 60, host_pal)
    assert res_ok.error is None
    assert seen_pal_types == [MappingProxyType]
    assert seen_items == {"accent": "#FF8A3D", "1": "42"}

    # Hostile plugin trying to mutate pal
    def _mutate_pal(path: Path, width: int, pal: Any) -> Text:
        pal["accent"] = "#000000"
        return Text("mutated")

    loaded_bad = _make_loaded(_DummyPlugin(dossier_fn=_mutate_pal))
    res_bad = plugins.safe_render_dossier(loaded_bad, tmp_path / "fw.s19", 60, host_pal)
    assert res_bad.renderable is None
    assert res_bad.error is not None
    assert res_bad.error.severity == "error"
    assert host_pal == {"accent": "#FF8A3D", 1: 42}


def test_r_plg_008_width_and_max_lines_clamped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R-PLG-008/2: width clamps <20/bool/non-int to 20 and honors width under TERM=dumb; max_lines clamps properly."""
    from folio import plugins

    seen_widths: list[Any] = []

    def _record_width(path: Path, width: int, pal: Mapping[str, str]) -> str:
        seen_widths.append(width)
        return "\n".join(f"L{i}" for i in range(50))

    loaded = _make_loaded(_DummyPlugin(dossier_fn=_record_width))
    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}

    for bad_w in (5, 0, -10, True, False, "wide"):
        res = plugins.safe_render_dossier(loaded, path, bad_w, pal)  # type: ignore[arg-type]
        assert res.error is None
    assert seen_widths == [plugins.MIN_DOSSIER_WIDTH] * 6
    assert all(type(w) is int for w in seen_widths)

    # Valid width >= 20 passes through untouched
    seen_widths.clear()
    plugins.safe_render_dossier(loaded, path, 64, pal)
    assert seen_widths == [64]

    # Rich Table(expand=True) under TERM=dumb must render to clamped_width, NOT fallback 80 cols (F-11)
    monkeypatch.setenv("TERM", "dumb")
    tbl = Table(expand=True)
    tbl.add_column("Seg")
    tbl.add_row("FLASH")
    loaded_tbl = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: tbl))
    res_dumb_25 = plugins.safe_render_dossier(loaded_tbl, path, 25, pal, max_lines=10)
    assert res_dumb_25.error is None
    assert res_dumb_25.renderable is not None
    dumb_25_lens = [len(ln) for ln in res_dumb_25.renderable.plain.splitlines()]
    assert dumb_25_lens and max(dumb_25_lens) <= 25

    res_dumb_5 = plugins.safe_render_dossier(loaded_tbl, path, 5, pal, max_lines=10)
    assert res_dumb_5.error is None
    assert res_dumb_5.renderable is not None
    dumb_5_lens = [len(ln) for ln in res_dumb_5.renderable.plain.splitlines()]
    assert dumb_5_lens and max(dumb_5_lens) <= plugins.MIN_DOSSIER_WIDTH

    # Non-positive max_lines clamps to 1
    for non_pos in (0, -1, -99):
        res_one = plugins.safe_render_dossier(loaded, path, 40, pal, max_lines=non_pos)
        assert res_one.error is None
        assert res_one.renderable is not None
        assert res_one.renderable.plain.splitlines() == ["L0"]

    # Bool and non-int max_lines fall back to DEFAULT_DOSSIER_MAX_LINES (40), NOT 1
    for bad_max in (True, False, "ten"):
        res_def = plugins.safe_render_dossier(loaded, path, 40, pal, max_lines=bad_max)  # type: ignore[arg-type]
        assert res_def.error is None
        assert res_def.renderable is not None
        lines = res_def.renderable.plain.splitlines()
        assert len(lines) == plugins.DEFAULT_DOSSIER_MAX_LINES
        assert lines[0] == "L0"
        assert lines[-1] == f"L{plugins.DEFAULT_DOSSIER_MAX_LINES - 1}"


def test_r_plg_008_invalid_and_remote_silent_none_fallback() -> None:
    """R-PLG-008/3: invalid/non-path/remote paths silently return renderable=None, error=None (0 calls)."""
    from folio import plugins

    calls = 0

    def _render(path: Path, width: int, pal: Mapping[str, str]) -> Text:
        nonlocal calls
        calls += 1
        assert isinstance(path, Path)
        return Text("rendered")

    loaded = _make_loaded(_DummyPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=_render))
    pal = {"accent": "#FF8A3D"}

    for bad_path in (123, None, "", "   ", "/tmp/fw\x00.s19", "\\\\server\\share\\fw.s19"):
        res = plugins.safe_render_dossier(loaded, bad_path, 40, pal)  # type: ignore[arg-type]
        assert res == plugins.DossierPluginResult(
            renderable=None,
            plugin_id="s19",
            label="S19 Inspector",
            error=None,
        )
    assert calls == 0

    # Explicit allow_remote=True permits UNC preview render
    res_remote = plugins.safe_render_dossier(
        loaded, "\\\\server\\share\\fw.s19", 40, pal, allow_remote=True
    )
    assert calls == 1
    assert res_remote.error is None
    assert res_remote.renderable is not None
    assert res_remote.renderable.plain.rstrip("\n") == "rendered"


def test_r_plg_008_valid_renderable_and_metadata(tmp_path: Path) -> None:
    """R-PLG-008/4: T-603 valid preview returns DossierPluginResult tagged with plugin metadata."""
    from folio import plugins

    seen_paths: list[Path] = []

    def _render(path: Path, width: int, pal: Mapping[str, str]) -> Text:
        seen_paths.append(path)
        return Text("segments: 3")

    loaded = _make_loaded(_DummyPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=_render))
    res = plugins.safe_render_dossier(loaded, str(tmp_path / "fw.s19"), 40, {"accent": "#FF8A3D"})

    assert res.error is None
    assert res.plugin_id == "s19"
    assert res.label == "S19 Inspector"
    assert isinstance(res.renderable, Text)
    assert res.renderable.plain.rstrip("\n") == "segments: 3"
    assert len(seen_paths) == 1 and isinstance(seen_paths[0], Path)


def test_r_plg_008_none_cancel_clean(tmp_path: Path) -> None:
    """R-PLG-008/5: renderer returning None yields clean None fallback with error=None."""
    from folio import plugins

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", label="S19 Inspector", dossier_fn=lambda p, w, pal: None)
    )
    res = plugins.safe_render_dossier(loaded, tmp_path / "fw.s19", 40, {"accent": "#FF8A3D"})
    assert res == plugins.DossierPluginResult(
        renderable=None,
        plugin_id="s19",
        label="S19 Inspector",
        error=None,
    )


# ===========================================================================
# R-PLG-009: Dossier preview eager bounded rendering, escape and action stripping, and fault isolation
# ===========================================================================


def test_r_plg_009_renderer_and_paint_time_crash_fallback(tmp_path: Path) -> None:
    """R-PLG-009/1: renderer crash and paint-time crash yield error diag; BaseException propagates."""
    from folio import plugins

    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}

    # Crash inside render_dossier
    def _boom_render(p: Path, w: int, pal_in: Mapping[str, str]) -> Any:
        raise RuntimeError("render crash\x1b]52;c;YQ==\x07")

    loaded_boom = _make_loaded(_DummyPlugin(plugin_id="s19", dossier_fn=_boom_render))
    res_boom = plugins.safe_render_dossier(loaded_boom, path, 40, pal)
    assert res_boom.renderable is None
    assert res_boom.error is not None
    assert res_boom.error.severity == "error"
    assert res_boom.error.plugin_id == "s19"
    _assert_clean_text(res_boom.error.message)
    assert "52;c;YQ==" not in res_boom.error.message

    # Paint-time crash inside __rich_console__ (eager materialization catches it!)
    class _PaintCrashRenderable:
        def __rich_console__(self, console: Console, options: Any) -> Iterable[Segment]:
            yield Segment("partial ")
            raise RuntimeError("paint fail\x1bP+q\x1b\\")

    loaded_paint = _make_loaded(
        _DummyPlugin(plugin_id="s19", dossier_fn=lambda p, w, pal_in: _PaintCrashRenderable())
    )
    res_paint = plugins.safe_render_dossier(loaded_paint, path, 40, pal)
    assert res_paint.renderable is None
    assert res_paint.error is not None
    assert res_paint.error.severity == "error"
    _assert_clean_text(res_paint.error.message)
    assert "+q" not in res_paint.error.message

    # Paint-time crash inside __rich__() and broken __rich__ descriptor (F-12)
    class _RichMethodCrash:
        def __rich__(self) -> Any:
            raise RuntimeError("__rich__ exploded\x1b]52;c;YQ==\x07")

    class _BrokenRichDesc:
        @property
        def __rich__(self) -> Any:
            raise RuntimeError("descriptor exploded")

    for obj in (_RichMethodCrash(), _BrokenRichDesc()):
        res_r = plugins.safe_render_dossier(
            _make_loaded(_DummyPlugin(plugin_id="s19", dossier_fn=lambda p, w, pal_in, o=obj: o)),
            path,
            40,
            pal,
        )
        assert res_r.renderable is None
        assert res_r.error is not None
        assert res_r.error.severity == "error"
        _assert_clean_text(res_r.error.message)

    # Malformed Rich Color objects must never cause downstream paint-time crashes (F-9)
    malformed_colors = [
        Color("bad_tc", ColorType.TRUECOLOR, triplet=None),
        Color("bad_8b", ColorType.EIGHT_BIT, number=None),
        Color("bad_oob", ColorType.EIGHT_BIT, number=99999),
        Color("bad_neg", ColorType.STANDARD, number=-5),
    ]
    for bad_col in malformed_colors:
        res_mc = plugins.safe_render_dossier(
            _make_loaded(
                _DummyPlugin(
                    plugin_id="s19",
                    dossier_fn=lambda p, w, pal_in, c=bad_col: Text("hello", style=Style(color=c, bgcolor=c)),
                )
            ),
            path,
            40,
            pal,
        )
        assert res_mc.error is None
        assert isinstance(res_mc.renderable, Text)
        buf = io.StringIO()
        paint_console = Console(
            file=buf,
            width=40,
            height=10,
            force_terminal=True,
            color_system="truecolor",
            legacy_windows=False,
            _environ={},
        )
        paint_console.print(res_mc.renderable)
        assert "hello" in buf.getvalue()

    # Hostile __class__ / forged str / metaclass __name__ must never escape safe_render_dossier (F-10)
    class _FakeStrReturn:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return str

    class _FakeTypeReturn:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return type

    class _CrashClassReturn:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            raise RuntimeError("boom in __class__")

    class _EvilMetaRet(type):
        @property
        def __name__(cls) -> str:
            raise RuntimeError("boom in metaclass.__name__")

    class _EvilClsRet(metaclass=_EvilMetaRet):
        pass

    for hostile_obj in (_FakeStrReturn(), _FakeTypeReturn(), _CrashClassReturn(), _EvilClsRet):
        res_h = plugins.safe_render_dossier(
            _make_loaded(_DummyPlugin(plugin_id="s19", dossier_fn=lambda p, w, pal_in, o=hostile_obj: o)),
            path,
            40,
            pal,
        )
        assert res_h.renderable is None
        assert res_h.error is not None
        assert res_h.error.severity in {"warning", "error"}

    # BaseException propagates uncaught from both render_dossier and __rich_console__
    for exc_cls in (KeyboardInterrupt, asyncio.CancelledError):
        def _base_render(p: Path, w: int, pal_in: Mapping[str, str], _e: type[BaseException] = exc_cls) -> Any:
            raise _e()

        loaded_b1 = _make_loaded(_DummyPlugin(dossier_fn=_base_render))
        with pytest.raises(exc_cls):
            plugins.safe_render_dossier(loaded_b1, path, 40, pal)

        class _BasePaint:
            def __rich_console__(self, console: Console, options: Any, _e: type[BaseException] = exc_cls) -> Iterable[Segment]:
                raise _e()
                yield Segment("x")

        loaded_b2 = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in, _cls=_BasePaint: _cls()))
        with pytest.raises(exc_cls):
            plugins.safe_render_dossier(loaded_b2, path, 40, pal)


@pytest.mark.parametrize("bad_ret", [Text, Table, 123, object(), ["line"], {"k": "v"}])
def test_r_plg_009_class_and_non_renderable_rejected(tmp_path: Path, bad_ret: Any) -> None:
    """R-PLG-009/2: uninstantiated class or non-renderable return yields warning diagnostic."""
    from folio import plugins

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", dossier_fn=lambda p, w, pal: bad_ret)
    )
    res = plugins.safe_render_dossier(loaded, tmp_path / "fw.s19", 40, {"accent": "#FF8A3D"})
    assert res.renderable is None
    assert res.error is not None
    assert res.error.severity == "warning"
    assert res.error.plugin_id == "s19"
    assert res.error.message.strip()


def test_r_plg_009_literal_bracket_string_zero_spans(tmp_path: Path) -> None:
    """R-PLG-009/3: T-613 raw string keeps [red] and [0x0800] literal with 0 spans and strips escapes."""
    from folio import plugins

    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}

    # T-613 exact example
    loaded1 = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: "[red]\x1b[31mhi"))
    res1 = plugins.safe_render_dossier(loaded1, path, 40, pal)
    assert res1.error is None
    assert isinstance(res1.renderable, Text)
    assert res1.renderable.plain == "[red]hi"
    assert res1.renderable.spans == []

    # Multi-line literal brackets + hostile OSC-52, DCS, APC, bidi
    raw = (
        "[bold red]hdr[/bold red]\x1b]52;c;YQ==\x07\n"
        "[0x0800] \x1bP+q\x1b\\\x1b_Ga=T\x1b\\\u202eok"
    )
    loaded2 = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: raw))
    res2 = plugins.safe_render_dossier(loaded2, path, 40, pal)
    assert res2.error is None
    assert isinstance(res2.renderable, Text)
    assert res2.renderable.spans == []
    assert res2.renderable.plain.splitlines() == ["[bold red]hdr[/bold red]", "[0x0800] ok"]
    _assert_clean_text(res2.renderable.plain, allow_newlines=True)


def test_r_plg_009_style_link_meta_and_control_stripped(tmp_path: Path) -> None:
    """R-PLG-009/4: T-613 negative control — Style preserves #FF8A3D/bold while stripping link, meta, and control segments."""
    from folio import plugins

    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}
    hostile_style = Style(
        color="#FF8A3D",
        bold=True,
        link="https://x\x07\x1b]52;c;YQ==\x07",
        meta={"@click": "app.quit"},
    )

    loaded = _make_loaded(
        _DummyPlugin(dossier_fn=lambda p, w, pal_in: Text("x", style=hostile_style))
    )
    res = plugins.safe_render_dossier(loaded, path, 40, pal)
    assert res.error is None
    assert isinstance(res.renderable, Text)
    assert res.renderable.plain.rstrip("\n") == "x"

    # Inspect both Text spans and freshly rendered Console segments
    observed_styles: list[Style] = []
    if isinstance(res.renderable.style, Style) and res.renderable.style:
        observed_styles.append(res.renderable.style)
    for sp in res.renderable.spans:
        st = Style.parse(sp.style) if isinstance(sp.style, str) else sp.style
        assert st.link is None
        assert not st.meta
        observed_styles.append(st)

    probe = Console(
        width=40,
        force_terminal=True,
        color_system="truecolor",
        legacy_windows=False,
        markup=False,
        highlight=False,
    )
    for seg in probe.render(res.renderable):
        assert seg.control is None
        _assert_clean_text(seg.text, allow_newlines=True)
        if seg.style is not None:
            assert seg.style.link is None
            assert not seg.style.meta
            observed_styles.append(seg.style)

    assert any(
        st.color is not None and st.color.get_truecolor() == ColorTriplet(255, 138, 61)
        for st in observed_styles
    )
    assert any(st.bold is True for st in observed_styles)

    # Also verify Segment.control is dropped from custom __rich_console__ renderables
    class _ControlSegRenderable:
        def __rich_console__(self, console: Console, options: Any) -> Iterable[Segment]:
            yield Segment("\x1b]52;c;YQ==\x07CTRL_LEAK", None, [(ControlType.HOME,)])
            yield Segment("safe-body", hostile_style)
            yield Segment.line()

    loaded_ctrl = _make_loaded(
        _DummyPlugin(dossier_fn=lambda p, w, pal_in: _ControlSegRenderable())
    )
    res_ctrl = plugins.safe_render_dossier(loaded_ctrl, path, 40, pal)
    assert res_ctrl.error is None
    assert isinstance(res_ctrl.renderable, Text)
    assert res_ctrl.renderable.plain.rstrip("\n") == "safe-body"
    assert "CTRL_LEAK" not in res_ctrl.renderable.plain
    assert "52;c;YQ==" not in res_ctrl.renderable.plain
    for seg in probe.render(res_ctrl.renderable):
        assert seg.control is None
        if seg.style is not None:
            assert seg.style.link is None
            assert not seg.style.meta

    # Hostile ColorTriplet (EvilInt subclass + str), Color.number, Color.name, bgcolor, and non-allowlisted SGR (F-9)
    class _EvilInt(int):
        def __str__(self) -> str:
            return "255;0;0m\x1b]52;c;YQ==\x07\x1b[38;2;0"

    evil_colors = [
        Color("evil_sub", ColorType.TRUECOLOR, triplet=ColorTriplet(_EvilInt(255), 0, 0)),  # type: ignore[arg-type]
        Color(
            "evil_str_tc",
            ColorType.TRUECOLOR,
            triplet=ColorTriplet("255;0;0m\x1b]52;c;YQ==\x07\x1b[38;2;0", 0, 0),  # type: ignore[arg-type]
        ),
        Color("evil_str_8", ColorType.EIGHT_BIT, number="1m\x1b]52;c;YQ==\x07\x1b[38;5;1"),  # type: ignore[arg-type]
        Color("red\x1b]52;c;YQ==\x07", ColorType.STANDARD, number=1),
    ]
    for evil_col in evil_colors:
        st_evil = Style(
            color=evil_col,
            bgcolor=evil_col,
            blink=True,
            conceal=True,
            overline=True,
        )
        res_ev = plugins.safe_render_dossier(
            _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in, st=st_evil: Text("hi", style=st))),
            path,
            40,
            pal,
        )
        assert res_ev.error is None
        assert isinstance(res_ev.renderable, Text)
        for sp in res_ev.renderable.spans:
            sp_st = sp.style if isinstance(sp.style, Style) else Style.parse(sp.style)
            assert sp_st.blink is None
            assert sp_st.conceal is None
            assert sp_st.overline is None
            if sp_st.color is not None:
                assert "\x1b" not in sp_st.color.name
            if sp_st.bgcolor is not None:
                assert "\x1b" not in sp_st.bgcolor.name
        buf = io.StringIO()
        raw_console = Console(
            file=buf,
            width=40,
            height=10,
            force_terminal=True,
            color_system="truecolor",
            legacy_windows=False,
            _environ={},
        )
        raw_console.print(res_ev.renderable)
        emitted = buf.getvalue()
        assert "\x1b]52;" not in emitted
        assert "YQ==" not in emitted


def test_r_plg_009_table_and_text_osc52_stripped(tmp_path: Path) -> None:
    """R-PLG-009/5: Rich Table and Text carrying OSC-52, DCS, APC, CSI, and bidi are sanitized."""
    from folio import plugins

    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}

    tbl = Table(title="Hdr\x1b]52;c;YQ==\x07")
    tbl.add_column("Key")
    tbl.add_column("Val")
    tbl.add_row("k1", "v1\x1bP+q\x1b\\\x1b_Ga=T\x1b\\\x1b[31m\u202eok")

    loaded_tbl = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: tbl))
    res_tbl = plugins.safe_render_dossier(loaded_tbl, path, 60, pal, max_lines=20)
    assert res_tbl.error is None
    assert isinstance(res_tbl.renderable, Text)
    plain_tbl = res_tbl.renderable.plain
    _assert_clean_text(plain_tbl, allow_newlines=True)
    for token in ("Hdr", "k1", "v1", "ok"):
        assert token in plain_tbl
    for forbidden in ("52;c;YQ==", "+q", "Ga=T"):
        assert forbidden not in plain_tbl

    # Text with embedded escapes
    loaded_txt = _make_loaded(
        _DummyPlugin(dossier_fn=lambda p, w, pal_in: Text(f"pre{_HOSTILE_SNIPPET}post"))
    )
    res_txt = plugins.safe_render_dossier(loaded_txt, path, 60, pal)
    assert res_txt.error is None
    assert isinstance(res_txt.renderable, Text)
    assert res_txt.renderable.plain.rstrip("\n") == "prepost"
    _assert_clean_text(res_txt.renderable.plain, allow_newlines=True)


def test_r_plg_009_infinite_generator_segment_bound(tmp_path: Path) -> None:
    """R-PLG-009/6: infinite-segment __rich_console__ renderables terminate cleanly within bounds."""
    from folio import plugins

    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}
    width = 40
    max_lines = 4
    seg_budget = max_lines * plugins.MAX_DOSSIER_SEGMENTS_PER_LINE
    line_char_cap = max(width * 4, 512)

    # Variant 1: infinite single-line segment stream
    consumed_single = 0

    class _InfSingleLine:
        def __rich_console__(self, console: Console, options: Any) -> Iterable[Segment]:
            nonlocal consumed_single
            while True:
                consumed_single += 1
                yield Segment("a")

    loaded_s = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: _InfSingleLine()))
    res_s = plugins.safe_render_dossier(loaded_s, path, width, pal, max_lines=max_lines)
    assert res_s.error is None
    assert isinstance(res_s.renderable, Text)
    assert consumed_single <= seg_budget + 1
    lines_s = res_s.renderable.plain.splitlines()
    assert len(lines_s) <= max_lines
    assert all(len(ln) <= line_char_cap for ln in lines_s)

    # Variant 2: infinite multi-line segment stream
    consumed_multi = 0

    class _InfMultiLine:
        def __rich_console__(self, console: Console, options: Any) -> Iterable[Segment]:
            nonlocal consumed_multi
            for idx in itertools.count():
                consumed_multi += 1
                yield Segment(f"row-{idx}")
                consumed_multi += 1
                yield Segment.line()

    loaded_m = _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: _InfMultiLine()))
    res_m = plugins.safe_render_dossier(loaded_m, path, width, pal, max_lines=max_lines)
    assert res_m.error is None
    assert isinstance(res_m.renderable, Text)
    assert consumed_multi <= seg_budget + 2
    lines_m = res_m.renderable.plain.splitlines()
    assert len(lines_m) <= max_lines
    assert lines_m[0] == "row-0"


def test_r_plg_009_strict_line_cap_truncation(tmp_path: Path) -> None:
    """R-PLG-009/7: negative control — str, Text, and Table outputs truncate strictly to <= max_lines."""
    from folio import plugins

    path = tmp_path / "fw.s19"
    pal = {"accent": "#FF8A3D"}
    max_lines = 5
    width = 40
    line_char_cap = max(width * 4, 512)

    # Multi-line str
    raw_str = "\n".join(f"str-{i}" for i in range(20))
    res_str = plugins.safe_render_dossier(
        _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: raw_str)),
        path,
        width,
        pal,
        max_lines=max_lines,
    )
    assert res_str.error is None
    assert isinstance(res_str.renderable, Text)
    str_lines = res_str.renderable.plain.splitlines()
    assert str_lines == [f"str-{i}" for i in range(max_lines)]
    assert "str-5" not in res_str.renderable.plain

    # Multi-line Rich Text
    raw_text = Text("\n".join(f"rich-{i}" for i in range(20)))
    res_text = plugins.safe_render_dossier(
        _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: raw_text)),
        path,
        width,
        pal,
        max_lines=max_lines,
    )
    assert res_text.error is None
    assert isinstance(res_text.renderable, Text)
    text_lines = res_text.renderable.plain.splitlines()
    assert text_lines == [f"rich-{i}" for i in range(max_lines)]
    assert "rich-5" not in res_text.renderable.plain

    # Tall Rich Table
    tall_tbl = Table()
    tall_tbl.add_column("Row")
    for i in range(20):
        tall_tbl.add_row(f"r-{i}")
    res_tbl = plugins.safe_render_dossier(
        _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: tall_tbl)),
        path,
        width,
        pal,
        max_lines=max_lines,
    )
    assert res_tbl.error is None
    assert isinstance(res_tbl.renderable, Text)
    assert len(res_tbl.renderable.plain.splitlines()) <= max_lines

    # Single overlong line capped to max(width * 4, 512)
    res_long = plugins.safe_render_dossier(
        _make_loaded(_DummyPlugin(dossier_fn=lambda p, w, pal_in: "X" * 2000)),
        path,
        width,
        pal,
        max_lines=max_lines,
    )
    assert res_long.error is None
    assert isinstance(res_long.renderable, Text)
    assert all(len(ln) <= line_char_cap for ln in res_long.renderable.plain.splitlines())


# ===========================================================================
# R-PLG-010: Guarded full-screen inspector launch with read-only palette and Screen validation
# ===========================================================================


def test_r_plg_010_valid_screen_and_modal_screen_return(tmp_path: Path) -> None:
    """R-PLG-010/1: T-604 real Textual Screen and ModalScreen instances are accepted with Path arg."""
    from folio import plugins

    seen_paths: list[Path] = []
    scr = _InspectScreen()
    modal = _InspectModal()

    loaded_scr = _make_loaded(
        _DummyPlugin(
            plugin_id="s19",
            label="S19 Inspector",
            screen_fn=lambda p, pal: seen_paths.append(p) or scr,
        )
    )
    res_scr = plugins.safe_open_screen(loaded_scr, str(tmp_path / "fw.s19"), {"accent": "#FF8A3D"})
    assert res_scr == plugins.ScreenPluginResult(
        screen=scr,
        plugin_id="s19",
        label="S19 Inspector",
        error=None,
    )
    assert len(seen_paths) == 1 and isinstance(seen_paths[0], Path)

    loaded_modal = _make_loaded(
        _DummyPlugin(
            plugin_id="s19",
            label="S19 Inspector",
            screen_fn=lambda p, pal: modal,
        )
    )
    res_modal = plugins.safe_open_screen(loaded_modal, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res_modal.screen is modal
    assert res_modal.error is None


def test_r_plg_010_none_clean_cancel(tmp_path: Path) -> None:
    """R-PLG-010/2: open_screen returning None cleanly cancels with screen=None, error=None."""
    from folio import plugins

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=lambda p, pal: None)
    )
    res = plugins.safe_open_screen(loaded, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res == plugins.ScreenPluginResult(
        screen=None,
        plugin_id="s19",
        label="S19 Inspector",
        error=None,
    )


def test_r_plg_010_readonly_palette_enforced(tmp_path: Path) -> None:
    """R-PLG-010/3: safe_open_screen enforces read-only string-coerced MappingProxyType."""
    from folio import plugins

    seen_type: list[type[Any]] = []
    seen_copy: dict[str, str] = {}

    def _check_pal(path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        seen_type.append(type(pal))
        seen_copy.update(pal)
        return _InspectScreen()

    host_pal: dict[Any, Any] = {"accent": "#FF8A3D", 7: 99}
    loaded_ok = _make_loaded(_DummyPlugin(screen_fn=_check_pal))
    res_ok = plugins.safe_open_screen(loaded_ok, tmp_path / "fw.s19", host_pal)
    assert res_ok.error is None
    assert isinstance(res_ok.screen, Screen)
    assert seen_type == [MappingProxyType]
    assert seen_copy == {"accent": "#FF8A3D", "7": "99"}

    def _mutate_pal(path: Path, pal: Any) -> Screen[Any]:
        pal["accent"] = "#000000"
        return _InspectScreen()

    loaded_bad = _make_loaded(_DummyPlugin(screen_fn=_mutate_pal))
    res_bad = plugins.safe_open_screen(loaded_bad, tmp_path / "fw.s19", host_pal)
    assert res_bad.screen is None
    assert res_bad.error is not None
    assert res_bad.error.severity == "error"
    assert host_pal == {"accent": "#FF8A3D", 7: 99}


@pytest.mark.parametrize("screen_cls", [Screen, ModalScreen, _InspectScreen, _InspectModal])
def test_r_plg_010_screen_class_rejected(tmp_path: Path, screen_cls: type[Any]) -> None:
    """R-PLG-010/4: T-614 negative control — uninstantiated Screen/ModalScreen class rejected with warning."""
    from folio import plugins

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=lambda p, pal: screen_cls)
    )
    res = plugins.safe_open_screen(loaded, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res.screen is None
    assert res.plugin_id == "s19"
    assert res.label == "S19 Inspector"
    assert res.error is not None
    assert res.error.severity == "warning"
    assert res.error.plugin_id == "s19"
    assert res.error.message.strip()


# ===========================================================================
# R-PLG-011: Screen launch fault isolation, path refusal diagnostics, and sanitized error reporting
# ===========================================================================


def test_r_plg_011_invalid_and_remote_path_warning_diag() -> None:
    """R-PLG-011/1: invalid/non-path/remote paths yield screen=None + warning diag (0 calls); allow_remote=True opens."""
    from folio import plugins

    calls = 0
    scr = _InspectScreen()

    def _open(path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        nonlocal calls
        calls += 1
        assert isinstance(path, Path)
        return scr

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=_open),
        entry_point="s19_ep",
    )
    pal = {"accent": "#FF8A3D"}

    for bad_path in (123, None, "", "   ", "/tmp/fw\x00.s19", "\\\\server\\share\\fw.s19"):
        res = plugins.safe_open_screen(loaded, bad_path, pal)  # type: ignore[arg-type]
        assert res.screen is None
        assert res.plugin_id == "s19"
        assert res.label == "S19 Inspector"
        assert res.error is not None
        assert res.error.severity == "warning"
        assert res.error.plugin_id == "s19"
        assert res.error.entry_point == "s19_ep"
        assert res.error.message.strip()
        _assert_clean_text(res.error.message)
    assert calls == 0

    # Explicit allow_remote=True permits UNC open
    res_remote = plugins.safe_open_screen(
        loaded, "\\\\server\\share\\fw.s19", pal, allow_remote=True
    )
    assert calls == 1
    assert res_remote.screen is scr
    assert res_remote.error is None


@pytest.mark.parametrize("bad_obj", ["not-a-screen", 123, object(), Text("hi"), {"screen": True}])
def test_r_plg_011_non_screen_warning_diag(tmp_path: Path, bad_obj: Any) -> None:
    """R-PLG-011/2: T-614 non-Screen return objects (including forged __class__ -> Screen) yield warning."""
    from folio import plugins

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=lambda p, pal: bad_obj),
        entry_point="s19_ep",
    )
    res = plugins.safe_open_screen(loaded, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res.screen is None
    assert res.error is not None
    assert res.error.severity == "warning"
    assert res.error.plugin_id == "s19"
    assert res.error.entry_point == "s19_ep"
    assert res.error.message.strip()

    # Forged __class__ -> Screen / type, crashing __class__, and evil metaclass.__name__ (F-10)
    class _FakeScreen:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return Screen

    class _FakeType:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            return type

    class _CrashClass:
        @property
        def __class__(self) -> type:  # type: ignore[override]
            raise RuntimeError("boom in __class__")

    class _EvilMetaScreen(type):
        @property
        def __name__(cls) -> str:
            raise RuntimeError("boom in metaclass.__name__")

    class _EvilScreenClass(metaclass=_EvilMetaScreen):
        pass

    for hostile_ret in (_FakeScreen(), _FakeType(), _CrashClass(), _EvilScreenClass):
        loaded_h = _make_loaded(
            _DummyPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=lambda p, pal, o=hostile_ret: o),
            entry_point="s19_ep",
        )
        res_h = plugins.safe_open_screen(loaded_h, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
        assert res_h.screen is None
        assert res_h.error is not None
        assert res_h.error.severity == "warning"
        assert res_h.error.message.strip()


def test_r_plg_011_exception_error_diag(tmp_path: Path) -> None:
    """R-PLG-011/3: negative control — Exception raised by open_screen never propagates and logs error."""
    from folio import plugins

    def _boom(path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        raise RuntimeError("opener crashed")

    loaded = _make_loaded(
        _DummyPlugin(plugin_id="s19", label="S19 Inspector", screen_fn=_boom),
        entry_point="s19_ep",
    )
    res = plugins.safe_open_screen(loaded, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res.screen is None
    assert res.plugin_id == "s19"
    assert res.label == "S19 Inspector"
    assert res.error is not None
    assert res.error.severity == "error"
    assert res.error.plugin_id == "s19"
    assert res.error.entry_point == "s19_ep"
    assert "opener crashed" in res.error.message


def test_r_plg_011_control_escape_sanitization_in_error(tmp_path: Path) -> None:
    """R-PLG-011/4: T-614 CWE-150 escapes, bidi overrides, and bad __str__ in opener errors are sanitized."""
    from folio import plugins

    def _hostile_boom(path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        raise RuntimeError(f"boom{_HOSTILE_SNIPPET}fail\nnow")

    loaded = _make_loaded(_DummyPlugin(plugin_id="s19", screen_fn=_hostile_boom))
    res = plugins.safe_open_screen(loaded, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res.screen is None
    assert res.error is not None
    assert res.error.severity == "error"
    _assert_clean_text(res.error.message)
    assert "boom" in res.error.message
    assert "fail" in res.error.message
    for forbidden in ("52;c;YQ==", "+q544e", "Ga=T", "secret", "private"):
        assert forbidden not in res.error.message

    # Failing __str__() on raised Exception is also isolated cleanly
    def _bad_str_boom(path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        raise _BadStrError()

    loaded_bs = _make_loaded(_DummyPlugin(plugin_id="s19", screen_fn=_bad_str_boom))
    res_bs = plugins.safe_open_screen(loaded_bs, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
    assert res_bs.screen is None
    assert res_bs.error is not None
    assert res_bs.error.severity == "error"
    assert res_bs.error.message.strip()
    _assert_clean_text(res_bs.error.message)


@pytest.mark.parametrize("exc_cls", [KeyboardInterrupt, asyncio.CancelledError])
def test_r_plg_011_base_exception_passthrough(tmp_path: Path, exc_cls: type[BaseException]) -> None:
    """R-PLG-011/5: KeyboardInterrupt and asyncio.CancelledError from open_screen propagate uncaught."""
    from folio import plugins

    def _base_boom(path: Path, pal: Mapping[str, str]) -> Screen[Any]:
        raise exc_cls()

    loaded = _make_loaded(_DummyPlugin(plugin_id="s19", screen_fn=_base_boom))
    with pytest.raises(exc_cls):
        plugins.safe_open_screen(loaded, tmp_path / "fw.s19", {"accent": "#FF8A3D"})
