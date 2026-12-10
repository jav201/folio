# Security Policy

## Safety Design Invariants

`folio` operates directly on local filesystems and is designed around strict safety invariants:

- **No shell interpolation on paths:** External OS launchers, clipboard helpers, and tools execute through `argv` lists (`shell=False`). PowerShell commands escape every path argument as a single-quoted literal (`'...'` with `''` escaping) and reject NUL bytes.
- **No silent overwrites:** Copy, Move, and Zip creation default to `KEEP BOTH` (numbered copies) and require explicit user confirmation in a pre-flight review dialog.
- **No permanent delete:** `D` routes items through the reversible OS Trash / Windows Recycle Bin (`SHFileOperationW` with `FOF_ALLOWUNDO`, Linux `gio trash`, or XDG Trash).
- **Zip Slip protection:** `.zip` extraction validates every archive member against the resolved destination root before writing any byte.
- **Symlink & mount safety:** Metadata scanning, directory listing, and Root Finder traversal do not follow directory symlinks and do not cross filesystem mount boundaries by default.
- **Zero telemetry / offline-only:** `folio` makes no outbound network requests and stores configuration exclusively under `FOLIO_HOME` / local OS config directories.

## Reporting a Vulnerability

If you discover a security issue (such as command injection, path traversal, or unsafe file deletion):

1. **Do not** open a public GitHub issue with exploit details.
2. Use GitHub's **Private Vulnerability Reporting** ("Report a vulnerability" under the repository's **Security** tab) to share reproduction steps privately.
3. Include the affected OS, Python version, `folio` version, and minimal reproduction steps.

Maintainers will acknowledge reports promptly and coordinate a fix before public disclosure.
