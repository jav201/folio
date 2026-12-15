# Requirements, folio v2.3 plugin seam, increment 1

## User stories

**US-16.** As an operator extending folio with domain-specific file inspectors from sibling packages such as s19_app, I want a thin, versioned, fault-isolated entry-points plugin seam with an explicit disable switch, so that installed plugins integrate cleanly without coupling folio core to external packages or risking crashes from broken plugins.

## Requirements

### R-PLG-001 Versioned plugin contract and immutable registry metadata

- **Story:** US-16
- **Statement:** The system shall define a versioned plugin contract at API version 1 with normalized immutable plugin metadata holding a validated identifier, sanitized display label, and normalized lowercase dot-prefixed extension list.
- **Pass threshold:** 4/4 valid contract acceptance, label clamping, extension normalization, and immutable metadata cases
- **Negative control:** a mutant that sets the expected plugin API version constant to 2 instead of 1

### R-PLG-002 Explicit plugin kill switch via CLI flag or environment variable

- **Story:** US-16
- **Statement:** When plugin loading is disabled by the command-line no-plugins flag or a truthy disable environment variable, the system shall return a disabled empty registry without invoking entry-point discovery or importing any external plugin module.
- **Pass threshold:** 5/5 CLI flag, env truthy values, env falsy passthrough, zero entry-point calls, and disabled flag cases
- **Negative control:** a mutant that still invokes entry-point discovery when the disable environment variable is set to 1

### R-PLG-003 Deterministic entry-point discovery and factory loading

- **Story:** US-16
- **Statement:** When plugin discovery runs with plugins enabled, the system shall query the folio plugins entry-point group in deterministic sorted order, instantiate callable plugin factories or accept pre-built instances, and return all valid plugins in the registry.
- **Pass threshold:** 4/4 sorted order stability, factory instantiation, instance acceptance, and empty-group discovery cases
- **Negative control:** a mutant that skips sorting entry points or drops valid factory-created plugins

### R-PLG-004 API version, required method, identifier, and duplicate rejection

- **Story:** US-16
- **Statement:** If a discovered plugin declares an incompatible API version, omits a required callable hook, supplies an invalid identifier, or duplicates an already loaded identifier, then the system shall reject that plugin, record a diagnostic naming the entry point and reason, and continue loading valid plugins.
- **Pass threshold:** 5/5 bad API version, missing hook, invalid slug id, duplicate id first-wins, and sibling preservation cases
- **Negative control:** a mutant that accepts a plugin declaring API version 99 or overwrites the first plugin on duplicate id

### R-PLG-005 Fault isolation during discovery and control-escape sanitization

- **Story:** US-16
- **Statement:** If entry-point enumeration, module import, or plugin factory execution raises an exception or supplies hostile terminal escape sequences in metadata or error text, then the system shall catch the failure without crashing, strip ANSI, OSC, and control characters from all recorded labels and diagnostics, and preserve all healthy plugins.
- **Pass threshold:** 5/5 enumeration crash, import crash, factory crash, OSC-52/ANSI stripping, and healthy-sibling isolation cases
- **Negative control:** a mutant that leaves raw ESC or OSC-52 sequences unstripped in plugin labels or diagnostic messages

### R-PLG-006 Deterministic path matching with invalid-path and remote-path guards

- **Story:** US-16
- **Statement:** If a path supplied for plugin lookup is empty, whitespace-only, contains a NUL byte, or targets a remote network share without remote matching explicitly enabled, then the system shall return no matching plugin without invoking any plugin matcher.
- **Pass threshold:** 5/5 empty path, whitespace path, NUL path, UNC network path skip, and explicit allow-remote opt-in cases
- **Negative control:** a mutant that invokes plugin matchers on a UNC network path when remote matching is disabled

### R-PLG-007 Fault-isolated plugin path matching order

- **Story:** US-16
- **Statement:** When resolving a local path against loaded plugins, the system shall evaluate matchers in registry order, catch any matcher exception as a sanitized diagnostic without stopping lookup, and return the first matching plugin.
- **Pass threshold:** 4/4 first-match priority, throwing-matcher skip with diagnostic, non-matching fallback, and multi-match listing cases
- **Negative control:** a mutant that aborts plugin lookup on the first raising matcher instead of checking subsequent plugins

### R-PLG-008 Guarded Dossier preview dispatch with read-only palette protection

- **Story:** US-16
- **Statement:** When rendering a plugin Dossier preview for a valid local path, the system shall clamp the requested width to at least 20 columns, pass a read-only palette mapping so plugins cannot mutate host theme tokens, and return the renderable result tagged with plugin metadata.
- **Pass threshold:** 4/4 read-only palette mutation refusal, narrow-width clamp, valid renderable return, and None fallback cases
- **Negative control:** a mutant that passes the mutable host palette dict directly so a plugin can overwrite host palette keys

### R-PLG-009 Dossier preview fault isolation, output validation, and line-cap sanitization

- **Story:** US-16
- **Statement:** If a plugin Dossier renderer raises an exception, returns a non-renderable object, returns raw markup or terminal escape strings, or exceeds the configured line cap, then the system shall return no renderable with a sanitized diagnostic on fault or invalid type, sanitize string and text escapes, and truncate excessive lines cleanly.
- **Pass threshold:** 5/5 renderer crash fallback, invalid non-renderable rejection, string escape/markup neutralization, Text control-char stripping, and line-cap truncation cases
- **Negative control:** a mutant that allows raw Rich markup or ANSI escape sequences in string Dossier output or fails to truncate lines above the line cap

### R-PLG-010 Guarded full-screen inspector launch with read-only palette and Screen validation

- **Story:** US-16
- **Statement:** When launching a plugin screen for a valid local path, the system shall pass a read-only palette mapping, verify that any non-None return value is a Textual Screen instance, and return the screen result for the host to push.
- **Pass threshold:** 4/4 valid Screen return, None clean cancel, read-only palette enforcement, and invalid/remote path refusal cases
- **Negative control:** a mutant that accepts an arbitrary non-Screen object returned from the screen opener hook

### R-PLG-011 Screen launch fault isolation and sanitized error reporting

- **Story:** US-16
- **Statement:** If a plugin screen opener raises an exception or returns a non-Screen object, then the system shall return no screen and record a sanitized diagnostic message without propagating the failure to the host application.
- **Pass threshold:** 3/3 exception isolation, non-Screen diagnostic, and control-escape sanitization in error text cases
- **Negative control:** a mutant that lets an exception from the screen opener propagate unhandled out of the dispatch helper

## Slice

| Function | File | Requirements |
|---|---|---|
| sanitize_plugin_text | src/folio/plugins.py | R-PLG-001, R-PLG-005, R-PLG-009, R-PLG-011 |
| normalize_plugin_extensions | src/folio/plugins.py | R-PLG-001 |
| is_plugins_disabled | src/folio/plugins.py | R-PLG-002 |
| validate_plugin_object | src/folio/plugins.py | R-PLG-001, R-PLG-004 |
| discover_plugins | src/folio/plugins.py | R-PLG-002, R-PLG-003, R-PLG-004, R-PLG-005 |
| PluginRegistry.match_for_path | src/folio/plugins.py | R-PLG-006, R-PLG-007 |
| PluginRegistry.match_all_for_path | src/folio/plugins.py | R-PLG-006, R-PLG-007 |
| safe_render_dossier | src/folio/plugins.py | R-PLG-006, R-PLG-008, R-PLG-009 |
| safe_open_screen | src/folio/plugins.py | R-PLG-006, R-PLG-010, R-PLG-011 |
