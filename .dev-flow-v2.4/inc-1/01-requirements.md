# Requirements, folio v2.4, increment 1

## User stories

**US-18.** As a Windows operator working with Microsoft OneDrive and SharePoint synced folders, I want cloud-synced folders to open, scan, watch, and compare as normal directories instead of appearing as unavailable or links without weakening symlink or NTFS junction blocking, so that I can browse and manage SharePoint mirrors safely.

## Requirements

### R-CLD-001 Cloud reparse tag allowlist classifier

- **Story:** US-18
- **Statement:** The system shall classify Microsoft Cloud Files reparse tags covering the masked cloud tag range `0x9000001A` through `0x9000F01A` and the legacy OneDrive reparse tag `0x80000021` as safe cloud reparse tags and reject symbolic link tags, mount point tags, unrecognized reparse tags, booleans, non-integers, zero, negative integers, and values exceeding 32-bit unsigned bounds.
- **Pass threshold:** 8/8 cloud-base, cloud-variant, onedrive-legacy, symlink-tag, mount-point-tag, unknown-tag, bool-and-non-int, and out-of-range tag cases
- **Negative control:** a mutant that returns false for `0x9000601A` or returns true for `0xA000000C`

### R-CLD-002 Fail-closed link versus cloud stat classification

- **Story:** US-18
- **Statement:** The system shall validate stat mode, reparse tag, and file attribute fields as 32-bit unsigned non-boolean integers before classification, classify symbolic link modes, malformed or out-of-range fields including `False`, `0.0`, negative values, or corrupt attributes alongside cloud tags, non-cloud reparse tags, and untagged reparse-point attributes as link entries without raising overflow errors, and classify valid explicit cloud reparse entries without symbolic link modes as non-link entries.
- **Pass threshold:** 10/10 symlink-mode, symlink-with-cloud-tag-still-link, cloud-dir-non-link, onedrive-tag-non-link, junction-tag-link, untagged-reparse-attr-link, false-and-zero-float-fail-closed, negative-and-overflow-mode-no-crash, corrupt-attr-with-cloud-tag-fail-closed, and plain-stat-non-link cases
- **Negative control:** a mutant that treats any entry with the reparse-point file attribute as a link despite a valid cloud reparse tag or lets negative or boolean stat fields bypass fail-closed classification

### R-CLD-003 Unhydrated cloud placeholder file detection

- **Story:** US-18
- **Statement:** The system shall classify non-directory non-link stat metadata carrying valid 32-bit unsigned Windows offline, recall-on-open, or recall-on-data-access file attribute flags without the directory file attribute as an unhydrated cloud placeholder and return false without raising for directories, link entries, missing metadata, negative or malformed attributes, out-of-range modes, and hydrated local files.
- **Pass threshold:** 9/9 offline-file, recall-on-open-file, recall-on-data-access-file, cloud-directory-mode-false, directory-attr-flag-false, symlink-false, negative-attr-false, overflow-mode-false, and local-regular-file-false cases
- **Negative control:** a mutant that returns false for files carrying `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` or returns true for cloud directories or negative file attributes

### R-CLD-004 Safe traversable directory stat predicate

- **Story:** US-18
- **Statement:** The system shall classify stat metadata as a safe traversable directory for valid 32-bit unsigned directory modes passing non-link classification and return false without raising for missing metadata, regular files, out-of-range modes, symbolic links, junctions, and untagged reparse-point directories.
- **Pass threshold:** 7/7 plain-dir, cloud-reparse-dir, regular-file, overflow-mode-false, symlink-dir, junction-dir, and untagged-reparse-dir cases
- **Negative control:** a mutant that returns true for a directory carrying an untagged reparse-point attribute or returns false for a cloud reparse directory

### R-CLD-005 Guarded Windows extended-length prefix fallback on local drive access checks

- **Story:** US-18
- **Statement:** If a Windows extended-length local drive path check or directory readability probe fails with a non-denied operating-system error or negative existence result on a strictly normalized rooted drive path free of forward slashes, NUL characters, dot traversal segments, trailing spaces or dots, and Windows reserved device names, then the system shall retry once using the unprefixed drive path with per-attempt handle cleanup and never retry denied winerrors, permission errors, runtime errors, value errors, or UNC paths.
- **Pass threshold:** 10/10 probe-fallback-ok, is-dir-fallback-true, exists-fallback-true, stat-fallback-ok, denied-winerror-no-retry, runtime-and-value-error-no-retry, drive-relative-and-dotdot-rejected, reserved-device-name-rejected, trailing-space-and-dot-rejected, and unc-path-no-strip cases
- **Negative control:** a mutant that skips the unprefixed drive path retry on a non-denied operating-system error or strips extended prefixes on reserved device names or dot-dot paths

### R-CLD-006 Directory scan cloud folder traversal and fail-closed stat verification

