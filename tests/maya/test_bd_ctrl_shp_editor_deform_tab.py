# coding: utf-8
"""本体に合わせたタブ表示と、変形可能状態の切り替えを検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast
from unittest.mock import patch

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow, EditorDeformInputs
from bd_util.maya import ctrl_shp
from bd_util.maya.ctrl_shp import _connections, operation
from bd_util.ui import (
    BoolCheckBox,
    FloatValueStepSpinBox,
    IntSliderSpinBox,
    qt,
)

_scene = cast(Callable[..., str], cmds.file)
_set_scalar = cast(Callable[[str, float], None], cmds.setAttr)
_state = qt.Qt.CheckState


def _events() -> None:
    """シーン変更の通知とウィンドウの遅延削除を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """本体がある2つの親と、本体のない親を登録して表示する。"""
    _scene(new=True, force=True)
    for name in ("arm", "hand", "empty", "driver"):
        cmds.createNode("transform", name=name, skipSelect=True)
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        widget.editor.add_controllers("arm", "hand", "empty")
        widget.editor.set_shape("arm", "hand", shape_type="Cube")
        widget.refresh()
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        _scene(new=True, force=True)


def _select(*names: str) -> None:
    """Mayaの選択変更を通知し、ツリーとタブの同期を待つ。"""
    cmds.select(*names, replace=True)
    _events()


def _activate(combo: qt.QComboBox, index: int) -> None:
    """利用者がプルダウンの候補を選択したときの確定通知を送る。"""
    assert combo.isEnabled() and 0 <= index < combo.count()
    combo.setCurrentIndex(index)
    combo.activated.emit(index)
    _events()


def _connect_scale(window: CtrlShpEditorWindow) -> None:
    """変形パネルで接続元の名前を確定し、Scaleの一括入力を選択する。"""
    row = window.deform_panel.rows["deformScale"]
    line = row.node_picker.line_edit
    line.setText("driver")
    line.editingFinished.emit()
    _events()
    combo = row.attribute_picker.combo_box
    _activate(combo, combo.findText("scale"))


@pytest.mark.parametrize("index", (1, 2, 3, 4))
def test_tabs_follow_representative_and_restore_previous_tab(
    window: CtrlShpEditorWindow, index: int
) -> None:
    """末尾に本体がない間だけ形状タブに戻し、外部からの作成にも追従する。"""
    tabs = window.tabs
    assert [i for i in range(tabs.count()) if tabs.isTabVisible(i)] == [0]
    _select("arm")
    assert all(tabs.isTabVisible(i) for i in range(tabs.count()))
    tabs.setCurrentIndex(index)
    _select("arm", "empty")
    assert tabs.currentIndex() == 0
    assert [i for i in range(tabs.count()) if tabs.isTabVisible(i)] == [0]
    assert window.shape_combo.placeholderText() == "Mixed"

    # Maya側で本体を追加・削除しても、最後に自分で選んだタブを維持する
    body = cmds.createNode("bdCtrlShp_Circle", parent="empty", skipSelect=True)
    _events()
    assert tabs.currentIndex() == index
    cmds.delete(body)
    _events()
    assert tabs.currentIndex() == 0
    _select("empty", "arm")
    assert tabs.currentIndex() == index


