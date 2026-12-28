# From a writing project to a browser

[Overview](../README.md) · [Agent install](agents.md) · [中文完整手册](../README.zh-CN.md)

The examples use `TV="$HOME/.agents/skills/texview/scripts/texview.py"`. If you run from a checkout instead, set `TV="$PWD/scripts/texview.py"` there before entering your paper directory.

## One reader, one paper

```sh
TV="$HOME/.agents/skills/texview/scripts/texview.py"
cd "/path/to/paper"
python3 -I -B "$TV" preview . --main main.tex --pdf build/main.pdf --bind 127.0.0.1 --detach --json
```

Open the returned private `url` on the host. Append one targeting option to the command if useful, such as `--page 4` or `--figure 'fig:flow'`. Repeating the same preview can reuse its process. To close only that preview, repeat the command with `--close` in place of `--detach`. For an exported PDF without TeX use only `--pdf`.

For a phone on the same trusted network, replace the bind address with the server's private IPv4 address. Avoid public networks. Check the selected interface, network isolation and host firewall if the page times out. A local success cannot establish connectivity from another device.

## One shelf, many projects

Ask the writing agent in each directory to register the chosen grant using the same Linux account. If you prefer the CLI, use one of these commands from the root of the corresponding project.

```sh
python3 -I -B "$TV" add . --main main.tex --pdf build/main.pdf --json
python3 -I -B "$TV" add . --pdf translation/paper.pdf --json
python3 -I -B "$TV" add . --project --name "River study" --json
python3 -I -B "$TV" projects --project --json
```

The first two commands grant single papers. The third grants the current directory and future supported files to library readers. Only use it when all that content is meant for this audience. The last command lists projects. Your open shelf should update within a few seconds. An `href` is a relative route. A configured site also supplies a stable `project_url`.

- **Same Linux computer** — Run `python3 -I -B "$TV" library --port 0` once. Leave the process running while reading. Add `--organize` for local starring, renaming and archiving.
- **Windows over SSH** — Install the full skill on the server. Copy [the universal launcher](../client/texview-library.cmd) to Windows, double-click it and enter the server and username. Check the fingerprint and enter any SSH password in the system prompt. Leave the launcher window open. See the [client guide](../client/README.md). No separate tunnel per project is required.
- **A private LAN site** — Follow the steps below. Browsers connect directly with a texview password. A Windows launcher is unnecessary in this mode.

## Set up the optional LAN site

Use only on a trusted private network. The service speaks plain HTTP. For encrypted transport choose the SSH route. From this checkout on a Linux host with systemd user services, substitute the host's actual address and a narrow trusted CIDR. Check the intended port first. These commands are for a new installation.

```sh
python3 -I -B tools/install.py --skill-only --apply
python3 -I -B tools/configure_site.py --bind 192.168.50.20 --network 192.168.50.0/24 --port 8767 --apply
mkdir -p ~/.config/systemd/user
cp -i texview-library.service.example ~/.config/systemd/user/texview-library.service
systemctl --user daemon-reload
systemctl --user enable --now texview-library.service
systemctl --user is-active texview-library.service
```

Use the reader password from your private `~/.texview/site.toml`. Keep it out of logs, tickets and source control. For separate organizer access include `--allow-organize` at configuration time. Existing configuration is protected from accidental replacement. The port and address must match the site configuration. Check your system's user-service persistence if you need it to survive logout. Keep router port forwarding off.

## Switch languages

Choose the globe at sign-in, on the shelf, in the PDF reader or in the two-paper view. On a narrow screen the button may read **EN** or **中文**. The browser remembers your choice for this address. The [Windows connection page](login-ssh-en.png) also passes it to the library after SSH sign-in. Language changes leave file names, search terms, notes and paper text alone.

## Mark a figure or page

