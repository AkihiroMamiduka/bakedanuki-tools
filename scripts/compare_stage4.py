# coding: utf-8
"""第4段階の同じ条件で計測した2つのresult.jsonを比較する。"""

from __future__ import annotations

import argparse
import json
from math import isfinite
from pathlib import Path
from statistics import median
import sys

_TOOLS = ("bdCtrlShpEditor", "bdChannelBox")
_SELECTION_MODES = {"maya": "ツール未起動", "channel": "bdChannelBox"}
_BINDING_METRICS = {"select_1", "same_2", "change_2"}
_QUERY_METRICS = {
    "select_1",
    "start_1000",
    "add_same",
    "add_change",
    "remove_same",
    "remove_change",
    "swap_same",
    "swap_change",
    "swap_all",
}
_DRAG_METRICS = {
    f"{button}_{step}"
    for button in ("left", "middle")
    for step in ("begin", "move", "commit")
}
_LADDER_METRICS = {
    f"{button}_{step}_{count}"
    for button in ("left", "middle")
    for step in ("begin", "move", "vertical", "shifted", "commit")
    for count in (1, 100, 1000)
}


def _time(value: object) -> bool:
    """真偽値や非有限値を除いた経過時間だけを受け付ける。"""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value >= 0
    )


def _validate(name, sample, count=None) -> None:
    """時間と中央値、内訳ごとの時間・回数が同じ試行を表すことを確認する。"""
    if not name.strip() or not isinstance(sample, dict):
        raise ValueError(f"不正な指標 {name!r}")
    ms = sample.get("ms")
    if not isinstance(ms, list) or not ms or not all(map(_time, ms)):
        raise ValueError(f"{name} の計測時間が不正です")
    if count is not None:
        calls = sample.get("calls")
        if (
            len(ms) != count
            or not isinstance(calls, list)
            or len(calls) != count
            or any(
                type(n) is not int or n < 0 or (n == 0 and t != 0)
                for n, t in zip(calls, ms)
            )
        ):
            raise ValueError(
                f"{name} の内訳の件数または呼び出し回数が不正です"
            )
        return

    if not _time(sample.get("median_ms")) or sample["median_ms"] != median(ms):
        raise ValueError(f"{name} の中央値と計測時間が一致しません")
    parts = sample.get("parts", {})
    if not isinstance(parts, dict):
        raise ValueError(f"{name} の内訳が不正です")
    for key, values in parts.items():
        if not key.strip():
            raise ValueError(f"{name} の内訳名がありません")
        _validate(f"{name}/{key}", values, len(ms))


