# SmartSort — Intelligent File Organizer

SmartSort is a cross-platform desktop application that helps you tidy up messy
folders: it categorises files by type, finds exact duplicates using SHA-256
hashing, watches directories and auto-organises new files, and keeps a
searchable history of everything it does — with undo for every operation.

Built with Python 3.12+, CustomTkinter, SQLite and watchdog. Every statistic
in the app comes from real filesystem scans and its local database — there are
no demo values.

## Features

- **Intelligent organisation** — scan a folder, preview exactly how files will
  be grouped (Images, Documents, Spreadsheets, Presentations, Videos, Audio,
  Archives, Code, Executables, Others), then confirm. Custom extension →
  category mappings are supported in Settings.
- **Duplicate Finder** — files are grouped by size first, then only
  same-size candidates are SHA-256 hashed. Select copies to delete (one copy
  per group is always kept), reveal files in your file manager, or export a
  CSV report. Deletions go to SmartSort's internal trash and can be restored.
- **Directory Monitor** — watch folders with `watchdog`; optionally
  auto-organise new files once they have finished being written. Temporary
  files and SmartSort's own moves never trigger loops.
- **Undo** — every move is recorded with a batch ID. Undo a whole batch from
  the Organize view or Activity History, choosing whether conflicting
  restores are renamed uniquely or skipped. Nothing is overwritten, ever.
- **Activity History** — persistent SQLite history with search, type/status
  filters, date ranges, sorting and pagination.
- **Dashboard & Storage Analytics** — scanned/organised counts, duplicate
  savings, storage by category, files by extension, largest files, and recent
  activity charts — all computed from actual scans.
- **Settings** — default directories, recursive scanning, auto-organise,
  theme (Dark/Light/System), confirmation preferences and custom extension
  mappings, persisted between restarts.

## Screenshots

| Dashboard | Organize preview |
|---|---|
| ![Dashboard](assets/screenshots/dashboard.png) | ![Organizer preview](assets/screenshots/organizer-preview.png) |

| Duplicate Finder | Storage Analytics |
|---|---|
| ![Duplicate Finder](assets/screenshots/duplicates.png) | ![Storage Analytics](assets/screenshots/analytics.png) |

| Directory Monitor | Activity History | Settings |
|---|---|---|
| ![Directory Monitor](assets/screenshots/monitor.png) | ![Activity History](assets/screenshots/history.png) | ![Settings](assets/screenshots/settings.png) |

## How duplicate detection works

Hashing every file in a large folder is slow, so SmartSort uses a two-stage
process:

1. **Group by file size.** Files whose size is unique in the scanned set
   cannot be duplicates and are never read.
2. **Hash only size collisions.** Each remaining file is streamed through
   SHA-256 (1 MB chunks). Files with identical size *and* identical digests
   are byte-for-byte duplicates.

Before and after hashing, each file is re-`stat`ed; a file that changes
mid-scan is skipped and reported instead of being misclassified. Unreadable
files are likewise skipped with a warning rather than aborting the scan.
"Potential savings" for a group is `size × (copies − 1)` — what you reclaim
while keeping one copy.

## Safety guarantees

- Existing files are **never overwritten** — collisions become
  `name (1).ext`, `name (2).ext`, …
- The destination folder is never organised into itself.
- Symbolic links are skipped by default.
- Duplicate deletion requires explicit confirmation, always keeps one copy
  per group, and moves files to an internal trash (`data/trash/`) instead of
  permanently deleting them.
- Every operation is recorded in SQLite; undo only reports success after the
  filesystem move actually succeeds.
- All SQL is parameterised; background threads never touch the GUI directly.

## Technology stack

| Area | Technology |
|---|---|
| Language | Python 3.12+ (type hints, dataclasses, `pathlib`) |
| GUI | CustomTkinter 5.2.2 (+ ttk tables, Matplotlib `TkAgg` charts) |
| Storage | SQLite 3 (WAL, foreign keys, parameterised queries) |
| Monitoring | watchdog |
| Hashing / moves | `hashlib` (SHA-256), `shutil` |
| Concurrency | `threading` + `queue`, cooperative cancellation |
| Tests | pytest + pytest-cov |

## Installation

Prerequisite: Python 3.12 or newer with Tk support.

- **Linux (Debian/Ubuntu):** `sudo apt install python3-tk` if Tkinter is missing.
- **Linux (Arch):** `sudo pacman -S tk` if needed.
- **macOS / Windows:** the standard python.org installer includes Tk.

