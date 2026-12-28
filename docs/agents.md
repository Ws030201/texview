# Install an agent skill

[Overview](../README.md) · [中文指南](../README.zh-CN.md) · [Connection guide](quickstart.md)

Install on the computer where your **agent can read the manuscript**. If you write on a Linux server and read from Windows, the server gets the skill. The Windows side needs a browser and, for an SSH connection, the optional launcher.

## Choose one

- **texview** provides the library, bundled reader, overlays, figure browser, version tools and the read-only checker. The host needs Linux and Python 3.11+.
- **texview Paper Check** is an independent, small text-only skill. It reports candidate outputs, newer inputs, unresolved references and categories from a named log. It uses Python 3.11+ and POSIX file descriptors on Linux, macOS or WSL. It cannot serve a web page.

The helper scripts require permission to run local Python. A cloud agent without access to your files cannot inspect them. Remote agents may have different skill folders and network restrictions.

## Install from source

From the root of this checkout run one preview. Check the target, then repeat with `--apply`. The last path component **is the skill name**.

```sh
python3 -I -B tools/install.py --skill-only
python3 -I -B tools/install.py --skill-only --apply
python3 -I -B "$HOME/.agents/skills/texview/scripts/texview.py" doctor
```

For the standalone checker use the following instead.

```sh
python3 -I -B tools/install.py --paper-check --apply
python3 -I -B "$HOME/.agents/skills/texview-paper-check/scripts/check_paper.py" --version
```

For a direct trial of the Paper Check installation, run `python3 -I -B "$HOME/.agents/skills/texview-paper-check/scripts/check_paper.py" "$HOME/.agents/skills/texview-paper-check/examples" --main trial.tex`. Expect two unresolved inputs and a missing PDF. Add `--lang zh` for Chinese.

The default is a personal installation under `~/.agents/skills/`. Choose a different folder with `--target`, for example `--target "$HOME/.claude/skills/texview"`. The install script is for a source checkout. If you already have the packaged ZIP, verify the checksum first and extract its one full folder into the skill directory. Never copy just the instruction file when you need the bundled scripts.

| Host | Example personal target for the full skill | Invocation to try |
| --- | --- | --- |
| [Codex](https://developers.openai.com/codex/skills/) | `~/.agents/skills/texview` | `$texview` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `~/.claude/skills/texview` | `/texview` |
| [Cursor](https://cursor.com/docs/context/skills) | `~/.cursor/skills/texview` | Ask the agent to use texview |
| [GitHub Copilot](https://docs.github.com/en/copilot/concepts/agents/about-agent-skills) | `~/.copilot/skills/texview` | Describe the paper and ask to use texview |

These are discovery paths from the host documentation. Availability depends on the product version, workspace and execution permissions. Native end-to-end tests across all these clients are pending. Reload skills or start a new session after installation. Avoid duplicate copies under several discovery roots.

## Try these prompts

**Read-only check**

> Check whether `build/main.pdf` includes the last edits to `main.tex`. Check `build/main.log` for warnings. No build, server or registration.

**Single paper**

> Use texview to add only `paper.tex` and its output `build/main.pdf` to my existing library. Report the PDF state and number of figures. Keep my other files private.

**Project**

> Add this entire writing project to my private texview site. All its PDF, image, Markdown and CSV files are intended for library readers. Pair `main.tex` with `out/main.pdf`. Give me the project link.

**Revision review**

> Open the existing preview at `fig:ablation`. Keep the build workflow unchanged. I’ll send my selected pages and comments back as Markdown.

## Verify, update or roll back

The installer copies only approved resources, validates the reader and preserves a recognized previous skill as a timestamped sibling. It refuses to replace an unrelated directory. It does not restart a live instance. To roll back, stop only the matching instance you own, move the new directory aside and restore the named backup. Retain the same management home.

A temporary demo creates isolated sample files. An actual registration writes the account’s catalog and is visible to everyone with library access. See [security and privacy](../SECURITY.md) before exposing a listener or enabling snapshots.
