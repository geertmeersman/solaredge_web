"""AWS Cognito SRP authentication helper.

Adapted from pycognito's ``aws_srp.py`` (https://github.com/capless/pycognito).

Copyright (c) 2017-present capless / pycognito contributors.
Licensed under the Apache License, Version 2.0 (the "License");
you may not use this file except in compliance with the License.
You may obtain a copy of the License at

    http://www.apache.org/licenses/LICENSE-2.0

Unless required by applicable law or agreed to in writing, software
distributed under the License is distributed on an "AS IS" BASIS,
WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
See the License for the specific language governing permissions and
limitations under the License.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
from datetime import datetime, timezone

# Cognito SRP constants
N_HEX = (
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64"
    "ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
    "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6B"
    "F12FFA06D98A0864D87602733EC86A64521F2B18177B200C"
    "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB31"
    "43DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF"
)
G_HEX = "2"
INFO_BITS = b"Caldera Derived Key"


def _hex_to_long(hex_str: str) -> int:
    return int(hex_str, 16)


def _long_to_hex(n: int) -> str:
    return f"{n:x}"


def _long_to_bytes(n: int) -> bytes:
    hex_str = f"{n:x}"
    if len(hex_str) % 2:
        hex_str = "0" + hex_str
    return bytes.fromhex(hex_str)


def _pad_hex(n: int) -> str:
    hex_str = _long_to_hex(n)
    if len(hex_str) % 2:
        hex_str = "0" + hex_str
    if hex_str[0] in "89abcdef":
        hex_str = "00" + hex_str
    return hex_str


def _hash_sha256(buf: bytes) -> bytes:
    return hashlib.sha256(buf).digest()


def _hex_hash(hex_str: str) -> str:
    return hashlib.sha256(bytes.fromhex(hex_str)).hexdigest()


def _compute_hkdf(ikm: bytes, salt: bytes) -> bytes:
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    info_bits_update = INFO_BITS + b"\x01"
    hmac_hash = hmac.new(prk, info_bits_update, hashlib.sha256).digest()
    return hmac_hash[:16]


class CognitoSRP:
    """Cognito SRP authentication."""

    def __init__(self, username: str, password: str, pool_id: str, client_id: str) -> None:
        """Initialize SRP."""
        self.username = username
        self.password = password
        self.pool_id = pool_id
        self.client_id = client_id
        self.pool_name = pool_id.split("_")[1]

        self.N = _hex_to_long(N_HEX)
        self.g = _hex_to_long(G_HEX)
        self.k = _hex_to_long(_hex_hash("00" + N_HEX + "0" + G_HEX))

        self.small_a = _hex_to_long(os.urandom(128).hex())
        self.large_a = pow(self.g, self.small_a, self.N)

    @property
    def srp_a(self) -> str:
        """Return the SRP_A value to send to Cognito."""
        return _pad_hex(self.large_a)

    def process_challenge(self, challenge_params: dict) -> dict:
        """Process the PASSWORD_VERIFIER challenge and return the response."""
        user_id = challenge_params["USERNAME"]
        user_id_for_srp = challenge_params["USER_ID_FOR_SRP"]
        salt_hex = challenge_params["SALT"]
        srp_b_hex = challenge_params["SRP_B"]
        secret_block_b64 = challenge_params["SECRET_BLOCK"]

        timestamp = re.sub(
            r" 0(\d) ",
            r" \1 ",
            datetime.now(timezone.utc).strftime("%a %b %d %H:%M:%S UTC %Y"),
        )

        hkdf = self._get_password_authentication_key(
            user_id_for_srp, self.password, srp_b_hex, salt_hex
        )

        secret_block = base64.b64decode(secret_block_b64)
        msg = (
            self.pool_name.encode()
            + user_id_for_srp.encode()
            + secret_block
            + timestamp.encode()
        )
        signature = base64.b64encode(hmac.new(hkdf, msg, hashlib.sha256).digest()).decode()

        return {
            "TIMESTAMP": timestamp,
            "USERNAME": user_id,
            "PASSWORD_CLAIM_SECRET_BLOCK": secret_block_b64,
            "PASSWORD_CLAIM_SIGNATURE": signature,
        }

    def _get_password_authentication_key(
        self, username: str, password: str, srp_b_hex: str, salt_hex: str
    ) -> bytes:
        """Derive the HKDF key for password authentication."""
        u_hex = _hex_hash(_pad_hex(self.large_a) + _pad_hex(_hex_to_long(srp_b_hex)))
        u = _hex_to_long(u_hex)

        username_password = f"{self.pool_name}{username}:{password}"
        username_password_hash = _hash_sha256(username_password.encode("utf-8")).hex()
        x = _hex_to_long(_hex_hash(_pad_hex(_hex_to_long(salt_hex)) + username_password_hash))

        srp_b = _hex_to_long(srp_b_hex)
        v = pow(self.g, x, self.N)
        s = pow((srp_b - self.k * v) % self.N, self.small_a + u * x, self.N)

        return _compute_hkdf(
            bytearray.fromhex(_pad_hex(s)),
            bytearray.fromhex(_pad_hex(u)),
        )
