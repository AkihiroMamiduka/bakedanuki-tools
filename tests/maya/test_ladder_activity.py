# coding: utf-8
"""両ツールでラダーの段変更と横移動に伴うMaya操作を区別する。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import cast

from maya import cmds
import pytest

from scripts._stage4_drag import exercise_drags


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
    from bd_util.ui import ValueDrag

    calls: Counter[str] = Counter()

    def watch(owner: object, method: str, label: str) -> None:
        """通常の検証と書き込みは実行し、表示中の読取りだけを別に集計する。"""
        original = cast(Callable[..., object], getattr(owner, method))

        def count(*args: object, **kwargs: object) -> object:
            """呼び出しの前後で実値の読取り回数を比較する。"""
            calls[label] += 1
            before = calls["read"]
            result = original(*args, **kwargs)
            if label in ("current", "delta"):
                calls["display_reads"] += calls["read"] - before
            return result

        monkeypatch.setattr(owner, method, count)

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
        watch(attribute_edit, "_resolve_cube", "resolve")
        watch(getattr(window, "_StepLadder"), "applied_delta", "delta")
        watch(_value_edit, "read_value", "read")
        value = getattr(_value_edit, "_Value")
        watch(value, "queue", "preview")
    watch(value, "available", "validate")
    return calls


@pytest.mark.parametrize("channel", [False, True], ids=["editor", "channel"])
def test_ladder_activity(
    monkeypatch: pytest.MonkeyPatch, channel: bool
) -> None:
    """加算・乗算の各区間での対象解決、検証、仮反映と表示用の照会を検査する。"""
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

        # 実値照合やUndoの呼び出しを含めず、イベント処理までを一つの区間にする
        calls = _observe(monkeypatch, channel)
        phases: dict[str, Counter[str]] = {}

        def measure(key: str, operation: Callable[[], None]) -> None:
            """開始、移動、段変更、段変更後の移動、確定を分けて記録する。"""
            calls.clear()
            operation()
            _flush()
            phases[key] = calls.copy()

        exercise_drags(panel, nodes, measure, _flush, ladder=True)
    finally:
        if isinstance(panel, CtrlShpEditorWindow):
            panel.dock_closed.emit()
        else:
            panel.dispose()
            panel.close()
        panel.deleteLater()
        _flush()
        scene(new=True, force=True)

    # 何も呼ばれないことが期待値の段変更でも、実際に計測したことを確認する
    for button in ("left", "middle"):
        for phase in ("begin", "move", "vertical", "shifted", "commit"):
            key = f"{button}_{phase}"
            sample = phases[key]
            moving = phase in ("move", "shifted")
            assert sample["candidates"] == int(phase == "begin"), key
            assert sample["display_reads"] == 0, key
            if phase == "begin":
                assert sample["resolve"] == len(nodes), sample
                assert sample["current"] == 1
            elif phase == "commit":
                # 確定前の全件検証と、仮反映を開始値へ戻す直前の検証
                assert sample["validate"] == 2 * len(nodes), sample
                if not channel:
                    assert sample["resolve"] == len(nodes), sample
            elif moving:
                assert sample["resolve"] == 0
                assert sample["validate"] == sample["preview"] == len(nodes)
                assert sample["current"] == 1
                assert sample["delta"] == int(button == "left")
            else:
                assert not sample, sample
