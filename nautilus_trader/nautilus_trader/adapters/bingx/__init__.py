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
"""
BingX 交易所整合。
"""

from nautilus_trader.adapters.bingx.config import BingXDataClientConfig
from nautilus_trader.adapters.bingx.config import BingXExecClientConfig
from nautilus_trader.adapters.bingx.constants import BINGX
from nautilus_trader.adapters.bingx.constants import BINGX_CLIENT_ID
from nautilus_trader.adapters.bingx.constants import BINGX_VENUE
from nautilus_trader.adapters.bingx.factories import BingXLiveDataClientFactory
from nautilus_trader.adapters.bingx.factories import BingXLiveExecClientFactory
from nautilus_trader.adapters.bingx.providers import BingXInstrumentProvider


__all__ = [
    "BINGX",
    "BINGX_CLIENT_ID",
    "BINGX_VENUE",
    "BingXDataClientConfig",
    "BingXExecClientConfig",
    "BingXInstrumentProvider",
    "BingXLiveDataClientFactory",
    "BingXLiveExecClientFactory",
]
