# coding: utf-8
"""時計を固定して工程4-9の計測範囲と集計単位を検証する。"""

from __future__ import annotations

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


def test_incomplete_series() -> None:
    """操作の例外を伝え、失敗した試行を正常なサンプルに含めない。"""
    meter = profile.Recorder(lambda: None, samples=1)
    for _ in range(2):
        meter.step("input", lambda: None)
    with pytest.raises(ZeroDivisionError):
        meter.step("input", lambda: 1 / 0)
    with pytest.raises(ValueError, match="input"):
        meter.report()


def test_first_tab_visit() -> None:
    """タブの初回表示は1回だけ記録し、再訪を混ぜない。"""
    meter = profile.Recorder(lambda: None, samples=3)
    meter.step("first_color", lambda: None)
    assert "first_color" in meter.report()
    for _ in range(2):
        meter.step("first_color", lambda: None)
    with pytest.raises(ValueError, match="first_color"):
        meter.report()
