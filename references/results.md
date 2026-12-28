# Results and example handoffs

| Evidence | Say |
| --- | --- |
| `add` returned `registered` | Directory grant recorded. Indexing can still be in progress. |
| Reader returned `ready` | PDF found. If a main exists, detected inputs are no newer. A PDF alone is readable with unknown source freshness. |
| `stale` | The available PDF predates at least one detected input. Mention the known file and keep the original build workflow. |
| `missing`, `pending`, `ambiguous`, `scanning` | Waiting for output, incomplete write, needs explicit selection or still indexing. |
| `partial`, `partial_figures`, `missing_figures` | State the limit or count. A missing reference may require a custom macro or search path. |
| `check` gave `choose`, `blocked` or `review` | Give candidates, a blocker or a concrete follow-up. Check names differ from reader names. Never equate a clean log scan with a successful compile. |

## Examples

**User:** “把这篇译稿放到我的项目库，不要展示同目录笔记。”

**Action:** Register the selected PDF or main and PDF without `--project`. Check for overlapping grants if exclusion matters. Return the supplied link only if it exists.

**Possible report:** “已登记译稿 `zh/main.pdf`。本次只登记这一篇。项目库会自动同步。只有 PDF，无法判断源文是否更新。”

**User:** “Show the current result on my phone, but don’t compile.”

**Action:** Resolve the main and output, then request a temporary LAN preview. Use the actual link in the private reply.

**Possible report:** “Open the existing PDF using the private link above. One main, three figures, one table. The methods chapter is newer than the PDF. Automatic builds are off and reader authentication is on.”

**User:** “The agent changed chapter 2. Did the PDF catch up?”

**Action:** Use `check` with the actual paths. No catalog, server or build action. When the project uses dynamic TeX inputs, explain which evidence is incomplete.
