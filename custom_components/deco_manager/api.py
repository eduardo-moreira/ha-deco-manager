"""
api.py — Protocolo de comunicação com TP-Link Deco
===================================================
Implementação async baseada no protocolo real do Deco M4 v4
(firmware 1.1.2 Build 20231227).

Autenticação:
  1. GET /login?form=keys  → chave RSA para a senha
  2. GET /login?form=auth  → chave RSA de assinatura + seq
  3. POST /login?form=login → retorna stok + cookie sysauth
  4. Requisições subsequentes usam stok na URL + cookie + sign+data cifrados
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import math
import re
import secrets
from typing import Any
from urllib.parse import quote_plus

from Crypto.Cipher import PKCS1_v1_5
from Crypto.PublicKey import RSA
from cryptography.hazmat.primitives import padding as crypto_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_LOGGER = logging.getLogger(__name__)

AES_KEY_BYTES    = 16
MIN_AES_KEY      = 10 ** (AES_KEY_BYTES - 1)
MAX_AES_KEY      = (10 ** AES_KEY_BYTES) - 1
PKCS1_HDR_BYTES  = 11


# ── Erros ──────────────────────────────────────────────────────────────────────

class DecoApiError(Exception):
    """Erro genérico da API do Deco."""

class DecoAuthError(DecoApiError):
    """Falha de autenticação."""

class DecoConnectionError(DecoApiError):
    """Erro de conexão com o Deco."""


# ── Helpers de criptografia ────────────────────────────────────────────────────

def _byte_len(n: int) -> int:
    return (int(math.log2(n)) + 8) >> 3


def _rsa_encrypt(n: int, e: int, plaintext: bytes) -> str:
    """RSA encrypt em blocos, retorna hex string."""
    key        = RSA.construct((n, e)).publickey()
    encryptor  = PKCS1_v1_5.new(key)
    block_size = _byte_len(n)
    bpb        = block_size - PKCS1_HDR_BYTES
    result     = ""
    idx        = 0
    while idx < len(plaintext):
        result += encryptor.encrypt(plaintext[idx: idx + bpb]).hex()
        idx    += bpb
    return result


def _aes_encrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    """AES-CBC com PKCS7 padding."""
    padder  = crypto_padding.PKCS7(algorithms.AES.block_size).padder()
    padded  = padder.update(plaintext) + padder.finalize()
    cipher  = Cipher(algorithms.AES(key), modes.CBC(iv))
    enc     = cipher.encryptor()
    return enc.update(padded) + enc.finalize()


def _aes_decrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    """AES-CBC decrypt, remove PKCS7 padding."""
    cipher = Cipher(algorithms.AES(key), modes.CBC(iv))
    dec    = cipher.decryptor()
    data   = dec.update(ciphertext) + dec.finalize()
    return data[: -data[-1]]


def _decode_name(name: str) -> str:
    """Decodifica nomes base64 enviados pelo Deco."""
    try:
        return base64.b64decode(name).decode("utf-8").strip()
    except Exception:
        return name


# ── Cliente da API ─────────────────────────────────────────────────────────────

class DecoApi:
    """Cliente async para a API local do TP-Link Deco."""

    def __init__(
        self,
        session,           # aiohttp.ClientSession
        host: str,
        username: str,
        password: str,
    ) -> None:
        self._session  = session
        self._host     = host.rstrip("/")
        self._username = username
        self._password = password

        # Estado de autenticação
        self._aes_key: int | None       = None
        self._aes_iv: int | None        = None
        self._aes_key_bytes: bytes | None = None
        self._aes_iv_bytes: bytes | None  = None
        self._pwd_rsa_n: int | None     = None
        self._pwd_rsa_e: int | None     = None
        self._sign_rsa_n: int | None    = None
        self._sign_rsa_e: int | None    = None
        self._seq: int | None           = None
        self._stok: str | None          = None
        self._cookie: str | None        = None

    # ── Autenticação ────────────────────────────────────────────────────────

    def _generate_aes_keys(self) -> None:
        self._aes_key       = secrets.randbelow(MAX_AES_KEY - MIN_AES_KEY) + MIN_AES_KEY
        self._aes_iv        = secrets.randbelow(MAX_AES_KEY - MIN_AES_KEY) + MIN_AES_KEY
        self._aes_key_bytes = str(self._aes_key).encode()
        self._aes_iv_bytes  = str(self._aes_iv).encode()

    async def _fetch_keys(self) -> None:
        """Busca chave RSA para criptografar a senha."""
        resp = await self._raw_post(
            f"{self._host}/cgi-bin/luci/;stok=/login",
            params={"form": "keys"},
            body=json.dumps({"operation": "read"}),
        )
        try:
            keys         = resp["result"]["password"]
            self._pwd_rsa_n = int(keys[0], 16)
            self._pwd_rsa_e = int(keys[1], 16)
        except (KeyError, IndexError) as err:
            raise DecoAuthError(f"Falha ao buscar keys RSA: {err} — resposta: {resp}") from err

    async def _fetch_auth(self) -> None:
        """Busca chave RSA de assinatura e número de sequência."""
        resp = await self._raw_post(
            f"{self._host}/cgi-bin/luci/;stok=/login",
            params={"form": "auth"},
            body=json.dumps({"operation": "read"}),
        )
        try:
            auth            = resp["result"]
            self._sign_rsa_n = int(auth["key"][0], 16)
            self._sign_rsa_e = int(auth["key"][1], 16)
            self._seq        = auth["seq"]
        except (KeyError, IndexError) as err:
            raise DecoAuthError(f"Falha ao buscar auth RSA: {err} — resposta: {resp}") from err

    async def async_login(self) -> None:
        """Realiza login completo no Deco."""
        self._generate_aes_keys()
        await self._fetch_keys()
        await self._fetch_auth()

        pwd_encrypted = _rsa_encrypt(self._pwd_rsa_n, self._pwd_rsa_e, self._password.encode())
        payload = {"params": {"password": pwd_encrypted}, "operation": "login"}

        resp = await self._raw_post(
            f"{self._host}/cgi-bin/luci/;stok=/login",
            params={"form": "login"},
            body=self._encode_payload(payload),
        )

        data       = self._decrypt_data(resp.get("data", ""))
        error_code = data.get("error_code")
        if error_code != 0:
            raise DecoAuthError(f"Login falhou — error_code={error_code}")

        self._stok = data["result"]["stok"]
        _LOGGER.debug("Login OK — stok=%s...", self._stok[:12])

    async def _ensure_login(self) -> None:
        if not self._stok or not self._cookie or self._seq is None:
            await self.async_login()

    def clear_auth(self) -> None:
        self._seq    = None
        self._stok   = None
        self._cookie = None

    # ── Chamadas de dados ────────────────────────────────────────────────────

    async def async_list_devices(self) -> list[dict]:
        """Retorna lista de nós Deco no mesh."""
        data = await self._authenticated_post(
            f"{self._host}/cgi-bin/luci/;stok={self._stok}/admin/device",
            params={"form": "device_list"},
            payload={"operation": "read"},
        )
        device_list = data.get("result", {}).get("device_list", [])
        for device in device_list:
            for key in ("custom_nickname", "nickname"):
                if key in device:
                    device[key] = _decode_name(device[key])
        return device_list

    async def async_list_clients(self, device_list: list[dict]) -> list[dict]:
        """Busca clientes nó a nó (M4 v4 não suporta device_mac='default')."""
        all_clients: list[dict] = []
        seen_macs: set[str]     = set()

        for device in device_list:
            deco_mac = device.get("mac", "")
            try:
                data = await self._authenticated_post(
                    f"{self._host}/cgi-bin/luci/;stok={self._stok}/admin/client",
                    params={"form": "client_list"},
                    payload={"operation": "read", "params": {"device_mac": deco_mac}},
                )
                clients = data.get("result", {}).get("client_list", [])
                if not isinstance(clients, list):
                    continue
                for client in clients:
                    mac = client.get("mac", "")
                    if mac and mac not in seen_macs:
                        seen_macs.add(mac)
                        client["deco_mac"] = deco_mac
                        if "name" in client:
                            client["name"] = _decode_name(client["name"])
                        all_clients.append(client)
            except Exception as err:
                _LOGGER.warning("Erro ao buscar clientes do nó %s: %s", deco_mac, err)

        return all_clients

    async def async_get_blocklist(self) -> list[dict]:
        """Retorna lista de MACs bloqueados."""
        try:
            data   = await self._authenticated_post(
                f"{self._host}/cgi-bin/luci/;stok={self._stok}/admin/black_list",
                params={"form": "black_list"},
                payload={"operation": "read"},
            )
            result = data.get("result", {}).get("black_list", [])
            return result if isinstance(result, list) else []
        except Exception:
            return []

    async def async_set_blocklist(self, mac_list: list[dict]) -> None:
        """Define a lista completa de MACs bloqueados."""
        await self._authenticated_post(
            f"{self._host}/cgi-bin/luci/;stok={self._stok}/admin/black_list",
            params={"form": "black_list"},
            payload={"operation": "write", "params": {"black_list": mac_list}},
        )

    async def async_block_mac(self, mac: str) -> None:
        """Adiciona um MAC à blocklist."""
        mac       = mac.upper()
        blocklist = await self.async_get_blocklist()
        if mac in {e.get("mac", "").upper() for e in blocklist}:
            _LOGGER.debug("%s já está bloqueado", mac)
            return
        blocklist.append({"mac": mac})
        await self.async_set_blocklist(blocklist)
        _LOGGER.info("Bloqueado: %s", mac)

    async def async_unblock_mac(self, mac: str) -> None:
        """Remove um MAC da blocklist."""
        mac       = mac.upper()
        blocklist = await self.async_get_blocklist()
        new_list  = [e for e in blocklist if e.get("mac", "").upper() != mac]
        if len(new_list) == len(blocklist):
            _LOGGER.debug("%s não estava bloqueado", mac)
            return
        await self.async_set_blocklist(new_list)
        _LOGGER.info("Desbloqueado: %s", mac)

    # ── HTTP ────────────────────────────────────────────────────────────────

    async def _authenticated_post(
        self, url: str, params: dict, payload: dict
    ) -> dict:
        """POST autenticado com retry automático em caso de sessão expirada."""
        await self._ensure_login()
        try:
            return await self._signed_post(url, params, payload)
        except DecoAuthError:
            _LOGGER.debug("Sessão expirada, refazendo login...")
            self.clear_auth()
            await self.async_login()
            return await self._signed_post(url, params, payload)

    async def _signed_post(self, url: str, params: dict, payload: dict) -> dict:
        """POST com sign+data cifrados."""
        data = self._encode_data(payload)
        sign = self._encode_sign(len(data))
        body = f"sign={sign}&data={quote_plus(data)}"
        resp = await self._raw_post(url, params=params, body=body)

        if "error_code" in resp and resp["error_code"] not in (0, ""):
            code = resp["error_code"]
            if code in (-40401, 40401, -40411):
                raise DecoAuthError(f"Sessão expirada: error_code={code}")
            raise DecoApiError(f"API error_code={code}")

        raw = resp.get("data", "")
        return self._decrypt_data(raw) if raw else resp

    async def _raw_post(self, url: str, params: dict, body: str) -> dict:
        """POST HTTP simples, captura cookie sysauth."""
        import aiohttp
        headers = {"Content-Type": "application/json"}
        cookies = {}
        if self._cookie:
            parts = self._cookie.split("=", 1)
            if len(parts) == 2:
                cookies[parts[0]] = parts[1]
        try:
            async with self._session.post(
                url, params=params, data=body,
                headers=headers, cookies=cookies,
                ssl=False, timeout=aiohttp.ClientTimeout(total=15),
            ) as response:
                response.raise_for_status()
                # Captura cookie sysauth
                for cookie_header in response.headers.getall("Set-Cookie", []):
                    m = re.search(r"(sysauth=[a-f0-9]+)", cookie_header)
                    if m:
                        self._cookie = m.group(1)
                        break
                return await response.json(content_type=None)
        except aiohttp.ClientResponseError as err:
            if err.status == 403:
                raise DecoAuthError(f"HTTP 403 — sessão inválida") from err
            raise DecoConnectionError(f"HTTP {err.status}") from err
        except asyncio.TimeoutError as err:
            raise DecoConnectionError("Timeout ao conectar no Deco") from err
        except aiohttp.ClientError as err:
            raise DecoConnectionError(str(err)) from err

    # ── Codificação ─────────────────────────────────────────────────────────

    def _encode_data(self, payload: Any) -> str:
        payload_json = json.dumps(payload, separators=(",", ":"))
        encrypted    = _aes_encrypt(
            self._aes_key_bytes, self._aes_iv_bytes, payload_json.encode()
        )
        return base64.b64encode(encrypted).decode()

    def _encode_sign(self, data_len: int) -> str:
        seq_with_len = self._seq + data_len
        auth_hash    = hashlib.md5(
            f"{self._username}{self._password}".encode()
        ).digest().hex()
        sign_text = f"k={self._aes_key}&i={self._aes_iv}&h={auth_hash}&s={seq_with_len}"
        return _rsa_encrypt(self._sign_rsa_n, self._sign_rsa_e, sign_text.encode())

    def _decrypt_data(self, data: str) -> dict:
        if not data:
            raise DecoApiError("Resposta vazia do Deco")
        decoded   = base64.b64decode(data)
        decrypted = _aes_decrypt(self._aes_key_bytes, self._aes_iv_bytes, decoded)
        return json.loads(decrypted.decode())
