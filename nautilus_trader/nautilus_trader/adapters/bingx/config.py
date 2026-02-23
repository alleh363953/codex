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

from nautilus_trader.common.config import PositiveInt
from nautilus_trader.config import LiveDataClientConfig
from nautilus_trader.config import LiveExecClientConfig


class BingXDataClientConfig(LiveDataClientConfig, frozen=True):
    """
    BingX 行情用戶端設定。

    參數
    ----
    base_url_http : str, optional
        HTTP API 自訂端點。
    base_url_ws : str, optional
        WebSocket API 自訂端點（目前僅量測延遲使用）。
    http_timeout_secs : PositiveInt, default 10
        HTTP 請求逾時（秒）。
    recv_window_ms : PositiveInt, default 5000
        請求有效時間窗口（毫秒）。
    update_instruments_interval_mins : PositiveInt or None, default 60
        重新載入商品資訊的間隔（分鐘）。
    trade_poll_interval_ms : PositiveInt, default 500
        成交輪詢間隔（毫秒）。
    depth_poll_interval_ms : PositiveInt, default 500
        深度輪詢間隔（毫秒）。
    bar_poll_interval_ms : PositiveInt, default 1000
        K 線輪詢間隔（毫秒）。
    depth_limit : PositiveInt, default 20
        深度檔數，支援 5/10/20/50/100/500/1000。
    trade_limit : PositiveInt, default 500
        成交筆數上限（最大 1000）。

    """

    base_url_http: str | None = None
    base_url_ws: str | None = None
    http_timeout_secs: PositiveInt = 10
    recv_window_ms: PositiveInt = 5000
    update_instruments_interval_mins: PositiveInt | None = 60
    trade_poll_interval_ms: PositiveInt = 500
    depth_poll_interval_ms: PositiveInt = 500
    bar_poll_interval_ms: PositiveInt = 1000
    depth_limit: PositiveInt = 20
    trade_limit: PositiveInt = 500


class BingXExecClientConfig(LiveExecClientConfig, frozen=True):
    """
    BingX 交易用戶端設定。

    參數
    ----
    api_key : str, optional
        API Key。
    api_secret : str, optional
        API Secret。
    base_url_http : str, optional
        HTTP API 自訂端點。
    base_url_ws : str, optional
        WebSocket API 自訂端點（目前僅量測延遲使用）。
    http_timeout_secs : PositiveInt, default 10
        HTTP 請求逾時（秒）。
    recv_window_ms : PositiveInt, default 5000
        請求有效時間窗口（毫秒）。
    max_retries : PositiveInt, optional
        重試次數上限。
    retry_delay_initial_ms : PositiveInt, optional
        初始重試延遲（毫秒）。
    retry_delay_max_ms : PositiveInt, optional
        最大重試延遲（毫秒）。
    default_position_side : str | None, default None
        預設持倉方向（LONG/SHORT）。若為 None，則不傳 positionSide。
    trading_unit : str, default "COIN"
        成交回報的交易單位參數（COIN 或 CONT）。

    """

    api_key: str | None = None
    api_secret: str | None = None
    base_url_http: str | None = None
    base_url_ws: str | None = None
    http_timeout_secs: PositiveInt = 10
    recv_window_ms: PositiveInt = 5000
    max_retries: PositiveInt | None = None
    retry_delay_initial_ms: PositiveInt | None = None
    retry_delay_max_ms: PositiveInt | None = None
    default_position_side: str | None = None
    trading_unit: str = "COIN"