- **Story:** US-18
- **Statement:** When scanning directories, the system shall traverse and emit child directories carrying Microsoft cloud reparse tags as normal folders, recover per-entry non-denied stat operating-system errors via one-shot safe stat retry before classifying, refuse to descend into any child directory whose stat metadata remains unavailable, preserve link classification on already confirmed symlinks or junctions, classify denied winerrors as denied, and count every entry error in directory issues.
- **Pass threshold:** 8/8 cloud-reparse-folder-traversed, onedrive-reparse-folder-traversed, stat-error-recovered-by-safe-stat-cloud-dir, unrecovered-stat-error-fail-closed-not-traversed, confirmed-link-preserved-on-error, denied-winerror-marked-denied, junction-and-symlink-blocked, and untagged-reparse-blocked cases
- **Negative control:** a mutant that marks a cloud reparse child directory as a link or descends into an unverified directory when stat metadata remains unavailable

### R-CLD-007 Directory scan extended-length local drive open fallback

- **Story:** US-18
- **Statement:** If opening a directory iterator for scanning via a guarded Windows extended-length local drive path raises a non-denied operating-system error prior to iterating entries, then the system shall retry opening once using the unprefixed local drive path without duplicating entries, keeping denied errors as denied and dual open failures as offline.
- **Pass threshold:** 4/4 extended-prefix-open-recovers-no-duplicates, denied-winerror-stays-denied, permission-error-stays-denied, and both-fail-stays-offline cases
- **Negative control:** a mutant that marks the directory offline immediately without retrying the unprefixed local drive path on a non-denied open error

### R-CLD-008 Background directory watcher cloud folder support and open fallback

- **Story:** US-18
- **Statement:** When capturing local directory watch snapshots, the system shall snapshot root directories and classify direct child directories carrying Microsoft cloud reparse tags as watchable directories, retry directory opening once via the guarded unprefixed local drive path on non-denied operating-system errors before caching offline health state, and keep empty snapshots or link classifications for symbolic links, NTFS junctions, and untagged reparse points.
- **Pass threshold:** 8/8 cloud-root-snapshotted, cloud-child-classified-dir, open-fallback-avoids-offline-poison, denied-winerror-caches-denied-no-retry, junction-root-empty, untagged-reparse-root-empty, untagged-reparse-child-link, and real-posix-direntry-no-stat-regression cases
- **Negative control:** a mutant that returns an empty watch snapshot for a root directory carrying a Microsoft cloud reparse tag or poisons health cache offline without retrying the guarded unprefixed path

### R-CLD-009 Folder and file comparison cloud support and extended-length fallback

- **Story:** US-18
- **Statement:** When comparing directories and files with link-following disabled, the system shall descend into and compare directories and regular files carrying Microsoft cloud reparse tags as normal entries, retry root stat, directory open, and regular-file lstat or open once via the guarded unprefixed local drive path on non-denied operating-system errors, and record symbolic links, NTFS junctions, and untagged reparse points as non-traversed links.
- **Pass threshold:** 7/7 cloud-dir-descended-and-compared, cloud-regular-file-compared, extended-root-and-dir-fallback, extended-file-open-fallback, junction-recorded-link, symlink-recorded-link, and untagged-reparse-recorded-link cases
- **Negative control:** a mutant that classifies a directory or file carrying a Microsoft cloud reparse tag as a link during folder comparison or skips the guarded unprefixed fallback on non-denied open errors

## Slice

| Function | File | Requirements |
|---|---|---|
| is_cloud_reparse_tag | src/folio/fs_safe.py | R-CLD-001 |
| is_link_reparse_stat | src/folio/fs_safe.py | R-CLD-002 |
| is_unhydrated_cloud_stat | src/folio/fs_safe.py | R-CLD-003 |
| is_safe_traversable_dir_stat | src/folio/fs_safe.py | R-CLD-004 |
| strip_local_extended_prefix | src/folio/fs_safe.py | R-CLD-005 |
| is_denied_error | src/folio/fs_safe.py | R-CLD-005 |
| safe_is_dir | src/folio/fs_safe.py | R-CLD-005 |
| safe_exists | src/folio/fs_safe.py | R-CLD-005 |
| safe_stat | src/folio/fs_safe.py | R-CLD-005 |
| probe_dir_access | src/folio/fs_safe.py | R-CLD-005 |
| MetadataScanner._open_scandir | src/folio/scanner.py | R-CLD-007 |
| MetadataScanner._read_directory | src/folio/scanner.py | R-CLD-006, R-CLD-007 |
| _is_reparse_point | src/folio/fs_watch.py | R-CLD-008 |
| capture_dir_snapshot | src/folio/fs_watch.py | R-CLD-008 |
| _is_reparse_point | src/folio/compare_folder.py | R-CLD-009 |
| _validate_root_dir | src/folio/compare_folder.py | R-CLD-009 |
| _walk_tree_entries | src/folio/compare_folder.py | R-CLD-009 |
| _open_regular_file | src/folio/compare_folder.py | R-CLD-009 |