@pytest.mark.parametrize("replace_header", (False, True))
def test_batch_replacement_updates_tree_icons_without_resizing(
    window: CtrlShpEditorWindow, replace_header: bool
) -> None:
    """一括置換・Undo・Redoで列幅と選択を保ち、変形版の印を更新する。"""
    window.resize(900, 600)
    _select("arm", "hand")
    window.tabs.setCurrentIndex(3)
    tree = window.controller_tree
    if replace_header:
        # ドック表示後に初期のヘッダーが無効になる状況を再現する
        tree.setHeader(qt.QHeaderView(qt.Qt.Orientation.Horizontal, tree))
        tree.setHeaderHidden(True)
        _events()
    width = tree.columnWidth(0)

    def check(label: str) -> qt.QtGui.QImage:
        """両方の行の形状名と画像を照合し、比較用の画像を返す。"""
        _events()
        assert window.selected_controllers() == ("arm", "hand")
        assert tree.columnCount() == 1 and tree.columnWidth(0) == width
        image = tree.topLevelItem(0).icon(0).pixmap(32, 16).toImage()
        assert not image.isNull()
        for i, name in enumerate(("arm", "hand")):
            row = tree.topLevelItem(i)
            assert row.toolTip(0).splitlines()[:2] == [name, label]
            assert row.icon(0).pixmap(32, 16).toImage() == image
        return image

    initial = check("Cube")
    window.deformable_check.click()
    marked = check("DeformableCube")
    assert marked != initial
    cmds.undo()
    assert check("Cube") == initial
    cmds.redo()
    assert check("DeformableCube") == marked


@pytest.mark.parametrize("shape", ("Cube", "Circle"))
def test_mixed_check_changes_only_ordinary_bodies_in_one_undo(
    window: CtrlShpEditorWindow, shape: str
) -> None:
    """混在の初回操作で既存の本体だけをONにし、ツリーと選択順を保つ。"""
    window.editor.set_shape("hand", shape_type=shape, deformable=True)
    original = cmds.ls("handBDMainShape", uuid=True)
    _select("arm", "hand")
    if shape == "Cube":
        assert window.shape_combo.currentText() == "Cube"
    else:
        assert window.shape_combo.placeholderText() == "Mixed"
    window.tabs.setCurrentIndex(3)
    check = window.deformable_check
    assert check.isVisible() and check.text() == "変形可能にする"
    assert check.checkState() == _state.PartiallyChecked
    tree = window.controller_tree
    assert tree.topLevelItem(0).toolTip(0).splitlines()[1] == "Cube"
    assert tree.topLevelItem(1).toolTip(0).splitlines()[1] == (
        "Deformable" + shape
    )

    names = ("empty", "arm", "hand")
    _select(*names)
    cmds.flushUndo()
    check.click()
    _events()
    assert check.checkState() == _state.Checked
    assert tree.topLevelItem(0).toolTip(0).splitlines()[1] == "DeformableCube"
    assert cmds.ls("handBDMainShape", uuid=True) == original
    assert set(window.deform_panel.rows) == {"deformMatrix"}
    assert not cmds.listRelatives("empty", shapes=True)
    assert window.selected_controllers() == names
    assert tuple(cmds.ls(selection=True)) == names

    # Undoで混在、Redoで全本体ONに戻り、タブや選択順は変わらない
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert check.checkState() == _state.PartiallyChecked
    assert tree.topLevelItem(0).toolTip(0).splitlines()[1] == "Cube"
    cmds.redo()
    _events()
    assert check.checkState() == _state.Checked
    assert window.tabs.currentIndex() == 3
    assert window.selected_controllers() == names


@pytest.mark.parametrize("deformable", (False, True))
def test_toggle_rechecks_duplicate_bodies_before_changing_version(
    window: CtrlShpEditorWindow, deformable: bool
) -> None:
    """代表以外の親に本体を追加した直後は、版の切り替えを中止する。"""
    if deformable:
        window.editor.set_deformable("arm", "hand", deformable=True)
    _select("arm", "hand")
    window.tabs.setCurrentIndex(3)
    check = window.deformable_check
    assert check.isEnabled() and check.isChecked() == deformable

    # 本体の追加通知を処理するより先に、以前の表示のままクリックする
    extra = cmds.createNode("bdCtrlShp_Sphere", parent="arm", skipSelect=True)
    bodies = ("armBDMainShape", "handBDMainShape", extra)
    before = cmds.ls(*bodies, uuid=True)
    cmds.flushUndo()
    check.click()
    _events()
    assert cmds.ls(*bodies, uuid=True) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert not check.isEnabled() and "本体が複数" in check.toolTip()
    assert check.isChecked() == deformable
    assert window.shape_combo.placeholderText() == "Mixed"
    assert not window.shape_combo.isEnabled()
    assert not window.deform_panel.rows

    # 同じ選択のまま本体を1つに戻せば操作を再開できる
    cmds.delete(extra)
    _events()
    assert check.isEnabled() and check.isChecked() == deformable
    assert window.shape_combo.isEnabled()


