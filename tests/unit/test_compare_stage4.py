# coding: utf-8
"""第4段階の比較CLIをMayaやQtに依存しないデータで検証する。"""

from __future__ import annotations

import json
import os
from pathlib import Path
from statistics import median
import subprocess
import sys

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "compare_stage4.py"
_CONDITIONS = {"version": "2025", "runtime": "standalone", "count": 1001}


def _result(
    *ms: float, parts: dict[str, object] | None = None, **fields: object
) -> dict[str, object]:
    """比較可能な1指標の結果に、検証ごとの差異を加える。"""
    return {
        "success": True,
        "exit": 0,
        "conditions": _CONDITIONS,
        "revisions": {"tools": "abc", "util": "def"},
        "bdCtrlShpEditor": {
            "select_1": {
                "ms": ms,
                "median_ms": median(ms),
                "parts": parts or {},
            }
        },
        **fields,
    }


def _compare(
    folder: Path,
    before: dict[str, object],
    after: dict[str, object],
    *options: str,
) -> subprocess.CompletedProcess[str]:
    """実際のコマンドに2ファイルを渡し、標準出力とエラーを分けて読む。"""
    first, second = folder / "before.json", folder / "after.json"
    for path, result in ((first, before), (second, after)):
        path.write_text(json.dumps(result), encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            "-B",
            str(_SCRIPT),
            str(first),
            str(second),
            *options,
        ],
        capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        encoding="utf-8",
        timeout=30,
    )


@pytest.mark.parametrize("dy", [-24, -72])
def test_compare_ladders(tmp_path: Path, dy: int) -> None:
    """ラダー導入時と導入後の比較で、同じ軌跡と全区間の記録を必須とする。"""
    measurements = {
        f"{button}_{phase}_{count}": {"ms": [1], "median_ms": 1}
        for button in ("left", "middle")
        for phase in ("begin", "move", "vertical", "shifted", "commit")
        for count in (1, 100, 1000)
    }
    before = _result(
        1,
        ladder="before",
        conditions=dict(
            _CONDITIONS, scenario="4-11-7", samples=1, drag_path={"dy": dy}
        ),
        bdCtrlShpEditor=measurements,
        bdChannelBox=measurements,
    )
    after = dict(before, ladder="after")
    result = _compare(tmp_path, before, after)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("middle_shifted_1000") == 2
    assert f"vertical=上へ{-dy}px" in result.stdout
    assert "静止時間は未記録" in result.stdout
    assert "導入済み同士" not in result.stdout
    assert "導入前、導入後" in _compare(tmp_path, after, before).stderr

    # 導入後の比較では移動量と方向転換前の静止時間の両方を揃える
    conditions = dict(_CONDITIONS, scenario="4-11-7", samples=1)
    after = dict(
        after,
        conditions=dict(conditions, drag_path={"dy": dy, "pause_ms": 220}),
    )
    updated = dict(after, revisions={"tools": "v2", "util": "v2"})
    result = _compare(tmp_path, after, updated, "--parts")
    assert result.returncode == 0, result.stderr
    assert "ラダー導入済み同士" in result.stdout
    assert "各220ms（計測外）" in result.stdout
    assert result.stdout.count("middle_shifted_1000") == 2
    for path in (
        {"dy": dy * 2, "pause_ms": 220},
        {"dy": dy, "pause_ms": 0},
        {"dy": dy},
    ):
        updated["conditions"] = dict(conditions, drag_path=path)
        assert "drag_path" in _compare(tmp_path, after, updated).stderr
    updated["conditions"] = dict(
        conditions, drag_path={"dy": dy, "pause_ms": -1}
    )
    assert "静止時間が不正" in _compare(tmp_path, after, updated).stderr

    del measurements["left_vertical_100"]
    assert "ラダー指標" in _compare(tmp_path, before, after).stderr


def test_compare_results(tmp_path: Path) -> None:
    """順序の異なる試行から中央値と範囲を求め、終了待ちの警告も残す。"""
    before = _result(17, 10, 6, exit=None)
    after = _result(7, 9, 4, revisions={"tools": "xyz", "util": "new"})
    result = _compare(tmp_path, before, after)
    assert result.returncode == 0
    assert "警告" in result.stderr
    assert "tools=xyz" in result.stdout
    assert "util=def" in result.stdout
    assert "10.000 [6.000..17.000]" in result.stdout
    assert "7.000 [4.000..9.000]" in result.stdout
    assert "-3.000" in result.stdout and "-30.0%" in result.stdout


