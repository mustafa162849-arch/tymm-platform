import math
from datetime import datetime, time, timedelta

import pytest

from tymm.learner import bkt, notify, planner, srs


def test_bkt_direction_and_bounds():
    p = 0.2
    for _ in range(6):
        nxt = bkt.update(p, True)
        assert p < nxt <= 1
        p = nxt
    assert bkt.update(0.9, False) < 0.9 + 0.15
    assert bkt.update(0.9, False) < bkt.update(0.9, True)
    with pytest.raises(ValueError):
        bkt.update(1.5, True)


def test_bkt_known_value():
    # p=0.5, doğru: 0.5*0.9 / (0.5*0.9 + 0.5*0.2) = 0.818181...; sonra +(1-0.818..)*0.15
    assert bkt.update(0.5, True) == pytest.approx(0.8181818 + (1 - 0.8181818) * 0.15, abs=1e-6)


def test_srs_math():
    assert srs.retention(0, 3) == 1
    assert srs.retention(3, 3) == pytest.approx(math.exp(-1))
    t0 = datetime(2026, 1, 1)
    nxt = srs.next_review(t0, 10)
    assert (nxt - t0).total_seconds() / 86400 == pytest.approx(-10 * math.log(0.85))
    assert srs.is_due(t0 + timedelta(days=2), t0, 10)        # R=0.819 < 0.85
    assert not srs.is_due(t0 + timedelta(days=1), t0, 10)    # R=0.905
    assert srs.update_stability(1, True) == 2.2
    assert srs.update_stability(1, False) == 1.0              # alt sınır
    assert srs.update_stability(300, True) == 365.0
    with pytest.raises(ValueError):
        srs.retention(1, 0)


def test_planner_respects_capacity_and_priority():
    due = [planner.Task("tekrar", f"n{i}", 10, "r") for i in range(3)]
    errs = [planner.Task("hata_defteri", "e", 10, "r")]
    new = [planner.Task("yeni_konu", "y", 20, "r")]
    plan = planner.daily_plan(60, due, errs, new)
    assert sum(t.minutes for t in plan.tasks) <= plan.capacity_minutes == 54
    assert all(t.kind in ("tekrar", "hata_defteri", "yeni_konu") for t in plan.tasks)
    assert sum(t.kind == "tekrar" for t in plan.tasks) == 3   # tekrar önceliklidir


def test_planner_defers_new_when_backlog_heavy():
    due = [planner.Task("tekrar", f"n{i}", 10, "r") for i in range(4)]
    new = [planner.Task("yeni_konu", "y", 20, "r")]
    plan = planner.daily_plan(60, due, [], new)
    assert "ertelendi" in plan.note and new[0] in plan.deferred
    assert all(t.kind != "yeni_konu" for t in plan.tasks)


def test_planner_zero_time_and_negative():
    assert planner.daily_plan(0, [], [], []).tasks == []
    with pytest.raises(ValueError):
        planner.daily_plan(-1, [], [], [])


def test_restart_task_scales_down():
    t = planner.Task("yeni_konu", "n", 25, "r")
    assert planner.restart_task(1, t).minutes == 10
    assert planner.restart_task(4, t).minutes == 5
    r = planner.restart_task(9, t)
    assert r.kind == "tekrar" and r.minutes == 5


def _sig(**kw):
    base = {"now": datetime(2026, 3, 2, 17, 0), "age": 14, "due_reviews": 2}
    base.update(kw)
    return notify.Signals(**base)


def test_notify_daily_cap_and_exam_week():
    s = _sig(due_reviews=2, behind_target=True, open_errors=6, streak_broken=True, days_missed=3)
    assert len(notify.evaluate(s)) == 2
    assert len(notify.evaluate(_sig(due_reviews=2, behind_target=True, open_errors=6, exam_week=True))) == 3
    assert notify.evaluate(_sig(sent_today=2)) == []


def test_notify_quiet_hours_and_minor_floor():
    assert notify.evaluate(_sig(now=datetime(2026, 3, 2, 23, 0))) == []
    assert notify.evaluate(_sig(now=datetime(2026, 3, 2, 6, 30))) == []
    # öğrenci tercihi 23:30 olsa bile 18 yaş altında 22:00'den sonra gönderilmez
    s = _sig(now=datetime(2026, 3, 2, 22, 30), quiet_start=time(23, 30), quiet_end=time(5, 0))
    assert notify.evaluate(s) == []
    adult = _sig(now=datetime(2026, 3, 2, 22, 30), age=19, quiet_start=time(23, 30), quiet_end=time(5, 0))
    assert notify.evaluate(adult)


def test_notify_has_reason_priority_order_and_throttling():
    out = notify.evaluate(_sig(due_reviews=1, streak_broken=True, days_missed=3))
    assert [n.trigger for n in out] == ["tekrar_vadesi", "yeniden_baslat"]
    assert all(n.reason for n in out)
    assert notify.evaluate(_sig(due_reviews=1, ignored_in_a_row={"tekrar_vadesi": 3})) == []
