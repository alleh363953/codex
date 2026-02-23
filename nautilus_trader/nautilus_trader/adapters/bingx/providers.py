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

from decimal import Decimal
from typing import Any

from nautilus_trader.adapters.bingx.constants import BINGX_VENUE
from nautilus_trader.adapters.bingx.http.client import BingXHttpClient
from nautilus_trader.common.component import LiveClock
from nautilus_trader.common.providers import InstrumentProvider
from nautilus_trader.config import InstrumentProviderConfig
from nautilus_trader.core.correctness import PyCondition
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import Symbol
from nautilus_trader.model.instruments import CryptoPerpetual
from nautilus_trader.model.objects import Currency
from nautilus_trader.model.objects import Price
from nautilus_trader.model.objects import Quantity


class BingXInstrumentProvider(InstrumentProvider):
    """
    BingX 永續合約商品提供者（USDT-M）。
    """

    def __init__(
        self,
        client: BingXHttpClient,
        clock: LiveClock,
        config: InstrumentProviderConfig | None = None,
    ) -> None:
        super().__init__(config=config)
        self._client = client
        self._clock = clock
        self._log_warnings = config.log_warnings if config else True

    async def load_all_async(self, filters: dict | None = None) -> None:
        filters_str = "..." if not filters else f" with filters {filters}..."
        self._log.info(f"載入 BingX 商品{filters_str}")

        contracts: list[dict[str, Any]] = await self._client.request(
            method="GET",
            path="/openApi/swap/v2/quote/contracts",
            auth=False,
        )

        for contract in contracts:
            self._parse_instrument(contract)

        self._log.info(f"已載入 {len(self.get_all())} 個商品")

    async def load_ids_async(
        self,
        instrument_ids: list[InstrumentId],
        filters: dict | None = None,
    ) -> None:
        if not instrument_ids:
            self._log.warning("未提供商品 ID")
            return

        for instrument_id in instrument_ids:
            PyCondition.equal(instrument_id.venue, BINGX_VENUE, "instrument_id.venue", "BINGX")

        await self.load_all_async(filters)

        loaded_ids = {inst.id for inst in self.get_all().values()}
        missing = [str(iid) for iid in instrument_ids if iid not in loaded_ids]
        if missing and self._log_warnings:
            self._log.warning(f"找不到商品: {missing}")

    async def load_async(self, instrument_id: InstrumentId, filters: dict | None = None) -> None:
        PyCondition.equal(instrument_id.venue, BINGX_VENUE, "instrument_id.venue", "BINGX")

        if self.find(instrument_id) is not None:
            return

        await self.load_all_async(filters)

        if self.find(instrument_id) is None and self._log_warnings:
            self._log.warning(f"找不到商品 {instrument_id}")

    def _parse_instrument(self, contract: dict[str, Any]) -> None:
        status = int(contract.get("status", 1))
        if status != 1:
            return

        symbol = str(contract.get("symbol", ""))
        if "-" not in symbol:
            if self._log_warnings:
                self._log.warning(f"無法解析商品符號: {symbol}")
            return

        base_code, quote_code = symbol.split("-", 1)

        base_currency = Currency.from_str(base_code)
        quote_currency = Currency.from_str(quote_code)
        settlement_currency = Currency.from_str(str(contract.get("currency", quote_code)))

        price_precision = int(contract.get("pricePrecision", 0))
        size_precision = int(contract.get("quantityPrecision", 0))

        price_increment = Price.from_str(str(Decimal(10) ** -price_precision))
        size_increment = Quantity.from_str(str(Decimal(10) ** -size_precision))

        min_qty_value = contract.get("tradeMinLimit")
        min_quantity = (
            Quantity(float(min_qty_value), precision=size_precision)
            if min_qty_value is not None
            else None
        )

        fee_rate = contract.get("feeRate")
        maker_fee = Decimal(str(fee_rate)) if fee_rate is not None else Decimal(0)
        taker_fee = maker_fee

        raw_symbol = Symbol(symbol)
        instrument_id = InstrumentId(symbol=Symbol(symbol), venue=BINGX_VENUE)

        ts_event = self._clock.timestamp_ns()
        ts_init = ts_event

        instrument = CryptoPerpetual(
            instrument_id=instrument_id,
            raw_symbol=raw_symbol,
            base_currency=base_currency,
            quote_currency=quote_currency,
            settlement_currency=settlement_currency,
            is_inverse=False,
            price_precision=price_precision,
            size_precision=size_precision,
            price_increment=price_increment,
            size_increment=size_increment,
            ts_event=ts_event,
            ts_init=ts_init,
            min_quantity=min_quantity,
            maker_fee=maker_fee,
            taker_fee=taker_fee,
            info=contract,
        )

        self.add_currency(currency=base_currency)
        self.add_currency(currency=quote_currency)
        self.add_currency(currency=settlement_currency)
        self.add(instrument=instrument)
