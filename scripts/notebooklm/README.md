# notebooklm scripts

Python subproject for automating Google NotebookLM via [`notebooklm-py`](https://pypi.org/project/notebooklm-py/).

## Setup

```bash
cd scripts/notebooklm
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

The `[browser]` extra installs Playwright, which `notebooklm-py` uses for the browser-based login flow. After installing, run `playwright install chromium` once to fetch the browser binary.
