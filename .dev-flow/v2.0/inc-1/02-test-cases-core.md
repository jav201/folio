# Test cases, core group

| Case | Example | Test | Full or partial |
|---|---|---|---|
| R-NET-001/1 | T-3 empty `""` and `"   "` return `False`; real directory returns `True` and regular file returns `False` | test_r_net_001_empty_and_whitespace_return_false_with_real_dir_control | full |
| R-NET-001/2 | T-4 path `"bad\x00path"` with NUL character returns `False` without raising | test_r_net_001_nul_character_returns_false | full |
| R-NET-001/3 | Restricted `0o000` parent child and `os.stat` raising `PermissionError` return `False` without raising | test_r_net_001_permission_error_returns_false | full |
| R-NET-001/4 | Path whose `os.stat` raises `OSError` returns `False` without raising | test_r_net_001_os_error_returns_false | full |
| R-NET-001/5 | Path `"~nonexistent_user_folio_99999"`, symlink loop, and `os.stat` raising `RuntimeError` or `ValueError` return `False` | test_r_net_001_runtime_and_value_error_return_false | full |
| R-NET-002/1 | T-5 empty `""` and `"   "` return `False`; existing dir and file return `True` and missing path returns `False` | test_r_net_002_empty_and_whitespace_return_false_with_real_path_control | full |
| R-NET-002/2 | Path `"bad\x00path"` with NUL character returns `False` without raising | test_r_net_002_nul_character_returns_false | full |
| R-NET-002/3 | T-6 `"denied/share"` raising `PermissionError` and restricted `0o000` parent child return `False` | test_r_net_002_permission_error_returns_false | full |
| R-NET-002/4 | Path whose `os.stat` raises `OSError` returns `False` without raising | test_r_net_002_os_error_returns_false | full |
| R-NET-002/5 | Path `"~nonexistent_user_folio_99999"` and `os.stat` raising `RuntimeError` or `ValueError` return `False` | test_r_net_002_runtime_and_value_error_return_false | full |
| R-NET-003/1 | Real symlink loop (`a -> b`, `b -> a`) raising `RuntimeError` in `resolve()` returns normalized absolute fallback path | test_r_net_003_symlink_loop_runtime_error_returns_fallback | full |
| R-NET-003/2 | T-8 restricted path raising `PermissionError`, `OSError`, or `RuntimeError` and `"~nonexistent_user_folio_99999"` return normalized fallback without raising | test_r_net_003_permission_os_and_nonexistent_user_return_fallback | full |
| R-NET-003/3 | Path raising `ValueError` in `resolve()` and secondary `OSError`/`ValueError` in `abspath()` returns fallback or `""` without raising | test_r_net_003_value_error_and_abspath_failure_never_raise | full |
| R-NET-004/1 | Empty string `""` returns `""` and never resolves to current working directory | test_r_net_004_empty_string_returns_empty_not_cwd | full |
| R-NET-004/2 | T-7 whitespace-only `"   "` and `"\t\n "` return `""` while valid directory with leading and trailing spaces resolves normally | test_r_net_004_whitespace_only_returns_empty_and_preserves_valid_spaced_path | full |
| R-NET-004/3 | Paths containing `\x00` return `""` without raising | test_r_net_004_nul_character_returns_empty | full |
| R-NET-005/1 | T-9 empty `""` and `"   "` return `None`; real file returns `stat_result` and symlink respects `follow_symlinks=False` vs `True` | test_r_net_005_empty_and_whitespace_return_none_with_real_stat_and_symlink_control | full |
| R-NET-005/2 | Path `"bad\x00file"` with NUL character returns `None` without raising | test_r_net_005_nul_character_returns_none | full |
| R-NET-005/3 | Restricted `0o000` parent child and `os.lstat`/`os.stat` raising `PermissionError` return `None` | test_r_net_005_permission_error_returns_none | full |
| R-NET-005/4 | T-10 `"Z:/offline"` raising `OSError`, missing path, and broken symlink with `follow_symlinks=True` return `None` | test_r_net_005_os_error_and_missing_return_none | full |
| R-NET-005/5 | Path whose `os.lstat`/`os.stat` raises `RuntimeError` or `ValueError` returns `None` | test_r_net_005_runtime_and_value_error_return_none | full |
| R-NET-006/1 | T-11 UNC paths `\\server\share\proj`, `//server/share/proj`, `\\?\UNC\server\share\proj`, and `\\?\unc\server\share` return `True` | test_r_net_006_unc_paths_classified_as_remote | full |
| R-NET-006/2 | T-14 Windows drives `Z:\Work`, `z:/work`, and `\\?\Z:\Work` with `drive_type_fn` returning `4` return `True`; raising `drive_type_fn` returns `False` | test_r_net_006_windows_remote_drive_classified_as_remote_and_handles_probe_errors | partial |
| R-NET-006/3 | Local Windows drive `C:\Users\dev` with `drive_type_fn` returning `3` and drive string on `"posix"` return `False` | test_r_net_006_local_windows_drive_and_posix_drive_string_classified_non_remote | partial |
| R-NET-006/4 | T-12 local extended-device paths `\\?\C:\Users\dev`, `//?/C:/Users/dev`, `//./C:/Users/dev`, `\\.\PhysicalDrive0`, and empty UNC prefix return `False` | test_r_net_006_local_extended_device_paths_classified_non_remote | partial |
| R-NET-006/5 | T-13 POSIX paths `/tmp/local`, `///tmp/local`, `///`, `//`, and `\\` return `False` | test_r_net_006_posix_and_triple_slash_paths_classified_non_remote | full |
| R-NET-006/6 | Invalid empty `""`, `"   "`, and NUL UNC path `"\\\\server\\share\x00x"` return `False` | test_r_net_006_invalid_hostile_paths_classified_non_remote | full |
| R-NET-007/1 | T-15 readable directory returns `"ok"` and instrumented scan iterator handle is closed promptly | test_r_net_007_readable_dir_returns_ok_and_closes_scan_handle | full |
| R-NET-007/2 | T-16 real `0o000` dir, `PermissionError`, `EACCES`/`EPERM`, and SMB `winerror` in `{5, 65, 1314, 1326}` return `"denied"` | test_r_net_007_permission_errno_and_smb_winerrors_return_denied | partial |
| R-NET-007/3 | T-17 missing dir, `""`, `"   "`, `"bad\x00dir"`, `FileNotFoundError`, `EIO`, `winerror=53`, `RuntimeError`, and `ValueError` return `"offline"` | test_r_net_007_missing_invalid_and_unreachable_return_offline | full |
| R-NET-007/4 | Scan handle raising `OSError` on `__enter__` and non-context-manager close-only scan iterator both close handle before `probe_dir_access` returns | test_r_net_007_scan_handle_closed_even_when_iteration_fails | full |
| R-NET-008/1 | T-18 second `get_or_probe` within 30s returns cached `"ok"` with probe call count 1; past TTL re-probes; `invalidate` clears single or all entries | test_r_net_008_ttl_cache_hit_expiry_and_invalidation | full |
| R-NET-008/2 | T-19 empty `""`, `"   "`, and NUL paths return `"offline"`/`None` and leave cached cwd entry and `_entries` unpoisoned | test_r_net_008_invalid_paths_do_not_poison_cwd_or_other_keys | full |
| R-NET-008/3 | Cache evicts expired entries first then oldest past `max_entries`, and concurrent `get`/`set` completes while `probe_fn` blocks | test_r_net_008_max_entries_eviction_and_lock_not_held_during_probe_io | full |
| R-NET-010/1 | T-1 `"//server/share/a/../b"` and `\\server\share\a\..\b` with `is_windows=True` return `\\?\UNC\server\share\b` | test_r_net_010_forward_and_backslash_unc_normalized_with_unc_prefix | full |
| R-NET-010/2 | `"C:/Users/dev/../work/sub"` becomes `\\?\C:\Users\work\sub` and already-prefixed `\\?\` / `\\?\UNC\` paths normalize without double prefix | test_r_net_010_windows_drive_and_already_prefixed_paths_normalized | full |
| R-NET-010/3 | T-2 empty `""`, `"   "`, and `"C:/bad\x00path"` return `""` for both `is_windows=True` and `is_windows=False` | test_r_net_010_invalid_empty_whitespace_and_nul_return_empty | full |
| R-NET-010/4 | With `is_windows=False`, valid POSIX strings and `Path` values (including leading/trailing spaces) pass through unchanged | test_r_net_010_non_windows_passthrough_preserves_valid_paths | full |
| R-EXP-001/1 | T-20 Windows mask with `C:`, `D:` (`3`) and `Z:` (`4`) marks `Z:` `is_remote=True` and `C:`, `D:`, `~` `is_remote=False` | test_r_exp_001_windows_remote_drive_tagged_remote_and_local_home_non_remote | partial |
| R-EXP-001/2 | `drive_type_fn` raising `OSError` on one drive marks that anchor `is_remote=False` while keeping remote `Z:` tagged `True` | test_r_exp_001_drive_type_fn_error_tolerated_without_raising | partial |
| R-EXP-001/3 | `Path.home()` raising `RuntimeError` or `OSError` is tolerated on Windows and POSIX while returning drive and root anchors | test_r_exp_001_home_lookup_error_tolerated_on_windows_and_posix | partial |
| R-EXP-002/1 | Directory scan passes extended `\\?\` target to `os.scandir` and emits clean non-prefixed `FolderItem.path` and `FileItem.path` even when `entry.path` has `\\?\` | test_r_exp_002_scans_via_native_path_and_never_leaks_extended_prefix | partial |
| R-EXP-002/2 | Entry with `is_junction() == True`, `is_symlink() == False`, `is_dir() == True` is excluded from `listing.folders` and classified as a link | test_r_exp_002_excludes_ntfs_junctions_from_traversable_folders | partial |
| R-EXP-002/3 | T-21 invalid `""`, `"   "`, and `"bad\x00path"` return `DirListing` with empty path, folders, and files and non-empty error | test_r_exp_002_invalid_paths_return_error_listing_without_raising | full |
| R-EXP-002/4 | Inaccessible `0o000` directory and `os.scandir` raising `PermissionError`/`OSError` return error `DirListing` without raising | test_r_exp_002_inaccessible_directory_returns_error_listing_without_raising | full |
| R-EXP-003/1 | T-22 `list_directory_split(probe_access=True)` annotates child folders as `"ok"`, `"denied"`, and `"offline"` with clean paths | test_r_exp_003_probe_access_annotates_ok_denied_and_offline_folders | full |
| R-EXP-003/2 | `list_directory_split(probe_access=False, health_cache=cache)` hydrates cached `"ok"`, `"denied"`, and `"offline"` states (default `"ok"` on miss) without scanning child dirs | test_r_exp_003_warm_health_cache_hydrates_without_probing_children | full |
| R-EXP-003/3 | T-23 `probe_folder_access_map` maps valid paths to `"ok"`, `"denied"`, `"offline"`, skips `""`/`"   "`/NUL without poisoning cwd, and stops on `cancel_event` | test_r_exp_003_probe_folder_access_map_maps_valid_skips_invalid_and_cancels | full |
| R-EXP-004/1 | Root Finder scans root and subdirs via `to_native_path` `\\?\` prefix and emits clean non-prefixed `hit.path` and `hit.folder_path` | test_r_exp_004_scans_via_native_path_and_emits_clean_hit_paths | partial |
| R-EXP-004/2 | T-25 invalid roots `""`, `"   "`, and `"bad\x00root"` return `FindFinished` with empty hits, `skipped_errors == 1`, and `cancelled is False` | test_r_exp_004_invalid_roots_return_skipped_error_without_scanning_cwd | full |
| R-EXP-004/3 | T-24 tree with one unreadable subdirectory counts `skipped_errors == 1`, `cancelled is False`, and still returns readable sibling hits | test_r_exp_004_unreadable_subdir_counted_as_skipped_error_without_aborting | full |