def _load(path: Path) -> dict:
    """比較に必要な情報が揃った成功結果だけを読み取る。"""
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict) or result.get("success") is not True:
        raise ValueError(f"{path} の計測は成功していません")
    conditions = result.get("conditions")
    if (
        not isinstance(conditions, dict)
        or type(conditions.get("version")) not in (str, int)
        or not str(conditions["version"]).strip()
        or not isinstance(conditions.get("runtime"), str)
        or not conditions["runtime"].strip()
    ):
        raise ValueError(f"{path} に有効な計測条件がありません")
    samples = conditions.get("samples")
    if "samples" in conditions and (type(samples) is not int or samples < 1):
        raise ValueError(f"{path} の試行数が不正です")
    if conditions.get("scenario") == "4-10-1":
        # 未起動時と起動時のどちらも、同じ1,000件の選択操作を比較する
        mode = result.get("channel_selection")
        if not isinstance(mode, str) or mode not in _SELECTION_MODES:
            raise ValueError(f"{path} のchannel_selectionが不正です")
        if type(conditions.get("selection_detail")) is not bool:
            raise ValueError(f"{path} のselection_detailが不正です")
        metrics = result.get("selection")
        if not isinstance(metrics, dict) or metrics.keys() != {"select_1000"}:
            raise ValueError(f"{path} の選択指標にはselect_1000が必要です")
    elif conditions.get("scenario") == "4-11-7":
        path_data = conditions.get("drag_path")
        dy = path_data.get("dy") if isinstance(path_data, dict) else None
        if type(dy) is not int or dy >= 0:
            raise ValueError(f"{path} のラダーの上方向の移動量が不正です")
        if "pause_ms" in path_data:
            pause = path_data["pause_ms"]
            if type(pause) is not int or pause < 0:
                raise ValueError(f"{path} の方向転換前の静止時間が不正です")
        # 両側から同じ区間が欠けた場合も計測漏れとして扱う
        for tool in _TOOLS:
            metrics = result.get(tool)
            if not isinstance(metrics, dict) or not _LADDER_METRICS.issubset(
                metrics
            ):
                raise ValueError(
                    f"{path} の{tool}のラダー指標が不足しています"
                )
    elif conditions.get("scenario") in ("4-10-3", "4-10-5", "4-10-7"):
        # 両ファイルで同じ条件が欠けていても、異なる操作を混同しない
        drag = conditions["scenario"] == "4-10-7"
        if drag:
            nodes = conditions.get("nodes")
            if type(nodes) is not int or nodes != 1001:
                raise ValueError(f"{path} の登録数は1,001件必要です")
            warmup = conditions.get("warmup")
            if type(warmup) is not int or warmup != 0:
                raise ValueError(f"{path} のwarmupは0にしてください")
            for flag in ("drag_idle", "drag_sequence"):
                if type(conditions.get(flag)) is not bool:
                    raise ValueError(f"{path} の{flag}が不正です")
            key, expected = "drag_detail", _DRAG_METRICS
        elif conditions["scenario"] == "4-10-5":
            nodes = conditions.get("nodes")
            if type(nodes) is not int or nodes != 2000:
                raise ValueError(f"{path} の登録数は2,000件必要です")
            key, expected = "query_detail", _QUERY_METRICS
        else:
            key, expected = "binding_detail", _BINDING_METRICS
        detail = conditions.get(key)
        if type(detail) is not bool:
            raise ValueError(f"{path} の{key}が不正です")
        if samples != 15:
            raise ValueError(f"{path} の試行数は15回必要です")
        metrics = result.get("bdCtrlShpEditor")
        if (
            not isinstance(metrics, dict)
            or metrics.keys() != expected
            or "bdChannelBox" in result
            or "selection" in result
        ):
            raise ValueError(f"{path} の操作の指標が不正です")
        for name, sample in metrics.items():
            if (
                not isinstance(sample, dict)
                or ("parts" in sample) != detail
                or (detail and not sample["parts"])
            ):
                raise ValueError(f"{path} の{name}の内訳が{key}と一致しません")
            if drag and detail:
                parts = sample["parts"]
                if (
                    not isinstance(parts, dict)
                    or "gesture" not in parts
                    or "events" not in parts
                ):
                    raise ValueError(
                        f"{path} の{name}にgestureとeventsが必要です"
                    )
    revisions = result.get("revisions")
    if not isinstance(revisions, dict) or not all(
        isinstance(revisions.get(key), str) and revisions[key].strip()
        for key in ("tools", "util")
    ):
        raise ValueError(f"{path} に両リポジトリの版が必要です")
    if "exit" not in result or type(result["exit"]) not in (int, type(None)):
        raise ValueError(f"{path} の終了状態が不明です")
    if result["exit"] != 0:
        print(
            f"警告 {path} の正常終了は未確認です (exit={result['exit']})",
            file=sys.stderr,
        )
    return result


def _summary(ms) -> str:
    """1回の操作の中央値と最小・最大をミリ秒で示す。"""
    return f"{median(ms):.3f} [{min(ms):.3f}..{max(ms):.3f}]"


def _drag_start(sample: dict) -> str:
    """初回と開始時間が最長の回で、操作とイベントの同じ試行を対応付ける。"""
    ms = sample["ms"]
    parts = sample.get("parts")

    def trial(index: int) -> str:
        """先頭を1回目とし、詳細計測時は操作と直後のイベント処理も示す。"""
        label = f"#{index + 1} {ms[index]:.3f}ms"
        if parts:
            label += (
                f" (gesture={parts['gesture']['ms'][index]:.3f}"
                f" events={parts['events']['ms'][index]:.3f})"
            )
        return label

    return f"初回 {trial(0)}  最長 {trial(ms.index(max(ms)))}"


def _row(name, before, after, *, part=False) -> str:
    """前後の中央値から差分を求め、片側欠測や基準値ゼロを明示する。"""
    left = _summary(before["ms"]) if before else "--"
    right = _summary(after["ms"]) if after else "--"
    change = rate = "--"
    if before and after:
        base = median(before["ms"])
        delta = median(after["ms"]) - base
        change = f"{delta:+.3f}"
        if base:
            rate = f"{delta / base:+.1%}"
    line = f"{name:<30} {left:>28} {right:>28} {change:>10} {rate:>8}"
    if part:
        old = median(before["calls"]) if before else "--"
        new = median(after["calls"]) if after else "--"
        line += f"  {old} -> {new}"
    return line


