# Increment plan

| Increment | Stories | Scope | Order | Shared interfaces |
|---|---|---|---|---|
| inc-1 | US-10, US-11 | Create-directory visibility and target fixes across Explorer, Workbench, and Pane B; explicit manual refresh via keyboard and clickable UI chrome with active-scan restart; and non-blocking local filesystem auto-detection plus Bash Drawer post-command refresh | 1 | `fs_watch.DirectoryWatchSnapshot` and `fs_watch.detect_changed_dirs` contracts |
