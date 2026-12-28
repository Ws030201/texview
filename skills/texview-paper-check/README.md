# texview Paper Check

Ask your writing agent **“Did the PDF catch up with my last edits?”** It checks the exported file, follows common LaTeX inputs and flags newer or unresolved files. Pass an existing log to get category counts and line hints.

Keep this directory intact inside a skill directory supported by your agent. The folder name is `texview-paper-check`. Start a new session or reload skills as required by the host. Try the bundled sample from inside that folder. It intentionally reports a missing PDF, chapter and figure. You do not need to share a manuscript.

```sh
python3 -I -B scripts/check_paper.py examples --main trial.tex
```

For your own project, run the helper there using its absolute path.

```sh
python3 -I -B "/path/to/texview-paper-check/scripts/check_paper.py" . --main paper.tex --pdf build/paper.pdf
```

Use Python 3.11+ on Linux, macOS or WSL. No reader, account, TeX distribution, network access or extra Python packages are needed. The command prints Markdown to standard output. Add `--lang zh` for Chinese, `--json` for automation or `--log build/paper.log` for a specific log.

The helper does not compile, start a web service, register projects or transmit files. Your agent host has its own data-handling settings. The check is based on recognizable inputs, timestamps and basic PDF markers. See [the local trial and limits](references/cases.md).
