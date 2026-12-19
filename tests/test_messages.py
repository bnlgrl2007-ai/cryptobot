"""Tutti i messaggi devono essere HTML valido per Telegram (solo tag ammessi e ben chiusi)."""
from html.parser import HTMLParser

import pandas as pd

from cryptobot import explain
from tests.test_engine import run_engine

ALLOWED = {"b", "i", "u", "s", "code", "pre", "a"}


class Checker(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.errors = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED:
            self.errors.append(f"tag non ammesso <{tag}>")
        self.stack.append(tag)

    def handle_endtag(self, tag):
        if not self.stack or self.stack.pop() != tag:
            self.errors.append(f"chiusura errata </{tag}>")


def check(text):
    c = Checker(); c.feed(text); c.close()
    assert not c.errors and not c.stack, (c.errors, c.stack, text[:300])


def test_all_queued_messages_valid(cfg, market_data):
    eng, _ = run_engine(cfg, market_data, n=300)
    msgs = eng.store.pending()
    assert len(msgs) > 50
    for m in msgs:
        check(m["text"])


def test_lessons_valid():
    for title, body in explain.LESSONS.values():
        check(title); check(body)


def test_cards_valid(cfg, market_data):
    eng, _ = run_engine(cfg, market_data, n=120)
    now = pd.Timestamp(eng.state()["last_snapshot"])
    for t in (explain.status_card(eng, now), explain.portfolio_card(eng), explain.trades_card(eng),
              explain.why_card(eng), explain.readiness_card(eng.readiness(now))):
        check(t)
