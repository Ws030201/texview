<p align="center"><img src="scripts/static/mark.svg" width="60" height="60" alt=""></p>

<h1 align="center">texview</h1>

<p align="center"><strong>A private paper library for researchers who write with agents.</strong><br>
Keep editing on your server. Read the PDF, inspect figures and review changes from your browser.</p>

<p align="center"><a href="README.zh-CN.md">中文指南</a> · <a href="https://github.com/Ws030201/texview/archive/refs/heads/main.zip">Download source</a> · <a href="docs/agents.md">Install a skill</a> · <a href="docs/quickstart.md">Connect a device</a> · <a href="CHANGELOG.md">What changed</a> · <a href="SECURITY.md">Privacy</a></p>

![texview showing three synthetic research projects and a PDF ready to read](docs/demo-library.png)

> “Add just this manuscript and its figures to my texview library. Tell me if the PDF is older than my edits.”

Your agent registers the selected files once. Keep the same tab open as you work. When your existing build replaces a PDF, texview refreshes the document and keeps your place.

**Linux host · Python 3.11+ · Browser on any device · English / 中文 · No pip install · Offline PDF.js**

## Try it with sample papers

Run these commands in a Linux terminal. You do not need a TeX installation or any of your own files. If you downloaded the source ZIP, open the extracted folder in a terminal and run just the last command.

```sh
git clone https://github.com/Ws030201/texview.git
cd texview
python3 -I -B texview.py demo
```

Open the private address printed in the terminal **on that computer**. Use the globe to switch between English and 简体中文 at any time. Select **Urban rivers** and try **Compare both**, or open a chart. The demo runs on a free loopback port, uses three temporary projects and cleans up on Ctrl+C. On a remote server, use the [connection guide](docs/quickstart.md) instead.

## Choose the skill that fits your workflow

| | [texview](SKILL.md) | [texview Paper Check](skills/texview-paper-check/SKILL.md) |
| --- | --- | --- |
| Ask your agent | “Open the revised paper at Figure 2.” | “Did my changes reach the PDF?” |
| Result | Private reader, project shelf, figures and review tools | Markdown or JSON with candidate files, newer inputs, unresolved paths and log counts |
| Access | Reads selected files. Registration and listeners require separate actions | Local file reads only. No server, compilation or catalog |
| Host | Linux, Python 3.11+ | Linux, macOS or WSL, Python 3.11+ |
| Install from this checkout | `python3 -I -B tools/install.py --skill-only --apply` | `python3 -I -B tools/install.py --paper-check --apply` |

Try the checker without installing anything. From this checkout, run `python3 -I -B texview.py check skills/texview-paper-check/examples --main trial.tex`. The example deliberately omits a PDF, a chapter and a chart. Add `--lang zh` for Chinese or `--json` for agent tools.

The full skill includes the same checker. Installing both is optional. Omit `--apply` for a dry run. The installer backs up an existing recognized installation. [Agent-specific paths and example prompts](docs/agents.md) cover Codex, Claude Code, Cursor and Copilot.

## Open your first paper

From this checkout, set the project path and use the actual filenames. Use **one** of the following scopes.

```sh
TV="$PWD/scripts/texview.py"
cd "/path/to/your/project"

# Check the handoff without registering files or starting anything.
python3 -I -B "$TV" check . --main paper.tex --pdf build/paper.pdf

# Register only the manuscript, its exported PDF and supported figures.
python3 -I -B "$TV" add . --main paper.tex --pdf build/paper.pdf --json
```

If your library is already running, refresh it. Otherwise, on the reader's Linux computer, start it with `python3 -I -B "$TV" library --port 0`. The address printed in your terminal includes a secret. Keep it private.

| What you want to show | Arguments after `python3 -I -B "$TV"` |
| --- | --- |
| Only an exported PDF | `add . --pdf final.pdf` |
| A Word paper with its exported PDF | `add . --docx draft.docx --pdf draft.pdf` |
| A whole authorized project | `add . --project --main paper.tex --pdf build/paper.pdf` |
| Temporary access to one paper on this computer | `preview . --pdf final.pdf --bind 127.0.0.1 --detach --json` |