@pytest.mark.parametrize(
    "shape",
    ("ColorCube", "ColorCornerCube", "ColorCrossLine3Axis", "ColorSphere"),
)
def test_axis_color_edits_only_scale(
    window: CtrlShpEditorWindow, shape: str
) -> None:
    """軸カラーでは変形タイプを固定し、一括接続や成分別への切り替えを許可する。"""
    window.editor.set_shape("arm", shape_type=shape, deformable=True)
    _select("arm")
    window.tabs.setCurrentIndex(3)
    _events()
    panel = window.deform_panel
    combo = panel.type_combo
    assert panel.isVisible() and combo.isEnabled()
    assert combo.count() == 1 and combo.currentText() == "Scale"
    assert "Scale固定" in combo.toolTip()
    assert not cmds.objExists("armBDMainShape.deformType")
    assert tuple(panel.rows) == ("deformScale",)
    _connect_scale(window)
    assert cmds.isConnected("driver.scale", "armBDMainShape.deformScale")

    # 唯一の候補の表示番号 0 を Matrix として書き込まない
    cmds.flushUndo()
    with patch.object(EditorDeformInputs, "set_type") as set_type:
        _activate(combo, 0)
        set_type.assert_not_called()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.isConnected("driver.scale", "armBDMainShape.deformScale")

    # Scale専用でも初回は一括接続から成分ごとに自動変換する
    _activate(panel.mode_combo, 1)
    for axis in "XYZ":
        name = "deformScale" + axis
        assert panel.rows[name].button.text() == "切断"
        assert cmds.isConnected(
            "driver.scale" + axis, "armBDMainShape." + name
        )
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert tuple(panel.rows) == ("deformScale",)
    assert cmds.isConnected("driver.scale", "armBDMainShape.deformScale")


@pytest.mark.parametrize("axis_last", (False, True))
def test_scale_only_mixed_selection_filters_connections(
    window: CtrlShpEditorWindow, axis_last: bool
) -> None:
    """軸カラーが代表でも、Scale以外の接続先は対応する本体に限定する。"""
    editor = window.editor
    editor.set_shape("arm", shape_type="Line", deformable=True)
    editor.set_shape("hand", shape_type="ColorSphere", deformable=True)
    cmds.connectAttr("driver.matrix", "armBDMainShape.deformMatrix")
    cmds.connectAttr("driver.scale", "handBDMainShape.deformScale")
    order = ("arm", "hand") if axis_last else ("hand", "arm")
    _select(*order)
    window.tabs.setCurrentIndex(3)
    _events()
    panel = window.deform_panel
    combo = panel.type_combo
    labels = ("Matrix", "Scale", "Quat", "Rotate")
    assert tuple(combo.itemText(i) for i in range(combo.count())) == labels
    assert combo.currentText() == "Matrix"
    assert "軸カラー" in combo.toolTip()
    row = panel.rows["deformMatrix"]
    assert (
        row.button.text() == "切断" and row.node_picker.node_name == "driver"
    )
    row.button.click()
    _events()
    assert not cmds.isConnected("driver.matrix", "armBDMainShape.deformMatrix")
    assert cmds.isConnected("driver.scale", "handBDMainShape.deformScale")
    row.button.click()
    _events()
    assert cmds.isConnected("driver.matrix", "armBDMainShape.deformMatrix")

    # Scaleの接続欄は全件の接続状態を集計し、未接続の親にだけ追加する
    _activate(panel.type_combo, 1)
    row = panel.rows["deformScale"]
    assert row.unconnected == ("arm",)
    assert not cmds.objExists("handBDMainShape.deformType")
    _connect_scale(window)
    assert not panel.rows["deformScale"].unconnected
    for name in order:
        assert cmds.isConnected(
            "driver.scale", name + "BDMainShape.deformScale"
        )
    _activate(panel.type_combo, 3)
    assert tuple(panel.rows) == ("deformRotate", "deformRotateOrder")
    _select("hand")
    assert combo.isEnabled() and combo.count() == 1
    assert combo.currentText() == "Scale"
    assert tuple(panel.rows) == ("deformScale",)

    # 軸カラー単独から混在・通常の選択に戻すと、タイプの表示順と値が復元される
    _select(*order)
    assert tuple(combo.itemText(i) for i in range(combo.count())) == labels
    assert combo.currentText() == "Rotate"
    _select("arm")
    assert combo.isEnabled() and not combo.toolTip()
    assert combo.count() == 4 and combo.currentText() == "Rotate"
    assert tuple(panel.rows) == ("deformRotate", "deformRotateOrder")


