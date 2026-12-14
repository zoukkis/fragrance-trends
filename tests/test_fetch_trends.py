"""Tests for the store maths and the guards against Google's soft blocks. No network."""
import copy
from datetime import date, timedelta

import pytest

import fetch_trends as ft

LADDER = ["Big", "Mid", "Small"]
DATES = [(date(2026, 1, 4) + timedelta(weeks=i)).isoformat() for i in range(10)]


def series(scale):
    return {d: scale * (1 + i % 3) for i, d in enumerate(DATES)}


def peak100(pts):
    m = max(pts.values())
    return {d: v * 100 / m for d, v in pts.items()}


class FakeFetcher:
    """Answers like Google: each request scaled so its biggest value is 100."""

    def __init__(self, truth, override=None):
        self.truth, self.override, self.requests = truth, override or {}, []

    def get(self, terms, timeframe):
        self.requests.append(list(terms))
        key = tuple(terms)
        if key in self.override:
            return self.override[key]
        top = max(max(self.truth[t].values()) for t in terms)
        return {t: {d: v * 100 / top for d, v in self.truth[t].items()} for t in terms}


TRUTH = {"Big": series(1000), "Mid": series(100), "Small": series(10), "A": series(50), "B": series(5)}


def fresh_store():
    return {"ladder": list(LADDER), "terms": {}}


# ---------------------------------------------------------------- series helpers
def test_series_roundtrip_with_gaps():
    pts = {DATES[0]: 1.0, DATES[3]: 2.5, DATES[9]: 4.0}
    s = ft.to_series(pts)
    assert s["step"] == 21  # step from the first two dates
    assert ft.points(s) == pts
    assert ft.points(ft.to_series({d: 1.0 for d in DATES})) == {d: 1.0 for d in DATES}


def test_to_series_of_nothing_is_none():
    assert ft.to_series({}) is None
    assert ft.points(None) == {}


def test_overlap_ratio():
    assert ft.overlap_ratio({"a": 10, "b": 30}, {"a": 1, "b": 3, "c": 9}) == 10
    assert ft.overlap_ratio({"a": 1}, {"b": 1}) is None
    assert ft.overlap_ratio({"a": 1}, {"a": 0}) is None


# ---------------------------------------------------------------- calibration
def test_calibrate_puts_every_rung_on_l0_scale():
    store = fresh_store()
    ft.calibrate(FakeFetcher(TRUTH), store, "history", "2026-12-14")
    l0 = ft.points(store["terms"]["Big"]["history"])
    assert max(l0.values()) == pytest.approx(100)
    for t, factor in (("Mid", 10), ("Small", 100)):
        lv = ft.points(store["terms"][t]["history"])
        assert max(lv.values()) == pytest.approx(100 / factor, rel=1e-3)
        assert store["terms"][t]["history_at"] == "2026-12-14"


@pytest.mark.parametrize("bad", [
    {("Big", "Mid"): {"Big": {d: 0.0 for d in DATES}, "Mid": {d: 0.0 for d in DATES}}},  # 200 with zeros
    {("Big", "Mid"): {"Big": {}, "Mid": {}}},                                           # 200 with no rows
    {("Mid", "Small"): {"Mid": {}, "Small": {}}},                                       # lower rung blank
])
def test_soft_block_during_calibration_leaves_store_untouched(bad):
    store = fresh_store()
    ft.calibrate(FakeFetcher(TRUTH), store, "history", "2026-12-01")
    before = copy.deepcopy(store)
    with pytest.raises(ft.Blocked):
        ft.calibrate(FakeFetcher(TRUTH, bad), store, "history", "2026-12-14")
    assert store == before


# ---------------------------------------------------------------- batches
def calibrated_store():
    store = fresh_store()
    ft.calibrate(FakeFetcher(TRUTH), store, "history", "2026-12-14")
    return store


def test_fetch_batch_rescales_onto_l0():
    store = calibrated_store()
    ft.fetch_batch(FakeFetcher(TRUTH), store, "history", 1, ["A"], "2026-12-14")
    a = ft.points(store["terms"]["A"]["history"])
    assert max(a.values()) == pytest.approx(5, rel=1e-3)  # 50 / 1000 * 100


def test_all_zero_top_anchor_is_a_block_not_data():
    store = calibrated_store()
    zeros = {d: 0.0 for d in DATES}
    f = FakeFetcher(TRUTH, {("Big", "A"): {"Big": zeros, "A": zeros}})
    before = copy.deepcopy(store)
    with pytest.raises(ft.Blocked):
        ft.fetch_batch(f, store, "history", 0, ["A"], "2026-12-14")
    assert store == before


def test_tiny_term_moves_down_a_rung():
    store = calibrated_store()
    ft.fetch_batch(FakeFetcher(TRUTH), store, "history", 0, ["B"], "2026-12-14")
    assert store["terms"]["B"]["tier"] == 1  # 0.5 % of Big: rounds to ~0 at rung 0


def test_plan_skips_fresh_and_ladder_terms():
    store = calibrated_store()
    ft.fetch_batch(FakeFetcher(TRUTH), store, "history", 1, ["A"], "2026-12-14")
    batches = ft.plan(store, ["Big", "Mid", "Small", "A", "B"], date(2026, 12, 15))
    planned = {t for key, _, terms in batches if key == "history" for t in terms}
    assert planned == {"B"}
    later = ft.plan(store, ["A", "B"], date(2026, 12, 14) + timedelta(days=ft.REFRESH_DAYS))
    assert {t for key, _, ts in later if key == "history" for t in ts} == {"A", "B"}
