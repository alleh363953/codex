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
from typing import Any

from nautilus_trader.adapters.bingx.config import BingXDataClientConfig
from nautilus_trader.adapters.bingx.constants import BINGX_VENUE
from nautilus_trader.adapters.bingx.http.client import BingXHttpClient
from nautilus_trader.adapters.bingx.providers import BingXInstrumentProvider
from nautilus_trader.cache.cache import Cache
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.common.enums import LogColor
from nautilus_trader.core.datetime import millis_to_nanos
from nautilus_trader.data.messages import RequestBars
from nautilus_trader.data.messages import RequestInstrument
from nautilus_trader.data.messages import RequestInstruments
from nautilus_trader.data.messages import RequestOrderBookSnapshot
from nautilus_trader.data.messages import RequestQuoteTicks
from nautilus_trader.data.messages import RequestTradeTicks
from nautilus_trader.data.messages import SubscribeBars
from nautilus_trader.data.messages import SubscribeOrderBook
from nautilus_trader.data.messages import SubscribeQuoteTicks
from nautilus_trader.data.messages import SubscribeTradeTicks
from nautilus_trader.data.messages import UnsubscribeBars
from nautilus_trader.data.messages import UnsubscribeOrderBook
from nautilus_trader.data.messages import UnsubscribeQuoteTicks
from nautilus_trader.data.messages import UnsubscribeTradeTicks
from nautilus_trader.live.cancellation import DEFAULT_FUTURE_CANCELLATION_TIMEOUT
from nautilus_trader.live.cancellation import cancel_tasks_with_timeout
from nautilus_trader.live.data_client import LiveMarketDataClient
from nautilus_trader.model.data import Bar
from nautilus_trader.model.data import BarType
from nautilus_trader.model.data import BookOrder
from nautilus_trader.model.data import OrderBookDelta
from nautilus_trader.model.data import OrderBookDeltas
from nautilus_trader.model.data import TradeTick
from nautilus_trader.model.data import bar_aggregation_not_implemented_message
from nautilus_trader.model.enums import AggregationSource
from nautilus_trader.model.enums import AggressorSide
from nautilus_trader.model.enums import BarAggregation
from nautilus_trader.model.enums import BookAction
from nautilus_trader.model.enums import BookType
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import PriceType
from nautilus_trader.model.enums import book_type_to_str
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import TradeId
from nautilus_trader.model.objects import Price
from nautilus_trader.model.objects import Quantity


