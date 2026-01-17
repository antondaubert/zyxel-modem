"""API client for Zyxel Modem."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import aiohttp
from Crypto.Cipher import AES, PKCS1_v1_5
from Crypto.PublicKey import RSA
from Crypto.Util.Padding import pad, unpad

_LOGGER = logging.getLogger(__name__)


class ZyxelModemAPIError(Exception):
    """Exception for Zyxel Modem API errors."""


@dataclass
class Measurement:
    """Traffic measurement at a point in time."""
    rx: int
    tx: int
    timestamp: float


class ZyxelModemAPI:
    """Zyxel Modem API client."""

    def __init__(
        self, host: str, username: str, password: str, selected_interface: str
    ) -> None:
        """Initialize the API client."""
        self.host = host
        self.username = username
        self.password = password
        self.selected_interface = selected_interface
        self.base_url = f"http://{host}"
        self._session: aiohttp.ClientSession | None = None
        self._aes_key: bytes | None = None
        # Store previous measurement for rate calculation
        self._prev_measurement: Measurement | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            # Create session with cookie jar to maintain session cookies
            cookie_jar = aiohttp.CookieJar(unsafe=True)
            self._session = aiohttp.ClientSession(cookie_jar=cookie_jar)
        return self._session

    async def close(self) -> None:
        """Close the API session."""
        if self._session and not self._session.closed:
            await self._session.close()

    @staticmethod
    def _b64e(raw: bytes) -> str:
        """Base64 encode."""
        return base64.b64encode(raw).decode("ascii")

    @staticmethod
    def _b64d(text: str) -> bytes:
        """Base64 decode."""
        return base64.b64decode(text)

    def _cryptojs_aes_encrypt(self, *, plaintext: str, key_b64: str, iv_b64: str) -> str:
        """Mimic CryptoJS.AES.encrypt with raw key."""
        key = self._b64d(key_b64)
        if len(key) not in (16, 24, 32):
            raise ZyxelModemAPIError(f"Unexpected AES key length: {len(key)}")

        iv_raw = self._b64d(iv_b64)
        if len(iv_raw) != 32:
            raise ZyxelModemAPIError(f"Unexpected iv length: {len(iv_raw)}")

        cipher = AES.new(key, AES.MODE_CBC, iv=iv_raw[:16])
        ciphertext = cipher.encrypt(pad(plaintext.encode("utf-8"), AES.block_size))
        return self._b64e(ciphertext)

    def _cryptojs_aes_decrypt_to_text(
        self, *, content_b64: str, key_b64: str, iv_b64: str
    ) -> str:
        """Decrypt AES encrypted content."""
        key = self._b64d(key_b64)
        iv_raw = self._b64d(iv_b64)
        if len(iv_raw) != 32:
            raise ZyxelModemAPIError(f"Unexpected iv length: {len(iv_raw)}")

        ciphertext = self._b64d(content_b64)
        cipher = AES.new(key, AES.MODE_CBC, iv=iv_raw[:16])
        plaintext_padded = cipher.decrypt(ciphertext)
        try:
            plaintext = unpad(plaintext_padded, AES.block_size)
        except ValueError as e:
            raise ZyxelModemAPIError("AES unpad failed") from e
        return plaintext.decode("utf-8", errors="strict")

    def _cryptojs_aes_decrypt_json(
        self, *, content_b64: str, key_b64: str, iv_b64: str
    ) -> Any:
        """Decrypt and parse JSON."""
        return json.loads(
            self._cryptojs_aes_decrypt_to_text(
                content_b64=content_b64, key_b64=key_b64, iv_b64=iv_b64
            )
        )

    def _rsa_encrypt_aes_key_string(self, *, rsa_pub_pem: str, aes_key_b64: str) -> str:
        """RSA encrypt AES key."""
        pub = RSA.import_key(rsa_pub_pem)
        cipher_rsa = PKCS1_v1_5.new(pub)
        enc = cipher_rsa.encrypt(aes_key_b64.encode("utf-8"))
        return self._b64e(enc)

    def _http_headers(self, *, referer_path: str) -> dict[str, str]:
        """Build HTTP headers."""
        return {
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
            "Origin": self.base_url,
            "Referer": f"{self.base_url}{referer_path}",
            "X-Requested-With": "XMLHttpRequest",
        }

    async def _get_json(self, url: str, *, headers: dict[str, str]) -> Any:
        """GET request returning JSON."""
        session = await self._get_session()
        try:
            async with session.get(url, headers=headers, timeout=10) as resp:
                resp.raise_for_status()
                return await resp.json()
        except aiohttp.ClientResponseError as err:
            # HTTP error (4xx, 5xx)
            raise ZyxelModemAPIError(f"HTTP {err.status} error: {err.message}") from err
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            # Connection error (network issues, timeout)
            raise ZyxelModemAPIError(f"Connection error: {err}") from err

    async def _post_raw_json_string(
        self, url: str, *, headers: dict[str, str], payload: dict[str, Any]
    ) -> Any:
        """POST request with JSON payload."""
        session = await self._get_session()
        body = json.dumps(payload, separators=(",", ":"))
        try:
            async with session.post(url, headers=headers, data=body, timeout=10) as resp:
                if resp.status >= 400:
                    text = await resp.text()
                    raise ZyxelModemAPIError(
                        f"HTTP {resp.status} from {url}: {text[:400]}"
                    )
                try:
                    return await resp.json()
                except Exception:
                    return await resp.text()
        except aiohttp.ClientResponseError as err:
            # HTTP error (4xx, 5xx) - already handled above, but catch if raise_for_status was called
            raise ZyxelModemAPIError(f"HTTP {err.status} error: {err.message}") from err
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            # Connection error (network issues, timeout)
            raise ZyxelModemAPIError(f"Connection error: {err}") from err

    async def async_login(self) -> None:
        """Login to the modem."""
        # Get RSA public key
        rsa_resp = await self._get_json(
            f"{self.base_url}/getRSAPublickKey",
            headers=self._http_headers(referer_path="/login"),
        )
        rsa_pub = rsa_resp.get("RSAPublicKey")
        if not isinstance(rsa_pub, str) or "BEGIN PUBLIC KEY" not in rsa_pub:
            raise ZyxelModemAPIError("Failed to fetch RSA public key")

        # Prepare login payload
        login_payload = {
            "Input_Account": self.username,
            "Input_Passwd": self._b64e(self.password.encode("utf-8")),
            "currLang": "en",
            "RememberPassword": 0,
            "SHA512_password": False,
        }

        headers = self._http_headers(referer_path="/login")

        # Generate AES key and IV
        aes_key_raw = os.urandom(32)
        aes_key_b64 = self._b64e(aes_key_raw)
        iv_raw32 = os.urandom(32)
        iv_b64 = self._b64e(iv_raw32)

        # Encrypt login payload
        plaintext = json.dumps(login_payload, separators=(",", ":"))
        req_obj = {
            "content": self._cryptojs_aes_encrypt(
                plaintext=plaintext, key_b64=aes_key_b64, iv_b64=iv_b64
            ),
            "key": self._rsa_encrypt_aes_key_string(
                rsa_pub_pem=rsa_pub, aes_key_b64=aes_key_b64
            ),
            "iv": iv_b64,
        }
        await self._post_raw_json_string(
            f"{self.base_url}/UserLogin", headers=headers, payload=req_obj
        )

        # Check login status
        chk = await self._get_json(
            f"{self.base_url}/cgi-bin/UserLoginCheck",
            headers=self._http_headers(referer_path="/login"),
        )
        if not (isinstance(chk, dict) and chk.get("result") == "ZCFG_SUCCESS"):
            raise ZyxelModemAPIError(f"Login failed: {chk!r}")

        # Store AES key for future requests
        self._aes_key = aes_key_raw
        _LOGGER.debug("Successfully logged in to Zyxel modem")

    async def _get_traffic_status(self) -> dict[str, Any]:
        """Get traffic status from modem."""
        if not self._aes_key:
            await self.async_login()

        resp = await self._get_json(
            f"{self.base_url}/cgi-bin/DAL?oid=Traffic_Status",
            headers=self._http_headers(referer_path="/TrafficStatus"),
        )
        if not isinstance(resp, dict) or "content" not in resp or "iv" not in resp:
            raise ZyxelModemAPIError("Unexpected Traffic_Status response")

        return self._cryptojs_aes_decrypt_json(
            content_b64=resp["content"],
            key_b64=self._b64e(self._aes_key),
            iv_b64=resp["iv"],
        )

    @staticmethod
    def _iter_counter_candidates(obj0: dict[str, Any]):
        """Iterate over potential counter candidates."""
        for key, value in obj0.items():
            if not isinstance(value, list):
                continue
            for idx, entry in enumerate(value):
                if not isinstance(entry, dict):
                    continue
                if "BytesSent" in entry and "BytesReceived" in entry:
                    yield f"{key}[{idx}]", entry

    @staticmethod
    def _get_bytes(entry: dict[str, Any]) -> tuple[int, int] | None:
        """Extract byte counters from entry."""
        try:
            rx = int(entry.get("BytesReceived", 0))
            tx = int(entry.get("BytesSent", 0))
            return rx, tx
        except Exception:
            return None

    def _get_ifname(
        self, obj0: dict[str, Any], *, list_name: str, index: int
    ) -> str | None:
        """Get interface name from counter entry."""
        if list_name == "ipIfaceSt":
            ifaces = obj0.get("ipIface")
            if (
                isinstance(ifaces, list)
                and 0 <= index < len(ifaces)
                and isinstance(ifaces[index], dict)
            ):
                val = ifaces[index].get("X_ZYXEL_IfName")
                return val if isinstance(val, str) and val else None
        if list_name == "ptmLinkStat":
            links = obj0.get("ptmLink")
            if (
                isinstance(links, list)
                and 0 <= index < len(links)
                and isinstance(links[index], dict)
            ):
                val = links[index].get("X_ZYXEL_IfName")
                return val if isinstance(val, str) and val else None
        if list_name == "atmLinkStat":
            links = obj0.get("atmLink")
            if (
                isinstance(links, list)
                and 0 <= index < len(links)
                and isinstance(links[index], dict)
            ):
                val = links[index].get("X_ZYXEL_IfName")
                return val if isinstance(val, str) and val else None
        return None

    def _is_up(self, obj0: dict[str, Any], *, list_name: str, index: int) -> bool:
        """Check if interface is up."""
        if list_name == "ipIfaceSt":
            ifaces = obj0.get("ipIface")
            if (
                isinstance(ifaces, list)
                and 0 <= index < len(ifaces)
                and isinstance(ifaces[index], dict)
            ):
                return ifaces[index].get("Status") == "Up"
        if list_name == "ptmLinkStat":
            links = obj0.get("ptmLink")
            if (
                isinstance(links, list)
                and 0 <= index < len(links)
                and isinstance(links[index], dict)
            ):
                return links[index].get("Status") == "Up"
        if list_name == "atmLinkStat":
            links = obj0.get("atmLink")
            if (
                isinstance(links, list)
                and 0 <= index < len(links)
                and isinstance(links[index], dict)
            ):
                return links[index].get("Status") == "Up"
        return False

    def _pick_best_iface(
        self, obj0: dict[str, Any]
    ) -> tuple[str, int, int, int, str | None]:
        """Pick the best interface for traffic monitoring."""
        preferred_lists = (
            "ipIfaceSt",
            "ptmLinkStat",
            "pppIfaceSt",
            "ethIfaceSt",
            "atmLinkStat",
        )

        def score(list_name: str, index: int, rx: int, tx: int) -> tuple[int, int]:
            s = 0

            if list_name in preferred_lists:
                s += 50

            if self._is_up(obj0, list_name=list_name, index=index):
                s += 40

            ifname = self._get_ifname(obj0, list_name=list_name, index=index)
            if ifname:
                low = ifname.lower()
                if "ptm" in low:
                    s += 40
                elif "atm" in low:
                    s += 15
                elif "ppp" in low:
                    s += 10
                if self.ifname_contains and self.ifname_contains.lower() in low:
                    s += 200
                if self.ifname_contains and self.ifname_contains.lower() not in low:
                    s -= 200

            magnitude = rx + tx
            return s, magnitude

        best = None

        for name, entry in self._iter_counter_candidates(obj0):
            if "[" not in name or not name.endswith("]"):
                continue
            list_name, idx_text = name[:-1].split("[", 1)
            try:
                index = int(idx_text)
            except ValueError:
                continue

            bytes_pair = self._get_bytes(entry)
            if bytes_pair is None:
                continue
            rx, tx = bytes_pair

            ifname = self._get_ifname(obj0, list_name=list_name, index=index)
            cur_score = score(list_name, index, rx, tx)
            cur = (cur_score, list_name, index, rx, tx, ifname)
            if best is None or cur[0] > best[0]:
                best = cur

        if best is None:
            raise ZyxelModemAPIError("Could not find any byte counters")

        _, list_name, index, rx, tx, ifname = best
        return list_name, index, rx, tx, ifname

    def _read_selector(
        self, obj0: dict[str, Any], list_name: str, index: int
    ) -> tuple[int, int] | None:
        """Read counters from selector."""
        arr = obj0.get(list_name)
        if not isinstance(arr, list) or not (0 <= index < len(arr)):
            return None
        entry = arr[index]
        if not isinstance(entry, dict):
            return None
        return self._get_bytes(entry)

    def _find_interface_by_name(
        self, obj0: dict[str, Any], ifname: str
    ) -> tuple[str, int, int, int] | None:
        """Find interface by name and return its counters."""
        for name, entry in self._iter_counter_candidates(obj0):
            if "[" not in name or not name.endswith("]"):
                continue
            list_name, idx_text = name[:-1].split("[", 1)
            try:
                index = int(idx_text)
            except ValueError:
                continue

            entry_ifname = self._get_ifname(obj0, list_name=list_name, index=index)
            if entry_ifname and entry_ifname.lower() == ifname.lower():
                bytes_pair = self._get_bytes(entry)
                if bytes_pair is not None:
                    rx, tx = bytes_pair
                    return list_name, index, rx, tx
        return None

    async def async_get_available_interfaces(self) -> list[str]:
        """Get list of available interfaces."""
        status = await self._get_traffic_status()
        obj0 = (status.get("Object") or [{}])[0]
        if not isinstance(obj0, dict):
            return []

        interfaces = []
        for name, entry in self._iter_counter_candidates(obj0):
            if "[" not in name or not name.endswith("]"):
                continue
            list_name, idx_text = name[:-1].split("[", 1)
            try:
                index = int(idx_text)
            except ValueError:
                continue

            ifname = self._get_ifname(obj0, list_name=list_name, index=index)
            if ifname:
                interfaces.append(ifname)

        return sorted(set(interfaces))

    @staticmethod
    def _extract_uptime_seconds(obj0: dict[str, Any]) -> int | None:
        """Extract system uptime from interface uptime fields."""
        # Find the longest uptime among interfaces as a proxy for system uptime
        max_uptime = 0
        
        # Check various interface types for X_ZYXEL_UpTime
        for list_name in ["ipIface", "ptmLink", "ethIface", "atmLink"]:
            ifaces = obj0.get(list_name, [])
            if isinstance(ifaces, list):
                for iface in ifaces:
                    if isinstance(iface, dict):
                        uptime = iface.get("X_ZYXEL_UpTime")
                        if isinstance(uptime, int) and uptime > max_uptime:
                            max_uptime = uptime
        
        return max_uptime if max_uptime > 0 else None

    async def async_get_system_info(self) -> dict[str, Any]:
        """Get system information (model, firmware, uptime)."""
        # Get basic info (no login required)
        try:
            basic_info = await self._get_json(
                f"{self.base_url}/getBasicInformation",
                headers=self._http_headers(referer_path="/"),
            )
        except Exception as err:
            _LOGGER.warning("Failed to get basic info: %s", err)
            basic_info = {}

        model = basic_info.get("ModelName", "Unknown")
        firmware = basic_info.get("SoftwareVersion", "Unknown")

        # Get uptime from Traffic_Status
        uptime_seconds = None
        try:
            traffic_data = await self._get_traffic_status()
            obj0 = (traffic_data.get("Object") or [{}])[0]
            if isinstance(obj0, dict):
                uptime_seconds = self._extract_uptime_seconds(obj0)
        except Exception as err:
            _LOGGER.warning("Failed to get uptime: %s", err)

        return {
            "model": model,
            "firmware": firmware,
            "uptime_seconds": uptime_seconds,
        }

    async def async_get_traffic_rate(
        self, interval_s: float = 1.0
    ) -> dict[str, Any]:
        """Get current traffic rate using stored previous measurement.
        
        On first call, stores the initial measurement and returns None for rates.
        On subsequent calls, uses the stored previous measurement to calculate rate.
        """
        # Get current measurement
        status = await self._get_traffic_status()
        current_time = time.monotonic()
        obj0 = (status.get("Object") or [{}])[0]
        if not isinstance(obj0, dict):
            raise ZyxelModemAPIError("Unexpected Traffic_Status structure")

        # Find the selected interface
        result = self._find_interface_by_name(obj0, self.selected_interface)
        if result is None:
            raise ZyxelModemAPIError(
                f"Interface '{self.selected_interface}' not found. "
                "Please check your interface selection in the integration settings."
            )
        
        list_name, index, rx_current, tx_current = result
        iface_label = f"{list_name}[{index}] ({self.selected_interface})"

        # If no previous measurement exists, store current and return None
        if self._prev_measurement is None:
            self._prev_measurement = Measurement(
                rx=rx_current,
                tx=tx_current,
                timestamp=current_time,
            )
            
            return {
                "rx_mbps": None,
                "tx_mbps": None,
                "interface": iface_label,
            }

        # Calculate rates using previous measurement
        rx_prev = self._prev_measurement.rx
        tx_prev = self._prev_measurement.tx
        time_prev = self._prev_measurement.timestamp

        dt = max(0.001, current_time - time_prev)
        rx_Bps = max(0.0, (rx_current - rx_prev) / dt)
        tx_Bps = max(0.0, (tx_current - tx_prev) / dt)

        # Convert to Mbit/s (decimal): 1 Mbit/s = 1,000,000 bits/s
        rx_mbps = (rx_Bps * 8.0) / 1_000_000
        tx_mbps = (tx_Bps * 8.0) / 1_000_000

        # Update stored measurement for next call
        self._prev_measurement = Measurement(
            rx=rx_current,
            tx=tx_current,
            timestamp=current_time,
        )

        return {
            "rx_mbps": rx_mbps,
            "tx_mbps": tx_mbps,
            "interface": iface_label,
        }
