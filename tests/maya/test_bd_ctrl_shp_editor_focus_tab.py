# coding: utf-8
"""フォーカスタブでの範囲と変形の編集を、両シェイプの実値と照合する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast
from unittest.mock import patch

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.maya.ctrl_shp import inspection
from bd_util.ui import EnumComboBox, FloatValueStepSpinBox, qt

_scene = cast(Callable[..., str], cmds.file)
_set = cast(Callable[[str, float], None], cmds.setAttr)
_ARM = "armBDFocusBBShape"
_HAND = "handBDFocusBBShape"
_BODY = "armBDMainShape"
_STATE = qt.Qt.CheckState


def _events() -> None:
    """Maya通知後の再照会とQtの遅延削除を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _click(button: qt.QtWidgets.QAbstractButton) -> None:
    """表示中の操作可能なボタンを押し、タブの同期を待つ。"""
    assert button.isVisible() and button.isEnabled()
    button.click()
    _events()


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """変形版本体と通常版本体を登録し、前者のフォーカスタブを開く。"""
    _scene(new=True, force=True)
    for name in ("arm", "hand", "driver"):
        cmds.createNode("transform", name=name, skipSelect=True)
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        widget.editor.add_controllers("arm", "hand")
        widget.editor.set_shape("arm", shape_type="Cube", deformable=True)
        widget.editor.set_shape("hand", shape_type="Cube")
        widget.refresh()
        cmds.select("arm", replace=True)
        _events()
        widget.tabs.setCurrentIndex(4)
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        _scene(new=True, force=True)


def test_separators_below_enable_checks(window: CtrlShpEditorWindow) -> None:
    """本体・フォーカス・枠の変形を切り替えてもチェック直下の線を保つ。"""
    from bd_util.ui import HorizontalSeparator

    def check_separator(check: qt.QCheckBox) -> None:
        """同じ領域でチェックの直後に表示する横線を調べる。"""
        parent = check.parentWidget()
        assert parent is not None
        layout = parent.layout()
        assert layout is not None
        index = layout.indexOf(check)
        assert index >= 0
        item = layout.itemAt(index + 1)
        assert item is not None
        line = item.widget()
        assert isinstance(line, HorizontalSeparator)
        assert check.isVisible() and line.isVisible()
        assert check.geometry().bottom() < line.y()
        assert line.width() == check.width()

    # 枠が存在しない間も先頭の線を残し、作成後は変形欄も確認する
    tab = window.focus_tab
    check_separator(tab.check)
    _click(tab.check)
    check_separator(tab.check)
    check_separator(tab.deformable_check)
    _click(tab.deformable_check)
    check_separator(tab.deformable_check)

    # 本体側の仕切りはスクロールする変形入力と独立している
    window.tabs.setCurrentIndex(3)
    _events()
    check_separator(window.deformable_check)
    _click(window.deformable_check)
    check_separator(window.deformable_check)