def test_compare_tab_policies(tmp_path: Path) -> None:
    """初回表示は1回で比較し、同じ実装で試した2方式を区別する。"""
    first = {"first_return": {"ms": [12], "median_ms": 12}}
    data = _result(
        1, conditions={**_CONDITIONS, "samples": 5}, bdCtrlShpEditor=first
    )
    result = _compare(
        tmp_path,
        dict(data, tab_policy="keep"),
        dict(data, tab_policy="release"),
    )
    assert result.returncode == 0
    assert "tabs=keep" in result.stdout and "tabs=release" in result.stdout
    assert "first_return" in result.stdout


def test_scene_idle_conditions_must_match(tmp_path: Path) -> None:
    """新規シーンの遅延処理を済ませた組と通常の計測を混ぜない。"""
    common = {**_CONDITIONS, "runtime": "maya"}
    before = _result(
        10, conditions=dict(common, scene_idle="processIdleEvents")
    )
    after = _result(
        9, conditions=dict(common, scene_idle="empty_or_512_with_events")
    )
    result = _compare(tmp_path, before, after)
    assert result.returncode == 2 and "scene_idle" in result.stderr


def _selection(mode: str, *, detail: bool = False) -> dict[str, object]:
    """ツールの有無にかかわらず1,000件を選択した結果を作る。"""
    sample: dict[str, object] = {"ms": [40], "median_ms": 40}
    if detail:
        sample["parts"] = {"select": {"ms": [32], "calls": [1]}}
    data = _result(
        1,
        conditions={
            **_CONDITIONS,
            "scenario": "4-10-1",
            "samples": 1,
            "selection_detail": detail,
        },
        channel_selection=mode,
        selection={"select_1000": sample},
    )
    del data["bdCtrlShpEditor"]
    return data


def test_compare_selection(tmp_path: Path) -> None:
    """未起動との差も、異なる版のbdChannelBox同士の差も比較できる。"""
    result = _compare(tmp_path, _selection("maya"), _selection("channel"))
    assert result.returncode == 0
    assert "通常計測" in result.stdout and "select_1000" in result.stdout
    assert "selection=maya (ツール未起動)" in result.stdout
    assert "selection=channel (bdChannelBox)" in result.stdout

    old = _selection("channel", detail=True)
    new = dict(old, revisions={"tools": "xyz", "util": "new"})
    result = _compare(tmp_path, old, new, "--parts")
    assert result.returncode == 0
    assert "詳細計測" in result.stdout and "1 -> 1" in result.stdout
    assert result.stdout.count("selection=channel") == 2


@pytest.mark.parametrize(
    ("after", "reason"),
    [
        (_selection("channel", detail=True), "selection_detail"),
        (_selection("other"), "channel_selection"),
        (dict(_selection("channel"), selection={}), "select_1000"),
    ],
)
def test_reject_invalid_selection(
    tmp_path: Path, after: dict[str, object], reason: str
) -> None:
    """詳細と通常の混在や、計測対象の分からない結果を拒否する。"""
    result = _compare(tmp_path, _selection("maya"), after)
    assert result.returncode == 2
    assert not result.stdout and reason in result.stderr


def _bindings(
    *, detail: bool = False, count: int = 15, **conditions: object
) -> dict[str, object]:
    """1件の入替と2件の代表固定・変更を測った結果を作る。"""
    metrics: dict[str, object] = {}
    for name in ("select_1", "same_2", "change_2"):
        calls = 0 if name == "same_2" else 46
        sample: dict[str, object] = {"ms": [40] * count, "median_ms": 40}
        if detail:
            sample["parts"] = {
                "binding": {
                    "ms": [calls / 2] * count,
                    "calls": [calls] * count,
                }
            }
        metrics[name] = sample
    return _result(
        1,
        conditions={
            **_CONDITIONS,
            "scenario": "4-10-3",
            "samples": 15,
            "binding_detail": detail,
            **conditions,
        },
        bdCtrlShpEditor=metrics,
    )


def test_compare_bindings(tmp_path: Path) -> None:
    """代表固定での未使用を含め、3条件を区別して内訳を比較する。"""
    plain = _compare(tmp_path, _bindings(), _bindings())
    assert plain.returncode == 0 and "通常計測" in plain.stdout
    detailed = _bindings(detail=True)
    report = _compare(tmp_path, detailed, detailed, "--parts")
    assert report.returncode == 0 and "詳細計測" in report.stdout
    assert report.stdout.count("46 -> 46") == 2
    for name in ("select_1", "same_2", "change_2"):
        assert any(
            line.startswith(name) for line in report.stdout.splitlines()
        )
    mixed = _compare(tmp_path, _bindings(), detailed)
    assert mixed.returncode == 2 and "binding_detail" in mixed.stderr


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (_bindings(count=14), "試行数"),
        (_bindings(count=14, samples=14), "試行数"),
        (_bindings(binding_detail=0), "binding_detail"),
        (_bindings(binding_detail=True), "内訳"),
        (_bindings(detail=True, binding_detail=False), "内訳"),
        (dict(_bindings(), bdCtrlShpEditor={"select_1": {}}), "指標"),
    ],
)
def test_reject_invalid_bindings(
    tmp_path: Path, data: dict[str, object], reason: str
) -> None:
    """両方の記録で同じ試行や指標が欠けても比較表を出さない。"""
    result = _compare(tmp_path, data, data)
    assert result.returncode == 2 and not result.stdout
    assert reason in result.stderr and "Traceback" not in result.stderr