Create a virtual environment and install dependencies:

```bash
python -m venv .venv
```

Activate it:

```bash
# Linux / macOS
source .venv/bin/activate

# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# Windows (cmd.exe)
.venv\Scripts\activate.bat
```

Install and run:

```bash
pip install -r requirements.txt
python main.py
```

> Tip: you can point SmartSort at a different data directory with the
> `SMARTSORT_DATA_DIR` environment variable (database, trash). Logs go to
> `logs/app.log`; user-visible history lives in the database, not the log.

## Usage

1. **Dashboard** — quick actions jump to each tool; charts update after scans.
2. **Organize Files** — pick a source and destination, optionally tick
   *Include subdirectories*, click **Scan & Preview**, review the per-category
   counts and move list, then **Confirm Organization**. Use **Undo Last Batch**
   to reverse it.
3. **Duplicate Finder** — choose a directory, click **Find Duplicates**, use
   **Select All But One**, then **Export CSV Report** and/or
   **Delete Selected (to Trash)**.
4. **Directory Monitor** — add folders, optionally enable *Auto-organize new
   files*, press **Start Monitoring**, and watch live activity. New files are
   organised only after their size stops changing.
5. **Activity History** — search and filter past operations; select a row and
   choose **Undo Selected Batch** to reverse it.
6. **Storage Analytics** — analyse any directory for category/extension
   breakdowns and largest files.
7. **Settings** — defaults, theme, confirmations and custom mappings
   (JSON, e.g. `{"Documents": ["md"], "Images": ["heic"]}`).

### Example workflow

Drop downloads into `~/Downloads`, open **Organize Files**, scan with
destination `~/Downloads` itself: SmartSort creates `Images/`, `Documents/`,
… inside it and sorts everything in place (files already sorted are left
alone). Then run **Duplicate Finder** on the same folder and clear the copies
it flags — and if you change your mind, **Undo Last Batch** puts everything
back.

## Project structure

```
smartsort/
├── main.py                     # entrypoint only
├── app/
│   ├── config.py               # paths, default categories, settings
│   ├── core/
│   │   ├── scanner.py          # scanning + categorisation
│   │   ├── organizer.py        # preview plans + safe moves
│   │   ├── duplicate_detector.py
│   │   ├── undo_manager.py
│   │   └── file_monitor.py     # watchdog + write-stability
│   ├── database/               # SQLite schema, models, repository
│   ├── services/               # analytics, CSV export, trash, reveal
│   ├── utils/                  # safe moves, validation, logging
│   └── gui/                    # CustomTkinter shell + 7 views + task runner
├── tests/                      # pytest (tmp_path sandboxes only)
├── assets/screenshots/
├── data/                       # local DB + trash (gitignored)
└── logs/                       # app.log (gitignored)
```

Architecture notes: core logic never imports Tk, so it is fully testable
headless. Long-running work runs on worker threads that report through a
thread-safe queue; only the main Tk thread touches widgets. Cancellation is
cooperative (`threading.Event`) and tasks are single-flight per key.

## Testing

```bash
pip install -r requirements-dev.txt
pytest                                  # 53 tests
pytest --cov=app.core --cov=app.database --cov=app.services \
       --cov=app.utils --cov=app.config --cov-report=term
```

Tests cover categorisation (known/unknown/custom extensions), collisions,
recursive/non-recursive scanning, symlinks, self-exclusion, permission and
vanishing-file errors, duplicate grouping (same-content/different-name,
same-name/different-content, empty files, changed-mid-scan), undo policies,
database persistence/filtering/pagination, settings validation, and the
directory monitor (live watchdog observer on temporary directories). Core,
database, service and utility coverage is ~86%. Tests only ever write to
pytest temporary directories.

## Limitations

- Categorisation is extension-based; mislabelled files land in `Others`.
- Monitoring auto-organisation relies on a size-stability heuristic — a file
  written in slow bursts with long pauses may be moved between bursts.
- Duplicate deletion targets the internal trash; emptying it is a manual
  filesystem operation on `data/trash/`.
- GUI tables do not support keyboard column sorting (history sorting is via
  the sort menu).

## Future improvements

- Content-based (magic-byte) categorisation as an option.
- Scheduled scans and email/storage reports.
- Hash-based "already organised" detection to skip re-scans.
- Per-folder rules (e.g. "PDFs older than a year → Archive").
- System trash integration via a platform trash API.

## License

MIT — see [LICENSE](LICENSE).
