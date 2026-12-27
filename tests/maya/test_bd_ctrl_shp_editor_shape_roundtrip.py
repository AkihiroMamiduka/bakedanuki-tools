# coding: utf-8
"""本体と別の親のフォーカスをつないで形状選択と復元を通して確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.ui import qt


def _events() -> None:
    """シーンの変更を表示に反映し、遅延削除を完了する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """2つの親と変形元を用意し、ウィンドウを閉じてからシーンを破棄する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    for node_type, name in (
        ("transform", "arm"),
        ("joint", "hand"),
        ("transform", "driver"),
    ):
        cmds.createNode(node_type, name=name, skipSelect=True)
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        scene(new=True, force=True)


def test_shape_roundtrip_preserves_cross_controller_inputs(
    window: CtrlShpEditorWindow,
) -> None:
    """別の親の本体を接続元にした枠を、部分置換・全置換・削除後にも復元する。"""
    editor = window.editor
    names = ("arm", "hand")
    editor.add_controllers(*names)
    editor.set_shape(*names, shape_type="Cube")
    editor.set_values("arm", values={"offset2P": 2.5})
    editor.set_values("hand", values={"offset2P": 3.5})
    editor.set_shape("arm", shape_type="Circle")
    editor.set_values("arm", values={"offset2": 4.5})
    editor.set_deformable("hand", deformable=True)
    editor.set_focus(*names, enabled=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    editor.set_values("arm", role="focus", values={"offset1P": 7.5})

    # 接続先を選択順の先頭に置き、後から復元される手の本体を経由させる
    source = "handBDMainShape.deformScaleX"
    target = "armBDFocusBBShape.deformScaleX"
    editor.deform_inputs().set_type("hand", deform_type=1)
    editor.deform_inputs(role="focus").set_type("arm", deform_type=1)
    cmds.connectAttr("driver.scaleX", source)
    cmds.connectAttr(source, target)
    cmds.select(*names, replace=True)
    window.refresh()
    _events()
    combo = window.shape_combo

    def check(shape: str) -> None:
        """形状欄、固有値、フォーカスの先頭配置と変形入力をシーンで照合する。"""
        _events()
        assert window.selected_controllers() == names
        assert tuple(cmds.ls(selection=True)) == names
        if shape == "Mixed":
            assert combo.placeholderText() == shape
        else:
            assert combo.currentText() == shape
        if shape == "None":
            assert not window.tabs.isTabVisible(4)
            assert all(not cmds.listRelatives(n, shapes=True) for n in names)
            return

        assert window.tabs.isTabVisible(4)
        assert all(s.focus_is_first for s in editor.shape_states(*names))
        assert cmds.getAttr("armBDFocusBBShape.offset1P") == 7.5
        assert cmds.getAttr("armBDFocusBBShape.deformType") == 1
        assert cmds.getAttr("handBDMainShape.deformType") == 1
        assert cmds.isConnected("driver.scaleX", source)
        assert cmds.isConnected(source, target)
        for i, name in enumerate(names):
            kind = ("Circle", "Cube")[i] if shape == "Mixed" else shape
            body = name + "BDMainShape"
            label = kind if i == 0 else "Deformable" + kind
            assert cmds.nodeType(body) == "bdCtrlShp_" + label
            row = window.controller_tree.topLevelItem(i)
            assert row.toolTip(0).splitlines()[:2] == [name, label]
            if kind == "Cube":
                assert cmds.getAttr(body + ".offset2P") == 2.5 + i
            else:
                assert cmds.getAttr(body + ".offset2") == (4.5, 0.0)[i]

    # 切り替えるたびに履歴上の同じ状態を往路と復路で比較する
    steps = ("Mixed", "Circle", "Cube", "None", "Circle", "Cube")
    check(steps[0])
    cmds.flushUndo()
    for shape in steps[1:]:
        index = combo.findText(shape)
        assert combo.isEnabled() and index >= 0
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        check(shape)
    for shape in reversed(steps[:-1]):
        cmds.undo()
        check(shape)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for shape in steps[1:]:
        cmds.redo()
        check(shape)
    assert cmds.undoInfo(query=True, redoQueueEmpty=True)
