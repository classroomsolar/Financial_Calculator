"""Step 2B: Drive pickup - secret parsing, paper/day identification, list/download/token calls (offline).

All HTTP goes through synthetic.FakeOpener; replies under fixtures/news are SYNTHETIC (shaped like
Google's documented replies, docs read 7 Dec 2026).
"""
import base64
import datetime as dt
import json
import sys
import urllib.parse
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news import drive  # noqa: E402
from news.synthetic import FakeOpener, make_pdf  # noqa: E402

FX = Path(__file__).resolve().parent / "fixtures" / "news"
CFG = json.loads((Path(__file__).resolve().parents[1] / "config" / "news_reader.json").read_text())
DCFG = CFG["drive"]
TODAY = dt.date(2026, 12, 7)
KEY = {"type": "service_account", "client_email": "reader@example.invalid", "private_key": "SECRET-PRIVATE-KEY-TEXT",
       "project_id": "synthetic"}


def fx(name) -> bytes:
    return (FX / name).read_bytes()


def no_sleep(_):
    pass


# ---------------------------------------------------------------- the secret
def test_secret_base64_form():
    raw = json.dumps(KEY)
    b64 = base64.b64encode(raw.encode()).decode()
    assert drive.load_service_account(b64)["client_email"] == KEY["client_email"]
    wrapped = "\n".join(b64[i:i + 60] for i in range(0, len(b64), 60)) + "\n"     # line-wrapped base64
    assert drive.load_service_account(wrapped)["client_email"] == KEY["client_email"]


def test_secret_raw_json_fallback():
    assert drive.load_service_account(json.dumps(KEY, indent=2))["client_email"] == KEY["client_email"]


@pytest.mark.parametrize("value", ["garbage!!", base64.b64encode(b"not json at all").decode(), "[1, 2]",
                                   json.dumps({"type": "authorized_user", "private_key": "SECRET-PRIVATE-KEY-TEXT"})])
def test_secret_garbage_gives_clear_error_without_contents(value):
    with pytest.raises(drive.CredentialsError) as e:
        drive.load_service_account(value)
    msg = str(e.value)
    assert drive.SECRET_NAME in msg
    assert "SECRET-PRIVATE-KEY-TEXT" not in msg and value[:6] not in msg.replace(drive.SECRET_NAME, "")


def test_secret_not_set():
    for v in (None, "", "   "):
        with pytest.raises(drive.CredentialsError, match="is not set"):
            drive.load_service_account(v)


# ---------------------------------------------------------------- dates in names
@pytest.mark.parametrize("name,expected", [
    ("FE_07122026.pdf", {TODAY}), ("ET 2026-12-07.pdf", {TODAY}), ("Mint 20261207.pdf", {TODAY}),
    ("BS 07.12.2026 Mumbai.pdf", {TODAY}), ("Economic Times 7 Dec 2026.pdf", {TODAY}),
    ("Mint December 7, 2026.pdf", {TODAY}), ("business standard 07-Dec-26.pdf", {TODAY}),
    ("FE.pdf", set()), ("FE 31-02-2026.pdf", set()),
])
def test_dates_in_name(name, expected):
    assert drive.dates_in_name(name) == expected


# ---------------------------------------------------------------- identification
def f(fid, name, created="2026-12-07T01:00:00Z", size="100", md5=None):
    return {"id": fid, "name": name, "createdTime": created, "size": size, "md5Checksum": md5 or fid}


def test_identify_today_missing_ambiguous_duplicates():
    files = [
        f("a1", "FE_07122026.pdf"),                                  # FE by name date
        f("a2", "economic times.pdf", created="2026-12-06T20:00:00Z"),  # 01:30 IST on 7 Dec -> today by upload time
        f("a3", "Mint 06-12-2026.pdf"),                              # yesterday by name -> ignored
        f("a4", "BS ET combined 07122026.pdf"),                      # matches BS and ET -> ambiguous
        f("a5", "FE_07122026 (1).pdf", md5="a1"),                    # duplicate upload of a1
        f("a6", "holiday photos.pdf"),                               # not a paper
    ]
    out = drive.identify(files, TODAY, CFG["papers"])
    p = out["papers"]
    assert p["FE"]["status"] == "FOUND" and [x["id"] for x in p["FE"]["files"]] == ["a1"]
    assert p["ET"]["status"] == "FOUND" and p["ET"]["files"][0]["date_basis"] == "upload time"
    assert p["MINT"]["status"] == "MISSING"
    assert p["BS"]["status"] == "AMBIGUOUS"
    reasons = " | ".join(i["reason"] for i in out["ignored"])
    assert "not today" in reasons and "duplicate upload" in reasons and "no paper name pattern" in reasons


def test_upload_time_late_previous_evening_ist_is_not_today():
    out = drive.identify([f("b1", "fe.pdf", created="2026-12-06T18:00:00Z")], TODAY, CFG["papers"])  # 23:30 IST 6 Dec
    assert out["papers"]["FE"]["status"] == "MISSING"


def test_largest_file_wins_for_one_paper():
    out = drive.identify([f("c1", "Mint supplement 07122026.pdf", size="10"),
                          f("c2", "Mint 07122026.pdf", size="9000")], TODAY, CFG["papers"])
    assert [x["id"] for x in out["papers"]["MINT"]["files"]] == ["c2"]
    assert any("largest file was read" in i["reason"] for i in out["ignored"])


