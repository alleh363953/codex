#!/usr/bin/env python3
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

import argparse
import asyncio
import json
import statistics
import time

import aiohttp


DEFAULT_BINANCE_HTTP = "https://fapi.binance.com/fapi/v1/time"
DEFAULT_BINANCE_WS = "wss://fstream.binance.com/ws"
DEFAULT_BINGX_HTTP = "https://open-api.bingx.com/openApi/swap/v2/quote/ticker?symbol=BTC-USDT"
DEFAULT_BINGX_WS = "wss://open-api-swap.bingx.com/swap-market"
DEFAULT_BINANCE_REST_PING = "https://fapi.binance.com/fapi/v1/time"
DEFAULT_BINANCE_TIME_KEY = "serverTime"
DEFAULT_BINGX_REST_PING = "https://open-api.bingx.com/openApi/swap/v2/server/time"
DEFAULT_BINGX_TIME_KEY = "serverTime"


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    idx = int(round((len(values) - 1) * p))
    return sorted(values)[idx]


def _format_stats(name: str, values: list[float]) -> str:
    if not values:
        return f"{name}: 無資料"
    return (
        f"{name}: 平均={statistics.mean(values):.2f}ms, "
        f"中位數={statistics.median(values):.2f}ms, "
        f"p95={_percentile(values, 0.95):.2f}ms, "
        f"p99={_percentile(values, 0.99):.2f}ms, "
        f"最小={min(values):.2f}ms, 最大={max(values):.2f}ms"
    )


async def _probe_http(url: str, samples: int, timeout_secs: float) -> list[float]:
    results: list[float] = []
    timeout = aiohttp.ClientTimeout(total=timeout_secs)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for _ in range(samples):
            start = time.perf_counter()
            async with session.get(url) as resp:
                await resp.read()
            elapsed_ms = (time.perf_counter() - start) * 1000
            results.append(elapsed_ms)
    return results


async def _probe_rest_ping(
    url: str,
    samples: int,
    timeout_secs: float,
    server_time_key: str | None,
) -> tuple[list[float], list[float]]:
    results: list[float] = []
    drift: list[float] = []
    timeout = aiohttp.ClientTimeout(total=timeout_secs)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for _ in range(samples):
            t0 = time.time()
            start = time.perf_counter()
            async with session.get(url) as resp:
                raw = await resp.text()
            t1 = time.time()
            elapsed_ms = (time.perf_counter() - start) * 1000
            results.append(elapsed_ms)

            if server_time_key:
                server_time_ms = _extract_server_time_ms(raw, server_time_key)
                if server_time_ms is not None:
                    midpoint_ms = (t0 + t1) / 2 * 1000
                    drift.append(server_time_ms - midpoint_ms)

    return results, drift


def _extract_server_time_ms(raw: str, key: str) -> float | None:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None

    if isinstance(data, dict):
        if key in data and isinstance(data[key], (int, float)):
            return float(data[key])
        if "data" in data and isinstance(data["data"], dict):
            value = data["data"].get(key)
            if isinstance(value, (int, float)):
                return float(value)

    return None


async def _probe_ws(url: str, samples: int, timeout_secs: float) -> list[float]:
    results: list[float] = []
    timeout = aiohttp.ClientTimeout(total=timeout_secs)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        for _ in range(samples):
            start = time.perf_counter()
            ws = await session.ws_connect(url)
            await ws.close()
            elapsed_ms = (time.perf_counter() - start) * 1000
            results.append(elapsed_ms)
    return results


async def _run(
    name: str,
    http_url: str,
    ws_url: str,
    rest_ping_url: str,
    rest_time_key: str | None,
    samples: int,
    timeout_secs: float,
) -> None:
    http_results = await _probe_http(http_url, samples, timeout_secs)
    ws_results = await _probe_ws(ws_url, samples, timeout_secs)
    rest_results, drift_results = await _probe_rest_ping(
        rest_ping_url,
        samples,
        timeout_secs,
        rest_time_key,
    )

    print(name)
    print(_format_stats("HTTP", http_results))
    print(_format_stats("REST ping", rest_results))
    print(_format_stats("時間漂移", drift_results))
    print(_format_stats("WS", ws_results))
    print()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="交易所延遲量測工具")
    parser.add_argument("--samples", type=int, default=10, help="每個端點量測次數")
    parser.add_argument("--timeout", type=float, default=5.0, help="單次請求逾時（秒）")
    parser.add_argument("--binance-http", type=str, default=DEFAULT_BINANCE_HTTP)
    parser.add_argument("--binance-ws", type=str, default=DEFAULT_BINANCE_WS)
    parser.add_argument("--bingx-http", type=str, default=DEFAULT_BINGX_HTTP)
    parser.add_argument("--bingx-ws", type=str, default=DEFAULT_BINGX_WS)
    parser.add_argument("--binance-rest", type=str, default=DEFAULT_BINANCE_REST_PING)
    parser.add_argument("--binance-time-key", type=str, default=DEFAULT_BINANCE_TIME_KEY)
    parser.add_argument("--bingx-rest", type=str, default=DEFAULT_BINGX_REST_PING)
    parser.add_argument("--bingx-time-key", type=str, default=DEFAULT_BINGX_TIME_KEY)
    return parser.parse_args()


def main() -> None:
    args = _parse_args()

    async def _main() -> None:
        await _run(
            "Binance",
            args.binance_http,
            args.binance_ws,
            args.binance_rest,
            args.binance_time_key,
            args.samples,
            args.timeout,
        )
        await _run(
            "BingX",
            args.bingx_http,
            args.bingx_ws,
            args.bingx_rest,
            args.bingx_time_key,
            args.samples,
            args.timeout,
        )

    asyncio.run(_main())


if __name__ == "__main__":
    main()
