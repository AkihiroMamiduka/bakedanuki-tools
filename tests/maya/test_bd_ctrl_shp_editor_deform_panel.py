# coding: utf-8
"""変形タイプ・接続方式・接続元の指定を実際の配線と照合する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.ui import qt

_scene = cast(Callable[..., str], cmds.file)
_set_scalar = cast(Callable[[str, float], None], cmds.setAttr)
_ARM = "armBDMainShape."
_HAND = "handBDMainShape."
_MATRIX = "deformMatrix"
_ON = "#00A496"
_OFF = "#D65C5C"
_MIXED = "#D99A47"


def _events() -> None:
    """Maya の通知、選択や属性の再照会、遅延削除を順に進める。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _select(*names: str) -> None:
    """Maya で対象を順番に選択し、末尾を代表にする。"""
    cmds.select(*names, replace=True)
    _events()


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """変形版2つと通常版1つを登録し、変形版の変形タブを開く。"""
    _scene(new=True, force=True)
    for name in ("arm", "hand", "foot", "driver", "other"):
        cmds.createNode("transform", name=name, skipSelect=True)
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        editor = widget.editor
        editor.add_controllers("arm", "hand", "foot")
        editor.set_shape("arm", "hand", shape_type="Cube", deformable=True)
        editor.set_shape("foot", shape_type="Cube")
        widget.refresh()
        _select("arm")
        widget.tabs.setCurrentIndex(3)
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        _scene(new=True, force=True)


def _activate(combo: qt.QComboBox, index: int) -> None:
    """プルダウンの候補をユーザーが選んだときの確定通知を送る。"""
    assert combo.isEnabled() and 0 <= index < combo.count()
    combo.setCurrentIndex(index)
    combo.activated.emit(index)
    _events()


def _node(window: CtrlShpEditorWindow, destination: str, text: str) -> None:
    """ノード名の入力欄で文字列または空欄を確定する。"""
    line = window.deform_panel.rows[destination].node_picker.line_edit
    assert line.isEnabled()
    line.setText(text)
    line.editingFinished.emit()
    _events()


def _attribute(
    window: CtrlShpEditorWindow, destination: str, name: str
) -> None:
    """候補一覧から指定した属性名または先頭の空欄を確定する。"""
    combo = window.deform_panel.rows[destination].attribute_picker.combo_box
    _activate(combo, combo.findText(name))


def test_deform_panel_requires_enabled_bodies(
    window: CtrlShpEditorWindow,
) -> None:
    """通常版や版の混在時には接続欄を隠し、全件 ON にすると表示する。"""
    panel = window.deform_panel
    assert panel.isVisible()
    assert set(panel.rows) == {_MATRIX}
    assert not panel.mode_combo.isVisible()
    _select("foot")
    assert not panel.isVisible()
    _select("foot", "arm")
    assert not panel.isVisible()
    window.deformable_check.click()
    _events()
    assert panel.isVisible() and panel.type_combo.currentIndex() == 0
    assert set(panel.rows) == {_MATRIX}


def test_type_and_component_rows(window: CtrlShpEditorWindow) -> None:
    """タイプごとの成分と回転順序を表示し、非表示の入力を保持する。"""
    panel = window.deform_panel
    cmds.connectAttr("driver.matrix", _ARM + _MATRIX)
    _set_scalar(_ARM + "deformScaleX", 4.5)
    _events()
    for index, group, axes in (
        (1, "deformScale", "XYZ"),
        (2, "deformQuat", "XYZW"),
        (3, "deformRotate", "XYZ"),
    ):
        _activate(panel.type_combo, index)
        assert cmds.getAttr(_ARM + "deformType") == index
        assert panel.mode_combo.isVisible()
        assert panel.mode_combo.currentIndex() == 0
        extra: set[str] = {"deformRotateOrder"} if index == 3 else set()
        assert set(panel.rows) == {group} | extra
        _activate(panel.mode_combo, 1)
        assert set(panel.rows) == {group + axis for axis in axes} | extra

    # 回転順序はノードの確定だけで接続し、方式やタイプの変更でも保持する
    _node(window, "deformRotateOrder", "driver")
    _activate(panel.mode_combo, 0)
    _activate(panel.type_combo, 0)
    assert not panel.mode_combo.isVisible()
    assert cmds.isConnected("driver.rotateOrder", _ARM + "deformRotateOrder")
    assert cmds.isConnected("driver.matrix", _ARM + _MATRIX)
    assert cmds.getAttr(_ARM + "deformScaleX") == 4.5


