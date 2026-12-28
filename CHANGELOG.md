# Changes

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
