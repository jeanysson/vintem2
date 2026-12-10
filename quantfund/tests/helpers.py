from datetime import datetime, timezone

from aqhf.core.types import Side, Signal, Target


def mk_signal(side=Side.LONG, entry=100.0, stop=98.0, t1=103.0, t2=106.0, strategy="trend_momentum@15m",
              strength=0.8, atr=1.0, symbol="BTCUSDT", **kw):
    return Signal(strategy=strategy, symbol=symbol, side=side, strength=strength, entry=entry, stop=stop,
                  targets=(Target(t1, 0.5), Target(t2, 0.5)), atr=atr, **kw)


T0 = datetime(2024, 1, 1, tzinfo=timezone.utc)
