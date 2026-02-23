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

from nautilus_trader.adapters.bingx.config import BingXDataClientConfig
from nautilus_trader.adapters.bingx.config import BingXExecClientConfig
from nautilus_trader.adapters.bingx.data import BingXDataClient
from nautilus_trader.adapters.bingx.execution import BingXExecutionClient
from nautilus_trader.adapters.bingx.http.client import BingXHttpClient
from nautilus_trader.adapters.bingx.providers import BingXInstrumentProvider
from nautilus_trader.cache.cache import Cache
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.live.factories import LiveDataClientFactory
from nautilus_trader.live.factories import LiveExecClientFactory


class BingXLiveDataClientFactory(LiveDataClientFactory):
    """
    BingX 行情用戶端工廠。
    """

    @staticmethod
    def create(  # type: ignore
        loop: asyncio.AbstractEventLoop,
        name: str,
        config: BingXDataClientConfig,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
    ) -> BingXDataClient:
        client = BingXHttpClient(
            base_url=config.base_url_http,
            timeout_secs=config.http_timeout_secs,
            recv_window_ms=config.recv_window_ms,
        )
        provider = BingXInstrumentProvider(
            client=client,
            clock=clock,
            config=config.instrument_provider,
        )
        return BingXDataClient(
            loop=loop,
            client=client,
            msgbus=msgbus,
            cache=cache,
            clock=clock,
            instrument_provider=provider,
            config=config,
            name=name,
        )


class BingXLiveExecClientFactory(LiveExecClientFactory):
    """
    BingX 交易用戶端工廠。
    """

    @staticmethod
    def create(  # type: ignore
        loop: asyncio.AbstractEventLoop,
        name: str,
        config: BingXExecClientConfig,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
    ) -> BingXExecutionClient:
        client = BingXHttpClient(
            api_key=config.api_key,
            api_secret=config.api_secret,
            base_url=config.base_url_http,
            timeout_secs=config.http_timeout_secs,
            recv_window_ms=config.recv_window_ms,
            max_retries=config.max_retries,
            retry_delay_initial_ms=config.retry_delay_initial_ms,
            retry_delay_max_ms=config.retry_delay_max_ms,
        )
        provider = BingXInstrumentProvider(
            client=client,
            clock=clock,
            config=config.instrument_provider,
        )
        return BingXExecutionClient(
            loop=loop,
            client=client,
            msgbus=msgbus,
            cache=cache,
            clock=clock,
            instrument_provider=provider,
            config=config,
            name=name,
        )
