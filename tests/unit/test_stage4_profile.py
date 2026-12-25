# coding: utf-8
"""時計を固定して第4段階の計測範囲と集計単位を検証する。"""

from __future__ import annotations

from collections.abc import Callable
import gc

import pytest

from scripts import _stage4_profile as profile


def test_measurement_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """操作とイベント処理だけを測り、初回表示と反復の準備2回を区別する。"""
    now = 0

    def advance(ms: int) -> int:
        """引数で指定したミリ秒だけ進め、操作結果を返す。"""
        nonlocal now
        now += ms * 1_000_000
        return ms

    def flush() -> None:
        """1回のイベント処理には1ミリ秒かかるものとする。"""
        advance(1)

    monkeypatch.setattr(profile, "perf_counter_ns", lambda: now)
    meter = profile.Recorder(flush, samples=3)
    assert meter.step("show", lambda: advance(40)) == 40
    for value in (100, 200, 3, 1, 2):
        assert meter.step("input", lambda: advance(value)) == value
        advance(700)
    assert meter.report() == {
        "show": {"ms": [41.0], "median_ms": 41.0},
        "input": {"ms": [4.0, 2.0, 3.0], "median_ms": 3.0},
    }
    # 同じプロセスの次のツールへ測定値を持ち越さない
    assert meter.report() == {}


def test_first_sample_is_separate(monkeypatch: pytest.MonkeyPatch) -> None:
    """初回は反復の中央値に含めず、1度だけの表示では二重に記録しない。"""
    times = iter((0, 1, 1, 101, 101, 103, 103, 106, 106, 107))
    monkeypatch.setattr(
        profile, "perf_counter_ns", lambda: next(times) * 1_000_000
    )
    meter = profile.Recorder(lambda: None, samples=3, warmup=1)
    meter.step("show", lambda: None)
    for _ in meter.trials:
        meter.step("select", lambda: None)
    assert meter.report(keep_first=True) == {
        "show": {"ms": [1.0], "median_ms": 1.0},
        "select": {
            "first_ms": 100.0,
            "ms": [2.0, 3.0, 1.0],
            "median_ms": 2.0,
        },
    }


def test_incomplete_series() -> None:
    """操作の例外を伝え、失敗した試行を正常なサンプルに含めない。"""
    meter = profile.Recorder(lambda: None, samples=1)
    for _ in range(2):
        meter.step("input", lambda: None)
    with pytest.raises(ZeroDivisionError):
        meter.step("input", lambda: 1 / 0)
    with pytest.raises(ValueError, match="input"):
        meter.report()


def test_interrupted_drag(monkeypatch: pytest.MonkeyPatch) -> None:
    """履歴の検査で中断した場合も、終了済みの区間は初回から調べられる。"""
    times = iter((0, 71_000_000, 80_000_000, 82_000_000))
    monkeypatch.setattr(profile, "perf_counter_ns", lambda: next(times))
    meter = profile.Recorder(lambda: None, samples=15, warmup=0)
    meter.step("left_begin", lambda: None)
    meter.step("left_move", lambda: None)
    with pytest.raises(ValueError, match="left_begin"):
        meter.report()
    result = meter.report(partial=True)
    assert result["left_begin"]["ms"] == [71.0]
    assert result["left_move"]["ms"] == [2.0]
    assert "left_commit" not in result
    assert meter.report() == {}


def test_drag_response_timing(monkeypatch: pytest.MonkeyPatch) -> None:
    """440msの静止を除き、再開入力と後続イベントを同じ境界で計測する。"""
    with pytest.raises(ValueError, match="別々"):
        profile.Recorder(
            lambda: None, samples=1, split_selection=True, split_drag=True
        )

    times = iter((0, 3, 5, 445, 457, 461, 461, 462, 465))
    monkeypatch.setattr(
        profile, "perf_counter_ns", lambda: next(times) * 10**6
    )
    meter = profile.Recorder(
        lambda: None, samples=1, split_drag=True, warmup=0
    )
    for phase in ("move", "resume", "next"):
        meter.step(phase, lambda: None)
    result = meter.report()
    assert result["resume"] == {
        "ms": [16.0],
        "median_ms": 16.0,
        "parts": {
            "gesture": {"ms": [12.0], "calls": [1]},
            "events": {"ms": [4.0], "calls": [1]},
        },
    }
    assert result["next"]["ms"] == [4.0]


def test_selection_timing(monkeypatch: pytest.MonkeyPatch) -> None:
    """選択中と選択後の境界を共用し、例外後に準備2回を除いた値を残す。"""
    now = 0
    callbacks: list[Callable[[str, dict[str, int]], None]] = []

    def advance(ms: int) -> None:
        """疑似的に経過時間を進める。"""
        nonlocal now
        now += ms * 1_000_000

    monkeypatch.setattr(profile, "perf_counter_ns", lambda: now)
    monkeypatch.setattr(gc, "callbacks", callbacks)
    meter = profile.Recorder(
        lambda: advance(7), samples=2, split_selection=True
    )
    with pytest.raises(ZeroDivisionError):
        meter.step("select_1000", lambda: 1 / 0)
    assert not callbacks
    for duration in (100, 200, 5, 3):
        meter.step("select_1000", lambda: advance(duration))
        advance(500)
    assert meter.report()["select_1000"] == {
        "ms": [12.0, 10.0],
        "median_ms": 11.0,
        "parts": {
            "select": {"ms": [5.0, 3.0], "calls": [1, 1]},
            "events": {"ms": [7.0, 7.0], "calls": [1, 1]},
        },
    }
    assert not callbacks

    def select() -> None:
        """選択処理の途中でGCが1回だけ起きたときの通知を再現する。"""
        advance(2)
        callbacks[0]("start", {"generation": 2})
        advance(4)
        callbacks[0]("stop", {"generation": 2})

    for _ in meter.trials:
        meter.step("select_1000", select)
    result = meter.report()["select_1000"]
    assert result["ms"] == [13.0, 13.0]
    assert result["parts"] == {
        "select": {"ms": [6.0, 6.0], "calls": [1, 1]},
        "select.gc.2": {"ms": [4.0, 4.0], "calls": [1, 1]},
        "events": {"ms": [7.0, 7.0], "calls": [1, 1]},
    }
    assert not callbacks


def test_first_tab_visit() -> None:
    """タブの初回表示は1回だけ記録し、再訪を混ぜない。"""
    meter = profile.Recorder(lambda: None, samples=3)
    meter.step("first_color", lambda: None)
    assert "first_color" in meter.report()
    for _ in range(2):
        meter.step("first_color", lambda: None)
    with pytest.raises(ValueError, match="first_color"):
        meter.report()
