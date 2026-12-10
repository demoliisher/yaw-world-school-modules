#!/usr/bin/env python3
"""Shared protocol layer for the two utils entry points: `login.py`, `update.py`.

The crypto (pure-Python AES-128-CBC, the Feistel response KDF, RSA PKCS#1
v1.5 key wrap, tokenSign, the 23 common headers) follows the verified 7.3.92
protocol reference; keep that provenance when editing wire-shape code.
Python 3.10+, stdlib only; the GeeTest slider shells out to geetest_solver.js.
"""

from __future__ import annotations

import base64
import collections
import hashlib
import json
import os
import random
import shutil
import ssl
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from datetime import date
from pathlib import Path

UTILS_DIR = Path(__file__).resolve().parent
REPO_ROOT = UTILS_DIR.parent
DEFAULT_OUT = REPO_ROOT / "collected"
CRED_DIR = UTILS_DIR / ".credentials"
SOLVER_JS = UTILS_DIR / "assets" / "geetest_solver.js"

HOST_RUN = "https://run.gxapp.iydsj.com"
URL_CHECK_GEE_USE = f"{HOST_RUN}/api/v65/security/checkGeeUse"
URL_GEE_VALIDATE = f"{HOST_RUN}/api/v70270/security/geevalidate"
URL_LOGIN = f"{HOST_RUN}/api/v70100/login"
URL_RUN_POLICY = f"{HOST_RUN}/api/v70103/runModePolicy"
URL_GEO_FENCE = f"{HOST_RUN}/api/v1/getGeoFenceForRun"
URL_USER_INFO = f"{HOST_RUN}/api/v70400/user/info"

# GeeTest v4 captcha id of the login slider.
LOGIN_CAPTCHA_ID = "3b02ad39bd099fd3a8336d9347a189ab"

# tokenSign salt (`getSecretKey(5)`), appended to "k=v&..." with no separator.
TOKEN_SIGN_SALT = "2slhe02lsfiwowlcixisla_sls-_slaor"

# The 23 common headers in the order the 7.3.92 client sent them, with the
# placeholders it used before sign-in: IMEI/androidId/blMac/wifiMac/CustomDeviceId
# are literal empty strings and must still be sent.
BASE_HEADERS = collections.OrderedDict([
    ("Accept", "application/json"),
    ("Content-Type", "application/json"),
    ("appVersion", "7.3.92"),
    ("physicPixel", "1080x2400"),
    ("logicPixel", "393x873"),
    ("isRoot", "0"),
    ("osType", "0"),
    ("uid", "-1"),
    ("IMEI", ""),
    ("blMac", ""),
    ("token", ""),
    ("tokenSign", ""),
    ("cpuModel", "arm64-v8a"),
    ("deviceName", "Android Device"),
    ("appInstallTime", "0"),
    ("androidId", ""),
    ("DeviceId", "00000000000000000000000000000000"),
    ("appUpdateTime", "0"),
    ("wifiMac", ""),
    ("CustomDeviceId", ""),
    ("osVersion", "13"),
    ("User-Agent", "okhttp/4.12.0"),
])

ERROR_CODES = {
    10000: "success",
    10003: "login: uuid has no validation state (geevalidate missing or different uuid)",
    11307: "login: malformed parameters (uuid missing/empty or wrong type)",
    18001: "wrong password",
    18002: "account does not exist",
    18003: "account is a student id; use the phone number",
    18010: "account banned",
    18011: "account abnormal",
    10504: "login failed; the server asked for a special notice",
    10121: "account already signed in elsewhere (single-device guard, ~1 h cooldown)",
    11016: "outside the school's valid run window (server-side check on this "
           "endpoint); run again during validTime, e.g. daytime",
}


class ProtocolError(RuntimeError):
    """A business-level failure (non-10000 envelope or undecryptable answer)."""


# ---------------------------------------------------------------------------
# Pure-Python AES-128, the Feistel response KDF and the RSA wrap, as verified
# against the live gateway in the 7.3.92 protocol reference. Stdlib only.
# ---------------------------------------------------------------------------

S_BOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]
INV_S_BOX = [0] * 256
for _i, _v in enumerate(S_BOX):
    INV_S_BOX[_v] = _i

RCON = [0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1) & 0xFF


def _mul_gf(a, b):
    res = 0
    for _ in range(8):
        if b & 1:
            res ^= a
        a = _xtime(a)
        b >>= 1
    return res


