# Increment plan

| Increment | Stories | Scope | Order | Shared interfaces |
|---|---|---|---|---|
| inc-1 | US-16 | Thin fault-isolated stdlib entry_points plugin seam with versioned FolioPlugin v1 protocol, kill-switch gating, deterministic plugin lookup, and guarded Dossier and screen dispatch helpers | 1 | `plugins.PLUGIN_API_VERSION`, `plugins.PLUGIN_ENTRY_POINT_GROUP`, `plugins.FolioPlugin`, `plugins.PluginDiagnostic`, `plugins.PluginRegistry`, `plugins.discover_plugins`, `plugins.safe_render_dossier`, and `plugins.safe_open_screen` contracts |
| inc-2 | US-17 | Opt-in FolioApp UI integration wiring plugin discovery on startup with CLI and env kill switches, compact plugin Dossier preview fallback, I key and Command Palette screen launch, QuickDock loaded-plugin indicator, and HelpModal keymap entry | 2 | consumes `plugins.PluginRegistry`, `plugins.discover_plugins`, `plugins.safe_render_dossier`, and `plugins.safe_open_screen` contracts |
