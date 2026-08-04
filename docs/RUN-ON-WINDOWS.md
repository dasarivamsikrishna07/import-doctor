# Running Import Doctor on Windows (PowerShell)

This is the practical runbook for your Windows laptop. You can either **double-click a file**
(no commands) or run the commands yourself / let **Claude Code** run them in PowerShell.

> **Important:** the `.venv` folder in this project is a **Linux/WSL** environment used during
> development. It does **not** work in Windows PowerShell. On Windows always use **`.venv-win`**
> (created automatically below). Never activate `.venv` on Windows.

---

## Option A — Easiest: one-click (no commands)

1. Open the folder `C:\Users\dasari\Documents\doctool` in File Explorer.
2. Double-click **`Setup-And-Run.bat`**.
   - First run: it finds Python 3.12+, creates `.venv-win`, installs everything, and launches the app.
     (First run downloads PySide6/pandas/pyarrow — a few minutes. Later runs launch instantly.)
3. If it says Python is missing: install **Python 3.12+** from <https://www.python.org/downloads/>
   and **tick "Add python.exe to PATH"** on the first screen, then double-click the file again.

That's all most people need. Options B and C are for running tests or letting Claude drive.

---

## Option B — Let Claude Code drive it in PowerShell

1. Open **PowerShell**.
2. Go to the project:
   ```powershell
   cd C:\Users\dasari\Documents\doctool
   ```
3. Start Claude Code:
   ```powershell
   claude
   ```
   (If `claude` isn't recognized, install Claude Code first, then re-open PowerShell.)
4. Then just tell it what you want, e.g.:
   - *"Set up the Windows environment and run the app."*
   - *"Run all quality gates and show me the results."*
   - *"Build the Windows installer."*

Claude will run the commands from Option C for you and report back.

---

## Option C — Do it yourself in PowerShell

### One-time setup
```powershell
cd C:\Users\dasari\Documents\doctool
py -3.12 -m venv .venv-win
.\.venv-win\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```
> If `Activate.ps1` is blocked, run once (as your user):
> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` and retry.

### Run the app
```powershell
.\.venv-win\Scripts\Activate.ps1
importdoctor
```
(or `python -m importdoctor`)

### Run all quality gates (the same ones used in development)
```powershell
.\.venv-win\Scripts\Activate.ps1
ruff check src tests
ruff format --check src tests
mypy --strict src/importdoctor
lint-imports
pytest -q
pytest -q --cov=importdoctor --cov-report=term-missing
```
All should pass. The suite is ~918 tests and finishes in **under 10 seconds** — if it runs
noticeably longer than that, it is stuck, not slow (see the note below).

> **Qt headless:** you do not set `QT_QPA_PLATFORM` yourself on *either* platform — `tests/ui/conftest.py`
> forces `offscreen` for all UI tests. This is not a Windows-vs-Linux difference.
>
> **If a test run appears to "hang":** it is almost certainly a test that opens a real modal dialog
> (e.g. the static `QMessageBox.question`) without stubbing it — that blocks forever waiting for a
> click no one will make. Re-run with `pytest -q --timeout=120 --timeout-method=thread` (needs
> `pytest-timeout`); the timeout dumps a stack that names the test and the exact dialog call.
> Also avoid piping pytest through `Select-Object`/`Tee-Object`, which buffers all output until the
> process exits and makes a deadlock look identical to a slow run — redirect to a file with `>` instead.

### Build a standalone Windows app (PyInstaller)
```powershell
.\.venv-win\Scripts\Activate.ps1
python -m pip install pyinstaller
```
Then double-click **`Build-Installer.bat`**, or run what it contains. The result lands in `dist\`.
If a previous copy is running and the build fails to overwrite it:
```powershell
taskkill /IM ImportDoctor.exe /F
```

---

## Quick reference

| I want to… | Do this |
|---|---|
| Just use the app | Double-click `Setup-And-Run.bat` |
| Let Claude help | `cd` to the folder, run `claude`, ask it |
| Run tests/gates | Activate `.venv-win`, then the commands in Option C |
| Build a distributable | `Build-Installer.bat` (needs PyInstaller) |

**Golden rule:** on Windows use `.venv-win`; on WSL/Linux use `.venv`. Keep them separate.
