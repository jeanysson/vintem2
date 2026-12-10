import asyncio
from decimal import Decimal

import httpx
import pytest
import respx

from aqhf.exchange.binance import BinanceAPIError, BinanceFutures, client_order_id
from aqhf.exchange.filters import SymbolFilters

INFO = {"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL", "quoteAsset": "USDT", "onboardDate": 0,
        "filters": [{"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                    {"filterType": "LOT_SIZE", "stepSize": "0.001", "minQty": "0.001", "maxQty": "1000"},
                    {"filterType": "MARKET_LOT_SIZE", "stepSize": "0.001", "maxQty": "120"},
                    {"filterType": "MIN_NOTIONAL", "notional": "100"}]}


def run(coro):
    return asyncio.run(coro)


def test_signature_matches_binance_documentation_example():
    c = BinanceFutures("k", "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j")
    qs = c.sign({"symbol": "LTCBTC", "side": "BUY", "type": "LIMIT", "timeInForce": "GTC", "quantity": 1,
                 "price": 0.1, "recvWindow": 5000, "timestamp": 1499827319559})
    assert qs.endswith("signature=c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71")


def test_client_order_id_deterministic_and_valid():
    a, b = client_order_id("dec-1", "entry"), client_order_id("dec-1", "entry")
    assert a == b and len(a) <= 36 and a != client_order_id("dec-1", "stop")


def test_filters_rounding_decimal():
    f = SymbolFilters.from_exchange_info(INFO)
    assert f.round_price(65000.07) == Decimal("65000.1")
    assert f.round_price(65000.07, "down") == Decimal("65000.0")
    assert f.round_qty(0.12345) == Decimal("0.123")
    assert f.round_qty(500, market=True) == Decimal("120")
    ok, why = f.valid_qty(Decimal("0.001"), 65000)
    assert not ok and "minNotional" in why


@respx.mock
def test_klines_parsing():
    respx.get(url__regex=r".*/fapi/v1/klines.*").mock(return_value=httpx.Response(200, json=[
        [1700000000000, "1", "2", "0.5", "1.5", "10", 1700000899999, "15", 5, "4", "6", "0"]]))
    c = BinanceFutures(testnet=True)
    df = run(c.klines("BTCUSDT", "15m"))
    assert df["close"].iloc[0] == 1.5 and str(df.index.tz) == "UTC"


@respx.mock
def test_retry_on_rate_limit(monkeypatch):
    async def nosleep(*_):
        return None
    monkeypatch.setattr(asyncio, "sleep", nosleep)
    route = respx.get(url__regex=r".*/fapi/v1/time.*").mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "1"}), httpx.Response(200, json={"serverTime": 1})])
    c = BinanceFutures(testnet=True)
    run(c.sync_time())
    assert route.call_count == 2


@respx.mock
def test_api_error_raised():
    respx.get(url__regex=r".*/fapi/v2/account.*").mock(return_value=httpx.Response(401, json={"code": -2015, "msg": "Invalid API-key"}))
    c = BinanceFutures("k", "s", testnet=True)
    with pytest.raises(BinanceAPIError) as e:
        run(c.account())
    assert e.value.code == -2015


@respx.mock
def test_new_order_idempotent_on_timeout():
    respx.post(url__regex=r".*/fapi/v1/order.*").mock(side_effect=httpx.ReadTimeout("timeout"))
    get = respx.get(url__regex=r".*/fapi/v1/order\?.*").mock(return_value=httpx.Response(200, json={"clientOrderId": "x", "status": "FILLED"}))
    c = BinanceFutures("k", "s", testnet=True)
    r = run(c.new_order("BTCUSDT", "BUY", "MARKET", quantity=Decimal("0.01"), client_id="x"))
    assert r["status"] == "FILLED" and get.call_count == 1


def test_testnet_is_default():
    assert "testnet" in BinanceFutures().base_url


def test_no_withdraw_capability():
    names = dir(BinanceFutures)
    assert not any("withdraw" in n.lower() or "transfer" in n.lower() for n in names)
