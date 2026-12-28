# Listing draft for texview Paper Check

**Status** — Prepared for creator review. No marketplace approval, pricing, seller account or endorsement is implied.

## Listing fields

**Product name** — texview Paper Check

**One-line description** — Find out whether the PDF you are about to share is older than your latest LaTeX edits.

**Audience** — Researchers, graduate students, research engineers and writing agents preparing a handoff to a coauthor or supervisor.

**Suggested categories** — Research, writing, developer tools.

**Search phrases** — LaTeX, paper review, stale PDF, missing figure, citation warning, manuscript handoff, compiler log.

## Description for your listing

Your writing agent just changed the methods section. The exported PDF still opens, but is it the one you meant to send?

Paper Check reads the selected project locally and gives you a short answer with evidence. It follows common chapter, figure and bibliography references, compares their timestamps with the PDF, and calls out unresolved paths. If two exports are plausible, it asks which one you intend to use. Supply a matching TeX log for error and warning counts with line hints.

You get a Markdown handoff in English or Chinese for your coauthor or a structured JSON report for another agent. No TeX installation, network access, web server or additional Python packages are required. The helper leaves manuscript files untouched.

**Included** — A standalone Agent Skill, auditable Python checker, metadata, local trial and worked examples. Requires an agent with local file and Python execution access. Python 3.11+ on Linux, macOS or WSL. The host agent's own data handling policies still apply.

**Limits** — Timestamps and PDF markers cannot prove which build produced a file. This helper does not expand every TeX macro, typeset a paper, check scientific claims or validate a journal's submission rules. It does not include the web reader. The full texview skill includes this checker. The checker source is also visible in the public repository.

## Example

> Check whether `build/main.pdf` is current for `main.tex`. Inspect `build/main.log` too. Don't change anything.

**Illustrative output**

> **Hold the export.** `sections/methods.tex` is newer than `build/main.pdf`. Four inputs checked. The selected log has one citation warning near log line 84. Review the bibliography entry, rebuild with your existing workflow and verify the methods section in the new PDF.

## Creator checklist

- Use `dist/texview-paper-check.zip`. The root folder is `texview-paper-check/` with its own [SKILL.md](../skills/texview-paper-check/SKILL.md). Inspect the ZIP and review the [worked examples](../skills/texview-paper-check/references/cases.md).
- The full viewer ZIP contains bundled PDF.js, binary fonts, character maps and decoders. Its contents and install requirements differ. Do not present the reader screenshots as functionality of the standalone checker.
- Try the extracted skill in the intended agent hosts before making compatibility claims. Local CLI validation does not establish approval by a marketplace or another agent vendor.
- Review the current [Agensi creator checklist](https://www.agensi.io/learn/skill-md-creator-checklist), [security review notes](https://www.agensi.io/learn/how-agensi-security-scan-works) and [seller page](https://www.agensi.io/sell). Confirm distribution rights and choose terms before submitting anything. Avoid screenshots, prompts and logs taken from confidential research.
