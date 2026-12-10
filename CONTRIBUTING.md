# Contributing to `folio`

Contributions, bug reports, and platform fixes (especially Windows PowerShell and Linux terminal edge cases) are welcome.

## Development Setup

```bash
git clone https://github.com/jav201/folio.git
cd folio
python -m venv .venv
# Activate .venv, then:
pip install -e ".[dev]"
pytest -v
```

## Engineering & UI Guardrails

Please preserve these core invariants in any pull request:

1. **Tight screen economy:** Vertical chrome overhead must remain `≤ 20%` at `120×34` and `80×24` (currently `11.8%` at `120×34` and `16.7%` at `80×24`).
2. **Windows-first + POSIX parity:** Avoid POSIX-only assumptions, use 1-cell narrow glyphs that render cleanly in Windows Terminal, and keep OS seams testable on Linux and Windows.
3. **Safety first:** Never introduce `shell=True`, silent file overwrites, permanent deletion, or unguarded symlink/Zip-Slip traversal.
4. **Tests verify intent:** Add headless unit tests for domain logic (`src/folio/*.py`) and Textual Pilot integration tests (`tests/test_*_ui.py` or `tests/test_app_pilot.py`) for UI behavior.
5. **Small, focused PRs:** Keep pull requests scoped to one feature or bug fix and ensure `pytest -v` passes cleanly on both Linux and Windows CI.