def test_toggle_restores_range_and_frame(window: CtrlShpEditorWindow) -> None:
    """OFF中は詳細を隠し、再作成とUndoの両方で軸、距離、枠の状態を戻す。"""
    tab = window.focus_tab
    assert window.tabs.tabText(4) == "フォーカス"
    check = tab.check
    assert check.text() == "バウンディングボックスを指定する"
    assert not check.isChecked() and not tab.show_check.isVisible()
    assert not tab.deformable_check.isVisible()
    assert not tab.attributes.isVisible()
    _click(check)
    assert cmds.listRelatives("arm", shapes=True) == [_ARM, _BODY]
    assert cmds.nodeType(_ARM) == "bdCtrlShp_FocusBoundingBox"
    assert not tab.deformable_check.isChecked()
    assert not tab.deform_panel.isVisible()
    assert not tab.show_check.isChecked()
    assert cmds.getAttr(_ARM + ".visibility")

    # 本体と同名の属性を編集し、本体に影響しないことを確認する
    _click(tab.show_check)
    rows = tab.attributes.rows
    axis = rows["axis1"].editor
    offset = rows["offset1P"].editor
    assert isinstance(axis, EnumComboBox)
    assert isinstance(offset, FloatValueStepSpinBox)
    axis.setCurrentIndex(4)
    offset.spin_box.setValue(2.5)
    _events()
    assert cmds.getAttr(_BODY + ".axis1") == 0
    assert cmds.getAttr(_BODY + ".offset1P") == 0.5
    cmds.flushUndo()
    _click(check)
    assert not cmds.objExists(_ARM) and not tab.attributes.isVisible()
    assert rows["offset1P"].binding.is_disposed
    _click(check)

    def assert_restored() -> None:
        """再作成でも削除のUndoでも同じ設定が表示される。"""
        assert check.isChecked() and tab.show_check.isChecked()
        assert cmds.getAttr(_ARM + ".showShape")
        assert cmds.getAttr(_ARM + ".axis1") == 4
        assert cmds.getAttr(_ARM + ".offset1P") == 2.5

    assert_restored()
    cmds.undo()
    _events()
    assert not check.isChecked() and not cmds.objExists(_ARM)
    cmds.undo()
    _events()
    assert_restored()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_existing_order_changes_only_on_request(
    window: CtrlShpEditorWindow,
) -> None:
    """外部で末尾に作った枠は、明示移動でのみ先頭へ移し、Undoにも追従する。"""
    tab = window.focus_tab
    cmds.createNode(
        "bdCtrlShp_FocusBoundingBox",
        name="frame",
        parent="arm",
        skipSelect=True,
    )
    original = cmds.ls("frame", uuid=True)
    cmds.flushUndo()
    _events()
    assert tab.check.isChecked()
    assert cmds.listRelatives("arm", shapes=True) == [_BODY, "frame"]
    move = tab.order_button
    assert move.text() == "先頭に移動"
    _click(move)
    assert cmds.listRelatives("arm", shapes=True) == ["frame", _BODY]
    assert cmds.ls("frame", uuid=True) == original
    assert not (move.isVisible() and move.isEnabled())
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert move.isVisible() and move.isEnabled()


def test_mixed_focus_and_versions(window: CtrlShpEditorWindow) -> None:
    """枠の有無と版の混在を区別し、両版の調整枠を再走査せずに表示する。"""
    tab = window.focus_tab
    _click(tab.check)
    _click(tab.deformable_check)
    original = cmds.ls(_ARM, uuid=True)
    cmds.select("arm", "hand", replace=True)
    _events()
    assert tab.check.checkState() == _STATE.PartiallyChecked
    assert not tab.show_check.isVisible()
    assert not tab.deform_panel.rows

    # 両方の本体を削除できても、枠だけの削除では枠のないhandを残す
    query = window.editor.controller_query()
    names = window.selected_controllers()
    deletion = query.preview_shapes(*names)[None]
    assert [c.action for c in deletion.changes] == ["delete", "delete"]
    frames = query.preview_focus(*names, enabled=False)
    assert [c.action for c in frames.changes] == ["delete", "unchanged"]

    _click(tab.check)
    assert tab.check.checkState() == _STATE.Checked
    deform = tab.deformable_check
    assert deform.checkState() == _STATE.PartiallyChecked
    assert not tab.deform_panel.isVisible()

    # 両版の枠が揃った後は、表示の同期だけを数え、編集時の再確認は含めない
    states = window.editor.controller_query().shape_summaries(*names)
    _set(_ARM + ".showShape", True)
    with patch.object(
        inspection,
        "_shape_children",
        wraps=getattr(inspection, "_shape_children"),
    ) as children:
        getattr(tab, "_sync_frame")(states)
    children.assert_not_called()
    assert tab.show_check.checkState() == _STATE.PartiallyChecked
    _events()

    # 既に変形版の枠と通常版本体を置換せず、通常版の枠だけを変更する
    _click(deform)
    assert tab.deform_panel.isVisible()
    assert cmds.ls(_ARM, uuid=True) == original
    assert cmds.nodeType(_HAND) == "bdCtrlShp_DeformableFocusBoundingBox"
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Cube"
    cmds.undo()
    _events()
    assert deform.checkState() == _STATE.PartiallyChecked
    assert window.selected_controllers() == ("arm", "hand")


