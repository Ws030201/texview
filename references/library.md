# Existing library

Registration and management run on the Linux host where the work lives. The account catalog normally resides in `~/.texview/library.json`. The viewer polls periodically, usually every three seconds. A site may be offline at registration time. A returned site URL reflects its configuration.

## Work with grants

- A named paper includes its PDF and supported figures or table captions. Give the project root plus relative paths to group nested papers correctly. A specific file alone uses its parent for grouping.
- An explicit directory grant covers all supported documents beneath the root. Hidden folders and links are skipped. Do not rely on filters to protect private content. The reader excludes raw TeX, Word, logs and build history from this library.
- To list project cards use `python3 -I -B "$TV" projects --project --json`. To list individual grants omit `--project`. Only inspect the inventory when the request needs it. Do not paste an unrelated catalog into a response.
- For two existing papers in the same project open its project link. Select A then B and choose 对照阅读. Selection survives a filter change. The mobile switch shows both names. For two revisions of **one** paper see the separate history workflow.
- A paper card downloads that PDF. Selected ZIPs follow the selection order. Whole-project ZIPs include all available papers and optional illustrations, excluding notes, source and CSV. Review the manifest including any filtered-out or stale paper before download. Recheck after a change warning.

## Reversible organization

Use the exact project ID from `projects --project --json`. Pick one requested action.

```sh
python3 -I -B "$TV" archive "$PROJECT_ID" --project --json
python3 -I -B "$TV" restore "$PROJECT_ID" --project --json
python3 -I -B "$TV" star "$PROJECT_ID" --project --json
python3 -I -B "$TV" unstar "$PROJECT_ID" --project --json
```

Verify the returned action and the updated entry. Archiving changes visibility in the shelf and preserves reader access. For explicit revocation use `remove "$ENTRY_ID" --json` with an **individual grant ID**. Removing a directory grant leaves named grants intact. Removing a paper alone cannot hide it if an active directory grant still publishes the PDF. Verify all overlapping grants before promising revocation. No operation should delete or relocate the manuscript.
