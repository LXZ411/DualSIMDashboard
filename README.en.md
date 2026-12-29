# DualSIMDashboard

> A local-first Windows dashboard for monitoring remaining mobile data across multiple SIM cards, with a black-gold UI, usage history trends, and privacy-safe diagnostics.

<p align="center">
  <a href="docs/screenshots/hero.png"><img src="docs/screenshots/hero.png" alt="DualSIMDashboard - multi-SIM mobile data dashboard for Windows (demo data, Chinese UI)" width="100%"></a>
</p>

[中文文档](README.md) · [Releases](https://github.com/LXZ411/DualSIMDashboard/releases) · [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security Policy](SECURITY.md)

## Features

- **Unlimited SIM cards**: custom groups, carrier grouping, drag-and-drop ordering, and quick sorting.
- **Four Chinese carriers**: China Telecom (Guangdong, tested on a real account); China Mobile / Unicom / BroadNet are experimental adapters awaiting real-account calibration.
- **Login once, reuse session**: session state is kept in isolated local browser profiles; later refreshes run silently.
- **Elapsed timer & batch progress**: shows live seconds for single refresh, login, and "Refresh all" (`2/4 · 00:37`) so long queries never look frozen.
- **SQLite history & usage trends**: 7/30/90-day daily average, estimated days remaining, runout date, and SVG trend charts. Export all history to CSV or JSON.
- **Low-data reminder**: while the panel is open, optional browser notification when a card has ≤ 5 GB or ≤ 1 GB general data left (at most once per card per level per day).
- **Privacy-safe diagnostics**: logs and JSON are desensitized; diagnostic bundles exclude screenshots by default and only include them when explicitly checked.
- **Single-card fault isolation**: a failed card keeps its last successful data with a clear "stale data" badge and a retry button; other cards continue refreshing.
- **First-run onboarding**: a three-step guide plus an immediate login prompt after adding the first card.
- **Local only**: listens on `127.0.0.1` only; no cloud sync or third-party upload.

## Requirements

- Windows 10 / 11
- Microsoft Edge installed
- Python 3.10+ (tested on 3.12)
- Only third-party dependency: `playwright==1.66.1`

## Quick Start

```powershell
git clone https://github.com/LXZ411/DualSIMDashboard.git
cd DualSIMDashboard
python -m venv venv
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe server.py
```

Optional desktop shortcut:

```powershell
.\venv\Scripts\python.exe scripts\create_desktop_shortcut.py
```

Or double-click `scripts\start_panel.vbs` to start silently.

## Tests

```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```

## Privacy

- `data/` is git-ignored and contains your config, session snapshots, browser profiles, history database, logs, and diagnostic bundles.
- Diagnostic bundles never include session snapshots or browser profiles; screenshots are excluded by default.
- See [SECURITY.md](SECURITY.md) for details.

## License

[MIT](LICENSE) © 2026 [LXZ411](https://github.com/LXZ411)