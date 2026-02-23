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
from decimal import Decimal
from typing import Any

from nautilus_trader.adapters.bingx.config import BingXExecClientConfig
from nautilus_trader.adapters.bingx.constants import BINGX_VENUE
from nautilus_trader.adapters.bingx.http.client import BingXHttpClient
from nautilus_trader.adapters.bingx.providers import BingXInstrumentProvider
from nautilus_trader.cache.cache import Cache
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.component import MessageBus
from nautilus_trader.common.enums import LogColor
from nautilus_trader.execution.messages import BatchCancelOrders
from nautilus_trader.execution.messages import CancelAllOrders
from nautilus_trader.execution.messages import CancelOrder
from nautilus_trader.execution.messages import GenerateFillReports
from nautilus_trader.execution.messages import GenerateOrderStatusReport
from nautilus_trader.execution.messages import GenerateOrderStatusReports
from nautilus_trader.execution.messages import GeneratePositionStatusReports
from nautilus_trader.execution.messages import ModifyOrder
from nautilus_trader.execution.messages import QueryAccount
from nautilus_trader.execution.messages import SubmitOrder
from nautilus_trader.execution.messages import SubmitOrderList
from nautilus_trader.execution.reports import FillReport
from nautilus_trader.execution.reports import OrderStatusReport
from nautilus_trader.execution.reports import PositionStatusReport
from nautilus_trader.live.execution_client import LiveExecutionClient
from nautilus_trader.model.enums import AccountType
from nautilus_trader.model.enums import LiquiditySide
from nautilus_trader.model.enums import OmsType
from nautilus_trader.model.enums import OrderSide
from nautilus_trader.model.enums import OrderStatus
from nautilus_trader.model.enums import OrderType
from nautilus_trader.model.enums import PositionSide
from nautilus_trader.model.enums import TimeInForce
from nautilus_trader.model.identifiers import AccountId
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.identifiers import ClientOrderId
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import PositionId
from nautilus_trader.model.identifiers import TradeId
from nautilus_trader.model.identifiers import VenueOrderId
from nautilus_trader.model.objects import AccountBalance
from nautilus_trader.model.objects import Money
from nautilus_trader.model.objects import Price
from nautilus_trader.model.objects import Quantity
from nautilus_trader.model.orders import Order
from nautilus_trader.core.uuid import UUID4


