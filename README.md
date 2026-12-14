# DocRecover — Simple Windows Document Recovery GUI

A clean, modern Windows desktop application designed for ordinary users to recover deleted **Word**, **Excel**, **PDF**, and **PowerPoint** documents using only the mouse — no CMD, PowerShell, or technical setup required.

## Quick Launch (No Command Line Needed)

- **Standalone Windows App**: Double-click `DocRecover` shortcut (or `dist\DocRecover\DocRecover.exe`).
- **From Python (Windowless)**: Double-click `app.pyw`.

## 5-Step Guided Workflow

1. **Select Drive**: Visual drive cards displaying drive name, drive letter, total capacity, available space, and detectable drive type (NVMe SSD, SSD, Hard Drive, USB Flash, External, Optical, Network).
2. **Choose File Types**: Simple clickable cards for **Word** (`.docx`, `.doc`), **Excel** (`.xlsx`, `.xls`), **PDF** (`.pdf`), **PowerPoint** (`.pptx`, `.ppt`), and **All Supported Documents** (selected by default).
3. **Start Scan**: Real-time multi-stage scanning with strictly real progress (never fake progress), elapsed time, live file counter, plain-language current stage, and Cancel button.
   - Stage 1: Windows Recycle Bin (`$Recycle.Bin`) metadata & intact payload recovery.
   - Stage 2: Read-only filesystem deleted-record scanning (NTFS `$MFT`, FAT32 with LFN, exFAT) with original path reconstruction and real structural integrity validation.
   - Optional Deep Scan: Raw signature carving for formatted drives or overwritten records.
4. **View Results & Preview**: Clean table with checkboxes, filenames, file types, sizes, color-coded recovery status badges (**Fully Recovered**, **Partially Recovered**, **Invalid**), integrity health bars, original locations, search box, file-type & status filters, **Select All Valid Files**, and built-in **Document Preview** (rendered PDF pages, formatted Word text/tables, tabbed Excel grids, PowerPoint slides).
5. **Recover Selected Files**: Graphical Windows folder picker, quick safe-drive suggestions, clear **Same Physical Drive Warning** (detects partitions sharing the same physical disk via Windows volume extents), collision-free saving, progress tracking, and recovery summary with one-click **Open Recovery Folder**.

## Key UX Features

- **Bilingual English & Arabic** live switching with full **Arabic RTL** layout mirroring.
- **Light & Dark Themes** with instant live switching.
- **Automatic Update System**: Checks GitHub Releases automatically on startup (or manually in Advanced Settings), verifies SHA-256 checksums, downloads with real progress, applies the update silently, and restarts the app automatically.
- **One-Click Windows Permission (UAC)** directly inside the GUI when full drive scanning is needed.
- **Strictly Read-Only** on source drives; never modifies the scanned drive.
- **Optional Advanced Settings** tucked discreetly in the header (never required for normal recovery).

## Publishing a New Update (Maintainers)

1. Bump `APP_VERSION` in `src/docrecover/config.py` (for example, `1.0.1` or `1.1.0`).
2. Commit and push a matching Git tag (e.g. `git tag v1.1.0 && git push origin v1.1.0`).
3. GitHub Actions (`.github/workflows/release.yml`) automatically runs all tests, builds `DocRecover-v1.1.0-win64.zip` + `SHA256SUMS.txt`, and publishes a GitHub Release.
4. Existing users' apps automatically detect the new version, verify SHA-256 integrity, install the update, and relaunch.

## Development & Testing

```powershell
# Run the desktop app from source
python run.py

# Run all unit, filesystem, and GUI acceptance tests
python -m pytest -v

# Rebuild the standalone Windows executable
python build_exe.py
```
