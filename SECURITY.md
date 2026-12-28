# Security and privacy

## Private reports

Do not open a public issue with a credential, a private document, a live server address or a reproducible access bypass. Use GitHub's private vulnerability reporting option if it is available for this repository. If it is unavailable, ask the maintainer for a private reporting channel without disclosing the issue publicly. Reproduce with a minimal synthetic project and include the texview version, operating system, command mode and expected boundary.

If a link or password was exposed, stop using it, replace the affected credential through your own account administration process and terminate the matching session. Removing a URL from a discussion cannot invalidate it.

## Know the audience

| Operation | Local changes | Audience |
| --- | --- | --- |
| `doctor`, `check` | No project writes or listeners | Person running the command. An agent host may retain tool output |
| `demo` | Temporary sample files and isolated catalog until normal exit | Loopback reader with its temporary password |
| `add` | Writes the account catalog | Every library reader, including readers of archived projects |
| `add --project` | Grants directory discovery, including future supported files | Every library reader |
| `library` | Loopback by default. Optional organizer updates catalog metadata | Reader or organizer, depending on the login |
| `preview --detach` | Starts or reuses a private reader, can create process records | Anyone able to reach the listener with its link |
| `serve` | A wider workbench. Additional flags enable actions | May expose TeX, text files, chapters, builds, logs and history |

- A project is a trust boundary. Name a single paper when notes or other PDFs are private. Use separate roots for unrelated material. Avoid home directories, shared workspace parents and generated files containing secrets.
- Archiving is organizational. It does not revoke access or create a backup. Remove every overlapping grant to revoke publication, including any parent directory grant. A downloaded ZIP cannot be recalled.
- The library supports a defined set of text and image formats. Text is displayed without running embedded HTML or fetching remote Markdown images. Directory ingestion rejects links and has scan limits. The ordinary workbench may follow internal symlinks only after containment checks. Do not trust filename exclusions to identify confidential documents.
- Untrusted TeX and build tools can execute code. Enable `--build`, `--allow-build-button`, `--allow-git`, `--allow-latexdiff` and dynamic project administration only after establishing the appropriate trust and permissions. Do not treat process limits as a sandbox.
- Feedback stays in this browser’s IndexedDB under a document ID. It can contain relative figure paths, revision identifiers, coordinates, notes and explicitly included quotations. Unfinished comments survive dismissal only in the current tab’s memory. Review records do not contain image pixels. The optional PNG export includes content around the selected area. Inspect the file and pasted Markdown before sending either to another person or agent.
- `--track-pdf` and building can persist document snapshots under `.texview/history/`. Source snapshots require an additional option. Browser storage can hold bookmarks, progress, confirmation IDs, selected text and review notes. Use a private browser profile on a shared computer.

## Protect the connection

Use loopback for local reading. Prefer SSH on an untrusted network. The LAN site uses HTTP and has no transport encryption. Never publish it using router port forwarding. Unlike the loopback library, `serve` defaults to all IPv4 interfaces. Set `--bind 127.0.0.1` when local access is sufficient.

A private startup link can contain a reader credential. The browser converts it to an HttpOnly session and removes the credential from the address bar. Initial requests, terminal scrollback and intermediary logs can still reveal the original URL. Use credential-free project and page links for bookmarks. Never post raw `open` or `preview --json` output, SSH credentials, site configuration, live screenshots or unsanitized build logs.

The Windows connection page collects the SSH destination. The system OpenSSH program handles authentication. Only trust a launcher from a source you reviewed. Verify the host fingerprint before signing in.

## Distribution checks

The public archive is assembled from an explicit list. The builder checks for secret-shaped values and machine-local paths, validates the vendor manifest, compares the generic launcher with its template and tests extracted archives. Review staged changes and screenshots as well. A matching SHA-256 digest detects changed bytes relative to that manifest. It does not authenticate the distributor.