def test_matrix_index_and_undo(window: CtrlShpEditorWindow) -> None:
    """番号変更を複数本体へ一度で適用し、Undo と Redo で表示も戻す。"""
    cmds.addAttr("driver", longName="matrices", dataType="matrix", multi=True)
    _select("arm", "hand")
    panel = window.deform_panel
    row = panel.rows[_MATRIX]
    assert row.indicator.color == _OFF and not row.button.isEnabled()
    assert not row.attribute_picker.combo_box.isEnabled()
    cmds.flushUndo()
    _node(window, _MATRIX, "driver")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert panel.rows[_MATRIX].attribute_picker.combo_box.isEnabled()
    _attribute(window, _MATRIX, "matrices")
    assert panel.rows[_MATRIX].attribute_picker.logical_index == 0
    assert cmds.isConnected("driver.matrices[0]", _ARM + _MATRIX)

    cmds.flushUndo()
    panel.rows[_MATRIX].attribute_picker.index_spin_box.setValue(3)
    _events()
    assert panel.rows[_MATRIX].attribute_picker.logical_index == 3
    for body in (_ARM, _HAND):
        assert cmds.isConnected("driver.matrices[3]", body + _MATRIX)
    assert panel.rows[_MATRIX].indicator.color == _ON
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert panel.rows[_MATRIX].attribute_picker.logical_index == 0
    for body in (_ARM, _HAND):
        assert cmds.isConnected("driver.matrices[0]", body + _MATRIX)
    cmds.redo()
    _events()
    assert panel.rows[_MATRIX].attribute_picker.logical_index == 3
    assert window.selected_controllers() == ("arm", "hand")


def test_switch_and_reconnect_component(window: CtrlShpEditorWindow) -> None:
    """初回だけ自動展開し、意図的に切断した成分はボタン操作で復元する。"""
    panel = window.deform_panel
    _set_scalar("driver.scaleY", 3.5)
    _activate(panel.type_combo, 1)
    _node(window, "deformScale", "driver")
    _attribute(window, "deformScale", "scale")
    _activate(panel.mode_combo, 1)
    for suffix in "XYZ":
        assert cmds.isConnected(
            "driver.scale" + suffix, _ARM + "deformScale" + suffix
        )

    name = "deformScaleY"
    assert panel.rows[name].button.text() == "切断"
    panel.rows[name].button.click()
    _events()
    _activate(panel.mode_combo, 0)
    _activate(panel.mode_combo, 1)
    row = panel.rows[name]
    assert row.node_picker.node_name == "driver"
    assert row.attribute_picker.attribute_name == "scaleY"
    assert row.indicator.color == _OFF and row.button.text() == "接続"
    assert cmds.getAttr(_ARM + name) == 1.0
    assert cmds.isConnected("driver.scaleX", _ARM + "deformScaleX")
    row.button.click()
    _events()
    assert cmds.getAttr(_ARM + name) == 3.5
    assert panel.rows[name].indicator.color == _ON


