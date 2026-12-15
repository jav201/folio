# Requirements, folio v2.3 plugin seam, increment 1

## User stories

**US-16.** As an operator extending folio with domain-specific file inspectors from sibling packages such as s19_app, I want a thin, versioned, fault-isolated entry-points plugin seam with an explicit disable switch, so that installed plugins integrate cleanly without coupling folio core to external packages or risking crashes from broken plugins.

## Requirements

### R-PLG-001 Versioned plugin contract and immutable registry metadata

- **Story:** US-16
- **Statement:** The system shall define a versioned plugin contract at exact integer API version 1 with normalized immutable plugin metadata holding a strict slug identifier without trailing newlines, a non-blank sanitized display label falling back to the identifier, and a bounded allowlisted lowercase dot-prefixed extension list rejecting bare string inputs.
- **Pass threshold:** 6/6 exact integer API version, slug regex without trailing newline, blank label fallback, bare-string extension rejection, allowlist normalization, and immutable metadata cases
- **Negative control:** a mutant that sets the expected plugin API version constant to 2 instead of 1

### R-PLG-002 Explicit plugin kill switch via CLI flag or environment variable

- **Story:** US-16
- **Statement:** When plugin loading is disabled by the command-line no-plugins flag or a truthy disable environment variable, the system shall return a disabled empty registry without invoking entry-point discovery or importing any external plugin module.
- **Pass threshold:** 5/5 CLI flag, env truthy values, env falsy passthrough, zero entry-point calls, and disabled flag cases
- **Negative control:** a mutant that still invokes entry-point discovery when the disable environment variable is set to 1

### R-PLG-003 Deterministic entry-point discovery and factory or class loading

- **Story:** US-16
- **Statement:** When plugin discovery runs with plugins enabled, the system shall query the folio plugins entry-point group deterministically sorted by entry-point name and value, always instantiate class objects and callable factories, accept pre-built instances, and return all valid plugins in deterministic order.
- **Pass threshold:** 5/5 deterministic name-and-value sort order, class instantiation, callable factory instantiation, pre-built callable instance acceptance, and empty-group discovery cases
- **Negative control:** a mutant that skips instantiating plugin class objects or drops valid factory-created plugins

### R-PLG-004 API version, required method, identifier, class, and duplicate rejection

- **Story:** US-16
- **Statement:** If a discovered plugin candidate is an uninstantiated class, declares a boolean, float, or incompatible API version, omits a required callable hook, supplies a non-string label or invalid identifier, or duplicates an already loaded identifier, then the system shall reject that candidate with a warning diagnostic naming the sanitized entry point and reason and continue loading valid plugins.
- **Pass threshold:** 7/7 uninstantiated class, bool/float/wrong API version, missing hook, non-string label, trailing-newline invalid slug id, duplicate id first-wins, and sibling preservation cases
- **Negative control:** a mutant that accepts boolean True or API version 99 or overwrites the first plugin on duplicate id

### R-PLG-005 Fault isolation during discovery and full CWE-150 escape sanitization

- **Story:** US-16
- **Statement:** If entry-point enumeration, attribute reading, module import, plugin factory execution, or string conversion raises an Exception or supplies hostile OSC, DCS, APC, CSI, control, or Unicode bidi characters in metadata or error text, then the system shall isolate the failure as an error diagnostic without catching BaseException, strip all hostile escapes from labels, entry points, and diagnostics, and preserve healthy plugins.
- **Pass threshold:** 6/6 enumeration crash, import/factory/property crash, bad-str fallback, full CWE-150 and bidi stripping, BaseException passthrough, and healthy-sibling isolation cases
- **Negative control:** a mutant that leaves raw DCS, APC, or OSC-52 sequences unstripped in plugin labels or diagnostic messages

### R-PLG-006 Deterministic path matching with invalid-path, non-path, and remote-path guards

- **Story:** US-16
- **Statement:** If a path supplied for plugin lookup is not a string or path-like object, is empty or whitespace-only, contains a NUL byte, or targets a remote network share without remote matching explicitly enabled, then the system shall return no matching plugin without invoking any plugin matcher.
- **Pass threshold:** 6/6 non-path int/None rejection, empty path, whitespace path, NUL path, UNC network path skip, and explicit allow-remote opt-in cases
- **Negative control:** a mutant that invokes plugin matchers on a UNC network path when remote matching is disabled

### R-PLG-007 Fault-isolated plugin path matching with strict boolean enforcement