**Whole-project access includes future files.** Everyone with library access can see supported PDFs, images, Markdown notes and CSV data beneath that root. Keep personal folders out of it. A single-paper grant is usually enough. A Word document supplies captions and embedded figures. Export the reading PDF using your existing tools.

## Review an agent's changes

![Project page with manuscripts, figures and captions](docs/demo-project.png)

- **Find the right draft.** Use `Ctrl K` or `⌘ K`, filter by paper or subfolder and share a direct link that excludes your password. A stale PDF is marked **Rebuild needed**.
- **Compare two papers.** Select A and then B, even across filters. Scroll together or independently. The mobile switch shows both names. [See side by side](docs/demo-compare.png).
- **Review several edits together.** Confirm a version in your browser. Compare it with later builds when snapshots are available. Select changed pages, add feedback and copy a Markdown checklist for the agent. [Review workflow](docs/quickstart.md).
- **Keep control of exports.** Download one PDF or review the exact ZIP manifest before downloading selected papers and figures. A changed file prompts a fresh check. Archiving a project is reversible and leaves the original files in place.
- **Stay on the same page.** Switch languages during a search, a side-by-side comparison or a reading session. Your PDF, page and zoom stay in place. Manuscripts, comments and compiler output keep their original language.

<p align="center"><img src="docs/demo-project-mobile.png" width="31%" alt="Project on a narrow screen"> &nbsp; <img src="docs/demo-reader-mobile.png" width="31%" alt="PDF fitted to a narrow screen"> &nbsp; <img src="docs/project-figure-mobile.png" width="31%" alt="Figure preview and filmstrip"></p>

## Point to the detail your agent should change

![Selecting the July dip in a plot and writing a high-priority note beside it](docs/demo-annotation.png)

Open a figure and choose **Add note**, or press `R` over a PDF. Drag around a detail or tap once to pin it. **Save & add** keeps the same view for your next note. Press `N` to comment on a whole page.

In **Review**, select the open notes you want to share and choose **Copy list**. Paste the Markdown into your writing agent. It includes the revision, figure or page and the marked coordinates. You can download a marked PNG separately. Notes stay in this browser and marked images are created only on request.

[See the review list](docs/demo-feedback.png) · [Annotate on a phone](docs/demo-figure-mobile.png) · [What gets shared](docs/quickstart.md#mark-a-figure-or-page)

## Run privately

By default, `library` and `demo` listen on loopback. Use the [Windows launcher](client/README.md) over SSH, or configure a [private LAN site](docs/quickstart.md). The broader `serve` workbench can expose source and logs and defaults to all IPv4 interfaces. Bind it explicitly. Builds and external snapshot tracking are opt-in. HTTP on a LAN is unencrypted.

The browser uses bundled PDF.js resources with no CDN. [Security boundaries](SECURITY.md) cover credentials, browser records, archives and build permissions. The screenshots use synthetic documents. No live paper library is hosted on GitHub.

## Verify or package

Keep the complete `scripts/` directory when upgrading. `doctor --json` reports missing server modules and reader assets. The existing command line, project registry and browser-local review records require no migration.

```sh
python3 -I -B texview.py doctor
python3 -B -m unittest discover tests
python3 -I -B tools/package.py --build
(cd dist && sha256sum -c SHA256SUMS)
```

The [distribution guide](docs/distribution.md) lists the six local artifacts, installation checks and the text-only marketplace package. For maintenance see the [code map and benchmark](docs/architecture.md), [contributing guide](CONTRIBUTING.md), [interaction tests](docs/interaction-checks.md) and [full Chinese reference](README.zh-CN.md).

The bundled [PDF.js notices](scripts/static/vendor/pdfjs/NOTICE) and [license](scripts/static/vendor/pdfjs/LICENSE) apply to the vendored components. No separate license has been granted for the original project code.
