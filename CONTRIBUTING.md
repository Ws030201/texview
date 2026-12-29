# Contributing to texview

Thanks for testing texview with your writing workflow. Please keep research material private.

## Report a problem

Start with `python3 -I -B texview.py doctor --json`. Include the version, host OS, browser, viewport, interface language, command mode and a short reproduction using the demo or a temporary manuscript. For stale PDFs, include the relative source and output names and which input was saved last. Follow [the security policy](SECURITY.md) for sensitive reports.

## Develop locally

Use the [code map](docs/architecture.md) to find the module that owns a behavior. The script entry points stay stable for existing integrations. Patch the implementation module where the call occurs when testing an internal function.

Linux and Python 3.11+ are sufficient for the standard-library suite. Node is optional for client checks. For browser coverage, use a local Firefox and geckodriver or Chrome and chromedriver. Some end-to-end cases build temporary examples with TeX.

```sh
python3 -B -m unittest discover tests
python3 -I -B tools/benchmark.py --rounds 15
node tools/check_ui.mjs
python3 -B tools/check_demo.py
python3 -B tools/check_product.py
python3 -B tools/check_library.py
python3 -B tools/check_login.py
python3 -B tools/check_browser.py
python3 -B tools/check_live.py --build
python3 -B tools/check_preview.py
```

Use `--screenshots /path/to/temporary-folder` on the browser checks to inspect layouts. Tests must create temporary projects and use isolated settings and disposable ports. Do not point a test at a real manuscript or a running user service.

## Change checklist

- Keep registration, reading, execution and snapshot permissions separate. No automatic checkout, upload, dependency installation or external browser resources.
- Add a regression that checks the actual selected file or state change. Include narrow-screen and keyboard behavior when relevant.
- Keep labels in English and Chinese. Translate only application-owned literals. Preserve user text verbatim.
- When changing SSH login markup, run `python3 -B tools/library_launcher.py` and verify the universal launcher contains no host or password.
- List new runtime modules and browser files in `scripts/texview_core/installation.py`. List other release inputs by exact path in `tools/public_source.py`. Run the [distribution checks](docs/distribution.md) before sharing artifacts.
- Review the staged diff for personal data. Do not commit manuscripts, credentials, caches, machine-specific paths or unpublished results.

Use small, focused pull requests. Describe the user-visible benefit, the tests you ran and any platforms that remain unverified.
