from aqhf.config import CostModel
from aqhf.exchange.filters import SymbolFilters
from aqhf.exchange.paper import PaperBroker, PaperOrder
from aqhf.execution.reconciliation import rebuild_state, reconcile
from aqhf.scanner import OpportunityInputs, ScannerParams, build_universe, opportunity_score, vol_quality
from test_exchange import INFO

ZERO = CostModel(maker_fee=0, taker_fee=0, slippage_bps=0, slippage_atr_frac=0)


def test_paper_market_stop_and_idempotency():
    b = PaperBroker(1000, ZERO)
    b.on_quote("BTCUSDT", 99.9, 100.1)
    o = b.submit(PaperOrder("e1", "BTCUSDT", "BUY", "MARKET", 1.0))
    assert o.status == "FILLED" and b.positions["BTCUSDT"].qty == 1.0
    assert b.submit(PaperOrder("e1", "BTCUSDT", "BUY", "MARKET", 1.0)) is o      # sem duplicar
    assert b.positions["BTCUSDT"].qty == 1.0
    b.submit(PaperOrder("s1", "BTCUSDT", "SELL", "STOP_MARKET", 1.0, stop_price=98, reduce_only=True))
    b.on_quote("BTCUSDT", 97.9, 98.0)
    assert b.positions["BTCUSDT"].qty == 0 and b.balance < 1000


def test_paper_reduce_only_rejected_without_position():
    b = PaperBroker(1000, ZERO)
    b.on_quote("X", 1, 1.01)
    assert b.submit(PaperOrder("r", "X", "SELL", "LIMIT", 1, price=2, reduce_only=True)).status == "REJECTED"


def test_paper_limit_maker_fill_and_fee():
    b = PaperBroker(1000, CostModel())
    b.on_quote("X", 10, 10.01)
    b.submit(PaperOrder("l", "X", "BUY", "LIMIT", 10, price=9.5))
    assert b.orders["l"].status == "NEW"
    b.on_quote("X", 9.4, 9.5)
    assert b.orders["l"].status == "FILLED" and b.fills[-1]["maker"]


def test_reconcile_detects_all_kinds():
    exch = [{"symbol": "A", "positionAmt": "1"}, {"symbol": "B", "positionAmt": "-2"}, {"symbol": "C", "positionAmt": "3"}]
    orders = [{"symbol": "A", "side": "SELL", "type": "STOP_MARKET", "reduceOnly": True}]
    d = {(x.symbol, x.kind) for x in reconcile({"A": 1, "B": 2, "D": 1}, exch, orders)}
    assert ("B", "SIDE_MISMATCH") in d and ("C", "UNKNOWN_POSITION") in d and ("D", "MISSING_POSITION") in d
    assert ("B", "UNPROTECTED") in d and ("A", "UNPROTECTED") not in d


def test_rebuild_state():
    s = rebuild_state([{"symbol": "A", "positionAmt": "-0.5", "entryPrice": "10", "leverage": "3", "liquidationPrice": "14"}])
    assert s["A"]["side"] == "SHORT" and s["A"]["leverage"] == 3


def test_universe_filters():
    f = {"BTCUSDT": SymbolFilters.from_exchange_info(INFO)}
    tickers = [{"symbol": "BTCUSDT", "quoteVolume": "1e10", "priceChangePercent": "2", "highPrice": "101", "lowPrice": "99", "lastPrice": "100"},
               {"symbol": "XYZUSDT", "quoteVolume": "1e10", "priceChangePercent": "2", "highPrice": "1", "lowPrice": "1", "lastPrice": "1"}]
    books = [{"symbol": "BTCUSDT", "bidPrice": "99.99", "askPrice": "100.0"}, {"symbol": "XYZUSDT", "bidPrice": "1", "askPrice": "1.01"}]
    el, ex = build_universe(tickers, books, f, now_ms=10**13, p=ScannerParams())
    assert [e.symbol for e in el] == ["BTCUSDT"] and ex[0].symbol == "XYZUSDT"


def test_opportunity_score_monotone():
    base = OpportunityInputs(0.6, 0.8, 1.0, 0.8, 2.0, 1.0, 0.0)
    worse = OpportunityInputs(0.6, 0.8, 1.0, 0.8, 2.0, 4.5, 8.0)
    assert opportunity_score(base) > opportunity_score(worse) > 0
    assert opportunity_score(OpportunityInputs(0, 1, 1, 1, 3, 0, 0)) == 0
    assert vol_quality(0.01) == 1.0 and vol_quality(0.0001) < 0.1