@pytest.mark.parametrize("clear", ("node", "attribute", "incompatible"))
def test_change_node_and_clear(
    window: CtrlShpEditorWindow, clear: str
) -> None:
    """互換ノードへの変更は再接続し、明示解除と非互換では初期化する。"""
    panel = window.deform_panel
    _activate(panel.type_combo, 1)
    _activate(panel.mode_combo, 1)
    name = "deformScaleX"
    _set_scalar("other.scaleX", 2.5)
    _node(window, name, "driver")
    _attribute(window, name, "scaleX")
    _node(window, name, "other")
    assert cmds.isConnected("other.scaleX", _ARM + name)
    assert cmds.getAttr(_ARM + name) == 2.5
    if clear == "node":
        _node(window, name, "")
    elif clear == "attribute":
        _attribute(window, name, "")
    else:
        cmds.createNode("multiplyDivide", name="math", skipSelect=True)
        _node(window, name, "math")
        assert panel.rows[name].node_picker.node_name == "math"
    row = panel.rows[name]
    assert not row.attribute_picker.attribute_name
    assert row.indicator.color == _OFF and not row.button.isEnabled()
    assert not cmds.isConnected("other.scaleX", _ARM + name)
    assert cmds.getAttr(_ARM + name) == 1.0
    assert (
        window.editor.deform_inputs().candidate("arm", destination=name)
        is None
    )


def test_different_sources_and_mixed_menu(window: CtrlShpEditorWindow) -> None:
    """接続元が異なっても全件接続は青緑で示し、混在時は操作を選べる。"""
    panel = window.deform_panel
    _select("arm", "hand")
    cmds.connectAttr("driver.matrix", _ARM + _MATRIX)
    cmds.connectAttr("other.matrix", _HAND + _MATRIX)
    _events()
    row = panel.rows[_MATRIX]
    assert row.indicator.color == _ON
    assert row.node_picker.node_name == "other"
    assert row.button.text() == "切断"
    row.button.click()
    _events()
    _select("arm")
    _select("arm", "hand")
    assert panel.rows[_MATRIX].indicator.color == _OFF
    panel.rows[_MATRIX].button.click()
    _events()
    assert cmds.isConnected("driver.matrix", _ARM + _MATRIX)
    assert cmds.isConnected("other.matrix", _HAND + _MATRIX)

    # 片方だけ手動切断し、両方の選択に戻って各操作を確かめる
    for action, expected in (("接続", _ON), ("切断", _OFF)):
        _select("arm")
        panel.rows[_MATRIX].button.click()
        _events()
        _select("arm", "hand")
        row = panel.rows[_MATRIX]
        assert row.indicator.color == _MIXED
        assert row.indicator.toolTip()
        menu = row.button.menu()
        assert menu is not None
        actions = {item.text(): item for item in menu.actions()}
        assert actions[action].isEnabled()
        actions[action].trigger()
        _events()
        assert panel.rows[_MATRIX].indicator.color == expected


def test_external_connections_and_type(window: CtrlShpEditorWindow) -> None:
    """Maya からの接続・切断やタイプの変更を再選択せずに反映する。"""
    panel = window.deform_panel
    cmds.connectAttr("driver.matrix", _ARM + _MATRIX)
    _events()
    assert panel.rows[_MATRIX].indicator.color == _ON
    assert panel.rows[_MATRIX].node_picker.node_name == "driver"
    cmds.disconnectAttr("driver.matrix", _ARM + _MATRIX)
    _events()
    assert panel.rows[_MATRIX].indicator.color == _OFF
    _set_scalar(_ARM + "deformType", 1)
    _events()
    assert panel.type_combo.currentIndex() == 1
    assert set(panel.rows) == {"deformScale"}
    cmds.connectAttr("driver.scaleX", _ARM + "deformScaleX")
    _events()
    assert panel.mode_combo.currentIndex() == 1
    assert panel.rows["deformScaleX"].indicator.color == _ON