class BingXExecutionClient(LiveExecutionClient):
    """
    BingX 交易用戶端（USDT-M 永續）。
    """

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        client: BingXHttpClient,
        msgbus: MessageBus,
        cache: Cache,
        clock: LiveClock,
        instrument_provider: BingXInstrumentProvider,
        config: BingXExecClientConfig,
        name: str | None,
    ) -> None:
        super().__init__(
            loop=loop,
            client_id=ClientId(name or BINGX_VENUE.value),
            venue=BINGX_VENUE,
            oms_type=OmsType.NETTING,
            instrument_provider=instrument_provider,
            account_type=AccountType.MARGIN,
            base_currency=None,
            msgbus=msgbus,
            cache=cache,
            clock=clock,
        )

        self._http_client = client
        self._instrument_provider = instrument_provider
        self._config = config

        account_id = AccountId(f"{name or BINGX_VENUE.value}-USDTM")
        self._set_account_id(account_id)

        self._log.info(f"{config.base_url_http=}", LogColor.BLUE)
        self._log.info(f"{config.http_timeout_secs=}", LogColor.BLUE)
        self._log.info(f"{config.recv_window_ms=}", LogColor.BLUE)
        self._log.info(f"{config.default_position_side=}", LogColor.BLUE)
        self._log.info(f"{config.trading_unit=}", LogColor.BLUE)

    async def _connect(self) -> None:
        await self._instrument_provider.initialize()
        await self._update_account_state()
        await self._await_account_registered()

        self._log.info("BingX 交易連線完成", LogColor.GREEN)

    async def _disconnect(self) -> None:
        await self._http_client.close()

    async def _update_account_state(self) -> None:
        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/user/balance",
            auth=True,
        )

        balances: list[AccountBalance] = []
        items = data if isinstance(data, list) else [data]

        for item in items:
            asset = str(item.get("asset", "USDT"))
            total_str = str(item.get("balance", "0"))
            free_str = str(item.get("availableMargin", total_str))

            total = Money.from_str(f"{total_str} {asset}")
            free = Money.from_str(f"{free_str} {asset}")
            locked_amount = max(total.as_decimal() - free.as_decimal(), Decimal(0))
            locked = Money.from_str(f"{locked_amount} {asset}")

            balances.append(
                AccountBalance(
                    total=total,
                    locked=locked,
                    free=free,
                ),
            )

        self.generate_account_state(
            balances=balances,
            margins=[],
            reported=True,
            ts_event=self._clock.timestamp_ns(),
        )

    async def generate_order_status_report(
        self,
        command: GenerateOrderStatusReport,
    ) -> OrderStatusReport | None:
        if command.instrument_id is None:
            self._log.error("缺少 instrument_id，無法查詢訂單")
            return None

        params: dict[str, Any] = {
            "symbol": command.instrument_id.symbol.value,
        }
        if command.venue_order_id:
            params["orderId"] = int(command.venue_order_id.value)
        if command.client_order_id:
            params["clientOrderId"] = command.client_order_id.value

        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/trade/order",
            params=params,
            auth=True,
        )

        report = self._parse_order_status_report(data, command.instrument_id)
        return report

    async def generate_order_status_reports(
        self,
        command: GenerateOrderStatusReports,
    ) -> list[OrderStatusReport]:
        if command.instrument_id is None:
            self._log.warning("BingX 需要指定 instrument_id 才能查詢掛單")
            return []

        params: dict[str, Any] = {
            "symbol": command.instrument_id.symbol.value,
        }

        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/trade/openOrders",
            params=params,
            auth=True,
        )

        reports: list[OrderStatusReport] = []
        for item in data:
            report = self._parse_order_status_report(item, command.instrument_id)
            reports.append(report)

        return reports

    async def generate_fill_reports(
        self,
        command: GenerateFillReports,
    ) -> list[FillReport]:
        if command.instrument_id is None:
            self._log.warning("BingX 需要指定 instrument_id 才能查詢成交")
            return []

        start_ts = int(command.start.value // 1_000_000) if command.start else 0
        end_ts = int(command.end.value // 1_000_000) if command.end else 0

        params = {
            "symbol": command.instrument_id.symbol.value,
            "tradingUnit": self._config.trading_unit,
            "startTs": start_ts,
            "endTs": end_ts,
        }

        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/trade/allFillOrders",
            params=params,
            auth=True,
        )

        reports: list[FillReport] = []
        for item in data:
            venue_order_id = VenueOrderId(str(item.get("orderId")))
            trade_id = TradeId(f"{item.get('orderId')}-{item.get('filledTime', '')}")
            last_qty = Quantity.from_str(str(item.get("volume", "0")))
            last_px = Price.from_str(str(item.get("price", "0")))
            commission = Money.from_str(
                f"{item.get('commission', '0')} {item.get('currency', 'USDT')}"
            )

            reports.append(
                FillReport(
                    account_id=self.account_id,
                    instrument_id=command.instrument_id,
                    venue_order_id=venue_order_id,
                    trade_id=trade_id,
                    order_side=OrderSide.NO_ORDER_SIDE,
                    last_qty=last_qty,
                    last_px=last_px,
                    commission=commission,
                    liquidity_side=LiquiditySide.NO_LIQUIDITY_SIDE,
                    report_id=UUID4(),
                    ts_event=self._clock.timestamp_ns(),
                    ts_init=self._clock.timestamp_ns(),
                ),
            )

        return reports

    async def generate_position_status_reports(
        self,
        command: GeneratePositionStatusReports,
    ) -> list[PositionStatusReport]:
        params: dict[str, Any] = {}
        if command.instrument_id:
            params["symbol"] = command.instrument_id.symbol.value

        data = await self._http_client.request(
            method="GET",
            path="/openApi/swap/v2/user/positions",
            params=params,
            auth=True,
        )

        reports: list[PositionStatusReport] = []
        items = data if isinstance(data, list) else [data]

        for item in items:
            symbol = str(item.get("symbol"))
            instrument_id = InstrumentId.from_str(f"{symbol}.{BINGX_VENUE.value}")

            position_side_str = str(item.get("positionSide", "LONG"))
            position_side = (
                PositionSide.LONG if position_side_str == "LONG" else PositionSide.SHORT
            )

            qty_str = str(item.get("positionAmt", "0"))
            qty = Quantity.from_str(str(abs(Decimal(qty_str))))
            avg_px = Decimal(str(item.get("avgPrice", "0")))

            venue_position_id = None
            if item.get("positionId"):
                venue_position_id = PositionId(str(item.get("positionId")))

            reports.append(
                PositionStatusReport(
                    account_id=self.account_id,
                    instrument_id=instrument_id,
                    position_side=position_side,
                    quantity=qty,
                    report_id=UUID4(),
                    ts_last=self._clock.timestamp_ns(),
                    ts_init=self._clock.timestamp_ns(),
                    venue_position_id=venue_position_id,
                    avg_px_open=avg_px if avg_px > 0 else None,
                ),
            )

        return reports

    async def _submit_order(self, command: SubmitOrder) -> None:
        order = command.order

        if order.is_closed:
            self._log.warning(f"無法送出已關閉訂單 {order}")
            return

        if order.order_type not in (OrderType.MARKET, OrderType.LIMIT):
            self.generate_order_denied(
                strategy_id=order.strategy_id,
                instrument_id=order.instrument_id,
                client_order_id=order.client_order_id,
                reason=f"BingX 不支援 {order.order_type.name}",
                ts_event=self._clock.timestamp_ns(),
            )
            return

        payload: dict[str, Any] = {
            "symbol": order.instrument_id.symbol.value,
            "type": "MARKET" if order.order_type == OrderType.MARKET else "LIMIT",
            "side": "BUY" if order.side == OrderSide.BUY else "SELL",
            "quantity": str(order.quantity),
            "clientOrderID": order.client_order_id.value,
        }

        if order.order_type == OrderType.LIMIT and order.has_price:
            payload["price"] = str(order.price)

        if order.is_post_only:
            payload["timeInForce"] = "PostOnly"
        elif order.time_in_force in (TimeInForce.GTC, TimeInForce.IOC, TimeInForce.FOK):
            payload["timeInForce"] = order.time_in_force.name

        if self._config.default_position_side:
            payload["positionSide"] = self._config.default_position_side

        self.generate_order_submitted(
            strategy_id=order.strategy_id,
            instrument_id=order.instrument_id,
            client_order_id=order.client_order_id,
            ts_event=self._clock.timestamp_ns(),
        )

        try:
            data = await self._http_client.request(
                method="POST",
                path="/openApi/swap/v2/trade/order",
                params=payload,
                auth=True,
            )
            if not data or data.get("orderId") is None:
                raise RuntimeError("BingX 未回傳 orderId")
            venue_order_id = VenueOrderId(str(data.get("orderId")))
            self.generate_order_accepted(
                strategy_id=order.strategy_id,
                instrument_id=order.instrument_id,
                client_order_id=order.client_order_id,
                venue_order_id=venue_order_id,
                ts_event=self._clock.timestamp_ns(),
            )
        except Exception as e:
            self.generate_order_rejected(
                strategy_id=order.strategy_id,
                instrument_id=order.instrument_id,
                client_order_id=order.client_order_id,
                reason=str(e),
                ts_event=self._clock.timestamp_ns(),
            )

    async def _submit_order_list(self, command: SubmitOrderList) -> None:
        for order in command.order_list.orders:
            await self._submit_order(
                SubmitOrder(
                    trader_id=command.trader_id,
                    strategy_id=command.strategy_id,
                    order=order,
                    command_id=command.id,
                    ts_init=command.ts_init,
                ),
            )

    async def _modify_order(self, command: ModifyOrder) -> None:
        self.generate_order_modify_rejected(
            strategy_id=command.strategy_id,
            instrument_id=command.instrument_id,
            client_order_id=command.client_order_id,
            venue_order_id=command.venue_order_id,
            reason="BingX 不支援修改訂單",
            ts_event=self._clock.timestamp_ns(),
        )

    async def _cancel_order(self, command: CancelOrder) -> None:
        order: Order | None = self._cache.order(command.client_order_id)
        if order is None:
            self._log.error(f"找不到訂單 {command.client_order_id!r}")
            return

        payload: dict[str, Any] = {
            "symbol": order.instrument_id.symbol.value,
        }

        if command.venue_order_id:
            payload["orderId"] = int(command.venue_order_id.value)
        else:
            payload["clientOrderId"] = order.client_order_id.value

        try:
            data = await self._http_client.request(
                method="DELETE",
                path="/openApi/swap/v2/trade/order",
                params=payload,
                auth=True,
            )
            venue_order_id = order.venue_order_id
            if data and data.get("orderId") is not None:
                venue_order_id = VenueOrderId(str(data.get("orderId")))
            if venue_order_id is None:
                raise RuntimeError("BingX 未回傳 orderId")
            self.generate_order_canceled(
                strategy_id=order.strategy_id,
                instrument_id=order.instrument_id,
                client_order_id=order.client_order_id,
                venue_order_id=venue_order_id,
                ts_event=self._clock.timestamp_ns(),
            )
        except Exception as e:
            self.generate_order_cancel_rejected(
                strategy_id=order.strategy_id,
                instrument_id=order.instrument_id,
                client_order_id=order.client_order_id,
                venue_order_id=order.venue_order_id,
                reason=str(e),
                ts_event=self._clock.timestamp_ns(),
            )

    async def _cancel_all_orders(self, command: CancelAllOrders) -> None:
        if command.instrument_id is None:
            self._log.warning("BingX 需要指定 instrument_id 才能撤單")
            return

        payload = {
            "symbol": command.instrument_id.symbol.value,
        }

        await self._http_client.request(
            method="DELETE",
            path="/openApi/swap/v2/trade/allOpenOrders",
            params=payload,
            auth=True,
        )

        open_orders = self._cache.orders_open(
            venue=self.venue,
            instrument_id=command.instrument_id,
        )

        for order in open_orders:
            if order.venue_order_id is None:
                continue
            self.generate_order_canceled(
                strategy_id=order.strategy_id,
                instrument_id=order.instrument_id,
                client_order_id=order.client_order_id,
                venue_order_id=order.venue_order_id,
                ts_event=self._clock.timestamp_ns(),
            )

    async def _batch_cancel_orders(self, command: BatchCancelOrders) -> None:
        for cancel in command.cancels:
            await self._cancel_order(
                CancelOrder(
                    trader_id=command.trader_id,
                    strategy_id=cancel.strategy_id,
                    instrument_id=cancel.instrument_id,
                    client_order_id=cancel.client_order_id,
                    venue_order_id=cancel.venue_order_id,
                    command_id=command.id,
                    ts_init=command.ts_init,
                ),
            )

    async def _query_account(self, command: QueryAccount) -> None:
        await self._update_account_state()

    def _parse_order_status_report(
        self,
        data: dict[str, Any],
        instrument_id: InstrumentId,
    ) -> OrderStatusReport:
        order_status = self._map_order_status(str(data.get("status", "NEW")))
        order_type = self._map_order_type(str(data.get("type", "LIMIT")))
        order_side = OrderSide.BUY if str(data.get("side", "BUY")) == "BUY" else OrderSide.SELL

        qty = Quantity.from_str(str(data.get("origQty", "0")))
        filled = Quantity.from_str(str(data.get("executedQty", "0")))
        avg_px = Decimal(str(data.get("avgPrice", "0")))

        venue_order_id = VenueOrderId(str(data.get("orderId")))
        client_order_id = None
        if data.get("clientOrderId"):
            client_order_id = ClientOrderId(str(data.get("clientOrderId")))

        price = None
        if data.get("price") and Decimal(str(data.get("price"))) > 0:
            price = Price.from_str(str(data.get("price")))

        ts_ms = int(data.get("updateTime", data.get("time", 0)))
        ts = ts_ms * 1_000_000

        return OrderStatusReport(
            account_id=self.account_id,
            instrument_id=instrument_id,
            venue_order_id=venue_order_id,
            order_side=order_side,
            order_type=order_type,
            time_in_force=TimeInForce.GTC,
            order_status=order_status,
            quantity=qty,
            filled_qty=filled,
            report_id=UUID4(),
            ts_accepted=ts,
            ts_last=ts,
            ts_init=self._clock.timestamp_ns(),
            client_order_id=client_order_id,
            avg_px=avg_px if avg_px > 0 else None,
            price=price,
        )

    @staticmethod
    def _map_order_status(status: str) -> OrderStatus:
        mapping = {
            "NEW": OrderStatus.ACCEPTED,
            "PARTIALLY_FILLED": OrderStatus.PARTIALLY_FILLED,
            "FILLED": OrderStatus.FILLED,
            "CANCELED": OrderStatus.CANCELED,
            "EXPIRED": OrderStatus.EXPIRED,
        }
        return mapping.get(status, OrderStatus.REJECTED)

    @staticmethod
    def _map_order_type(order_type: str) -> OrderType:
        mapping = {
            "LIMIT": OrderType.LIMIT,
            "MARKET": OrderType.MARKET,
            "STOP_MARKET": OrderType.STOP_MARKET,
            "TAKE_PROFIT_MARKET": OrderType.TAKE_PROFIT_MARKET,
            "STOP": OrderType.STOP_LIMIT,
            "TAKE_PROFIT": OrderType.TAKE_PROFIT_LIMIT,
            "TRIGGER_LIMIT": OrderType.STOP_LIMIT,
            "TRIGGER_MARKET": OrderType.STOP_MARKET,
        }
        return mapping.get(order_type, OrderType.LIMIT)