def test_paper_patterns_do_not_fire_inside_words():
    out = drive.identify([f("d1", "february report 07122026.pdf"), f("d2", "betting 07122026.pdf"),
                          f("d3", "jobs list 07122026.pdf")], TODAY, CFG["papers"])
    assert all(v["status"] == "MISSING" for v in out["papers"].values())


# ---------------------------------------------------------------- HTTP calls
def test_list_pdfs_query_pagination_and_auth():
    op = FakeOpener([(200, fx("drive_list_page1_SYNTHETIC.json")), (200, fx("drive_list_page2_SYNTHETIC.json"))])
    files = drive.list_pdfs(DCFG["folder_id"], "TOKEN", DCFG, opener=op, sleep=no_sleep)
    assert [x["id"] for x in files] == ["synFILE1aaaaaaaa", "synFILE2bbbbbbbb"]
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(op.requests[0].full_url).query)
    assert q["q"] == [f"'{DCFG['folder_id']}' in parents and trashed = false and mimeType = 'application/pdf'"]
    assert q["supportsAllDrives"] == ["true"] and "files(id, name" in q["fields"][0]
    assert op.requests[0].get_header("Authorization") == "Bearer TOKEN"
    q2 = urllib.parse.parse_qs(urllib.parse.urlsplit(op.requests[1].full_url).query)
    assert q2["pageToken"] == ["SYNTHETIC-PAGE-2"]


def test_list_pdfs_refuses_bad_folder_id():
    with pytest.raises(drive.DriveError):
        drive.list_pdfs("bad id'", "T", DCFG, opener=FakeOpener([]))


def test_list_pdfs_http_403_is_drive_error():
    op = FakeOpener([(403, b'{"error": {"code": 403, "message": "insufficient permissions"}}')])
    with pytest.raises(drive.DriveError, match="list failed"):
        drive.list_pdfs(DCFG["folder_id"], "T", DCFG, opener=op, sleep=no_sleep)


def test_download_alt_media_and_pdf_check(tmp_path):
    pdf = make_pdf(["SYNTHETIC page"])
    op = FakeOpener([(200, pdf)])
    p = drive.download({"id": "synFILE1aaaaaaaa", "name": "FE.pdf", "size": str(len(pdf))}, "T", tmp_path, DCFG,
                       opener=op, sleep=no_sleep)
    assert p.read_bytes() == pdf
    assert op.requests[0].full_url.endswith("/synFILE1aaaaaaaa?alt=media&supportsAllDrives=true")
    with pytest.raises(drive.DriveError, match="not a PDF"):
        drive.download({"id": "synFILE1aaaaaaaa", "name": "x.pdf"}, "T", tmp_path, DCFG,
                       opener=FakeOpener([(200, b"<html>")]), sleep=no_sleep)
    with pytest.raises(drive.DriveError, match="larger"):
        drive.download({"id": "synFILE1aaaaaaaa", "name": "x.pdf", "size": str(10 ** 12)}, "T", tmp_path, DCFG,
                       opener=FakeOpener([]), sleep=no_sleep)


def test_token_exchange_uses_jwt_bearer_grant():
    seen = {}

    def sign(payload):
        seen.update(payload)
        return "header.payload.signature"
    op = FakeOpener([(200, fx("drive_token_SYNTHETIC.json"))])
    tok = drive.get_access_token(KEY, DCFG, sign=sign, opener=op, sleep=no_sleep, now=1_800_000_000)
    assert tok == "SYNTHETIC-TOKEN"
    assert seen == {"iss": KEY["client_email"], "scope": "https://www.googleapis.com/auth/drive.readonly",
                    "aud": "https://oauth2.googleapis.com/token", "iat": 1_800_000_000, "exp": 1_800_003_600}
    body = urllib.parse.parse_qs(op.requests[0].data.decode())
    assert body["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
    assert body["assertion"] == ["header.payload.signature"]


def test_token_refused_is_drive_error_without_secret():
    op = FakeOpener([(400, b'{"error": "invalid_grant", "error_description": "Invalid JWT Signature."}')])
    with pytest.raises(drive.DriveError) as e:
        drive.get_access_token(KEY, DCFG, sign=lambda p: "x.y.z", opener=op, sleep=no_sleep)
    assert "SECRET-PRIVATE-KEY-TEXT" not in str(e.value)


def test_missing_google_auth_is_a_clear_drive_error(monkeypatch):
    monkeypatch.setitem(sys.modules, "google", None)
    with pytest.raises(drive.DriveError, match="google-auth is not installed"):
        drive._google_signer(KEY)


def test_real_google_auth_signer_makes_a_verifiable_rs256_jwt():
    """Runs only where the pinned google-auth is installed (the news_reader workflow); skipped in plain CI."""
    pytest.importorskip("google.auth")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                          serialization.NoEncryption()).decode()
    sign = drive._google_signer({**KEY, "private_key": pem, "private_key_id": "kid-synthetic"})
    token = sign({"iss": KEY["client_email"], "scope": DCFG["scope"], "aud": DCFG["token_url"], "iat": 1, "exp": 2})
    head, body, sig = token.split(".")
    pad = lambda s: s + "=" * (-len(s) % 4)  # noqa: E731
    assert json.loads(base64.urlsafe_b64decode(pad(head)))["alg"] == "RS256"
    assert json.loads(base64.urlsafe_b64decode(pad(body)))["aud"] == "https://oauth2.googleapis.com/token"
    k.public_key().verify(base64.urlsafe_b64decode(pad(sig)), f"{head}.{body}".encode(), padding.PKCS1v15(),
                          hashes.SHA256())