def _queries(
    *, detail: bool = False, **conditions: object
) -> dict[str, object]:
    """2,000件を登録し、選択後の件数に応じて本体を調べた結果を作る。"""
    metrics: dict[str, object] = {}
    for name, calls in (
        ("select_1", 1),
        ("start_1000", 1000),
        ("add_same", 1001),
        ("add_change", 1001),
        ("remove_same", 999),
        ("remove_change", 999),
        ("swap_same", 1000),
        ("swap_change", 1000),
        ("swap_all", 1000),
    ):
        sample: dict[str, object] = {"ms": [100] * 15, "median_ms": 100}
        if detail:
            sample["parts"] = {
                "inspection._inspect": {
                    "ms": [calls / 20] * 15,
                    "calls": [calls] * 15,
                }
            }
        metrics[name] = sample
    return _result(
        1,
        conditions={
            "version": "2025",
            "runtime": "standalone",
            "scenario": "4-10-5",
            "nodes": 2000,
            "samples": 15,
            "query_detail": detail,
            **conditions,
        },
        bdCtrlShpEditor=metrics,
    )


def test_compare_queries(tmp_path: Path) -> None:
    """代表固定と変更を区別し、選択後の照会回数を9操作ごとに比較する。"""
    plain = _compare(tmp_path, _queries(), _queries())
    assert plain.returncode == 0 and "通常計測" in plain.stdout
    assert "2,000件登録" in plain.stdout and "_same=代表固定" in plain.stdout
    detailed = _queries(detail=True)
    report = _compare(tmp_path, detailed, detailed, "--parts")
    assert report.returncode == 0 and "詳細計測" in report.stdout
    assert report.stdout.count("inspection._inspect") == 9
    assert report.stdout.count("1001 -> 1001") == 2
    assert report.stdout.count("999 -> 999") == 2
    assert report.stdout.count("1000 -> 1000") == 4
    mixed = _compare(tmp_path, _queries(), detailed)
    assert mixed.returncode == 2 and "query_detail" in mixed.stderr


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (_queries(nodes=1001), "登録数"),
        (_queries(samples=14), "試行数"),
        (_queries(query_detail=0), "query_detail"),
        (_queries(query_detail=True), "内訳"),
        (_queries(detail=True, query_detail=False), "内訳"),
        (dict(_queries(), bdCtrlShpEditor={"select_1": {}}), "指標"),
        (dict(_queries(), bdChannelBox={}), "指標"),
    ],
)
def test_reject_invalid_queries(
    tmp_path: Path, data: dict[str, object], reason: str
) -> None:
    """登録数・試行数・内訳・指標の誤りを比較前に検出する。"""
    result = _compare(tmp_path, data, data)
    assert result.returncode == 2 and not result.stdout
    assert reason in result.stderr and "Traceback" not in result.stderr


def _drags(
    *,
    detail: bool = False,
    peak: int = 3,
    parts: dict[str, object] | None = None,
    **conditions: object,
) -> dict[str, object]:
    """初回と最長の試行で時間の内訳が異なる左・中ドラッグを作る。"""
    ms = [5] * 15
    ms[peak - 1] = 95
    sample: dict[str, object] = {"ms": ms, "median_ms": 5}
    if detail:
        sample["parts"] = {
            "gesture": {"ms": [3] * 15, "calls": [1] * 15},
            "events": {"ms": [t - 3 for t in ms], "calls": [1] * 15},
        }
    if parts is not None:
        sample["parts"] = parts
    return _result(
        1,
        conditions={
            "version": "2025",
            "runtime": "maya",
            "scenario": "4-10-7",
            "nodes": 1001,
            "samples": 15,
            "warmup": 0,
            "drag_detail": detail,
            "drag_idle": False,
            "drag_sequence": False,
            **conditions,
        },
        bdCtrlShpEditor={
            f"{button}_{phase}": sample
            for button in ("left", "middle")
            for phase in ("begin", "move", "commit")
        },
    )


