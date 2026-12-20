#!/usr/bin/env python3
"""
Genera updates.json (schema 1) para la app Zebra OS Update a partir de las releases del repo.

- Usa la API de GitHub AUTENTICADA (GH_TOKEN o GITHUB_TOKEN): sin el límite de 60/h.
- Excluye borradores, prereleases y la release fija "manifest".
- Calcula el SHA-256 de cada .zip descargándolo en streaming (sin guardarlo). Reutiliza el SHA del
  manifiesto anterior (--previous) si el asset no cambió (mismo asset_id, size y updated_at).
- Valida antes de escribir: HEAD 200 (siguiendo redirecciones) en cada URL, Content-Length == size,
  sin nombres duplicados, SHA-256 de 64 hex y JSON válido. Si algo falla, sale con código 1 y NO
  escribe el archivo (la Action no sube nada).

Solo biblioteca estándar. Uso:
  GH_TOKEN=... python scripts/build_manifest.py --out updates.json [--previous previous.json] [--repo owner/name]
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
MANIFEST_TAG = "manifest"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
CHUNK = 4 * 1024 * 1024
UA = "copa-zebra-os-updates-manifest"


def log(msg):
    print(msg, flush=True)


def api_get(url, token):
    req = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": UA,
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def list_releases(repo, token):
    releases, page = [], 1
    while True:
        batch = api_get(f"{API}/repos/{repo}/releases?per_page=100&page={page}", token)
        if not batch:
            return releases
        releases.extend(batch)
        page += 1


def head(url):
    """HEAD siguiendo redirecciones (github.com -> host de descargas). Devuelve (status, content_length)."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            length = r.headers.get("Content-Length")
            return r.status, int(length) if length is not None else None
    except urllib.error.HTTPError as e:
        return e.code, None


def sha256_of(url):
    """SHA-256 por streaming de la URL pública (sin Authorization: el host de descargas usa URLs firmadas)."""
    h = hashlib.sha256()
    total = 0
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=300) as r:
        while True:
            chunk = r.read(CHUNK)
            if not chunk:
                break
            h.update(chunk)
            total += len(chunk)
    return h.hexdigest(), total


def load_previous(path):
    if not path or not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {p["file"]: p for p in data.get("packages", []) if isinstance(p, dict) and "file" in p}
    except Exception as e:  # manifiesto anterior ilegible: se recalcula todo
        log(f"WARNING: previous manifest not readable ({e}); all SHA-256 will be computed.")
        return {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--previous")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "JoseLuis003/copa-zebra-os-updates"))
    args = ap.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        log("ERROR: GH_TOKEN or GITHUB_TOKEN is required.")
        return 1

    previous = load_previous(args.previous)
    releases = list_releases(args.repo, token)
    log(f"{len(releases)} releases found in {args.repo}.")

    packages, errors, seen = [], [], {}
    for rel in releases:
        tag = rel.get("tag_name")
        if rel.get("draft") or rel.get("prerelease") or tag == MANIFEST_TAG:
            log(f"Skipping release {tag} (draft={rel.get('draft')}, prerelease={rel.get('prerelease')}).")
            continue
        for a in rel.get("assets", []):
            name = a["name"]
            if not name.lower().endswith(".zip"):
                continue
            if name in seen:
                errors.append(f"duplicate file name {name} in releases {seen[name]} and {tag}")
                continue
            seen[name] = tag
            entry = {
                "file": name,
                "url": a["browser_download_url"],
                "size": a["size"],
                "sha256": None,
                "asset_id": a["id"],
                "updated_at": a["updated_at"],
                "release_tag": tag,
            }
            prev = previous.get(name)
            if (prev and prev.get("asset_id") == a["id"] and prev.get("size") == a["size"]
                    and prev.get("updated_at") == a["updated_at"] and SHA_RE.match(str(prev.get("sha256", "")))):
                entry["sha256"] = prev["sha256"]
                log(f"{name}: SHA-256 reused from previous manifest.")
            else:
                log(f"{name}: computing SHA-256 ({a['size']} bytes)...")
                try:
                    digest, read = sha256_of(entry["url"])
                    if read != a["size"]:
                        errors.append(f"{name}: downloaded {read} bytes, expected {a['size']}")
                    entry["sha256"] = digest
                except Exception as e:
                    errors.append(f"{name}: SHA-256 failed: {e}")
            packages.append(entry)

    # Validación de URLs y tamaños.
    for p in packages:
        status, length = head(p["url"])
        if status != 200:
            errors.append(f"{p['file']}: HEAD {p['url']} -> {status}")
        elif length is not None and length != p["size"]:
            errors.append(f"{p['file']}: Content-Length {length} != size {p['size']}")
        if not p["url"].startswith("https://"):
            errors.append(f"{p['file']}: URL is not https")
        if not isinstance(p["size"], int) or p["size"] <= 0:
            errors.append(f"{p['file']}: invalid size {p['size']}")
        if not SHA_RE.match(str(p["sha256"] or "")):
            errors.append(f"{p['file']}: invalid sha256 {p['sha256']}")

    if errors:
        log("ERROR: manifest NOT written:")
        for e in errors:
            log(f"  - {e}")
        return 1

    packages.sort(key=lambda p: p["file"])
    manifest = {
        "schema": 1,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repository": args.repo,
        "packages": packages,
    }
    text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    json.loads(text)  # comprobación final: JSON válido
    with open(args.out, "w", encoding="utf-8") as f:
        f.write(text)
    log(f"OK: {args.out} written with {len(packages)} packages.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