class BingXDataClient(LiveMarketDataClient):
    """
    BingX 行情用戶端（USDT-M 永續）。
    """

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        client: BingXHttpClient,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
        instrument_provider: BingXInstrumentProvider,
        config: BingXDataClientConfig,
        name: str | None,
    ) -> None:
        super().__init__(
            loop=loop,
            client_id=ClientId(name or BINGX_VENUE.value),
            venue=BINGX_VENUE,
            msgbus=msgbus,
            cache=cache,
            clock=clock,
            instrument_provider=instrument_provider,
        )

        self._http_client = client
        self._instrument_provider = instrument_provider
        self._config = config

        self._trade_tasks: dict[InstrumentId, asyncio.Task] = {}
        self._book_tasks: dict[InstrumentId, asyncio.Task] = {}
        self._bar_tasks: dict[BarType, asyncio.Task] = {}
        self._update_instruments_task: asyncio.Task | None = None

        self._last_trade_ts: dict[InstrumentId, int] = {}
        self._last_bar_ts: dict[BarType, int] = {}

        self._log.info(f"{config.base_url_http=}", LogColor.BLUE)
        self._log.info(f"{config.http_timeout_secs=}", LogColor.BLUE)
        self._log.info(f"{config.recv_window_ms=}", LogColor.BLUE)
        self._log.info(f"{config.depth_limit=}", LogColor.BLUE)

    @property
    def instrument_provider(self) -> BingXInstrumentProvider:
        return self._instrument_provider

    async def _connect(self) -> None:
        await self._instrument_provider.initialize()
        self._send_all_instruments_to_data_engine()

        if self._config.update_instruments_interval_mins:
            self._update_instruments_task = self.create_task(
                self._update_instruments(self._config.update_instruments_interval_mins),
            )

    async def _disconnect(self) -> None:
        if self._update_instruments_task:
            self._update_instruments_task.cancel()
            self._update_instruments_task = None

        await cancel_tasks_with_timeout(
            set(self._trade_tasks.values())
            | set(self._book_tasks.values())
            | set(self._bar_tasks.values()),
            self._log,
            timeout_secs=DEFAULT_FUTURE_CANCELLATION_TIMEOUT,
        )

        self._trade_tasks.clear()
        self._book_tasks.clear()
        self._bar_tasks.clear()

        await self._http_client.close()

    def _send_all_instruments_to_data_engine(self) -> None:
        for currency in self._instrument_provider.currencies().values():
            self._cache.add_currency(currency)

        for instrument in self._instrument_provider.get_all().values():
            self._handle_data(instrument)

    async def _update_instruments(self, interval_mins: int) -> None:
        while True:
            try:
                await asyncio.sleep(interval_mins * 60)
                await self._instrument_provider.initialize(reload=True)
                self._send_all_instruments_to_data_engine()
            except asyncio.CancelledError:
                return
            except Exception as e:
                self._log.error(f"更新商品失敗: {e}")

    async def _subscribe_order_book_deltas(self, command: SubscribeOrderBook) -> None:
        if command.book_type != BookType.L2_MBP:
            self._log.warning(
                f"BingX 不支援 {book_type_to_str(command.book_type)}，略過訂閱",
            )
            return

        if command.instrument_id in self._book_tasks:
            return

        task = self.create_task(self._poll_order_book(command.instrument_id))
        self._book_tasks[command.instrument_id] = task

    async def _unsubscribe_order_book_deltas(self, command: UnsubscribeOrderBook) -> None:
        task = self._book_tasks.pop(command.instrument_id, None)
        if task:
            task.cancel()

    async def _subscribe_trade_ticks(self, command: SubscribeTradeTicks) -> None:
        if command.instrument_id in self._trade_tasks:
            return

        task = self.create_task(self._poll_trades(command.instrument_id))
        self._trade_tasks[command.instrument_id] = task

    async def _unsubscribe_trade_ticks(self, command: UnsubscribeTradeTicks) -> None:
        task = self._trade_tasks.pop(command.instrument_id, None)
        if task:
            task.cancel()

    async def _subscribe_quote_ticks(self, command: SubscribeQuoteTicks) -> None:
        self._log.warning("BingX 尚未實作 QuoteTicks 訂閱")

    async def _unsubscribe_quote_ticks(self, command: UnsubscribeQuoteTicks) -> None:
        self._log.warning("BingX 尚未實作 QuoteTicks 取消訂閱")

    async def _subscribe_bars(self, command: SubscribeBars) -> None:
        interval = self._bar_interval_from_bar_type(command.bar_type)
        if interval is None:
            self._log.error(bar_aggregation_not_implemented_message(command.bar_type))
            return

        if command.bar_type in self._bar_tasks:
            return

        task = self.create_task(self._poll_bars(command.bar_type, interval))
        self._bar_tasks[command.bar_type] = task

    async def _unsubscribe_bars(self, command: UnsubscribeBars) -> None:
        task = self._bar_tasks.pop(command.bar_type, None)
        if task:
            task.cancel()

    async def _request_order_book_snapshot(self, request: RequestOrderBookSnapshot) -> None:
        snapshot = await self._fetch_order_book_snapshot(request.instrument_id)
        if snapshot is None:
            self._log.warning(f"無法取得深度快照 {request.instrument_id}")
            return
        self._handle_data(snapshot)

    async def _request_trade_ticks(self, request: RequestTradeTicks) -> None:
        self._log.warning("BingX 不支援歷史成交請求，請改用訂閱")

    async def _request_quote_ticks(self, request: RequestQuoteTicks) -> None:
        self._log.warning("BingX 不支援歷史報價請求")

    async def _request_bars(self, request: RequestBars) -> None:
        interval = self._bar_interval_from_bar_type(request.bar_type)
        if interval is None:
            self._log.error(bar_aggregation_not_implemented_message(request.bar_type))
            return

        params: dict[str, Any] = {
            "symbol": request.bar_type.instrument_id.symbol.value,
            "interval": interval,
            "limit": request.limit or 500,
        }

        if request.start is not None:
            params["startTime"] = int(request.start.value // 1_000_000)
        if request.end is not None:
            params["endTime"] = int(request.end.value // 1_000_000)

        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/quote/klines",
            params=params,
            auth=False,
        )

        bars = []
        ts_init = self._clock.timestamp_ns()
        for item in data:
            ts_event = millis_to_nanos(int(item["time"]))
            bar = Bar(
                bar_type=request.bar_type,
                open=Price.from_str(str(item["open"])),
                high=Price.from_str(str(item["high"])),
                low=Price.from_str(str(item["low"])),
                close=Price.from_str(str(item["close"])),
                volume=Quantity.from_str(str(item["volume"])),
                ts_event=ts_event,
                ts_init=ts_init,
            )
            bars.append(bar)

        self._handle_bars(
            request.bar_type,
            bars,
            request.id,
            request.start,
            request.end,
            request.params,
        )

    async def _request_instrument(self, request: RequestInstrument) -> None:
        instrument = self._instrument_provider.find(request.instrument_id)
        if instrument:
            self._handle_data(instrument)
        else:
            self._log.warning(f"找不到商品 {request.instrument_id}")

    async def _request_instruments(self, request: RequestInstruments) -> None:
        for instrument in self._instrument_provider.get_all().values():
            self._handle_data(instrument)

    def _bar_interval_from_bar_type(self, bar_type: BarType) -> str | None:
        if bar_type.aggregation_source != AggregationSource.EXTERNAL:
            return None
        if bar_type.spec.price_type != PriceType.LAST:
            return None

        key = (bar_type.spec.aggregation, bar_type.spec.step)
        mapping = {
            (BarAggregation.MINUTE, 1): "1m",
            (BarAggregation.MINUTE, 3): "3m",
            (BarAggregation.MINUTE, 5): "5m",
            (BarAggregation.MINUTE, 15): "15m",
            (BarAggregation.MINUTE, 30): "30m",
            (BarAggregation.HOUR, 1): "1h",
            (BarAggregation.HOUR, 2): "2h",
            (BarAggregation.HOUR, 4): "4h",
            (BarAggregation.HOUR, 6): "6h",
            (BarAggregation.HOUR, 8): "8h",
            (BarAggregation.HOUR, 12): "12h",
            (BarAggregation.DAY, 1): "1d",
            (BarAggregation.DAY, 3): "3d",
            (BarAggregation.WEEK, 1): "1w",
            (BarAggregation.MONTH, 1): "1M",
        }
        return mapping.get(key)

    async def _fetch_order_book_snapshot(
        self,
        instrument_id: InstrumentId,
    ) -> OrderBookDeltas | None:
        params = {
            "symbol": instrument_id.symbol.value,
            "limit": self._config.depth_limit,
        }
        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/quote/depth",
            params=params,
            auth=False,
        )

        ts_event = millis_to_nanos(int(data.get("T", 0)))
        ts_init = self._clock.timestamp_ns()
        sequence = int(data.get("T", 0))

        bids = data.get("bids", [])
        asks = data.get("asks", [])

        deltas = [OrderBookDelta.clear(instrument_id, sequence, ts_event, ts_init)]

        for price_str, qty_str in bids:
            order = BookOrder(
                OrderSide.BUY,
                Price.from_str(str(price_str)),
                Quantity.from_str(str(qty_str)),
                0,
            )
            deltas.append(
                OrderBookDelta(
                    instrument_id,
                    BookAction.ADD,
                    order,
                    flags=0,
                    sequence=sequence,
                    ts_event=ts_event,
                    ts_init=ts_init,
                ),
            )

        for price_str, qty_str in asks:
            order = BookOrder(
                OrderSide.SELL,
                Price.from_str(str(price_str)),
                Quantity.from_str(str(qty_str)),
                0,
            )
            deltas.append(
                OrderBookDelta(
                    instrument_id,
                    BookAction.ADD,
                    order,
                    flags=0,
                    sequence=sequence,
                    ts_event=ts_event,
                    ts_init=ts_init,
                ),
            )

        return OrderBookDeltas(instrument_id=instrument_id, deltas=deltas)

    async def _poll_order_book(self, instrument_id: InstrumentId) -> None:
        interval = self._config.depth_poll_interval_ms / 1000
        while True:
            try:
                snapshot = await self._fetch_order_book_snapshot(instrument_id)
                if snapshot is not None:
                    self._handle_data(snapshot)
            except asyncio.CancelledError:
                return
            except Exception as e:
                self._log.error(f"深度輪詢失敗 {instrument_id}: {e}")
            await asyncio.sleep(interval)

    async def _poll_trades(self, instrument_id: InstrumentId) -> None:
        interval = self._config.trade_poll_interval_ms / 1000
        last_ts = self._last_trade_ts.get(instrument_id, 0)

        while True:
            try:
                params = {
                    "symbol": instrument_id.symbol.value,
                    "limit": self._config.trade_limit,
                }
                data = await self._http_client.request(
                    method="GET",
                    path="/openApi/swap/v2/quote/trades",
                    params=params,
                    auth=False,
                )

                items = sorted(data, key=lambda x: int(x.get("time", 0)))
                for item in items:
                    ts_ms = int(item["time"])
                    if ts_ms <= last_ts:
                        continue
                    last_ts = ts_ms
                    ts_event = millis_to_nanos(ts_ms)
                    trade_id = TradeId(
                        f"{ts_ms}-{item.get('price')}-{item.get('qty')}"
                    )
                    tick = TradeTick(
                        instrument_id=instrument_id,
                        price=Price.from_str(str(item["price"])),
                        size=Quantity.from_str(str(item["qty"])),
                        aggressor_side=(
                            AggressorSide.SELLER
                            if item.get("isBuyerMaker")
                            else AggressorSide.BUYER
                        ),
                        trade_id=trade_id,
                        ts_event=ts_event,
                        ts_init=self._clock.timestamp_ns(),
                    )
                    self._handle_data(tick)

                self._last_trade_ts[instrument_id] = last_ts
            except asyncio.CancelledError:
                return
            except Exception as e:
                self._log.error(f"成交輪詢失敗 {instrument_id}: {e}")

            await asyncio.sleep(interval)

    async def _poll_bars(self, bar_type: BarType, interval: str) -> None:
        sleep_secs = self._config.bar_poll_interval_ms / 1000
        last_ts = self._last_bar_ts.get(bar_type, 0)

        while True:
            try:
                params = {
                    "symbol": bar_type.instrument_id.symbol.value,
                    "interval": interval,
                    "limit": 500,
                }
                data = await self._http_client.request(
                    method="GET",
                    path="/openApi/swap/v2/quote/klines",
                    params=params,
                    auth=False,
                )

                for item in data:
                    ts_ms = int(item["time"])
                    if ts_ms <= last_ts:
                        continue
                    last_ts = ts_ms
                    ts_event = millis_to_nanos(ts_ms)
                    bar = Bar(
                        bar_type=bar_type,
                        open=Price.from_str(str(item["open"])),
                        high=Price.from_str(str(item["high"])),
                        low=Price.from_str(str(item["low"])),
                        close=Price.from_str(str(item["close"])),
                        volume=Quantity.from_str(str(item["volume"])),
                        ts_event=ts_event,
                        ts_init=self._clock.timestamp_ns(),
                    )
                    self._handle_data(bar)

                self._last_bar_ts[bar_type] = last_ts
            except asyncio.CancelledError:
                return
            except Exception as e:
                self._log.error(f"K 線輪詢失敗 {bar_type}: {e}")

            await asyncio.sleep(sleep_secs)
