from __future__ import annotations

import pytest

from app.engine.attribution import contributions
from app.indicators import INDICATORS
from tests.conftest import wait_for_pipeline

KEYS = [i.key for i in INDICATORS]


def composite(scores: dict[str, float | None]) -> float:
    avail = [i for i in INDICATORS if scores.get(i.key) is not None]
    return sum(i.weight * scores[i.key] for i in avail) / sum(i.weight for i in avail)


def test_contributions_add_up_to_the_score_change():
    then = dict.fromkeys(KEYS, 40.0)
    now = {**then, "vix": 80.0, "credit": 10.0}
    c = contributions(then, now, INDICATORS)
    assert sum(c.values()) == pytest.approx(composite(now) - composite(then))
    assert c["vix"] == pytest.approx(0.15 * 40)
    assert c["credit"] == pytest.approx(-0.15 * 30)
    assert c["sahm"] == 0


def test_contributions_handle_an_indicator_without_data():
    # VIX3M-style gap: one indicator missing on the earlier day, weights renormalised.
    then = {**dict.fromkeys(KEYS, 50.0), "vix_term": None}
    now = dict.fromkeys(KEYS, 50.0) | {"vix_term": 100.0}
    c = contributions(then, now, INDICATORS)
    assert sum(c.values()) == pytest.approx(composite(now) - composite(then))
    assert c["vix_term"] > 0 and c["vix"] < 0  # others' share shrinks when it arrives


def test_changes_endpoint(client):
    assert client.get("/api/risk/changes").status_code == 404
    client.post("/api/refresh")
    assert wait_for_pipeline(client)["last_run"]["status"] == "success"
    for days in (1, 5, 21):
        body = client.get("/api/risk/changes", params={"days": days}).json()
        assert body["date_now"] == "2026-06-30" and body["date_then"] < body["date_now"]
        total = sum(i["contribution"] for i in body["indicators"])
        assert total == pytest.approx(body["change"], abs=0.15)  # stored scores are rounded
        sizes = [abs(i["contribution"]) for i in body["indicators"]]
        assert sizes == sorted(sizes, reverse=True)
    assert client.get("/api/risk/changes", params={"days": 0}).status_code == 422


def test_summary_and_changes_card_agree_on_one_month(client):
    client.post("/api/refresh")
    assert wait_for_pipeline(client)["last_run"]["status"] == "success"
    latest = client.get("/api/risk/latest").json()
    card = client.get("/api/risk/changes", params={"days": 21}).json()
    assert latest["change_1m"] == card["change"]
