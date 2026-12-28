# Changes

## 1.1.0 · 2026-12-28

### Review a specific detail

- Drag a box or tap a point on a PDF, plot or table excerpt. Keep the image in view, zoom and pan, then choose **Save & add** to continue on the same figure.
- Project images and their linked manuscripts share notes in the same browser. Standalone images keep separate records. Replaced images hide old markers and exclude their notes from the current batch.
- Filter, edit, resolve or reopen feedback. Copy a single note or a Markdown checklist with version, target, normalized coordinates and priority. A separate download exports the marked area with a small surrounding margin.
- Notes remain local. Dismissed drafts last only in this tab. Existing feedback continues to work without a database migration.

### Switch languages in place

- Choose English or 简体中文 at sign-in, in the Windows connector, on the shelf, in paired reading or in the PDF reader. The choice follows the Windows connection into the library.
- Keep the open document, zoom, page, search and selection when switching. The app translates its controls and standard server errors. Paper content, notes and tool logs keep their original language.

[Try the review workflow](docs/quickstart.md#mark-a-figure-or-page) · [Interaction checks](docs/interaction-checks.md)

## 1.0.0 · 2026-12-28

### Start with an agent

- Two independently installable skills. The full viewer includes the same local check as the standalone, text-only Paper Check skill.
- `check` reports candidate outputs, input freshness, unresolved literal references and optional log categories in Markdown or JSON.
- `doctor` verifies the offline reader and lists optional tools. `demo` serves synthetic papers on a temporary local port without a TeX distribution.

### Read and review

- English and Chinese controls with browser-local language preference. More space for content in the compact shelf and short-screen project view.
- Filtered actions use the matching papers. Selection survives searches. Both comparison entry points follow your A/B order. Stale PDFs are labeled explicitly.
- ZIP confirmation lists documents, figures, captions, exclusions and sizes. The server rejects a changed selection or file version before delivery.
- Separate paper, project home and filtered links. Back closes a gallery preview. Both comparison panes respond to wheel zoom. Default reader zoom adapts to window changes and preserves a manually chosen scale.

### Upgrade notes

Existing library entries and reviewer data need no conversion. Upgrade the scripts and static assets together. The running Python process must use the matching backend for the download manifest. The installer preserves the previous directory and does not restart a live service. See [installation and rollback](docs/agents.md) and the [interaction test report](docs/interaction-checks.md).
