"""Decrypt the device whitelist bundled inside a HeyMelody APK.

The APK ships ``res/raw/heymelody_app_whitelist.json`` encrypted as
    IV(12) || AES-256-GCM(gzip(json)) || tag(16)
with key = SHA-256(DER signing certificate)  (common/util/S.java, model/repository/whitelist/a.java:193)

Usage:
    .venv\\Scripts\\python tools\\extract_whitelist.py <HeyMelody.apk> [out.json]
Default output: data/whitelist.json (next to the melody package).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import struct
import sys
import zipfile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

APK_SIG_BLOCK_MAGIC = b"APK Sig Block 42"
V2_ID, V3_ID, V31_ID = 0x7109871A, 0xF05368C0, 0x1B93AD61
RESOURCE = "res/raw/heymelody_app_whitelist.json"


def _lp(buf: bytes, off: int) -> tuple[bytes, int]:
    (n,) = struct.unpack_from("<I", buf, off)
    return buf[off + 4: off + 4 + n], off + 4 + n


def signing_certificates(apk_path: str) -> list[bytes]:
    data = open(apk_path, "rb").read()
    eocd = data.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise ValueError("not a zip file")
    (cd_offset,) = struct.unpack_from("<I", data, eocd + 16)
    if data[cd_offset - 16: cd_offset] != APK_SIG_BLOCK_MAGIC:
        raise ValueError("APK has no v2/v3 signing block")
    (block_size,) = struct.unpack_from("<Q", data, cd_offset - 24)
    start = cd_offset - (block_size + 8)
    pairs = data[start + 8: cd_offset - 24]
    certs: list[bytes] = []
    off = 0
    while off < len(pairs):
        (ln,) = struct.unpack_from("<Q", pairs, off)
        (pid,) = struct.unpack_from("<I", pairs, off + 8)
        value = pairs[off + 12: off + 8 + ln]
        off += 8 + ln
        if pid not in (V2_ID, V3_ID, V31_ID):
            continue
        signers, _ = _lp(value, 0)
        s_off = 0
        while s_off < len(signers):
            signer, s_off = _lp(signers, s_off)
            signed_data, _ = _lp(signer, 0)
            _digests, p = _lp(signed_data, 0)
            cert_seq, _ = _lp(signed_data, p)
            c_off = 0
            while c_off < len(cert_seq):
                cert, c_off = _lp(cert_seq, c_off)
                if cert not in certs:
                    certs.append(cert)
    return certs


def decrypt(blob: bytes, key: bytes) -> dict:
    plain = AESGCM(key).decrypt(blob[:12], blob[12:], None)
    return json.loads(gzip.decompress(plain).decode("utf-8"))


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    apk = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "..", "data", "whitelist.json")
    with zipfile.ZipFile(apk) as z:
        blob = z.read(RESOURCE)
    for cert in signing_certificates(apk):
        key = hashlib.sha256(cert).digest()
        try:
            content = decrypt(blob, key)
        except Exception:  # noqa: BLE001
            continue
        os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(content, fh, ensure_ascii=False, indent=1)
        items = content.get("whitelist") or content.get("list") or []
        print(f"decrypted OK with cert sha256={key.hex()[:16]}..., wrote {out}")
        print(f"top-level keys: {list(content)[:10]}  entries: {len(items) if isinstance(items, list) else '?'}")
        return
    print("could not decrypt with any signing certificate")
    sys.exit(2)


if __name__ == "__main__":
    main()
