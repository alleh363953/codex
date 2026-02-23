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

from decimal import Decimal

from nautilus_trader.adapters.bingx import BINGX
from nautilus_trader.adapters.bingx import BingXDataClientConfig
from nautilus_trader.adapters.bingx import BingXExecClientConfig
from nautilus_trader.adapters.bingx import BingXLiveDataClientFactory
from nautilus_trader.adapters.bingx import BingXLiveExecClientFactory
from nautilus_trader.config import CacheConfig
from nautilus_trader.config import InstrumentProviderConfig
from nautilus_trader.config import LiveDataEngineConfig
from nautilus_trader.config import LiveExecEngineConfig
from nautilus_trader.config import LoggingConfig
from nautilus_trader.config import TradingNodeConfig
from nautilus_trader.live.node import TradingNode
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.identifiers import InstrumentId
from nautilus_trader.model.identifiers import TraderId
from nautilus_trader.test_kit.strategies.tester_exec import ExecTester
from nautilus_trader.test_kit.strategies.tester_exec import ExecTesterConfig


symbol = "BTC-USDT"
instrument_id = InstrumentId.from_str(f"{symbol}.{BINGX}")
order_qty = Decimal("0.001")

config_node = TradingNodeConfig(
    trader_id=TraderId("TESTER-001"),
    logging=LoggingConfig(
        log_level="INFO",
        log_colors=True,
        use_pyo3=False,
    ),
    data_engine=LiveDataEngineConfig(
        external_clients=[ClientId(BINGX)],
    ),
    exec_engine=LiveExecEngineConfig(
        reconciliation=True,
        open_check_interval_secs=5.0,
        open_check_open_only=False,
        purge_closed_orders_interval_mins=1,
        purge_closed_orders_buffer_mins=0,
        purge_closed_positions_interval_mins=1,
        purge_closed_positions_buffer_mins=0,
        purge_account_events_interval_mins=1,
        purge_account_events_lookback_mins=0,
        purge_from_database=False,
        graceful_shutdown_on_exception=True,
    ),
    cache=CacheConfig(
        timestamps_as_iso8601=True,
        flush_on_start=False,
    ),
    data_clients={
        BINGX: BingXDataClientConfig(
            base_url_http="https://open-api.bingx.com",
            instrument_provider=InstrumentProviderConfig(
                load_ids=frozenset([instrument_id]),
            ),
            trade_poll_interval_ms=500,
            depth_poll_interval_ms=500,
            bar_poll_interval_ms=1000,
        ),
    },
    exec_clients={
        BINGX: BingXExecClientConfig(
            api_key=None,
            api_secret=None,
            base_url_http="https://open-api.bingx.com",
            instrument_provider=InstrumentProviderConfig(
                load_ids=frozenset([instrument_id]),
            ),
            max_retries=3,
            default_position_side=None,
            trading_unit="COIN",
        ),
    },
    timeout_connection=30.0,
    timeout_reconciliation=10.0,
)

strategy_config = ExecTesterConfig(
    instrument_id=instrument_id,
    trade_size=order_qty,
)

node = TradingNode(config=config_node)
node.add_data_client_factory(BINGX, BingXLiveDataClientFactory)
node.add_exec_client_factory(BINGX, BingXLiveExecClientFactory)
node.add_strategy(ExecTester(config=strategy_config))

if __name__ == "__main__":
    node.run()