def test_toggle_rechecks_protection_and_locks(
    window: CtrlShpEditorWindow,
) -> None:
    """直前のロックでは全件を中止し、追加属性がある場合はその親だけを保護する。"""
    _select("arm", "hand")
    window.tabs.setCurrentIndex(3)
    check = window.deformable_check
    assert check.isEnabled() and check.checkState() == _state.Unchecked
    cmds.lockNode("hand", lock=True)
    cmds.flushUndo()
    check.click()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert check.checkState() == _state.Unchecked
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_Cube"
    cmds.lockNode("hand", lock=False)

    # 追加属性の変化に合わせ、再選択なしで操作可否と理由を更新する
    for name in ("arm", "hand"):
        cmds.addAttr(
            name + "BDMainShape", longName="keepMe", attributeType="bool"
        )
    _events()
    assert not check.isEnabled() and "keepMe" in check.toolTip()
    cmds.deleteAttr("handBDMainShape.keepMe")
    _events()
    assert check.isEnabled() and "keepMe" in check.toolTip()
    check.click()
    _events()
    assert cmds.objExists("armBDMainShape.keepMe")
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_DeformableCube"
    assert check.checkState() == _state.PartiallyChecked

    # 保護した側を変えず、変形版にした本体だけ通常版へ戻せる
    assert check.isEnabled() and "通常版" in check.toolTip()
    check.click()
    _events()
    assert check.checkState() == _state.Unchecked
    assert cmds.objExists("armBDMainShape.keepMe")
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Cube"


@pytest.mark.parametrize("shape", ("Cube", "Circle"))
def test_toggle_restores_connections_and_preserves_focus(
    window: CtrlShpEditorWindow, shape: str
) -> None:
    """変形タブから通常版を経由しても、本体の配線と独立したフォーカスを保つ。"""
    window.editor.set_shape("arm", shape_type=shape, deformable=True)
    cmds.createNode(
        "bdCtrlShp_FocusBoundingBox",
        name="frame",
        parent="arm",
        skipSelect=True,
    )
    frame = cmds.ls("frame", uuid=True)
    cmds.connectAttr("driver.scale", "armBDMainShape.deformScale")
    _select("arm")
    window.tabs.setCurrentIndex(3)
    check = window.deformable_check
    assert check.checkState() == _state.Checked
    check.click()
    _events()
    assert check.checkState() == _state.Unchecked
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_" + shape
    check.click()
    _events()
    assert check.checkState() == _state.Checked
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_Deformable" + shape
    assert cmds.isConnected("driver.scale", "armBDMainShape.deformScale")
    assert cmds.ls("frame", uuid=True) == frame


