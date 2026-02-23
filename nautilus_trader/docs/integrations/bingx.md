# BingX

BingX 為中心化加密貨幣交易所。本整合提供 USDT-M 永續合約的行情與交易功能。

## 功能範圍

- 行情：成交、深度、K 線（輪詢）
- 交易：下單、撤單、查詢掛單、查詢成交、查詢持倉、查詢資產

## 元件

- `BingXHttpClient`: HTTP API 連線。
- `BingXInstrumentProvider`: 商品載入與解析。
- `BingXDataClient`: 行情訂閱（輪詢）。
- `BingXExecutionClient`: 交易與帳戶查詢。
- `BingXLiveDataClientFactory`: 行情工廠（供節點建構器使用）。
- `BingXLiveExecClientFactory`: 交易工廠（供節點建構器使用）。

## 設定範例

```python
from nautilus_trader.adapters.bingx import BingXDataClientConfig
from nautilus_trader.adapters.bingx import BingXExecClientConfig

bingx_data_config = BingXDataClientConfig(
    base_url_http="https://open-api.bingx.com",
    trade_poll_interval_ms=500,
    depth_poll_interval_ms=500,
    bar_poll_interval_ms=1000,
)

bingx_exec_config = BingXExecClientConfig(
    api_key="YOUR_KEY",
    api_secret="YOUR_SECRET",
    default_position_side=None,
    trading_unit="COIN",
)
```

## 注意事項

- BingX 行情目前以輪詢實作，請依需求調整輪詢間隔。
- 交易 API 的 `positionSide` 預設不傳，若要固定 LONG/SHORT 請在設定中指定。
- 查詢成交需要指定 `instrument_id`。
