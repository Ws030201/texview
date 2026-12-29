# Distribution and release checks

[Overview](../README.md) · [Install a skill](agents.md) · [Marketplace copy](marketplace.md)

From a clean checkout on Linux with Python 3.11+, review the output list and build locally.

```sh
python3 -I -B tools/package.py
python3 -I -B tools/package.py --build
(cd dist && sha256sum -c SHA256SUMS)
```

The builder assembles approved files in a temporary directory. It validates documentation links, the PDF.js manifest and the unpersonalized Windows launcher. It extracts both skills, runs the checker from a different working directory and exercises registration in a temporary catalog. It runs the standard-library tests in **both** unpacked source distributions. Only after validation does it update the local `dist/` files.

| Output | Intended recipient | Contents |
| --- | --- | --- |
| `texview-skill.zip` | Agent with Linux file access | Single `texview/` folder with instructions, references, viewer, checker, demo and offline assets |
| `texview-paper-check.zip` | Agent that only needs local checks | Single `texview-paper-check/` folder with readable Python, instructions, examples and metadata |
| `texview-windows.zip` | Windows reader | Universal library launcher and optional per-project launchers |
| `texview-client.zip` | A mix of desktop systems | Windows, Linux and macOS client tools |
| `texview-linux.tar.gz` | Linux host | Full distribution with a relative entry symlink |
| `texview-source.zip` | Source review and portable extraction | Approved sources, offline assets, examples, documentation and tests. The root Python entry is a regular file |
| `SHA256SUMS` | Anyone verifying the downloads | Digest for each of the six archives |

The repository also contains historical design evidence and GitHub contribution templates. Those belong to the public project history and are intentionally outside the runtime archives.

## Review before sharing

1. Compare the staged filenames to the intended scope. Inspect screenshots and any hand-authored documents. Do not include personal launchers, TeX build output, local library configuration, tokens, manuscripts, private paths or usage logs.
2. Verify extracted folders independently. Under `texview/` run `python3 -I -B scripts/texview.py doctor`. Under `texview-paper-check/` run `python3 -I -B scripts/check_paper.py --version`. Use the [interaction checks](interaction-checks.md) for UI changes.
3. Confirm that the skill name, folder, version and supported platforms match the published description. Preserve PDF.js notices, fonts and related license files in the full distribution.
4. Only the text-only checker is prepared for a marketplace text-package review. Review current marketplace requirements, your distribution rights, pricing and terms before listing. Building these packages does not upload them or enter an agreement.

To verify a Windows download, compare `Get-FileHash -Algorithm SHA256 .\texview-windows.zip` with the corresponding entry in the trusted manifest.

## Existing installations

Install the complete `scripts/` directory, including `texview_core/` and `static/`. Use `python3 -I -B scripts/texview.py doctor --json` from the installed skill to check both inventories. A missing file or unexpected symlink appears in `missing`. See the [code map](architecture.md) for the shared release inventory.

Review the installer's dry run and backup location. Keep your current project registry and site configuration. Upgrade both backend and frontend at the same time. A running Python process needs a coordinated restart for new backend endpoints. Stop only an instance you own and have selected. The installer does not restart services.
