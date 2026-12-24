# coding: utf-8
"""選択変更時のシェイプ照会と代表への再接続を少数のCubeで検証する。"""

from collections.abc import Callable
import gc
from typing import cast

import pytest
from maya import cmds

from scripts._stage4_profile import Recorder
from scripts._stage4_query import exercise_query


def test_editor_query_profile() -> None:
    """追加・解除・入れ替えの各試行で選択先だけを計測する。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.ui import qt

    def flush() -> None:
        """選択通知に伴う属性行の更新と遅延削除を処理する。"""
        for _ in range(3):
            qt.QApplication.processEvents()
            qt.QApplication.sendPostedEvents(
                None, qt.QEvent.Type.DeferredDelete
            )

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    panel = CtrlShpEditorWindow()
    # 連続する2試行で、元の選択へ戻す操作が混ざらないことも確かめる
    meter = Recorder(flush, samples=2)
    try:
        qt.QWidget.setVisible(panel, True)
        panel.dock_attached.emit()
        nodes = [f"sample{i:04d}" for i in range(8)]
        for name in nodes:
            cmds.createNode("transform", name=name, skipSelect=True)
        panel.editor.add_controllers(*nodes)
        panel.editor.set_shape(*nodes, shape_type="Cube")
        panel.refresh()
        flush()
        with meter.profile(editor=True, query=True):
            selection = exercise_query(panel, nodes, meter, flush)
    finally:
        panel.dock_closed.emit()
        panel.deleteLater()
        flush()
        scene(new=True, force=True)

    # 選択が重なる件数にかかわらず、表示と削除候補の判定で照会を共有する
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
            "ControllerQuery.preview_shape": 1,
            "ShapeQuery.__init__": 1,
            "inspection._inspect": count,
            "operation._delete_change": count,
            "_ExistingNodeAccessor.__call__": (
                0 if name.endswith("_same") else 1
            ),
            "ShapeAttributes._bind_row": 0 if name.endswith("_same") else 46,
        }
        for label, calls in expected.items():
            assert parts[label]["calls"] == [calls, calls], (name, label)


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
