"""Cliente assíncrono da API oficial Binance USDT-M Futures (REST).

Segurança:
- Credenciais somente via construtor (lidas do ambiente pelo chamador); nunca logadas (repr oculto).
- Assinatura HMAC-SHA256 sobre exatamente a query string enviada.
- Sincronização de relógio com /fapi/v1/time; `recvWindow` configurável.
- Rate limit: acompanha `X-MBX-USED-WEIGHT-1M` e desacelera antes do limite; backoff em 429/418.
- Idempotência: `client_order_id()` determinístico; em timeout de envio, consulta a ordem pelo
  clientOrderId antes de reenviar.
O sistema nunca chama endpoints de saque/transferência — eles não existem neste cliente.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import time
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx
import pandas as pd

log = logging.getLogger("aqhf.binance")

PROD_URL = "https://fapi.binance.com"
TESTNET_URL = "https://testnet.binancefuture.com"
WEIGHT_LIMIT_1M = 2400


class BinanceAPIError(Exception):
    def __init__(self, status: int, code: int | None, msg: str) -> None:
        super().__init__(f"HTTP {status} code={code}: {msg}")
        self.status, self.code, self.msg = status, code, msg


def client_order_id(decision_id: str, leg: str) -> str:
    """ID determinístico e rastreável (≤36 chars, charset permitido pela Binance)."""
    h = hashlib.sha256(f"{decision_id}|{leg}".encode()).hexdigest()[:24]
    return f"aqhf-{leg[:6]}-{h}"[:36]


def _fmt(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, Decimal):
        return format(v.normalize(), "f")
    if isinstance(v, float):
        return format(Decimal(str(v)).normalize(), "f")
    return str(v)


class BinanceFutures:
    def __init__(self, api_key: str | None = None, api_secret: str | None = None, testnet: bool = True,
                 base_url: str | None = None, recv_window: int = 5000, timeout: float = 10.0,
                 transport: httpx.AsyncBaseTransport | None = None, max_retries: int = 3) -> None:
        self._key = api_key
        self._secret = api_secret.encode() if api_secret else None
        self.base_url = base_url or (TESTNET_URL if testnet else PROD_URL)
        self.testnet = testnet
        self.recv_window = recv_window
        self.max_retries = max_retries
        self.time_offset_ms = 0
        self.used_weight = 0
        self._http = httpx.AsyncClient(base_url=self.base_url, timeout=timeout, transport=transport,
                                       headers={"X-MBX-APIKEY": api_key} if api_key else {})

    def __repr__(self) -> str:
        return f"BinanceFutures(base_url={self.base_url!r}, key={'set' if self._key else 'none'})"

    async def close(self) -> None:
        await self._http.aclose()

    # ------------------------------------------------------------------ núcleo
    def sign(self, params: dict[str, Any]) -> str:
        if not self._secret:
            raise RuntimeError("endpoint assinado requer API secret")
        qs = urlencode([(k, _fmt(v)) for k, v in params.items() if v is not None])
        sig = hmac.new(self._secret, qs.encode(), hashlib.sha256).hexdigest()
        return f"{qs}&signature={sig}"

    async def _request(self, method: str, path: str, params: dict[str, Any] | None = None, signed: bool = False) -> Any:
        params = dict(params or {})
        for attempt in range(self.max_retries + 1):
            if self.used_weight > WEIGHT_LIMIT_1M * 0.85:
                await asyncio.sleep(max(1.0, 60 - time.time() % 60))
                self.used_weight = 0
            if signed:
                p = {**params, "recvWindow": self.recv_window, "timestamp": int(time.time() * 1000) + self.time_offset_ms}
                url = f"{path}?{self.sign(p)}"
            else:
                qs = urlencode([(k, _fmt(v)) for k, v in params.items() if v is not None])
                url = f"{path}?{qs}" if qs else path
            try:
                r = await self._http.request(method, url)
            except (httpx.TimeoutException, httpx.TransportError) as e:
                if attempt >= self.max_retries or (method != "GET"):
                    raise  # não reenvia POST/DELETE às cegas: chamador reconcilia por clientOrderId
                await asyncio.sleep(0.5 * 2 ** attempt)
                continue
            w = r.headers.get("X-MBX-USED-WEIGHT-1M") or r.headers.get("x-mbx-used-weight-1m")
            if w:
                self.used_weight = int(w)
            if r.status_code in (429, 418):
                retry = float(r.headers.get("Retry-After", 2 ** (attempt + 1)))
                log.warning("rate limit %s; aguardando %.0fs", r.status_code, retry)
                if attempt >= self.max_retries:
                    raise BinanceAPIError(r.status_code, None, "rate limited")
                await asyncio.sleep(retry)
                continue
            if r.status_code >= 500 and method == "GET" and attempt < self.max_retries:
                await asyncio.sleep(0.5 * 2 ** attempt)
                continue
            data = r.json() if r.content else None
            if r.status_code >= 400:
                code = data.get("code") if isinstance(data, dict) else None
                msg = data.get("msg") if isinstance(data, dict) else r.text
                if code == -1021 and attempt < self.max_retries:   # timestamp fora da janela
                    await self.sync_time()
                    continue
                raise BinanceAPIError(r.status_code, code, msg)
            return data
        raise BinanceAPIError(0, None, "retries esgotados")

    async def sync_time(self) -> int:
        t0 = int(time.time() * 1000)
        srv = (await self._request("GET", "/fapi/v1/time"))["serverTime"]
        t1 = int(time.time() * 1000)
        self.time_offset_ms = srv - (t0 + t1) // 2
        return self.time_offset_ms

    # ------------------------------------------------------------------ mercado (público)
    async def exchange_info(self) -> dict:
        return await self._request("GET", "/fapi/v1/exchangeInfo")

    async def klines(self, symbol: str, interval: str, start_ms: int | None = None, end_ms: int | None = None,
                     limit: int = 1500) -> pd.DataFrame:
        raw = await self._request("GET", "/fapi/v1/klines", {"symbol": symbol, "interval": interval,
                                                             "startTime": start_ms, "endTime": end_ms, "limit": limit})
        return klines_to_frame(raw)

    async def ticker_24h(self) -> list[dict]:
        return await self._request("GET", "/fapi/v1/ticker/24hr")

    async def book_tickers(self) -> list[dict]:
        return await self._request("GET", "/fapi/v1/ticker/bookTicker")

    async def depth(self, symbol: str, limit: int = 100) -> dict:
        return await self._request("GET", "/fapi/v1/depth", {"symbol": symbol, "limit": limit})

    async def premium_index(self, symbol: str | None = None) -> Any:
        return await self._request("GET", "/fapi/v1/premiumIndex", {"symbol": symbol})

    async def funding_history(self, symbol: str, start_ms: int | None = None, end_ms: int | None = None, limit: int = 1000) -> pd.Series:
        raw = await self._request("GET", "/fapi/v1/fundingRate", {"symbol": symbol, "startTime": start_ms, "endTime": end_ms, "limit": limit})
        if not raw:
            return pd.Series(dtype=float)
        idx = pd.to_datetime([int(x["fundingTime"]) for x in raw], unit="ms", utc=True).floor("min")
        return pd.Series([float(x["fundingRate"]) for x in raw], index=idx, name="funding_rate")

    async def open_interest_hist(self, symbol: str, period: str = "1h", limit: int = 500) -> list[dict]:
        return await self._request("GET", "/futures/data/openInterestHist", {"symbol": symbol, "period": period, "limit": limit})

    async def long_short_ratio(self, symbol: str, period: str = "1h", limit: int = 500) -> list[dict]:
        return await self._request("GET", "/futures/data/globalLongShortAccountRatio", {"symbol": symbol, "period": period, "limit": limit})

    # ------------------------------------------------------------------ conta (assinado)
    async def account(self) -> dict:
        return await self._request("GET", "/fapi/v2/account", signed=True)

    async def position_risk(self, symbol: str | None = None) -> list[dict]:
        return await self._request("GET", "/fapi/v2/positionRisk", {"symbol": symbol}, signed=True)

    async def open_orders(self, symbol: str | None = None) -> list[dict]:
        return await self._request("GET", "/fapi/v1/openOrders", {"symbol": symbol}, signed=True)

    async def position_mode(self) -> bool:
        """True se hedge mode (dualSidePosition). O sistema exige one-way (False)."""
        return bool((await self._request("GET", "/fapi/v1/positionSide/dual", signed=True))["dualSidePosition"])

    async def set_leverage(self, symbol: str, leverage: int) -> dict:
        return await self._request("POST", "/fapi/v1/leverage", {"symbol": symbol, "leverage": leverage}, signed=True)

    async def set_margin_type(self, symbol: str, margin_type: str = "ISOLATED") -> dict | None:
        try:
            return await self._request("POST", "/fapi/v1/marginType", {"symbol": symbol, "marginType": margin_type}, signed=True)
        except BinanceAPIError as e:
            if e.code == -4046:   # "No need to change margin type."
                return None
            raise

    async def leverage_brackets(self, symbol: str | None = None) -> Any:
        return await self._request("GET", "/fapi/v1/leverageBracket", {"symbol": symbol}, signed=True)

    # ------------------------------------------------------------------ ordens (assinado)
    async def new_order(self, symbol: str, side: str, type_: str, quantity: Decimal | None = None,
                        price: Decimal | None = None, stop_price: Decimal | None = None, client_id: str | None = None,
                        reduce_only: bool | None = None, close_position: bool | None = None,
                        time_in_force: str | None = None, working_type: str | None = None,
                        price_protect: bool | None = None) -> dict:
        params = {"symbol": symbol, "side": side, "type": type_, "quantity": quantity, "price": price,
                  "stopPrice": stop_price, "newClientOrderId": client_id, "reduceOnly": reduce_only,
                  "closePosition": close_position, "timeInForce": time_in_force, "workingType": working_type,
                  "priceProtect": price_protect, "newOrderRespType": "RESULT"}
        try:
            return await self._request("POST", "/fapi/v1/order", params, signed=True)
        except (httpx.TimeoutException, httpx.TransportError):
            if client_id:   # reconciliação idempotente: a ordem pode ter sido aceita
                try:
                    return await self.get_order(symbol, client_id=client_id)
                except BinanceAPIError as e:
                    if e.code == -2013:   # ordem não existe → seguro reenviar
                        return await self._request("POST", "/fapi/v1/order", params, signed=True)
                    raise
            raise

    async def get_order(self, symbol: str, client_id: str | None = None, order_id: int | None = None) -> dict:
        return await self._request("GET", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": client_id, "orderId": order_id}, signed=True)

    async def cancel_order(self, symbol: str, client_id: str | None = None, order_id: int | None = None) -> dict:
        return await self._request("DELETE", "/fapi/v1/order", {"symbol": symbol, "origClientOrderId": client_id, "orderId": order_id}, signed=True)

    async def cancel_all(self, symbol: str) -> dict:
        return await self._request("DELETE", "/fapi/v1/allOpenOrders", {"symbol": symbol}, signed=True)

    async def start_user_stream(self) -> str:
        return (await self._request("POST", "/fapi/v1/listenKey"))["listenKey"]


def klines_to_frame(raw: list[list]) -> pd.DataFrame:
    cols = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades",
            "taker_buy_volume", "taker_buy_quote", "ignore"]
    df = pd.DataFrame(raw, columns=cols)
    if df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"])
    df.index = pd.to_datetime(df["open_time"].astype("int64"), unit="ms", utc=True)
    df.index.name = "time"
    num = ["open", "high", "low", "close", "volume", "quote_volume", "taker_buy_volume"]
    return df[num].astype(float)
