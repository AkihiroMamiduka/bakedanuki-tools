# coding: utf-8
"""選択変更時のシェイプ照会と代表への再接続を少数のCubeで検証する。"""

from collections.abc import Callable
import gc
from typing import cast

import pytest
from maya import cmds

from scripts._stage4_profile import Recorder
from scripts._stage4_query import exercise_query
from scripts._stage5_editor import exercise_cube_selection, measure_cube_checks


def _flush() -> None:
    """選択通知に伴う属性行の更新と遅延削除を処理する。"""
    from bd_util.ui import qt

    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def test_editor_query_profile() -> None:
    """追加・解除・入れ替えの各試行で選択先だけを計測する。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.ui import qt

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    panel = CtrlShpEditorWindow()
    # 連続する2試行で、元の選択へ戻す操作が混ざらないことも確かめる
    meter = Recorder(_flush, samples=2)
    try:
        qt.QWidget.setVisible(panel, True)
        panel.dock_attached.emit()
        nodes = [f"sample{i:04d}" for i in range(8)]
        for name in nodes:
            cmds.createNode("transform", name=name, skipSelect=True)
        panel.editor.add_controllers(*nodes)
        panel.editor.set_shape(*nodes, shape_type="Cube")
        panel.refresh()
        _flush()
        with meter.profile(editor=True, query=True):
            selection = exercise_query(panel, nodes, meter, _flush)
    finally:
        panel.dock_closed.emit()
        panel.deleteLater()
        _flush()
        scene(new=True, force=True)

    # 選択が重なる件数にかかわらず、全候補で本体と追加属性の照会を共有する
    targets = {
        "select_1": (1, 0),
        "start_4": (4, 1),
        "add_same": (5, 4),
        "add_change": (5, 4),
        "remove_same": (3, 3),
        "remove_change": (3, 3),
        "swap_same": (4, 3),
        "swap_change": (4, 3),
        "swap_all": (4, 0),
    }
    result = meter.report()
    assert result.keys() == selection.keys() == targets.keys()
    for name, (count, common) in targets.items():
        order = cast(dict[str, object], selection[name])
        assert order["common"] == common
        assert order["representative_changed"] == (not name.endswith("_same"))
        parts = cast(dict[str, dict[str, list[int]]], result[name]["parts"])
        expected = {
            "Editor._registered": 1,
            "editor.inspect_node_selection": 1,
            "editor._transform": 0,
            "ControllerTree._sync_rows": 0,
            "ControllerQuery.shape_states": 0,
            "ControllerQuery.shape_summaries": 1,
            "ControllerQuery.preview_shape": 0,
            "ControllerQuery.preview_shapes": 1,
            "ShapeQuery.__init__": 1,
            "inspection._inspect": count,
            "operation.user_attributes": count,
            "_ExistingNodeAccessor.__call__": (
                0 if name.endswith("_same") else 1
            ),
            "ShapeAttributes._bind_row": 0 if name.endswith("_same") else 46,
        }
        for label, calls in expected.items():
            assert parts[label]["calls"] == [calls, calls], (name, label)


def test_cube_selection_profile() -> None:
    """通常版の初回と反復を分け、選択通知と遅延更新の照会回数を確認する。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.maya.ctrl_shp import ShapeQuery
    from bd_util.ui import qt

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    original = ShapeQuery.preview_shapes
    meter = Recorder(_flush, samples=2, warmup=0, split_selection=True)
    checks = Recorder(lambda: None, samples=2, warmup=0)
    nodes = [f"sample{i:04d}" for i in range(4)]
    try:
        # Window生成時に登録される選択通知から計測する
        with meter.profile(editor=True):
            panel = CtrlShpEditorWindow()
            try:
                qt.QWidget.setVisible(panel, True)
                panel.dock_attached.emit()
                for name in nodes:
                    cmds.createNode("transform", name=name, skipSelect=True)
                panel.editor.add_controllers(*nodes)
                panel.editor.set_shape(*nodes, shape_type="Cube")
                panel.refresh()
                _flush()
                exercise_cube_selection(panel, nodes, meter, _flush, (1, 3))
            finally:
                panel.dock_closed.emit()
                panel.deleteLater()
                _flush()
        measure_cube_checks(nodes[:3], checks)
    finally:
        scene(new=True, force=True)
    assert ShapeQuery.preview_shapes is original

    # 代表の交替ごとに1回照会し、形状の46行だけを接続する
    timings = meter.report()
    operations = checks.report()
    for prefix, repeats in (("first_", 1), ("", 2)):
        for count in (1, 3):
            record = timings[f"{prefix}normal_{count}"]
            parts = cast(dict[str, dict[str, list[int]]], record["parts"])
            for key, calls in (
                ("select.CtrlShpEditorWindow._maya_selected", 1),
                ("events.ShapeQuery.__init__", 1),
                ("events.ShapeQuery.preview_shape", 0),
                ("events.ShapeQuery.preview_shapes", 1),
                ("events.ShapeAttributes._bind_row", 46),
            ):
                assert parts[key]["calls"] == [calls] * repeats
        for key in ("preview", "protect", "connections"):
            values = cast(list[float], operations[prefix + key]["ms"])
            assert len(values) == repeats


def test_editor_query_profile_restores_methods_on_error() -> None:
    """計測中に例外が起きても、形状照会とGCの監視を元に戻す。"""
    from bd_tools.bd_ctrl_shp_editor import ControllerQuery

    original = ControllerQuery.shape_states
    callbacks = list(gc.callbacks)
    meter = Recorder(lambda: None, samples=1)
    with pytest.raises(RuntimeError, match="計測中断"):
        with meter.profile(editor=True, query=True):
            assert ControllerQuery.shape_states is not original
            raise RuntimeError("計測中断")
    assert ControllerQuery.shape_states is original
    assert gc.callbacks == callbacks