def test_circle_focus_fit_and_copy_with_cube(
    window: CtrlShpEditorWindow,
) -> None:
    """Circleを代表に、両形状の範囲を取得し、変形版本体の接続だけコピーする。"""
    tab = window.focus_tab
    window.editor.set_shape("arm", shape_type="Circle")
    window.editor.set_values("arm", values={"rootSize": 4.0})
    _set("driver.translateX", 10.0)
    cmds.connectAttr("driver.matrix", _BODY + ".deformMatrix")
    cmds.select("hand", "arm", replace=True)
    _events()
    assert window.tabs.currentIndex() == 4
    assert tab.names == ("hand", "arm")
    _click(tab.check)
    _click(tab.fit_button)
    for name, box in (("arm", _ARM), ("hand", _HAND)):
        bounds = ctrl_shp.base_bounds(name)
        assert cmds.getAttr(box + ".offset1P") == bounds.max[0]

    # 変形版の本体はCircleだけ。通常版Cube側の枠は未接続のままにする
    _click(tab.deformable_check)
    menu = tab.deform_group.create_context_menu()
    copy = next(
        a for a in menu.actions() if a.text() == "本体の変形設定をコピー"
    )
    assert copy.isEnabled()
    copy.trigger()
    _events()
    assert cmds.isConnected("driver.matrix", _ARM + ".deformMatrix")
    assert not cmds.connectionInfo(_HAND + ".deformMatrix", isDestination=True)
    assert cmds.isConnected("driver.matrix", _BODY + ".deformMatrix")


def test_copy_scale_only_to_focus(window: CtrlShpEditorWindow) -> None:
    """軸カラー本体のScaleを変形版の枠へコピーし、枠のタイプは独立して編集する。"""
    tab = window.focus_tab
    window.editor.set_shape("arm", shape_type="ColorSphere")
    cmds.connectAttr("driver.scale", _BODY + ".deformScale")
    _events()
    _click(tab.check)
    _click(tab.deformable_check)
    panel = tab.deform_panel
    assert panel.type_combo.currentText() == "Matrix"
    menu = tab.deform_group.create_context_menu()
    copy = next(
        item
        for item in menu.actions()
        if item.text() == "本体の変形設定をコピー"
    )
    assert copy.isEnabled()
    cmds.flushUndo()
    copy.trigger()
    _events()
    assert panel.type_combo.currentText() == "Scale"
    assert panel.type_combo.isEnabled() and panel.type_combo.count() == 4
    assert panel.rows["deformScale"].node_picker.node_name == "driver"
    assert cmds.isConnected("driver.scale", _ARM + ".deformScale")
    assert not cmds.objExists(_BODY + ".deformType")
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert panel.type_combo.currentText() == "Matrix"
    assert not cmds.isConnected("driver.scale", _ARM + ".deformScale")
    assert cmds.isConnected("driver.scale", _BODY + ".deformScale")


def test_frame_sync_and_protected_focus(window: CtrlShpEditorWindow) -> None:
    """外部からの枠表示の変更と追加属性による削除の保護を再選択なしで示す。"""
    tab = window.focus_tab
    cmds.select("arm", "hand", replace=True)
    _events()
    _click(tab.check)
    _set(_ARM + ".showShape", True)
    _events()
    show = tab.show_check
    assert show.checkState() == _STATE.PartiallyChecked
    _click(show)
    assert all(cmds.getAttr(name + ".showShape") for name in (_ARM, _HAND))
    _click(show)
    for name in (_ARM, _HAND):
        assert not cmds.getAttr(name + ".showShape")
        assert cmds.getAttr(name + ".visibility")
        cmds.addAttr(name, longName="keepMe", attributeType="bool")
    _events()
    check = tab.check
    assert not check.isEnabled() and "keepMe" in check.toolTip()
    cmds.deleteAttr(_HAND + ".keepMe")
    _events()
    _click(check)
    assert cmds.objExists(_ARM + ".keepMe") and not cmds.objExists(_HAND)
    assert check.checkState() == _STATE.PartiallyChecked


