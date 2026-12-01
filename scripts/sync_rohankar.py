#!/usr/bin/env python3
"""
Fetch all software uploads from RohanKar's Internet Archive profile(s)
and build a Hydra Launcher compatible download source JSON (`rohankar.json`)
plus a searchable human-readable `CATALOG.md` (covering games not in Hydra's catalogue).
"""
import concurrent.futures
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

# Primary Internet Archive uploader(s) for @rohankar
# If RohanKar launches a new IA uploader account in the future, adding it here
# automatically merges all new uploads on the next GitHub Actions sync!
UPLOADERS = [
    "rohanjackson071@gmail.com",
]

ARCHIVE_EXTS = (
    ".7z", ".zip", ".rar", ".iso", ".exe", ".msi", ".tar.gz", ".tar.xz", ".tar.zst", ".gz", ".xz", ".bin", ".cue", ".chd", ".rvz"
)
SPLIT_ARCHIVE_RE = re.compile(r"\.(7z|zip|rar)\.\d{3}$|\.part\d+\.rar$|\.z\d{2}$|\.r\d{2}$", re.IGNORECASE)
IGNORE_FILE_RE = re.compile(
    r"(_meta\.xml|_files\.xml|_meta\.sqlite|_reviews\.xml|_archive\.torrent|__ia_thumb\.jpg|"
    r"\.(jpg|jpeg|png|gif|webp|bmp|ico|svg|txt|nfo|md|pdf|xml|sqlite|torrent|json|sfv|md5|sha1|sha256|url|lnk|db|ini))$",
    re.IGNORECASE,
)

# Normalize abbreviated / noisy Archive.org titles so Hydra Launcher's server-side
# matcher achieves the highest possible match rate against the Hydra catalogue.
TITLE_OVERRIDES = {
    "bf-bc2-repack": "Battlefield: Bad Company 2",
    "tcu_20250916": "The Crew",
    "tmnt-repack": "TMNT",
    "nfs-underground-repack": "Need for Speed: Underground",
    "nfs-underground-2-repack": "Need for Speed: Underground 2",
    "nfsmwde.-7z": "Need for Speed: Most Wanted",
    "f-1-2012_202512": "F1 2012",
    "f-1-2013_202512": "F1 2013",
}

ARCHIVE_TRACKERS = [
    "http://bt1.archive.org:6969/announce",
    "http://bt2.archive.org:6969/announce",
]

USER_AGENT = "RohanKar-Hydra-Source-Sync/1.0 (+https://github.com/RaulKong878/rohankar-hydra-source)"

HYDRA_IA_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{1,99}$")
HYDRA_IA_EXT_RE = re.compile(r"\.[A-Za-z0-9]{1,10}$")


def first_str(val, default: str = "") -> str:
    if isinstance(val, list):
        return str(val[0]).strip() if val else default
    if val is None:
        return default
    return str(val).strip()


def first_int(val, default: int = 0) -> int:
    if isinstance(val, list):
        val = val[0] if val else default
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def http_get_json(url: str, timeout: int = 30, retries: int = 3):
    last_err = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except Exception as e:
            last_err = e
    raise last_err


def format_size(size_bytes: int) -> str:
    if not size_bytes or size_bytes <= 0:
        return "Unknown"
    units = ["B", "KB", "MB", "GB", "TB"]
    val = float(size_bytes)
    for unit in units:
        if val < 1024.0 or unit == units[-1]:
            return f"{val:.2f} {unit}" if unit in ("GB", "TB") else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{size_bytes} B"


