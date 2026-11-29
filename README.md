# Blood Pressure Data Mining

A lightweight, web-based application for academic research on blood pressure
datasets. The application is being developed incrementally in ten phases.
**Only Phase 1 (project initialization) is implemented.**

The initial application provides a Persian home page, a sidebar with home
navigation, a consistent light theme, and a research-use-only notice. The browser
title is **Blood Pressure Data Mining**; the visible heading is its Persian
equivalent. All application-authored interface text is Persian, except the
English product name. Source code and technical documentation use English.

**Research use only. This application is not a medical device and must not be
used for diagnosis, treatment, or clinical decisions.**

## Technology stack

- Python 3.11 or newer
- Streamlit for the web interface
- Pandas and NumPy, installed for future data processing work
- Git for version control

Pandas and NumPy are not yet used by the home page. No machine learning library,
database, or external service is required. The application does not load any
patient records or generate analysis results in this phase.

## Directory structure

```text
blood-pressure-data-mining/
|-- app.py
|-- pages/
|   `-- .gitkeep
|-- src/
|   `-- __init__.py
|-- data/
|   `-- .gitkeep
|-- tests/
|   `-- .gitkeep
|-- .streamlit/
|   `-- config.toml
|-- requirements.txt
|-- .gitignore
`-- README.md
```

`app.py` is the application entry point and home page. `pages/` is reserved for
future Streamlit pages, `src/` for shared Python modules, and `tests/` for future
automated tests. `.gitkeep` files preserve empty directories in Git. The local
`.venv/` environment is created during installation and is not tracked.

## Installation on Windows (PowerShell)

Install Python 3.11+ and Git first. Open PowerShell and enter the project folder:

```powershell
cd E:\PROJECTS\DataMining\blood-pressure-data-mining
python --version
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

If Python is available as `py` instead, use `py -3 -m venv .venv` to create the
environment after confirming `py -3 --version` reports Python 3.11 or newer.

If PowerShell blocks activation, activation is optional. Use the virtual
environment's executables directly, without changing execution policy:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\streamlit.exe run app.py
```

## Installation on Linux / WSL

Install Python 3.11+, its virtual environment support, and Git using your
distribution's package manager. For example, on Ubuntu/Debian, install
`python3-venv` if creating the environment reports that `venv` is unavailable.
Use a Python installation that satisfies the version requirement.

```bash
cd /path/to/blood-pressure-data-mining
# For the Windows workspace in WSL, this is:
# cd /mnt/e/PROJECTS/DataMining/blood-pressure-data-mining
python3 --version
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
streamlit run app.py
```

Windows and Linux/WSL need separate virtual environments; do not reuse a Windows
`.venv` from WSL. Without activation, use `.venv/bin/python -m pip install -r
requirements.txt` and `.venv/bin/streamlit run app.py`.

## Running the application

Always run from the project root so Streamlit reads `.streamlit/config.toml`:

```bash
streamlit run app.py
```

Open the local URL printed in the terminal (normally `http://localhost:8501`).
Press `Ctrl+C` in that terminal to stop the server. Use `deactivate` to leave an
activated virtual environment. For a local headless session:

```bash
streamlit run app.py --server.headless=true --server.address=127.0.0.1
```

The theme uses system fonts with Persian glyph support and does not download
third-party fonts. Application content and sidebar content use scoped CSS for
RTL direction and right alignment. The sidebar uses Streamlit's automatic
initial state so it can start collapsed on narrow screens. Streamlit's built-in browser controls and
system dialogs can still use English or left-to-right layout. RTL CSS relies
on Streamlit DOM attributes and should be rechecked when upgrading Streamlit.

## Future expansion (not implemented)

Later phases may add dataset management, data preprocessing, statistical
analysis, correlation analysis, clustering, association rule mining, machine
learning, and report generation. Add pages to `pages/` and put reusable logic in
`src/` when those phases are explicitly requested. There are no placeholder
module implementations, inactive action buttons, example patients, or invented
statistics in Phase 1.

## Data and credentials

Keep research datasets under `data/`; Git ignores everything in that directory
except `.gitkeep`. Common dataset formats, local reports, environment files, and
Streamlit secrets are also ignored. Review `git status` and staged changes before
committing: ignore rules cannot identify every possible form of sensitive data.
Never commit credentials or personal medical information.

## Verification

After installation, check dependency compatibility and Python syntax:

```bash
python -m pip check
python -m compileall -q app.py src
```

Then launch the application and check the Persian home page, sidebar home link,
research notice, right alignment, and narrow-screen layout. `tests/` is reserved
for future test cases; Phase 1 verification uses smoke checks and a browser.

### Phase 1 verification record

Executed on Windows on November 29, 2026, with Python 3.13.13, Streamlit 1.67.0,
Pandas 3.1.1, and NumPy 2.5.5:

- Installed `requirements.txt` in the project's `.venv/` successfully.
- `python -m pip check`: no broken requirements.
- `python -m compileall -q app.py src`: successful.
- Imported the app, `src`, Streamlit, Pandas, and NumPy successfully.
- Executed a temporary Streamlit `AppTest` smoke check: home page rendering,
  Persian headings, research notice, home link, and rerun passed without app
  exceptions.
- Started the real server using `streamlit run app.py` with headless/local
  address options; `/` and `/_stcore/health` returned HTTP 200, with health `ok`.
- Executed a temporary Playwright check in Microsoft Edge 158.0.4370.45 at
  1440 x 1050 and 390 x 844: page title, Persian content, research notice, working
  home link, RTL direction, and right alignment passed. The mobile sidebar
  started collapsed, no horizontal overflow occurred, and no JavaScript page
  errors were reported. Desktop and mobile screenshots were also inspected.
- Checked Git whitespace and confirmed dataset and credential paths are ignored.

Browser automation was installed in a separate temporary environment; it is not
an application dependency. These checks cover the installed versions on Windows.
Python 3.11 and Linux/WSL execution have not been separately verified.

## References

- [Streamlit configuration](https://docs.streamlit.io/develop/api-reference/configuration/config.toml)
- [Streamlit application testing](https://docs.streamlit.io/develop/api-reference/app-testing)
