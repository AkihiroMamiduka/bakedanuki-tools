# coding: utf-8
"""専用 Maya で、アウトライナを切り替える範囲と置換件数の影響を比較する。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from time import perf_counter
from typing import TYPE_CHECKING

from bd_util.ui import qt
from maya import cmds
from maya.api import OpenMayaUI as omui
from _stage6_outliner import _Panel, temporary_mode

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow

_MODES = ("keep", "hide", "ufe", "paint")
_COUNTS = (1, 10, 100, 1000)
_STEPS = 10


def _size(panel: _Panel) -> tuple[int, int, int]:
    """開閉前後のアウトライナ幅とビューの描画サイズを記録する。"""
    view = omui.M3dView.getM3dViewFromModelPanel("modelPanel4")
    return panel.widget.width(), view.portWidth(), view.portHeight()


def _time(
    panel: _Panel,
    mode: str,
    scope: str,
    steps: int,
    change: Callable[[int], None],
) -> dict[str, object]:
    """1回の一括操作または一連の入力を、復元とその後の通知処理まで測る。"""
    before = _size(panel)
    paints = panel.paints
    elapsed = []
    start = perf_counter()
    stride = 1 if scope == "each" else steps
    for first in range(0, steps, stride):
        with temporary_mode(panel, mode):
            for i in range(first, first + stride):
                t = perf_counter()
                change(i)
                if scope != "burst":
                    panel.settle()
                elapsed.append(round((perf_counter() - t) * 1000, 3))
    total = round((perf_counter() - start) * 1000, 3)
    panel.check("keep")
    return {
        "mode": mode,
        "scope": scope,
        "total": total,
        "steps": elapsed,
        "paints": panel.paints - paints,
        "before": before,
        "after": _size(panel),
    }


def _series(
    panel: _Panel,
    trials: range,
    name: str,
    change: Callable[[int], None],
    verify: Callable[[], None],
    rows: list[dict[str, object]],
) -> None:
    """連続操作の前後1回と毎回の復元を比較し、高速ホイールも別に測る。"""
    # 各入力方法を先に1往復してから、設定の変更順をずらす
    for index in (0, 1):
        change(index)
        panel.settle()
    verify()
    for trial in trials:
        for mode in _MODES[trial:] + _MODES[:trial]:
            scopes = ["once"]
            if mode != "keep" and name != "locator":
                scopes.append("each")
            if name == "wheel":
                scopes.append("burst")
            for scope in scopes:
                cmds.flushUndo()
                row = _time(panel, mode, scope, _STEPS, change)
                row.update(trial=trial, input=name, count=2)
                rows.append(row)
                verify()


def _bulk(
    panel: _Panel,
    window: CtrlShpEditorWindow,
    nodes: Sequence[str],
    trials: range,
    change: Callable[[int], None],
    rows: list[dict[str, object]],
) -> None:
    """同じ1,001件から対象数だけを変え、各試行でCubeからCircleへ一括置換する。"""
    window.editor.add_controllers(*nodes[2:])
    window.refresh()
    panel.settle()
    target = nodes[1]
    deform = target + "BDMainShape"
    focus = target + "BDFocusBBShape"

    def verify(name: str) -> None:
        """全対象の型と呼び出し前の親選択、変形入力、先頭の枠を照合する。"""
        assert tuple(cmds.ls(selection=True)) == selected
        assert window.selected_controllers() == selected
        assert window.shape_combo.currentText() == name
        assert window.shape_icons.buttons[name].isChecked()
        for parent in selected:
            prefix = (
                "bdCtrlShp_Deformable" if parent == target else "bdCtrlShp_"
            )
            assert cmds.nodeType(parent + "BDMainShape") == prefix + name
        assert cmds.listRelatives(target, shapes=True) == [focus, deform]
        for body in (focus, deform):
            assert cmds.isConnected("driver.matrix", body + ".deformMatrix")
        assert cmds.isConnected("driver.scale", deform + ".deformScale")
        assert cmds.nodeType(nodes[-1] + "BDMainShape") == "bdCtrlShp_Cube"

    for count in _COUNTS:
        # 1件の条件にも配線した変形版を含める
        selected = (target,) if count == 1 else tuple(nodes[:count])
        cmds.select(selected, replace=True)
        panel.settle()
        verify("Cube")
        for trial in trials:
            for mode in _MODES[trial:] + _MODES[:trial]:
                cmds.flushUndo()
                row = _time(panel, mode, "once", 1, change)
                row.update(trial=trial, input="batch", count=count)
                rows.append(row)
                verify("Circle")
                cmds.undo()
                panel.settle()
                verify("Cube")
                assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def exercise_batch(
    panel: _Panel,
    nodes: Sequence[str],
    trials: range,
    records: dict[str, object],
    change: Callable[[int], None],
    window: CtrlShpEditorWindow | None,
    check: Callable[[str], None] | None,
) -> None:
    """標準ノード、アイコンとホイールの連続操作、一括置換の順に検証する。"""
    targets = tuple(nodes[:2])
    label = "locator" if window is None else "editor"
    rows: list[dict[str, object]] = []
    records[label] = rows
    records[label + "_roots"] = len(cmds.ls(assemblies=True))
    records[label + "_nodes"] = len(cmds.ls(dag=True))

    def verify() -> None:
        """同じ親2件に対する往復操作の終点を検査する。"""
        assert tuple(cmds.ls(selection=True)) == targets
        if check:
            check("Cube")
        else:
            for parent in targets:
                assert cmds.nodeType(parent + "Shape") == "locator"

    if window is None:
        _series(panel, trials, "locator", change, verify, rows)
        return

    combo = window.shape_combo
    combo.set_wheel_editing_without_focus(True)
    # 表示順の変更で往復する形状が変わるため、計測結果に両方の名前を残す
    cube_index = combo.findText("Cube")
    assert 0 < cube_index < combo.count() - 1
    next_shape = combo.itemText(cube_index + 1)
    records["wheel_shapes"] = ("Cube", next_shape)

    def icon(i: int) -> None:
        """アイコンでCubeとCircleを往復する。"""
        change(i)
        assert combo.currentText() == ("Circle" if i % 2 == 0 else "Cube")

    def wheel(i: int) -> None:
        """Cubeと次の候補をホイール1ノッチずつで往復する。"""
        point = combo.rect().center()
        delta = -120 if i % 2 == 0 else 120
        event = qt.QtGui.QWheelEvent(
            qt.QPointF(point),
            qt.QPointF(combo.mapToGlobal(point)),
            qt.QPoint(),
            qt.QPoint(0, delta),
            qt.Qt.MouseButton.NoButton,
            qt.Qt.KeyboardModifier.NoModifier,
            qt.Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        qt.QApplication.sendEvent(combo, event)
        assert event.isAccepted()
        assert combo.currentText() == (next_shape if delta < 0 else "Cube")

    _series(panel, trials, "icon", icon, verify, rows)
    _series(panel, trials, "wheel", wheel, verify, rows)
    _bulk(panel, window, nodes, trials, change, rows)