- **Story:** US-16
- **Statement:** When resolving a local path against loaded plugins, the system shall evaluate matchers in deterministic registry order, require a strict boolean return value with a warning diagnostic on non-boolean results and an error diagnostic on raised Exceptions without stopping lookup, and return the first plugin returning True.
- **Pass threshold:** 5/5 first-match priority, throwing-matcher skip with error diagnostic, non-bool return warning skip, non-matching fallback, and multi-match listing cases
- **Negative control:** a mutant that aborts plugin lookup on the first raising matcher or treats a non-empty error string from a matcher as a match

### R-PLG-008 Guarded Dossier preview dispatch with read-only palette protection and clamped bounds

- **Story:** US-16
- **Statement:** When rendering a plugin Dossier preview for a valid local path, the system shall clamp width to at least 20 columns and line limit to at least 1, pass a read-only string-coerced palette mapping so plugins cannot mutate host theme tokens, silently return no renderable and no error on invalid or remote paths, and tag valid renderables with plugin metadata.
- **Pass threshold:** 5/5 read-only palette mutation refusal, narrow-width and non-positive max-lines clamp, invalid/remote silent None fallback, valid renderable return, and None plugin cancel cases
- **Negative control:** a mutant that passes the mutable host palette dict directly so a plugin can overwrite host palette keys

### R-PLG-009 Dossier preview eager bounded rendering, escape and action stripping, and fault isolation

- **Story:** US-16
- **Statement:** If a plugin Dossier renderer raises an Exception, returns a class or non-renderable object, returns raw markup strings or renderables carrying terminal control segments, hyperlink escapes, click-action metadata, or paint-time errors, or exceeds the line or segment cap, then the system shall catch faults as sanitized diagnostics, keep raw string brackets literal with zero markup spans, eagerly materialize Rich renderables stripping control segments, links, click metadata, and CWE-150 escapes, and truncate cleanly within the line cap.
- **Pass threshold:** 7/7 renderer/paint-time crash fallback, class/non-renderable rejection, literal bracket string with zero spans, Style link and click-meta stripping, Table/Text OSC-52 stripping, infinite-generator segment bound, and strict line-cap truncation cases
- **Negative control:** a mutant that preserves Style link or click-action metadata on rendered Dossier Text or fails to truncate lines above the line cap

### R-PLG-010 Guarded full-screen inspector launch with read-only palette and Screen validation

- **Story:** US-16
- **Statement:** When launching a plugin screen for a valid local path, the system shall pass a read-only string-coerced palette mapping, verify that any non-None return value is a Textual Screen instance and not a class, and return the screen result for the host to push.
- **Pass threshold:** 4/4 valid Screen and ModalScreen return, None clean cancel, read-only palette enforcement, and Screen-class rejection cases
- **Negative control:** a mutant that accepts an arbitrary non-Screen object or uninstantiated Screen class returned from the screen opener hook

### R-PLG-011 Screen launch fault isolation, path refusal diagnostics, and sanitized error reporting

- **Story:** US-16
- **Statement:** If a screen launch receives an invalid, non-path, or blocked remote path, or a plugin screen opener raises an Exception or returns a non-Screen object, then the system shall return no screen and record a sanitized diagnostic with warning severity for refusals or invalid returns and error severity for raised Exceptions without catching BaseException.
- **Pass threshold:** 5/5 invalid/remote path warning diagnostic, non-Screen warning diagnostic, Exception error diagnostic, control-escape sanitization in error text, and BaseException passthrough cases
- **Negative control:** a mutant that lets an Exception from the screen opener propagate unhandled out of the dispatch helper

## Slice

| Function | File | Requirements |
|---|---|---|
| sanitize_plugin_text | src/folio/plugins.py | R-PLG-001, R-PLG-005, R-PLG-009, R-PLG-011 |
| normalize_plugin_extensions | src/folio/plugins.py | R-PLG-001 |
| is_plugins_disabled | src/folio/plugins.py | R-PLG-002 |
| validate_plugin_object | src/folio/plugins.py | R-PLG-001, R-PLG-004, R-PLG-005 |
| discover_plugins | src/folio/plugins.py | R-PLG-002, R-PLG-003, R-PLG-004, R-PLG-005 |
| PluginRegistry.match_for_path | src/folio/plugins.py | R-PLG-006, R-PLG-007 |
| PluginRegistry.match_all_for_path | src/folio/plugins.py | R-PLG-006, R-PLG-007 |
| safe_render_dossier | src/folio/plugins.py | R-PLG-006, R-PLG-008, R-PLG-009 |
| safe_open_screen | src/folio/plugins.py | R-PLG-006, R-PLG-010, R-PLG-011 |
