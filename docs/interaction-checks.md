# Multi-paper interaction checks

The original [December design review](https://github.com/Ws030201/texview/tree/7382506ddf996d229c66f99842bc71961f9be809/docs/design-review) describes the earlier product. This page records the follow-up checks for 1.0.0. The historical report, screenshots and baseline hashes are preserved.

## 1.1.1 polling and downloads

- Run the indexing tests with `python3 -B -m unittest discover tests -p test_indexing.py`. An updated file invalidates its own reader, including when the replacement preserves both size and timestamp. Changes to another paper refresh the shelf without interrupting the reader.
- Run `python3 -B tools/check_library.py` to cancel a delayed ZIP manifest, replace a PDF between review and confirmation, verify that the old selection is rejected and download a newly reviewed archive.
- Use the [synthetic benchmark](architecture.md#measure-a-change) to compare first indexing, idle polling, edits and response sizes on the same host.

## 1.1.0 review checks

Use `python3 -B tools/check_demo.py --screenshots /tmp/texview-review` for the [figure editor](demo-annotation.png), [touch layout](demo-figure-mobile.png), [Chinese dark mode](demo-annotation-zh.png) and [review list](demo-feedback.png). The fixture creates temporary synthetic studies. Firefox WebDriver drives real mouse and emulated touch input. No physical handset is required by the test.

| Scenario | What the test verifies |
| --- | --- |
| Switch languages | Retain sign-in input, a live filter, the same two PDF canvases, the reader page and manual zoom. Reload preserves the chosen language. |
| Add feedback | Drag in reverse, dismiss and recover a draft, mark a second point, save, confirm deletion, then find the first marker from the manuscript. |
| Send selected comments | Resolve and reopen notes. Filter by figure and inspect the generated checklist for the chosen version, relative path, priority and top-left coordinates. Only an explicit PNG action creates an image. |
| Mobile and desktop | Test direct PDF selection with touch, check that key controls fit at ten widths between 320 and 1280 pixels and preserve the page across changes. |

Use `python3 -B tools/check_browser.py --preview-only` to follow a replacement figure, compile during note entry and merge separate comments from two tabs. Run `node tools/check_ui.mjs` for coordinate bounds, cropped excerpts, Markdown and data isolation.

## Project and shelf checks

Run `python3 -B tools/check_product.py --screenshots /tmp/texview-interactions` in the source tree. It creates a disposable catalog and tests the live reader with three different PDFs, four figures, a table, a note and a CSV. It uses a fresh desktop Firefox profile with external HTTP traffic disabled. The optional Chrome runner requires a local browser and compatible driver.

| Review item | Verified behavior in Firefox |
| --- | --- |
| A1 · Download scope | A filtered whole-project manifest lists three papers, four figures and caption files. Replacing a file before confirmation cancels delivery. The selected ZIP contains exactly the two original PDFs in selection order, checked byte for byte. |
| A2 · Filtered target | A single match points to its own paper and download ID. Empty results offer no hidden reader target. |
| A3 · Pair selection | The batch action and quick command both open the chosen four-page and two-page papers in order. Three candidates require an explicit choice. |
| A4 · Freshness | The stale main is marked for recompilation and offers the existing PDF. PDF-only grants stay readable. |
| B1 · Selection | Searching again retains the first selection and discloses the hidden count. |
| B2 · Menu focus | Six incoming projects do not replace an unrelated open menu or its focused item. The shelf updates after close. |
| B3 · Back | Switching figures and pressing Back closes the preview, restores the original card and retains the category. Forward reopens the preview without adding a duplicate history entry. Back twice returns to overview. |
| B4 · Short screens | The first reading action stays inside all nine tested viewports. |
| B5 · Pair zoom | A browser Ctrl-wheel event changes both rendered widths and the zoom control. Physical trackpad gestures still need device testing. |
| C1 · Shelf density | Compact list shows at least five names at 1366 × 768, three at 390 × 844 and one at 320 × 568. |
| C2 · Pair identity | Narrow layouts show the paper switch with names and explicit sync state. |
| C3 · Links | Project filter links and direct paper links use known route parameters without the login secret, search query or filesystem root. |
| C4 · Controls | Measured primary project actions have at least 40 CSS pixel targets. The secondary light-theme text uses a darker tone. This test is not an accessibility certification. |

## Measured project view

Positions are CSS pixels from the viewport top in the Chinese test fixture with the default browser settings. The last column identifies the bottom of the first paper's reading button. No horizontal overflow was detected in the tested header, card or action containers.

| Viewport | First card | Read button bottom |
| --- | ---: | ---: |
| 1366 × 768 | 369 | 533 |
| 1024 × 768 | 407 | 571 |
| 844 × 390 | 170 | 313 |
| 768 × 1024 | 467 | 631 |
| 683 × 384 | 170 | 311 |
| 430 × 932 | 246 | 398 |
| 390 × 844 | 246 | 395 |
| 360 × 740 | 246 | 395 |
| 320 × 568 | 246 | 395 |

[Download manifest](download-review.png) · [Mobile project](project-mobile.png) · [Mobile comparison](project-parallel-mobile.png) · [English reader](demo-reader.png)

The main library suite also exercises separate tabs, unauthorized access, page restoration and archive recovery. The English demo checks a second set of layouts. Desktop emulation cannot verify mobile Safari, Android touch input, physical Windows launchers, screen readers or the user's LAN.
