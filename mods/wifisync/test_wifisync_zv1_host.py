#!/usr/bin/env python3
"""Automated x86-64 TCP test suite for WiFiSync ZV-1 v6 backend (auth + media + mods)."""
from __future__ import annotations

import gzip
import hashlib
import http.client
import json
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out_host"


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def make_minimal_jpeg(tag: bytes = b"ZV1TEST") -> bytes:
    app0 = b"\xff\xe0" + struct.pack(">H", len(tag) + 2) + tag
    return b"\xff\xd8" + app0 + b"\xff\xd9"


def make_synthetic_arw(preview_jpg: bytes) -> bytes:
    jpg_off = 64
    hdr = b"II" + struct.pack("<HI", 42, 8)
    e1 = struct.pack("<HHII", 0x0201, 4, 1, jpg_off)
    e2 = struct.pack("<HHII", 0x0202, 4, 1, len(preview_jpg))
    ifd = struct.pack("<H", 2) + e1 + e2 + struct.pack("<I", 0)
    pad = b"\x00" * (jpg_off - len(hdr) - len(ifd))
    return hdr + ifd + pad + preview_jpg + (b"\x55" * 110000)


def make_fake_smod(name: str = "TestMod", code_len: int = 256) -> bytes:
    code = bytes((i * 37 + 13) & 0xFF for i in range(code_len))
    h = 0x811C9DC5
    for b in code:
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    nb = name.encode("ascii")[:31]
    hdr = struct.pack(
        "<4sII32sIIIIII",
        b"SMOD",
        2,
        0,
        nb + b"\x00" * (32 - len(nb)),
        len(code),
        h,
        4096,
        1,
        1,
        0,
    )
    return hdr + code


