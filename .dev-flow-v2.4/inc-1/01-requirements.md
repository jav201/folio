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
- **Statement:** The system shall classify stat metadata carrying a symbolic link mode, a non-cloud or malformed reparse tag, or a reparse-point file attribute without an explicit cloud reparse tag as a link reparse entry and classify stat metadata carrying an explicit cloud reparse tag without a symbolic link mode as a non-link entry.
- **Pass threshold:** 8/8 symlink-mode, symlink-with-cloud-tag-still-link, cloud-dir-non-link, onedrive-tag-non-link, junction-tag-link, untagged-reparse-attr-link, malformed-tag-or-attr-fail-closed, and plain-stat-non-link cases
- **Negative control:** a mutant that treats any entry with the reparse-point file attribute as a link despite a valid cloud reparse tag

### R-CLD-003 Unhydrated cloud placeholder file detection

- **Story:** US-18
- **Statement:** The system shall classify non-directory non-link stat metadata carrying the Windows offline, recall-on-open, or recall-on-data-access file attribute flags as an unhydrated cloud placeholder and return false for directories, link entries, missing metadata, malformed attributes, and hydrated local files.
- **Pass threshold:** 7/7 offline-file, recall-on-open-file, recall-on-data-access-file, cloud-directory-false, symlink-false, missing-or-malformed-false, and local-regular-file-false cases
- **Negative control:** a mutant that returns false for files carrying `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` or returns true for cloud directories

### R-CLD-004 Safe traversable directory stat predicate

- **Story:** US-18
- **Statement:** The system shall classify stat metadata as a safe traversable directory for directory modes passing non-link classification and return false for missing metadata, regular files, symbolic links, junctions, and untagged reparse-point directories.
- **Pass threshold:** 6/6 plain-dir, cloud-reparse-dir, regular-file, symlink-dir, junction-dir, and untagged-reparse-dir cases
- **Negative control:** a mutant that returns true for a directory carrying an untagged reparse-point attribute or returns false for a cloud reparse directory

### R-CLD-005 Windows extended-length prefix fallback on local drive access checks

- **Story:** US-18
- **Statement:** If a Windows extended-length local drive path check or directory readability probe fails with a non-permission operating-system error or negative existence result, then the system shall retry once using the corresponding unprefixed local drive path without altering UNC paths, non-Windows paths, or permission-denied outcomes.
- **Pass threshold:** 6/6 probe-fallback-ok, is-dir-fallback-true, exists-fallback-true, stat-fallback-ok, permission-error-no-retry, and unc-path-no-strip cases
- **Negative control:** a mutant that skips the unprefixed drive path retry on a non-permission operating-system error

### R-CLD-006 Directory scan cloud folder traversal and stat resilience

- **Story:** US-18
- **Statement:** When scanning directories, the system shall traverse and emit child directories carrying Microsoft cloud reparse tags as normal folders, preserve a confirmed non-link directory as a folder on a non-permission per-entry stat operating-system error, and emit symbolic links, junctions, and untagged reparse points as non-traversed links.
- **Pass threshold:** 6/6 cloud-reparse-folder-traversed, onedrive-reparse-folder-traversed, non-permission-stat-error-keeps-dir, permission-error-marks-denied, junction-and-symlink-blocked, and untagged-reparse-blocked cases
- **Negative control:** a mutant that marks a cloud reparse child directory as a link and excludes it from child directory traversal

### R-CLD-007 Directory scan extended-length local drive open fallback

- **Story:** US-18
- **Statement:** If opening a directory for scanning via a Windows extended-length local drive path raises a non-permission operating-system error, then the system shall retry once using the corresponding unprefixed local drive path before marking the directory offline.
- **Pass threshold:** 3/3 extended-prefix-error-recovers, permission-error-stays-denied, and both-fail-stays-offline cases
- **Negative control:** a mutant that marks the directory offline immediately without retrying the unprefixed local drive path on a non-permission operating-system error

### R-CLD-008 Background directory watcher cloud folder support

- **Story:** US-18
- **Statement:** When capturing local directory watch snapshots, the system shall snapshot root directories and classify direct child directories carrying Microsoft cloud reparse tags as watchable directories and keep empty snapshots or link classifications for symbolic links, NTFS junctions, and untagged reparse points.
- **Pass threshold:** 6/6 cloud-root-snapshotted, cloud-child-classified-dir, junction-root-empty, untagged-reparse-root-empty, untagged-reparse-child-link, and real-posix-direntry-no-stat-regression cases
- **Negative control:** a mutant that returns an empty watch snapshot for a root directory carrying a Microsoft cloud reparse tag

### R-CLD-009 Folder and file comparison cloud folder and file support

- **Story:** US-18
- **Statement:** When comparing directories and files with link-following disabled, the system shall descend into and compare directories and regular files carrying Microsoft cloud reparse tags as normal entries and record symbolic links, NTFS junctions, and untagged reparse points as non-traversed links.
- **Pass threshold:** 5/5 cloud-dir-descended-and-compared, cloud-regular-file-compared, junction-recorded-link, symlink-recorded-link, and untagged-reparse-recorded-link cases
- **Negative control:** a mutant that classifies a directory or file carrying a Microsoft cloud reparse tag as a link during folder comparison

## Slice

| Function | File | Requirements |
|---|---|---|
| is_cloud_reparse_tag | src/folio/fs_safe.py | R-CLD-001 |
| is_link_reparse_stat | src/folio/fs_safe.py | R-CLD-002 |
| is_unhydrated_cloud_stat | src/folio/fs_safe.py | R-CLD-003 |
| is_safe_traversable_dir_stat | src/folio/fs_safe.py | R-CLD-004 |
| _strip_local_extended_prefix | src/folio/fs_safe.py | R-CLD-005 |
| safe_is_dir | src/folio/fs_safe.py | R-CLD-005 |
| safe_exists | src/folio/fs_safe.py | R-CLD-005 |
| safe_stat | src/folio/fs_safe.py | R-CLD-005 |
| probe_dir_access | src/folio/fs_safe.py | R-CLD-005 |
| MetadataScanner._read_directory | src/folio/scanner.py | R-CLD-006, R-CLD-007 |
| _is_reparse_point | src/folio/fs_watch.py | R-CLD-008 |
| _is_reparse_point | src/folio/compare_folder.py | R-CLD-009 |