def test_compare_drags(tmp_path: Path) -> None:
    """開始区間の初回と最長を両ファイルそれぞれの試行番号で表示する。"""
    plain = _compare(tmp_path, _drags(), _drags(), "--parts")
    assert plain.returncode == 0 and "通常計測" in plain.stdout
    assert "1,001件登録・1件選択" in plain.stdout
    assert plain.stdout.count("最長 #3 95.000ms") == 4
    assert "gesture=" not in plain.stdout

    before = _drags(detail=True)
    after = _drags(detail=True, peak=15)
    report = _compare(tmp_path, before, after, "--parts")
    assert report.returncode == 0 and "詳細計測" in report.stdout
    first = "初回 #1 5.000ms (gesture=3.000 events=2.000)"
    assert report.stdout.count(first) == 4
    for peak in (3, 15):
        line = f"最長 #{peak} 95.000ms (gesture=3.000 events=92.000)"
        assert report.stdout.count(line) == 2
    assert "最長" not in _compare(tmp_path, before, after).stdout
    mixed = _compare(tmp_path, _drags(), _drags(drag_idle=True))
    assert mixed.returncode == 2 and "drag_idle" in mixed.stderr


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (_drags(nodes=2000), "登録数"),
        (_drags(samples=30), "試行数"),
        (_drags(warmup=False), "warmup"),
        (_drags(drag_idle=1), "drag_idle"),
        (_drags(drag_sequence=None), "drag_sequence"),
        (_drags(drag_detail=0), "drag_detail"),
        (_drags(detail=True, drag_detail=False), "内訳"),
        (_drags(detail=True, parts={"events": {}}), "gesture"),
        (
            _drags(
                detail=True,
                parts={"gesture": {"ms": [1], "calls": [1]}, "events": {}},
            ),
            "件数",
        ),
        (dict(_drags(), bdCtrlShpEditor={"left_begin": {}}), "指標"),
        (dict(_drags(), bdChannelBox={}), "指標"),
    ],
)
def test_reject_invalid_drags(
    tmp_path: Path, data: dict[str, object], reason: str
) -> None:
    """条件の欠損や、同じ試行で処理時間を対応付けられない内訳を拒否する。"""
    result = _compare(tmp_path, data, data, "--parts")
    assert result.returncode == 2 and not result.stdout
    assert reason in result.stderr and "Traceback" not in result.stderr


def test_compare_parts(tmp_path: Path) -> None:
    """基準値がゼロの時間と比較先に存在しない内訳を区別する。"""
    before = _result(
        1,
        parts={
            "binding": {"ms": [0], "calls": [0]},
            "lookup": {"ms": [0.5], "calls": [4]},
        },
    )
    after = _result(2, parts={"binding": {"ms": [1], "calls": [59]}})
    plain = _compare(tmp_path, before, after)
    assert plain.returncode == 0 and "lookup" not in plain.stdout
    result = _compare(tmp_path, before, after, "--parts")
    assert result.returncode == 0
    assert "+1.000 -- 0 -> 59" in " ".join(result.stdout.split())
    assert "4 -> --" in result.stdout


def test_short_series(tmp_path: Path) -> None:
    """両方のファイルで同じ試行が欠けても、記録した条件との違いを検出する。"""
    data = _result(1, 2, conditions={**_CONDITIONS, "samples": 3})
    result = _compare(tmp_path, data, data)
    assert result.returncode == 2
    assert "試行数" in result.stderr


@pytest.mark.parametrize(
    ("after", "reason"),
    [
        (_result(1, success=False), "成功"),
        ({"success": True, "version": "2025"}, "計測条件"),
        (_result(1, conditions={**_CONDITIONS, "count": 10}), "count"),
        (_result(1, conditions={**_CONDITIONS, "runtime": "maya"}), "runtime"),
        (_result(1, bdCtrlShpEditor={"other": {}}), "指標"),
        (_result(1, 2), "試行数"),
        (_result(-1), "計測時間"),
        (_result(float("nan")), "計測時間"),
        (
            _result(
                1, bdCtrlShpEditor={"select_1": {"ms": [2], "median_ms": 1}}
            ),
            "中央値",
        ),
        (_result(1, parts={"row": {"ms": [1], "calls": [True]}}), "呼び出し"),
        (_result(1, parts={"row": {"ms": [1], "calls": []}}), "呼び出し"),
    ],
)
def test_reject_incompatible(
    tmp_path: Path, after: dict[str, object], reason: str
) -> None:
    """比較できないときは途中の数値を一切出さず原因を伝える。"""
    result = _compare(tmp_path, _result(1), after)
    assert result.returncode == 2
    assert not result.stdout
    assert reason in result.stderr and "Traceback" not in result.stderr