def req(port: int, method: str, path: str, body: bytes | None = None, headers: dict | None = None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    hdrs = dict(headers or {})
    if body is not None and "Content-Length" not in hdrs:
        hdrs["Content-Length"] = str(len(body))
    conn.request(method, path, body=body, headers=hdrs)
    resp = conn.getresponse()
    data = resp.read()
    resp_hdrs = {k.lower(): v for k, v in resp.getheaders()}
    conn.close()
    return resp.status, resp_hdrs, data


def req_json(port: int, method: str, path: str, payload: dict, headers: dict | None = None):
    raw = json.dumps(payload).encode("utf-8")
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    return req(port, method, path, body=raw, headers=hdrs)


def build_host() -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    exe = OUT / "wifisync_host"
    cmd = [
        "gcc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
        "-I", str(ROOT),
        "-o", str(exe),
        str(ROOT / "wifisync_core.c"),
        str(ROOT / "wifisync_host.c"),
    ]
    subprocess.run(cmd, check=True)
    return exe


def start_server(exe: Path, card: Path, mods_dir: Path, port: int) -> subprocess.Popen:
    proc = subprocess.Popen(
        [str(exe), "--card", str(card), "--mods-dir", str(mods_dir), "--port", str(port), "--duration", "60"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    for _ in range(50):
        try:
            st, _, _ = req(port, "GET", "/auth/status")
            if st == 200:
                return proc
        except OSError:
            time.sleep(0.1)
    proc.kill()
    raise RuntimeError("server did not become ready")


def stop_server(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def main() -> int:
    exe = build_host()
    results: list[tuple[str, bool, str]] = []

    def check(name: str, cond: bool, detail: str = "") -> None:
        results.append((name, bool(cond), detail))
        print(f"{'PASS' if cond else 'FAIL'} {name}" + (f" ({detail})" if detail and not cond else ""))
        if not cond:
            raise AssertionError(f"{name}: {detail}")

    with tempfile.TemporaryDirectory(prefix="ws-zv1-v6-test-") as td:
        tmp = Path(td)
        card = tmp / "card"
        dcim_folder = card / "DCIM" / "100MSDCF"
        dcim_folder.mkdir(parents=True)
        mods_dir = tmp / "mods"
        mods_dir.mkdir()
        auth_file = mods_dir / "ws_auth.cfg"

        # Populate test media (DCIM photos + Sony XAVC S MP4 + native thumbnail)
        jpg_bytes = make_minimal_jpeg(b"DSC00001_FULL") + (b"\x00" * 4096)
        (dcim_folder / "DSC00001.JPG").write_bytes(jpg_bytes)
        arw_preview = make_minimal_jpeg(b"ARW_PREVIEW_1616")
        arw_bytes = make_synthetic_arw(arw_preview)
        (dcim_folder / "DSC00002.ARW").write_bytes(arw_bytes)

        clip_dir = card / "PRIVATE" / "M4ROOT" / "CLIP"
        thmb_dir = card / "PRIVATE" / "M4ROOT" / "THMBNL"
        clip_dir.mkdir(parents=True)
        thmb_dir.mkdir(parents=True)
        mp4_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + bytes((i * 29 + 7) & 0xFF for i in range(16384))
        (clip_dir / "C0001.MP4").write_bytes(mp4_bytes)
        mp4_thumb = make_minimal_jpeg(b"XAVCS_C0001T01_THUMB")
        (thmb_dir / "C0001T01.JPG").write_bytes(mp4_thumb)
        mp4_no_thumb = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + (b"\x42" * 4096)
        (clip_dir / "C0002.MP4").write_bytes(mp4_no_thumb)

        existing_mod = make_fake_smod("Existing", 128)
        (mods_dir / "Existing_ZV1.mod").write_bytes(existing_mod)
        (mods_dir / "readme.txt").write_text("ignore me")

        # === Phase 1: Unconfigured server, setup, full authenticated E2E, logout, lockout ===
        port = free_port()
        proc = start_server(exe, card, mods_dir, port)
        try:
            # 1. GET / still accessible before setup (gzipped minimalist UI with auth gate)
            st, hdrs, body = req(port, "GET", "/")
            check("get_root_200", st == 200, f"status={st}")
            check("get_root_content_type", "text/html" in hdrs.get("content-type", ""), repr(hdrs))
            check("get_root_gzip", hdrs.get("content-encoding") == "gzip", repr(hdrs))
            html = gzip.decompress(body).decode("utf-8")
            check("get_root_has_auth_ui",
                  "设置访问密码" in html and "锁定 / 退出登录" in html and "/auth/setup" in html and "228px" in html,
                  f"html_len={len(html)}")
            check("get_root_has_i18n_ui",
                  "Set Access Password" in html and "Lock / Sign Out" in html
                  and "ws.lang" in html and "navigator.languages" in html
                  and 'id="blang"' in html and 'id="alang"' in html and 'id="langseg"' in html,
                  f"html_len={len(html)}")

            # 2. Unconfigured /auth/status
            st, hdrs, body = req(port, "GET", "/auth/status")
            check("auth_status_unconfigured",
                  st == 200 and json.loads(body) == {"configured": False, "authenticated": False},
                  f"st={st} body={body!r}")

            # 3. Protected routes return 401 before setup
            for p in ("/catalog", "/status", "/log", "/mods", "/cfile/100MSDCF/DSC00001.JPG", "/cpreview/CLIP/C0001.MP4"):
                st, _, body = req(port, "GET", p)
                check(f"unauth_before_setup_{p}", st == 401 and "setup_required" in body.decode(), f"st={st} body={body!r}")

            # 4. Login before setup -> 409
            st, _, body = req_json(port, "POST", "/auth/login", {"password": "secret"})
            check("login_before_setup_409", st == 409 and "not_configured" in body.decode(), f"st={st} body={body!r}")

            # 5. Setup validation (short password & mismatch confirm)
            st, _, body = req_json(port, "POST", "/auth/setup", {"password": "abc", "confirm": "abc"})
            check("setup_short_400", st == 400 and "weak_password" in body.decode(), f"st={st} body={body!r}")
            st, _, body = req_json(port, "POST", "/auth/setup", {"password": "zv1pass", "confirm": "wrongpw"})
            check("setup_mismatch_400", st == 400 and "password_mismatch" in body.decode(), f"st={st} body={body!r}")
            check("setup_invalid_no_file", not auth_file.exists())

            # 6. Valid POST /auth/setup
            pw1 = "zv1-secret-2027"
            st, hdrs, body = req_json(port, "POST", "/auth/setup", {"password": pw1, "confirm": pw1})
            check("setup_valid_200", st == 200, f"st={st} body={body!r}")
            setup_json = json.loads(body)
            tok1 = setup_json.get("token", "")
            check("setup_returns_128bit_token", setup_json.get("ok") is True and len(tok1) == 32, repr(setup_json))
            sc = hdrs.get("set-cookie", "")
            check("setup_cookie_attrs",
                  f"ws_sid={tok1}" in sc and "HttpOnly" in sc and "SameSite=Strict" in sc and "Path=/" in sc,
                  repr(sc))
            auth_cookie = {"Cookie": f"ws_sid={tok1}"}
            auth_bearer = {"Authorization": f"Bearer {tok1}"}

            # Verify salted SHA-256 file on disk
            raw_rec = auth_file.read_bytes()
            check("auth_file_size_magic", len(raw_rec) == 52 and raw_rec[:4] == b"WSA1", f"len={len(raw_rec)}")
            salt1, hash1 = raw_rec[4:20], raw_rec[20:52]
            check("auth_file_salted_sha256",
                  hashlib.sha256(salt1 + pw1.encode("utf-8")).digest() == hash1,
                  "stored hash mismatch")

            # 7. Duplicate setup -> 409
            st, _, body = req_json(port, "POST", "/auth/setup", {"password": "other", "confirm": "other"})
            check("setup_duplicate_409", st == 409 and "already_configured" in body.decode(), f"st={st} body={body!r}")

            # 8. /auth/status with and without cookie
            st, _, body = req(port, "GET", "/auth/status")
            check("auth_status_anon_after_setup",
                  st == 200 and json.loads(body) == {"configured": True, "authenticated": False},
                  repr(body))
            st, _, body = req(port, "GET", "/auth/status", headers=auth_cookie)
            check("auth_status_authed",
                  st == 200 and json.loads(body) == {"configured": True, "authenticated": True},
                  repr(body))

            # 9. Authenticated /status + /log + Bearer check
            st, _, body = req(port, "GET", "/status", headers=auth_cookie)
            check("get_status_200", st == 200)
            sj = json.loads(body)
            for k in ("camera_id", "fw", "power_state", "ap_chanspec", "uptime_ms"):
                check(f"status_has_{k}", k in sj, repr(sj))
            st, _, _ = req(port, "GET", "/status", headers=auth_bearer)
            check("get_status_bearer_200", st == 200)
            st, _, _ = req(port, "GET", "/log", headers=auth_cookie)
            check("get_log_200", st == 200)

            # 10. Authenticated /catalog (photos + XAVC S videos + pagination)
            st, _, body = req(port, "GET", "/catalog", headers=auth_cookie)
            check("get_catalog_200", st == 200, f"status={st}")
            cj = json.loads(body)
            cat_keys = [f"{e['folder']}/{e['name']}" for e in cj.get("files", [])]
            check("catalog_lists_photos_and_videos",
                  cat_keys == ["100MSDCF/DSC00001.JPG", "100MSDCF/DSC00002.ARW", "CLIP/C0001.MP4", "CLIP/C0002.MP4"],
                  repr(cj))
            st, _, body = req(port, "GET", "/catalog?limit=2", headers=auth_cookie)
            p1 = json.loads(body)
            check("catalog_page1_dcim",
                  st == 200 and p1["done"] is False and p1["next"] == "100MSDCF/DSC00002.ARW" and len(p1["files"]) == 2,
                  repr(p1))
            st, _, body = req(port, "GET", "/catalog?limit=1&after=100MSDCF/DSC00002.ARW", headers=auth_cookie)
            p2 = json.loads(body)
            check("catalog_page2_clip1",
                  st == 200 and p2["done"] is False and p2["next"] == "CLIP/C0001.MP4"
                  and [f"{e['folder']}/{e['name']}" for e in p2["files"]] == ["CLIP/C0001.MP4"],
                  repr(p2))

            # 11. Authenticated /cpreview & /cfile (JPG + ARW + MP4 + Range + cinfo + traversal)
            st, _, body = req(port, "GET", "/cpreview/100MSDCF/DSC00002.ARW", headers=auth_cookie)
            check("cpreview_arw_200", st == 200 and body == arw_preview)
            st, hdrs, body = req(port, "GET", "/cpreview/CLIP/C0001.MP4", headers=auth_cookie)
            check("cpreview_mp4_200", st == 200 and "image/jpeg" in hdrs.get("content-type", "") and body == mp4_thumb)
            st, _, _ = req(port, "GET", "/cpreview/CLIP/C0002.MP4", headers=auth_cookie)
            check("cpreview_mp4_missing_404", st == 404)

            st, _, body = req(port, "GET", "/cfile/100MSDCF/DSC00001.JPG", headers=auth_cookie)
            check("cfile_full_200", st == 200 and body == jpg_bytes)
            st, _, part = req(port, "GET", "/cfile/100MSDCF/DSC00001.JPG",
                              headers={"Cookie": f"ws_sid={tok1}", "Range": "bytes=100-199"})
            check("cfile_range_206", st == 206 and part == jpg_bytes[100:200])

            st, hdrs, body = req(port, "GET", "/cfile/CLIP/C0001.MP4", headers=auth_cookie)
            check("cfile_mp4_full_200", st == 200 and "video/mp4" in hdrs.get("content-type", "") and body == mp4_bytes)
            st, hdrs, part = req(port, "GET", "/cfile/CLIP/C0001.MP4",
                                 headers={"Cookie": f"ws_sid={tok1}", "Range": "bytes=512-1535"})
            check("cfile_mp4_range_206", st == 206 and "video/mp4" in hdrs.get("content-type", "") and part == mp4_bytes[512:1536])

            st, _, body = req(port, "GET", "/cinfo/CLIP/C0001.MP4", headers=auth_cookie)
            ci = json.loads(body)
            check("cinfo_mp4_200", st == 200 and ci.get("ext") == "MP4" and ci.get("size") == len(mp4_bytes) and ci.get("crc32"))

            st, _, _ = req(port, "GET", "/cfile/CLIP/../evil.MP4", headers=auth_cookie)
            check("cfile_mp4_traversal_400", st == 400)

            # 12. Authenticated /mods CRUD
            st, _, body = req(port, "GET", "/mods", headers=auth_cookie)
            check("get_mods_200", st == 200 and json.loads(body)["mods"] == [{"name": "Existing_ZV1.mod", "size": len(existing_mod)}])
            new_mod = make_fake_smod("NewTest", 1024)
            new_sha = hashlib.sha256(new_mod).hexdigest()
            st, _, body = req(port, "POST", f"/mods/upload?name=NewTest_ZV1.mod&sha256={new_sha}",
                              body=new_mod, headers=auth_cookie)
            check("upload_valid_200", st == 200 and json.loads(body).get("ok") is True and (mods_dir / "NewTest_ZV1.mod").read_bytes() == new_mod)
            st, _, body = req(port, "POST", f"/mods/upload?name=BadSha.mod&sha256={'0'*64}",
                              body=new_mod, headers=auth_cookie)
            check("upload_bad_sha_409", st == 409 and not (mods_dir / "BadSha.mod").exists())
            bad_magic = b"NOPE" + b"\x00" * 124
            st, _, body = req(port, "POST", f"/mods/upload?name=BadMagic.mod&sha256={hashlib.sha256(bad_magic).hexdigest()}",
                              body=bad_magic, headers=auth_cookie)
            check("upload_bad_magic_422", st == 422)
            st, _, body = req(port, "POST", f"/mods/upload?name=../evil.mod&sha256={new_sha}",
                              body=new_mod, headers=auth_cookie)
            check("upload_traversal_400", st == 400)
            st, _, body = req(port, "POST", f"/mods/upload?name=Big.mod&sha256={new_sha}",
                              body=b"", headers={"Cookie": f"ws_sid={tok1}", "Content-Length": str(512 * 1024 + 1)})
            check("upload_oversize_413", st == 413)
            st, _, body = req(port, "DELETE", "/mods/NewTest_ZV1.mod", headers=auth_cookie)
            check("delete_mod_200", st == 200 and not (mods_dir / "NewTest_ZV1.mod").exists())
            st, _, body = req(port, "DELETE", "/mods/NewTest_ZV1.mod", headers=auth_cookie)
            check("delete_mod_missing_404", st == 404)

            # 13. POST /auth/logout -> invalidates session -> 401
            st, hdrs, body = req(port, "POST", "/auth/logout", headers=auth_cookie)
            check("logout_200", st == 200 and "Max-Age=0" in hdrs.get("set-cookie", ""), repr(hdrs))
            st, _, _ = req(port, "GET", "/catalog", headers=auth_cookie)
            check("catalog_after_logout_401", st == 401)
            st, _, _ = req(port, "GET", "/mods", headers=auth_bearer)
            check("mods_after_logout_401", st == 401)

            # 14. Brute-force rate limit: 4x 401, 5th -> 429 locked (30s), valid pw during lock -> 429
            for i in range(1, 5):
                st, _, body = req_json(port, "POST", "/auth/login", {"password": f"wrong-{i}"})
                d = json.loads(body)
                check(f"login_fail_{i}_401", st == 401 and d.get("remaining") == 5 - i, f"st={st} body={body!r}")
            st, hdrs, body = req_json(port, "POST", "/auth/login", {"password": "wrong-5"})
            d = json.loads(body)
            check("login_fail_5_locked_429",
                  st == 429 and d.get("error") == "locked" and d.get("retry_after") == 30
                  and hdrs.get("retry-after") == "30",
                  f"st={st} hdrs={hdrs!r} body={body!r}")
            st, _, body = req_json(port, "POST", "/auth/login", {"password": pw1})
            check("login_correct_during_lock_429", st == 429 and json.loads(body).get("error") == "locked",
                  f"st={st} body={body!r}")
        finally:
            stop_server(proc)

        # === Phase 2: Restart persistence + valid login + camera-side SMNU reset (SIGHUP) ===
        port2 = free_port()
        proc2 = start_server(exe, card, mods_dir, port2)
        try:
            st, _, body = req(port2, "GET", "/auth/status")
            check("restart_persists_configured",
                  st == 200 and json.loads(body) == {"configured": True, "authenticated": False},
                  f"st={st} body={body!r}")
            st, _, _ = req(port2, "GET", "/catalog")
            check("restart_gates_catalog_401", st == 401)

            st, hdrs, body = req_json(port2, "POST", "/auth/login", {"password": pw1})
            check("login_valid_200", st == 200, f"st={st} body={body!r}")
            tok2 = json.loads(body)["token"]
            cookie2 = {"Cookie": f"ws_sid={tok2}"}
            st, _, _ = req(port2, "GET", "/catalog", headers=cookie2)
            check("catalog_after_login_200", st == 200)

            # Simulate camera SMNU "Reset Password" (ws_auth_reset) via SIGHUP
            proc2.send_signal(signal.SIGHUP)
            reset_ok = False
            for _ in range(30):
                st, _, body = req(port2, "GET", "/auth/status", headers=cookie2)
                if st == 200 and json.loads(body) == {"configured": False, "authenticated": False}:
                    reset_ok = True
                    break
                time.sleep(0.1)
            check("reset_clears_configured", reset_ok, f"body={body!r}")
            check("reset_deletes_auth_file", not auth_file.exists())
            st, _, body = req(port2, "GET", "/catalog", headers=cookie2)
            check("old_cookie_401_after_reset", st == 401 and "setup_required" in body.decode(), f"st={st} body={body!r}")

            # Re-setup with new password generates fresh random salt
            pw2 = "new-zv1-pass-99"
            st, _, body = req_json(port2, "POST", "/auth/setup", {"password": pw2, "confirm": pw2})
            check("resetup_valid_200", st == 200, f"st={st} body={body!r}")
            salt2 = auth_file.read_bytes()[4:20]
            check("resetup_fresh_salt", salt2 != salt1)
        finally:
            stop_server(proc2)

    print(f"\nALL {len(results)} CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
