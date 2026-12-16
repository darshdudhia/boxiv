#!/usr/bin/env python3
"""Download the mirrored olympiad PDFs listed in scripts/papers_manifest.json, then stamp them.

Run from the repo root:
    python scripts/fetch_papers.py              # download everything missing, then stamp it
    python scripts/fetch_papers.py --only vsosh-ru
    python scripts/fetch_papers.py --no-stamp

Existing files are never re-downloaded. A download only counts if it starts with %PDF-.
Each attempt has a hard time limit, so one slow server can no longer freeze the run.
"""
import argparse, json, os, shutil, subprocess, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ATTEMPT_LIMIT = 120   # seconds per attempt, whole download
TRIES = 3

def fetch_curl(url, dest):
    """Fallback: Windows' own curl.exe. It uses the Windows certificate store, which fixes
    servers (like TUBITAK's) whose certificate chain Python's bundled certificates can't verify.
    Certificate checking stays ON."""
    exe = shutil.which("curl.exe") or shutil.which("curl")
    if not exe:
        return "curl not available"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    r = subprocess.run([exe, "-sS", "-L", "--retry", "2", "--max-time", "300", "-A", "Mozilla/5.0 (boxiv paper archiver)", "-o", str(tmp), url],
                       capture_output=True, text=True)
    try:
        ok = tmp.exists() and tmp.read_bytes()[:5] == b"%PDF-"
    except OSError:
        ok = False
    if ok:
        tmp.replace(dest)
        return None
    if tmp.exists():
        tmp.unlink()
    return "curl: " + (r.stderr.strip()[:150] or "not a PDF")

def fetch(url, dest):
    err = "unknown"
    if os.environ.get("BOXIV_FORCE_CURL"):
        return fetch_curl(url, dest)
    for i in range(TRIES):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (boxiv paper archiver)"})
            start = time.time(); chunks = []
            with urllib.request.urlopen(req, timeout=20) as r:
                while True:
                    c = r.read(65536)
                    if not c: break
                    chunks.append(c)
                    if time.time() - start > ATTEMPT_LIMIT:
                        raise TimeoutError(f"slower than {ATTEMPT_LIMIT}s")
            data = b"".join(chunks)
            if data[:5] != b"%PDF-":
                raise ValueError("not a PDF")
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".part")
            tmp.write_bytes(data); tmp.replace(dest)
            return None
        except Exception as e:
            err = f"{type(e).__name__}: {e}"
            if "CERTIFICATE_VERIFY_FAILED" in err:
                break  # retrying won't help; go straight to curl
            time.sleep(2 * (i + 1))
    err2 = fetch_curl(url, dest)
    return None if err2 is None else f"{err} | {err2}"

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="only paths containing this text, e.g. vsosh-ru")
    ap.add_argument("--no-stamp", action="store_true")
    a = ap.parse_args()
    manifest = json.loads(Path("scripts/papers_manifest.json").read_text())
    todo = {p: u for p, u in manifest.items() if (not a.only or a.only in p) and not Path(p).exists()}
    print(f"{len(todo)} files to download ({len(manifest) - len(todo)} already there)", flush=True)
    failed = []
    def work(item):
        p, u = item
        return p, fetch(u, Path(p))
    with ThreadPoolExecutor(4) as ex:
        for n, (p, err) in enumerate(ex.map(work, todo.items()), 1):
            print(f"[{n}/{len(todo)}] {'ok  ' if not err else 'FAIL'} {p}" + (f"  ({err})" if err else ""), flush=True)
            if err: failed.append(p)
    if not a.no_stamp:
        subprocess.run([sys.executable, "scripts/watermark_pdfs.py", "static/boxiv"], check=False)
    if failed:
        print("\nFailed (re-run to retry):"); [print(" ", f) for f in failed]
        sys.exit(1)

if __name__ == "__main__":
    main()
