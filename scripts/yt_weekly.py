"""Pick and import recent YouTube news clips by week and topic.

    python scripts/yt_weekly.py --discover
    python scripts/yt_weekly.py --import 6

Pipeline: list each channel's latest videos -> keep 2:30-5:40 clips matching the exam topics
-> fetch upload dates only for the shortlist -> one clip per ISO week -> download + import.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
PY = ROOT / ".venv" / "Scripts" / "python.exe"
OUT = ROOT / "data" / "yt_candidates.json"
API = "http://127.0.0.1:8770"
CLIENT = "youtube:player_client=android"

CHANNELS = [
    ("NBC", "@NBCNews"),
    ("CBC", "@CBCTheNational"),
    ("CNBC", "@CNBCtelevision"),
    ("DW", "@dwnews"),
    ("BBC", "@BBCNews"),
    ("CBS", "@CBSNews"),
]

TOPICS = {
    "huawei": 6, "zte": 5, "nvidia": 6, "china": 5, "chinese": 4,
    "artificial intelligence": 5, "chatgpt": 4, "openai": 4, "deepseek": 5,
    "chip": 4, "semiconductor": 4, "5g": 5, "telecom": 4, "tariff": 4,
    "export control": 5, "sanction": 3, "tiktok": 3, "deflation": 4,
    "economy": 3, "trade": 3, "taiwan": 4, " ai ": 4, "ai ": 3,
}


def score_title(title: str):
    t = " " + title.lower() + " "
    hits, score = [], 0
    for kw, w in TOPICS.items():
        if kw in t:
            score += w
            hits.append(kw.strip())
    return score, hits


def run(args: list[str], timeout: int = 300) -> str:
    res = subprocess.run([str(PY), "-m", "yt_dlp", *args], capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return res.stdout or ""


def list_channel(handle: str, limit: int) -> list[dict]:
    out = run(["--extractor-args", CLIENT, "--flat-playlist", "--no-warnings",
               "-I", f"1:{limit}", "--print",
               "%(title)s\t%(duration)s\t%(url)s", f"https://www.youtube.com/{handle}/videos"])
    rows = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        title, dur, url = parts[0], parts[1], parts[2]
        try:
            d = float(dur)
        except ValueError:
            continue
        if not url.startswith("http"):
            url = "https://www.youtube.com/watch?v=" + url
        rows.append({"title": title.strip(), "duration": d, "url": url})
    return rows


def fetch_date(url: str) -> str:
    out = run(["--extractor-args", CLIENT, "--ignore-no-formats-error", "--skip-download",
               "--no-warnings", "--print", "%(upload_date)s", url], timeout=90)
    d = (out.strip().splitlines() or [""])[0]
    return d if len(d) == 8 and d.isdigit() else ""


def discover(weeks: int, per_channel: int, list_limit: int) -> list[dict]:
    cutoff = dt.date.today() - dt.timedelta(weeks=weeks)
    shortlist = []
    for brand, handle in CHANNELS:
        print(f"listing {brand} {handle} ...", flush=True)
        try:
            rows = list_channel(handle, list_limit)
        except Exception as exc:  # noqa: BLE001
            print(f"  failed: {exc}")
            continue
        picked = []
        for r in rows:
            if not (140 <= r["duration"] <= 340):
                continue
            score, hits = score_title(r["title"])
            if score <= 0:
                continue
            r.update({"brand": brand, "score": score, "topics": hits})
            picked.append(r)
        picked.sort(key=lambda x: -x["score"])
        picked = picked[:per_channel]
        print(f"  {len(picked)} on-topic clips, fetching dates ...", flush=True)
        for r in picked:
            r["upload_date"] = fetch_date(r["url"])
            if r["upload_date"]:
                d = dt.datetime.strptime(r["upload_date"], "%Y%m%d").date()
                r["date"] = d.isoformat()
                iso = d.isocalendar()
                r["week"] = f"{iso[0]}-W{iso[1]:02d}"
                r["in_range"] = d >= cutoff
            else:
                r["date"], r["week"], r["in_range"] = "", "unknown", False
        shortlist.extend([r for r in picked if r["in_range"]])
        print(f"  kept {len([r for r in picked if r['in_range']])} within {weeks} weeks")
    shortlist.sort(key=lambda x: (x["week"], -x["score"]))
    return shortlist


def pick(cands: list[dict], per_week: int = 1) -> list[dict]:
    by_week: dict[str, list[dict]] = {}
    for c in cands:
        by_week.setdefault(c["week"], []).append(c)
    chosen = []
    for week in sorted(by_week):
        seen, picked = set(), []
        for it in sorted(by_week[week], key=lambda x: -x["score"]):
            if it["brand"] in seen:
                continue
            picked.append(it)
            seen.add(it["brand"])
            if len(picked) >= per_week:
                break
        chosen.extend(picked)
    return chosen


def download(url: str) -> Path:
    tmp = ROOT / "data" / f"_yt_{int(time.time())}.m4a"
    errors = []
    for client in ("android", "tv_embedded", "web_safari", "ios"):
        cmd = [str(PY), "-m", "yt_dlp", "--extractor-args", f"youtube:player_client={client}",
               "-f", "bestaudio/best", "--no-warnings", "-q",
               "--force-overwrites", "-o", str(tmp), url]
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=600)
        if tmp.exists() and tmp.stat().st_size > 20000:
            return tmp
        tail = (res.stderr or res.stdout or "").strip().splitlines()
        errors.append(f"{client}: {tail[-1][:100] if tail else 'no output'}")
    raise RuntimeError(" | ".join(errors))


def do_import(count: int, per_week: int = 1) -> int:
    if not OUT.exists():
        print("run --discover first")
        return 1
    cands = json.loads(OUT.read_text(encoding="utf-8"))
    try:
        news_rows = httpx.get(f"{API}/api/bootstrap", timeout=30).json()["news"]
        have = {(n.get("date") or "", round(float(n.get("duration") or 0))) for n in news_rows}
    except Exception:  # noqa: BLE001
        have = set()
    chosen = []
    for c in pick(cands, per_week):
        key = (f"{c.get('date','')}", round(float(c.get("duration") or 0)))
        if key in have:
            print(f"skip existing: {c['brand']} {c['title'][:60]}")
            continue
        chosen.append(c)
        if len(chosen) >= count:
            break
    print(f"importing {len(chosen)} clips")
    for c in chosen:
        title = f"{c['brand']} - {c['title'][:90]}"
        print(f"  [{c['week']}] {title}")
        try:
            path = download(c["url"])
        except Exception as exc:  # noqa: BLE001
            print(f"    download failed: {exc}")
            continue
        t0 = time.time()
        try:
            data = path.read_bytes()
            r = httpx.post(f"{API}/api/news",
                           files={"file": ("clip.m4a", data, "audio/mp4")},
                           data={"title": title, "source": c["brand"], "start": "0",
                                 "length": "300", "date": c.get("date", "")},
                           timeout=1800)
            r.raise_for_status()
            item = r.json()["item"]
            print(f"    -> {item['id']} {item['duration']}s {item['status']} ({time.time()-t0:.0f}s)")
        except Exception as exc:  # noqa: BLE001
            print(f"    import failed: {exc}")
        finally:
            path.unlink(missing_ok=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--discover", action="store_true")
    ap.add_argument("--import", dest="import_n", type=int, default=0)
    ap.add_argument("--weeks", type=int, default=13)
    ap.add_argument("--per-channel", type=int, default=8)
    ap.add_argument("--list-limit", type=int, default=150)
    ap.add_argument("--per-week", type=int, default=1)
    args = ap.parse_args()

    if args.discover:
        cands = discover(args.weeks, args.per_channel, args.list_limit)
        OUT.write_text(json.dumps(cands, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\n{len(cands)} candidates\n")
        for c in cands:
            print(f"  {c['week']}  {c['brand']:<5} {int(c['duration']):>3}s  s={c['score']:<2} "
                  f"{','.join(c['topics'])[:26]:<26} {c['title'][:64]}")
        return 0
    if args.import_n:
        return do_import(args.import_n, args.per_week)
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())