@pytest.mark.parametrize("shape", ("Cube", "Circle"))
def test_static_tabs_edit_ordinary_and_deformable_bodies_together(
    window: CtrlShpEditorWindow, shape: str
) -> None:
    """代表が変形版でも3タブの共通属性を両方へ反映し、変形接続は維持する。"""
    window.editor.set_shape("hand", shape_type=shape, deformable=True)
    cmds.connectAttr("driver.scale", "handBDMainShape.deformScale")
    _select("arm", "hand")
    offset = window.shape_attributes.rows["offset1P"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    offset.spin_box.setValue(2.5)
    window.tabs.setCurrentIndex(1)
    front = window.draw_attributes.rows["drawOnTop"].editor
    assert isinstance(front, BoolCheckBox)
    front.click()
    window.tabs.setCurrentIndex(2)
    color = window.color_attributes.rows["overrideColor"].editor
    assert isinstance(color, IntSliderSpinBox)
    color.spin_box.setValue(12)
    _events()

    expected = {
        "offset1P": 2.5,
        "drawOnTop": True,
        "overrideEnabled": True,
        "overrideColor": 12,
    }
    assert window.editor.get_values("arm", "hand", names=expected) == {
        "arm": expected,
        "hand": expected,
    }
    assert cmds.isConnected("driver.scale", "handBDMainShape.deformScale")


def test_preview_only_on_deform_tab(window: CtrlShpEditorWindow) -> None:
    """変形タブを開くまで置換の確認をせず、表示だけでは手入力値を初期化しない。"""
    window.editor.set_deformable("arm", deformable=True)
    _set_scalar("armBDMainShape.deformScaleX", 3.5)
    expected = window.editor.preview_deformable("arm", deformable=False)
    with patch.object(
        ctrl_shp.ShapeQuery, "preview_deformable", autospec=True
    ) as preview:
        _select("arm")
        window.tabs.setCurrentIndex(1)
        window.tabs.setCurrentIndex(2)
        preview.assert_not_called()
        preview.return_value = expected
        cmds.flushUndo()
        window.tabs.setCurrentIndex(3)
        _events()
        preview.assert_called_once()
    assert cmds.getAttr("armBDMainShape.deformScaleX") == 3.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_selection_shares_connections_with_visible_panel(
    window: CtrlShpEditorWindow,
) -> None:
    """形状欄と表示タブで保護と配線の確認を共有し、表示分だけ詳細を読む。"""
    editor = window.editor
    names = ("arm", "hand")
    editor.set_shape("hand", shape_type="Circle")
    editor.set_deformable(*names, deformable=True)
    editor.set_focus(*names, enabled=True)
    editor.set_deformable(*names, role="focus", deformable=True)
    bodies = tuple(name + "BDMainShape" for name in names)
    boxes = tuple(name + "BDFocusBBShape" for name in names)
    for shape in bodies + boxes:
        cmds.connectAttr("driver.matrix", shape + ".deformMatrix")

    details: list[str] = []
    read = ctrl_shp.DeformInputs.states_for_query

    def inspect(
        inputs: ctrl_shp.DeformInputs, query: ctrl_shp.ShapeQuery
    ) -> tuple[ctrl_shp.DeformInputState, ...]:
        """選択順を含めて、詳細照会した役割と実体を記録する。"""
        states = read(inputs, query)
        details.extend(om.MFnDependencyNode(s.shape).name() for s in states)
        return states

    # 切り替え時の照会は計測に含めず、選択変更1回の範囲で比較する
    for index, expanded, expected in (
        (0, True, ()),
        (3, True, bodies),
        (4, True, boxes),
        (4, False, ()),
    ):
        _select("arm")
        window.tabs.setCurrentIndex(index)
        window.focus_tab.deform_group.set_expanded(expanded)
        _events()
        details.clear()
        with (
            patch.object(
                operation,
                "user_attributes",
                wraps=getattr(operation, "user_attributes"),
            ) as protection,
            patch.object(
                _connections,
                "_direct_connections",
                wraps=getattr(_connections, "_direct_connections"),
            ) as direct,
            patch.object(ctrl_shp.DeformInputs, "states_for_query", inspect),
        ):
            _select(*names)
        shapes = [
            om.MFnDependencyNode(call.args[0].object()).name()
            for call in direct.call_args_list
        ]
        assert sorted(shapes) == sorted(bodies + boxes)
        assert protection.call_count == len(bodies + boxes)
        assert tuple(details) == expected


def test_unreadable_inputs_leave_focus_controls_available(
    window: CtrlShpEditorWindow,
) -> None:
    """変形入力だけが照会できない場合も、枠の編集や通常版への切替を残す。"""
    window.editor.set_focus("arm", enabled=True)
    window.editor.set_deformable("arm", role="focus", deformable=True)
    _select("arm")
    tab = window.focus_tab
    tab.deform_group.set_expanded(True)
    with patch.object(
        ctrl_shp.DeformInputs,
        "states_for_query",
        side_effect=ValueError("変形入力を照会できません"),
    ) as read:
        window.tabs.setCurrentIndex(4)
        _events()
        assert read.called
    assert tab.deform_panel.isHidden()
    assert tab.check.isEnabled() and tab.show_check.isEnabled()
    assert tab.deformable_check.isEnabled()


def test_protected_focus_keeps_live_inputs_with_empty_parent(
    window: CtrlShpEditorWindow,
) -> None:
    """本体のない親を除き、削除から保護した枠の接続も代表表示に使う。"""
    editor = window.editor
    editor.set_focus("arm", "hand", enabled=True)
    editor.set_deformable("arm", "hand", role="focus", deformable=True)
    shape = "handBDFocusBBShape"
    cmds.addAttr(shape, longName="keepMe", attributeType="bool")
    destination = shape + ".deformMatrix"
    cmds.connectAttr("driver.matrix", destination)
    _select("arm")
    window.tabs.setCurrentIndex(4)
    with patch.object(
        _connections,
        "_direct_connections",
        wraps=getattr(_connections, "_direct_connections"),
    ) as scan:
        _select("empty", "arm", "hand")
    # handの枠は削除から保護しても、Circleへの置換には本体の配線が必要
    scanned = [call.args[0] for call in scan.call_args_list]
    assert len(scanned) == 4
    assert {om.MFnDependencyNode(h.object()).name() for h in scanned} == {
        "armBDMainShape",
        "handBDMainShape",
        "armBDFocusBBShape",
        "handBDFocusBBShape",
    }
    tab = window.focus_tab
    assert tab.names == ("arm", "hand")
    assert "keepMe" in tab.deformable_check.toolTip()
    row = tab.deform_panel.rows["deformMatrix"]
    assert row.node_picker.node_name == "driver"
    assert row.unconnected == ("arm",)

    # 選択を変えなくても、外部操作の後は接続を読み直す
    cmds.disconnectAttr("driver.matrix", destination)
    _events()
    assert row.unconnected == ("arm", "hand")
    cmds.connectAttr("driver.matrix", "armBDFocusBBShape.deformMatrix")
    _events()
    assert row.unconnected == ("hand",)


def test_get_values_returns_shared_settings(
    window: CtrlShpEditorWindow,
) -> None:
    """両版で同じ78属性を取得し、変形タイプは専用の設定にだけ含める。"""
    editor = window.editor
    editor.set_deformable("hand", deformable=True)
    editor.deform_inputs().set_type("hand", deform_type=1)
    values = editor.get_values("arm", "hand")
    assert len(values["hand"]) == 78
    assert values["hand"] == values["arm"]
    assert "deformType" not in values["hand"]
    with pytest.raises(ValueError, match="capture_settings"):
        editor.get_values("hand", names="deformType")
    assert not editor.set_values("hand", values=values["arm"]).changed
    assert cmds.getAttr("handBDMainShape.deformType") == 1