def _key_expansion_128(key: bytes):
    w = [int.from_bytes(key[i:i + 4], "big") for i in range(0, 16, 4)]
    for i in range(4, 44):
        temp = w[i - 1]
        if i % 4 == 0:
            temp = ((temp << 8) | (temp >> 24)) & 0xFFFFFFFF
            b0 = S_BOX[(temp >> 24) & 0xFF]
            b1 = S_BOX[(temp >> 16) & 0xFF]
            b2 = S_BOX[(temp >> 8) & 0xFF]
            b3 = S_BOX[temp & 0xFF]
            temp = ((b0 ^ RCON[i // 4]) << 24) | (b1 << 16) | (b2 << 8) | b3
        w.append(w[i - 4] ^ temp)
    return w


def _aes128_encrypt_block(block: bytes, round_keys):
    state = list(block)
    for i in range(16):
        rk_byte = (round_keys[i // 4] >> (24 - 8 * (i % 4))) & 0xFF
        state[i] ^= rk_byte
    for r in range(1, 10):
        state = [S_BOX[b] for b in state]
        state = [
            state[0], state[5], state[10], state[15],
            state[4], state[9], state[14], state[3],
            state[8], state[13], state[2], state[7],
            state[12], state[1], state[6], state[11],
        ]
        for c in range(4):
            idx = c * 4
            s0, s1, s2, s3 = state[idx:idx + 4]
            state[idx] = _xtime(s0) ^ (s1 ^ _xtime(s1)) ^ s2 ^ s3
            state[idx + 1] = s0 ^ _xtime(s1) ^ (s2 ^ _xtime(s2)) ^ s3
            state[idx + 2] = s0 ^ s1 ^ _xtime(s2) ^ (s3 ^ _xtime(s3))
            state[idx + 3] = (s0 ^ _xtime(s0)) ^ s1 ^ s2 ^ _xtime(s3)
        rk_start = r * 4
        for i in range(16):
            rk_byte = (round_keys[rk_start + (i // 4)] >> (24 - 8 * (i % 4))) & 0xFF
            state[i] ^= rk_byte
    state = [S_BOX[b] for b in state]
    state = [
        state[0], state[5], state[10], state[15],
        state[4], state[9], state[14], state[3],
        state[8], state[13], state[2], state[7],
        state[12], state[1], state[6], state[11],
    ]
    rk_start = 10 * 4
    for i in range(16):
        rk_byte = (round_keys[rk_start + (i // 4)] >> (24 - 8 * (i % 4))) & 0xFF
        state[i] ^= rk_byte
    return bytes(state)


def _aes128_decrypt_block(block: bytes, round_keys):
    state = list(block)
    rk_start = 10 * 4
    for i in range(16):
        rk_byte = (round_keys[rk_start + (i // 4)] >> (24 - 8 * (i % 4))) & 0xFF
        state[i] ^= rk_byte
    for r in range(9, 0, -1):
        state = [
            state[0], state[13], state[10], state[7],
            state[4], state[1], state[14], state[11],
            state[8], state[5], state[2], state[15],
            state[12], state[9], state[6], state[3],
        ]
        state = [INV_S_BOX[b] for b in state]
        rk_start = r * 4
        for i in range(16):
            rk_byte = (round_keys[rk_start + (i // 4)] >> (24 - 8 * (i % 4))) & 0xFF
            state[i] ^= rk_byte
        for c in range(4):
            idx = c * 4
            s0, s1, s2, s3 = state[idx:idx + 4]
            state[idx] = _mul_gf(s0, 0x0e) ^ _mul_gf(s1, 0x0b) ^ _mul_gf(s2, 0x0d) ^ _mul_gf(s3, 0x09)
            state[idx + 1] = _mul_gf(s0, 0x09) ^ _mul_gf(s1, 0x0e) ^ _mul_gf(s2, 0x0b) ^ _mul_gf(s3, 0x0d)
            state[idx + 2] = _mul_gf(s0, 0x0d) ^ _mul_gf(s1, 0x09) ^ _mul_gf(s2, 0x0e) ^ _mul_gf(s3, 0x0b)
            state[idx + 3] = _mul_gf(s0, 0x0b) ^ _mul_gf(s1, 0x0d) ^ _mul_gf(s2, 0x09) ^ _mul_gf(s3, 0x0e)
    state = [
        state[0], state[13], state[10], state[7],
        state[4], state[1], state[14], state[11],
        state[8], state[5], state[2], state[15],
        state[12], state[9], state[6], state[3],
    ]
    state = [INV_S_BOX[b] for b in state]
    for i in range(16):
        rk_byte = (round_keys[i // 4] >> (24 - 8 * (i % 4))) & 0xFF
        state[i] ^= rk_byte
    return bytes(state)


def aes128_cbc_encrypt(data: bytes, key: bytes, iv: bytes = bytes(16)) -> bytes:
    pad_len = 16 - (len(data) % 16)
    padded = data + bytes([pad_len]) * pad_len
    round_keys = _key_expansion_128(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(padded), 16):
        block = bytes(b ^ p for b, p in zip(padded[i:i + 16], prev))
        enc = _aes128_encrypt_block(block, round_keys)
        out.extend(enc)
        prev = enc
    return bytes(out)


def aes128_cbc_decrypt(data: bytes, key: bytes, iv: bytes = bytes(16)) -> bytes:
    round_keys = _key_expansion_128(key)
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        dec = _aes128_decrypt_block(block, round_keys)
        plain = bytes(b ^ p for b, p in zip(dec, prev))
        out.extend(plain)
        prev = block
    pad_len = out[-1]
    if 1 <= pad_len <= 16:
        return bytes(out[:-pad_len])
    return bytes(out)


def rsa_pkcs1_v15_encrypt(msg: bytes, n: int, e: int, k_len: int = 128) -> bytes:
    ps_len = k_len - len(msg) - 3
    ps = bytearray()
    while len(ps) < ps_len:
        b = os.urandom(1)[0]
        if b != 0:
            ps.append(b)
    em = b"\x00\x02" + bytes(ps) + b"\x00" + msg
    m_int = int.from_bytes(em, "big")
    c_int = pow(m_int, e, n)
    return c_int.to_bytes(k_len, "big")


def _byte_hash(data: bytes) -> int:
    h = 0
    for b in data:
        h = ((b | ((h << 8) & 0xFFFFFFFF)) ^ ((h >> 24) & 0xFF)) & 0xFFFFFFFF
    return h


def _feistel_transform(s0, s1, s2, s3):
    M = 0xFFFFFFFF
    t = (s2 ^ s0) & M
    mix = (((t >> 24) | (t << 8)) & M) ^ (((t >> 8) | (t << 24)) & M) ^ t
    mix &= M
    new_s1 = (mix ^ s1) & M
    new_s3 = (mix ^ s3) & M
    t2 = (new_s3 ^ new_s1) & M
    mix2 = (((t2 >> 24) | (t2 << 8)) & M) ^ (((t2 >> 8) | (t2 << 24)) & M) ^ t2
    mix2 &= M
    new_s0 = (mix2 ^ s0) & M
    new_s2 = (mix2 ^ s2) & M
    return new_s0, new_s1, new_s2, new_s3


def _final_mix(s0, s1, s2, s3) -> bytes:
    M = 0xFFFFFFFF
    a = (~(s2 | s3) & M) ^ s1
    b = ((s2 ^ s3) ^ a) & M
    c = ((a & s2) ^ s0) & M
    b = (b ^ c) & M
    a = (~(b | c) & M) ^ a
    d = ((a & b) ^ s3) & M
    return struct.pack("<IIII", d, a, b, c)


def response_kdf(kd1, kd2, kd3, kd4) -> bytes:
    """Derive the 16-byte response key from a wrapper's four keyData members."""
    if isinstance(kd1, str):
        kd1 = kd1.encode("utf-8")
    if isinstance(kd2, str):
        kd2 = kd2.encode("utf-8")
    if isinstance(kd3, str):
        kd3 = kd3.encode("utf-8")
    if isinstance(kd4, str):
        kd4 = kd4.encode("utf-8")
    h1, h2, h3, h4 = _byte_hash(kd1), _byte_hash(kd2), _byte_hash(kd3), _byte_hash(kd4)
    s0, s1, s2, s3 = _feistel_transform(h1, h2, h3, h4)
    return _final_mix(s0, s1, s2, s3)


# Server-side RSA public key (PKCS#1 DER, SPKI base64) that wraps the request AES key.
REQ_RSA_PKCS1_B64 = (
    "MIGJAoGBALmmqVPOwY1mTVHGEfg7jHck1MNXsVtUfrqY99bm/W2cjLi3LvG/wMYw"
    "bhmf9O+y3CUlZ5g4AMd2Ly4XbWUloG/O8+1USGJ8ddmrzbl8j2EZi0OhpVCYI381"
    "+zZ0qa3z1cOuG2XdJnE7pO6Y4JNC37miqMXYmjejVi2QDIbONomfAgMBAAE="
)


def compute_token_sign(time_stamp_ms: str, token: str, uid: str,
                       salt: str = TOKEN_SIGN_SALT) -> str:
    plain = f"timeStamp={time_stamp_ms}&token={token}&uid={uid}" + salt
    return hashlib.md5(plain.encode("utf-8")).hexdigest().lower()


class NetSecClient:
    """NetSecKit 4.2.4 envelope: AES-128-CBC body + RSA-wrapped key + MD5."""

    def __init__(self):
        der = base64.b64decode(REQ_RSA_PKCS1_B64)
        modulus_offset = 7
        n_bytes = der[modulus_offset:modulus_offset + 128]
        self.n = int.from_bytes(n_bytes, "big")
        e_bytes = der[modulus_offset + 128 + 2:]
        self.e = int.from_bytes(e_bytes, "big")

    def encrypt_request(self, data_obj):
        """Seal a plaintext into the {d,h,k,p,t} envelope.

        Returns (wire_dict, response_aes_key) — the key to open the {r,s,v}
        answer with, derived from the keyData members sent in the wrapper.
        """
        raw_uuid = str(uuid.uuid4()).replace("-", "")
        candidate = raw_uuid + "ABCDEFGHIJKLMN12"
        kd1 = candidate[0:10]
        kd2 = candidate[10:20]
        kd3 = candidate[20:30]
        kd4 = candidate[30:40]
        resp_aes_key = response_kdf(kd1, kd2, kd3, kd4)

        if isinstance(data_obj, str):
            b64_data = base64.b64encode(data_obj.encode("utf-8")).decode("ascii")
        else:
            b64_data = base64.b64encode(
                json.dumps(data_obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            ).decode("ascii")

        timestamp_sec = int(time.time())
        # Wrapper member order is fixed: alphabetical keys, platform 2, seconds clock.
        inner_dict = collections.OrderedDict([
            ("data", b64_data),
            ("keyDataFour", kd4),
            ("keyDataOne", kd1),
            ("keyDataThree", kd3),
            ("keyDataTwo", kd2),
            ("platform", 2),
            ("timeStamp", timestamp_sec),
        ])
        inner_json = json.dumps(inner_dict, separators=(",", ":"), ensure_ascii=False) + "\n"
        inner_bytes = inner_json.encode("utf-8")
        h = hashlib.md5(inner_bytes).hexdigest().lower()

        req_aes_key = "".join(
            random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(16)
        ).encode("ascii")
        ciphertext = aes128_cbc_encrypt(inner_bytes, req_aes_key)
        d = base64.b64encode(ciphertext).decode("ascii")
        enc_k = rsa_pkcs1_v15_encrypt(req_aes_key, self.n, self.e)
        k = base64.b64encode(enc_k).decode("ascii")

        wire_req = {"d": d, "h": h, "k": k, "p": "101", "t": "0"}
        return wire_req, resp_aes_key


def decrypt_biz_response(resp_obj, resp_aes_key):
    """Open an {r,s,v} answer with the request-derived key; plain JSON passes through."""
    if isinstance(resp_obj, dict) and "r" in resp_obj:
        r_bytes = base64.b64decode(resp_obj["r"])
        decrypted = aes128_cbc_decrypt(r_bytes, resp_aes_key)
        inner_obj = json.loads(decrypted.decode("utf-8", errors="replace"))
        if "data" in inner_obj:
            biz_bytes = base64.b64decode(inner_obj["data"])
            try:
                return json.loads(biz_bytes.decode("utf-8", errors="replace"))
            except Exception:
                return biz_bytes.decode("utf-8", errors="replace")
        return inner_obj
    return resp_obj


def mask_account(account: str) -> str:
    if len(account) <= 5:
        return account[:1] + "***"
    return account[:3] + "***" + account[-2:]


# ---------------------------------------------------------------------------
# Gateway client
# ---------------------------------------------------------------------------

class GatewayClient:
    """One signed-and-sealed request pipeline over urllib."""

    def __init__(self):
        self.crypto = NetSecClient()
        self.ssl_ctx = ssl.create_default_context()
        self.opener = urllib.request.build_opener()
        # Signed-in state, filled by login().
        self.uid: str = ""
        self.token: str = ""
        self.unid: int | None = None
        self.sex: int | None = None
        self.campus_name: str = ""
        # Per-installation device fingerprint; a random 32-hex DeviceId is what
        # the verified reference used and the gateway accepted.
        self.device_id = uuid.uuid4().hex

    def _build_headers(self, extra: dict | None = None) -> tuple[dict, bytes]:
        now_ms = str(int(time.time() * 1000))
        nonce = str(uuid.uuid4())

        headers = collections.OrderedDict(BASE_HEADERS)
        headers["DeviceId"] = self.device_id
        headers["timeStamp"] = now_ms
        headers["nonce"] = nonce
        if self.token and self.uid:
            headers["uid"] = self.uid
            headers["token"] = self.token
            headers["tokenSign"] = compute_token_sign(now_ms, self.token, self.uid)
        if extra:
            headers.update(extra)

        # headerSign covers every header added so far (Authorization included);
        # it is appended afterwards and therefore not part of its own pre-image.
        plain = json.dumps(headers, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        h_wire, h_resp_key = self.crypto.encrypt_request(plain.decode("utf-8"))
        headers["headerSign"] = json.dumps(h_wire, separators=(",", ":"))
        return headers, h_resp_key

    def post(self, url: str, body: dict | None = None,
             extra_headers: dict | None = None):
        return self._request("POST", url, body, extra_headers)

    def get(self, url: str, extra_headers: dict | None = None):
        return self._request("GET", url, None, extra_headers)

    def _request(self, method: str, url: str, body: dict | None,
                 extra_headers: dict | None):
        headers, h_resp_key = self._build_headers(extra_headers)

        req_data = None
        if method != "GET" and body is not None:
            b_wire, _ = self.crypto.encrypt_request(body)
            req_data = json.dumps(b_wire, separators=(",", ":")).encode("utf-8")

        req = urllib.request.Request(url, data=req_data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
        except urllib.error.URLError as e:
            raise ProtocolError(f"network error reaching {url}: {e}") from e
        try:
            resp_obj = json.loads(raw)
        except json.JSONDecodeError:
            # A 200 with an empty/plain body means the gateway refused the
            # envelope itself; fail here rather than guess.
            raise ProtocolError(f"{url}: undecryptable response: {raw[:120]!r}")
        return decrypt_biz_response(resp_obj, h_resp_key)

    def expect_ok(self, url: str, body: dict | None = None,
                  extra_headers: dict | None = None) -> dict:
        res = self.post(url, body, extra_headers)
        if not isinstance(res, dict):
            raise ProtocolError(f"{url}: unexpected response shape: {str(res)[:120]}")
        if res.get("error") != 10000:
            code = res.get("error", -1)
            hint = ERROR_CODES.get(code, "")
            raise ProtocolError(f"{url}: error {code} ({res.get('message', '')}) {hint}".rstrip())
        return res

    # -- sign-in -----------------------------------------------------------

    def login(self, account: str, password: str) -> dict:
        """checkGeeUse -> [GeeTest v4 -> geevalidate] -> login; returns the data object."""
        session_uuid = str(uuid.uuid4())

        print("[1/3] checkGeeUse ...")
        chk = self.expect_ok(URL_CHECK_GEE_USE, {
            "username": account, "uuid": session_uuid, "unid": "", "type": 2,
        })
        # The boolean is inverted: data=true means NO slider is required.
        need_captcha = chk.get("data") is not True

        if need_captcha:
            print("[2/3] GeeTest v4 slider required, solving ...")
            last_err: ProtocolError | None = None
            for attempt in range(1, 4):
                gt = solve_geetest()
                print(f"    slider solved (lot_number {gt['lot_number'][:12]}...), geevalidate ...")
                # expect_ok enforces error==10000; the validation state is bound
                # to session_uuid server-side (its data may be empty).
                try:
                    self.expect_ok(URL_GEE_VALIDATE, {
                        "lotNumber": gt["lot_number"],
                        "captchaOutput": gt["captcha_output"],
                        "passToken": gt["pass_token"],
                        "genTime": gt["gen_time"],
                        "isOffline": False,
                        "osType": 0,
                        "businessType": 0,
                        "uuid": session_uuid,
                        "username": account,
                    })
                    last_err = None
                    break
                except ProtocolError as e:
                    last_err = e
                    print(f"    attempt {attempt}/3: geevalidate rejected ({e}); retrying ...")
                    time.sleep(1.0)
            if last_err:
                raise last_err
        else:
            print("[2/3] no slider required for this session (whitelisted)")

        print("[3/3] login ...")
        auth = base64.b64encode(f"{account}:{password}".encode("utf-8")).decode("ascii")
        res = self.expect_ok(URL_LOGIN, {
            "loginType": 1,
            "device_model": BASE_HEADERS["deviceName"],
            "os_version": BASE_HEADERS["osVersion"],
            "username": account,
            "uuid": session_uuid,
        }, extra_headers={"Authorization": f"Basic {auth}"})

        data = res.get("data") or {}
        self.uid = str(data.get("uid", ""))
        self.token = str(data.get("token", ""))
        self.unid = int(data.get("unid", 0))
        self.sex = data.get("sex")
        self.campus_name = str(data.get("campusName", ""))
        if not self.token:
            raise ProtocolError("login succeeded but the response carries no token")

        # The login payload's sex can be a 0 placeholder; the profile endpoint
        # is the authority (also backfills campusName should it be missing).
        if self.sex not in (1, 2) or not self.campus_name:
            info = self.expect_ok(URL_USER_INFO).get("data") or {}
            if self.sex not in (1, 2):
                self.sex = info.get("sex")
            if not self.campus_name:
                self.campus_name = str(info.get("campusName", ""))
        return data

    # -- mod sources ---------------------------------------------------------

    def fetch_run_rule_model(self, run_mode: int) -> dict:
        """POST runModePolicy; returns data.runRuleModel verbatim."""
        res = self.expect_ok(URL_RUN_POLICY, {
            "runMode": run_mode,
            "ruleUpdateTime": 0,
            "geoFenceUpdateTime": 0,
            "selectUnid": self.unid or 0,
            "operateType": 0,
        })
        data = res.get("data") or {}
        rule = data.get("runRuleModel")
        if not isinstance(rule, dict) or not rule:
            raise ProtocolError(f"runModePolicy returned no runRuleModel: {str(data)[:200]}")
        return rule

    def fetch_fence(self, fence_id: int | None) -> dict:
        """POST getGeoFenceForRun; returns {'id': int, 'points': [[lat, lng], ...]}."""
        res = self.expect_ok(URL_GEO_FENCE, {"geoFenceUpdateTime": 0})
        data = res.get("data") or {}
        fences = data.get("geoFences") or []
        if not fences:
            raise ProtocolError("getGeoFenceForRun returned no fences")
        if len(fences) > 1:
            names = [str(f.get("id")) for f in fences]
            if fence_id is None:
                raise ProtocolError(
                    f"{len(fences)} fences returned ({', '.join(names)}); "
                    "pick one with --fence-id"
                )
            chosen = next((f for f in fences if f.get("id") == fence_id), None)
            if chosen is None:
                raise ProtocolError(
                    f"--fence-id {fence_id} not among returned fences ({', '.join(names)})"
                )
        else:
            chosen = fences[0]
            if fence_id is not None and chosen.get("id") != fence_id:
                raise ProtocolError(
                    f"--fence-id {fence_id} does not match the returned fence id "
                    f"{chosen.get('id')}"
                )

        raw_points = chosen.get("points") or []
        points = []
        gcj_missing = False
        for p in raw_points:
            glat, glon = p.get("glat"), p.get("glon")
            if glat in (None, -1) or glon in (None, -1):
                # GCJ absent: fall back to the WGS pair and say so — mixing datums
                # in one fence would be silently wrong.
                gcj_missing = True
                glat, glon = p.get("lat"), p.get("lon")
            if glat is None or glon is None:
                raise ProtocolError(f"fence point without coordinates: {p!r}")
            points.append([glat, glon])
        if gcj_missing:
            print("    WARNING: some fence points have no GCJ-02 pair; "
                  "fell back to the WGS-84 lon/lat — verify before publishing")
        if len(points) < 3:
            raise ProtocolError(f"fence has only {len(points)} points; not a polygon")
        return {"id": int(chosen["id"]), "points": points}


def solve_geetest() -> dict:
    """Run the headless slider solver; returns the four GeeTest v4 fields."""
    node = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
    if not os.path.isfile(node):
        raise ProtocolError("Node.js not found; needed for the GeeTest slider solver")
    proc = subprocess.run(
        [node, str(SOLVER_JS), LOGIN_CAPTCHA_ID],
        capture_output=True, text=True, errors="replace", timeout=180,
    )
    for line in proc.stdout.splitlines():
        if line.startswith("FINAL_RESULT:"):
            res = json.loads(line[len("FINAL_RESULT:"):].strip())
            missing = [k for k in ("lot_number", "captcha_output", "pass_token", "gen_time")
                       if not res.get(k)]
            if missing:
                raise ProtocolError(f"slider result missing fields: {missing}")
            return res
    raise ProtocolError(
        f"slider solver failed (exit {proc.returncode}):\n"
        f"stdout tail: {proc.stdout[-400:]}\nstderr tail: {proc.stderr[-400:]}"
    )


# ---------------------------------------------------------------------------
# Mod assembly
# ---------------------------------------------------------------------------

# The published policy shape ("the consumer's rule view"). Slot keys the live
# `runRuleModel` carries, in the order they map into the published object.
RULE_MODEL_KEYS = (
    "speedTop", "speedBottom", "stepTop", "stepBottom", "minRunTime",
    "timeInterval", "validTime", "runningPauseTime", "unqualifiedRate",
    "intervalStepModel", "speedStandard", "sequenceRule",
    "freedomElectronicFence",
)


def policy_slot_index(sex) -> int:
    """distanceBandBySex is indexed by the server's sex value: 0 = female, 1 = male.

    user/info spells sex as 1 = male, 2 = female.
    """
    if sex == 2:
        return 0
    if sex == 1:
        return 1
    raise ProtocolError(f"account sex field is {sex!r}; expected 1 (male) or 2 (female)")


def _rule_number(rule: dict, key: str, default=None):
    value = rule.get(key)
    if value is None:
        if default is None:
            raise ProtocolError(f"runRuleModel is missing {key}")
        return default
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ProtocolError(f"runRuleModel.{key} is not a number: {value!r}")
    return value


def _clock_spans(rule: dict) -> list[list[str]]:
    """`validTime` verbatim array of {start,end} objects -> [["HH:mm:ss", "HH:mm:ss"], …]."""
    spans = rule.get("validTime")
    if not isinstance(spans, list) or not spans:
        raise ProtocolError("runRuleModel is missing validTime")
    out = []
    for span in spans:
        if not isinstance(span, dict):
            raise ProtocolError(f"validTime span is not an object: {span!r}")
        start, end = span.get("start"), span.get("end")
        if not isinstance(start, str) or not isinstance(end, str):
            raise ProtocolError(f"validTime span is not {{\"start\",\"end\"}} strings: {span!r}")
        out.append([start, end])
    return out


def _require_bool(value, label) -> bool:
    if not isinstance(value, bool):
        raise ProtocolError(f"{label} is not a boolean: {value!r}")
    return value


def build_policy(rules_by_sex: dict[int, dict], semester: list[str] | None) -> dict:
    """Fold the live `runRuleModel` slots into the published policy object.

    `rules_by_sex` maps the server's sex slot (0 female, 1 male) to its verbatim
    `runRuleModel`. All campus-level fields are read from slot 0 and checked
    equal against slot 1 — the two slots differ only in dayGoal/minDistance, and
    a silent divergence would mean one slot's campus config was stale.

    `semester` is the {"start","end"} date pair inherited from the mod's old
    policy (`runModePolicy` does not carry it); it becomes `semesterWindows[0]`.
    """
    missing = [sex for sex in (0, 1) if sex not in rules_by_sex]
    if missing:
        raise ProtocolError(
            f"no runRuleModel for sex slot(s) {missing} — both are required"
        )
    female, male = rules_by_sex[0], rules_by_sex[1]
    for key in RULE_MODEL_KEYS:
        if female.get(key) != male.get(key):
            raise ProtocolError(
                f"the two slots disagree on campus-level field {key!r}: "
                f"{female.get(key)!r} != {male.get(key)!r}"
            )
    if female.get("freedomElectronicFence") not in (0, 1):
        raise ProtocolError(
            f"freedomElectronicFence is not 0/1: {female.get('freedomElectronicFence')!r}"
        )
    if female.get("sequenceRule") not in (0, 1):
        raise ProtocolError(
            f"sequenceRule is not 0/1: {female.get('sequenceRule')!r}"
        )

    bands = []
    for rule in (female, male):
        floor = _rule_number(rule, "minDistance")
        cap = _rule_number(rule, "dayGoal")
        if cap <= 0 or floor < 0 or floor >= cap:
            raise ProtocolError(
                f"distance band is not 0 <= minDistance < dayGoal: "
                f"minDistance={floor}, dayGoal={cap}"
            )
        bands.append([floor, cap])

    policy = {
        # pace in min/km, ascending by number: [fastest, slowest]
        "paceBand": [
            _rule_number(female, "speedTop"),
            _rule_number(female, "speedBottom"),
        ],
        # steps per minute, ascending: [floor, ceiling]
        "cadenceBand": [
            _rule_number(female, "stepBottom"),
            _rule_number(female, "stepTop"),
        ],
        # metres per sex slot, ascending: [start threshold, daily cap]
        "distanceBandBySex": bands,
        "minRunSeconds": _rule_number(female, "minRunTime"),
        "maxPauseSeconds": _rule_number(female, "runningPauseTime"),
        "segmentSeconds": _rule_number(female, "timeInterval"),
        "timeWindows": _clock_spans(female),
        "semesterWindows": [semester] if semester else [],
        "unqualifiedRate": _rule_number(female, "unqualifiedRate"),
        "intervalStepModel": _rule_number(female, "intervalStepModel"),
        "speedStandard": _rule_number(female, "speedStandard"),
        "runMode": female["sequenceRule"],
        "allowOutsideFence": female["freedomElectronicFence"] == 1,
    }
    validate_policy(policy)
    return policy


def validate_policy(policy) -> None:
    """Fast-fail on any policy that does not match the published shape."""
    if not isinstance(policy, dict):
        raise ProtocolError("policy must be an object")
    keys = list(policy)
    expected = [
        "paceBand", "cadenceBand", "distanceBandBySex", "minRunSeconds",
        "maxPauseSeconds", "segmentSeconds", "timeWindows", "semesterWindows",
        "unqualifiedRate", "intervalStepModel", "speedStandard", "runMode",
        "allowOutsideFence",
    ]
    if keys != expected:
        raise ProtocolError(
            f"policy keys must be exactly {expected} in order, got {keys}"
        )
    bands = [("paceBand", "min/km"), ("cadenceBand", "steps/min")]
    for name, unit in bands:
        band = policy[name]
        if (not isinstance(band, list) or len(band) != 2
                or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in band)):
            raise ProtocolError(f"policy.{name} must be two numbers ({unit})")
        if not 0 < band[0] < band[1]:
            raise ProtocolError(f"policy.{name} must be ascending inside (0, ∞): {band!r}")
    by_sex = policy["distanceBandBySex"]
    if (not isinstance(by_sex, list) or len(by_sex) != 2
            or not all(isinstance(band, list) and len(band) == 2 for band in by_sex)):
        raise ProtocolError("policy.distanceBandBySex must be two [floor, cap] pairs")
    for band in by_sex:
        floor, cap = band
        if (not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in band)
                or cap <= 0 or floor < 0 or floor >= cap):
            raise ProtocolError(f"distance band must be 0 <= floor < cap: {band!r}")
    for name in ("minRunSeconds", "maxPauseSeconds", "segmentSeconds",
                 "unqualifiedRate", "intervalStepModel", "speedStandard"):
        value = policy[name]
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value < 0:
            raise ProtocolError(f"policy.{name} must be a non-negative number: {value!r}")
    windows = policy["timeWindows"]
    if not isinstance(windows, list):
        raise ProtocolError("policy.timeWindows must be an array")
    for span in windows:
        if (not isinstance(span, list) or len(span) != 2
                or not all(isinstance(v, str) for v in span)):
            raise ProtocolError(
                f"policy.timeWindows spans must be [\"HH:mm:ss\", \"HH:mm:ss\"]: {span!r}"
            )
    semesters = policy["semesterWindows"]
    if not isinstance(semesters, list):
        raise ProtocolError("policy.semesterWindows must be an array")
    for span in semesters:
        if (not isinstance(span, list) or len(span) != 2
                or not all(isinstance(v, str) for v in span)):
            raise ProtocolError(
                f"policy.semesterWindows spans must be [\"YYYY-MM-DD\", \"YYYY-MM-DD\"]: {span!r}"
            )
    if policy["runMode"] not in (0, 1):
        raise ProtocolError(f"policy.runMode must be 0 or 1: {policy['runMode']!r}")
    if not isinstance(policy["allowOutsideFence"], bool):
        raise ProtocolError(
            f"policy.allowOutsideFence must be a boolean: {policy['allowOutsideFence']!r}"
        )


def hash7(school: str) -> str:
    """The mod's file name prefix: SHA-256 of the campus name verbatim, 7 hex chars.

    The campus name is never written into the mod file — the file name's hash
    prefix is the only name→file binding (README layout contract).
    """
    return hashlib.sha256(school.encode("utf-8")).hexdigest()[:7]


def sign_in(account: str, password: str) -> dict:
    """Complete the sign-in chain and return a credential dict.

    The GeeTest slider (if the server demands one) is solved here, by
    `solve_geetest`; the interactive entry point only collects credentials.
    Raises `ProtocolError` on any business or transport failure.
    """
    client = GatewayClient()
    client.login(account, password)
    return {
        "account": mask_account(account),
        "uid": client.uid,
        "token": client.token,
        "unid": client.unid,
        "campusName": client.campus_name,
        "sex": client.sex,
        "device_id": client.device_id,
    }


def credential_path(sex: int) -> Path:
    return CRED_DIR / ("male.json" if sex == 1 else "female.json")


def save_credential(cred: dict) -> Path:
    """Store one account's session under .credentials, named by sex."""
    CRED_DIR.mkdir(parents=True, exist_ok=True)
    target = credential_path(int(cred["sex"]))
    with open(target, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cred, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return target


def load_credentials() -> list[dict]:
    """All stored sessions, male first. Credentials never leave .credentials."""
    if not CRED_DIR.exists():
        return []
    creds = []
    for path in sorted(CRED_DIR.glob("*.json")):
        creds.append(json.loads(path.read_text(encoding="utf-8")))
    return creds


def client_from_credential(cred: dict) -> GatewayClient:
    """Rebuild a signed-in client; device_id must match the token's binding."""
    client = GatewayClient()
    client.uid = str(cred["uid"])
    client.token = cred["token"]
    client.unid = int(cred.get("unid") or 0)
    client.device_id = cred["device_id"]
    client.sex = cred.get("sex")
    client.campus_name = str(cred.get("campusName", ""))
    return client


def credential_is_valid(cred: dict) -> bool:
    """A lightweight signed GET (user/info) tells us if the token still works."""
    try:
        client_from_credential(cred).expect_ok(URL_USER_INFO)
    except ProtocolError:
        return False
    return True


def diff_against_mod(live: dict, published: dict | None) -> dict:
    """Compare a live pull with the published mod; report every field that changed.

    `live` is the raw server data this tool consumes: `{"policy": <two-slot
    runRuleModel dict keyed by sex slot>, "fence": <fetch_fence() output>}`.
    `published` is the parsed mod document, or `None` when the mod does not
    exist yet. The result is a plain report — no mutation, no writing — of the
    form::

        {
          "isNewMod": bool,
          "changed": bool,            # any diff at all (excluding semesterWindows,
                                      # which the live pull can never carry)
          "policy": [ {"key": "paceBand", "old": [2.17, 10.0], "new": [3.0, 10.0]},
                       {"key": "distanceBandBySex[0][1]", "old": 5000.0, "new": 5500.0}, … ],
          "fence": {"idChanged": bool, "pointCountChanged": bool, "pointsChanged": bool},
        }

    Leaf changes are listed flat with dotted paths so a caller (update.py's
    notice, check.py's report, later ywa's user-facing checker) renders them
    without re-walking the structure.
    """
    live_policy = build_policy(live["policy"], semester=None)
    if published is None:
        return {
            "isNewMod": True,
            "changed": True,
            "policy": [{"key": key, "old": None, "new": value}
                       for key, value in live_policy.items()],
            "fence": {"idChanged": True, "pointCountChanged": True, "pointsChanged": True},
        }

    old_policy = published.get("policy")
    if not isinstance(old_policy, dict):
        raise ProtocolError("published mod's policy is not an object")

    # semesterWindows never comes from the live side; neutralize it so an
    # otherwise-unchanged mod does not report a phantom policy diff. The
    # neutralized diff therefore never lists it.
    old_policy = dict(old_policy, semesterWindows=[])
    policy_changes = _leaf_diff(old_policy, live_policy, prefix="policy")

    old_fence, new_fence = published.get("fence") or {}, live["fence"] or {}
    old_points, new_points = old_fence.get("points"), new_fence.get("points")
    fence_report = {
        "idChanged": old_fence.get("id") != new_fence.get("id"),
        "pointCountChanged": (
            isinstance(old_points, list) and isinstance(new_points, list)
            and len(old_points) != len(new_points)
        ),
        "pointsChanged": old_points != new_points,
    }
    return {
        "isNewMod": False,
        "changed": bool(policy_changes) or any(fence_report.values()),
        "policy": policy_changes,
        "fence": fence_report,
    }


def _leaf_diff(old, new, prefix: str) -> list[dict]:
    """Flat leaf-level diff: dotted paths, old/new values, list length mismatches too."""
    changes = []
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(set(old) | set(new)):
            path = f"{prefix}.{key}"
            if key not in old:
                changes.append({"key": path, "old": None, "new": new[key]})
            elif key not in new:
                changes.append({"key": path, "old": old[key], "new": None})
            else:
                changes.extend(_leaf_diff(old[key], new[key], path))
    elif isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            changes.append({"key": prefix, "old": f"{len(old)} items", "new": f"{len(new)} items"})
        for i, (a, b) in enumerate(zip(old, new)):
            changes.extend(_leaf_diff(a, b, f"{prefix}[{i}]"))
    elif old != new:
        changes.append({"key": prefix, "old": old, "new": new})
    return changes


def fresh_mod(school: str, policy: dict, fence: dict) -> dict:
    """Assemble a new skeleton from live pulls; manual fields stay empty.

    `school` only names the campus to the caller (file name / console); the
    published file never carries it — the name→hash binding lives in the file
    name alone (README layout contract).
    """
    validate_policy(policy)
    return {
        "meta": {"updatedAt": date.today().isoformat(), "authors": []},
        "policy": policy,
        "fence": fence,
        "roads": {"type": "FeatureCollection", "features": []},
    }


def merge_update(existing: dict | None, fresh: dict) -> tuple[dict, bool]:
    """Fold a live pull into the existing mod, in place, returning (mod, changed).

    `roads`, `meta.authors` and an unchanged `updatedAt` are preserved. When
    policy or fence differ, `updatedAt` is the fresh pull's date. The existing
    mod's `semesterWindows` ride forward onto the fresh policy: the live
    `runModePolicy` never carries the semester span, so it has no source except
    the published file. File identity is the hash-prefix file name, derived
    from the same session the pull ran against — no in-file cross-check exists.
    """
    if existing is None:
        validate_policy(fresh["policy"])
        return fresh, True
    old_policy = existing.get("policy")
    if not isinstance(old_policy, dict):
        raise ProtocolError("existing mod's policy is not an object")
    fresh["policy"]["semesterWindows"] = old_policy.get("semesterWindows") or []
    unchanged = (old_policy == fresh["policy"] and
                 existing.get("fence") == fresh["fence"])

    mod = fresh
    mod["roads"] = existing.get("roads", mod["roads"])
    mod["meta"]["authors"] = existing.get("meta", {}).get("authors", [])
    if unchanged:
        old_updated = existing.get("meta", {}).get("updatedAt")
        if old_updated:
            mod["meta"]["updatedAt"] = old_updated
    return mod, not unchanged
