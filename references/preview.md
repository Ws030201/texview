# Preview and access

Use `python3 -I -B "$TV" doctor --json` to check the installation. Missing optional tools do not prevent reading. `demo` creates a temporary sample library on a random loopback port when the user explicitly wants a trial. It runs in the foreground until interrupted.

For a PDF-only preview supply `--pdf` alone. For a LaTeX preview specify `--main` and the intended `--pdf`. Word figure extraction is a library feature. Use the exported PDF for a temporary preview. If an author requested a page, use the physical PDF page number starting at 1. For a figure use its actual label, relative image name or the gallery. Do not guess a page from a source line.

- Repeating an identical `preview` can reuse the reader. Check `reused`. A page fragment changes the new link only.
- `--detach` creates process state under the account's management directory. The default viewer leaves the project untouched. Only add `--track-pdf` upon explicit approval to save external PDF snapshots under `.texview/history/`. That also makes versions available to the preview reader.
- To stop a requested preview, repeat its arguments with `--close` instead of `--detach` or use `python3 -I -B "$TV" stop --port "$PORT" --if-id "$INSTANCE_ID"` from the original result. Do not match by PID alone. If a port is busy leave it in place and choose an available port.
- A Windows user can use the separate universal launcher from the public distribution. Keep SSH passwords in the system OpenSSH prompt. If the user requests a temporary loopback library, `python3 -I -B "$TV" library --port 0 --detach --json` starts one for **all registered projects**, including archived items. Avoid granting the full library for a single-file request.
- `serve` is a separate workbench that can expose source and diagnostics. Use it only for an explicitly requested workspace. Automatic building, manual build controls, Git inspection, latexdiff and source snapshots each require explicit authorization. Treat TeX and build configuration as executable input. Never enable command execution for untrusted projects.

If a browser times out, determine whether the user is local, on the same trusted LAN, or using SSH. Check the actual interface and matching service. A server-side response does not prove the author's device can reach it.
