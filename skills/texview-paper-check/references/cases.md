# Reviewer field guide

## A local trial in under a minute

In the installed `texview-paper-check` folder run this command. The bundled example is a deliberately incomplete handoff. No manuscript, TeX installation, PDF or network is needed.

```sh
python3 -I -B scripts/check_paper.py examples --main trial.tex
```

Expect “Hold the export” and “PDF missing” (`verdict=blocked`, `status=missing_pdf`). The chapter `methods` at line 5 and the figure `plots/flow.png` at line 6 of [trial.tex](../examples/trial.tex) are unresolved. A useful response would be “Hold the handoff. I found the main file, but the PDF, a chapter and the chart are missing. Confirm the intended project directory first.”

Add `--json` for a structured report. The script creates no output file. To test a real handoff replace `examples` with the selected project and specify its own main file and PDF.

## Typical decisions

| Observation | Suggested handoff |
| --- | --- |
| Two main files | “I found `paper.tex` and `supplement.tex`. Which one should I check?” |
| Same name in `build/` and `delivery/` | “Which export will you send?” Use the selected `--pdf` on the next check. |
| Newer chart | “The exported PDF predates `plots/flow.png`. Rebuild and review Figure 2.” Only mention a figure number the author has identified. |
| No main supplied for `final.pdf` | “The header and end marker are present. I need its matching source to estimate freshness.” |
| `missing_citation` on log line 84 | “One citation warning near log line 84. Inspect the corresponding bibliography entry and last bibliography pass.” |
| `error` and older log | “The log contains an error, but newer inputs exist. Check the log from the most recent build.” |
| No log diagnostics | “No recognized messages in the checked portion.” This is insufficient evidence for a successful build. |

## What the helper actually checks

- Only a selected project. Relative paths must stay beneath it. Hidden components, symbolic links, hard-linked files, device files and parent traversal are excluded. Pass ordinary files on Linux, macOS or WSL.
- A named PDF is used as given. With a main alone, prefer the adjacent same-stem PDF. If absent, look for a unique same-stem PDF below the root. With no file arguments, inspect candidate TeX preambles and fall back to PDF-only candidates.
- Follow common literal `input`, `include`, `subfile`, `includegraphics`, `bibliography` and `addbibresource` arguments. Check detected input modification times. The actual build directory, TeX search paths, custom macros, generated data, packages and clocks can affect results. A check cannot prove that the displayed PDF was built from the named file.
- Scan at most 4,096 directory entries, 128 candidate preambles, 256 input references, 1 MiB per source, 4 MiB of source total and 2 MiB of a requested log. Results expose up to 40 candidates or issues and 30 diagnostic locations. Limits can yield partial coverage.
- A completed report exits with code 0, even when its `verdict` is `blocked`. Usage and access errors exit with code 2. Read `verdict` and `status` in schema 1 reports. No result is a scientific review or a substitute for checking the rendered pages.
## Handing a result to a viewer

If the author separately asks to see the export, hand off the selected paths and evidence to their existing reader. For example, “Use the already selected `paper.tex` and `delivery/paper.pdf`. Check the figure near section 3. The chosen log predates the source, so confirm the build before sending.” Use an exact figure or page only when known. Never include the text of a private note, a password or a private link in a public handoff.

An installed full texview skill can open the paper when asked. The standalone checker requires no viewer and never registers the project. A PDF can have `status=current` with `verdict=review` when the requested log is older than the inputs or contains diagnostics. Review the evidence before deciding to share.
