"""User test 3 - every live session starts at the city's current local time.

The city's local weekday and time (``meta.timezone``) are mapped onto the same
weekday and time in the data, inside a 7-day window of real data that holds
5-6 days of history before the start and 1-2 days after it. Restarting a
session maps the new current time again. Offline results keep the fixed test
week. The tiny test city is in UTC: training week Mon 2024-01-01 to Mon
2024-01-08, test week to Mon 2024-01-15.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from fairfare.sim import adapter as A
from fairfare.sim import people

UTC = timezone.utc
SUN = datetime(2026, 11, 15, 9, 26, 40, tzinfo=UTC)          # a Sunday morning


def _meta(tz="UTC", train=("2024-01-01", "2024-01-08"), test=("2024-01-08", "2024-01-15")):
    return {"timezone": tz, "train_week": list(train), "test_week": list(test)}


# --------------------------------------------------------------------------
# the mapping
# --------------------------------------------------------------------------
def test_sunday_morning_maps_to_a_data_sunday_with_five_days_before_it():
    w = A.live_window(_meta(), SUN)
    assert (w.start, w.end) == ("2024-01-02", "2024-01-09")    # Tue to Tue
    assert w.start_t == pytest.approx(5 * 86400 + 9 * 3600 + 26 * 60 + 40)
    when = pd.Timestamp(w.start) + pd.Timedelta(seconds=w.start_t)
    assert when == pd.Timestamp("2024-01-07 09:26:40") and when.day_name() == "Sunday"
    assert w.timezone == "UTC" and w.local.startswith("2026-11-15T09:26:40")


@pytest.mark.parametrize("day", range(7))
@pytest.mark.parametrize("hms", [(0, 0, 0), (0, 4, 59), (9, 26, 40), (17, 59, 0), (23, 59, 59)])
def test_every_weekday_and_time_keeps_the_same_weekday_history_and_future(day, hms):
    now = datetime(2026, 11, 16, *hms, tzinfo=UTC) + timedelta(days=day)   # Mon + day
    w = A.live_window(_meta(), now)
    start, end = pd.Timestamp(w.start), pd.Timestamp(w.end)
    assert end - start == pd.Timedelta(days=7)
    assert pd.Timestamp("2024-01-01") <= start and end <= pd.Timestamp("2024-01-15")
    when = start + pd.Timedelta(seconds=w.start_t)
    assert when.dayofweek == now.weekday()
    assert (when.hour, when.minute, when.second) == hms
    history, future = w.start_t / 86400, 7 - w.start_t / 86400
    assert 5 <= history < 6 and 1 < future <= 2
    assert start == start.normalize()                            # windows start at 00:00


def test_the_latest_fitting_day_is_used_so_saturday_night_is_the_test_week():
    w = A.live_window(_meta(), datetime(2026, 11, 21, 23, 0, tzinfo=UTC))   # a Saturday
    assert (w.start, w.end) == ("2024-01-08", "2024-01-15")


def test_the_city_time_zone_decides_the_weekday():
    # Monday 03:00 UTC is still Sunday 22:00 in New York (EST, UTC-5)
    now = datetime(2026, 11, 16, 3, 0, tzinfo=UTC)
    w = A.live_window(_meta("America/New_York"), now)
    when = pd.Timestamp(w.start) + pd.Timedelta(seconds=w.start_t)
    assert when.day_name() == "Sunday" and (when.hour, when.minute) == (22, 0)
    assert w.local.startswith("2026-11-15T22:00:00") and w.local.endswith("-05:00")
    assert w.timezone == "America/New_York"
    # Bengaluru (IST, UTC+5:30): Monday 08:30
    w = A.live_window(_meta("Asia/Kolkata"), now)
    when = pd.Timestamp(w.start) + pd.Timedelta(seconds=w.start_t)
    assert when.day_name() == "Monday" and (when.hour, when.minute) == (8, 30)


def test_a_naive_now_counts_as_utc_and_the_default_is_the_real_clock():
    a = A.live_window(_meta("Asia/Kolkata"), SUN.replace(tzinfo=None))
    b = A.live_window(_meta("Asia/Kolkata"), SUN)
    assert a == b
    w = A.live_window(_meta("Asia/Kolkata"))
    real = datetime.now(UTC).astimezone(A.zone_of(_meta("Asia/Kolkata")))
    when = pd.Timestamp(w.start) + pd.Timedelta(seconds=w.start_t)
    assert when.dayofweek == real.weekday()
    assert abs((when.hour * 60 + when.minute) - (real.hour * 60 + real.minute)) <= 1


def test_a_week_that_starts_on_friday_still_maps_by_weekday():
    # New York's data weeks start on Friday 2016-03-18 / 2016-03-25
    meta = _meta("America/New_York", ("2016-03-18", "2016-03-25"), ("2016-03-25", "2016-04-01"))
    for day in range(7):
        now = datetime(2026, 11, 16, 15, 0, tzinfo=UTC) + timedelta(days=day)
        w = A.live_window(meta, now)
        when = pd.Timestamp(w.start) + pd.Timedelta(seconds=w.start_t)
        assert when.dayofweek == now.astimezone(A.zone_of(meta)).weekday()
        assert pd.Timestamp(w.end) <= pd.Timestamp("2016-04-01")
    wed = A.live_window(meta, datetime(2026, 11, 18, 15, 0, tzinfo=UTC))
    assert (wed.start, wed.end) == ("2016-03-25", "2016-04-01")    # exactly the test week


# --------------------------------------------------------------------------
# the live runtime
# --------------------------------------------------------------------------
@pytest.fixture(scope="module")
def models(tmp_path_factory, tiny_bundle_path):
    from fairfare import training
    out = tmp_path_factory.mktemp("models")
    training.train_city(bundle_path=tiny_bundle_path, models_dir=out, episodes=2)
    return out


@pytest.fixture(scope="module")
def live(tiny_bundle_path, models):
    return A.load_live_runtime("tiny", now=SUN, bundle_path=tiny_bundle_path,
                               models_dir=models)


def test_live_runtime_covers_the_window_and_starts_at_the_mapped_time(live):
    tl = live.scenario.timeline
    assert pd.Timestamp(tl.ts[0]) == pd.Timestamp("2024-01-02")
    assert tl.n_slots == 7 * 288
    assert live.demo_start_t == pytest.approx(live.window.start_t)
    assert live.demo_start_slot == int(live.window.start_t // 300)
    assert live.window.start == "2024-01-02"


def test_live_fleet_keeps_its_real_schedules_from_both_weeks(live, tiny_bundle):
    fl = tiny_bundle.fleet()
    both = np.concatenate([fl.online_train, fl.online_test], axis=1)
    off = 1 * 288                                         # the window starts a day in
    n0 = fl.n
    dr = live.scenario.drivers
    assert np.array_equal(dr.online[:n0], both[:, off:off + 7 * 288])
    assert np.array_equal(dr.group[:n0], fl.group)
    assert np.allclose(dr.online_hours[:n0], dr.online[:n0].sum(axis=1) * 5 / 60)


def test_live_requests_use_the_trained_sample_rate(live, models):
    import json
    om = json.loads((models / "omegas.json").read_text())
    assert live.scenario.requests.sample_rate == pytest.approx(om["sample_rate"])
    assert live.scenario.requests.n > 50
    ts = pd.to_datetime(live.scenario.timeline.ts)
    assert (live.scenario.requests.slot < len(ts)).all()


def test_personas_start_a_fresh_shift_at_the_live_start(live):
    dr = live.scenario.drivers
    s = live.demo_start_slot
    for v in live.persona_ids:
        assert dr.online[v, s] and dr.shift_start[v, s] and not dr.online[v, s - 1]
    assert dr.group[live.persona_ids].tolist() == [0, 1, 1]
    h = dr.online_hours[live.persona_ids]
    assert h[0] >= 40 and h[1] <= 20 and h[2] <= 20
    # their past shifts are in the past days of the window: everyone has a history
    for v in live.persona_ids:
        assert dr.online[v, :s].sum() >= 6 * 12


def test_persona_shifts_are_relative_to_the_start_and_the_blurbs_match():
    for k, p in enumerate(people.PERSONAS):
        assert max(b for _a, b in p["shifts"]) > 0                     # a shift from now
        assert any(a == 0 for a, _b in p["shifts"])                    # starting now
        assert min(a for a, _b in p["shifts"]) >= -24 * 5              # inside 5 days
        assert f"{people.persona_hours(k):.0f} hours" in people.persona_text(k)
    assert people.persona_hours(0) >= 40 and people.persona_hours(1) <= 20


def test_fixed_runtime_is_unchanged_for_offline_and_tests(tiny_bundle_path, models):
    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models)
    assert rt.window is None
    assert rt.demo_start_slot == 4 * 288 + 18 * 12 and rt.demo_start_t == rt.demo_start_slot * 300
    assert pd.Timestamp(rt.scenario.timeline.ts[0]) == pd.Timestamp("2024-01-08")


# --------------------------------------------------------------------------
# the engine
# --------------------------------------------------------------------------
class FakeClock:
    def __call__(self) -> float:
        return 1000.0


def test_engine_clock_shows_the_city_local_time_to_the_second(live):
    from fairfare.engine.live import LiveEngine

    eng = LiveEngine(live, "ours", clock=FakeClock())
    assert eng.t == pytest.approx(live.window.start_t)                # not rounded to 5 min
    s = eng.session()
    assert s["clock"] == "Sun 09:26" and s["sim_iso"] == "2024-01-07T09:26:40"
    assert s["timezone"] == "UTC" and s["local_start"].startswith("2026-11-15T09:26:40")
    assert s["data_window"] == ["2024-01-02", "2024-01-09"]
    assert s["t"] == s["demo_start_t"]
    # the week so far is real: hours online and value already on the books
    m = eng.metrics()
    assert m["total_value"] > 0 and m["history"]
    for v in live.persona_ids:
        p = eng.persona(v)
        assert p["status"] == "idle" and p["week"]["hours"] > 5


def test_engine_on_the_fixed_runtime_reports_its_week(tiny_bundle_path, models):
    from fairfare.engine.live import LiveEngine

    rt = A.load_runtime("tiny", bundle_path=tiny_bundle_path, models_dir=models)
    s = LiveEngine(rt, "greedy_eff", clock=FakeClock()).session()
    assert s["timezone"] == "UTC" and s["local_start"] is None
    assert s["data_window"] == ["2024-01-08", "2024-01-15"]
