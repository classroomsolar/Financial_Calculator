"""Google Drive pickup of today's newspaper PDFs (read-only service account, AD15).

API details checked against Google's official docs on 7 Dec 2026:
  * files.list   GET https://www.googleapis.com/drive/v3/files with q, fields, pageSize (max 1000),
                 pageToken, supportsAllDrives, includeItemsFromAllDrives; reply {files, nextPageToken,
                 incompleteSearch}. files.list returns trashed files unless q says trashed = false.
  * q syntax     "'<folderId>' in parents and trashed = false and mimeType = 'application/pdf'"
                 (single-quoted strings, \\' escapes a quote; parents checks direct parents only).
  * download     GET https://www.googleapis.com/drive/v3/files/{fileId}?alt=media (blob files such as PDFs).
  * scope        https://www.googleapis.com/auth/drive.readonly is accepted by both calls.
  * token        service-account JWT (RS256) with iss, scope, aud=https://oauth2.googleapis.com/token,
                 iat, exp (<= 1 hour) posted as grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer.
                 RS256 signing is not in the stdlib, so the pinned `google-auth` package signs the JWT.
                 It is imported lazily and only installed in the news_reader workflow; tests inject a
                 fake signer.

The key comes from env GOOGLE_SERVICE_ACCOUNT_JSON. GitHub advises against raw JSON as a secret
value (log redaction can fail on structured data), so the secret holds the key file BASE64-encoded;
raw JSON is accepted as a fallback. The value is never printed, logged or written anywhere.
"""
from __future__ import annotations

import base64
import binascii
import datetime as dt
import json
import re
import time
import urllib.parse
from pathlib import Path

from news import netio as http

SECRET_NAME = "GOOGLE_SERVICE_ACCOUNT_JSON"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
LIST_FIELDS = "nextPageToken, incompleteSearch, files(id, name, mimeType, size, createdTime, modifiedTime, md5Checksum)"


class DriveError(Exception):
    pass


class CredentialsError(DriveError):
    """The secret is present but unusable. The message names the secret, never its contents."""


# ---------------------------------------------------------------- credentials
def load_service_account(value: str | None) -> dict:
    """Parse the secret: base64 of the key file first, raw JSON as fallback."""
    if not value or not value.strip():
        raise CredentialsError(f"{SECRET_NAME} is not set")
    info = None
    compact = "".join(value.split())
    try:
        info = json.loads(base64.b64decode(compact, validate=True).decode("utf-8"))
    except (binascii.Error, ValueError, UnicodeDecodeError):
        info = None
    if info is None:
        try:
            info = json.loads(value)
        except ValueError:
            raise CredentialsError(f"{SECRET_NAME} is neither base64 of a JSON key file nor raw JSON") from None
    if not isinstance(info, dict):
        raise CredentialsError(f"{SECRET_NAME} does not hold a JSON object")
    missing = [k for k in ("client_email", "private_key") if not info.get(k)]
    if missing or info.get("type") != "service_account":
        raise CredentialsError(f"{SECRET_NAME} is not a service-account key file "
                               f"(type service_account with client_email and private_key needed)")
    return info


def _google_signer(info: dict):
    """RS256 signer from the pinned google-auth package (imported only here)."""
    try:
        from google.auth import crypt, jwt  # lazy: only installed in .github/workflows/news_reader.yml
    except ImportError:
        raise DriveError("google-auth is not installed (pip install google-auth==2.63.3)") from None

    signer = crypt.RSASigner.from_service_account_info(info)
    return lambda payload: jwt.encode(signer, payload).decode("ascii")