def normalize_iso_date(date_val) -> str:
    s = first_str(date_val)
    if not s:
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt).replace(tzinfo=timezone.utc)
            return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        except ValueError:
            pass
    if re.match(r"^\d{4}-\d{2}-\d{2}T", s):
        return s if s.endswith("Z") else s + "Z"
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def clean_base_title(identifier: str, raw_title) -> str:
    if identifier in TITLE_OVERRIDES:
        return TITLE_OVERRIDES[identifier]
    t = first_str(raw_title, identifier) or identifier
    # Remove redundant file extensions or "(Repack)" clutter at the end that hurts Hydra matching
    t = re.sub(r"\s*[\(\[]\s*repack\s*[\)\]]\s*$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\.(7z|zip|rar|iso)$", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def norm_key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def is_collection_pack(base_title: str) -> bool:
    return bool(re.search(r"\b(collection|double\s*pack|trilogy|anthology|bundle|pack)\b", base_title, re.IGNORECASE))


def extract_edition_tag(base_title: str, filename: str) -> str:
    stem = Path(filename).name
    stem = re.sub(r"\.(tar\.gz|tar\.xz|tar\.zst|7z|zip|rar|iso|exe)$", "", stem, flags=re.IGNORECASE).strip()
    spaced = stem.replace("_", " ").strip()
    lower = spaced.lower()

    if re.search(r"\b(bonus(\s+(materials?|content))?|soundtrack|ost|extras?|manual|artbook|wallpapers?|crack)\b", lower):
        return "Bonus"

    # If the Archive.org item is a multi-game bundle (e.g. SEGA Dreamcast Collection, Poker Night Double Pack,
    # Blair Witch Trilogy), each archive is an individual standalone game — use its own clean title so Hydra matches it!
    if is_collection_pack(base_title):
        return f"STANDALONE::{spaced}"

    # Distinct sibling game inside a shared item (e.g. Dark Void Zero inside Dark Void)
    if norm_key(spaced) == norm_key(base_title):
        return ""

    tags = []
    for pat, label in [
        (r"\bsteam\s*deck\b", "Steam Deck"),
        (r"\bvanilla\+", "Vanilla+ Edition"),
        (r"\bclean\s*edition\b", "Clean Edition"),
        (r"\bhd\s*version\b", "HD Version"),
        (r"\bdefinitive\s*edition\b", "Definitive Edition"),
        (r"\benhanced\s*edition\b", "Enhanced Edition"),
        (r"\breformed\s*version\b", "Reformed Version"),
        (r"\bug2\.net\s*edition\b", "ug2.net Edition"),
        (r"\bnfsco\b", "NFSCO Version"),
        (r"\bsilent\s*patch\b", "SilentPatch Version"),
        (r"\bgangsta\s*patch\b", "GangstaPatch Version"),
        (r"\b30th\s*anniversary\s*voiceover\b", "30th Anniversary Voiceover"),
        (r"\bog\s*voiceover\b", "OG Voiceover"),
        (r"\brecompiled\b", "Recompiled"),
        (r"\bremastered\b", "Remastered"),
        (r"\bgoty\b", "GOTY"),
        (r"\bmultiplayer\b", "Multiplayer"),
        (r"\b(patch|hotfix|fix)\b", "Patch/Fix"),
    ]:
        if re.search(pat, lower) and not re.search(pat, base_title.lower()):
            tags.append(label)
    if tags:
        return " / ".join(tags)

    # Check version tag like (v1.29.2) or (v1.27b)
    ver = re.search(r"\((v\d[^)]+)\)", spaced, re.IGNORECASE)
    if ver:
        return ver.group(1)

    # Check if spaced starts with base_title + extra qualifier (e.g. "Dark Void Zero")
    if spaced.lower().startswith(base_title.lower() + " "):
        return f"STANDALONE::{spaced}"

    return spaced


def make_archive_url(identifier: str, filepath: str):
    if not HYDRA_IA_ID_RE.match(identifier) or not HYDRA_IA_EXT_RE.search(filepath):
        return None
    encoded_id = urllib.parse.quote(identifier, safe="-._")
    encoded_path = "/".join(urllib.parse.quote(seg, safe="") for seg in filepath.split("/"))
    return f"https://archive.org/download/{encoded_id}/{encoded_path}"


def make_magnet_url(btih: str, title: str) -> str:
    dn = urllib.parse.quote(title)
    trs = "".join(f"&tr={urllib.parse.quote(t, safe='')}" for t in ARCHIVE_TRACKERS)
    return f"magnet:?xt=urn:btih:{btih}&dn={dn}{trs}"


def fetch_uploader_docs(uploader: str):
    docs = []
    page = 1
    rows = 500
    while True:
        q = urllib.parse.quote(f'uploader:"{uploader}" AND mediatype:software')
        url = (
            f"https://archive.org/advancedsearch.php?q={q}"
            f"&fl[]=identifier&fl[]=title&fl[]=date&fl[]=publicdate&fl[]=item_size"
            f"&sort[]=publicdate+desc&rows={rows}&page={page}&output=json"
        )
        res = http_get_json(url)
        batch = res.get("response", {}).get("docs", [])
        docs.extend(batch)
        num_found = int(res.get("response", {}).get("numFound", 0))
        if len(docs) >= num_found or not batch:
            break
        page += 1
    return docs


def process_item(doc):
    identifier = first_str(doc.get("identifier"))
    raw_title = doc.get("title", identifier)
    base_title = clean_base_title(identifier, raw_title)
    upload_date = normalize_iso_date(doc.get("publicdate", ""))
    item_size = first_int(doc.get("item_size"), 0)
    release_year = first_str(doc.get("date"))[:4]

    try:
        meta = http_get_json(f"https://archive.org/metadata/{urllib.parse.quote(identifier)}", timeout=25)
    except Exception as e:
        return {"error": f"{identifier}: {e}", "entries": [], "catalog": None}

    files = meta.get("files", [])
    btih = None
    for f in files:
        if f.get("btih"):
            btih = first_str(f["btih"])
            break

    # Collect original game archive/installer files
    candidates = []
    split_files = []
    for f in files:
        if f.get("source") != "original":
            continue
        name = first_str(f.get("name"))
        if not name or IGNORE_FILE_RE.search(name):
            continue
        size = first_int(f.get("size"), 0)
        if SPLIT_ARCHIVE_RE.search(name):
            split_files.append((name, size))
            continue
        if name.lower().endswith(ARCHIVE_EXTS):
            candidates.append((name, size))

    entries = []
    catalog_links = []

    if split_files and not candidates:
        # Multi-part split archive: Archive.org downloader in Hydra is single-file only,
        # so use the item's BitTorrent magnet URI which fetches all parts automatically!
        if btih:
            total_sz = sum(s for _, s in split_files) or item_size
            mag = make_magnet_url(btih, base_title)
            entries.append({
                "title": base_title,
                "fileSize": format_size(total_sz),
                "uris": [mag],
                "uploadDate": upload_date,
            })
            catalog_links.append(("Torrent (Multi-part)", mag, format_size(total_sz)))
    elif len(candidates) == 1:
        fname, fsize = candidates[0]
        direct_url = make_archive_url(identifier, fname)
        # Prefer direct Archive.org HTTP download only: IA magnets lack DHT peers and stall on metadata in Hydra
        uris = [direct_url] if direct_url else ([make_magnet_url(btih, base_title)] if btih else [])
        sz_str = format_size(fsize or item_size)
        if uris:
            entries.append({
                "title": base_title,
                "fileSize": sz_str,
                "uris": uris,
                "uploadDate": upload_date,
            })
            catalog_links.append((Path(fname).name, uris[0], sz_str))
    elif len(candidates) > 1:
        playable = []
        bonus = []
        for fname, fsize in candidates:
            tag = extract_edition_tag(base_title, fname)
            if tag in ("Bonus", "Patch/Fix"):
                bonus.append((fname, fsize, tag))
            else:
                playable.append((fname, fsize, tag))

        target_list = playable if playable else bonus
        target_list.sort(key=lambda x: x[1], reverse=True)

        if len(target_list) == 1:
            fname, fsize, _ = target_list[0]
            direct_url = make_archive_url(identifier, fname)
            uris = [direct_url] if direct_url else ([make_magnet_url(btih, base_title)] if (btih and not bonus) else [])
            sz_str = format_size(fsize or item_size)
            if uris:
                entries.append({
                    "title": base_title,
                    "fileSize": sz_str,
                    "uris": uris,
                    "uploadDate": upload_date,
                })
                catalog_links.append((Path(fname).name, uris[0], sz_str))
        else:
            for fname, fsize, tag in target_list:
                direct_url = make_archive_url(identifier, fname)
                if not direct_url:
                    continue
                sz_str = format_size(fsize)
                if tag.startswith("STANDALONE::"):
                    label = tag.split("STANDALONE::", 1)[1].strip()
                elif tag and norm_key(tag) != norm_key(base_title):
                    label = f"{base_title} ({tag})"
                else:
                    label = base_title
                entries.append({
                    "title": label,
                    "fileSize": sz_str,
                    "uris": [direct_url],
                    "uploadDate": upload_date,
                })
                catalog_links.append((Path(fname).name, direct_url, sz_str))
    else:
        if btih:
            mag = make_magnet_url(btih, base_title)
            sz_str = format_size(item_size)
            entries.append({
                "title": base_title,
                "fileSize": sz_str,
                "uris": [mag],
                "uploadDate": upload_date,
            })
            catalog_links.append(("Torrent (Folder)", mag, sz_str))

    catalog_row = {
        "identifier": identifier,
        "title": base_title,
        "year": release_year if release_year.isdigit() else "",
        "uploadDate": upload_date[:10],
        "size": format_size(item_size),
        "detailsUrl": f"https://archive.org/details/{identifier}",
        "links": catalog_links,
    }
    return {"error": None, "entries": entries, "catalog": catalog_row}


def main():
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".")
    out_dir.mkdir(parents=True, exist_ok=True)

    all_docs = []
    seen_ids = set()
    for uploader in UPLOADERS:
        docs = fetch_uploader_docs(uploader)
        for d in docs:
            if d["identifier"] not in seen_ids:
                seen_ids.add(d["identifier"])
                all_docs.append(d)

    print(f"Fetched {len(all_docs)} Archive.org software items.", flush=True)

    downloads = []
    catalog = []
    errors = []
    skipped = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for res in pool.map(process_item, all_docs):
            if res["error"]:
                errors.append(res["error"])
            if res["entries"]:
                downloads.extend(res["entries"])
            elif res["catalog"]:
                skipped.append(res["catalog"]["identifier"])
            if res["catalog"]:
                catalog.append(res["catalog"])

    # Sort newest uploads first (as recommended by Hydra Launcher docs)
    downloads.sort(key=lambda x: x["uploadDate"], reverse=True)
    catalog.sort(key=lambda x: x["title"].lower())

    source_json = {
        "name": "RohanKar Archive",
        "downloads": downloads,
    }

    json_path = out_dir / "rohankar.json"
    json_path.write_text(json.dumps(source_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Build searchable CATALOG.md for every game (including games not in Hydra's catalogue!)
    lines = [
        "# RohanKar Internet Archive — Full Game Catalog",
        "",
        f"Auto-synced from [Internet Archive (`@rohankar`)](https://archive.org/details/@rohankar) on **{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}**.",
        "",
        f"- **Total Archive.org Games Indexed:** {len(catalog)}",
        f"- **Total Hydra Download Options:** {len(downloads)}",
        "",
        "> **Note:** Hydra Launcher only displays download options for games that exist in Hydra's built-in catalogue. If a delisted/retro PC game below does not appear in Hydra's search UI, you can download it directly from this table (100% direct Archive.org links) and add its `.exe` as a Custom Game inside Hydra Launcher.",
        "",
        "| Game | Year | Uploaded | Size | Direct Download / Archive Page |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in catalog:
        safe_title = row["title"].replace("|", "\\|")
        dl_parts = [f"[Archive Page]({row['detailsUrl']})"]
        for label, url, sz in row["links"][:3]:
            short_lbl = label if len(label) <= 45 else label[:42] + "..."
            dl_parts.append(f"[{short_lbl} ({sz})]({url})")
        lines.append(f"| {safe_title} | {row['year']} | {row['uploadDate']} | {row['size']} | {' · '.join(dl_parts)} |")

    (out_dir / "CATALOG.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"DONE: {len(downloads)} download options from {len(catalog)} items. Errors={len(errors)}, Skipped={len(skipped)}")
    if errors:
        print("ERRORS:", errors[:10])
    if skipped:
        print("SKIPPED:", skipped[:10])


if __name__ == "__main__":
    main()
