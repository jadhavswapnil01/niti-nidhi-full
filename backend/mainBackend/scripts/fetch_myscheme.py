"""Download the community myScheme PDF dump (Hugging Face: shrijayan/gov_myscheme).

Usage (from backend/mainBackend):
    venv\\Scripts\\python scripts\\fetch_myscheme.py            # download everything missing
    venv\\Scripts\\python scripts\\fetch_myscheme.py --limit 50  # quick test

Files land in seed_data/raw/ (git-ignored). Safe to re-run: existing files are skipped,
so an interrupted download simply resumes.

NOTE: this is a *third-party scrape* of myscheme.gov.in. It can be outdated or wrong, so the
importer marks every record `source='myscheme_community'` and `verified=False`.
"""
import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import requests
from huggingface_hub import HfApi

REPO = "shrijayan/gov_myscheme"
RAW = Path(__file__).resolve().parent.parent / "seed_data" / "raw"


def list_files():
    files = HfApi().list_repo_files(REPO, repo_type="dataset")
    # skip the " copy" duplicates the uploader left behind; "(1)" variants are kept (different schemes)
    return sorted(f for f in files if f.startswith("text_data/") and f.endswith(".pdf") and " copy" not in f)


def download(path):
    dest = RAW / Path(path).name
    if dest.exists() and dest.stat().st_size > 0:
        return path, "skip"
    url = f"https://huggingface.co/datasets/{REPO}/resolve/main/{requests.utils.quote(path)}"
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 200 and r.content:
                dest.write_bytes(r.content)
                return path, "ok"
            err = f"HTTP {r.status_code}"
        except Exception as exc:  # network flake: retry
            err = str(exc)[:80]
        time.sleep(2 * (attempt + 1))
    return path, f"FAILED {err}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    files = list_files()
    if args.limit:
        files = files[: args.limit]
    print(f"{len(files)} files to consider", flush=True)

    done = failed = 0
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(download, f) for f in files]
        for i, fut in enumerate(as_completed(futures), 1):
            path, status = fut.result()
            if status.startswith("FAILED"):
                failed += 1
                print(path, status, flush=True)
            else:
                done += 1
            if i % 100 == 0:
                print(f"{i}/{len(files)} processed ({failed} failed)", flush=True)
    print(f"finished: {done} ok/skipped, {failed} failed", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