def get_access_token(info: dict, cfg: dict, *, sign=None, opener=None, sleep=time.sleep, now=None) -> str:
    sign = sign or _google_signer(info)
    t = int(now if now is not None else time.time())
    assertion = sign({"iss": info["client_email"], "scope": cfg["scope"], "aud": cfg["token_url"],
                      "iat": t, "exp": t + 3600})
    body = urllib.parse.urlencode({"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                   "assertion": assertion}).encode()
    try:
        _, _, raw = http.request(cfg["token_url"], data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"},
                                 timeout=cfg.get("timeout_s", 60), retries=cfg.get("retries", 3),
                                 backoff=cfg.get("backoff_s", 2.0), sleep=sleep, opener=opener)
        tok = json.loads(raw.decode("utf-8")).get("access_token")
    except (http.HttpError, ValueError) as e:
        raise DriveError(f"Drive token request failed: {str(e)[:160]}") from None
    if not tok:
        raise DriveError("Drive token reply had no access_token")
    return tok


# ---------------------------------------------------------------- listing
def list_pdfs(folder_id: str, token: str, cfg: dict, *, opener=None, sleep=time.sleep) -> list[dict]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,100}", folder_id or ""):
        raise DriveError("folder_id in engine/config/news_reader.json is not a Drive id")
    q = f"'{folder_id}' in parents and trashed = false and mimeType = 'application/pdf'"
    files, page_token = [], None
    for _ in range(int(cfg.get("max_list_pages", 10))):
        params = {"q": q, "fields": LIST_FIELDS, "pageSize": str(cfg.get("page_size", 100)),
                  "supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}
        if page_token:
            params["pageToken"] = page_token
        url = cfg["files_url"] + "?" + urllib.parse.urlencode(params)
        try:
            _, _, raw = http.request(url, headers={"Authorization": f"Bearer {token}"},
                                     timeout=cfg.get("timeout_s", 60), retries=cfg.get("retries", 3),
                                     backoff=cfg.get("backoff_s", 2.0), sleep=sleep, opener=opener)
            doc = json.loads(raw.decode("utf-8"))
        except (http.HttpError, ValueError) as e:
            raise DriveError(f"Drive list failed: {str(e)[:160]}") from None
        files.extend(doc.get("files") or [])
        page_token = doc.get("nextPageToken")
        if not page_token:
            return files
    raise DriveError("Drive folder listing has more pages than max_list_pages")


# ---------------------------------------------------------------- which paper, which day
_MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
_SEP = r"[-_. ]?"


def _mk(y, m, d):
    try:
        y = int(y)
        y = y + 2000 if y < 100 else y
        out = dt.date(y, int(m), int(d))
        return out if 2020 <= out.year <= 2099 else None
    except ValueError:
        return None


def dates_in_name(name: str) -> set[dt.date]:
    n = name.lower()
    found = set()
    for y, m, d in re.findall(rf"(?<!\d)(20\d\d){_SEP}(\d\d){_SEP}(\d\d)(?!\d)", n):
        found.add(_mk(y, m, d))
    for d, m, y in re.findall(rf"(?<!\d)(\d\d){_SEP}(\d\d){_SEP}(20\d\d)(?!\d)", n):
        found.add(_mk(y, m, d))
    mon = "(" + "|".join(_MONTHS) + ")[a-z]*"
    for d, m, y in re.findall(rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?{_SEP}{mon}[-_., ]*(20\d\d|\d\d)(?!\d)", n):
        found.add(_mk(y, _MONTHS[m], d))
    for m, d, y in re.findall(rf"(?<![a-z]){mon}{_SEP}(\d{{1,2}})(?:st|nd|rd|th)?[-_., ]*(20\d\d)(?!\d)", n):
        found.add(_mk(y, _MONTHS[m], d))
    found.discard(None)
    return found


def _created_ist(f: dict) -> dt.date | None:
    t = f.get("createdTime")
    try:
        return dt.datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(IST).date() if t else None
    except ValueError:
        return None


def identify(files: list[dict], today: dt.date, papers_cfg: dict) -> dict:
    """-> {"papers": {FE: {"status", "files", "note"}...}, "ignored": [{name, reason}]}.

    A file belongs to today when the date in its name is today; a name without a date falls back
    to the upload (createdTime) date in IST. A name matching two papers is AMBIGUOUS. Exact
    duplicates (same md5Checksum) are skipped; of several files for one paper the largest is read."""
    pats = {p: [re.compile(x, re.I) for x in c["patterns"]] for p, c in papers_cfg.items()}
    out = {p: {"status": "MISSING", "files": [], "note": None} for p in papers_cfg}
    ignored, seen_md5 = [], set()
    for f in sorted(files, key=lambda x: (x.get("createdTime") or "", len(x.get("name") or ""), x.get("name") or "")):
        name = f.get("name") or ""
        hits = [p for p, ps in pats.items() if any(r.search(name) for r in ps)]
        if not hits:
            ignored.append({"name": name[:80], "reason": "no paper name pattern matched"})
            continue
        ds = dates_in_name(name)
        if len(ds) > 1:
            ignored.append({"name": name[:80], "reason": "more than one date in the name"})
            continue
        day = next(iter(ds)) if ds else _created_ist(f)
        basis = "name" if ds else "upload time"
        if day != today:
            ignored.append({"name": name[:80], "reason": f"not today ({basis} date {day})"})
            continue
        if len(hits) > 1:
            for p in hits:
                if out[p]["status"] == "MISSING":
                    out[p]["status"] = "AMBIGUOUS"
                    out[p]["note"] = f"a file name matched {'+'.join(hits)}; not read - rename it"
            ignored.append({"name": name[:80], "reason": "matches " + "+".join(hits)})
            continue
        md5 = f.get("md5Checksum")
        if md5 and md5 in seen_md5:
            ignored.append({"name": name[:80], "reason": "duplicate upload (same checksum)"})
            continue
        if md5:
            seen_md5.add(md5)
        p = hits[0]
        out[p]["status"] = "FOUND"
        out[p]["files"].append({**f, "date_basis": basis})
    # One file per paper and day, so a page number always means one page: the largest file is the
    # main edition; any other file for the same paper today is listed as ignored.
    for p, rec in out.items():
        if len(rec["files"]) > 1:
            rec["files"].sort(key=lambda x: (int(x.get("size") or 0), x.get("createdTime") or ""), reverse=True)
            for extra in rec["files"][1:]:
                ignored.append({"name": (extra.get("name") or "")[:80],
                                "reason": f"second file for {p} today; the largest file was read"})
            rec["files"] = rec["files"][:1]
    return {"papers": out, "ignored": ignored}


# ---------------------------------------------------------------- download
def download(file: dict, token: str, dest_dir: Path, cfg: dict, *, opener=None, sleep=time.sleep) -> Path:
    cap = int(cfg.get("max_pdf_bytes", 150 * 1024 * 1024))
    try:
        if int(file.get("size") or 0) > cap:
            raise DriveError(f"{file.get('name', '?')[:60]} is larger than max_pdf_bytes")
    except ValueError:
        pass
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", file.get("id") or ""):
        raise DriveError("Drive file id has an unexpected format")
    url = f"{cfg['files_url']}/{file['id']}?alt=media&supportsAllDrives=true"
    try:
        _, _, raw = http.request(url, headers={"Authorization": f"Bearer {token}"},
                                 timeout=cfg.get("timeout_s", 120), retries=cfg.get("retries", 3),
                                 backoff=cfg.get("backoff_s", 2.0), sleep=sleep, opener=opener)
    except http.HttpError as e:
        raise DriveError(f"download failed: {str(e)[:160]}") from None
    if len(raw) > cap:
        raise DriveError("downloaded file is larger than max_pdf_bytes")
    if not raw.startswith(b"%PDF-"):
        raise DriveError(f"{file.get('name', '?')[:60]} is not a PDF")
    path = Path(dest_dir) / f"{file['id']}.pdf"
    path.write_bytes(raw)
    return path