def _compare(before, after, *, parts: bool) -> str:
    """条件や試行数の異なる結果を混ぜずに比較表を作る。"""
    a, b = before["conditions"], after["conditions"]
    # キーの並びは無視し、真偽値と数値や欠損とnullは区別する
    for key in sorted(a.keys() | b.keys()):
        values = [
            (
                json.dumps(c[key], sort_keys=True, allow_nan=False)
                if key in c
                else "(missing)"
            )
            for c in (a, b)
        ]
        if values[0] != values[1]:
            raise ValueError(
                f"計測条件 {key} が異なります {values[0]} / {values[1]}"
            )

    # 両方の結果にある全指標を検証してから、一括で出力する
    selection = a.get("scenario") == "4-10-1"
    drag = a.get("scenario") == "4-10-7"
    tools = (
        ["selection"]
        if selection
        else [tool for tool in _TOOLS if tool in before or tool in after]
    )
    if not tools:
        raise ValueError("比較するツールがありません")
    lines = [f"Maya {a['version']}  {a['runtime']}"]
    if selection:
        lines[0] += "  詳細計測" if a["selection_detail"] else "  通常計測"
    elif a.get("scenario") == "4-11-7":
        # 導入後の操作調整では、比較元でも同じ段を切り替える
        modes = before.get("ladder"), after.get("ladder")
        if modes == ("after", "after"):
            lines[0] += "  ラダー導入済み同士"
        elif modes != ("before", "after"):
            raise ValueError(
                "ラダー導入前、導入後の順か、導入済み同士で指定してください"
            )
        lines.append(
            f"vertical=上へ{-a['drag_path']['dy']}px  shifted=その後の横移動  "
            "加算は+1→+10、乗算は×2→×10の感度で比較"
        )
        pause = a["drag_path"].get("pause_ms")
        if pause is None:
            lines.append("方向転換前の静止時間は未記録です")
        else:
            lines.append(f"方向転換前の静止は各{pause}ms（計測外）")
    elif a.get("scenario") == "4-10-3":
        lines[0] += "  詳細計測" if a["binding_detail"] else "  通常計測"
        lines.append(
            "select_1=1件入替  same_2=2件代表固定  change_2=2件代表変更"
        )
    elif a.get("scenario") == "4-10-5":
        lines[0] += "  詳細計測" if a["query_detail"] else "  通常計測"
        lines.append(
            "2,000件登録  select_1=1件入替  start_1000=1,000件選択  "
            "swap_all=全件入替"
        )
        lines.append(
            "add=1件追加  remove=1件解除  swap=1件入替  "
            "_same=代表固定  _change=代表変更"
        )
    elif drag:
        lines[0] += "  詳細計測" if a["drag_detail"] else "  通常計測"
        lines.append(
            "1,001件登録・1件選択  左・中ドラッグを初回から各15回  "
            f"drag_idle={a['drag_idle']}  drag_sequence={a['drag_sequence']}"
        )
    for name, result in (("Before", before), ("After", after)):
        rev = result["revisions"]
        policy = result.get("tab_policy")
        suffix = f"  tabs={policy}" if policy else ""
        if selection:
            mode = result["channel_selection"]
            suffix = f"  selection={mode} ({_SELECTION_MODES[mode]})"
        lines.append(
            f"{name}  tools={rev['tools']}  util={rev['util']}{suffix}"
        )
    for tool in tools:
        old, new = before.get(tool), after.get(tool)
        if not all(isinstance(d, dict) and d for d in (old, new)):
            raise ValueError(f"{tool} の計測結果がありません")
        missing = old.keys() ^ new.keys()
        if missing:
            raise ValueError(f"{tool} の指標が一致しません {sorted(missing)}")
        lines.append(
            f"\n{tool}   中央値 [最小..最大] (ms)   差分は変更後－変更前"
        )
        header = (
            f"{'Metric':<30} {'Before':>28} {'After':>28}"
            f" {'Delta':>10} {'Change':>8}"
        )
        lines.append(header + ("  Calls (median)" if parts else ""))
        for name, left in old.items():
            right = new[name]
            for sample in (left, right):
                _validate(name, sample)
            first = name == "show" or name.startswith("first_")
            expected = 1 if first else a.get("samples")
            if len(left["ms"]) != len(right["ms"]) or (
                expected is not None and len(left["ms"]) != expected
            ):
                raise ValueError(f"{tool}/{name} の試行数が一致しません")
            lines.append(_row(name, left, right))
            if parts:
                if drag and name.endswith("_begin"):
                    lines.append(f"  Before  {_drag_start(left)}")
                    lines.append(f"  After   {_drag_start(right)}")
                x, y = left.get("parts", {}), right.get("parts", {})
                for key in sorted(x.keys() | y.keys()):
                    # 両方の全試行で未使用なら省き、変更後に0回になった処理は残す
                    if (
                        key in x
                        and key in y
                        and not (any(x[key]["calls"]) or any(y[key]["calls"]))
                    ):
                        continue
                    lines.append(
                        _row(f"  {key}", x.get(key), y.get(key), part=True)
                    )
    return "\n".join(lines)


def _main() -> None:
    """変更前後のresult.jsonを読み込み、比較できない場合は理由を返す。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument(
        "--parts", action="store_true", help="内訳と呼び出し回数を表示"
    )
    args = parser.parse_args()
    try:
        print(
            _compare(_load(args.before), _load(args.after), parts=args.parts)
        )
    except (OSError, ValueError, OverflowError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    _main()
