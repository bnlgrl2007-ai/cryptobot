from cryptobot.broker import Order, PaperBroker
from cryptobot.market import Quote
from cryptobot.store import Store


class Steps:
    def amount_step(self, base):
        return (0.001, 0.001)


def make(tmp_path, cash=100.0):
    return PaperBroker(Store(str(tmp_path / "b.db")), fee=0.001, slippage=0.0, initial_capital=cash, market=Steps())


def test_buy_sell_fees(tmp_path):
    b = make(tmp_path)
    q = {"X": Quote(9.9, 10.0, 10.0)}
    f = b.execute([Order("X", "buy", 50.0)], q)[0]
    assert abs(f.price - 10.0) < 1e-12
    cash, pos = b.balances()
    assert abs(cash - (100 - f.value - f.fee)) < 1e-9 and cash >= 0
    s = b.execute([Order("X", "sell", 0, qty=pos["X"])], q)[0]
    cash2, pos2 = b.balances()
    assert "X" not in pos2
    assert abs(cash2 - (cash + s.value - s.fee)) < 1e-9
    assert cash2 < 100   # due commissioni + spread pagati


def test_never_overspend(tmp_path):
    b = make(tmp_path, cash=10)
    b.execute([Order("X", "buy", 50.0), Order("Y", "buy", 50.0)], {"X": Quote(1, 1, 1), "Y": Quote(1, 1, 1)})
    cash, _ = b.balances()
    assert cash >= -1e-9


def test_sells_before_buys(tmp_path):
    b = make(tmp_path, cash=0)
    p = b.portfolio(); p["positions"]["X"] = 5.0; b._save(p)
    fills = b.execute([Order("Y", "buy", 40), Order("X", "sell", 0, qty=5.0)],
                      {"X": Quote(10, 10, 10), "Y": Quote(2, 2, 2)})
    assert [f.side for f in fills] == ["sell", "buy"]


def test_amount_rounding(tmp_path):
    b = make(tmp_path)
    f = b.execute([Order("X", "buy", 33.3333)], {"X": Quote(7, 7, 7)})[0]
    assert abs(f.qty * 1000 - round(f.qty * 1000)) < 1e-6