def test_mixed_parent_and_child_are_preserved(
    window: CtrlShpEditorWindow,
) -> None:
    """既存の一括・成分別の同時接続は、方式を明示した時点でだけ解消する。"""
    group = "deformScale"
    panel = window.deform_panel
    inputs = window.editor.deform_inputs()
    _activate(panel.type_combo, 1)
    cmds.connectAttr("driver.scale", _ARM + group)
    cmds.connectAttr("other.scaleX", _ARM + group + "X")
    cmds.flushUndo()
    _events()
    assert inputs.mode("arm", group=group) == "mixed"
    assert panel.mode_combo.toolTip()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _activate(panel.mode_combo, 1)
    assert inputs.mode("arm", group=group) == "components"
    assert cmds.isConnected("other.scaleX", _ARM + group + "X")
    cmds.undo()
    _events()
    assert inputs.mode("arm", group=group) == "mixed"
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_next_selection_only_picks_source(window: CtrlShpEditorWindow) -> None:
    """別の登録済み親を取得しても対象を変えず、取消後も通常の同期に戻る。"""
    row = window.deform_panel.rows[_MATRIX]
    _node(window, _MATRIX, "driver")
    _attribute(window, _MATRIX, "matrix")
    row.node_picker.start_pick()
    _select("hand")
    assert not row.node_picker.is_picking
    assert cmds.isConnected("hand.matrix", _ARM + _MATRIX)
    window.refresh()
    assert window.selected_controllers() == ("arm",)
    _select("foot")
    assert window.selected_controllers() == ("foot",)
    _select("arm")
    picker = window.deform_panel.rows[_MATRIX].node_picker
    picker.start_pick()
    picker.button.click()
    _select("hand")
    assert window.selected_controllers() == ("hand",)


def test_highlight_menu_preserves_node_text_actions(
    window: CtrlShpEditorWindow,
) -> None:
    """一括のノード名欄では標準の文字編集に続けてビューの設定だけを加える。"""
    _node(window, _MATRIX, "driver")
    line = window.deform_panel.rows[_MATRIX].node_picker.line_edit
    line.selectAll()
    standard = line.createStandardContextMenu()
    labels = [action.text() for action in standard.actions()]
    standard.deleteLater()
    line.customContextMenuRequested.emit(line.rect().center())
    _events()
    menu = qt.QApplication.activePopupWidget()
    assert isinstance(menu, qt.QMenu)
    assert [action.text() for action in menu.actions()[:-3]] == labels
    assert menu.actions()[-3].text() == "選択項目のハイライト"
    menu.close()
    _events()
    assert not qt.isValid(menu)


def test_component_menu_and_undo(window: CtrlShpEditorWindow) -> None:
    """指定済みの成分を守るコピーと、既存属性で再接続するコピーを区別する。"""
    panel = window.deform_panel
    _activate(panel.type_combo, 1)
    _activate(panel.mode_combo, 1)
    x, y, z = ("deformScale" + axis for axis in "XYZ")
    _node(window, x, "driver")
    _node(window, y, "other")
    _attribute(window, y, "scaleY")
    assert not panel.rows[z].node_picker.node_name

    line = panel.rows[x].node_picker.line_edit
    line.customContextMenuRequested.emit(line.rect().center())
    _events()
    menu = qt.QApplication.activePopupWidget()
    assert isinstance(menu, qt.QMenu)
    actions = {action.text(): action for action in menu.actions()}
    assert menu.actions()[-4].text() == "全ての成分にこのノードを指定"
    assert menu.actions()[-3].text() == "選択項目のハイライト"
    actions["未指定の成分にもこのノードを指定"].trigger()
    menu.close()
    _events()
    assert cmds.isConnected("other.scaleY", _ARM + y)
    assert panel.rows[z].node_picker.node_name == "driver"
    assert not panel.rows[z].attribute_picker.attribute_name

    _node(window, z, "other")
    _attribute(window, z, "scaleZ")
    cmds.flushUndo()
    panel.rows[x].copy_requested.emit(True)
    _events()
    assert cmds.isConnected("driver.scaleY", _ARM + y)
    assert cmds.isConnected("driver.scaleZ", _ARM + z)
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.isConnected("other.scaleY", _ARM + y)
    assert cmds.isConnected("other.scaleZ", _ARM + z)


