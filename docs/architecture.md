# How texview fits together

[Overview](../README.md) · [Contributing](../CONTRIBUTING.md) · [Distribution](distribution.md)

The source checkout and the Linux archive accept `python3 texview.py`. An installed skill runs `python3 -I -B scripts/texview.py`. Keep the whole `scripts/` directory together. It includes the Python modules, the demo and the offline browser assets. The portable ZIP has a regular root entry so extraction also works without symlink support.

## Where to make a change

The [entry point](../scripts/texview.py) dispatches lightweight commands first. `check` runs the same [checker](../skills/texview-paper-check/scripts/check_paper.py) shipped in the independent Paper Check skill. `doctor` can report missing server or reader files before the HTTP stack is imported.

| Area | Main files under `scripts/texview_core/` | Checks in `tests/` |
| --- | --- | --- |
| Command flags, defaults, process lifetime and SSH | `arguments.py`, `settings.py`, `cli.py`, `control.py`, `qr.py` | `test_management.py`, `test_project_session.py`, `test_preview.py` |
| Confined file access and manuscript discovery | `files.py`, `manuscripts.py`, `tex.py`, `word.py` | `test_core.py`, `test_indexing.py` |
| Registration, directory grants and project aggregation | `catalog.py`, `assets.py`, `shelf.py` | `test_library.py`, `test_collections.py` |
| Background work, project state and polling | `application.py`, `project.py` | `test_indexing.py`, `test_tracking.py` |
| Requests, sessions, ranges and ZIP downloads | `http.py`, `auth.py`, `downloads.py` | `test_core.py`, `test_site.py`, `test_library.py` |
| Diagnostics, supervised builds and version history | `latex.py`, `scheduler.py`, `compiler.py`, `process.py`, `history.py`, `versions.py` | `test_build.py`, `test_external.py`, `test_tracking.py` |
| Version, runtime inventory and offline self-check | `__init__.py`, `installation.py` | `test_preflight.py`, `test_installer.py`, `test_login.py` |

## From an agent's edit to the reader

1. A writing agent registers an explicit paper with `add` or authorizes directory discovery with `add --project`. The catalog stores the selected root and its filesystem identity. Registering two papers never grants their common parent.
2. The background scanner checks each registered root. It reuses unchanged catalog rows, groups file checks by parent directory and reads metadata relative to pinned descriptors. Only scanned directories are watched for new names. A pinned paper also tracks the selected output, literal includes and figure candidates, including absent files.
3. A completed index replaces the previous generation. The shelf gives explicit papers and their figures precedence over discovered copies. Before attaching results from a slow scan, it checks the catalog stamp again. A revoked grant cannot be recreated by the old scan.
4. The shelf polls `/api/state?summary=1` every three seconds. This authenticated reply contains an opaque change token and the session's CSRF value. `/api/state?p=…` scopes an open library reader to its paper. The full state response remains available to existing clients.
5. Every actual download revalidates access. PDF requests pin byte ranges to the selected version. The ZIP preview and download use the same manifest. If a document changes between them, the reader must confirm a fresh plan. After building the archive in memory, the server checks the catalog again for revoked access before sending any bytes.

## Browser responsibilities

The entry modules in `scripts/static/` are [library.js](../scripts/static/library.js) and [app.js](../scripts/static/app.js). They import local modules directly. No build step, remote fonts or external script host is required.

- The project shelf uses `shelf-state.js` for grouping, `shelf-search.js` for quick navigation, `shelf-covers.js` for bounded first-page renders and `shelf-downloads.js` for ZIP confirmation. `project.js` displays one project.
- `reader.js` owns PDF loading and the visible pages. `parallel.js` handles two documents, while `compare.js` and `delta.js` handle version comparisons.
- `annotations.js`, `figure-notes.js` and `marks.js` handle visual feedback. `records.js` keeps browser-local history. `feedback.js` formats the handoff. Persistent document identities must stay stable across restarts. Polling tokens are transient.
- Keep user content separate from the translations in `language.js`. The localization test scans every server module and all top-level JavaScript files for application messages.

## Measure a change

Run the [benchmark](../tools/benchmark.py) from the source checkout. It builds disposable data and a temporary catalog, then calls the real HTTP handler in memory. It never opens a listener, starts TeX or reads an existing paper library.

```sh
python3 -I -B tools/benchmark.py --rounds 15
python3 -B -m unittest discover tests -p test_indexing.py
```

The first fixture has 20 manuscripts, 20 included sources, 20 PDF placeholders and 940 Markdown files. The second has 12 directory grants, 72 PDF placeholders and 720 CSV files. The edit appends a line to one included TeX file and waits for a new index revision.

| Measurement | 1.1.0 | 1.1.1 |
| --- | ---: | ---: |
| Initial index | 168.2 ms | 37.8 ms |
| Idle index check | 102.0 ms | 7.7 ms |
| Edit and refresh index | 264.6 ms | 33.8 ms |
| Idle scan of the 12 projects | 23.9 ms | 7.5 ms |
| Shelf poll body | 2,400 bytes | 85 bytes |

These are local Linux measurements with Python 3.14, temporary storage and the same benchmark script on both versions. Each timing is the median of three runs. Each run measures the first scan once and uses the median of 15 samples for subsequent operations. The table excludes browser rendering, the polling interval, transport time and compilation. Different filesystems can give very different results. Regression tests check behavior and the number of lookups, without timing thresholds.

## Release boundary

List new server modules and browser files in [installation.py](../scripts/texview_core/installation.py). The [release builder](../tools/public_source.py) imports the same inventory that `doctor` checks. Other release inputs, including tools, tests and documentation, have an explicit allowlist. PDF.js has a separate pinned checksum manifest. Never assemble a distribution by recursively copying a writing workspace.
