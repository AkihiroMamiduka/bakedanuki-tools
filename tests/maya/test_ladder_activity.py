# coding: utf-8
"""両ツールでラダーの段変更と横移動に伴うMaya操作を区別する。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Literal, cast

from maya import cmds
import pytest

from scripts import _stage4_drag
from scripts._stage4_profile import Recorder

if TYPE_CHECKING:
    from bd_tools.bd_channel_box.widget import ChannelBoxWidget
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow


def _flush() -> None:
    """値の同期と遅延削除を性能計測と同じ順で処理する。"""
    from bd_util.ui import qt

    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _observe(monkeypatch: pytest.MonkeyPatch, channel: bool) -> Counter[str]:
    """編集と情報窓の処理を区別し、各操作区間での実際の呼び出しを数える。"""
    from bd_tools.bd_channel_box import controller
    from bd_tools.bd_ctrl_shp_editor import window
    from bd_util.maya.ctrl_shp import _value_edit, attribute_edit
    from bd_util.maya.ui.binding import plugs_drag_edit
    from bd_util.maya.ui.binding._float_plug_value import FloatPlugValue
    from bd_util.py.value_ladder import StepLadder
    from bd_util.ui import ValueDrag, ValueDragInfo, ValueLadder

    calls: Counter[str] = Counter()

    def watch(owner: object, method: str, label: str) -> None:
        """通常の検証と書き込みは実行し、表示中の読取りだけを別に集計する。"""
        original = cast(Callable[..., object], getattr(owner, method))

        def count(*args: object, **kwargs: object) -> object:
            """呼び出しの前後で実値の読取り回数を比較する。"""
            calls[label] += 1
            before = calls["read"]
            result = original(*args, **kwargs)
            if label in ("current", "delta", "info"):
                calls["display_reads"] += calls["read"] - before
            return result

        monkeypatch.setattr(owner, method, count)

    # ラダー本体の配置・再描画要求と、情報窓の追従を区別する
    watch(ValueLadder, "move", "place")
    watch(ValueLadder, "update", "redraw")
    watch(ValueDragInfo, "display", "info")

    # 初期候補と、情報窓の現在値・増減量を監視する
    watch(StepLadder, "__post_init__", "candidates")
    watch(ValueDrag, "_current_text", "current")
    watch(FloatPlugValue, "read", "read")
    watch(cmds, "getAttr", "read")
    if channel:
        watch(controller, "resolve_float_plug", "resolve")
        watch(getattr(controller, "_StepDrag"), "applied_delta", "delta")
        value = getattr(plugs_drag_edit, "_Value")
        watch(value, "write", "preview")
    else:
        watch(attribute_edit, "_resolve_shape", "resolve")
        watch(getattr(window, "_StepLadder"), "applied_delta", "delta")
        watch(_value_edit, "read_value", "read")
        value = getattr(_value_edit, "_Value")
        watch(value, "queue", "preview")
    watch(value, "available", "validate")
    return calls


@contextmanager
def _ladder_panel(
    channel: bool,
) -> Generator[
    tuple[ChannelBoxWidget | CtrlShpEditorWindow, tuple[str, str]], None, None
]:
    """両ツールで同じ2件を選択し、検査後にパネルとシーンを破棄する。"""
    from bd_tools.bd_channel_box.widget import ChannelBoxWidget
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.ui import qt

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    cmds.currentUnit(linear="cm")
    nodes = ("ladderFirst", "ladderLast")
    for index, node in enumerate(nodes, 1):
        cmds.createNode("transform", name=node, skipSelect=True)
        cast(Callable[[str, float], None], cmds.setAttr)(
            node + ".translateX", float(index)
        )
    panel = ChannelBoxWidget() if channel else CtrlShpEditorWindow()
    try:
        if isinstance(panel, CtrlShpEditorWindow):
            qt.QWidget.setVisible(panel, True)
            panel.dock_attached.emit()
            panel.editor.add_controllers(*nodes)
            panel.editor.set_shape(*nodes, shape_type="Cube")
        else:
            panel.resize(420, 650)
            panel.show()
        cmds.select(*nodes, replace=True)
        panel.refresh()
        _flush()
        yield panel, nodes
    finally:
        if isinstance(panel, CtrlShpEditorWindow):
            panel.dock_closed.emit()
        else:
            panel.dispose()
            panel.close()
        panel.deleteLater()
        _flush()
        scene(new=True, force=True)


@pytest.mark.parametrize("channel", [False, True], ids=["editor", "channel"])
def test_ladder_activity(
    monkeypatch: pytest.MonkeyPatch, channel: bool
) -> None:
    """加算・乗算の各区間での対象解決、検証、仮反映と表示用の照会を検査する。"""
    with _ladder_panel(channel) as (panel, nodes):
        # 実値照合やUndoの呼び出しを含めず、イベント処理までを一つの区間にする
        calls = _observe(monkeypatch, channel)
        phases: dict[str, Counter[str]] = {}

        def measure(key: str, operation: Callable[[], None]) -> None:
            """開始、移動、段変更、段変更後の移動、確定を分けて記録する。"""
            calls.clear()
            operation()
            _flush()
            phases[key] = calls.copy()

        # 静止中の枠の変更では、候補や表示値の取得も本体の描き直しも不要
        wait = _stage4_drag.wait_ladder_unlock

        def check_pause() -> None:
            """操作後の実値照合を除き、方向を選び直せるまでの処理を調べる。"""
            calls.clear()
            wait()
            assert not calls, calls

        monkeypatch.setattr(_stage4_drag, "wait_ladder_unlock", check_pause)
        _stage4_drag.exercise_drags(panel, nodes, measure, _flush, ladder=True)

    # 段変更では情報窓の追従とラダーの再描画要求だけを許す
    for button in ("left", "middle"):
        for phase in ("begin", "move", "vertical", "shifted", "commit"):
            key = f"{button}_{phase}"
            sample = phases[key]
            moving = phase in ("move", "shifted")
            assert sample["candidates"] == int(phase == "begin"), key
            assert sample["display_reads"] == 0, key
            assert sample["place"] == int(phase == "begin"), key
            if phase == "begin":
                assert sample["resolve"] == len(nodes), sample
                assert sample["current"] == 1
            elif phase == "commit":
                # 確定前の全件検証と、仮反映を開始値へ戻す直前の検証
                assert sample["validate"] == 2 * len(nodes), sample
                if not channel:
                    assert sample["resolve"] == len(nodes), sample
            elif moving:
                assert sample["redraw"] == 0 and sample["info"] == 1, sample
                assert sample["resolve"] == 0
                assert sample["validate"] == sample["preview"] == len(nodes)
                assert sample["current"] == 1
                assert sample["delta"] == int(button == "left")
            else:
                # 新旧の段と赤線を更新し、値は再取得せず情報窓だけを動かす
                assert 1 <= sample["redraw"] <= 4, sample
                assert sample == Counter(info=1, redraw=sample["redraw"])


@pytest.mark.parametrize("channel", [False, True], ids=["editor", "channel"])
@pytest.mark.parametrize("response", ["continuous", "pause", "step"])
def test_ladder_response(
    monkeypatch: pytest.MonkeyPatch,
    channel: bool,
    response: Literal["continuous", "pause", "step"],
) -> None:
    """静止を計測外に置き、再開直後と後続2回の入力・イベント処理を分ける。"""
    meter = Recorder(_flush, samples=1, warmup=0, split_drag=True)
    trace: list[str] = []
    wait = _stage4_drag.wait_ladder_unlock

    def pause() -> None:
        """静止区間の位置を記録し、実際の方向ロックも解除する。"""
        trace.append("wait")
        wait()

    def measure(key: str, operation: Callable[[], None]) -> None:
        """計測した操作の順序を静止区間と合わせて記録する。"""
        trace.append(key)
        meter.step(key, operation)

    monkeypatch.setattr(_stage4_drag, "wait_ladder_unlock", pause)
    with _ladder_panel(channel) as (panel, nodes):
        _stage4_drag.exercise_drags(
            panel, nodes, measure, _flush, ladder=True, response=response
        )

    # 段変更の有無にかかわらず、静止する条件では同じ2回分を待つ
    expected: list[str] = []
    for button in ("left", "middle"):
        expected.extend((f"{button}_begin", f"{button}_move"))
        if response != "continuous":
            expected.append("wait")
            if response == "step":
                expected.append(f"{button}_vertical")
            expected.append("wait")
        expected.extend(
            f"{button}_{phase}"
            for phase in ("resume", "next", "last", "commit")
        )
    assert trace == expected
    result = meter.report()
    assert list(result) == [key for key in expected if key != "wait"]
    for key, sample in result.items():
        parts = cast(dict[str, dict[str, list[int]]], sample["parts"])
        for part in ("gesture", "events"):
            assert parts[part]["calls"] == [1], (key, part)