@pytest.mark.parametrize(
    ("button", "dx", "expected"),
    (
        (qt.Qt.MouseButton.LeftButton, 20, (1.0, 2.0)),
        (qt.Qt.MouseButton.MiddleButton, 150, (1.0, 3.0)),
    ),
)
def test_focus_offset_drag(
    window: CtrlShpEditorWindow,
    button: qt.Qt.MouseButton,
    dx: int,
    expected: tuple[float, float],
) -> None:
    """左右ドラッグは各枠の初期値を基準に加算・乗算し、本体とStepを保つ。"""
    cmds.select("arm", "hand", replace=True)
    _events()
    _click(window.focus_tab.check)
    _set(_HAND + ".offset1P", 1.5)
    _events()
    row = window.focus_tab.attributes.rows["offset1P"]
    editor = row.editor
    assert isinstance(editor, FloatValueStepSpinBox)
    editor.step_spin_box.setValue(0.25)
    origin = row.name_label
    kind = qt.QEvent.Type
    none = qt.Qt.MouseButton.NoButton
    cmds.flushUndo()
    for action, distance, changed, held in (
        (kind.MouseButtonPress, 0, button, button),
        (kind.MouseMove, dx, none, button),
        (kind.MouseButtonRelease, dx, button, none),
    ):
        point = origin.rect().center() + qt.QPoint(distance, 0)
        event = qt.QtGui.QMouseEvent(
            action,
            qt.QPointF(point),
            qt.QPointF(origin.mapToGlobal(point)),
            changed,
            held,
            qt.Qt.KeyboardModifier.NoModifier,
        )
        qt.QApplication.sendEvent(origin, event)
        _events()
    for name, value in zip((_ARM, _HAND), expected, strict=True):
        assert cmds.getAttr(name + ".offset1P") == value
    assert cmds.getAttr(_BODY + ".offset1P") == 0.5
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr(_ARM + ".offset1P") == 0.5
    assert cmds.getAttr(_HAND + ".offset1P") == 1.5
    window.tabs.setCurrentIndex(0)
    _events()
    main = window.shape_attributes.rows["offset1P"].editor
    assert isinstance(main, FloatValueStepSpinBox)
    assert main.singleStep() == 1


def test_focus_pick_and_reconnect(window: CtrlShpEditorWindow) -> None:
    """本体と異なる行列を取得し、OFFを経由しても双方の接続を維持する。"""
    tab = window.focus_tab
    cmds.connectAttr("driver.matrix", _BODY + ".deformMatrix")
    _events()
    _click(tab.check)
    _click(tab.deformable_check)
    panel = tab.deform_panel
    plug = _ARM + ".deformMatrix"
    cmds.connectAttr("driver.matrix", plug)
    _events()
    picker = panel.rows["deformMatrix"].node_picker
    assert picker.node_name == "driver"
    picker.start_pick()
    cmds.select("hand", replace=True)
    _events()
    assert window.selected_controllers() == ("arm",)
    assert cmds.isConnected("hand.matrix", plug)
    assert cmds.isConnected("driver.matrix", _BODY + ".deformMatrix")
    _click(tab.check)
    assert not panel.rows
    _click(tab.check)
    assert tab.deformable_check.isChecked()
    assert cmds.isConnected("hand.matrix", plug)
    assert panel.rows["deformMatrix"].node_picker.node_name == "hand"
    assert cmds.isConnected("driver.matrix", _BODY + ".deformMatrix")