1. In **Urban rivers** open a plot and choose **Add note**. A linked plot has the same notes in the project preview and its manuscript. An unlinked project image has its own list in the preview.
2. Drag across a detail or tap once to pin it. Zoom with **+**. Tap the hand to pan, then tap it again to mark. The percentage button fits the image. To place a mark with a keyboard, focus the image and use the arrow keys. Hold Shift to resize or press Delete to clear.
3. Write the requested change. A category and **High priority** are optional. Save with `Ctrl Enter` or `⌘ Enter`. **Save & add** or `Ctrl Shift Enter` keeps the current view. Close and reopen the same target to recover an unfinished note while this tab remains open.
4. In the PDF press `R` to mark a page directly, `Esc` to cancel or `N` to write a page note. Selecting text offers a comment on that passage. Retaining up to 300 characters of the original text requires checking the quote option.
5. Open **Review** or click the count beside **Add note**. Click a note to return to its position. The pencil edits it. Resolve completed work or reopen it later. Filters narrow the visible rows. **Copy list** uses all checked, unresolved items in the current review, including checked rows hidden by a filter. The copy icon on one row copies only that note.

The Markdown checklist gives the version, target and precise location when marked. Percentages start at the top left. A mark on an original figure uses its own dimensions. A mark on the PDF or a table excerpt uses the full PDF page. A figure PDF's own page number is separate from the manuscript page. If the figure changes, the previous marker is hidden and excluded from current bulk copies. Use local history to review earlier feedback.

To share a picture, click **PNG** in the editor and attach the downloaded file yourself. The crop includes some surrounding content, so inspect it before sharing. Saving or copying a checklist never sends a message or exports an image. Notes and locations are local to the browser profile and address. The in-memory draft disappears on reload. Changes received while writing a manuscript note wait until the editor closes.

[Plot example](demo-annotation.png) · [Page pin on a phone](demo-annotation-mobile.png) · [Review drawer](demo-feedback.png)

## Review a change

1. In a paper, confirm the version in **Review**. Your browser stores the version ID and your own review records. It does not preserve the PDF as a baseline.
2. Use the project's normal build to replace the PDF. The reader polls about every three seconds. It retains page and zoom where possible. A change prompt can take you to a modified page.
3. Compare to the confirmed or previous version when the earlier bytes are still available. For long-lived history explicitly use `--track-pdf` on a temporary preview or workbench. This writes snapshots to `.texview/history/`. The shared project shelf does not publish this history.
4. Mark changed pages, add comments and copy a Markdown list to your writing agent. Check selections before sharing quoted evidence. Browser records are independent on other devices and origins.

To compare **different documents**, select them in the project. The first selection becomes A. Keep selecting across filters and use the selected count to inspect the order. For a whole-project bundle use the project menu, then review filenames, sizes and excluded items.

## Workbench for trusted projects

```sh
python3 -I -B "$TV" serve . --main main.tex --bind 127.0.0.1 --port 0
```

Use this only if source and diagnostics should be visible. Adding `--build` enables trusted compilation, with debouncing, timeouts and PDF snapshots. Adding `--track-pdf` instead follows externally generated PDFs. Source snapshots, Git reads and latexdiff are separate opt-ins. See [the complete command reference](../README.zh-CN.md) for engine settings, project configuration and permissions.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Port already in use | Leave the listener alone. Choose `--port 0` for a temporary reader or a different fixed site port. |
| No owned process on that port | The listener may be another app or another account. Check the matching instance, signed-in user and management home before using `stop --if-id`. |
| Browser shows no new version | Check the exact PDF path and `check` output. A source edit alone cannot update the rendered PDF. |
| Chinese text fails to compile | Check the project's XeLaTeX engine, ctex or xeCJK packages and fonts. Reading an existing PDF does not need them. |
| Missing viewer assets | Run `doctor` from the installed copy. Restore the complete skill folder and verify the package checksum. |
| Sign-in works but the library is empty | Confirm the site and agent use the same Linux account and `TEXVIEW_HOME`. |
