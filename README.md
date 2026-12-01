# RohanKar Archive — Hydra Launcher Download Source (Direct Download / No Torrent)

An auto-updating, 100% free cloud-hosted **Hydra Launcher** download source indexing **RohanKar's (`@rohankar`) Internet Archive** collection of classic, delisted, and abandonware PC games packaged as **"Extract & Play"** builds with modern hardware/compatibility fixes.

## Direct Hydra Source URL

Paste this URL into **Hydra Launcher → Settings → Download Sources → Add source**:

```text
https://raw.githubusercontent.com/RaulKong878/rohankar-hydra-source/main/rohankar.json
```

One-click Hydra Launcher install link:

```text
hydralauncher://install-source?urls=https://raw.githubusercontent.com/RaulKong878/rohankar-hydra-source/main/rohankar.json
```

## Why This Source?
- **100% Direct Archive.org HTTP Downloads (`Downloader.ArchiveOrg` — No Torrent Hang):** Every entry uses Hydra Launcher's native `https://archive.org/download/...` HTTP downloader with resume support (`Accept-Ranges: bytes`) — **no account, no debrid, and no stuck "searching metadata" torrent waits**.
- **Extract & Play Retro Preservation:** Curated by [@RohanKarMooN](https://x.com/RohanKarMooN) (`archive.org/details/@rohankar`), featuring 326+ classic and delisted PC titles pre-patched for modern Windows & Linux/Proton/Steam Deck (e.g., Smooth Patch, Intel Alder Lake fixes, SilentPatch, Vanilla+/HD/Clean editions).
- **100% Cloud & Auto-Updating:** Rebuilt automatically every 12 hours via GitHub Actions directly from the public Internet Archive Search & Metadata APIs — zero files stored locally.
- **Full Searchable Catalog ([CATALOG.md](CATALOG.md)):** Hydra Launcher only displays download options for games present in Hydra's catalogue; any obscure/delisted PC title missing from Hydra's search UI can still be found and downloaded directly via [CATALOG.md](CATALOG.md) and added as a Custom Game in Hydra.

## Disclaimer
This repository hosts **metadata and JSON index pointers only** (zero game files or binaries). All download URIs point directly to publicly accessible items hosted by the [Internet Archive](https://archive.org/details/@rohankar).