def test_deformation_tabs_have_separate_targets(
    window: CtrlShpEditorWindow,
) -> None:
    """変形タイプと接続の変更を役割ごとに分離し、非表示時は監視を外す。"""
    tab = window.focus_tab
    _click(tab.check)
    _click(tab.deformable_check)
    panel = tab.deform_panel
    panel.type_combo.setCurrentIndex(1)
    panel.type_combo.activated.emit(1)
    _events()
    assert cmds.getAttr(_ARM + ".deformType") == 1
    assert cmds.getAttr(_BODY + ".deformType") == 0
    cmds.connectAttr("driver.scale", _ARM + ".deformScale")
    _events()
    row = panel.rows["deformScale"]
    assert row.node_picker.node_name == "driver"
    _click(row.button)
    assert not cmds.isConnected("driver.scale", _ARM + ".deformScale")
    _click(row.button)
    assert cmds.isConnected("driver.scale", _ARM + ".deformScale")

    # 別のタブで設定した値は、再表示時に現在のシーンから読み直す
    old = tab.attributes.rows["offset1P"].binding
    window.tabs.setCurrentIndex(3)
    _events()
    assert old.is_disposed and not panel.rows
    assert set(window.deform_panel.rows) == {"deformMatrix"}
    _set(_ARM + ".offset1P", 7.0)
    _set(_ARM + ".deformType", 3)
    _events()
    assert not panel.rows
    window.tabs.setCurrentIndex(4)
    _events()
    assert not window.deform_panel.rows
    assert panel.type_combo.currentIndex() == 3
    offset = tab.attributes.rows["offset1P"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    assert offset.spin_box.value() == 7.0


def test_focus_row_actions_keep_the_body(window: CtrlShpEditorWindow) -> None:
    """一括編集と右クリック操作ではフォーカスの実値だけを参照する。"""
    cmds.select("arm", "hand", replace=True)
    _events()
    panel = window.focus_tab.attributes
    _click(window.focus_tab.check)
    editor = window.editor
    editor.set_values("arm", "hand", values={"offset1P": 5.0})
    editor.set_values("hand", role="focus", values={"offset1P": 2.5})
    _events()
    assert len(editor.get_values("arm", role="focus")["arm"]) == 9
    assert len(editor.get_values("hand", role="focus")["hand"]) == 9
    for label, value in (
        ("表示されている値に揃える", 2.5),
        ("正負を反転する", -2.5),
        ("初期値に戻す", 0.5),
    ):
        menu = panel.create_row_menu("offset1P")
        action = next(a for a in menu.actions() if a.text() == label)
        assert action.isEnabled()
        action.trigger()
        _events()
        for name in ("arm", "hand"):
            assert cmds.getAttr(name + "BDFocusBBShape.offset1P") == value
            assert cmds.getAttr(name + "BDMainShape.offset1P") == 5.0


def test_focus_filters_empty_and_locked(window: CtrlShpEditorWindow) -> None:
    """本体のない親を除き、枠のロックと別の表示属性への接続を区別する。"""
    cmds.createNode("transform", name="empty", skipSelect=True)
    window.editor.add_controllers("empty")
    window.refresh()
    cmds.select("empty", "arm", "hand", replace=True)
    _events()
    tab = window.focus_tab
    _click(tab.check)
    assert not cmds.listRelatives("empty", shapes=True)
    assert tab.attributes.controller_names == ("arm", "hand")
    cmds.connectAttr("driver.visibility", _ARM + ".visibility")
    _set(_HAND + ".showShape", True)
    cmds.setAttr(_ARM + ".showShape", lock=True)
    _events()
    assert tab.show_check.checkState() == _STATE.PartiallyChecked
    _click(tab.show_check)
    assert not cmds.getAttr(_HAND + ".showShape")
    assert not cmds.getAttr(_ARM + ".showShape")
    cmds.setAttr(_HAND + ".showShape", lock=True)
    _events()
    assert not tab.show_check.isEnabled()
    assert "ロック" in tab.show_check.toolTip()

    # visibilityへの入力を保ち、ロックを解除したarmの調整枠だけを表示する
    cmds.setAttr(_ARM + ".showShape", lock=False)
    _events()
    _click(tab.show_check)
    assert tab.show_check.checkState() == _STATE.PartiallyChecked
    assert cmds.getAttr(_ARM + ".showShape")
    assert not cmds.getAttr(_HAND + ".showShape")
    assert cmds.isConnected("driver.visibility", _ARM + ".visibility")


def test_focus_preferences_after_reopening(
    window: CtrlShpEditorWindow,
) -> None:
    """取得方式を実行せずに保存し、開閉とStepも本体と分けて復元する。"""
    tab = window.focus_tab
    _click(tab.check)
    _click(tab.deformable_check)
    tab.fit_combo.setCurrentIndex(2)
    assert tab.fit_combo.currentData() == "contain"
    tab.attributes.groups["Axis"].set_expanded(False)
    tab.deform_group.set_expanded(False)
    assert not tab.deform_panel.rows
    offset = tab.attributes.rows["offset1P"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    offset.setSingleStep(0.125)
    window.dock_closed.emit()

    reopened = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(reopened, True)
        reopened.dock_attached.emit()
        reopened.editor.add_controllers("arm")
        cmds.select("arm", replace=True)
        reopened.refresh()
        _events()
        body = reopened.shape_attributes
        assert body.groups["Axis"].is_expanded()
        main = body.rows["offset1P"].editor
        assert isinstance(main, FloatValueStepSpinBox)
        assert main.singleStep() == 1
        reopened.tabs.setCurrentIndex(4)
        _events()
        focus = reopened.focus_tab
        assert focus.fit_combo.currentData() == "contain"
        assert not focus.attributes.groups["Axis"].is_expanded()
        assert not focus.deform_group.is_expanded()
        assert not focus.deform_panel.rows
        restored = focus.attributes.rows["offset1P"].editor
        assert isinstance(restored, FloatValueStepSpinBox)
        assert restored.singleStep() == 0.125
        focus.deform_group.set_expanded(True)
        _events()
        assert set(focus.deform_panel.rows) == {"deformMatrix"}
    finally:
        reopened.dock_closed.emit()
        reopened.deleteLater()
        _events()
