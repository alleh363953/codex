# -------------------------------------------------------------------------------------------------
#  Copyright (C) 2015-2026 Nautech Systems Pty Ltd. All rights reserved.
#  https://nautechsystems.io
#
#  Licensed under the GNU Lesser General Public License Version 3.0 (the "License");
#  You may not use this file except in compliance with the License.
#  You may obtain a copy of the License at https://www.gnu.org/licenses/lgpl-3.0.en.html
#
#  Unless required by applicable law or agreed to in writing, software
#  distributed under the License is distributed on an "AS IS" BASIS,
#  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
#  See the License for the specific language governing permissions and
#  limitations under the License.
# -------------------------------------------------------------------------------------------------

from __future__ import annotations

import asyncio
import hashlib
import hmac
import time
from typing import Any
from typing import Iterable

import aiohttp

from nautilus_trader.adapters.bingx.constants import BINGX_DEFAULT_RECV_WINDOW_MS
from nautilus_trader.adapters.bingx.constants import BINGX_HTTP_BASE_URL


class BingXHttpClient:
    """
    BingX HTTP 用戶端（REST）。
    """

    def __init__(
        self,
        api_key: str | None = None,
        api_secret: str | None = None,
        base_url: str | None = None,
        timeout_secs: int = 10,
        recv_window_ms: int = BINGX_DEFAULT_RECV_WINDOW_MS,
        max_retries: int | None = None,
        retry_delay_initial_ms: int | None = None,
        retry_delay_max_ms: int | None = None,
    ) -> None:
        self.api_key = api_key
        self.api_secret = api_secret
        self.base_url = base_url or BINGX_HTTP_BASE_URL
        self.recv_window_ms = recv_window_ms
        self.max_retries = max_retries
        self.retry_delay_initial_ms = retry_delay_initial_ms or 200
        self.retry_delay_max_ms = retry_delay_max_ms or 2000

        timeout = aiohttp.ClientTimeout(total=timeout_secs)
        self._session = aiohttp.ClientSession(timeout=timeout)

    async def close(self) -> None:
        await self._session.close()

    @staticmethod
    def _timestamp_ms() -> int:
        return int(time.time() * 1000)

    def _sign(self, pairs: Iterable[tuple[str, Any]]) -> str:
        if not self.api_secret:
            raise RuntimeError("缺少 api_secret，無法簽名")
        payload = "&".join(f"{k}={v}" for k, v in pairs)
        return hmac.new(
            self.api_secret.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

    def _prepare_params(self, params: dict[str, Any] | None, auth: bool) -> dict[str, Any]:
        payload = dict(params or {})
        if auth:
            payload["timestamp"] = self._timestamp_ms()
            payload.setdefault("recvWindow", self.recv_window_ms)
            signature = self._sign(payload.items())
            payload["signature"] = signature
        return payload

    async def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        auth: bool = False,
    ) -> Any:
        payload = self._prepare_params(params, auth)
        headers = {}
        if auth:
            if not self.api_key:
                raise RuntimeError("缺少 api_key，無法授權")
            headers["X-BX-APIKEY"] = self.api_key

        url = f"{self.base_url}{path}"
        max_attempts = 1 + (self.max_retries or 0)
        delay_ms = self.retry_delay_initial_ms
        last_error: Exception | None = None

        for attempt in range(1, max_attempts + 1):
            try:
                if method.upper() == "GET":
                    response = await self._session.request(
                        method=method,
                        url=url,
                        params=payload,
                        headers=headers,
                    )
                else:
                    response = await self._session.request(
                        method=method,
                        url=url,
                        data=payload,
                        headers=headers,
                    )

                async with response:
                    data = await response.json(content_type=None)

                if isinstance(data, dict) and "code" in data and data["code"] != 0:
                    raise RuntimeError(f"BingX API 錯誤 {data.get('code')}: {data.get('msg')}")

                if isinstance(data, dict) and "data" in data:
                    return data["data"]
                return data
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                last_error = e
                if attempt >= max_attempts:
                    raise
                await asyncio.sleep(delay_ms / 1000)
                delay_ms = min(delay_ms * 2, self.retry_delay_max_ms)

        raise last_error  # pragma: no cover