def test_candidate_with_lost_node(window: CtrlShpEditorWindow) -> None:
    """接続元が退避中に消失しても同名の別ノードへ自動でつなぎ直さない。"""
    panel = window.deform_panel
    _node(window, _MATRIX, "driver")
    _attribute(window, _MATRIX, "matrix")
    panel.rows[_MATRIX].button.click()
    window.tabs.setCurrentIndex(0)
    assert not panel.rows
    cmds.delete("driver")
    cmds.createNode("transform", name="driver", skipSelect=True)
    _events()
    window.tabs.setCurrentIndex(3)
    row = panel.rows[_MATRIX]
    assert row.indicator.color == _OFF and row.node_picker.error
    assert (
        row.node_picker.node_name == "driver" and row.node_picker.node is None
    )
    assert not row.button.isEnabled()


def test_candidate_removed_while_visible(window: CtrlShpEditorWindow) -> None:
    """切断済みの接続元の削除と Undo に応じて再接続の可否を更新する。"""
    cmds.createNode("multMatrix", name="matrices", skipSelect=True)
    _events()
    _node(window, _MATRIX, "matrices")
    _attribute(window, _MATRIX, "matrixSum")
    row = window.deform_panel.rows[_MATRIX]
    row.button.click()
    _events()
    assert row.indicator.color == _OFF and row.button.isEnabled()
    cmds.delete("matrices")
    _events()
    assert row.node_picker.error and not row.button.isEnabled()
    cmds.undo()
    _events()
    assert not row.node_picker.error and row.button.isEnabled()
    assert row.indicator.color == _OFF
    row.button.click()
    _events()
    assert cmds.isConnected("matrices.matrixSum", _ARM + _MATRIX)


def test_unit_conversion_and_locked_source_change(
    window: CtrlShpEditorWindow,
) -> None:
    """単位変換元を表示し、ロックによる失敗では元の入力と経路を保つ。"""
    panel = window.deform_panel
    _activate(panel.type_combo, 1)
    _activate(panel.mode_combo, 1)
    name = "deformScaleZ"
    _node(window, name, "driver")
    _attribute(window, name, "rotateX")
    conversion = cmds.listConnections(
        _ARM + name, source=True, destination=False
    )
    assert conversion and cmds.nodeType(conversion[0]) == "unitConversion"
    row = panel.rows[name]
    row.button.click()
    _events()
    assert row.node_picker.node_name == "driver"
    assert row.attribute_picker.attribute_name == "rotateX"
    row.button.click()
    _events()
    cmds.setAttr(_ARM + name, lock=True)
    _node(window, name, "other")
    assert row.node_picker.node_name == "driver"
    assert (
        cmds.listConnections(_ARM + name, source=True, destination=False)
        == conversion
    )


def test_different_types_and_modes(window: CtrlShpEditorWindow) -> None:
    """タイプと方式の混在は明示的な変更まで配線を保持する。"""
    panel = window.deform_panel
    _activate(panel.type_combo, 1)
    _activate(panel.mode_combo, 1)
    _select("hand", "arm")
    assert panel.type_combo.currentIndex() == -1 and not panel.rows
    _activate(panel.type_combo, 1)
    assert panel.mode_combo.currentIndex() == -1 and not panel.rows
    _activate(panel.mode_combo, 1)
    assert len(panel.rows) == 3


def test_same_panel_can_edit_focus_only(window: CtrlShpEditorWindow) -> None:
    """同じ部品にフォーカス用の編集先を渡し、本体を変更せずに接続する。"""
    focus = cmds.createNode(
        "bdCtrlShp_DeformableFocusBoundingBox", parent="arm", skipSelect=True
    )
    _events()
    panel = window.deform_panel
    panel.sync(window.editor.deform_inputs(role="focus"), ("arm",))
    _node(window, _MATRIX, "driver")
    _attribute(window, _MATRIX, "matrix")
    assert cmds.isConnected("driver.matrix", focus + "." + _MATRIX)
    assert not cmds.isConnected("driver.matrix", _ARM + _MATRIX)
