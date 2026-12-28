# coding: utf-8
"""コントローラーの整理、検索、選択の同期、シェイプの照会と編集を検証する。"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator, Sequence
from math import degrees
from pathlib import Path
from typing import cast
from unittest.mock import patch

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_channel_box.widget import AttributeRowWidget, ChannelBoxWidget
from bd_tools.bd_ctrl_shp_editor import (
    ControllerEntry,
    CtrlShpEditorWindow,
    Editor,
    Group,
    GroupMove,
    MoveConflict,
    MovePreview,
)
from bd_tools.bd_ctrl_shp_editor import move_dialog
from bd_tools.bd_ctrl_shp_editor import window as editor_window
from bd_tools.bd_ctrl_shp_editor.editor import ControllerQuery
from bd_util import node_types
from bd_util.maya import ctrl_shp
from bd_util.maya.ctrl_shp import inspection
from bd_util.maya.ui import (
    MayaAttributeBinding,
    MayaAttributeRow,
    create_ui_state_manager,
    get_ui_settings_file,
    maya_standard_control_height,
)
from bd_util.ui import (
    STANDARD_ATTRIBUTE_EDITOR_WIDTH,
    BoolCheckBox,
    BoolComboBox,
    EnumComboBox,
    FloatSliderSpinBox,
    FloatValueStepSpinBox,
    GroupBox,
    IntSliderSpinBox,
    ValueLadder,
    qt,
)
from scripts._stage4_drag import wait_ladder_unlock

_REMOVE_EMPTY = "空グループ/全ての空グループを削除"
_SELECT_ALL = "選択/全て選択する"
_CONFLICT_KEY = "preferences/main/move_conflict"
_CTRL = qt.Qt.KeyboardModifier.ControlModifier
_SHIFT = qt.Qt.KeyboardModifier.ShiftModifier
_ALT = qt.Qt.KeyboardModifier.AltModifier
_LEFT = qt.Qt.MouseButton.LeftButton
_MIDDLE = qt.Qt.MouseButton.MiddleButton
_set_scalar = cast(Callable[[str, bool | int | float], None], cmds.setAttr)


def _new_scene() -> None:
    """シーンとUndo履歴を初期化する。"""
    cast(Callable[..., str], cmds.file)(new=True, force=True)


def _events() -> None:
    """Maya通知後に予約されたQtの更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _press(
    widget: qt.QWidget,
    key: int,
    modifiers: qt.Qt.KeyboardModifier = qt.Qt.KeyboardModifier.NoModifier,
) -> None:
    """名前の編集や範囲選択に使うキーを送る。"""
    qt.QApplication.sendEvent(
        widget,
        qt.QtGui.QKeyEvent(qt.QEvent.Type.KeyPress, key, modifiers),
    )
    _events()


def _commit_name(tree: qt.QTreeWidget, name: str) -> None:
    """ツリーに表示された名前の編集欄で入力を確定する。"""
    _events()
    field = tree.findChild(qt.QLineEdit)
    assert isinstance(field, qt.QLineEdit) and field.isVisible()
    field.setText(name)
    _press(field, qt.Qt.Key.Key_Return)


def _click_row(
    tree: qt.QTreeWidget,
    item: qt.QTreeWidgetItem | None,
    button: qt.Qt.MouseButton = qt.Qt.MouseButton.LeftButton,
    *,
    modifiers: qt.Qt.KeyboardModifier = qt.Qt.KeyboardModifier.NoModifier,
    double: bool = False,
) -> None:
    """矢印を避けて表示行を押下・解放し、未指定ならツリー下端の空白を押す。"""
    viewport = tree.viewport()
    if item is None:
        position = viewport.rect().center()
        position.setY(viewport.height() - 8)
        assert not tree.indexAt(position).isValid()
    else:
        # 合成マウス入力では実クリックに伴うフォーカス移動も再現する
        tree.setFocus(qt.Qt.FocusReason.MouseFocusReason)
        rect = tree.visualItemRect(item)
        assert rect.isValid()
        position = rect.center()
    release = (qt.QEvent.Type.MouseButtonRelease, qt.Qt.MouseButton.NoButton)
    events = [(qt.QEvent.Type.MouseButtonPress, button), release]
    if double:
        events.extend(((qt.QEvent.Type.MouseButtonDblClick, button), release))
    for kind, buttons in events:
        event = qt.QtGui.QMouseEvent(
            kind,
            qt.QPointF(position),
            qt.QPointF(viewport.mapToGlobal(position)),
            button,
            buttons,
            modifiers,
        )
        qt.QApplication.sendEvent(viewport, event)
    _events()


def _drag_row(
    tree: qt.QTreeWidget,
    item: qt.QTreeWidgetItem,
    destination: qt.QPoint,
    *,
    button: qt.Qt.MouseButton = qt.Qt.MouseButton.MiddleButton,
    before_release: Callable[[], None] | None = None,
) -> None:
    """表示中の行から指定位置までドラッグし、解放の直前に追加操作を行える。"""
    viewport = tree.viewport()
    rect = tree.visualItemRect(item)
    assert rect.isValid() and viewport.rect().contains(rect.center())
    kind = qt.QEvent.Type
    none = qt.Qt.MouseButton.NoButton
    for action, position, changed, pressed in (
        (kind.MouseButtonPress, rect.center(), button, button),
        (kind.MouseMove, destination, none, button),
        (kind.MouseButtonRelease, destination, button, none),
    ):
        if before_release is not None and action == kind.MouseButtonRelease:
            before_release()
        event = qt.QtGui.QMouseEvent(
            action,
            qt.QPointF(position),
            qt.QPointF(viewport.mapToGlobal(position)),
            changed,
            pressed,
            qt.Qt.KeyboardModifier.NoModifier,
        )
        qt.QApplication.sendEvent(viewport, event)
    _events()


def _assert_synced(window: CtrlShpEditorWindow, *names: str) -> None:
    """表示更新後も編集対象とMaya選択が同じ順序で揃っていることを確認する。"""
    assert window.selected_controllers() == names
    assert tuple(cmds.ls(selection=True) or []) == names


def _menu_actions(window: CtrlShpEditorWindow) -> dict[str, qt.QAction]:
    """見出しと項目名の組で、2種類の「解除」を区別する。"""
    menu = window.context_menu()
    actions: dict[str, qt.QAction] = {}
    section = ""
    for item in menu.actions():
        if not item.isVisible():
            continue
        if isinstance(item, qt.QtWidgets.QWidgetAction):
            assert not item.isEnabled()
            section = item.text()
        else:
            actions[f"{section}/{item.text()}"] = item
    return actions


def _trigger(window: CtrlShpEditorWindow, path: str) -> None:
    """現在の選択に対する右クリックメニューから指定した操作を実行する。"""
    action = _menu_actions(window)[path]
    assert action.isEnabled()
    action.trigger()
    _events()


@pytest.fixture(autouse=True)
def controller_scene() -> Iterator[None]:
    """ルートと入れ子の名前空間に同名のコントローラーを用意する。"""
    _new_scene()
    cmds.namespace(addNamespace="Rig")
    cmds.namespace(addNamespace="Sub", parent=":Rig")
    for name in ("arm", "Rig:arm", "Rig:Sub:arm"):
        cmds.createNode("transform", name=name, skipSelect=True)
    cmds.createNode("joint", name="hand", skipSelect=True)
    cmds.createNode("multMatrix", name="armMatrix", skipSelect=True)
    try:
        yield
    finally:
        _new_scene()


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """standaloneで実際の編集画面だけを表示し、監視を確実に終了する。"""
    widget = CtrlShpEditorWindow()
    qt.QWidget.setVisible(widget, True)
    widget.dock_attached.emit()
    _events()
    try:
        yield widget
    finally:
        if not widget.is_disposed:
            widget.dock_closed.emit()
        widget.deleteLater()
        _events()


def test_editor_namespace_and_selection() -> None:
    """UIを開かず、対象リグだけの重複しない登録と選択を行う。"""
    editor = Editor()
    assert editor.namespace == ":"
    assert {":", "Rig", "Rig:Sub"}.issubset(editor.namespaces())
    cmds.select("arm", "armMatrix", "Rig:arm", "hand", replace=True)
    assert editor.can_add_selection()
    editor.add_selection()
    assert not editor.can_add_selection()
    editor.add_controllers("arm")
    assert [row.name for row in editor.entries()] == ["arm", "hand"]

    # 子の名前空間も完全一致で区別し、短名から正しい実体を選択する
    editor.set_namespace("Rig")
    assert editor.entries() == ()
    assert editor.can_add_selection()
    editor.add_selection()
    assert editor.selected_names() == ("arm",)
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")
    assert editor.selected_names() == ()
    editor.select_controllers("arm")
    assert cmds.ls(selection=True) == ["Rig:Sub:arm"]

    # 登録解除は他の名前空間の登録やシーンのノードに影響しない
    editor.remove_controllers("arm")
    assert not editor.entries()
    assert cmds.objExists("Rig:Sub:arm")
    editor.set_namespace("Rig")
    assert [row.name for row in editor.entries()] == ["arm"]
    editor.set_namespace(":")
    assert [row.name for row in editor.entries()] == ["arm", "hand"]


def test_editor_shape_states_follow_registered_targets() -> None:
    """登録名とグループを混在させ、重複を除いた順で直下の状態を取得する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Cube", name="custom", parent="arm")
    cmds.createNode("bdCtrlShp_DeformableCube", parent="hand")
    cmds.createNode("bdCtrlShp_FocusBoundingBox", parent="hand")
    cmds.createNode("joint", name="finger")
    editor = Editor()
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", parent=arm)
    hand = editor.create_group("Hand", parent=arm)
    editor.add_controllers("hand", "finger", parent=hand)

    # Mayaで選択中の別リグに影響せず、本体のないjointも結果に含める
    cmds.select("Rig:arm", replace=True)
    before = cmds.ls(long=True)
    cmds.flushUndo()
    assert editor.shape_states() == ()
    states = editor.shape_states("hand", arm, hand, "arm")
    assert tuple(state.controller_name for state in states) == (
        "hand",
        "arm",
        "finger",
    )
    flex, cube, empty = states
    assert flex.shape_type == "Cube" and flex.deformable is True
    assert flex.has_focus_bounding_box
    assert cube.shape_type == "Cube" and cube.deformable is False
    assert cube.main_shape is not None and cube.main_shape.name == "custom"
    assert not cube.has_focus_bounding_box
    assert empty.shape_type is empty.deformable is None
    assert cmds.ls(long=True) == before
    assert cmds.ls(selection=True) == ["Rig:arm"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_capture_settings_reads_existing_shapes() -> None:
    """編集対象外の形状も登録名から個別の本体設定を取得できる。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Circle", parent="arm")
    cmds.createNode("bdCtrlShp_DeformableColorSphere", parent="hand")
    editor = Editor()
    editor.add_controllers("arm", "hand")
    cmds.flushUndo()

    # 平面固有のオフセットと、変形タイプがない軸カラーの変形版を区別する
    captured = editor.capture_settings("arm", "hand")
    circle = captured["arm"].main
    sphere = captured["hand"].main
    assert circle is not None and circle.shape_type == ctrl_shp.names.CIRCLE
    assert not circle.deformable and "offset2" in dict(circle.values)
    assert sphere is not None
    assert sphere.shape_type == ctrl_shp.names.COLOR_SPHERE
    assert sphere.deformable and "offset2" not in dict(sphere.values)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_shape_states_use_registered_namespace() -> None:
    """Mayaの現在の名前空間と相対名モードにかかわらず登録先を照会する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Sphere", parent="Rig:Sub:arm")
    editor = Editor()
    editor.add_controllers("arm")
    root = editor.group_items("arm")
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")

    # ルート、親リグ、子リグに同じ短名のtransformが存在する
    cmds.namespace(setNamespace=":Rig")
    try:
        cmds.namespace(relativeNames=True)
        (state,) = editor.shape_states("arm", "Rig:Sub:arm")
        assert state.controller_name == "Rig:Sub:arm"
        assert state.shape_type == "Sphere"
        with pytest.raises(ValueError):
            editor.shape_states(root)
        with pytest.raises(ValueError):
            editor.shape_states("Rig:arm")
    finally:
        cmds.namespace(relativeNames=False)
        cmds.namespace(setNamespace=":")

    editor.set_namespace(":")
    assert editor.shape_states(root)[0].shape_type is None
    with pytest.raises(ValueError):
        editor.shape_states("hand")


def test_editor_shape_states_follow_scene_changes() -> None:
    """外部でのシェイプ追加、親の改名、削除、Undoを再登録なしで反映する。"""
    editor = Editor()
    group = editor.create_group("Body")
    editor.add_controllers("arm", parent=group)
    assert editor.shape_states(group)[0].shape_type is None
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Cube", parent="arm")
    cmds.rename("arm", "upperArm")
    (state,) = editor.shape_states(group, "upperArm")
    assert state.controller_name == "upperArm" and state.shape_type == "Cube"

    # 欠損した登録は飛ばし、Undoで戻った実体を再び照会する
    cmds.delete("upperArm")
    assert editor.shape_states("upperArm", group) == ()
    cmds.undo()
    assert editor.shape_states(group)[0].shape_type == "Cube"
    cmds.undo()
    assert editor.shape_states(group)[0].controller_name == "arm"
    cmds.undo()
    assert editor.shape_states("arm")[0].shape_type is None


def test_editor_controller_query_rechecks_new_body_before_delete() -> None:
    """UIを開かず、照会後に追加された本体も含めて削除可否を判定し直す。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    editor.set_shape("hand", shape_type="Cube")
    names = ("hand", "arm", "hand")
    cmds.select("Rig:arm", replace=True)
    cmds.flushUndo()

    # 登録順と異なる重複指定でも、概要と操作用の本体と削除候補の順序が揃う
    query = editor.controller_query()
    hand, arm = query.shape_summaries(*names)
    assert (hand.controller_name, arm.controller_name) == ("hand", "arm")
    body, empty = query.shape_states(*names)
    assert body.main_shape is not None
    assert body.main_shape.m_obj == hand.main_shapes[0].m_obj
    assert not arm.main_shapes and empty.main_shape is None
    preview = query.preview_shape(*names, shape_type=None)
    assert preview.would_change
    assert [(c.controller_name, c.action) for c in preview.changes] == [
        ("hand", "delete"),
        ("arm", "unchanged"),
    ]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 後から追加した本体がロック中なら、先頭の本体も削除しない
    cmds.createNode(
        "bdCtrlShp_Cube", parent="arm", name="newArm", skipSelect=True
    )
    cmds.lockNode("newArm", lock=True)
    cmds.flushUndo()
    with pytest.raises(ValueError, match="arm"):
        editor.set_shape(*names, shape_type=None)
    current = editor.controller_query()
    summaries = current.shape_summaries(*names)
    assert [len(s.main_shapes) for s in summaries] == [1, 1]
    (error,) = current.preview_shape(*names, shape_type=None).errors
    assert error.controller_name == "arm" and error.reason
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # ロック解除後の新しい照会から一括削除でき、Undoで両方が戻る
    cmds.lockNode("newArm", lock=False)
    refreshed = editor.controller_query()
    assert refreshed.preview_shape(*names, shape_type=None).would_change
    editor.set_shape(*names, shape_type=None)
    assert [s.shape_type for s in editor.shape_states(*names)] == [None, None]
    cmds.undo()
    assert [s.shape_type for s in editor.shape_states(*names)] == ["Cube"] * 2
    assert cmds.ls(selection=True) == ["Rig:arm"]


def test_editor_set_shape_uses_registered_targets_and_one_undo() -> None:
    """入れ子と個別指定の重複や欠損を除き、既存のCubeを保って一括作成する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Cube", name="original", parent="arm")
    original = cmds.ls("original", uuid=True)
    cmds.createNode("transform", name="wrist")
    cmds.createNode("joint", name="finger")
    editor = Editor()
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", "wrist", parent=arm)
    hand = editor.create_group("Hand", parent=arm)
    editor.add_controllers("hand", "finger", parent=hand)
    cmds.delete("finger")
    rows = editor.tree_rows()

    # Mayaで選択した別リグは対象に含めず、明示した手を先頭にする
    cmds.select("Rig:arm", replace=True)
    cmds.flushUndo()
    items = ("hand", arm, hand, "finger")
    preview = editor.preview_shape(*items, shape_type="Cube")
    assert preview.can_apply and preview.would_change
    assert [(c.controller_name, c.action) for c in preview.changes] == [
        ("hand", "create"),
        ("arm", "unchanged"),
        ("wrist", "create"),
    ]
    assert cmds.ls(type="bdCtrlShp_Cube") == ["original"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 同型の再指定はUndo履歴を増やさず、一度のUndoで新規分だけが消える
    editor.set_shape(*items, shape_type="Cube")
    assert [s.shape_type for s in editor.shape_states(arm)] == ["Cube"] * 3
    assert cmds.ls("original", uuid=True) == original
    assert not editor.preview_shape(arm, shape_type="Cube").would_change
    editor.set_shape(arm, shape_type="Cube")
    cmds.undo()
    assert cmds.ls(type="bdCtrlShp_Cube") == ["original"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert [s.shape_type for s in editor.shape_states(arm)] == ["Cube"] * 3
    assert cmds.ls(selection=True) == ["Rig:arm"]
    assert editor.tree_rows() == rows


def test_editor_set_shape_respects_namespace_and_explicit_targets() -> None:
    """未指定時や不正な項目の混在時は作成せず、登録先のリグだけを編集する。"""
    editor = Editor()
    editor.add_controllers("arm")
    root = editor.group_items("arm")
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")
    cmds.select("Rig:Sub:arm", replace=True)
    cmds.flushUndo()
    assert not editor.preview_shape(shape_type="Cube").changes
    editor.set_shape(shape_type="Cube")
    with pytest.raises(ValueError):
        editor.set_shape("arm", root, shape_type="Cube")
    with pytest.raises(ValueError):
        editor.set_shape("arm", "missing", shape_type="Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 短名と名前空間付きの指定を重ねても親と同じ名前空間に1つだけ作成する
    (change,) = editor.preview_shape(
        "arm", "Rig:Sub:arm", shape_type="Cube"
    ).changes
    assert change.controller_name == "Rig:Sub:arm"
    editor.set_shape("arm", "Rig:Sub:arm", shape_type="Cube")
    assert cmds.objExists("|Rig:Sub:arm|Rig:Sub:armBDMainShape")
    assert cmds.ls(type="bdCtrlShp_Cube") == ["Rig:Sub:armBDMainShape"]


def test_editor_set_shape_rechecks_group_before_creation() -> None:
    """事前確認後に子がロックされたら、同じグループの他の子も変更しない。"""
    editor = Editor()
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=arm)
    assert editor.preview_shape(arm, shape_type="Cube").can_apply
    cmds.lockNode("hand", lock=True)
    cmds.flushUndo()
    with pytest.raises(ValueError, match="hand"):
        editor.set_shape(arm, shape_type="Cube")
    preview = editor.preview_shape(arm, shape_type="Cube")
    assert not preview.can_apply
    (error,) = preview.errors
    assert error.controller_name == "hand" and error.reason
    assert all(not s.main_shapes for s in editor.shape_states(arm))
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_deletes_and_restores_cubes_per_controller() -> None:
    """重複を含む指定でも、各Cubeの設定と登録位置を一括操作の前後で保つ。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Cube", name="armCustom", parent="arm")
    cmds.createNode("bdCtrlShp_Cube", name="handCustom", parent="hand")
    cmds.createNode("locator", name="otherShape", parent="hand")
    _set_scalar("arm.tx", 8.0)
    _set_scalar("armCustom.geoScaleX", 2.5)
    _set_scalar("armCustom.drawStyle", 1)
    _set_scalar("armCustom.overrideEnabled", True)
    _set_scalar("armCustom.overrideColor", 13)
    _set_scalar("handCustom.geoScaleX", 0.5)
    _set_scalar("handCustom.overrideEnabled", True)
    _set_scalar("handCustom.overrideRGBColors", True)
    _set_scalar("handCustom.overrideColorG", 0.25)
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    rows = editor.tree_rows()
    cmds.select("hand", "arm", replace=True)
    cmds.flushUndo()

    # 唯一の子を削除しても親は残り、削除の再指定では履歴が増えない
    preview = editor.preview_shape(group, shape_type=None)
    assert preview.would_change
    assert [c.action for c in preview.changes] == ["delete", "delete"]
    editor.set_shape("hand", group, shape_type=None)
    editor.set_shape(group, shape_type=None)
    assert cmds.listRelatives("arm", children=True) is None
    assert cmds.listRelatives("hand", children=True) == ["otherShape"]
    assert cmds.getAttr("arm.tx") == 8.0
    assert editor.tree_rows() == rows
    assert cmds.ls(selection=True) == ["hand", "arm"]
    cmds.undo()
    assert cmds.objExists("armCustom") and cmds.objExists("handCustom")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert not cmds.ls(type="bdCtrlShp_Cube")

    # 作成と設定の適用もまとめて取り消し、Redoで個別の設定を再現する
    editor.set_shape(group, shape_type="Cube")
    assert cmds.getAttr("armCustom.geoScaleX") == 2.5
    assert cmds.getAttr("handCustom.geoScaleX") == 0.5
    cmds.undo()
    assert not cmds.ls(type="bdCtrlShp_Cube")
    cmds.redo()
    assert cmds.getAttr("armCustom.drawStyle") == 1
    assert cmds.getAttr("armCustom.overrideEnabled")
    assert cmds.getAttr("armCustom.overrideColor") == 13
    assert cmds.getAttr("handCustom.overrideRGBColors")
    assert cmds.getAttr("handCustom.overrideColorG") == 0.25
    assert cmds.ls(selection=True) == ["hand", "arm"]
    assert editor.tree_rows() == rows


def test_editor_cube_settings_follow_parent_across_rigs() -> None:
    """同名の別リグを区別し、改名した親の現在の名前空間で復元する。"""
    editor = Editor()
    for rig, shape, scale in (
        (":", "rootCustom", 2.0),
        ("Rig", "Rig:rigCustom", 3.0),
    ):
        editor.set_namespace(rig)
        editor.add_controllers("arm")
        editor.set_shape("arm", shape_type="Cube")
        main = editor.shape_states("arm")[0].main_shape
        assert main is not None
        cmds.rename(main.full_path, shape)
        _set_scalar(shape + ".geoScaleX", scale)
        editor.set_shape("arm", shape_type=None)

    # 登録の短名と所属リグが両方変わっても元の実体にだけ設定を戻す
    cmds.rename("Rig:arm", ":Rig:Sub:upperArm")
    editor.set_namespace(":")
    editor.set_shape("arm", shape_type="Cube")
    editor.set_namespace("Rig:Sub")
    editor.set_shape("upperArm", shape_type="Cube")
    assert cmds.getAttr("rootCustom.geoScaleX") == 2.0
    assert cmds.getAttr("Rig:Sub:rigCustom.geoScaleX") == 3.0
    assert not editor.shape_states("upperArm")[0].deformable


def test_editor_cube_settings_use_latest_successful_delete() -> None:
    """Undo後の再編集を優先し、失敗した削除で以前の設定を上書きしない。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    editor.set_shape("arm", "hand", shape_type="Cube")
    cmds.createNode("locator", name="otherShape", parent="arm")
    _set_scalar("armBDMainShape.geoScaleX", 2.0)
    editor.set_shape("arm", shape_type=None)
    cmds.undo()
    _set_scalar("armBDMainShape.geoScaleX", 3.0)
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 3.0
    editor.set_shape("arm", shape_type=None)
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 3.0

    # 別の親のロックで失敗した後、外部で削除すると最後の成功時の値に戻る
    _set_scalar("armBDMainShape.geoScaleX", 4.0)
    cmds.lockNode("hand", lock=True)
    with pytest.raises(ValueError, match="hand"):
        editor.set_shape("arm", "hand", shape_type=None)
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 4.0
    cmds.delete("armBDMainShape")
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 3.0


def test_editor_warns_when_all_cubes_are_protected() -> None:
    """削除候補が全て保護されるときも、実行時だけ警告し履歴を残さない。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    editor.set_shape("arm", shape_type="Cube")
    cmds.addAttr("armBDMainShape", longName="keepMe", attributeType="bool")
    cmds.flushUndo()
    warnings: list[str] = []

    def record(message: str, kind: int, _data: object) -> None:
        """対象の追加属性を含むMayaの警告を数える。"""
        if kind == om.MCommandMessage.kWarning and "keepMe" in message:
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        preview = editor.preview_shape("arm", "hand", shape_type=None)
        assert not preview.errors and not preview.can_apply
        assert not preview.would_change and not warnings
        with patch.object(ctrl_shp, "capture_main_settings") as capture:
            editor.set_shape("arm", "hand", shape_type=None)
            capture.assert_not_called()
    finally:
        om.MMessage.removeCallback(callback)
    assert len(warnings) == 1 and "armBDMainShape" in warnings[0]
    assert cmds.objExists("armBDMainShape.keepMe")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("late", (False, True))
def test_editor_keeps_saved_settings_for_protected_cube(
    monkeypatch: pytest.MonkeyPatch, late: bool
) -> None:
    """初回確認時と実行直前のどちらで除外しても、前回の退避値を保つ。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    editor.set_shape("arm", "hand", shape_type="Cube")
    body = "armBDMainShape"
    _set_scalar(body + ".geoScaleX", 2.0)
    editor.set_shape("arm", shape_type=None)
    editor.set_shape("arm", shape_type="Cube")
    _set_scalar(body + ".geoScaleX", 3.0)
    _set_scalar("handBDMainShape.geoScaleX", 4.0)
    capture = ctrl_shp.capture_main_settings
    captured: list[str] = []

    def capture_and_protect(shape: node_types.Shape) -> ctrl_shp.MainSettings:
        """事前確認後に追加属性が作られる状況も再現する。"""
        settings = capture(shape)
        captured.append(settings.name)
        if late and settings.name == body:
            cmds.addAttr(body, longName="keepMe", attributeType="bool")
        return settings

    if not late:
        cmds.addAttr(body, longName="keepMe", attributeType="bool")
    monkeypatch.setattr(ctrl_shp, "capture_main_settings", capture_and_protect)
    editor.set_shape("arm", "hand", shape_type=None)
    assert (body in captured) == late
    assert cmds.objExists(body + ".keepMe")
    assert not cmds.objExists("handBDMainShape")

    # 保護された本体を外部で削除し、各親で最後に成功した値を取り出す
    cmds.delete(body)
    editor.set_shape("arm", "hand", shape_type="Cube")
    assert cmds.getAttr(body + ".geoScaleX") == 2.0
    assert cmds.getAttr("handBDMainShape.geoScaleX") == 4.0


def test_editor_rejects_locked_focus_before_reading_cube_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """削除できない本体が混在する場合、設定の取得前に全体を中止する。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    editor.set_shape("arm", "hand", shape_type="Cube")
    editor.set_focus("hand", enabled=True)
    cmds.lockNode("handBDFocusBBShape", lock=True)
    cmds.connectAttr("arm.visibility", "handBDMainShape.visibility")
    cmds.flushUndo()

    def reject_capture(shape: object) -> None:
        """事前確認で止めるべき対象の属性にアクセスしたら失敗させる。"""
        pytest.fail(f"設定の取得が呼ばれました。{shape}")

    monkeypatch.setattr(ctrl_shp, "capture_main_settings", reject_capture)
    with pytest.raises(ValueError, match="hand"):
        editor.set_shape("arm", "hand", shape_type=None)
    assert len(cmds.ls(type="bdCtrlShp_Cube")) == 2
    assert cmds.objExists("handBDFocusBBShape")
    assert cmds.isConnected("arm.visibility", "handBDMainShape.visibility")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_cube_settings_do_not_transfer_to_a_different_parent() -> None:
    """一時情報を別のEditor、同名の新しい親、新規シーンへ引き継がない。"""
    editor = Editor()
    editor.add_controllers("arm")
    editor.set_shape("arm", shape_type="Cube")
    _set_scalar("armBDMainShape.geoScaleX", 2.0)
    editor.set_shape("arm", shape_type=None)
    other = Editor()
    other.add_controllers("arm")
    other.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 1.0

    # 同じ登録位置に別のノードを再捕捉しても既定値で開始する
    cmds.delete("arm")
    cmds.createNode("transform", name="arm")
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 1.0
    _set_scalar("armBDMainShape.geoScaleX", 3.0)
    editor.set_shape("arm", shape_type=None)
    _new_scene()
    cmds.createNode("transform", name="arm")
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 1.0


def test_editor_attributes_follow_registered_order_and_one_undo() -> None:
    """入れ子と短名の指定が重なっても各本体を一度だけ指定順に編集する。"""
    editor = Editor()
    arm = editor.create_group("Arm")
    hand = editor.create_group("Hand", parent=arm)
    editor.add_controllers("hand", parent=hand)
    editor.add_controllers("arm", parent=arm)
    editor.set_shape(arm, shape_type="Cube")
    editor.set_values("arm", values={"size": 2.0})
    items = ("arm", arm, hand, "hand")
    names = ("size", "geoScaleX")
    before = editor.get_values(*items, names=iter(names))
    assert tuple(before) == ("arm", "hand")
    assert before == {
        "arm": {"size": 2.0, "geoScaleX": 1.0},
        "hand": {"size": 1.0, "geoScaleX": 1.0},
    }
    assert len(editor.get_values("arm")["arm"]) == 78

    # 照会後にロックされた属性は実行時に判定し直す
    targets = editor.attribute_editability(*items, names=names)
    assert len(targets) == 4 and all(t.editable for t in targets)
    cmds.setAttr("handBDMainShape.geoScaleX", lock=True)
    cmds.select("Rig:arm", replace=True)
    cmds.flushUndo()
    result = editor.add_values(
        *items, values={"size": 0.5, "geoScaleX": -0.25}
    )
    assert result.changed == targets[:3]
    (skip,) = result.skipped
    assert (skip.controller_name, skip.name) == ("hand", "geoScaleX")
    assert skip.reason and not skip.editable
    after = editor.get_values(*items, names=names)
    assert after == {
        "arm": {"size": 2.5, "geoScaleX": 0.75},
        "hand": {"size": 1.5, "geoScaleX": 1.0},
    }
    cmds.undo()
    assert editor.get_values(*items, names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert editor.get_values(*items, names=names) == after
    assert cmds.ls(selection=True) == ["Rig:arm"]


def test_editor_multiply_values_uses_each_current_value_once() -> None:
    """登録が重複しても各本体の実値に一度だけ倍率を掛け、一括でUndoできる。"""
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    editor.set_shape(group, shape_type="Cube")
    editor.set_values(
        "arm", values={"geoOffsetX": 3, "geoRotateY": 45, "overrideColor": 13}
    )
    editor.set_values(
        "hand",
        values={"geoOffsetX": -4, "geoRotateY": -30, "overrideColor": 6},
    )
    factors = {"geoOffsetX": -2, "geoRotateY": 0, "overrideColor": 1.5}
    before = editor.get_values(group, names=factors)
    cmds.flushUndo()

    # 距離・角度・カラーをまとめて変更し、色番号の中間値を四捨五入する
    result = editor.multiply_values("arm", group, values=factors)
    assert len(result.changed) == 6 and not result.skipped
    after = editor.get_values(group, names=factors)
    assert after == {
        "arm": {"geoOffsetX": -6, "geoRotateY": 0, "overrideColor": 20},
        "hand": {"geoOffsetX": 8, "geoRotateY": 0, "overrideColor": 9},
    }
    cmds.undo()
    assert editor.get_values(group, names=factors) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert editor.get_values(group, names=factors) == after


def test_editor_value_drag_deduplicates_group_and_names() -> None:
    """UIを開かずにグループと短名で指定し、各本体の開始値に一度だけ加算する。"""
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    editor.set_shape(group, shape_type="Cube")
    editor.set_values("arm", values={"geoOffsetX": 3})
    editor.set_values("hand", values={"geoOffsetX": -4})
    items = ("hand", group, "arm")
    before = editor.get_values(group, names="geoOffsetX")
    cmds.flushUndo()

    # プレビューの再計算は履歴に残さず、指定順で一括確定する
    edit = editor.begin_value_drag_edit(*items, names="geoOffsetX")
    try:
        for steps in (-1, 2):
            edit.preview_steps(steps, increments={"geoOffsetX": 0.25})
        assert editor.get_values(group, names="geoOffsetX") == {
            "arm": {"geoOffsetX": 3.5},
            "hand": {"geoOffsetX": -3.5},
        }
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        result = edit.commit()
    finally:
        edit.cancel()
    assert tuple(t.controller_name for t in result.changed) == ("hand", "arm")
    cmds.undo()
    assert editor.get_values(group, names="geoOffsetX") == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_divide_values_preserves_integer_midpoint() -> None:
    """登録グループの各本体を一度だけ割り、色番号の中間値を切り上げる。"""
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    editor.set_shape(group, shape_type="Cube")
    editor.set_values("arm", values={"overrideColor": 3})
    editor.set_values("hand", values={"overrideColor": 15})
    result = editor.divide_values("arm", group, values={"overrideColor": 6})
    assert len(result.changed) == 2
    assert editor.get_values(group, names="overrideColor") == {
        "arm": {"overrideColor": 1},
        "hand": {"overrideColor": 3},
    }
    cmds.flushUndo()
    with pytest.raises(ZeroDivisionError):
        editor.divide_values(
            group, values={"geoScaleX": 2, "overrideColor": 0}
        )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_negate_values_skips_only_ineligible_targets() -> None:
    """負の倍率では範囲外で全体を止め、正負反転では反転可能な項目だけ変える。"""
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    editor.set_shape(group, shape_type="Cube")
    editor.set_values(group, values={"geoOffsetX": 3, "wideWidth": 2})
    cmds.setAttr("handBDMainShape.geoOffsetX", lock=True)
    names = ("geoOffsetX", "wideWidth")
    before = editor.get_values(group, names=names)
    cmds.flushUndo()

    # 倍率指定では幅の範囲外エラーでオフセットも変わらない
    with pytest.raises(ValueError, match="wideWidth"):
        editor.multiply_values(group, values={name: -1 for name in names})
    assert editor.get_values(group, names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 正負反転では幅とロックされた手のオフセットを個別に除外する
    assert not editor.can_negate_values("hand", names=names)
    assert editor.can_negate_values(group, names=iter(names))
    result = editor.negate_values(group, "arm", names=iter(names))
    (changed,) = result.changed
    assert (changed.controller_name, changed.name) == ("arm", "geoOffsetX")
    assert {(item.controller_name, item.name) for item in result.skipped} == {
        ("arm", "wideWidth"),
        ("hand", "geoOffsetX"),
        ("hand", "wideWidth"),
    }
    assert editor.get_values(group, names=names) == {
        "arm": {"geoOffsetX": -3, "wideWidth": 2},
        "hand": {"geoOffsetX": 3, "wideWidth": 2},
    }
    cmds.undo()
    assert editor.get_values(group, names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_attributes_distinguish_missing_and_unsupported() -> None:
    """本体なし・属性なし・本体重複は空欄にし、欠損した親だけを除く。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("transform", name="empty")
    cmds.createNode("transform", name="multiple")
    cmds.createNode("bdCtrlShp_ColorSphere", parent="hand")
    cmds.createNode("bdCtrlShp_Cube", parent="multiple")
    cmds.createNode("bdCtrlShp_Sphere", parent="multiple")
    editor = Editor()
    group = editor.create_group("Body")
    editor.add_controllers("arm", "hand", "multiple", "empty", parent=group)
    editor.set_shape("arm", shape_type="Cube")
    cmds.rename("arm", "upperArm")
    cmds.flushUndo()
    assert editor.get_values("hand", names="size") == {"hand": {"size": 1.0}}
    values = editor.get_values(group, names="scale1P3")
    assert values == {
        "upperArm": {"scale1P3": 1.0},
        "hand": {},
        "multiple": {},
        "empty": {},
    }
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 欠損中の親は除外理由の対象にも含めず、Undoで戻ったら再編集する
    cmds.delete("upperArm")
    assert "upperArm" not in editor.get_values(group)
    result = editor.set_values(group, "upperArm", values={"scale1P3": 3})
    assert not result.changed
    assert [t.controller_name for t in result.skipped] == [
        "hand",
        "multiple",
        "empty",
    ]
    cmds.undo()
    assert editor.get_values(group, names="scale1P3") == values
    editor.set_values(group, values={"scale1P3": 3})
    assert editor.get_values("upperArm", names="scale1P3") == {
        "upperArm": {"scale1P3": 3.0}
    }


def test_editor_attributes_respect_namespace_and_explicit_targets() -> None:
    """Mayaの相対名モードでも登録先に限定し、不正な指定で一部を変更しない。"""
    editor = Editor()
    editor.add_controllers("arm")
    root = editor.group_items("arm")
    editor.set_shape(root, shape_type="Cube")
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")
    editor.set_shape("arm", shape_type="Cube")
    cmds.select("Rig:Sub:arm", replace=True)
    cmds.namespace(setNamespace=":Rig")
    try:
        cmds.namespace(relativeNames=True)
        cmds.flushUndo()
        assert editor.get_values() == {}
        assert editor.attribute_editability(names="size") == ()
        assert not editor.set_values(values={"size": 4}).changed
        assert not editor.add_values(values={"size": 1}).changed
        assert not editor.multiply_values(values={"size": 2}).changed
        assert not editor.negate_values(names="geoOffsetX").changed
        assert not editor.reset_values(groups="Transform").changed
        with pytest.raises(ValueError):
            editor.set_values("arm", root, values={"size": 4})
        with pytest.raises(ValueError):
            editor.set_values("arm", "unknown", values={"size": 4})
        with pytest.raises(ValueError):
            editor.reset_values("arm", "Rig:arm", names="size")
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)

        result = editor.set_values("arm", "Rig:Sub:arm", values={"size": 2})
        (target,) = result.changed
        assert target.controller_name == "Rig:Sub:arm"
        assert editor.get_values("arm", names="size") == {"arm": {"size": 2.0}}
    finally:
        cmds.namespace(relativeNames=False)
        cmds.namespace(setNamespace=":")
    assert cmds.getAttr("armBDMainShape.size") == 1.0
    assert cmds.getAttr("Rig:Sub:armBDMainShape.size") == 2.0


def test_editor_attribute_reset_and_recreation_use_latest_values() -> None:
    """範囲外なら全体を維持し、初期化を含む最新の設定で本体を再作成する。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    group = editor.group_items("arm", "hand")
    editor.set_shape(group, shape_type="Cube")
    editor.set_values(group, values={"axis1": 4, "size": 2.5})
    editor.set_values("hand", values={"overrideColor": 31})
    before = editor.get_values(group)
    cmds.flushUndo()

    # 手のカラーだけが上限を超えても、それ以前の対象に変更を残さない
    with pytest.raises(ValueError, match="hand"):
        editor.add_values(group, values={"size": 1, "overrideColor": 1})
    assert editor.get_values(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    result = editor.reset_values("arm", group, names="size", groups="Axis")
    assert len(result.changed) == 4
    assert result.unchanged and not result.skipped
    after = editor.get_values(group)
    assert after["hand"]["overrideColor"] == 31
    assert after["arm"]["size"] == 1.0 and after["arm"]["axis1"] == 0
    cmds.undo()
    assert editor.get_values(group) == before
    cmds.redo()
    editor.set_shape(group, shape_type=None)
    assert not editor.set_values(group, values={"size": 4}).changed
    editor.set_shape(group, shape_type="Cube")
    assert editor.get_values(group) == after


def test_editor_search_uses_tree_order_without_changing_maya() -> None:
    """登録順やDAG階層に依存せず、選択とUndo履歴を維持して検索する。"""
    editor = Editor()
    body = editor.create_group("Body")
    left = editor.create_group("L", parent=body)
    empty = editor.create_group("Empty", parent=body)
    cmds.createNode("transform", name="palm", parent="arm", skipSelect=True)
    editor.add_controllers("arm")
    editor.add_controllers("palm", "hand", parent=left)
    cmds.select("armMatrix", "arm", replace=True)
    cmds.flushUndo()
    before = editor.tree_rows()
    branch = ("palm", "hand")

    # グループの祖先と短名にまたがる検索でも、DAGの親は照合しない
    assert editor.search_controllers("") == ("palm", "hand", "arm")
    assert editor.search_controllers("HAND body") == ("hand",)
    assert editor.search_controllers("body", target="controller") == ()
    assert editor.search_controllers("body", target="group") == branch
    assert editor.search_controllers("arm") == ("arm",)
    assert editor.search_controllers("body", parent=left) == branch
    assert editor.search_groups("body", parent=body) == (left, empty)
    assert editor.search_groups("hand") == ()

    assert editor.tree_rows() == before
    assert editor.controller_names(body) == branch
    assert cmds.ls(selection=True) == ["armMatrix", "arm"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editor_search_respects_namespace_and_parent_identity() -> None:
    """同名の登録とグループをリグごとに区別し、対象外の親を拒否する。"""
    editor = Editor()
    root = editor.create_group("Body")
    editor.add_controllers("arm", "hand", parent=root)
    editor.set_namespace("Rig:Sub")
    body = editor.create_group("Body")
    editor.add_controllers("arm", parent=body)
    assert editor.search_controllers("body") == ("arm",)
    assert editor.search_controllers("Rig") == ()
    assert editor.search_groups("") == (body,)

    removed = editor.create_group("Old")
    editor.ungroup(removed)
    for parent in (root, removed, Editor().create_group("Body")):
        with pytest.raises(ValueError):
            editor.search_controllers("", parent=parent)
        with pytest.raises(ValueError):
            editor.search_groups("", parent=parent)


def test_editor_search_follows_moves_renames_and_undo() -> None:
    """グループの改名・移動と、名前空間をまたぐノードの改名を検索に反映する。"""
    editor = Editor()
    body = editor.create_group("Body")
    limb = editor.create_group("Limb")
    editor.add_controllers("hand", parent=limb)
    assert editor.search_controllers("body") == ()
    editor.move_items(limb, parent=body)
    editor.rename_group(limb, "Upper")
    assert editor.search_groups("body upper") == (limb,)
    assert editor.search_controllers("upper hand", parent=body) == ("hand",)

    # UIの改名通知がなくても、Undoで元のリグと所属を復元する
    cmds.rename("hand", ":Rig:wrist")
    assert editor.search_controllers("", include_missing=True) == ()
    editor.set_namespace("Rig")
    assert editor.search_controllers("wrist") == ("wrist",)
    cmds.undo()
    editor.set_namespace(":")
    assert editor.search_controllers("body hand", parent=limb) == ("hand",)


def test_editor_search_skips_shadowed_missing_registration() -> None:
    """欠損名を別の登録が使う間は、欠損を含む検索でも元の枝に重複させない。"""
    editor = Editor()
    old = editor.create_group("Old")
    editor.add_controllers("arm", parent=old)
    editor.add_controllers("hand")
    cmds.delete("arm")
    assert editor.search_controllers("old") == ()
    assert editor.search_controllers("old", include_missing=True) == ("arm",)
    cmds.rename("hand", "arm")
    assert editor.search_controllers("", include_missing=True) == ("arm",)
    assert (
        editor.search_controllers("", parent=old, include_missing=True) == ()
    )

    # 改名だけを戻すと欠損行が再び現れ、削除も戻すと通常の検索に復帰する
    cmds.undo()
    assert editor.search_controllers("") == ("hand",)
    assert editor.search_controllers("", include_missing=True) == (
        "arm",
        "hand",
    )
    cmds.undo()
    assert editor.search_controllers("old") == ("arm",)


def test_group_edits_leave_maya_unchanged() -> None:
    """グループ操作はMayaのDAG、選択、Undo履歴を変えない。"""
    editor = Editor()
    cmds.select("armMatrix", replace=True)
    before = cmds.ls(long=True)
    cmds.flushUndo()

    # グループ単体を選んで親を作り、子の先頭に別の登録を移す
    names = ["arm", "hand"]
    editor.add_controllers(*names)
    left = editor.group_items("arm", name="L")
    arm = editor.group_items(left, name="Arm")
    editor.move_items("hand", parent=left, index=0)
    editor.rename_group(left, "左")
    assert left.name == "左"
    assert left.long_name == "Arm / 左"
    assert editor.children(parent=arm) == (left,)
    assert editor.tree_rows() == (
        (None, arm),
        (arm, left),
        (left, ControllerEntry("hand", True)),
        (left, ControllerEntry("arm", True)),
    )
    assert [row.name for row in editor.entries()] == ["hand", "arm"]

    # 親だけを解除し、子グループの中身をまとめて登録解除する
    editor.ungroup(arm)
    assert editor.children() == (left,)
    assert left.long_name == "左"
    editor.remove_controllers(*names)
    assert editor.children(parent=left) == ()
    assert editor.empty_groups() == (left,)
    editor.remove_empty_groups()
    assert editor.children() == ()
    assert cmds.ls(long=True) == before
    assert cmds.ls(selection=True) == ["armMatrix"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("conflict", ("rename", "merge"))
def test_move_preserves_missing_registration_and_maya(
    conflict: MoveConflict,
) -> None:
    """複数移動後も欠損した登録を保ち、MayaのUndoで削除だけを戻せる。"""
    editor = Editor()
    source = editor.create_group("Source")
    arm = editor.create_group("Arm", parent=source)
    left = editor.create_group("L", parent=arm)
    target = editor.create_group("Target")
    existing = editor.create_group("Arm", parent=target)
    existing_left = editor.create_group("L", parent=existing)
    editor.add_controllers("hand", parent=left)
    editor.add_controllers("arm", parent=existing_left)
    cmds.createNode("transform", name="wrist", parent="arm", skipSelect=True)
    editor.add_controllers("wrist")
    keys = {row.name: row.key for row in editor.entries()}
    cmds.select("wrist", "armMatrix", replace=True)
    cmds.flushUndo()
    cmds.delete("hand")

    # 事前確認と既定のエラー処理は、同時に指定した単独の登録も動かさない
    dag = cmds.ls(long=True)
    rows = editor.tree_rows()
    preview = editor.preview_move("wrist", arm, parent=target, index=0)
    assert isinstance(preview, MovePreview)
    assert preview.has_conflicts and preview.would_change
    assert preview.renames == (GroupMove("Source / Arm", "Target / Arm1"),)
    assert preview.merges == (
        GroupMove("Source / Arm", "Target / Arm"),
        GroupMove("Source / Arm / L", "Target / Arm / L"),
    )
    with pytest.raises(ValueError):
        editor.move_items("wrist", arm, parent=target, index=0)
    assert editor.tree_rows() == rows

    # 指定順によらず、残る項目をツリー順で挿入する
    editor.move_items("wrist", arm, parent=target, index=0, conflict=conflict)
    wrist = ControllerEntry("wrist", True)
    if conflict == "rename":
        assert editor.children(parent=target) == (arm, wrist, existing)
        assert arm.long_name == preview.renames[0].destination
        owner = left
    else:
        assert editor.children(parent=target) == (wrist, existing)
        assert existing_left.long_name == preview.merges[1].destination
        owner = existing_left
    assert editor.children(parent=source) == ()
    assert editor.children(parent=owner)[-1] == ControllerEntry("hand", False)
    assert cmds.ls(long=True) == dag
    assert cmds.ls(selection=True) == ["wrist", "armMatrix"]

    # 連番付与や統合はUndo履歴に入らず、復帰した登録は移動先に残る
    cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.children(parent=owner)[-1] == ControllerEntry("hand", True)
    assert {row.name: row.key for row in editor.entries()} == keys


def test_move_rejects_invalid_items_before_editing() -> None:
    """別リグや解除済みのグループ、未登録の実在ノードを含む一括操作を拒否する。"""
    editor = Editor()
    target = editor.create_group("Target")
    removed = editor.create_group("Arm")
    editor.ungroup(removed)
    editor.add_controllers("arm")
    editor.set_namespace("Rig")
    foreign = editor.create_group("Arm")
    editor.add_controllers("arm", parent=foreign)
    editor.set_namespace(":")
    rows = editor.tree_rows()
    for item in (foreign, removed, "Rig:arm", "hand"):
        with pytest.raises(ValueError):
            editor.preview_move("arm", item, parent=target)
        with pytest.raises(ValueError):
            editor.move_items("arm", item, parent=target, conflict="merge")
    with pytest.raises(ValueError):
        editor.preview_move("arm", parent=foreign)
    with pytest.raises(ValueError):
        editor.move_items("arm", parent=foreign, conflict="rename")
    assert editor.tree_rows() == rows
    editor.set_namespace("Rig")
    assert editor.controller_names(foreign) == ("arm",)


def test_group_scope_and_registration() -> None:
    """同じ名前のグループと登録をリグごとに分離し、別の編集対象を拒否する。"""
    editor = Editor()
    root = editor.create_group("Arm")
    cmds.select("arm", "Rig:arm", "armMatrix", replace=True)
    editor.add_selection(parent=root)
    editor.add_controllers("arm")
    assert editor.children() == (root,)
    assert editor.children(parent=root) == (ControllerEntry("arm", True),)

    # リグ外や別のEditorに属するグループには登録できない
    editor.set_namespace("Rig")
    rig = editor.create_group("Arm")
    other = Editor()
    other.set_namespace("Rig")
    for foreign in (root, other.create_group("Arm")):
        with pytest.raises(ValueError):
            editor.add_controllers("arm", parent=foreign)
    assert editor.entries() == ()
    editor.add_controllers("arm", parent=rig)
    editor.select_controllers(rig)
    assert cmds.ls(selection=True) == ["Rig:arm"]
    editor.set_namespace(":")
    editor.select_controllers(root)
    assert cmds.ls(selection=True) == ["arm"]


def test_group_selection_tracks_identity_and_excludes_missing() -> None:
    """親子の混在選択で重複と欠損を除外し、Undo後も同じ階層で復帰する。"""
    editor = Editor()
    arm = editor.create_group("Arm")
    left = editor.create_group("L", parent=arm)
    editor.add_controllers("arm", "hand", parent=left)
    cmds.createNode("transform", name="foot", skipSelect=True)
    editor.add_controllers("foot")
    cmds.rename("arm", "upperArm")
    assert editor.controller_names(arm, left, "hand") == ("upperArm", "hand")

    # 欠損行を残し、有効な子とグループ外の単独指定を選ぶ
    cmds.delete("upperArm")
    assert editor.children(parent=left) == (
        ControllerEntry("upperArm", False),
        ControllerEntry("hand", True),
    )
    editor.select_controllers(arm, left, "hand", "foot")
    assert cmds.ls(selection=True) == ["hand", "foot"]

    # 選択、削除、改名を順に戻す
    cmds.undo()
    cmds.undo()
    assert editor.controller_names(left) == ("upperArm", "hand")
    cmds.undo()
    assert editor.controller_names(left) == ("arm", "hand")


def test_editor_reads_current_identity() -> None:
    """スクリプト単体でも改名・削除・Undo直後に現在の状態を取得する。"""
    editor = Editor()
    editor.add_controllers("arm")
    cmds.rename("arm", "upperArm")
    assert editor.entries()[0].name == "upperArm"
    cmds.delete("upperArm")
    assert not editor.entries()[0].exists
    cmds.undo()
    assert editor.entries()[0].exists
    cmds.undo()
    assert editor.entries()[0].name == "arm"


def test_namespace_rename_restores_group_on_undo() -> None:
    """別リグに移した登録のUndoで元のグループと順番を復元する。"""
    editor = Editor()
    group = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=group)
    cmds.undoInfo(openChunk=True)
    try:
        cmds.rename("arm", ":Rig:elbow")
        cmds.rename("hand", ":Rig:wrist")
    finally:
        cmds.undoInfo(closeChunk=True)
    assert editor.controller_names(group) == ()
    editor.set_namespace("Rig")
    assert editor.children() == (
        ControllerEntry("elbow", True),
        ControllerEntry("wrist", True),
    )
    cmds.undo()
    editor.set_namespace(":")
    assert editor.controller_names(group) == ("arm", "hand")
    assert editor.children() == (group,)


def test_unregister_with_shadowed_name() -> None:
    """欠損中の名前と改名後の名前が重なっても登録解除した行を復活させない。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    cmds.delete("arm")
    cmds.rename("hand", "arm")
    editor.remove_controllers("arm")
    assert editor.entries() == ()
    assert cmds.objExists("arm")


def test_rename_to_missing_name_preserves_undo() -> None:
    """別の登録が一時的に欠損行と同名になっても両方の実体を追跡する。"""
    editor = Editor()
    editor.add_controllers("arm", "hand")
    cmds.delete("arm")
    cmds.rename("hand", "arm")
    assert editor.entries()[0].exists
    cmds.undo()
    cmds.undo()
    assert [row.name for row in editor.entries()] == ["arm", "hand"]
    assert all(row.exists for row in editor.entries())


def test_reject_ambiguous_names_before_registering() -> None:
    """リグ内の短名が一意でなければ、先行する登録も追加しない。"""
    group = cmds.createNode("transform", name="group1")
    cmds.createNode("transform", name="arm", parent=group)
    editor = Editor()
    cmds.select("hand", "|group1|arm", replace=True)
    assert not editor.can_add_selection()
    with pytest.raises(ValueError):
        editor.add_controllers("hand", "arm")
    assert editor.entries() == ()


def _activate_shape(window: CtrlShpEditorWindow, label: str) -> None:
    """形状タイプの表示名から候補を探し、利用者の確定通知を送る。"""
    combo = window.shape_combo
    index = combo.findText(label)
    assert index >= 0 and combo.isEnabled()
    combo.setCurrentIndex(index)
    combo.activated.emit(index)
    _events()


def _wheel(widget: qt.QWidget, delta: int) -> None:
    """フォーカスを移さずに指定した欄へホイールの1ノッチを送る。"""
    point = widget.rect().center()
    event = qt.QtGui.QWheelEvent(
        qt.QPointF(point),
        qt.QPointF(widget.mapToGlobal(point)),
        qt.QPoint(),
        qt.QPoint(0, delta),
        qt.Qt.MouseButton.NoButton,
        qt.Qt.KeyboardModifier.NoModifier,
        qt.Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    qt.QApplication.sendEvent(widget, event)
    _events()


@pytest.mark.parametrize("enabled", (False, True))
@pytest.mark.parametrize("focused", (False, True))
def test_shape_combo_wheel_requires_focus_and_never_deletes(
    window: CtrlShpEditorWindow, enabled: bool, focused: bool
) -> None:
    """設定とフォーカスに応じて作成・置換を許可し、削除と混在時の変更を防ぐ。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", replace=True)
    window.refresh()
    combo = window.shape_combo
    window.wheel_menu.override_actions[enabled].trigger()
    policy = qt.Qt.FocusPolicy
    assert combo.focusPolicy() == (
        policy.WheelFocus if enabled else policy.StrongFocus
    )
    window.activateWindow()
    (combo if focused else window.search_edit).setFocus()
    _events()
    assert combo.hasFocus() == focused
    assert combo.currentText() == "None"
    cmds.flushUndo()
    _wheel(combo, -120)
    if not (enabled or focused):
        assert combo.currentText() == "None"
        assert ctrl_shp.main_shape("arm") is None
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        return

    # 1Dと2Dの境界を往復し、先頭のLineからはNoneへ戻さない
    assert combo.currentText() == "Line"
    assert cmds.ls(type="bdCtrlShp_Line") == ["armBDMainShape"]
    assert window.shape_icons.buttons["Line"].isChecked()
    _wheel(combo, -120)
    assert combo.currentText() == "CrossLine"
    assert window.shape_icons.buttons["CrossLine"].isChecked()
    assert not window.shape_icons.buttons["Line"].isChecked()
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_CrossLine"
    _wheel(combo, 120)
    assert combo.currentText() == "Line"
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_Line"
    cmds.flushUndo()
    _wheel(combo, 120)
    assert combo.currentText() == "Line"
    assert cmds.objExists("armBDMainShape")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # Mixedの内部インデックスは-1なので、下方向にも削除を許可しない
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    assert combo.placeholderText() == "Mixed"
    cmds.flushUndo()
    for delta in (-120, 120):
        _wheel(combo, delta)
        assert combo.currentIndex() == -1
        assert cmds.ls(type="bdCtrlShp_Line") == ["armBDMainShape"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_combo_wheel_stops_at_last_shape(
    window: CtrlShpEditorWindow,
) -> None:
    """軸カラーから「その他」へ進み、末尾のGearでは先頭へ回り込まない。"""
    _select_cubes(window)
    window.wheel_menu.override_actions[True].trigger()
    combo = window.shape_combo
    _activate_shape(window, "ColorSphere")
    _wheel(combo, -120)
    assert combo.currentText() == "Gear"
    assert window.shape_icons.buttons["Gear"].isChecked()
    before = cmds.ls(type="bdCtrlShp_Gear", uuid=True)
    assert len(before) == 2
    cmds.flushUndo()
    _wheel(combo, -120)
    assert combo.currentText() == "Gear"
    assert cmds.ls(type="bdCtrlShp_Gear", uuid=True) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_focus_fit_wheel_only_changes_mode(
    window: CtrlShpEditorWindow,
) -> None:
    """未フォーカス時のホイール設定に従い、方式を変えても取得は実行しない。"""
    _select_cubes(window)
    window.editor.set_values("arm", values={"offset1P": 5.0})
    window.editor.set_focus("arm", "hand", enabled=True)
    window.tabs.setCurrentIndex(4)
    window.activateWindow()
    window.search_edit.setFocus()
    _events()
    combo = window.focus_tab.fit_combo
    assert combo.isVisible() and not combo.hasFocus()
    cmds.flushUndo()

    # 選択欄を閉じたまま共通の設定を切り替え、フォーカスの有無も試す
    window.wheel_menu.override_actions[False].trigger()
    _wheel(combo, -120)
    assert combo.currentData() == "shape"
    window.wheel_menu.override_actions[True].trigger()
    _wheel(combo, -120)
    assert combo.currentData() == "center"
    window.wheel_menu.override_actions[False].trigger()
    combo.setFocus()
    _wheel(combo, -120)
    assert combo.currentData() == "contain"
    assert cmds.getAttr("armBDFocusBBShape.offset1P") == 0.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_wheel_settings_between_tools(window: CtrlShpEditorWindow) -> None:
    """両画面の共通チェックと個別の入力方針をイベント待ちなしで同期する。"""
    _select_cubes(window)
    offset = _offset_editor(window)
    channel = ChannelBoxWidget()
    try:
        channel.show()
        _events()
        row = next(
            row
            for row in channel.row_widgets
            if row.row.attribute.name == "translateX"
        )
        assert isinstance(row, AttributeRowWidget)
        translate = row.editor
        assert isinstance(translate, FloatValueStepSpinBox)
        editor_menu = window.wheel_menu
        channel_menu = channel.wheel_menu

        # EditorだけOFFに固定し、もう一方から共通設定をONにする
        editor_menu.override_actions[False].trigger()
        channel_menu.common_action.trigger()
        assert editor_menu.common_action.isChecked()
        assert offset.spin_box.wheel_requires_focus()
        assert offset.step_spin_box.wheel_requires_focus()
        assert (
            window.shape_combo.focusPolicy() == qt.Qt.FocusPolicy.StrongFocus
        )
        assert not translate.spin_box.wheel_requires_focus()
        assert not translate.step_spin_box.wheel_requires_focus()

        # 継承に戻すとその場で最新の設定に従い、逆方向の変更も反映する
        editor_menu.override_actions[None].trigger()
        assert not offset.spin_box.wheel_requires_focus()
        assert not offset.step_spin_box.wheel_requires_focus()
        assert window.shape_combo.focusPolicy() == qt.Qt.FocusPolicy.WheelFocus
        channel_menu.override_actions[True].trigger()
        editor_menu.common_action.trigger()
        assert not channel_menu.common_action.isChecked()
        assert offset.spin_box.wheel_requires_focus()
        assert not translate.spin_box.wheel_requires_focus()
        channel_menu.override_actions[None].trigger()
        assert translate.spin_box.wheel_requires_focus()

        # Qtの遅延破棄を待たずに閉じた画面への通知が止まる
        window.dock_closed.emit()
        channel_menu.common_action.trigger()
        assert not editor_menu.common_action.isChecked()
        assert not translate.spin_box.wheel_requires_focus()
    finally:
        channel.dispose()
        channel.close()
        channel.deleteLater()
        _events()


def test_fixed_attribute_editor_width(window: CtrlShpEditorWindow) -> None:
    """右のタブを標準幅に保ち、左の一覧だけを内容の最小幅まで伸縮する。"""
    assert window.findChild(qt.QSplitter) is None
    left = window.controller_tree.parentWidget()
    assert left is not None
    assert left.isAncestorOf(window.filter_group)
    assert not left.isAncestorOf(window.namespace_combo)
    assert window.tabs.minimumWidth() == STANDARD_ATTRIBUTE_EDITOR_WIDTH
    assert window.tabs.maximumWidth() == STANDARD_ATTRIBUTE_EDITOR_WIDTH
    initial_width = window.width()
    list_width = left.width()

    # タブ切替や拡縮でも左右の増減分を全て一覧に割り当てる
    for index, width in enumerate(
        (initial_width, initial_width + 200, window.minimumSizeHint().width())
    ):
        window.tabs.setCurrentIndex(index)
        window.resize(width, window.height())
        _events()
        assert window.tabs.width() == STANDARD_ATTRIBUTE_EDITOR_WIDTH
        assert left.geometry().right() < window.tabs.x()
        assert left.width() == list_width + width - initial_width
        assert left.width() == window.controller_tree.width()
        assert left.width() == window.filter_group.width()
    assert left.width() == left.minimumSizeHint().width()


def test_settings_panel_follows_filtered_targets(
    window: CtrlShpEditorWindow,
) -> None:
    """検索で編集対象を失うと監視を解除し、解除後は元のタブと幅に戻す。"""
    tree = window.controller_tree
    width = tree.width()
    assert not window.tabs.isVisible()
    _select_cubes(window)
    window.tabs.setCurrentIndex(1)
    _events()
    draw = window.draw_attributes
    watched = _watched_names(draw.rows)
    assert watched and window.tabs.isVisible()
    assert tree.width() == width

    # 検索に一致する選択がなくなっても左側を広げない
    window.search_edit.setText("no_match")
    _events()
    assert not window.selected_controllers()
    assert not window.tabs.isVisible()
    assert not _watched_names(draw.rows)
    assert tree.width() == width

    window.search_edit.clear()
    _events()
    assert window.selected_controllers() == ("arm", "hand")
    assert window.tabs.isVisible() and window.tabs.currentIndex() == 1
    assert _watched_names(draw.rows) == watched
    assert tree.width() == width


@pytest.mark.parametrize("close_from_qt", (False, True))
def test_shape_tab_layout_and_preferences(
    window: CtrlShpEditorWindow, close_from_qt: bool
) -> None:
    """旧分割位置があっても標準幅を使い、ほかの個人設定は復元する。"""
    assert window.tabs.count() == 5
    assert window.tabs.tabText(0) == "形状"
    assert window.tabs.tabText(1) == "描画"
    assert window.tabs.tabText(2) == "表示"
    assert window.tabs.tabToolTip(2) == "描画オーバーライド"
    assert window.tabs.tabText(3) == "変形"
    assert window.tabs.tabText(4) == "フォーカス"
    assert window.tabs.widget(4) is window.focus_tab
    assert window.tabs.widget(3).isAncestorOf(window.deformable_check)
    assert window.tabs.widget(0).isAncestorOf(window.shape_combo)
    assert window.shape_combo.height() == window.namespace_combo.height()
    assert window.settings_menu.title() == "設定"
    assert window.settings_menu.menuAction() in window.menu_bar.actions()
    assert "wheel_editing_without_focus" not in window.ui_state.registered_keys
    action = window.wheel_menu.common_action
    assert action in window.settings_menu.actions()
    assert action.text() == "共通設定"
    assert window.wheel_menu.override_actions[None].isChecked()
    assert action.isCheckable() and not action.isChecked()

    # 検索と表示、ホイール設定を保存し、分割位置は新規保存しない
    window.search_target_combo.setCurrentIndex(2)
    window.show_controllers_check.setChecked(False)
    action.trigger()
    if close_from_qt:
        qt.QWidget.close(window)
    else:
        window.dock_closed.emit()
    assert window.is_disposed
    assert not _editor_preferences().contains(
        "preferences/main/ui_state/widgets/splitter/state"
    )

    # 旧版で左右の幅を変えて保存した状態を再現する
    splitter = qt.QSplitter(qt.Qt.Orientation.Horizontal)
    splitter.addWidget(qt.QWidget())
    splitter.addWidget(qt.QWidget())
    splitter.moveSplitter(100, 1)
    legacy = create_ui_state_manager("bd_ctrl_shp_editor/preferences/main")
    legacy.register_splitter("splitter", splitter)
    assert legacy.save()
    reopened = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(reopened, True)
        reopened.dock_attached.emit()
        _events()
        assert reopened.tabs.width() == STANDARD_ATTRIBUTE_EDITOR_WIDTH
        assert reopened.wheel_menu.common_action.isChecked()
        assert reopened.wheel_menu.override_actions[None].isChecked()
        assert (
            reopened.shape_combo.focusPolicy() == qt.Qt.FocusPolicy.WheelFocus
        )
        assert reopened.search_target_combo.currentIndex() == 2
        assert not reopened.show_controllers_check.isChecked()
        assert not reopened.shape_combo.isEnabled()
        assert reopened.shape_combo.currentIndex() == -1
    finally:
        reopened.dock_closed.emit()
        reopened.deleteLater()
        _events()


def test_selection_refresh_shares_registration_lookup(
    window: CtrlShpEditorWindow,
) -> None:
    """選択だけの更新では登録を一度照合し、全行と色見本の監視を更新しない。"""
    editor = window.editor
    editor.add_controllers("arm", "hand")
    editor.set_shape("arm", shape_type="Cube")
    window.refresh()
    _events()
    tree = window.controller_tree
    appearance = tree.appearance

    with (
        patch.object(
            editor, "refresh_names", wraps=editor.refresh_names
        ) as lookup,
        patch.object(appearance, "sync", wraps=appearance.sync) as rows,
        patch.object(
            window.shape_combo, "sync", wraps=window.shape_combo.sync
        ) as display,
    ):
        # Mixedでは全候補を照会するが、登録を照合し直す必要はない
        cmds.select("hand", "arm", replace=True)
        _events()
        _assert_synced(window, "hand", "arm")
        assert window.shape_combo.placeholderText() == "Mixed"
        lookup.assert_called_once()
        display.assert_called_once()
        rows.assert_not_called()

        # ツリーからの選択は表示とMayaへの反映で別々に検証し、再通知は消化する
        lookup.reset_mock()
        display.reset_mock()
        _click_row(tree, tree.topLevelItem(1))
        _assert_synced(window, "hand")
        assert window.shape_combo.currentText() == "None"
        assert lookup.call_count == 2
        display.assert_called_once()
        rows.assert_not_called()

        # 明示更新では階層・監視・選択・表示を一度の照合で同期する
        lookup.reset_mock()
        window.refresh()
        rows.assert_called_once()
        lookup.assert_called_once()


def test_selection_refresh_shares_shape_inspection(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """形状表示と候補の可否を合わせ、親の直下を更新ごとに一度だけ調べる。"""
    window.editor.add_controllers("arm", "hand")
    window.editor.set_shape("arm", shape_type="Cube")
    window.refresh()
    _events()
    combo = window.shape_combo
    seen: list[str] = []
    inspect = cast(
        Callable[..., ctrl_shp.ShapeSummary], getattr(inspection, "_inspect")
    )

    def record(*args: object, **kwargs: object) -> ctrl_shp.ShapeSummary:
        """実際に直下を調べた親を照会順に記録する。"""
        state = inspect(*args, **kwargs)
        seen.append(state.controller_name)
        return state

    # 混在時は作成と削除の両方を判定しても、各親の照会は1回で済む
    monkeypatch.setattr(inspection, "_inspect", record)
    for names, label in (
        (("arm",), "Cube"),
        (("hand",), "None"),
        (("hand", "arm"), "Mixed"),
    ):
        seen.clear()
        cmds.select(*names, replace=True)
        _events()
        _assert_synced(window, *names)
        assert tuple(seen) == names
        assert (combo.currentText() or combo.placeholderText()) == label
        assert combo.isEnabled()

    # 同じ選択を再表示すると、ロックされた親への作成だけが禁止される
    cmds.lockNode("hand", lock=True)
    seen.clear()
    window.refresh()
    assert seen == ["hand", "arm"]
    assert combo.isEnabled() and combo.placeholderText() == "Mixed"
    assert combo.is_selectable(0)
    assert not any(combo.is_selectable(i) for i in range(1, combo.count()))
    assert "hand" in combo.toolTip() and "ロック" in combo.toolTip()


def test_selection_refresh_tracks_direct_hierarchy_edits(
    window: CtrlShpEditorWindow,
) -> None:
    """Pythonだけで行った改名と同数の登録入れ替えも次の選択で反映する。"""
    editor = window.editor
    group = editor.create_group("Arm")
    editor.add_controllers("arm", parent=group)
    window.refresh()
    tree = window.controller_tree
    _events()

    group.rename("Body")
    cmds.select("arm", replace=True)
    _events()
    assert tree.topLevelItem(0).text(0) == "Body"
    _assert_synced(window, "arm")

    editor.remove_controllers("arm")
    editor.add_controllers("hand", parent=group)
    cmds.select("hand", replace=True)
    _events()
    assert tree.topLevelItem(0).child(0).text(0) == "hand"
    _assert_synced(window, "hand")

    # ツリーから選ぶ場合も、自分で発生させたMaya通知と一緒に追加登録を捨てない
    editor.add_controllers("arm")
    _click_row(tree, tree.topLevelItem(0))
    assert tree.topLevelItem(1).text(0) == "arm"
    _assert_synced(window, "hand")


def test_selection_refresh_honors_another_selection_callback(
    window: CtrlShpEditorWindow,
) -> None:
    """ツリーからの選択を別の処理が変更した場合は最後のMaya選択に合わせる。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("hand", replace=True)
    window.refresh()
    _assert_synced(window, "hand")
    tree = window.controller_tree

    def redirect(*_args: object) -> None:
        """別ツールからの選び直しを再現する。"""
        if cmds.ls(selection=True) == ["arm"]:
            cmds.select("hand", replace=True)

    callback = om.MEventMessage.addEventCallback("SelectionChanged", redirect)
    try:
        _click_row(tree, tree.topLevelItem(0))
        _assert_synced(window, "hand")
    finally:
        om.MMessage.removeCallback(callback)


def test_selection_refresh_keeps_group_in_relative_namespace(
    window: CtrlShpEditorWindow,
) -> None:
    """相対名モードのリグでも自分の選択通知でグループを解除しない。"""
    editor = window.editor
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")
    group = editor.group_items("arm")
    window.refresh()
    tree = window.controller_tree
    cmds.namespace(setNamespace=":Rig")
    try:
        cmds.namespace(relativeNames=True)
        _click_row(tree, tree.topLevelItem(0))
        assert tree.single_group() is group
        assert window.selected_controllers() == ("arm",)
        assert cmds.ls(selection=True) == ["Sub:arm"]
    finally:
        cmds.namespace(relativeNames=False)
        cmds.namespace(setNamespace=":")


def test_selection_refresh_survives_tab_change(
    window: CtrlShpEditorWindow,
) -> None:
    """選択通知を処理する前に別タブを表示しても、最新の代表に接続する。"""
    _select_cubes(window)
    cmds.select("arm", replace=True)
    window.tabs.setCurrentIndex(1)
    _events()
    _assert_synced(window, "arm")
    assert window.draw_attributes.controller_names == ("arm",)


def test_shape_combo_follows_registered_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """未選択と空グループでは設定を隠し、本体のない親には作成欄を示す。"""
    combo = window.shape_combo
    assert not window.tabs.isVisible()
    assert combo.count() == 33
    assert tuple(combo.itemText(i) for i in range(combo.count())) == (
        "None",
        *ctrl_shp.editable_shape_names(),
    )
    assert combo.currentIndex() == -1 and not combo.placeholderText()
    assert not combo.isEnabled()

    # 独自名の既存Cubeを登録し、表示上の変更だけでは削除しない
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_Cube", name="original", parent="arm")
    original = cmds.ls("original", uuid=True)
    cmds.select("arm", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    assert combo.isEnabled() and combo.currentText() == "Cube"
    cmds.flushUndo()
    combo.setCurrentIndex(0)
    window.refresh()
    _events()
    assert combo.currentText() == "Cube"
    assert cmds.ls("original", uuid=True) == original
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # ツリーからの選択とMayaからの選択をどちらも表示に反映する
    window.editor.add_controllers("hand")
    window.editor.create_group("Empty")
    window.refresh()
    tree = window.controller_tree
    _click_row(tree, tree.topLevelItem(1))
    assert combo.isEnabled() and combo.currentText() == "None"
    cmds.select("arm", replace=True)
    _events()
    assert combo.currentText() == "Cube"
    _click_row(tree, tree.topLevelItem(2))
    assert not window.selected_controllers()
    assert not window.tabs.isVisible()
    assert not combo.isEnabled() and combo.currentIndex() == -1
    assert not combo.placeholderText()

    # 未選択と本体のない親を行き来しても、作成欄の表示を切り替える
    _click_row(tree, tree.topLevelItem(1))
    assert combo.isVisible() and combo.isEnabled()
    assert combo.currentText() == "None"
    tree.clearSelection()
    _events()
    assert not window.tabs.isVisible()


@pytest.mark.parametrize("click", (False, True))
def test_shape_combo_search_applies_only_on_commit(
    window: CtrlShpEditorWindow, click: bool
) -> None:
    """検索・仮選択・取消は編集せず、確定した形状に両版を一度で置換する。"""
    _select_cubes(window)
    window.editor.set_deformable("arm", deformable=True)
    combo = window.shape_combo
    tree = window.controller_tree

    def check(label: str) -> None:
        """検索中も選択欄、アイコン、ツリーが実際の本体を示すことを確認する。"""
        _events()
        _assert_synced(window, "arm", "hand")
        assert combo.currentText() == label
        assert [
            name
            for name, button in window.shape_icons.buttons.items()
            if button.isChecked()
        ] == [label]
        for i, name in enumerate(("arm", "hand")):
            expected = "Deformable" + label if i == 0 else label
            assert _tree_label(tree.topLevelItem(i)) == expected
            actual = cmds.nodeType(name + "BDMainShape")
            assert actual == "bdCtrlShp_" + expected

    check("Cube")
    cmds.flushUndo()
    combo.showPopup()
    combo.search_edit.setText("c")
    assert combo.results_view.currentIndex().data() == "CrossLine"
    _press(combo.search_edit, qt.Qt.Key.Key_Down)
    assert combo.results_view.currentIndex().data() == "Circle"
    check("Cube")
    _press(combo.search_edit, qt.Qt.Key.Key_Escape)
    check("Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 絞り込んだ先頭行が、元の先頭にある削除操作に化けないことを確認する
    combo.showPopup()
    combo.search_edit.setText("IrC")
    index = combo.results_view.currentIndex()
    assert index.row() == 0 and combo.currentText() == "Cube"
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    if click:
        combo.results_view.clicked.emit(index)
    else:
        _press(combo.search_edit, qt.Qt.Key.Key_Return)
    check("Circle")
    cmds.undo()
    check("Cube")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    check("Circle")


def test_shape_combo_search_respects_per_shape_lock(
    window: CtrlShpEditorWindow,
) -> None:
    """変更不要な本体のロックは許容し、置換が必要な候補は検索しても確定しない。"""
    _select_cubes(window)
    window.editor.set_shape("hand", shape_type="Circle")
    cmds.lockNode("arm", lock=True)
    window.refresh()
    _events()
    combo = window.shape_combo
    assert combo.isEnabled() and combo.placeholderText() == "Mixed"
    assert [
        combo.itemText(i)
        for i in range(combo.count())
        if combo.is_selectable(i)
    ] == ["Cube"]
    assert [
        name
        for name, button in window.shape_icons.buttons.items()
        if button.isEnabled()
    ] == ["Cube"]

    cmds.flushUndo()
    combo.showPopup()
    combo.search_edit.setText("Circle")
    assert not combo.results_view.currentIndex().isValid()
    _press(combo.search_edit, qt.Qt.Key.Key_Return)
    assert combo.placeholderText() == "Mixed"
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    combo.search_edit.setText("Cube")
    _press(combo.search_edit, qt.Qt.Key.Key_Return)
    assert combo.currentText() == "Cube"
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Cube"


def test_shape_combo_cannot_delete_a_lone_focus(
    window: CtrlShpEditorWindow,
) -> None:
    """本体なしの表示を維持し、残っている枠の削除を禁止して作成だけ許可する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    box = cmds.createNode("bdCtrlShp_FocusBoundingBox", parent="arm")
    window.editor.add_controllers("arm")
    cmds.select("arm", replace=True)
    window.refresh()
    combo = window.shape_combo
    assert combo.currentText() == "None"
    assert not combo.is_selectable(0)
    assert all(combo.is_selectable(i) for i in range(1, combo.count()))
    cmds.flushUndo()
    combo.showPopup()
    combo.search_edit.setText("None")
    _press(combo.search_edit, qt.Qt.Key.Key_Return)
    assert cmds.objExists(box)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _press(combo.search_edit, qt.Qt.Key.Key_Escape)
    _activate_shape(window, "Circle")
    assert combo.currentText() == "Circle" and cmds.objExists(box)


def test_shape_combo_edits_only_filtered_partial_group(
    window: CtrlShpEditorWindow,
) -> None:
    """検索中に枝から外した子と検索対象外の子を保ち、選択分だけを復元する。"""
    _register_search_arms(window)
    window.editor.set_shape("L_shoulder", "R_hand", shape_type="Cube")
    shoulder = "L_shoulderBDMainShape"
    right = "R_handBDMainShape"
    _set_scalar(shoulder + ".geoScaleX", 2.5)
    before = cmds.ls(shoulder, right, uuid=True)
    tree = window.controller_tree
    window.search_edit.setText("L_")
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    window.show_controllers_check.setChecked(False)
    _assert_synced(window, "L_shoulder", "L_hand")

    # Mixedは候補に含めず、Cubeを選ぶと本体がない左手だけに追加する
    combo = window.shape_combo
    assert combo.currentIndex() == -1 and combo.placeholderText() == "Mixed"
    assert combo.count() == 33 and combo.findText("Mixed") == -1
    _activate_shape(window, "Cube")
    assert combo.currentText() == "Cube"
    assert cmds.ls(shoulder, right, uuid=True) == before
    assert set(cmds.ls(type="bdCtrlShp_Cube")) == {
        shoulder,
        right,
        "L_handBDMainShape",
    }

    # Noneの明示選択で両方を削除し、再作成すると肩の設定も戻る
    _activate_shape(window, "None")
    assert combo.currentText() == "None"
    assert cmds.ls(type="bdCtrlShp_Cube") == [right]
    _assert_synced(window, "L_shoulder", "L_hand")
    _activate_shape(window, "Cube")
    assert cmds.getAttr(shoulder + ".geoScaleX") == 2.5
    assert cmds.ls(right, uuid=True) == before[1:]
    assert ctrl_shp.main_shape("L_elbow") is None
    _assert_synced(window, "L_shoulder", "L_hand")


def test_deform_check_preserves_filtered_partial_group(
    window: CtrlShpEditorWindow,
) -> None:
    """検索から外れた右側とCtrlで外した左肘には置換を適用しない。"""
    arm = _register_search_arms(window)
    window.editor.set_shape(arm, shape_type="Cube")
    tree = window.controller_tree
    window.search_edit.setText("L_")
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    root.setExpanded(False)
    window.tabs.setCurrentIndex(3)
    _events()
    cmds.flushUndo()
    window.deformable_check.click()
    _events()
    assert set(cmds.ls(type="bdCtrlShp_DeformableCube")) == {
        "L_shoulderBDMainShape",
        "L_handBDMainShape",
    }
    assert len(cmds.ls(type="bdCtrlShp_Cube")) == 4

    # 置換とその取り消しでグループを展開せず、絞り込みと選択順を保つ
    for undo in (False, True):
        if undo:
            cmds.undo()
            _events()
            assert not cmds.ls(type="bdCtrlShp_DeformableCube")
            assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        assert window.search_edit.text() == "L_"
        assert not tree.topLevelItem(0).isExpanded()
        _assert_synced(window, "L_shoulder", "L_hand")


def test_editor_attribute_edits_follow_explicit_selection_or_whole_group(
    window: CtrlShpEditorWindow,
) -> None:
    """検索中の部分選択を渡す場合とグループ全体を指定する場合を区別する。"""
    arm = _register_search_arms(window)
    editor = window.editor
    editor.set_shape(arm, shape_type="Cube")
    _events()
    tree = window.controller_tree
    window.search_edit.setText("L_")
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    window.show_controllers_check.setChecked(False)
    selected = window.selected_controllers()
    assert selected == ("L_shoulder", "L_hand")
    cmds.flushUndo()

    # 選択を外した左肘と検索で隠れた右側を維持する
    result = editor.set_values(*selected, values={"size": 2})
    assert tuple(item.controller_name for item in result.changed) == selected
    values = editor.get_values(arm, names="size")
    assert len(values) == 6
    for name, attrs in values.items():
        assert attrs["size"] == (2.0 if name in selected else 1.0)

    # Group指定ではフィルターに関係なく6個とも一度ずつ編集する
    result = editor.add_values(arm, values={"size": 1})
    assert len(result.changed) == 6
    _events()
    _assert_synced(window, *selected)
    cmds.undo()
    _events()
    assert editor.get_values(arm, names="size") == values
    _assert_synced(window, *selected)
    assert window.search_edit.text() == "L_"
    assert not window.show_controllers_check.isChecked()


@pytest.mark.parametrize("show", (True, False))
def test_shape_combo_undo_preserves_partial_group_and_view(
    window: CtrlShpEditorWindow, show: bool
) -> None:
    """形状編集のUndo／Redoで絞り込み前のMaya選択と現在の部分選択を保つ。"""
    extra = window.editor.create_group("L_extra")
    for i in range(40):
        window.editor.create_group(f"Group{i}", parent=extra)
    arm = _register_search_arms(window)
    window.editor.set_shape("L_shoulder", shape_type="Cube")
    tree = window.controller_tree
    other = tree.topLevelItem(0)
    root = tree.topLevelItem(1)
    other.setExpanded(False)

    # 先に左手を選び、ツリーとは異なる順序で肩と手を編集対象にする
    _click_row(tree, root.child(4))
    _click_row(tree, root, modifiers=_CTRL)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    maya_names = ("L_hand", "L_shoulder", "R_shoulder", "R_elbow", "R_hand")
    _assert_synced(window, *maya_names)
    window.search_edit.setText("L_")
    window.show_controllers_check.setChecked(show)
    root.setExpanded(False)
    _events()
    bar = tree.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    scroll = bar.value()
    assert scroll > 0
    cmds.flushUndo()

    def check_state(label: str) -> None:
        """通知だけで形状が更新され、検索や選択の起点が保たれることを確認する。"""
        _events()
        combo = window.shape_combo
        assert (combo.currentText() or combo.placeholderText()) == label
        assert window.search_edit.text() == "L_"
        assert root.isSelected() and not root.isExpanded()
        assert other.isExpanded() and bar.value() == scroll
        assert root.child(4).isHidden() == (not show)
        assert tree.selection() == (("L_hand", arm) if show else (arm,))
        assert window.selected_controllers() == ("L_hand", "L_shoulder")
        assert tuple(cmds.ls(selection=True)) == maya_names

    # 作成と削除だけが履歴に入り、各段階の表示同期で編集を再実行しない
    check_state("Mixed")
    _activate_shape(window, "Cube")
    check_state("Cube")
    _activate_shape(window, "None")
    check_state("None")
    cmds.undo()
    check_state("Cube")
    cmds.undo()
    check_state("Mixed")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    check_state("Cube")
    cmds.redo()
    check_state("None")
    assert not cmds.ls(type="bdCtrlShp_Cube")


def test_shape_combo_tracks_external_edits_without_reselecting(
    window: CtrlShpEditorWindow,
) -> None:
    """選択が変わらない外部の作成・削除・付け替えに形状表示だけを追従させる。"""
    group = window.editor.create_group("Arm")
    window.editor.add_controllers("arm", "hand", parent=group)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    root.setExpanded(False)
    _click_row(tree, root)
    combo = window.shape_combo

    def check(label: str) -> None:
        """グループの選択と開閉を保ち、現在の本体だけを表示する。"""
        _events()
        assert (combo.currentText() or combo.placeholderText()) == label
        assert tree.selection() == (group,) and not root.isExpanded()
        _assert_synced(window, "arm", "hand")

    # Mayaの選択通知が発生しなくても、既存の親に対する変更を拾う
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    check("None")
    cmds.flushUndo()
    body = cmds.createNode(
        "bdCtrlShp_Cube", name="body", parent="arm", skipSelect=True
    )
    check("Mixed")
    other = cmds.createNode(
        "bdCtrlShp_Cube", name="other", parent="hand", skipSelect=True
    )
    check("Cube")

    # ノードの増減や選択を伴わない親変更でも、元の親と新しい親を照会する
    selection = om.MSelectionList()
    selection.add(other)
    selection.add("Rig:arm")
    modifier = om.MDagModifier()
    modifier.reparentNode(
        selection.getDependNode(0), selection.getDependNode(1)
    )
    modifier.doIt()
    check("Mixed")
    modifier.undoIt()
    check("Cube")
    cmds.delete(body, other)
    check("None")
    cmds.undo()
    check("Cube")
    cmds.undo()
    check("Mixed")
    cmds.undo()
    check("None")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_combo_tracks_external_protection(
    window: CtrlShpEditorWindow,
) -> None:
    """本体の種類が同じでも、補助シェイプや重複による操作制限を更新する。"""
    window.editor.add_controllers("arm")
    window.editor.set_shape("arm", shape_type="Cube")
    cmds.select("arm", replace=True)
    window.refresh()
    combo = window.shape_combo
    assert combo.currentText() == "Cube" and combo.isEnabled()

    # フォーカスだけの追加属性は本体と一緒に削除する場合にのみ保護する
    for focus_type in (
        "bdCtrlShp_FocusBoundingBox",
        "bdCtrlShp_DeformableFocusBoundingBox",
    ):
        focus = cmds.createNode(focus_type, parent="arm", skipSelect=True)
        _events()
        assert combo.currentText() == "Cube" and combo.isEnabled()
        cmds.addAttr(focus, longName="keepFocus", attributeType="bool")
        _events()
        assert combo.currentText() == "Cube" and combo.isEnabled()
        enabled = qt.Qt.ItemFlag.ItemIsEnabled
        assert not combo.model().index(0, 0).flags() & enabled
        assert all(combo.is_selectable(i) for i in range(1, combo.count()))
        assert "keepFocus" in combo.toolTip()
        cmds.renameAttr(f"{focus}.keepFocus", "protect")
        _events()
        assert "protect" in combo.toolTip()
        cmds.deleteAttr(f"{focus}.protect")
        _events()
        assert combo.isEnabled() and "protect" not in combo.toolTip()
        cmds.delete(focus)
        _events()
        assert combo.isEnabled()

    # 2つ目の本体を追加し、元の本体だけを削除すると残った形状を編集できる
    other = cmds.createNode("bdCtrlShp_Sphere", parent="arm", skipSelect=True)
    _events()
    assert not combo.isEnabled() and combo.placeholderText() == "本体が複数"
    cmds.delete("armBDMainShape")
    _events()
    assert combo.isEnabled() and combo.currentText() == "Sphere"
    assert "本体が複数" not in combo.toolTip()
    cmds.delete(other)
    _events()
    assert combo.isEnabled() and combo.currentText() == "None"


def test_shape_combo_coalesces_notifications_and_stops_on_close(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """本体の連続変更だけをまとめ、終了時は保留中の再照会も解除する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", "hand", replace=True)
    _events()
    seen: list[tuple[str, ...]] = []
    sync = window.shape_combo.sync

    def record(
        query: ControllerQuery,
        names: tuple[str, ...],
        states: tuple[ctrl_shp.ShapeSummary, ...],
    ) -> None:
        """通知ごとにシーンを再照会していないことを確認する。"""
        seen.append(names)
        sync(query, names, states)

    monkeypatch.setattr(window.shape_combo, "sync", record)
    cmds.createNode("locator", parent="arm", skipSelect=True)
    cmds.createNode("bdCtrlShp_Gallery", parent="hand", skipSelect=True)
    _events()
    assert not seen
    for parent in ("arm", "hand"):
        cmds.createNode("bdCtrlShp_Cube", parent=parent, skipSelect=True)
    assert not seen
    _events()
    assert seen == [("arm", "hand")]
    assert window.shape_combo.currentText() == "Cube"

    cmds.delete(*cmds.ls(type="bdCtrlShp_Cube"))
    window.dock_closed.emit()
    _events()
    cmds.createNode("bdCtrlShp_Cube", parent="arm", skipSelect=True)
    _events()
    assert window.is_disposed and seen == [("arm", "hand")]


def test_shape_combo_uses_pending_maya_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """形状確定と同じイベントループ内で直前に選んだコントローラーを編集する。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", replace=True)
    window.refresh()
    assert window.selected_controllers() == ("arm",)
    cmds.select("hand", replace=True)
    _activate_shape(window, "Cube")
    _assert_synced(window, "hand")
    assert ctrl_shp.main_shape("arm") is None
    assert cmds.objExists("handBDMainShape")
    assert window.shape_combo.currentText() == "Cube"


def test_selection_refresh_after_undo_before_shape_commit(
    window: CtrlShpEditorWindow,
) -> None:
    """削除のUndo直後に選択して確定した形状を、復帰した登録だけに適用する。"""
    _select_cubes(window)
    cmds.select("arm", replace=True)
    cmds.delete("hand")
    _events()
    _assert_synced(window, "arm")
    tree = window.controller_tree
    assert tree.topLevelItem(1).isDisabled()

    # 復帰と選択の通知が未処理の間に、形状欄でNoneを確定する
    cmds.undo()
    cmds.select("hand", replace=True)
    _activate_shape(window, "None")
    _assert_synced(window, "hand")
    assert not tree.topLevelItem(1).isDisabled()
    assert _tree_label(tree.topLevelItem(1)) == "None"
    assert ctrl_shp.main_shape("hand") is None
    assert cmds.objExists("armBDMainShape")


@pytest.mark.parametrize(
    "shape",
    (
        "Sphere",
        "Circle",
        "DeformableCircle",
        "DeformableCube",
        "DeformableColorSphere",
    ),
)
def test_shape_combo_preserves_existing_shape(
    window: CtrlShpEditorWindow, shape: str
) -> None:
    """形状の再指定では既存の版と配線を残し、本体のない親にだけ作成する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode("bdCtrlShp_" + shape, name="original", parent="arm")
    label = shape.removeprefix("Deformable")
    if shape.startswith("Deformable"):
        cmds.connectAttr("arm.scale", "original.deformScale")
    original = cmds.ls("original", uuid=True)
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", replace=True)
    window.refresh()
    combo = window.shape_combo
    assert combo.isEnabled() and combo.currentText() == label

    # 検索中は対象の1件だけを表示し、解除すると全体の混在表示に戻す
    cmds.select("arm", "hand", replace=True)
    _events()
    assert combo.isEnabled() and combo.placeholderText() == "Mixed"
    window.search_edit.setText("hand")
    assert combo.isEnabled() and combo.currentText() == "None"
    window.search_edit.clear()
    assert combo.isEnabled() and combo.placeholderText() == "Mixed"
    cmds.flushUndo()
    _activate_shape(window, label)
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_" + label
    if shape.startswith("Deformable"):
        assert cmds.isConnected("arm.scale", "original.deformScale")
    cmds.undo()
    assert not cmds.objExists("handBDMainShape")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.ls("original", uuid=True) == original
    assert cmds.nodeType("original") == "bdCtrlShp_" + shape


@pytest.mark.parametrize("create", (True, False))
def test_shape_combo_restores_display_when_parent_locked(
    window: CtrlShpEditorWindow, create: bool
) -> None:
    """選択後にロックされた親があれば全件を残し、コンボを実際の形状に戻す。"""
    window.editor.add_controllers("arm", "hand")
    if not create:
        window.editor.set_shape("arm", "hand", shape_type="Cube")
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    combo = window.shape_combo
    previous = "None" if create else "Cube"
    assert combo.currentText() == previous
    before = cmds.ls(long=True)
    cmds.lockNode("hand", lock=True)
    cmds.flushUndo()
    _activate_shape(window, "Cube" if create else "None")
    assert combo.currentText() == previous
    assert cmds.ls(long=True) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _assert_synced(window, "arm", "hand")


def test_shape_combo_shows_protected_cube_and_partial_delete(
    window: CtrlShpEditorWindow,
) -> None:
    """除外理由と混在状態を表示し、置換・削除とUndoで選択順を維持する。"""
    _select_cubes(window)
    combo = window.shape_combo
    cmds.addAttr("armBDMainShape", longName="keepMe", attributeType="bool")
    _events()
    assert combo.isEnabled() and "keepMe" in combo.toolTip()
    assert combo.toolTip().count("作成・置換") == 1
    assert combo.toolTip().count("削除") == 1

    # 保護したCubeを残してCircleに置換した後は、全件が同じ形状とは表示しない
    _activate_shape(window, "Circle")
    assert combo.placeholderText() == "Mixed"
    assert cmds.objExists("armBDMainShape.keepMe")
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_Circle"
    assert not combo.is_selectable(combo.findText("Circle"))
    assert combo.is_selectable(combo.findText("Sphere"))
    cmds.undo()
    _events()
    assert combo.currentText() == "Cube" and combo.isEnabled()

    cmds.flushUndo()
    _activate_shape(window, "None")
    assert combo.placeholderText() == "Mixed"
    assert "keepMe" in combo.toolTip()
    assert not combo.model().index(0, 0).flags() & qt.Qt.ItemFlag.ItemIsEnabled
    assert cmds.objExists("armBDMainShape.keepMe")
    assert not cmds.objExists("handBDMainShape")
    _assert_synced(window, "arm", "hand")

    cmds.undo()
    _events()
    assert combo.currentText() == "Cube" and combo.isEnabled()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _assert_synced(window, "arm", "hand")

    # 全てが保護された場合も、操作できない理由を表示する
    cmds.addAttr("handBDMainShape", longName="extra", attributeType="bool")
    _events()
    assert not combo.isEnabled() and "keepMe" in combo.toolTip()
    cmds.renameAttr("armBDMainShape.keepMe", "newName")
    _events()
    assert "newName" in combo.toolTip()
    cmds.deleteAttr("handBDMainShape.extra")
    _events()
    assert combo.isEnabled() and "newName" in combo.toolTip()


@pytest.mark.parametrize("shape", ("Sphere", "DeformableSphere"))
@pytest.mark.parametrize("locked", (False, True))
def test_shape_combo_rechecks_replaced_body_before_delete(
    window: CtrlShpEditorWindow,
    shape: str,
    locked: bool,
) -> None:
    """表示後に同名のSphereへ差し替えた場合も、削除前に新しい本体のロックを調べる。"""
    _select_cubes(window)
    combo = window.shape_combo
    assert combo.currentText() == "Cube" and combo.isEnabled()
    cmds.delete("handBDMainShape")
    cmds.createNode(
        "bdCtrlShp_" + shape,
        name="handBDMainShape",
        parent="hand",
        skipSelect=True,
    )
    if locked:
        cmds.lockNode("handBDMainShape", lock=True)

    # 変更通知を処理する前に、表示時には可能だった削除を確定する
    before = cmds.ls("armBDMainShape", "handBDMainShape", uuid=True)
    cmds.flushUndo()
    _activate_shape(window, "None")
    if locked:
        # 新しい本体をそのまま残し、もう片方をSphereにする変更だけを許可する
        assert combo.isEnabled() and combo.placeholderText() == "Mixed"
        assert [
            combo.itemText(i)
            for i in range(combo.count())
            if combo.is_selectable(i)
        ] == ["Sphere"]
        assert "ロック" in combo.toolTip()
    else:
        assert combo.currentText() == "None"
        assert not cmds.objExists("armBDMainShape")
        assert not cmds.objExists("handBDMainShape")
        cmds.undo()
        _events()
        assert combo.isEnabled() and combo.placeholderText() == "Mixed"
    assert cmds.ls("armBDMainShape", "handBDMainShape", uuid=True) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_combo_rechecks_nonrepresentative_cube(
    window: CtrlShpEditorWindow,
) -> None:
    """代表を保ったまま、同名再作成した先頭の本体の削除可否と理由を追う。"""
    _select_cubes(window)
    names = ("arm", "hand")
    combo = window.shape_combo
    body = "armBDMainShape"

    def check(blocked_by: str | None = None) -> None:
        """選択中の表示と候補を、親から取り直した事前確認と照合する。"""
        _events()
        _assert_synced(window, *names)
        expected = ctrl_shp.preview_shape(*names, shape_type=None)
        assert expected.can_apply == (blocked_by is None)
        assert combo.currentText() == "Cube"
        assert combo.isEnabled() == expected.would_change
        flags = combo.model().index(0, 0).flags()
        assert bool(flags & qt.Qt.ItemFlag.ItemIsEnabled) == expected.can_apply
        if blocked_by is not None:
            (error,) = expected.errors
            assert error.controller_name == "arm"
            assert error.reason and blocked_by in error.reason
            assert error.reason in combo.toolTip()

    # 形状名が変わらなくても、新しい本体のロックを参照する
    cmds.delete(body)
    cmds.createNode("bdCtrlShp_Cube", name=body, parent="arm", skipSelect=True)
    cmds.lockNode(body, lock=True)
    check("ロック")
    cmds.lockNode(body, lock=False)
    window.refresh()
    check()

    # 表示後に追加された接続も名前を追って切断し、Undoで元の配線ごと戻す
    cmds.rename(body, "renamedCube")
    body = "renamedCube"
    before = cmds.ls(body, "handBDMainShape", uuid=True)
    cmds.connectAttr("arm.visibility", body + ".visibility")
    cmds.flushUndo()
    _activate_shape(window, "None")
    assert combo.currentText() == "None" and not cmds.objExists(body)
    cmds.undo()
    check()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.ls(body, "handBDMainShape", uuid=True) == before
    assert cmds.isConnected("arm.visibility", body + ".visibility")
    cmds.redo()
    _events()
    _activate_shape(window, "Cube")
    check()
    assert not cmds.connectionInfo(body + ".visibility", isDestination=True)


def test_shape_combo_restricts_only_unavailable_change(
    window: CtrlShpEditorWindow,
) -> None:
    """追加属性付きフォーカスとその本体を残し、別の親への作成だけを許可する。"""
    window.editor.add_controllers("arm", "hand")
    window.editor.set_shape("arm", shape_type="Cube")
    focus = cmds.createNode("bdCtrlShp_FocusBoundingBox", parent="arm")
    cmds.addAttr(focus, longName="keepFocus", attributeType="bool")
    original = cmds.ls("armBDMainShape", focus, uuid=True)
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    combo = window.shape_combo
    assert combo.isEnabled() and combo.placeholderText() == "Mixed"
    enabled = qt.Qt.ItemFlag.ItemIsEnabled
    assert not combo.model().index(0, 0).flags() & enabled
    assert combo.is_selectable(combo.findText("Cube"))
    assert "keepFocus" in combo.toolTip()

    _activate_shape(window, "Cube")
    assert combo.currentText() == "Cube" and combo.isEnabled()
    assert "keepFocus" in combo.toolTip()
    assert cmds.ls("armBDMainShape", focus, uuid=True) == original
    assert cmds.objExists("handBDMainShape")

    # 補助シェイプだけに追加属性があっても、同じ親の本体を一緒に保護する
    cmds.flushUndo()
    _activate_shape(window, "None")
    assert combo.placeholderText() == "Mixed"
    assert cmds.ls("armBDMainShape", focus, uuid=True) == original
    assert not cmds.objExists("handBDMainShape")
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.objExists("handBDMainShape")

    # 保護対象から離れた後には、除外理由の表示も消える
    cmds.select("hand", replace=True)
    window.refresh()
    assert combo.isEnabled() and combo.model().index(0, 0).flags() & enabled
    assert "keepFocus" not in combo.toolTip()


def test_shape_combo_restores_each_version_and_focus(
    window: CtrlShpEditorWindow,
) -> None:
    """通常版と変形版の混在を保ち、両シェイプの削除と復元を各1回で取り消す。"""
    _select_cubes(window)
    editor = window.editor
    names = ("arm", "hand")
    editor.set_deformable("arm", deformable=True)
    editor.set_focus(*names, enabled=True)
    editor.set_deformable("hand", role="focus", deformable=True)
    editor.deform_inputs().connect(
        "arm", destination="deformScale", source="Rig:arm.scale"
    )
    editor.deform_inputs(role="focus").connect(
        "hand", destination="deformScale", source="Rig:arm.scale"
    )
    _events()
    before = editor.capture_settings(*names)
    cmds.flushUndo()

    def check(present: bool) -> None:
        """選択と表示が、Undo／Redo後も実際の形状と一致することを調べる。"""
        _events()
        _assert_synced(window, *names)
        label = "Cube" if present else "None"
        assert window.shape_combo.currentText() == label
        assert window.tabs.isTabVisible(4) == present
        tree = window.controller_tree
        labels = [_tree_label(tree.topLevelItem(i)) for i in range(2)]
        if present:
            assert labels == ["DeformableCube", "Cube"]
            assert editor.capture_settings(*names) == before
            assert all(s.focus_is_first for s in editor.shape_states(*names))
        else:
            assert labels == ["None", "None"]
            assert all(not cmds.listRelatives(n, shapes=True) for n in names)

    _activate_shape(window, "None")
    check(False)
    _activate_shape(window, "Cube")
    check(True)
    cmds.undo()
    check(False)
    cmds.undo()
    check(True)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    check(False)
    cmds.redo()
    check(True)


def _select_cubes(window: CtrlShpEditorWindow) -> None:
    """transformとjointに通常版Cubeを作り、後者を代表にする。"""
    window.editor.add_controllers("arm", "hand")
    window.editor.set_shape("arm", "hand", shape_type="Cube")
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    _events()
    _assert_synced(window, "arm", "hand")


def _offset_editor(window: CtrlShpEditorWindow) -> FloatValueStepSpinBox:
    """第1軸の正側にある距離とStepの入力欄を返す。"""
    editor = window.shape_attributes.rows["offset1P"].editor
    assert isinstance(editor, FloatValueStepSpinBox)
    return editor


def _watched_names(rows: dict[str, MayaAttributeRow]) -> set[str]:
    """再利用のために行だけ残した属性を除き、監視中の属性名を返す。"""
    return {name for name, row in rows.items() if not row.binding.is_disposed}


def test_shape_attributes_follow_only_the_last_controller(
    window: CtrlShpEditorWindow,
) -> None:
    """末尾に対応する本体が一つある場合だけ、補助シェイプに関係なく表示する。"""
    panel = window.shape_attributes
    assert not panel.isVisible()
    window.editor.add_controllers("arm", "hand")
    window.editor.set_shape("arm", shape_type="Cube")
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    assert window.shape_combo.placeholderText() == "Mixed"
    assert window.shape_icons.isVisible()
    assert not any(group.isVisible() for group in panel.groups.values())

    # 形状の削除が制限される状態でも本体の属性は編集できる
    focus = cmds.createNode(
        "bdCtrlShp_FocusBoundingBox", parent="arm", skipSelect=True
    )
    cmds.select("hand", "arm", replace=True)
    _events()
    assert window.shape_combo.placeholderText() == "Mixed"
    assert panel.groups["Axis"].isVisible()
    _offset_editor(window).spin_box.setValue(2.5)
    assert cmds.getAttr("armBDMainShape.offset1P") == 2.5
    assert cmds.objExists(focus) and ctrl_shp.main_shape("hand") is None

    # 重複中は操作せず、変形版だけになれば新しい本体の値を表示する
    cmds.createNode("bdCtrlShp_DeformableCube", parent="arm", skipSelect=True)
    _events()
    assert window.shape_icons.isVisible()
    assert not any(group.isVisible() for group in panel.groups.values())
    cmds.delete("armBDMainShape")
    _events()
    assert panel.groups["Axis"].isVisible()
    assert _offset_editor(window).spin_box.value() == 0.5


def test_shape_attributes_layout_and_axis_edits(
    window: CtrlShpEditorWindow,
) -> None:
    """グループと行を登録順に表示し、ホイール設定と軸の一括入力を反映する。"""
    window.wheel_menu.common_action.setChecked(True)
    _select_cubes(window)
    panel = window.shape_attributes
    groups = tuple(
        group
        for group in ctrl_shp.attribute_groups("Cube")
        if group.category == "shape"
    )
    assert tuple(panel.groups) == tuple(group.name for group in groups)
    assert tuple(
        box.toggle_action.text() for box in panel.groups.values()
    ) == (
        "Axis",
        "Offset",
        "Scale",
        "Fin",
        "Part",
        "Wide",
        "Guide Line",
        "Offset Line",
        "Transform",
    )
    # OFFの3区画では先頭行だけを作り、partTypeの監視も開始しない
    assert len(panel.rows) == 46
    assert tuple(panel.rows) == tuple(
        attr.name
        for group in groups
        for attr in group.attributes
        if group.name not in ("Fin", "Part", "Wide")
        or attr.name in ("fin", "part", "wide")
    )
    assert all(row.isVisible() for row in panel.rows.values())
    assert _watched_names(panel.rows) == set(panel.rows)

    # ONにした区画の詳細を定義順に挿入し、両端用の行はAtEndsまで作らない
    window.editor.set_values(
        "hand", values={"fin": True, "part": True, "wide": True}
    )
    _events()
    assert len(panel.rows) == 57
    assert tuple(panel.rows) == tuple(
        attr.name
        for group in groups
        for attr in group.attributes
        if attr.name not in ("partMainSize", "partSubSize")
    )
    _set_scalar("handBDMainShape.partType", 1)
    _events()
    assert len(panel.rows) == 59
    assert tuple(panel.rows) == tuple(
        attr.name for group in groups for attr in group.attributes
    )
    for group in groups:
        layout = panel.groups[group.name].content_widget.layout()
        assert isinstance(layout, qt.QVBoxLayout)
        for index, attr in enumerate(group.attributes):
            row = panel.rows[attr.name]
            assert layout.indexOf(row) == index
            assert row.isVisible()
            assert row.editor.height() == maya_standard_control_height(row)

    # 全行を作成済みでも、OFFに戻せば表示行だけが監視を続ける
    window.editor.set_values(
        "hand", values={"fin": False, "part": False, "wide": False}
    )
    _events()
    visible = {name for name, row in panel.rows.items() if row.isVisible()}
    assert len(visible) == 46 and "partType" not in visible
    assert _watched_names(panel.rows) == visible

    axis = panel.rows["axis1"].editor
    other = panel.rows["axis2"].editor
    swap = panel.rows["axisSwap"].editor
    assert isinstance(axis, EnumComboBox) and axis.currentIndex() == 0
    assert isinstance(other, EnumComboBox) and other.currentIndex() == 2
    assert isinstance(swap, BoolCheckBox) and not swap.isChecked()
    offset = _offset_editor(window)
    fields = (axis, other, offset.spin_box, offset.step_spin_box)
    assert not any(field.wheel_requires_focus() for field in fields)
    window.wheel_menu.common_action.setChecked(False)
    assert all(field.wheel_requires_focus() for field in fields)

    # 軸と入れ替えを独立に確定し、Undoで最後の操作だけを戻す
    axis.setCurrentIndex(4)
    swap.click()
    _events()
    for name in ("arm", "hand"):
        assert cmds.getAttr(name + "BDMainShape.axis1") == 4
        assert cmds.getAttr(name + "BDMainShape.axisSwap")
    cmds.undo()
    _events()
    assert not swap.isChecked() and axis.currentIndex() == 4
    assert not cmds.getAttr("armBDMainShape.axisSwap")
    _assert_synced(window, "arm", "hand")


def test_shape_attributes_switch_layout_on_circle_undo_redo(
    window: CtrlShpEditorWindow,
) -> None:
    """本体を往復しても、共通行を再利用し、各形状の順に有効な行だけを並べる。"""
    _select_cubes(window)
    panel = window.shape_attributes
    window.editor.set_values(
        "hand", values={"fin": True, "part": True, "partType": 1, "wide": True}
    )
    _events()
    offset = panel.rows["offset1P"]
    scale = panel.rows["scale1P3"]
    cube_bindings = [
        panel.rows[n].binding for n in ("axisSwap", "offset2P", "scale1P2")
    ]
    _click_attribute(window, "offset2P")

    def check(shape: str) -> None:
        """全区画を展開した状態で、行の登録順と実際の配置・監視を照合する。"""
        _events()
        groups = tuple(
            group
            for group in ctrl_shp.attribute_groups(shape)
            if group.category == "shape"
        )
        assert panel.rows["offset1P"] is offset
        assert panel.rows["scale1P3"] is scale
        assert tuple(panel.groups) == tuple(group.name for group in groups)
        assert tuple(panel.rows) == tuple(
            attr.name for group in groups for attr in group.attributes
        )
        assert _watched_names(panel.rows) == set(panel.rows)
        for group in groups:
            layout = panel.groups[group.name].content_widget.layout()
            assert isinstance(layout, qt.QVBoxLayout)
            for index, attr in enumerate(group.attributes):
                row = panel.rows[attr.name]
                assert row.isVisible() and layout.indexOf(row) == index

    cmds.flushUndo()
    _activate_shape(window, "Circle")
    check("Circle")
    assert panel.selection.selected_names() == ()
    assert all(binding.is_disposed for binding in cube_bindings)
    circle_binding = panel.rows["offset2"].binding
    cmds.undo()
    check("Cube")
    assert circle_binding.is_disposed
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    check("Circle")

    # 復元した代表でもPartの方式変更に従い、両端の行だけを非表示にする
    _set_scalar("handBDMainShape.partType", 0)
    _events()
    for name in ("partMainSize", "partSubSize"):
        row = panel.rows[name]
        assert row.isHidden() and row.binding.is_disposed
    assert panel.rows["partSize"].isVisible()


@pytest.mark.parametrize("via_none", (False, True))
def test_focused_shape_replacement_keeps_scroll_position(
    window: CtrlShpEditorWindow, via_none: bool
) -> None:
    """値欄から形状を切り替えても旧シェイプの末尾へフォーカスを送らない。"""
    _select_cubes(window)
    window.resize(640, 480)
    window.activateWindow()
    combo = window.shape_combo
    panel = window.shape_attributes
    first = _offset_editor(window).spin_box
    first.setFocus()
    _events()
    bar = panel.verticalScrollBar()
    bar.setValue(24)
    assert first.hasFocus() and bar.value() == 24

    # 検索欄を閉じると、置換の直前に元の数値欄へフォーカスが戻る
    for shape in (("None", "Circle") if via_none else ("Circle",)):
        position = bar.value()
        combo.showPopup()
        combo.search_edit.setText(shape)
        _press(combo.search_edit, qt.Qt.Key.Key_Return)
        assert combo.currentText() == shape
        # Noneで一覧だけになり、元の位置が範囲外になる場合は末尾に収める
        assert bar.value() == min(position, bar.maximum())

    # 切り替え後も利用者が押したTabでは次の入力欄へ進む
    window.activateWindow()
    first.setFocus()
    _events()
    assert first.hasFocus()
    _press(first, qt.Qt.Key.Key_Tab)
    second = panel.rows["offset1N"].editor
    assert isinstance(second, FloatValueStepSpinBox)
    assert second.spin_box.hasFocus()


def test_tab_follows_group_order_after_expanding_offset(
    window: CtrlShpEditorWindow,
) -> None:
    """遅れて生成するOffsetの前後でも、Tabで各区画の値欄だけを往復する。"""
    panel = window.shape_attributes
    panel.groups["Offset"].set_expanded(False)
    _select_cubes(window)
    window.activateWindow()
    swap = panel.rows["axisSwap"].editor
    scale = panel.rows["scale1P2"].editor
    assert isinstance(scale, FloatValueStepSpinBox)
    swap.setFocus()
    _events()
    _press(swap, qt.Qt.Key.Key_Tab)
    assert scale.spin_box.hasFocus()

    # 後から現れた値欄と、直前のBool欄を逆順でも辿る
    panel.groups["Offset"].set_expanded(True)
    _events()
    offset = _offset_editor(window)
    swap.setFocus()
    _press(swap, qt.Qt.Key.Key_Tab)
    assert offset.spin_box.hasFocus()
    _press(offset.spin_box, qt.Qt.Key.Key_Backtab, _SHIFT)
    assert swap.hasFocus()

    # Step欄を経由せず連続入力し、移動ごとに両コントローラーへ反映する
    second = panel.rows["offset1N"].editor
    assert isinstance(second, FloatValueStepSpinBox)
    step = offset.singleStep()
    offset.spin_box.setFocus()
    offset.spin_box.lineEdit().setText("2.5")
    _press(offset.spin_box, qt.Qt.Key.Key_Tab)
    assert second.spin_box.hasFocus()
    assert offset.singleStep() == step
    for shape in ("armBDMainShape", "handBDMainShape"):
        assert cmds.getAttr(shape + ".offset1P") == 2.5


def test_shape_attributes_offset_step_and_absolute_edit(
    window: CtrlShpEditorWindow,
) -> None:
    """m表示のまま各本体への差分と絶対値を区別し、各入力を一度で戻す。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"offset1P": 100.0})
    editor.set_values("hand", values={"offset1P": 200.0})
    original = str(cmds.currentUnit(query=True, linear=True))
    try:
        cmds.currentUnit(linear="m")
        _events()
        offset = _offset_editor(window)
        spin = offset.spin_box
        assert spin.value() == 2
        cmds.flushUndo()
        _press(spin, qt.Qt.Key.Key_Return)
        offset.step_spin_box.setValue(0.25)
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        spin.stepBy(1)
        _events()
        values = editor.get_values("arm", "hand", names="offset1P")
        assert values == {
            "arm": {"offset1P": 125.0},
            "hand": {"offset1P": 225.0},
        }
        cmds.undo()
        _events()
        assert spin.value() == 2
        assert cmds.getAttr("armBDMainShape.offset1P") == 1
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        cmds.redo()
        _events()
        assert spin.value() == 2.25

        # 文字を直接入力した場合だけ全対象を同じ値に揃える
        line = spin.findChild(qt.QLineEdit)
        assert isinstance(line, qt.QLineEdit)
        line.setText("3")
        line.setModified(True)
        _press(spin, qt.Qt.Key.Key_Return)
        assert cmds.getAttr("armBDMainShape.offset1P") == 3
        assert cmds.getAttr("handBDMainShape.offset1P") == 3
        cmds.undo()
        _events()
        assert editor.get_values("arm", "hand", names="offset1P") == values
        _assert_synced(window, "arm", "hand")
    finally:
        cmds.currentUnit(linear=original)
        _events()


def test_shape_attributes_exclude_locked_plugs(
    window: CtrlShpEditorWindow,
) -> None:
    """代表の保護状態と実値を示したまま、別の本体の編集可能な属性へ適用する。"""
    _select_cubes(window)
    rows = window.shape_attributes.rows
    axis = rows["axis1"].editor
    assert isinstance(axis, EnumComboBox)
    cmds.setAttr("handBDMainShape.axis1", lock=True)
    cmds.setAttr("handBDMainShape.offset1P", lock=True)
    _events()
    assert rows["axis1"].input_indicator.input_state == "locked"
    assert rows["offset1P"].input_indicator.input_state == "locked"
    spin = _offset_editor(window).spin_box
    assert spin.isEnabled() and spin.value() == 0.5
    warnings: list[str] = []

    def record(message: str, kind: int, _data: object) -> None:
        """対象から除外した理由がMayaへ通知されたことを確認する。"""
        if kind == om.MCommandMessage.kWarning and message.startswith(
            "[bdCtrlShpEditor] "
        ):
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        spin.setValue(4)
        _events()
        assert any("hand.offset1P" in warning for warning in warnings)
        assert cmds.getAttr("armBDMainShape.offset1P") == 4
        assert spin.value() == 0.5
        cmds.setAttr("handBDMainShape.offset1P", lock=False)
        _set_scalar("handBDMainShape.offset1P", 3.0)
        _events()
        assert spin.value() == 3
        assert rows["offset1P"].input_indicator.input_state != "locked"
        for value in (4, 1):
            assert axis.isEnabled()
            axis.setCurrentIndex(value)
            _events()
            assert axis.currentIndex() == 0
            assert cmds.getAttr("armBDMainShape.axis1") == value
        assert cmds.getAttr("handBDMainShape.axis1", lock=True)
        cmds.select("hand", replace=True)
        _events()
        assert not axis.isEnabled()
        cmds.select("arm", "hand", replace=True)
        _events()
        assert axis.isEnabled()
        assert rows["axis1"].input_indicator.input_state == "locked"
    finally:
        om.MMessage.removeCallback(callback)


def test_mixed_shape_scale_ignores_absent_leaf_but_warns_for_lock(
    window: CtrlShpEditorWindow,
) -> None:
    """親属性の異なる同名行を一括編集し、形状の違いとロックを区別する。"""
    _select_cubes(window)
    window.editor.set_shape("arm", shape_type="Circle", deformable=True)
    _events()
    assert window.shape_combo.isEnabled()
    assert window.shape_combo.placeholderText() == "Mixed"
    panel = window.shape_attributes
    assert panel.controller_names == ("arm", "hand")
    _click_attribute(window, "scale1P2")
    _click_attribute(window, "scale1P3", _CTRL)
    field = panel.rows["scale1P2"].editor
    assert isinstance(field, FloatValueStepSpinBox)
    warnings: list[str] = []

    def record(message: str, kind: int, _data: object) -> None:
        """Editorが表示した警告だけを記録する。"""
        if kind == om.MCommandMessage.kWarning and message.startswith(
            "[bdCtrlShpEditor] "
        ):
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        field.spin_box.setValue(1.75)
        _events()
        assert not warnings
        assert cmds.getAttr("armBDMainShape.scale1P3") == 1.75
        assert cmds.getAttr("handBDMainShape.scale1P2") == 1.75
        assert cmds.getAttr("handBDMainShape.scale1P3") == 1.75

        # Circle に存在しない行は黙って除外し、ロックされた共通行だけを知らせる
        cmds.setAttr("armBDMainShape.scale1P3", lock=True)
        field.spin_box.setValue(2.25)
        _events()
        assert len(warnings) == 1
        assert "arm.scale1P3" in warnings[0]
        assert "arm.scale1P2" not in warnings[0]
        assert cmds.getAttr("armBDMainShape.scale1P3") == 1.75
        assert cmds.getAttr("handBDMainShape.scale1P3") == 2.25
    finally:
        om.MMessage.removeCallback(callback)


def test_mixed_shape_circle_representative_edits(
    window: CtrlShpEditorWindow,
) -> None:
    """変形版Circleを代表にして共通のScaleとCircle固有のOffsetを編集する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    editor = window.editor
    editor.set_shape("hand", shape_type="Circle", deformable=True)
    editor.set_values(
        "arm",
        values={"scale1P3": 0.5, "offset1N": 1, "offset3P": 2, "offset2P": 4},
    )
    editor.set_values(
        "hand",
        values={"scale1P3": 1.5, "offset1N": 2, "offset3P": 1, "offset2": 3},
    )
    _events()
    assert window.shape_combo.placeholderText() == "Mixed"
    assert panel.controller_names == ("arm", "hand")
    scale = panel.rows["scale1P3"].editor
    assert isinstance(scale, FloatValueStepSpinBox)
    assert scale.spin_box.value() == 1.5

    # 同じ末端名を持つCubeの子属性とCircleの独立属性を個別の元値から乗算する
    _type_attribute(scale.spin_box, "*=2")
    _press(scale.spin_box, qt.Qt.Key.Key_Return)
    assert cmds.getAttr("armBDMainShape.scale1P3") == 1
    assert cmds.getAttr("handBDMainShape.scale1P3") == 3

    # 範囲選択した中央の固有行から横ドラッグし、Cubeでは共通行だけに加算する
    names = ("offset1N", "offset2", "offset3P")
    _click_attribute(window, names[0])
    _click_attribute(window, names[-1], _SHIFT)
    assert panel.selection.selected_names() == names
    for name in names:
        field = panel.rows[name].editor
        assert isinstance(field, FloatValueStepSpinBox)
        field.setSingleStep(0.25)
    before = editor.get_values("arm", "hand", names=names)
    label = panel.rows["offset2"].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 20)
    _attribute_mouse(label, kind.MouseButtonRelease, 20)
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"offset1N": 1.5, "offset3P": 2.5},
        "hand": {"offset1N": 2.5, "offset2": 3.5, "offset3P": 1.5},
    }
    assert cmds.getAttr("armBDMainShape.offset2P") == 4
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_attributes_reuse_and_dispose(
    window: CtrlShpEditorWindow,
) -> None:
    """選択の変更時に下書きと旧監視だけを捨て、開閉状態とStepを維持する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    panel.groups["Axis"].set_expanded(False)
    row = panel.rows["offset1P"]
    first = row.binding
    offset = _offset_editor(window)
    offset.setSingleStep(0.25)

    # 代表が同じでも、編集対象が変われば未確定の文字を捨てる
    spin = offset.spin_box
    spin.setFocus()
    _events()
    line = spin.findChild(qt.QLineEdit)
    assert isinstance(line, qt.QLineEdit)
    line.setText("9")
    line.setModified(True)
    cmds.select("hand", replace=True)
    _events()
    window.shape_combo.setFocus()
    _events()
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5

    # 代表を変更してから旧代表を編集しても、表示値には反映されない
    cmds.select("arm", replace=True)
    _events()
    assert panel.rows["offset1P"] is row
    assert first.is_disposed
    _set_scalar("armBDMainShape.offset1P", 2.0)
    _set_scalar("handBDMainShape.offset1P", 4.0)
    _events()
    assert spin.value() == 2
    second = row.binding
    _activate_shape(window, "None")
    assert not panel.groups["Offset"].isVisible() and second.is_disposed
    assert window.shape_icons.isVisible()
    _activate_shape(window, "Cube")
    assert not panel.groups["Axis"].is_expanded()
    assert _offset_editor(window).singleStep() == 0.25
    assert _offset_editor(window).spin_box.value() == 2
    bindings = [item.binding for item in panel.rows.values()]
    window.dock_closed.emit()
    assert all(binding.is_disposed for binding in bindings)


def test_shape_group_reset_before_first_expansion(
    window: CtrlShpEditorWindow,
) -> None:
    """一度も開かない区画も初期化でき、初展開時にUndo後の代表値を取得する。"""
    panel = window.shape_attributes
    group = panel.groups["Offset"]
    group.set_expanded(False)
    _select_cubes(window)
    window.editor.set_values("arm", "hand", values={"offset1P": 3.0})
    _events()
    assert "offset1P" not in panel.rows
    menu = group.create_context_menu()
    cmds.flushUndo()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    assert "offset1P" not in panel.rows
    for node in ("arm", "hand"):
        assert cmds.getAttr(node + "BDMainShape.offset1P") == 0.5
    cmds.undo()
    _events()
    assert "offset1P" not in panel.rows
    group.set_expanded(True)
    _events()
    assert _offset_editor(window).spin_box.value() == 3
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_mixed_shape_group_reset_includes_other_shapes_own_attributes(
    window: CtrlShpEditorWindow,
) -> None:
    """行の初期化は同名の末端だけ、見出しの初期化は各本体の区画全体に適用する。"""
    _select_cubes(window)
    window.editor.set_shape("arm", shape_type="Circle")
    _set_scalar("armBDMainShape.offset2", 3.0)
    _set_scalar("handBDMainShape.offset2P", 4.0)
    _events()
    panel = window.shape_attributes
    menu = panel.create_row_menu("offset2P")
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    assert cmds.getAttr("armBDMainShape.offset2") == 3.0
    assert cmds.getAttr("handBDMainShape.offset2P") == 0.5
    cmds.undo()
    _events()

    # Cube の表示行に含まれない Circle 固有の offset2 も同じ履歴で戻す
    menu = panel.groups["Offset"].create_context_menu()
    cmds.flushUndo()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    assert cmds.getAttr("armBDMainShape.offset2") == 0.0
    assert cmds.getAttr("handBDMainShape.offset2P") == 0.5
    cmds.undo()
    _events()
    assert cmds.getAttr("armBDMainShape.offset2") == 3.0
    assert cmds.getAttr("handBDMainShape.offset2P") == 4.0
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_attributes_reopen_after_hidden_target_change(
    window: CtrlShpEditorWindow,
) -> None:
    """閉じた区画の監視を外し、再展開で代表・単位・ロック・Stepを反映する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    group = panel.groups["Offset"]
    _offset_editor(window).setSingleStep(0.25)
    previous = panel.rows["offset1P"].binding
    axis = panel.rows["axis1"].binding
    group.set_expanded(False)
    _events()
    assert previous.is_disposed and not axis.is_disposed

    # 新しい代表の表示値と入力可否は区画を開くときに取り直す
    original = str(cmds.currentUnit(query=True, linear=True))
    try:
        cmds.select("arm", replace=True)
        _events()
        cmds.currentUnit(linear="m")
        _set_scalar("armBDMainShape.offset1P", 2.0)
        cmds.setAttr("armBDMainShape.offset1P", lock=True)
        _events()
        assert panel.rows["offset1P"].binding is previous
        current_axis = panel.rows["axis1"].binding
        group.set_expanded(True)
        _events()
        assert panel.rows["axis1"].binding is current_axis
        row = panel.rows["offset1P"]
        assert not row.binding.is_disposed
        assert row.input_indicator.input_state == "locked"
        field = _offset_editor(window)
        assert field.spin_box.value() == 2 and not field.spin_box.isEnabled()
        assert field.singleStep() == 0.25

        # ロック解除後は再接続した監視だけで1段の入力を処理する
        cmds.setAttr("armBDMainShape.offset1P", lock=False)
        _events()
        assert field.spin_box.isEnabled()
        cmds.flushUndo()
        field.spin_box.stepBy(1)
        _events()
        assert cmds.getAttr("armBDMainShape.offset1P") == 2.25
        cmds.undo()
        _events()
        assert field.spin_box.value() == 2
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    finally:
        cmds.currentUnit(linear=original)
        _events()


def test_shape_fold_discards_drafts_and_reads_reset_step(
    window: CtrlShpEditorWindow,
) -> None:
    """非表示になる欄の下書きは確定せず、閉じている間のStep初期化を反映する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    field = _offset_editor(window)
    field.setSingleStep(0.25)
    cmds.flushUndo()
    _type_attribute(field.spin_box, "*=3")
    group = panel.groups["Offset"]
    group.set_expanded(False)
    _events()
    assert panel.rows["offset1P"].binding.is_disposed
    panel.step_profile.clear()
    group.set_expanded(True)
    _events()
    assert _offset_editor(window) is field
    assert "=" not in field.spin_box.text()
    assert field.spin_box.value() == 0.5 and field.singleStep() == 1
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_attributes_ignore_pending_input_after_target_changes(
    window: CtrlShpEditorWindow,
) -> None:
    """選択変更や同名での本体再作成と同時に確定された古い値を破棄する。"""
    _select_cubes(window)
    spin = _offset_editor(window).spin_box
    cmds.select("hand", replace=True)
    spin.setValue(8)
    _events()
    _assert_synced(window, "hand")
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5

    # 親の選択も本体の名前も同じだが、以前の入力先は既に存在しない
    _offset_editor(window).setSingleStep(0.25)
    cmds.delete("handBDMainShape")
    cmds.createNode(
        "bdCtrlShp_Cube",
        name="handBDMainShape",
        parent="hand",
        skipSelect=True,
    )
    _set_scalar("handBDMainShape.offset1P", 2.5)
    spin.setValue(9)
    _events()
    assert cmds.getAttr("handBDMainShape.offset1P") == 2.5
    offset = _offset_editor(window)
    assert offset.spin_box.value() == 2.5
    assert offset.singleStep() == 0.25

    # 同名の新しい本体を監視し、再作成後の最初のStep入力を一度だけ反映する
    _set_scalar("handBDMainShape.offset1P", 3.0)
    _events()
    assert offset.spin_box.value() == 3
    offset.spin_box.stepBy(1)
    _events()
    assert cmds.getAttr("handBDMainShape.offset1P") == 3.25
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5


def test_shape_attributes_switch_locked_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """別のCubeへ往復し、未確定演算を捨てて代表ごとの値とロックを反映する。"""
    _select_cubes(window)
    _set_scalar("armBDMainShape.offset1P", 2.0)
    cmds.setAttr("armBDMainShape.offset1P", lock=True)
    cmds.select("hand", replace=True)
    _events()
    row = window.shape_attributes.rows["offset1P"]
    offset = _offset_editor(window)
    offset.setSingleStep(0.25)
    _type_attribute(offset.spin_box, "*=3")
    assert "=" in offset.spin_box.text()

    # 入力欄の無効化で旧代表への演算を確定しない
    cmds.select("arm", replace=True)
    _events()
    assert row.input_indicator.input_state == "locked"
    assert not offset.spin_box.isEnabled() and offset.step_spin_box.isEnabled()
    assert offset.spin_box.value() == 2 and "=" not in offset.spin_box.text()
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5

    cmds.select("hand", replace=True)
    _events()
    assert row.input_indicator.input_state != "locked"
    assert offset.spin_box.isEnabled() and offset.spin_box.value() == 0.5
    assert offset.singleStep() == 0.25
    cmds.flushUndo()
    offset.spin_box.stepBy(1)
    _events()
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.75
    assert cmds.getAttr("armBDMainShape.offset1P") == 2
    cmds.undo()
    _events()
    assert offset.spin_box.value() == 0.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("other_shape", ("Cube", "Circle"))
def test_shape_attributes_repeated_representative_changes(
    window: CtrlShpEditorWindow, other_shape: str
) -> None:
    """2件選択の代表だけを往復し、監視が増えず入力が一度だけ届くことを調べる。"""
    cmds.createNode("transform", name="other", skipSelect=True)
    names = ("arm", "hand", "other")
    window.editor.add_controllers(*names)
    window.editor.set_shape("arm", "hand", shape_type="Cube")
    window.editor.set_shape("other", shape_type=other_shape)
    shapes = om.MSelectionList()
    for index, name in enumerate(names):
        shapes.add(name + "BDMainShape")
        _set_scalar(name + "BDMainShape.offset1P", float(index + 1))

    def counts() -> tuple[int, ...]:
        """監視の分け方に依存せず、同じ選択時の各本体の登録数を比較する。"""
        result: list[int] = []
        for index in range(len(names)):
            node = shapes.getDependNode(index)
            ids = cast(om.MCallbackIdArray, om.MMessage.nodeCallbacks(node))
            result.append(len(ids))
        return tuple(result)

    cmds.select("arm", "hand", replace=True)
    window.refresh()
    _events()
    field = _offset_editor(window)
    field.setSingleStep(0.25)
    baseline = {"hand": counts()}
    for name, value in (("other", 3), ("hand", 2)) * 2:
        # Undoで旧代表の再読込を予約し、イベント処理の前に表示を切り替える
        _type_attribute(field.step_spin_box, "9")
        previous = window.selected_controllers()[-1]
        _set_scalar(previous + "BDMainShape.offset1P", 7.0)
        cmds.undo()
        assert field.step_spin_box.text().startswith("9")
        cmds.select("arm", name, replace=True)
        window.refresh()
        _events()
        _assert_synced(window, "arm", name)
        assert _offset_editor(window) is field
        assert field.step_spin_box.isEnabled()
        _press(field.step_spin_box, qt.Qt.Key.Key_Return)
        assert field.singleStep() == field.step_spin_box.value() == 0.25
        assert field.spin_box.isEnabled() and field.spin_box.value() == value
        current = counts()
        baseline.setdefault(name, current)
        assert current == baseline[name]

    # 旧代表の外部変更で現代表の表示を上書きせず、Stepは選択中の2件だけに適用する
    _set_scalar("handBDMainShape.offset1P", 4.0)
    _set_scalar("otherBDMainShape.offset1P", 8.0)
    _events()
    assert field.spin_box.value() == 4
    cmds.flushUndo()
    field.spin_box.stepBy(1)
    _events()
    assert cmds.getAttr("armBDMainShape.offset1P") == 1.25
    assert cmds.getAttr("handBDMainShape.offset1P") == 4.25
    assert cmds.getAttr("otherBDMainShape.offset1P") == 8
    cmds.undo()
    _events()
    assert field.spin_box.value() == 4
    assert cmds.getAttr("armBDMainShape.offset1P") == 1
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_attributes_keep_bindings_with_same_representative(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """末尾を固定して先頭を替え、再接続せずに選択とStepの下書きを捨てる。"""
    _select_cubes(window)
    cmds.createNode("transform", name="other", skipSelect=True)
    window.editor.add_controllers("other")
    window.editor.set_shape("other", shape_type="Cube")
    window.refresh()
    _events()
    panel = window.shape_attributes
    bindings = {name: row.binding for name, row in panel.rows.items()}
    reconnected: list[MayaAttributeRow] = []
    try_set_binding = MayaAttributeRow.try_set_binding

    def record(row: MayaAttributeRow, binding: MayaAttributeBinding) -> bool:
        """同じBindingを設定し直した場合も呼び出しとして記録する。"""
        reconnected.append(row)
        return try_set_binding(row, binding)

    monkeypatch.setattr(MayaAttributeRow, "try_set_binding", record)
    offset = _offset_editor(window)
    offset.setSingleStep(0.25)
    _click_attribute(window, "offset1P")
    _click_attribute(window, "offset1N", _SHIFT)
    assert panel.selection.selected_names() == ("offset1P", "offset1N")
    _type_attribute(offset.step_spin_box, "9")
    assert offset.step_spin_box.text().startswith("9")

    cmds.select("other", "hand", replace=True)
    _events()
    assert panel.controller_names == ("other", "hand")
    assert not panel.selection.selected_names()
    assert not reconnected
    for name, binding in bindings.items():
        assert panel.rows[name].binding is binding and not binding.is_disposed
    _press(offset.step_spin_box, qt.Qt.Key.Key_Return)
    assert offset.singleStep() == offset.step_spin_box.value() == 0.25

    # 同じ監視で外部変更に追従し、新しい2件の操作元だけを1段ずつ進める
    _set_scalar("handBDMainShape.offset1P", 2.0)
    _events()
    assert offset.spin_box.value() == 2
    offset.spin_box.stepBy(1)
    _events()
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5
    assert cmds.getAttr("otherBDMainShape.offset1P") == 0.75
    assert cmds.getAttr("handBDMainShape.offset1P") == 2.25
    assert cmds.getAttr("handBDMainShape.offset1N") == 0.5


def test_shape_attributes_edit_only_filtered_group_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """検索と個別解除で絞り込んだ対象を、行を非表示にしたまま一括編集する。"""
    arm = _register_search_arms(window)
    window.editor.set_shape(arm, shape_type="Cube")
    _events()
    tree = window.controller_tree
    window.search_edit.setText("L_")
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    window.show_controllers_check.setChecked(False)
    _assert_synced(window, "L_shoulder", "L_hand")

    # 編集とUndoのどちらも選択や検索条件を変更しない
    _offset_editor(window).spin_box.setValue(2)
    _events()
    values = window.editor.get_values(arm, names="offset1P")
    assert {n for n, v in values.items() if v["offset1P"] == 2} == {
        "L_shoulder",
        "L_hand",
    }
    cmds.undo()
    _events()
    assert _offset_editor(window).spin_box.value() == 0.5
    _assert_synced(window, "L_shoulder", "L_hand")
    assert window.search_edit.text() == "L_"
    assert not window.show_controllers_check.isChecked()


def _click_attribute(
    window: CtrlShpEditorWindow,
    name: str,
    modifiers: qt.Qt.KeyboardModifier = qt.Qt.KeyboardModifier.NoModifier,
) -> None:
    """表示中のタブで属性名の中央に左ボタンの押下・解放を送る。"""
    panel = (
        window.shape_attributes,
        window.draw_attributes,
        window.color_attributes,
    )[window.tabs.currentIndex()]
    label = panel.rows[name].name_label
    assert label.isVisible()
    point = label.rect().center()
    left = qt.Qt.MouseButton.LeftButton
    for kind, buttons in (
        (qt.QEvent.Type.MouseButtonPress, left),
        (qt.QEvent.Type.MouseButtonRelease, qt.Qt.MouseButton.NoButton),
    ):
        event = qt.QtGui.QMouseEvent(
            kind,
            qt.QPointF(point),
            qt.QPointF(label.mapToGlobal(point)),
            left,
            buttons,
            modifiers,
        )
        qt.QApplication.sendEvent(label, event)
    _events()


def _attribute_action(menu: qt.QMenu, label: str) -> qt.QAction:
    """属性行または見出しのメニュー直下から指定項目を取得する。"""
    return next(item for item in menu.actions() if item.text() == label)


@pytest.mark.parametrize(
    ("switch", "detail"),
    (("fin", "finScaleW"), ("part", "partOffset"), ("wide", "wideWidth")),
)
def test_shape_groups_toggle_details(
    window: CtrlShpEditorWindow, switch: str, detail: str
) -> None:
    """チェックで詳細行を表示し、隠した行だけ監視と選択から外す。"""
    _select_cubes(window)
    panel = window.shape_attributes
    control = panel.rows[switch].editor
    assert isinstance(control, BoolCheckBox) and control.isEnabled()
    assert control.isVisible() and detail not in panel.rows
    control.click()
    row = panel.rows[detail]
    assert row.isVisible() and row.isEnabled()
    assert cmds.getAttr(f"armBDMainShape.{switch}")
    assert cmds.getAttr(f"handBDMainShape.{switch}")

    # OFFに戻しても詳細値と他グループの選択を維持する
    field = row.editor
    assert isinstance(field, FloatValueStepSpinBox)
    field.setSingleStep(0.25)
    field.spin_box.setValue(2.5)
    _click_attribute(window, "offset1P")
    _click_attribute(window, detail, _CTRL)
    assert panel.selection.selected_names() == ("offset1P", detail)
    control.click()
    assert control.isVisible() and control.isEnabled()
    assert row.isHidden() and row.binding.is_disposed
    assert panel.selection.selected_names() == ("offset1P",)
    cmds.undo()
    _events()
    assert row.isVisible() and not row.binding.is_disposed
    assert field.spin_box.value() == 2.5
    cmds.redo()
    _events()
    assert row.isHidden() and row.binding.is_disposed
    assert cmds.getAttr(f"handBDMainShape.{detail}") == 2.5

    # 非表示中の変更は代表をONにした時点で同じ行へ読み直す
    previous = row.binding
    _set_scalar(f"handBDMainShape.{detail}", 1.75)
    _events()
    assert row.binding is previous
    _set_scalar(f"handBDMainShape.{switch}", True)
    _events()
    assert panel.rows[detail] is row and row.isVisible()
    assert not row.binding.is_disposed
    assert field.spin_box.value() == 1.75 and field.singleStep() == 0.25

    # 代表で見える詳細はOFFのままの本体にも一括適用する
    field.spin_box.setValue(2)
    assert not cmds.getAttr(f"armBDMainShape.{switch}")
    assert cmds.getAttr(f"armBDMainShape.{detail}") == 2
    assert cmds.getAttr(f"handBDMainShape.{detail}") == 2
    cmds.select("hand", "arm", replace=True)
    _events()
    assert not control.isChecked()
    assert row.isHidden() and row.binding.is_disposed


def test_shape_groups_follow_representative_part_type(
    window: CtrlShpEditorWindow,
) -> None:
    """代表の種類で両端用の行を切り替え、非代表のOFFの本体にも値を渡す。"""
    _select_cubes(window)
    panel = window.shape_attributes
    rows = panel.rows
    assert "partMainSize" not in rows and "partSubSize" not in rows
    assert "partType" not in rows
    _set_scalar("handBDMainShape.part", True)
    _events()
    kind = rows["partType"].editor
    assert isinstance(kind, EnumComboBox)
    assert kind.isVisible() and kind.isEnabled()
    assert kind.currentText() == "AtEnd" and "partMainSize" not in rows
    kind.setCurrentIndex(kind.findText("AtEnds"))
    main = rows["partMainSize"]
    sub = rows["partSubSize"]
    assert main.isVisible() and sub.isVisible()
    size = main.editor
    assert isinstance(size, FloatValueStepSpinBox)
    size.spin_box.setValue(3.5)
    assert not cmds.getAttr("armBDMainShape.part")
    assert cmds.getAttr("armBDMainShape.partMainSize") == 3.5

    # Maya側の変更でも非表示になった行だけを選択から外す
    _click_attribute(window, "partSize")
    _click_attribute(window, "partSubSize", _SHIFT)
    assert panel.selection.selected_names() == (
        "partSize",
        "partMainSize",
        "partSubSize",
    )
    _set_scalar("handBDMainShape.partType", 0)
    _events()
    assert main.isHidden() and sub.isHidden()
    assert main.binding.is_disposed and sub.binding.is_disposed
    assert panel.selection.selected_names() == ("partSize",)
    cmds.undo()
    _events()
    assert main.isVisible() and sub.isVisible()
    assert size.spin_box.value() == 3.5

    # 同じ2本の選択順だけを変えると、OFFかつAtEndsの代表へ切り替わる
    cmds.select("hand", "arm", replace=True)
    _events()
    assert main.isHidden() and sub.isHidden()
    assert main.binding.is_disposed and sub.binding.is_disposed
    assert rows["partType"].isHidden()
    assert rows["partType"].binding.is_disposed
    assert rows["part"].isVisible() and rows["part"].isEnabled()
    _set_scalar("armBDMainShape.part", True)
    _events()
    assert kind.isVisible() and kind.currentText() == "AtEnds"
    assert main.isVisible() and sub.isVisible()
    assert size.spin_box.value() == 3.5


def test_shape_groups_part_type_only_while_expanded_and_on(
    window: CtrlShpEditorWindow,
) -> None:
    """Partを閉じた間とOFFの間は方式を監視せず、表示時に最新の方式を読む。"""
    panel = window.shape_attributes
    for name, group in panel.groups.items():
        group.set_expanded(name in ("Axis", "Offset"))
    _select_cubes(window)
    rows = panel.rows
    base = set(rows)
    assert len(base) == 9 and "partType" not in base
    assert _watched_names(rows) == base

    # 初展開前にONにしても、開くまではチェック行も方式も作らない
    part = panel.groups["Part"]
    _set_scalar("handBDMainShape.part", True)
    _events()
    assert set(rows) == base
    part.set_expanded(True)
    _events()
    kind = rows["partType"].editor
    assert isinstance(kind, EnumComboBox) and kind.currentText() == "AtEnd"
    assert "partMainSize" not in rows and "partSubSize" not in rows

    # ONのまま畳み、外部から両端用に変更して再展開する
    previous = rows["partType"].binding
    part.set_expanded(False)
    _set_scalar("handBDMainShape.partType", 1)
    _events()
    assert _watched_names(rows) == base
    assert rows["partType"].binding is previous
    part.set_expanded(True)
    _events()
    assert kind.currentText() == "AtEnds"
    assert rows["partMainSize"].isVisible() and rows["partSubSize"].isVisible()

    # 展開中でもOFFならチェック行だけを残し、ONに戻したときに読み直す
    previous = rows["partType"].binding
    _set_scalar("handBDMainShape.part", False)
    _events()
    _set_scalar("handBDMainShape.partType", 0)
    _events()
    assert _watched_names(rows) == base | {"part"}
    assert rows["partType"].binding is previous
    _set_scalar("handBDMainShape.part", True)
    _events()
    assert kind.isVisible() and kind.currentText() == "AtEnd"
    assert rows["partMainSize"].isHidden() and rows["partSubSize"].isHidden()
    assert rows["partMainSize"].binding.is_disposed
    assert rows["partSubSize"].binding.is_disposed


def test_shape_groups_reset_includes_inactive_part_details(
    window: CtrlShpEditorWindow,
) -> None:
    """見出しからの初期化は、OFFで非表示の属性も含めて一度で取り消せる。"""
    _select_cubes(window)
    panel = window.shape_attributes
    values = {
        "partType": 1,
        "partShape": 2,
        "partMainSize": 3,
        "partSubSize": 4,
        "size": 5,
    }
    window.editor.set_values("arm", "hand", values=values)
    _events()
    assert "partMainSize" not in panel.rows
    assert "partShape" not in panel.rows
    assert "partType" not in panel.rows
    menu = panel.groups["Part"].create_context_menu()
    cmds.flushUndo()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    result = window.editor.get_values("arm", "hand", names=values)
    defaults = {
        "partType": 0,
        "partShape": 0,
        "partMainSize": 1,
        "partSubSize": 0.5,
        "size": 5,
    }
    assert result == {"arm": defaults, "hand": defaults}
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert window.editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }
    assert "partMainSize" not in panel.rows
    cmds.redo()
    _events()
    assert window.editor.get_values("arm", "hand", names=values) == result
    assert "partShape" not in panel.rows


def test_shape_groups_transform_and_scale_units(
    window: CtrlShpEditorWindow,
) -> None:
    """複合属性と単体の数値を単位別に編集し、角度はMayaの表示単位で扱う。"""
    _select_cubes(window)
    panel = window.shape_attributes
    names = ("scale1P2", "geoOffsetY", "geoRotateX", "axisRotate2", "size")
    for index, name in enumerate(names):
        if index:
            _click_attribute(window, name, _CTRL)
        else:
            _click_attribute(window, name)
    assert panel.selection.selected_names() == names
    scale = panel.rows["scale1P2"].editor
    rotation = panel.rows["geoRotateX"].editor
    assert isinstance(scale, FloatValueStepSpinBox)
    assert isinstance(rotation, FloatValueStepSpinBox)
    scale.spin_box.setValue(2.25)
    rotation.spin_box.stepBy(1)
    _events()
    for ctrl in ("arm", "hand"):
        shape = ctrl + "BDMainShape"
        assert cmds.getAttr(shape + ".scale1P2") == 2.25
        assert cmds.getAttr(shape + ".size") == 2.25
        assert cmds.getAttr(shape + ".geoOffsetY") == 0
        assert abs(cmds.getAttr(shape + ".geoRotateX") - 15) < 1e-8
        assert abs(cmds.getAttr(shape + ".axisRotate2") - 15) < 1e-8

    # 同じ2行をラジアンで編集し、1回のUndoで全本体の両方の角度を戻す
    original = str(cmds.currentUnit(query=True, angle=True))
    try:
        cmds.currentUnit(angle="rad")
        _events()
        assert rotation.singleStep() == 15
        rotation.spin_box.setValue(1.0)
        _events()
        assert cmds.getAttr("handBDMainShape.axisRotate2") == 1.0
        assert cmds.getAttr("armBDMainShape.geoRotateX") == 1.0
        cmds.undo()
        _events()
    finally:
        cmds.currentUnit(angle=original)
        _events()
    assert rotation.spin_box.value() == 15
    assert abs(cmds.getAttr("armBDMainShape.axisRotate2") - 15) < 1e-8


def test_shape_groups_reset_steps_by_unit(window: CtrlShpEditorWindow) -> None:
    """Stepは単位をまたいで共有し、初期化では角度と他の数値を区別する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    _click_attribute(window, "geoOffsetX")
    _click_attribute(window, "geoRotateZ", _CTRL)
    _click_attribute(window, "geoScaleY", _CTRL)
    offset = panel.rows["geoOffsetX"].editor
    angle = panel.rows["geoRotateZ"].editor
    scale = panel.rows["geoScaleY"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    assert isinstance(angle, FloatValueStepSpinBox)
    assert isinstance(scale, FloatValueStepSpinBox)
    cmds.flushUndo()
    angle.setSingleStep(2.0)
    assert offset.singleStep() == angle.singleStep() == scale.singleStep() == 2
    assert len(panel.step_profile.entries) == 3
    offset.setSingleStep(1.0)
    assert len(panel.step_profile.entries) == 1
    entry = panel.step_profile.entries[0]
    assert (entry.key, entry.unit_kind) == ("geoRotate.geoRotateZ", "angle")

    menu = panel.create_row_menu("geoScaleY")
    steps = _attribute_action(menu, "Step設定").menu()
    assert isinstance(steps, qt.QMenu)
    _attribute_action(steps, "初期値に戻す: 選択属性").trigger()
    assert not panel.step_profile.entries
    assert angle.singleStep() == 15
    assert offset.singleStep() == scale.singleStep() == 1
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _assert_disabled_reason(group: qt.QWidget, keyword: str) -> None:
    """無効な区画の見出しは操作でき、理由をツールチップで確認できる。"""
    layout = group.layout()
    assert layout is not None
    item = layout.itemAt(0)
    assert item is not None
    header = item.widget()
    assert header is not None and header.isEnabled()
    assert keyword in group.toolTip() and keyword in header.toolTip()


@pytest.mark.parametrize(
    "shape_type",
    ("Line", "CrossLine", "CrossLine3Axis", "ColorCrossLine3Axis"),
)
def test_guide_line_requires_effective_width(
    window: CtrlShpEditorWindow, shape_type: str
) -> None:
    """線形状だけはWideと有効幅に追従し、閉じた区画でも条件を読み直す。"""
    window.editor.add_controllers("hand")
    window.editor.set_shape("hand", shape_type=shape_type, deformable=True)
    cmds.select("hand", replace=True)
    window.refresh()
    _events()
    panel = window.shape_attributes
    group = panel.groups["GuideLine"]
    field = panel.rows["guideLine"].editor
    assert isinstance(field, BoolCheckBox)
    assert field.isVisible() and not field.isEnabled()
    _assert_disabled_reason(group, "Wide")

    # チェックはONのままでも、幅が0なら編集できない
    _set_scalar("handBDMainShape.guideLine", True)
    _set_scalar("handBDMainShape.wideWidth", 0.0)
    _set_scalar("handBDMainShape.wide", True)
    _events()
    assert field.isChecked() and not field.isEnabled()
    reset = _attribute_action(group.create_context_menu(), "初期値に戻す")
    assert not reset.isEnabled()

    # Wideの入力行を閉じてもGuide Lineは幅の外部変更に追従する
    panel.groups["Wide"].set_expanded(False)
    _set_scalar("handBDMainShape.wideWidth", 0.25)
    _events()
    assert panel.rows["wideWidth"].binding.is_disposed
    assert field.isEnabled() and field.isChecked()
    assert not group.toolTip()
    group.set_expanded(False)
    _set_scalar("handBDMainShape.wide", False)
    _events()
    assert panel.rows["guideLine"].binding.is_disposed
    group.set_expanded(True)
    _events()
    assert field.isVisible() and field.isChecked() and not field.isEnabled()


def test_offset_line_follows_compound_offset(
    window: CtrlShpEditorWindow,
) -> None:
    """複合属性への一括設定も、Transformを閉じたまま履歴に追従する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    panel.groups["Transform"].set_expanded(False)
    _events()
    field = panel.rows["offsetLine"].editor
    assert not field.isEnabled()
    cmds.flushUndo()
    set_attr = cast(Callable[..., None], cmds.setAttr)
    set_attr("handBDMainShape.geoOffset", 2.0, 0.0, 0.0, type="double3")
    _events()
    assert cmds.getAttr("handBDMainShape.geoOffsetX") == 2.0
    assert field.isEnabled()
    cmds.undo()
    _events()
    assert not field.isEnabled()
    cmds.redo()
    _events()
    assert field.isEnabled()


def test_offset_line_follows_center_and_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """非対称なOffsetと移動量が相殺したときだけ、選択と操作から外す。"""
    _select_cubes(window)
    panel = window.shape_attributes
    group = panel.groups["OffsetLine"]
    field = panel.rows["offsetLine"].editor
    assert isinstance(field, BoolCheckBox)
    assert not field.isEnabled()
    _assert_disabled_reason(group, "原点")
    assert panel.rows["guideLine"].editor.isEnabled()

    # 条件側を閉じても、各軸の中点が原点から離れれば有効になる
    panel.groups["Offset"].set_expanded(False)
    panel.groups["Transform"].set_expanded(False)
    window.editor.set_values(
        "hand", values={"offset1P": 3.0, "offset1N": 1.0, "offsetLine": True}
    )
    _events()
    assert field.isChecked() and field.isEnabled()
    assert not group.toolTip()
    assert panel.rows["offset1P"].binding.is_disposed
    assert panel.rows["geoOffsetX"].binding.is_disposed
    _click_attribute(window, "guideLine")
    _click_attribute(window, "offsetLine", _CTRL)
    menu = group.create_context_menu()
    reset = _attribute_action(menu, "初期値に戻す")
    assert reset.isEnabled()
    cmds.flushUndo()

    # +Xに1cmずれた中点を元に戻す。無効化前のメニューも使えない
    _set_scalar("handBDMainShape.geoOffsetX", -1.0)
    _events()
    assert not field.isEnabled() and field.isChecked()
    assert panel.selection.selected_names() == ("guideLine",)
    reset.trigger()
    assert cmds.getAttr("handBDMainShape.offsetLine")
    cmds.undo()
    _events()
    assert field.isEnabled() and field.isChecked()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert not field.isEnabled()

    # 非アクティブ時の変更と、同じ形状を持つ別の代表の値を読み直す
    _show_draw_tab(window)
    _set_scalar("handBDMainShape.axisOffset2", 0.5)
    _events()
    assert panel.rows["axisOffset2"].binding.is_disposed
    window.tabs.setCurrentIndex(0)
    _events()
    assert field.isEnabled()
    cmds.select("hand", "arm", replace=True)
    _events()
    assert not field.isEnabled() and not field.isChecked()


def test_offset_line_collapsed_reset_rechecks_center(
    window: CtrlShpEditorWindow,
) -> None:
    """折りたたみ中の補助線はメニューの表示時と実行時に判定し直す。"""
    _select_cubes(window)
    panel = window.shape_attributes
    group = panel.groups["OffsetLine"]
    group.set_expanded(False)
    _set_scalar("handBDMainShape.offsetLine", True)
    _set_scalar("handBDMainShape.geoOffsetX", 1.0)
    _events()
    menu = group.create_context_menu()
    reset = _attribute_action(menu, "初期値に戻す")
    assert reset.isEnabled() and not group.toolTip()

    # 見出しの操作だけでは入力行を再接続しない
    _set_scalar("handBDMainShape.geoOffsetX", 0.0)
    _events()
    reset.trigger()
    assert cmds.getAttr("handBDMainShape.offsetLine")
    menu = group.create_context_menu()
    assert not _attribute_action(menu, "初期値に戻す").isEnabled()
    _assert_disabled_reason(group, "原点")
    assert panel.rows["offsetLine"].binding.is_disposed


def test_shape_groups_lines_and_layout(window: CtrlShpEditorWindow) -> None:
    """補助線の2行を一括編集し、末尾の軸名とStepが標準幅で見えることを確認する。"""
    _select_cubes(window)
    _set_scalar("handBDMainShape.geoOffsetX", 1.0)
    _events()
    panel = window.shape_attributes
    _click_attribute(window, "guideLine")
    _click_attribute(window, "offsetLine", _SHIFT)
    guide = panel.rows["guideLine"].editor
    assert isinstance(guide, BoolCheckBox)
    guide.click()
    _events()
    assert cmds.getAttr("armBDMainShape.guideLine")
    assert cmds.getAttr("handBDMainShape.offsetLine")
    assert not cmds.getAttr("armBDMainShape.wide")
    cmds.undo()
    _events()
    assert not guide.isChecked()
    assert not cmds.getAttr("handBDMainShape.offsetLine")

    # 標準幅で長い名前と入力列を同時に読める
    assert panel.verticalScrollBar().maximum() > 0
    assert panel.horizontalScrollBar().maximum() == 0
    for name in ("geoRotateX", "axisScale3", "scale3N1"):
        row = panel.rows[name]
        label = row.name_label
        assert (
            label.contentsRect().width()
            >= label.fontMetrics().horizontalAdvance(label.text())
        )
        assert row.editor.x() == panel.rows["axis1"].editor.x()


def test_shape_attribute_actions_bulk_offset_edits(
    window: CtrlShpEditorWindow,
) -> None:
    """複数行と複数本体の差を保つ増減、絶対値入力、選択外の単独編集を検証する。"""
    _select_cubes(window)
    editor = window.editor
    panel = window.shape_attributes
    names = ("offset1P", "offset1N")
    editor.set_values("arm", values={"offset1P": 1, "offset1N": 2})
    editor.set_values("hand", values={"offset1P": 3, "offset1N": 4})
    _events()
    offset = _offset_editor(window)
    offset.setSingleStep(0.25)
    cmds.flushUndo()
    _click_attribute(window, "offset1P")
    _click_attribute(window, "offset1N", _SHIFT)
    assert panel.selection.selected_names() == names
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _assert_synced(window, "arm", "hand")

    # 操作元のStepを使い、行ごと・本体ごとの元の値から増やす
    offset.spin_box.stepBy(1)
    _events()
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"offset1P": 1.25, "offset1N": 2.25},
        "hand": {"offset1P": 3.25, "offset1N": 4.25},
    }
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert panel.selection.selected_names() == names
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"offset1P": 1, "offset1N": 2},
        "hand": {"offset1P": 3, "offset1N": 4},
    }

    # 選択行からの直接入力だけを一括適用し、未選択の行は単独で編集する
    offset.spin_box.setValue(5)
    other = panel.rows["offset2P"].editor
    assert isinstance(other, FloatValueStepSpinBox)
    other.spin_box.setValue(6)
    _events()
    expected = {"offset1P": 5, "offset1N": 5, "offset2P": 6}
    assert editor.get_values("arm", "hand", names=expected) == {
        "arm": expected,
        "hand": expected,
    }


def test_shape_attribute_actions_only_explicit_retyping_aligns_rows(
    window: CtrlShpEditorWindow,
) -> None:
    """未編集のEnterと同じ表示値の再入力を区別し、1回だけ書き込む。"""
    _select_cubes(window)
    window.editor.set_values("hand", values={"offset1P": 2.0})
    _events()
    _click_attribute(window, "offset1P")
    _click_attribute(window, "offset1N", _SHIFT)
    spin = _offset_editor(window).spin_box
    spin.setFocus()
    spin.selectAll()
    cmds.flushUndo()
    _press(spin, qt.Qt.Key.Key_Return)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 同じ数値ではQtがvalueChangedを通知しないためキー入力から確認する
    spin.selectAll()
    qt.QApplication.sendEvent(
        spin,
        qt.QtGui.QKeyEvent(
            qt.QEvent.Type.KeyPress,
            qt.Qt.Key.Key_2,
            qt.Qt.KeyboardModifier.NoModifier,
            "2",
        ),
    )
    _press(spin, qt.Qt.Key.Key_Return)
    assert cmds.getAttr("handBDMainShape.offset1N") == 2
    assert cmds.getAttr("armBDMainShape.offset1P") == 2
    cmds.undo()
    _events()
    assert cmds.getAttr("handBDMainShape.offset1N") == 0.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _type_attribute(spin: qt.QDoubleSpinBox | qt.QSpinBox, text: str) -> None:
    """値欄を全選択して1文字ずつ入力し、未確定の状態にする。"""
    spin.setFocus()
    _events()
    spin.selectAll()
    _send_attribute_text(spin, text)


def _send_attribute_text(spin: qt.QWidget, text: str) -> None:
    """フォーカスや文字選択を動かさずにキー入力を送る。"""
    for char in text:
        for kind in (qt.QEvent.Type.KeyPress, qt.QEvent.Type.KeyRelease):
            event = qt.QtGui.QKeyEvent(
                kind, ord(char), qt.Qt.KeyboardModifier.NoModifier, char
            )
            qt.QApplication.sendEvent(spin, event)


def test_shape_arithmetic_add_in_display_units(
    window: CtrlShpEditorWindow,
) -> None:
    """加減算では同じ単位の選択行だけに各本体の表示単位で差分を加える。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"offset1P": 100, "offset1N": 200})
    editor.set_values("hand", values={"offset1P": 200, "offset1N": 400})
    original = str(cmds.currentUnit(query=True, linear=True))
    try:
        cmds.currentUnit(linear="m")
        _events()
        _click_attribute(window, "offset1P")
        _click_attribute(window, "offset1N", _CTRL)
        _click_attribute(window, "geoRotateX", _CTRL)
        spin = _offset_editor(window).spin_box
        _type_attribute(spin, "+=0.125")
        _press(spin, qt.Qt.Key.Key_Return)
        assert spin.value() == 2.125
        names = ("offset1P", "offset1N", "geoRotateX")
        assert editor.get_values("arm", "hand", names=names) == {
            "arm": {"offset1P": 112.5, "offset1N": 212.5, "geoRotateX": 0},
            "hand": {"offset1P": 212.5, "offset1N": 412.5, "geoRotateX": 0},
        }
    finally:
        cmds.currentUnit(linear=original)
        _events()

    # 未選択の行ではその行だけに適用し、負の絶対値と減算を区別する
    other = window.shape_attributes.rows["geoOffsetX"].editor
    assert isinstance(other, FloatValueStepSpinBox)
    for text, expected in (("-2", -2), ("-=2", -4)):
        _type_attribute(other.spin_box, text)
        _press(other.spin_box, qt.Qt.Key.Key_Return)
        for ctrl in ("arm", "hand"):
            assert cmds.getAttr(ctrl + "BDMainShape.geoOffsetX") == expected
    assert spin.value() == 212.5


def test_shape_arithmetic_scale_each_value_once(
    window: CtrlShpEditorWindow,
) -> None:
    """乗除算は単位をまたいで丸め前の実値に適用し、各操作を一度で戻す。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values(
        "arm", values={"geoOffsetX": 1.23456789, "geoRotateY": 30}
    )
    editor.set_values("hand", values={"geoOffsetX": -4.5, "geoRotateY": -20})
    _events()
    _click_attribute(window, "geoOffsetX")
    for name in ("geoRotateY", "geoScaleX", "axis1", "axisSwap"):
        _click_attribute(window, name, _CTRL)
    offset = window.shape_attributes.rows["geoOffsetX"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    spin = offset.spin_box
    names = window.shape_attributes.selection.selected_names()
    before = editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()
    _type_attribute(spin, "*=-1.5")
    _press(spin, qt.Qt.Key.Key_Return)
    after = editor.get_values("arm", "hand", names=names)
    for ctrl in ("arm", "hand"):
        for name in ("geoOffsetX", "geoRotateY", "geoScaleX"):
            expected = before[ctrl][name] * -1.5
            assert abs(after[ctrl][name] - expected) < 1e-8
        for name in ("axis1", "axisSwap"):
            assert after[ctrl][name] == before[ctrl][name]
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", "hand", names=names) == before
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == after

    # 貼り付けと同じ一括挿入を行い、フォーカス移動だけで確定する
    window.activateWindow()
    spin.setFocus()
    _events()
    assert spin.hasFocus()
    spin.selectAll()
    line = spin.findChild(qt.QLineEdit)
    assert isinstance(line, qt.QLineEdit)
    line.insert("/=2")
    window.shape_combo.setFocus()
    _events()
    assert cmds.getAttr("armBDMainShape.geoScaleX") == -0.75
    assert abs(cmds.getAttr("handBDMainShape.geoRotateY") - 15) < 1e-8
    assert spin.value() == 3.375
    _assert_synced(window, "arm", "hand")


def test_shape_arithmetic_cancel_and_reuse(
    window: CtrlShpEditorWindow,
) -> None:
    """不正・取消・同値の入力は履歴に残さず、選択変更で下書きを捨てる。"""
    _select_cubes(window)
    offset = _offset_editor(window)
    spin = offset.spin_box
    _type_attribute(offset.step_spin_box, "0.25")
    _press(offset.step_spin_box, qt.Qt.Key.Key_Return)
    _type_attribute(offset.step_spin_box, "*=")
    assert "=" not in offset.step_spin_box.text()
    assert offset.singleStep() == 0.25
    cmds.flushUndo()
    for text in ("*=", "/=0", "*=1"):
        _type_attribute(spin, text)
        _press(spin, qt.Qt.Key.Key_Return)
        assert "=" not in spin.text()
    _type_attribute(spin, "*=2")
    _press(spin, qt.Qt.Key.Key_Escape)
    assert "=" not in spin.text()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 代表も表示値も変わらない状態で編集対象を減らす
    _type_attribute(spin, "*=2")
    assert "=" in spin.text()
    cmds.select("hand", replace=True)
    _events()
    _press(spin, qt.Qt.Key.Key_Return)
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    _type_attribute(spin, "*=0")
    _press(spin, qt.Qt.Key.Key_Return)
    assert cmds.getAttr("handBDMainShape.offset1P") == 0
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5


def _attribute_mouse(
    source: qt.QWidget,
    kind: qt.QEvent.Type,
    dx: int = 0,
    dy: int = 0,
    *,
    button: qt.Qt.MouseButton = _LEFT,
    modifiers: qt.Qt.KeyboardModifier = qt.Qt.KeyboardModifier.NoModifier,
) -> None:
    """属性名または値欄の中央からの移動量を指定し、左・中ボタン操作を送る。"""
    point = source.rect().center() + qt.QPoint(dx, dy)
    none = qt.Qt.MouseButton.NoButton
    event = qt.QtGui.QMouseEvent(
        kind,
        qt.QPointF(point),
        qt.QPointF(source.mapToGlobal(point)),
        none if kind == qt.QEvent.Type.MouseMove else button,
        none if kind == qt.QEvent.Type.MouseButtonRelease else button,
        modifiers,
    )
    qt.QApplication.sendEvent(source, event)
    _events()


def _assert_text_selected(*fields: qt.QDoubleSpinBox) -> None:
    """指定した各欄の表示文字がすべて選択されていることを確認する。"""
    for field in fields:
        line = field.lineEdit()
        assert line.selectedText() == line.text() != ""


def _drag_attribute_field(
    field: qt.QDoubleSpinBox,
    target: qt.QWidget,
    *,
    parent: bool = False,
    peer: qt.QDoubleSpinBox | None = None,
) -> None:
    """縦に動かし、解放の前後で開始欄と同じ列の文字選択を調べる。"""
    field.window().activateWindow()
    field.setFocus(qt.Qt.FocusReason.MouseFocusReason)
    _events()
    line = field.lineEdit()
    source = field if parent else line
    start = source.mapToGlobal(source.rect().center())
    end = target.mapToGlobal(target.rect().center())
    dx, dy = end.x() - start.x(), end.y() - start.y()
    kind = qt.QEvent.Type
    _attribute_mouse(source, kind.MouseButtonPress)
    for distance in (2, 5, 8):
        _attribute_mouse(
            source, kind.MouseMove, 1, distance if dy > 0 else -distance
        )
    _attribute_mouse(source, kind.MouseMove, dx, dy)
    if peer is not None:
        _assert_text_selected(field, peer)
    _attribute_mouse(source, kind.MouseButtonRelease, dx, dy)
    assert field.hasFocus()
    _assert_text_selected(field)
    if peer is not None:
        _assert_text_selected(peer)


def _enter_selected_field(
    text: str,
    *,
    key: qt.Qt.Key = qt.Qt.Key.Key_Return,
    peer: qt.QDoubleSpinBox | None = None,
) -> None:
    """再クリックせずに入力し、Enterで対象の表示文字が再選択されるか調べる。"""
    focused = qt.QApplication.focusWidget()
    assert isinstance(focused, qt.QDoubleSpinBox)
    _send_attribute_text(focused, text)
    if peer is not None:
        _events()
        _assert_text_selected(peer)
    _press(focused, key)
    if peer is not None:
        assert focused.hasFocus()
        _assert_text_selected(focused, peer)


def test_shape_field_drag_values_and_steps(
    window: CtrlShpEditorWindow,
) -> None:
    """XYZの値とStepを選択元の列から連続入力し、同値も明示的に揃える。"""
    _select_cubes(window)
    panel = window.shape_attributes
    names = ("geoOffsetX", "geoOffsetY", "geoOffsetZ")
    first, middle, last = (panel.rows[n].editor for n in names)
    assert isinstance(first, FloatValueStepSpinBox)
    assert isinstance(middle, FloatValueStepSpinBox)
    assert isinstance(last, FloatValueStepSpinBox)
    panel.ensureWidgetVisible(last)
    window.editor.set_values("hand", values={"geoOffsetX": 5})
    first.setSingleStep(0.1)
    _events()
    before = window.editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()

    # 文字部分からの選択だけでは値やStepを揃えない
    _drag_attribute_field(
        first.spin_box, last.step_spin_box, peer=last.spin_box
    )
    assert not last.step_spin_box.lineEdit().hasSelectedText()
    assert panel.selection.selected_names() == names
    assert not panel.value_drag.is_active
    assert window.editor.get_values("arm", "hand", names=names) == before
    assert first.singleStep() == 0.1 and last.singleStep() == 1
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 通常のEnterで確定した直後に上書きし、テンキーのEnterでも全選択に戻る
    keys = qt.Qt.Key
    for value, key in ((5, keys.Key_Return), (8, keys.Key_Enter)):
        _enter_selected_field(str(value), key=key, peer=last.spin_box)
        _assert_text_selected(middle.spin_box)
        assert panel.selection.selected_names() == names
        for editor in (first, middle, last):
            assert editor.spin_box.value() == value
        for values in window.editor.get_values(
            "arm", "hand", names=names
        ).values():
            assert values == dict.fromkeys(names, value)
    cmds.undo()
    _events()
    assert first.spin_box.value() == last.spin_box.value() == 5
    cmds.undo()
    _events()
    assert window.editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # Step欄で入力を始め、値欄で離しても全てのStepだけが変わる
    panel.selection.clear()
    _drag_attribute_field(
        first.step_spin_box, last.spin_box, peer=last.step_spin_box
    )
    assert not last.spin_box.lineEdit().hasSelectedText()
    assert panel.selection.selected_names() == names
    assert last.singleStep() == 1
    for step, key in ((0.1, keys.Key_Return), (0.25, keys.Key_Enter)):
        _enter_selected_field(str(step), key=key, peer=last.step_spin_box)
        _assert_text_selected(middle.step_spin_box)
        assert panel.selection.selected_names() == names
        for editor in (first, middle, last):
            assert editor.singleStep() == step
    assert window.editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _assert_synced(window, "arm", "hand")


def test_shape_field_drag_highlight_matches_input(
    window: CtrlShpEditorWindow,
) -> None:
    """ロックと単位を考慮して強調し、取消や名前欄からの選択で解除する。"""
    _select_cubes(window)
    window.editor.set_values("arm", values={"geoOffsetX": 2, "geoRotateX": 15})
    cmds.setAttr("armBDMainShape.geoOffsetY", lock=True)
    cmds.select("arm", replace=True)
    _events()
    panel = window.shape_attributes
    names = ("geoOffsetX", "geoOffsetY", "geoOffsetZ", "geoRotateX")
    first, locked, last, angle = (panel.rows[n].editor for n in names)
    assert isinstance(first, FloatValueStepSpinBox)
    assert isinstance(locked, FloatValueStepSpinBox)
    assert isinstance(last, FloatValueStepSpinBox)
    assert isinstance(angle, FloatValueStepSpinBox)
    assert not locked.spin_box.isEnabled() and locked.step_spin_box.isEnabled()
    panel.ensureWidgetVisible(angle)
    cmds.flushUndo()

    # 距離の入力から乗算に変わると、角度の値も対象に加わる
    spin = first.spin_box
    _drag_attribute_field(spin, angle.spin_box)
    assert panel.selection.selected_names() == names
    _assert_text_selected(last.spin_box)
    assert not locked.spin_box.lineEdit().hasSelectedText()
    assert not angle.spin_box.lineEdit().hasSelectedText()
    _send_attribute_text(spin, "*=")
    _events()
    _assert_text_selected(last.spin_box, angle.spin_box)
    assert not locked.spin_box.lineEdit().hasSelectedText()
    _enter_selected_field("2", peer=last.spin_box)
    assert spin.value() == 4
    assert not angle.spin_box.lineEdit().hasSelectedText()

    # 確定後に再び演算を入力し、Escで単位をまたぐ強調も解除する
    cmds.flushUndo()
    _send_attribute_text(spin, "*=")
    _events()
    _assert_text_selected(last.spin_box, angle.spin_box)
    _press(spin, qt.Qt.Key.Key_Escape)
    assert not last.spin_box.lineEdit().hasSelectedText()
    assert not angle.spin_box.lineEdit().hasSelectedText()

    # Step欄は値のロックや単位を問わず対象になる
    _drag_attribute_field(first.step_spin_box, angle.step_spin_box)
    _assert_text_selected(
        locked.step_spin_box, last.step_spin_box, angle.step_spin_box
    )
    _click_attribute(window, names[0])
    _click_attribute(window, names[-1], _SHIFT)
    assert panel.selection.selected_names() == names
    for editor in (locked, last, angle):
        assert not editor.step_spin_box.lineEdit().hasSelectedText()
        assert not editor.spin_box.lineEdit().hasSelectedText()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("draft", ["9", "*=3", "0.5"])
def test_shape_field_drag_discards_old_input(
    window: CtrlShpEditorWindow, draft: str
) -> None:
    """縦に決まるまでの下書きは新しい範囲に適用せず、次の入力だけ確定する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    spin = _offset_editor(window).spin_box
    names = ("offset1P", "offset1N")
    window.editor.set_values("arm", values={"offset1N": 2})
    _events()
    cmds.flushUndo()
    _type_attribute(spin, draft)
    _drag_attribute_field(spin, panel.rows["offset1N"].name_label)
    assert panel.selection.selected_names() == names
    _press(spin, qt.Qt.Key.Key_Return)
    assert cmds.getAttr("armBDMainShape.offset1N") == 2
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _enter_selected_field("4")
    for name in names:
        assert cmds.getAttr(f"armBDMainShape.{name}") == 4
        assert cmds.getAttr(f"handBDMainShape.{name}") == 4


def test_draw_field_drag_skips_rows_without_steps(
    window: CtrlShpEditorWindow,
) -> None:
    """描画タブで下から上に範囲を取り、Step欄のない行も選んで設定から外す。"""
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    width = panel.rows["drawWidth"].editor
    transparency = panel.rows["transparency"].editor
    assert isinstance(width, FloatValueStepSpinBox)
    assert isinstance(transparency, FloatSliderSpinBox)
    old_step = transparency.spin_box.singleStep()
    cmds.flushUndo()
    _type_attribute(width.step_spin_box, "8")
    _drag_attribute_field(
        width.step_spin_box, transparency.spin_box, parent=True
    )
    assert panel.selection.selected_names() == (
        "transparency",
        "drawStyle",
        "drawWidth",
    )
    assert window.shape_attributes.selection.selected_names() == ()
    assert not transparency.spin_box.lineEdit().hasSelectedText()
    assert width.singleStep() != 8
    _enter_selected_field("0.25")
    assert width.singleStep() == 0.25
    assert transparency.spin_box.singleStep() == old_step
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_field_drag_uses_slider_value(
    window: CtrlShpEditorWindow,
) -> None:
    """RGBのSlider横から選んだ値欄だけを入力対象にして、カラーの連動も保つ。"""
    _select_cubes(window)
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    _show_color_tab(window)
    panel = window.color_attributes
    names = ("overrideColorR", "overrideColorG", "overrideColorB")
    first = panel.rows[names[0]].editor
    last = panel.rows[names[-1]].editor
    assert isinstance(first, FloatSliderSpinBox)
    assert isinstance(last, FloatSliderSpinBox)
    cmds.flushUndo()
    _drag_attribute_field(first.spin_box, last.slider, peer=last.spin_box)
    assert panel.selection.selected_names() == names
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _enter_selected_field("0.25")
    for shape in ("armBDMainShape", "handBDMainShape"):
        assert cmds.getAttr(f"{shape}.overrideEnabled")
        assert cmds.getAttr(f"{shape}.overrideRGBColors")
        assert [cmds.getAttr(f"{shape}.{name}") for name in names] == [
            0.25
        ] * 3
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _start_ladder(
    window: CtrlShpEditorWindow,
    label: qt.QWidget,
    *,
    button: qt.Qt.MouseButton = _LEFT,
) -> ValueLadder:
    """画面端の補正を避け、値を動かさずに加算または乗算ラダーを開く。"""
    origin = label.mapToGlobal(label.rect().center())
    center = window.screen().availableGeometry().center()
    window.move(window.pos() + center - origin)
    _events()
    _attribute_mouse(label, qt.QEvent.Type.MouseButtonPress, button=button)
    if button == _LEFT:
        _attribute_mouse(label, qt.QEvent.Type.MouseMove, 6)
    popup = window.findChild(ValueLadder)
    assert isinstance(popup, ValueLadder)
    assert popup.isVisible() and popup.info.isVisible()
    assert popup.geometry().right() < label.mapToGlobal(qt.QPoint()).x()
    return popup


def test_root_size_input_focus_wheel_and_drag(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RootSizeの通常入力から倍率ドラッグまで、表示更新中の例外も検出する。"""
    errors: list[BaseException] = []

    def capture(
        _kind: type[BaseException], error: BaseException, _traceback: object
    ) -> None:
        """Qtのコールバック内で発生して呼び出し元に戻らない例外を記録する。"""
        errors.append(error)

    monkeypatch.setattr(sys, "excepthook", capture)
    _select_cubes(window)
    plug = "handBDMainShape.rootSize"
    field = window.shape_attributes.rows["rootSize"].editor
    assert isinstance(field, FloatValueStepSpinBox)
    spin = field.spin_box
    window.activateWindow()
    _type_attribute(spin, "2")
    assert spin.hasFocus()
    window.search_edit.setFocus()
    _events()
    assert spin.value() == cmds.getAttr(plug) == 2

    # 値欄のホイール操作後に、属性名からの倍率ドラッグで再描画する
    spin.setFocus()
    _events()
    _wheel(spin, 120)
    value = spin.value()
    assert value > 2
    assert cmds.getAttr(plug) == value
    kind = qt.QEvent.Type
    label = window.shape_attributes.rows["rootSize"].name_label
    _attribute_mouse(label, kind.MouseButtonPress, button=_MIDDLE)
    _attribute_mouse(label, kind.MouseMove, 150, button=_MIDDLE)
    _attribute_mouse(label, kind.MouseButtonRelease, 150, button=_MIDDLE)
    assert spin.value() == cmds.getAttr(plug) == value * 2
    cmds.undo()
    _events()
    assert spin.value() == cmds.getAttr(plug) == value
    assert not errors


def test_shape_value_drag_ignores_value_and_step_fields(
    window: CtrlShpEditorWindow,
) -> None:
    """値とStepの文字領域や数値欄からは倍率編集を開始しない。"""
    _select_cubes(window)
    panel = window.shape_attributes
    offset = _offset_editor(window)
    _click_attribute(window, "offset1N")
    kind = qt.QEvent.Type
    cmds.flushUndo()
    for field in (offset.spin_box, offset.step_spin_box):
        line = field.findChild(qt.QLineEdit)
        assert isinstance(line, qt.QLineEdit)
        for source in (field, line):
            _attribute_mouse(source, kind.MouseButtonPress, button=_MIDDLE)
            _attribute_mouse(source, kind.MouseMove, 150, button=_MIDDLE)
            assert not panel.value_drag.is_active
            _attribute_mouse(
                source, kind.MouseButtonRelease, 150, button=_MIDDLE
            )
    assert panel.selection.selected_names() == ("offset1N",)
    assert offset.singleStep() == 1
    assert offset.spin_box.value() == 0.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_value_drag_steps_per_row_and_unit(
    window: CtrlShpEditorWindow,
) -> None:
    """各行のStepを開始値に加え、異なる単位やロックされた対象を除く。"""
    _select_cubes(window)
    editor = window.editor
    panel = window.shape_attributes
    editor.set_values("arm", values={"geoOffsetX": -2, "geoOffsetY": 5})
    editor.set_values("hand", values={"geoOffsetX": 1, "geoOffsetY": 2})
    cmds.setAttr("armBDMainShape.geoOffsetY", lock=True)
    _events()
    x = panel.rows["geoOffsetX"].editor
    y = panel.rows["geoOffsetY"].editor
    assert isinstance(x, FloatValueStepSpinBox)
    assert isinstance(y, FloatValueStepSpinBox)
    x.setSingleStep(0.1)
    y.setSingleStep(0.5)
    _click_attribute(window, "geoOffsetX")
    for name in ("geoOffsetY", "geoRotateZ", "axisSwap", "axis1"):
        _click_attribute(window, name, _CTRL)
    names = panel.selection.selected_names()
    before = editor.get_values("arm", "hand", names=names)
    label = panel.rows["geoOffsetX"].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 途中でShiftを押した分だけ低感度にし、既存のStep設定を残す
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 20)
    assert (x.spin_box.value(), y.spin_box.value()) == (1.2, 3.0)
    _attribute_mouse(label, kind.MouseMove, 120, modifiers=_SHIFT)
    assert (x.spin_box.value(), y.spin_box.value()) == (1.3, 3.5)
    assert (x.singleStep(), y.singleStep()) == (0.1, 0.5)
    assert panel.selection.selected_names() == names
    after = editor.get_values("arm", "hand", names=names)
    assert after == {
        "arm": {**before["arm"], "geoOffsetX": -1.7},
        "hand": {**before["hand"], "geoOffsetX": 1.3, "geoOffsetY": 3.5},
    }
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 確定後は中間値を通らず、両方の本体を一括して復元する
    _attribute_mouse(label, kind.MouseButtonRelease, 120, modifiers=_SHIFT)
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == after


def test_shape_value_drag_ladder_across_steps(
    window: CtrlShpEditorWindow,
) -> None:
    """2行目のラダーで各行の異なるStepを切り替え、全本体を一度で確定する。"""
    _select_cubes(window)
    editor = window.editor
    panel = window.shape_attributes
    editor.set_values("hand", values={"geoOffsetY": 100})
    _events()
    names = ("geoOffsetX", "geoOffsetY", "geoRotateZ")
    x = panel.rows[names[0]].editor
    y = panel.rows[names[1]].editor
    assert isinstance(x, FloatValueStepSpinBox)
    assert isinstance(y, FloatValueStepSpinBox)
    x.setSingleStep(0.5)
    y.setSingleStep(1)
    settings = panel.step_profile.entries
    _click_attribute(window, names[0])
    _click_attribute(window, names[1], _CTRL)
    _click_attribute(window, names[2], _CTRL)
    before = editor.get_values("arm", "hand", names=names)
    label = panel.rows[names[1]].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 段を下げた後は0.1と0.05ずつ進み、縦移動では値を保つ
    popup = _start_ladder(window, label)
    assert popup.texts[3] == "1"
    assert popup.info.current_text == "100 cm"
    placement = popup.geometry()
    height = popup.row_rect(0).height()
    _attribute_mouse(label, kind.MouseMove, 30)
    assert y.spin_box.value() == 103
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, 30, height)
    # 縦移動中の横ぶれは値に加算せず、静止後の横移動にも持ち越さない
    _attribute_mouse(label, kind.MouseMove, 42, height)
    assert y.spin_box.value() == 103
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, 62, height)
    assert popup.geometry() == placement
    assert (x.spin_box.value(), y.spin_box.value()) == (1.6, 103.2)
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, 62, -height)
    assert popup.info.current_text == "103.2 cm"
    assert popup.info.result_text == "+3.2 cm"

    # 2段上げてShiftで100 px戻す。選択中の回転や個人設定は変更しない
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, -37, -height, modifiers=_SHIFT)
    assert y.spin_box.value() == 103.2
    _attribute_mouse(label, kind.MouseMove, -38, -height, modifiers=_SHIFT)
    assert popup.info.current_text == "93.2 cm"
    assert popup.info.result_text == "-6.8 cm"
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _attribute_mouse(
        label, kind.MouseButtonRelease, -38, -height, modifiers=_SHIFT
    )
    assert not popup.isVisible() and not popup.info.isVisible()
    assert panel.selection.selected_names() == names
    assert panel.step_profile.entries == settings
    assert (x.singleStep(), y.singleStep()) == (0.5, 1)
    after = editor.get_values("arm", "hand", names=names)
    assert after == {
        "arm": {"geoOffsetX": -3.4, "geoOffsetY": -6.8, "geoRotateZ": 0},
        "hand": {"geoOffsetX": -3.4, "geoOffsetY": 93.2, "geoRotateZ": 0},
    }
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == after


@pytest.mark.parametrize("unit", ("deg", "rad"))
def test_shape_value_drag_angle_ladder_cancel(
    window: CtrlShpEditorWindow, unit: str
) -> None:
    """角度の追加段から15度へ移動し、下端に達した別の行もEscで戻す。"""
    _select_cubes(window)
    panel = window.shape_attributes
    original = str(cmds.currentUnit(query=True, angle=True))
    try:
        cmds.currentUnit(angle=unit)
        _events()
        x = panel.rows["geoRotateX"].editor
        y = panel.rows["geoRotateY"].editor
        assert isinstance(x, FloatValueStepSpinBox)
        assert isinstance(y, FloatValueStepSpinBox)
        first, second = (1.0, 20.0) if unit == "deg" else (0.01, 0.4)
        x.setSingleStep(first)
        y.setSingleStep(second)
        _click_attribute(window, "geoRotateX")
        _click_attribute(window, "geoRotateY", _CTRL)
        label = panel.rows["geoRotateY"].name_label
        names = panel.selection.selected_names()
        before = window.editor.get_values("arm", "hand", names=names)
        cmds.flushUndo()
        popup = _start_ladder(window, label)
        assert len(popup.texts) == 10
        assert popup.texts[6] == f"{second:g}"
        height = popup.row_rect(0).height()
        wait_ladder_unlock()
        _attribute_mouse(label, qt.QEvent.Type.MouseMove, 6, height)
        assert popup.info.current_text == f"0 {unit}"
        wait_ladder_unlock()
        _attribute_mouse(label, qt.QEvent.Type.MouseMove, 16, height)
        result = "+15 deg" if unit == "deg" else "+0.261799 rad"
        assert popup.info.result_text == result
        values = window.editor.get_values("arm", "hand", names=names)
        for attrs in values.values():
            expected = first if unit == "deg" else degrees(first)
            assert abs(attrs["geoRotateX"] - expected) < 1e-8
            assert abs(attrs["geoRotateY"] - 15) < 1e-8

        # 解放後も取消済みの値を確定せず、開始時のStepで再開できる
        _press(label, qt.Qt.Key.Key_Escape)
        _attribute_mouse(label, qt.QEvent.Type.MouseButtonRelease, 16, height)
        assert not popup.isVisible() and not popup.info.isVisible()
        assert (x.singleStep(), y.singleStep()) == (first, second)
        assert window.editor.get_values("arm", "hand", names=names) == before
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        assert cmds.undoInfo(query=True, redoQueueEmpty=True)
    finally:
        cmds.currentUnit(angle=original)
        _events()


def test_shape_value_drag_in_display_units(
    window: CtrlShpEditorWindow,
) -> None:
    """距離のStepを表示単位で加算し、開始値の異なる本体へ反映する。"""
    _select_cubes(window)
    window.editor.set_values("hand", values={"offset1P": 100})
    window.editor.set_values("arm", values={"offset1P": 200})
    original = str(cmds.currentUnit(query=True, linear=True))
    try:
        cmds.currentUnit(linear="m")
        _events()
        offset = _offset_editor(window)
        offset.setSingleStep(0.25)
        label = window.shape_attributes.rows["offset1P"].name_label
        kind = qt.QEvent.Type
        cmds.flushUndo()

        # どちらの本体も0.5 m減らし、公開APIの値はcmで確認する
        _attribute_mouse(label, kind.MouseButtonPress)
        _attribute_mouse(label, kind.MouseMove, -20)
        assert offset.spin_box.value() == 0.5
        assert cmds.getAttr("armBDMainShape.offset1P") == 1.5
        _attribute_mouse(label, kind.MouseButtonRelease, -20)
        assert window.editor.get_values("arm", "hand", names="offset1P") == {
            "arm": {"offset1P": 150},
            "hand": {"offset1P": 50},
        }
        cmds.undo()
        _events()
        assert cmds.getAttr("armBDMainShape.offset1P") == 2
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    finally:
        cmds.currentUnit(linear=original)
        _events()


@pytest.mark.parametrize("source", ("wide", "guideLine"))
def test_wide_and_guide_line_drag_is_one_edit(
    window: CtrlShpEditorWindow, source: str
) -> None:
    """どちらから開始しても、WideとGuide Lineの同時変更を一度で戻せる。"""
    window.editor.add_controllers("hand")
    window.editor.set_shape("hand", shape_type="Line")
    window.editor.set_values(
        "hand", values={"wide": True, "wideWidth": 0.5, "guideLine": True}
    )
    cmds.select("hand", replace=True)
    window.refresh()
    _events()
    panel = window.shape_attributes
    _click_attribute(window, "wide")
    _click_attribute(window, "guideLine", _CTRL)
    label = panel.rows[source].name_label
    guide = panel.rows["guideLine"].editor
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 仮反映を中央で一度戻しても、解放までは操作元を失わない
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, -20)
    assert panel.value_drag.is_active and guide.isEnabled()
    assert not cmds.getAttr("handBDMainShape.wide")
    _attribute_mouse(label, kind.MouseMove)
    assert panel.value_drag.is_active and guide.isEnabled()
    assert cmds.getAttr("handBDMainShape.wide")
    assert cmds.getAttr("handBDMainShape.guideLine")
    _attribute_mouse(label, kind.MouseButtonRelease, -20)
    assert not guide.isEnabled()
    assert not cmds.getAttr("handBDMainShape.wide")
    assert not cmds.getAttr("handBDMainShape.guideLine")
    cmds.undo()
    _events()
    assert guide.isEnabled() and cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr("handBDMainShape.wide")
    assert cmds.getAttr("handBDMainShape.guideLine")
    cmds.redo()
    _events()
    assert not guide.isEnabled()
    assert not cmds.getAttr("handBDMainShape.wide")
    assert not cmds.getAttr("handBDMainShape.guideLine")


@pytest.mark.parametrize("color", (False, True))
def test_drag_cancel_when_other_selected_row_disabled(
    window: CtrlShpEditorWindow, color: bool
) -> None:
    """外部変更で操作元以外の区画が無効になれば、両方の仮反映を戻す。"""
    _select_cubes(window)
    if color:
        _show_color_tab(window)
        panel = window.color_attributes
        source, other = "overrideEnabled", "overrideRGBColors"
        condition, value = "overrideDisplayType", 1
    else:
        panel = window.shape_attributes
        source, other = "guideLine", "offsetLine"
        condition, value = "geoOffsetX", 0
        _set_scalar("handBDMainShape.geoOffsetX", 1.0)
        _events()
    _click_attribute(window, source)
    _click_attribute(window, other, _CTRL)
    label = panel.rows[source].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    before = window.editor.capture_settings("arm", "hand")
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 20)
    assert panel.value_drag.is_active
    assert cmds.getAttr("handBDMainShape." + other)
    _set_scalar("handBDMainShape." + condition, value)
    _events()
    assert label.isEnabled() and not panel.rows[other].editor.isEnabled()
    _attribute_mouse(label, kind.MouseButtonRelease, 20)

    # 操作中に外部から変更した属性だけが履歴に残る
    assert cmds.getAttr("handBDMainShape." + condition) == value
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert window.editor.capture_settings("arm", "hand") == before


def test_shape_value_drag_bool_hides_selected_details(
    window: CtrlShpEditorWindow,
) -> None:
    """Boolの横ドラッグで詳細が隠れても操作を続け、確定後に選択を整理する。"""
    _select_cubes(window)
    window.editor.set_values("hand", values={"wide": True, "wideWidth": 2})
    _events()
    panel = window.shape_attributes
    _click_attribute(window, "wide")
    _click_attribute(window, "wideWidth", _CTRL)
    label = panel.rows["wide"].name_label
    width = panel.rows["wideWidth"]
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 左に動かして詳細を隠し、中央に戻して各本体の開始値を復元する
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, -10)
    assert panel.value_drag.is_active and width.isHidden()
    assert width.binding.is_disposed
    _attribute_mouse(label, kind.MouseMove, 0)
    assert panel.value_drag.is_active and width.isVisible()
    assert not cmds.getAttr("armBDMainShape.wide")
    assert cmds.getAttr("handBDMainShape.wide")

    # OFFで確定しても詳細値を残し、UndoとRedoで表示を切り替える
    _attribute_mouse(label, kind.MouseButtonRelease, -10)
    assert width.isHidden()
    assert panel.selection.selected_names() == ("wide",)
    assert not cmds.getAttr("handBDMainShape.wide")
    assert cmds.getAttr("handBDMainShape.wideWidth") == 2
    cmds.undo()
    _events()
    assert width.isVisible()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert width.isHidden() and width.binding.is_disposed


def test_shape_value_drag_enum_moves_from_each_start(
    window: CtrlShpEditorWindow,
) -> None:
    """異なる定義のEnumを各開始項目から動かし、代表行の末尾でも他の行を進める。"""
    _select_cubes(window)
    editor = window.editor
    panel = window.shape_attributes
    editor.set_values("arm", values={"axis1": 4})
    editor.set_values("hand", values={"part": True, "axis1": 1})
    _events()
    _click_attribute(window, "axis1")
    _click_attribute(window, "partType", _CTRL)
    _click_attribute(window, "axisSwap", _CTRL)
    names = panel.selection.selected_names()
    before = editor.get_values("arm", "hand", names=names)
    label = panel.rows["partType"].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 全2項目のpartTypeが末尾になっても、axis1は本体別に移動を続ける
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 10)
    detail = panel.rows["partMainSize"]
    assert detail.isVisible() and panel.value_drag.is_active
    _attribute_mouse(label, kind.MouseMove, 30)
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"axis1": 5, "partType": 1, "axisSwap": False},
        "hand": {"axis1": 4, "partType": 1, "axisSwap": False},
    }
    _attribute_mouse(label, kind.MouseMove, -20)
    assert detail.isHidden() and panel.value_drag.is_active
    assert cmds.getAttr("armBDMainShape.axis1") == 2
    assert cmds.getAttr("handBDMainShape.axis1") == 0
    _attribute_mouse(label, kind.MouseButtonRelease, 10)
    assert detail.isVisible()
    assert panel.selection.selected_names() == names
    cmds.undo()
    _events()
    assert detail.isHidden()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_multiplier_drag_from_each_value_is_one_undo(
    window: CtrlShpEditorWindow,
) -> None:
    """角度から感度を切り替え、距離やスケールにも同じ累積倍率を適用する。"""
    _select_cubes(window)
    editor = window.editor
    panel = window.shape_attributes
    editor.set_values(
        "arm", values={"geoOffsetX": 1.23456789, "geoRotateY": 30}
    )
    editor.set_values(
        "hand", values={"geoOffsetX": -3.5, "geoRotateY": -45, "geoScaleZ": 2}
    )
    _click_attribute(window, "geoOffsetX")
    for name in ("geoRotateY", "geoScaleZ", "axis1", "axisSwap"):
        _click_attribute(window, name, _CTRL)
    names = panel.selection.selected_names()
    before = editor.get_values("arm", "hand", names=names)
    row = panel.rows["geoRotateY"]
    assert isinstance(row.editor, FloatValueStepSpinBox)
    step = row.editor.singleStep()
    label = row.name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 2番目に選んだ角度の現在値を表示し、縦移動だけでは倍率を変えない
    popup = _start_ladder(window, label, button=_MIDDLE)
    assert popup.texts == ("×100", "×10", "×2")
    assert popup.info.current_text == "-45 deg"
    assert popup.info.result_text == "×1.000"
    placement = popup.geometry()
    height = popup.row_rect(0).height()
    current = before
    trajectory = (
        (-150, 0, 0.5),
        (150, 0, 2),
        (150, -height, 2),
        (300, -height, 20),
        (300, 0, 20),
        (150, 0, 10),
    )
    for index, (dx, dy, factor) in enumerate(trajectory):
        # 左右の往復の後は、縦・横を交互に操作する
        if index >= 2:
            wait_ladder_unlock()
        _attribute_mouse(label, kind.MouseMove, dx, dy, button=_MIDDLE)
        assert popup.geometry() == placement
        current = editor.get_values("arm", "hand", names=names)
        for ctrl in ("arm", "hand"):
            for name in ("geoOffsetX", "geoRotateY", "geoScaleZ"):
                expected = before[ctrl][name] * factor
                assert abs(current[ctrl][name] - expected) < 1e-8
            for name in ("axis1", "axisSwap"):
                assert current[ctrl][name] == before[ctrl][name]
        assert row.editor.spin_box.value() == -45 * factor
        assert popup.info.current_text == f"{-45 * factor:g} deg"
        assert popup.info.result_text == f"×{factor:.3f}"
        assert panel.selection.selected_names() == names
        _assert_synced(window, "arm", "hand")

    # 中間値をUndo履歴に残さず、開始値と最終値の間だけを往復する
    _attribute_mouse(label, kind.MouseButtonRelease, 150, button=_MIDDLE)
    assert not popup.isVisible() and not popup.info.isVisible()
    assert row.editor.singleStep() == step
    assert editor.get_values("arm", "hand", names=names) == current
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", "hand", names=names) == before
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == current


def test_shape_multiplier_drag_ladder_round_trip(
    window: CtrlShpEditorWindow,
) -> None:
    """最上段の通常・微調整で往復し、解放してもUndo履歴を増やさない。"""
    _select_cubes(window)
    row = window.shape_attributes.rows["offset1P"]
    label = row.name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    popup = _start_ladder(window, label, button=_MIDDLE)
    dy = -2 * popup.row_rect(0).height()
    assert popup.info.direction is None
    _attribute_mouse(label, kind.MouseMove, 8, dy, button=_MIDDLE)
    assert popup.info.result_text == "×1.000"
    _attribute_mouse(label, kind.MouseMove, 0, dy, button=_MIDDLE)
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, 150, dy, button=_MIDDLE)
    assert popup.info.current_text == "50 cm"
    assert popup.info.result_text == "×100.000"
    _attribute_mouse(label, kind.MouseMove, 0, dy, button=_MIDDLE)
    assert popup.info.current_text == "0.5 cm"
    assert popup.info.result_text == "×1.000"

    # Shift中は750 pxで100倍の平方根となる10倍まで進む
    for dx, factor in ((750, 10), (0, 1)):
        _attribute_mouse(
            label, kind.MouseMove, dx, dy, button=_MIDDLE, modifiers=_SHIFT
        )
        assert popup.info.result_text == f"×{factor:.3f}"
        for node in ("arm", "hand"):
            assert cmds.getAttr(node + "BDMainShape.offset1P") == 0.5 * factor
    _attribute_mouse(label, kind.MouseButtonRelease, 0, dy, button=_MIDDLE)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.undoInfo(query=True, redoQueueEmpty=True)


@pytest.mark.parametrize(("button", "dx"), [(_LEFT, 10), (_MIDDLE, 150)])
@pytest.mark.parametrize(
    "stop", ["esc", "origin", "tab", "selection", "close", "dispose"]
)
def test_shape_value_drag_restore_without_history(
    window: CtrlShpEditorWindow, stop: str, button: qt.Qt.MouseButton, dx: int
) -> None:
    """未選択の行だけを変更し、取消や対象の変更後に古い値を確定しない。"""
    _select_cubes(window)
    _offset_editor(window).setSingleStep(0.5)
    _click_attribute(window, "offset1N")
    spin = _offset_editor(window).spin_box
    label = window.shape_attributes.rows["offset1P"].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    _attribute_mouse(label, kind.MouseButtonPress, button=button)
    _attribute_mouse(label, kind.MouseMove, dx, button=button)
    assert spin.value() == 1
    assert cmds.getAttr("armBDMainShape.offset1P") == 1
    assert cmds.getAttr("armBDMainShape.offset1N") == 0.5
    assert window.shape_attributes.selection.selected_names() == ("offset1N",)

    # 代表を変えずに選択数だけ変えた場合も、元の二つの本体を復元する
    if stop == "selection":
        cmds.select("hand", replace=True)
        _events()
        _assert_synced(window, "hand")
    elif stop == "close":
        window.dock_closed.emit()
    elif stop == "dispose":
        window.dock_about_to_dispose.emit()
    elif stop == "tab":
        _show_draw_tab(window)
    elif stop == "esc":
        _press(spin, qt.Qt.Key.Key_Escape)
    if qt.isValid(label):
        _attribute_mouse(
            label,
            kind.MouseButtonRelease,
            0 if stop == "origin" else dx,
            button=button,
        )
    for ctrl in ("arm", "hand"):
        assert cmds.getAttr(ctrl + "BDMainShape.offset1P") == 0.5
    if stop != "selection":
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
        assert cmds.undoInfo(query=True, redoQueueEmpty=True)


@pytest.mark.parametrize("button", [_LEFT, _MIDDLE])
def test_value_drag_respects_external_change(
    window: CtrlShpEditorWindow, button: qt.Qt.MouseButton
) -> None:
    """解放直前に別の操作が値を変えた場合、上書きせず他の仮反映を戻す。"""
    _select_cubes(window)
    spin = _offset_editor(window).spin_box
    label = window.shape_attributes.rows["offset1P"].name_label
    kind = qt.QEvent.Type
    _attribute_mouse(label, kind.MouseButtonPress, button=button)
    _attribute_mouse(label, kind.MouseMove, 150, button=button)
    assert spin.value() != 0.5
    _set_scalar("armBDMainShape.offset1P", 7.0)
    cmds.flushUndo()
    _attribute_mouse(label, kind.MouseButtonRelease, 150, button=button)
    assert cmds.getAttr("armBDMainShape.offset1P") == 7
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    assert spin.value() == 0.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize(("button", "dx"), [(_LEFT, 10), (_MIDDLE, 150)])
@pytest.mark.parametrize("export", [False, True])
def test_value_drag_cancel_before_file_write(
    window: CtrlShpEditorWindow,
    tmp_path: Path,
    export: bool,
    button: qt.Qt.MouseButton,
    dx: int,
) -> None:
    """保存・書き出し時は未確定の編集を取り消し、ファイルにも開始値を残す。"""
    _select_cubes(window)
    file = cast(Callable[..., str], cmds.file)
    path = str(tmp_path / "preview.ma")
    _offset_editor(window).setSingleStep(0.5)
    label = window.shape_attributes.rows["offset1P"].name_label
    _attribute_mouse(label, qt.QEvent.Type.MouseButtonPress, button=button)
    _attribute_mouse(label, qt.QEvent.Type.MouseMove, dx, button=button)
    assert cmds.getAttr("armBDMainShape.offset1P") == 1.0
    if export:
        file(path, type="mayaAscii", exportAll=True, force=True)
    else:
        file(rename=path)
        file(type="mayaAscii", save=True, force=True)
    assert not window.shape_attributes.value_drag.is_active
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5
    file(path, open=True, force=True)
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5


def test_shape_attribute_actions_match_types_and_remove_hidden_rows(
    window: CtrlShpEditorWindow,
) -> None:
    """異なる型の選択を保ち、同じ定義のenumだけを連動させる。"""
    _select_cubes(window)
    panel = window.shape_attributes
    _click_attribute(window, "axis1")
    _click_attribute(window, "offset1P", _SHIFT)
    names = ("axis1", "axis2", "axisSwap", "offset1P")
    assert panel.selection.selected_names() == names
    axis = panel.rows["axis1"].editor
    assert isinstance(axis, EnumComboBox)
    axis.setCurrentIndex(4)
    _events()
    for node in ("arm", "hand"):
        values = window.editor.get_values(node, names=names)[node]
        assert values == {
            "axis1": 4,
            "axis2": 4,
            "axisSwap": False,
            "offset1P": 0.5,
        }

    # 折りたたんだ部分を選択から外し、親の変更時は全選択を解除する
    panel.groups["Axis"].set_expanded(False)
    _events()
    assert panel.selection.selected_names() == ("offset1P",)
    cmds.select("hand", replace=True)
    _events()
    assert panel.selection.selected_names() == ()


def test_shape_attribute_actions_align_each_unrounded_value(
    window: CtrlShpEditorWindow,
) -> None:
    """選択した各行をそれぞれの代表の実値に揃え、一度のUndoで戻す。"""
    _select_cubes(window)
    panel = window.shape_attributes
    editor = window.editor
    values = {"offset1P": 1.23456789, "offset3N": 2.34567891}
    editor.set_values("hand", values=values)
    _events()
    _click_attribute(window, "offset1P")
    _click_attribute(window, "offset3N", _CTRL)
    menu = panel.create_row_menu("offset1P")
    assert panel.selection.selected_names() == tuple(values)
    align = _attribute_action(menu, "表示されている値に揃える")
    assert align.isEnabled()
    cmds.flushUndo()
    align.trigger()
    _events()
    assert editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", names=values)["arm"] == {
        "offset1P": 0.5,
        "offset3N": 0.5,
    }


def test_shape_attribute_actions_negate_across_units(
    window: CtrlShpEditorWindow,
) -> None:
    """距離・角度・倍率の各実値を反転し、ロック・範囲外・真偽値は維持する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    editor = window.editor
    editor.set_values("arm", "hand", values={"wide": True, "wideWidth": 2})
    editor.set_values(
        "arm", values={"geoOffsetX": 3, "geoRotateY": -45, "geoScaleZ": 1.5}
    )
    editor.set_values(
        "hand", values={"geoOffsetX": 4, "geoRotateY": 90, "geoScaleZ": -2}
    )
    cmds.setAttr("handBDMainShape.geoOffsetX", lock=True)
    _events()
    names = ("geoOffsetX", "geoRotateY", "geoScaleZ", "wideWidth", "wide")
    before = editor.get_values("arm", "hand", names=names)

    # 代表の距離はロック中でも、もう一方に適用できるので操作を有効にする
    _click_attribute(window, "geoOffsetX")
    menu = panel.create_row_menu("geoOffsetX")
    labels = [item.text() for item in menu.actions()]
    index = labels.index("表示されている値に揃える")
    assert labels[index + 1 : index + 3] == [
        "正負を反転する",
        "初期値に戻す",
    ]
    assert _attribute_action(menu, "正負を反転する").isEnabled()

    # 負の倍率を明示した場合は幅が範囲外になるため全件を中止する
    for name in names[1:]:
        _click_attribute(window, name, _CTRL)
    rotation = panel.rows["geoRotateY"].editor
    assert isinstance(rotation, FloatValueStepSpinBox)
    cmds.flushUndo()
    _type_attribute(rotation.spin_box, "*=-1")
    _press(rotation.spin_box, qt.Qt.Key.Key_Return)
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 同じ選択でも、メニューからは反転可能な数値だけを1回のUndoで戻せる
    menu = panel.create_row_menu("geoRotateY")
    negate = _attribute_action(menu, "正負を反転する")
    assert negate.isEnabled()
    cmds.flushUndo()
    negate.trigger()
    _events()
    after = {
        "arm": {
            **before["arm"],
            "geoOffsetX": -3,
            "geoRotateY": 45,
            "geoScaleZ": -1.5,
        },
        "hand": {**before["hand"], "geoRotateY": -90, "geoScaleZ": 2},
    }
    assert editor.get_values("arm", "hand", names=names) == after
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", "hand", names=names) == before
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == after


def test_shape_attribute_actions_disable_negate_without_targets(
    window: CtrlShpEditorWindow,
) -> None:
    """反転できない属性だけの選択ではメニューを無効にし、履歴を増やさない。"""
    _select_cubes(window)
    panel = window.shape_attributes
    window.editor.set_values(
        "arm", "hand", values={"wide": True, "wideWidth": 2, "geoOffsetX": 3}
    )
    cmds.setAttr("armBDMainShape.geoOffsetX", lock=True)
    cmds.setAttr("handBDMainShape.geoOffsetX", lock=True)
    _events()
    cmds.flushUndo()

    # 各行を単独で右クリックし、範囲外、ロック、0、非数値を確認する
    for name in ("wideWidth", "geoOffsetX", "geoOffsetY", "axis1", "axisSwap"):
        menu = panel.create_row_menu(name)
        assert not _attribute_action(menu, "正負を反転する").isEnabled()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 接続可能な色成分でも、入力接続中の値は反転させない
    window.editor.set_values("hand", values={"overrideRGBColors": True})
    _set_scalar("arm.overrideColorR", 0.5)
    cmds.connectAttr("arm.overrideColorR", "handBDMainShape.overrideColorR")
    _show_color_tab(window)
    menu = window.color_attributes.create_row_menu("overrideColorR")
    assert not _attribute_action(menu, "正負を反転する").isEnabled()


def test_shape_attribute_actions_row_and_group_defaults(
    window: CtrlShpEditorWindow,
) -> None:
    """未選択行の右クリックは単独選択とし、見出しの初期化はその区画に限る。"""
    _select_cubes(window)
    panel = window.shape_attributes
    editor = window.editor
    values = {"axis1": 4, "axis2": 0, "axisSwap": True, "offset1P": 3}
    editor.set_values("arm", "hand", values=values)
    cmds.setAttr("armBDMainShape.axis2", lock=True)
    _events()
    _click_attribute(window, "axis1")
    menu = panel.create_row_menu("offset1P")
    assert panel.selection.selected_names() == ("offset1P",)
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    for node in ("arm", "hand"):
        assert editor.get_values(node, names=values)[node] == {
            **values,
            "offset1P": 0.5,
        }
    cmds.undo()
    _events()

    # 見出しからの一括初期化でも、ロックされた属性だけを除外する
    group_menu = panel.groups["Axis"].create_context_menu()
    _attribute_action(group_menu, "初期値に戻す").trigger()
    _events()
    expected = {"axis1": 0, "axis2": 2, "axisSwap": False, "offset1P": 3}
    assert editor.get_values("arm", "hand", names=values) == {
        "arm": {**expected, "axis2": 0},
        "hand": expected,
    }
    assert cmds.getAttr("armBDMainShape.axis2", lock=True)
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }


@pytest.mark.parametrize("change_controller", (True, False))
def test_shape_attribute_actions_ignore_stale_menu(
    window: CtrlShpEditorWindow, change_controller: bool
) -> None:
    """メニューを開いた後に代表や属性選択が変われば、古い操作を適用しない。"""
    _select_cubes(window)
    values = {"offset1P": 3, "offset1N": 4}
    window.editor.set_values("arm", "hand", values=values)
    _events()
    menu = window.shape_attributes.create_row_menu("offset1P")
    reset = _attribute_action(menu, "初期値に戻す")
    assert reset.isEnabled()
    if change_controller:
        cmds.select("arm", replace=True)
    else:
        _click_attribute(window, "offset1N")
    _events()
    if qt.isValid(reset):
        reset.trigger()
        _events()
    assert window.editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }


def test_shape_attribute_actions_share_and_reset_steps(
    window: CtrlShpEditorWindow,
) -> None:
    """選択中の距離欄だけでStepを共有し、値やUndoに触れずに初期化する。"""
    _select_cubes(window)
    panel = window.shape_attributes
    first = _offset_editor(window)
    second = panel.rows["offset1N"].editor
    other = panel.rows["offset2P"].editor
    assert isinstance(second, FloatValueStepSpinBox)
    assert isinstance(other, FloatValueStepSpinBox)
    cmds.flushUndo()
    _click_attribute(window, "axisSwap")
    _click_attribute(window, "offset1N", _SHIFT)
    first.step_spin_box.setValue(0.25)
    other.setSingleStep(0.1)
    assert first.singleStep() == second.singleStep() == 0.25
    assert len(panel.step_profile.entries) == 3

    def step_menu(name: str) -> qt.QMenu:
        """選択済みの属性行からStep設定だけを取り出す。"""
        menu = panel.create_row_menu(name)
        steps = _attribute_action(menu, "Step設定").menu()
        assert isinstance(steps, qt.QMenu)
        return steps

    # boolを含む選択でも数値行のStepをまとめて戻せる
    selected = "初期値に戻す: 選択属性"
    all_steps = "初期値に戻す: 全ての属性"
    _attribute_action(step_menu("axisSwap"), selected).trigger()
    assert first.singleStep() == second.singleStep() == 1
    assert other.singleStep() == 0.1
    assert not _attribute_action(step_menu("offset1P"), selected).isEnabled()
    panel.groups["Offset"].set_expanded(False)
    _attribute_action(step_menu("axisSwap"), all_steps).trigger()
    panel.groups["Offset"].set_expanded(True)
    assert other.singleStep() == 1
    assert not panel.step_profile.entries
    assert not _attribute_action(step_menu("axisSwap"), all_steps).isEnabled()
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_shape_attribute_actions_restore_steps_and_groups(
    window: CtrlShpEditorWindow,
) -> None:
    """行のない時点で設定を復元し、次に作る行へ展開状態とStepだけを渡す。"""
    _select_cubes(window)
    _click_attribute(window, "offset1P")
    _offset_editor(window).setSingleStep(0.125)
    window.shape_attributes.groups["Axis"].set_expanded(False)
    window.dock_closed.emit()

    reopened = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(reopened, True)
        reopened.dock_attached.emit()
        _events()
        panel = reopened.shape_attributes
        assert not panel.isVisible() and not panel.rows
        assert not panel.groups["Axis"].is_expanded()
        assert panel.groups["Offset"].is_expanded()
        reopened.editor.add_controllers("arm")
        cmds.select("arm", replace=True)
        reopened.refresh()
        _events()
        assert not panel.selection.selected_names()
        assert _offset_editor(reopened).singleStep() == 0.125
        _offset_editor(reopened).setSingleStep(1)
        assert not panel.step_profile.entries
    finally:
        reopened.dock_closed.emit()
        reopened.deleteLater()
        _events()


def _show_draw_tab(window: CtrlShpEditorWindow) -> None:
    """描画タブを開き、選択と入力欄の同期を待つ。"""
    window.tabs.setCurrentIndex(1)
    _events()


def test_draw_layout_and_wheel_settings(window: CtrlShpEditorWindow) -> None:
    """描画の2区画を登録順に表示し、全ての入力欄にホイール方針を渡す。"""
    window.wheel_menu.override_actions[True].trigger()
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    groups = tuple(
        group
        for group in ctrl_shp.attribute_groups("Cube")
        if group.category == "draw"
    )
    assert tuple(panel.groups) == ("Template", "Draw")
    assert len(panel.rows) == 11
    assert tuple(panel.rows) == tuple(
        attr.name for group in groups for attr in group.attributes
    )
    assert panel.horizontalScrollBar().maximum() == 0
    for group in groups:
        layout = panel.groups[group.name].content_widget.layout()
        assert isinstance(layout, qt.QVBoxLayout)
        for index, attr in enumerate(group.attributes):
            row = panel.rows[attr.name]
            assert layout.indexOf(row) == index and row.isVisible()
            assert row.editor.height() == maya_standard_control_height(row)
            if attr.attr_type == "bool":
                assert isinstance(row.editor, BoolCheckBox)

    rate = panel.rows["rateTmp"].editor
    transparency = panel.rows["transparency"].editor
    style = panel.rows["drawStyle"].editor
    width = panel.rows["drawWidth"].editor
    assert isinstance(rate, FloatSliderSpinBox)
    assert isinstance(transparency, FloatSliderSpinBox)
    assert isinstance(style, EnumComboBox) and style.currentText() == "Line"
    assert isinstance(width, FloatValueStepSpinBox)
    # 幅に余裕があるときも値欄の幅と補助欄の開始位置を揃える
    window.resize(900, 480)
    _events()
    assert rate.spin_box.width() == width.spin_box.width()
    assert transparency.slider.x() == width.step_spin_box.x()
    fields = (
        rate.spin_box,
        transparency.spin_box,
        style,
        width.spin_box,
        width.step_spin_box,
    )
    assert not any(field.wheel_requires_focus() for field in fields)
    window.wheel_menu.override_actions[None].trigger()
    assert all(field.wheel_requires_focus() for field in fields)


def test_draw_fill_hides_only_line_rows(window: CtrlShpEditorWindow) -> None:
    """Fillで線専用の行だけを隠し、選択から除外しても値とUndoを保つ。"""
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    rate = panel.rows["rateTmp"].editor
    invert = panel.rows["invertTmp"].editor
    width = panel.rows["drawWidth"].editor
    style = panel.rows["drawStyle"].editor
    assert isinstance(rate, FloatSliderSpinBox)
    assert isinstance(invert, BoolCheckBox)
    assert isinstance(width, FloatValueStepSpinBox)
    assert isinstance(style, EnumComboBox)
    rate.spin_box.setValue(0.25)
    invert.click()
    width.spin_box.setValue(3.5)
    _click_attribute(window, "transparency")
    hidden = {"rateTmp": 0.25, "invertTmp": True, "drawWidth": 3.5}
    for name in hidden:
        _click_attribute(window, name, _CTRL)
    assert set(panel.selection.selected_names()) == {*hidden, "transparency"}

    # タブ内の2区画をまたいで表示を即時に切り替える
    cmds.flushUndo()
    style.setCurrentIndex(style.findText("Fill"))
    assert {name for name, row in panel.rows.items() if row.isHidden()} == set(
        hidden
    )
    assert all(panel.rows[name].binding.is_disposed for name in hidden)
    assert panel.selection.selected_names() == ("transparency",)
    for node in ("arm", "hand"):
        assert cmds.getAttr(node + "BDMainShape.drawStyle") == 1
        assert window.editor.get_values(node, names=hidden)[node] == hidden
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert style.currentText() == "Line"
    assert all(panel.rows[name].isVisible() for name in hidden)
    assert all(not panel.rows[name].binding.is_disposed for name in hidden)
    assert rate.spin_box.value() == 0.25 and invert.isChecked()
    assert width.spin_box.value() == 3.5
    cmds.redo()
    _events()
    assert style.currentText() == "Fill"
    assert all(panel.rows[name].isHidden() for name in hidden)


def test_draw_folded_style_keeps_template_visibility(
    window: CtrlShpEditorWindow,
) -> None:
    """Drawを閉じても描画方式を監視し、Templateの行を最新値で表示する。"""
    _select_cubes(window)
    panel = window.draw_attributes
    panel.groups["Draw"].set_expanded(False)
    _set_scalar("handBDMainShape.drawStyle", 1)
    _show_draw_tab(window)
    style = panel.rows["drawStyle"].binding
    assert not style.is_disposed
    assert "drawWidth" not in panel.rows and "rateTmp" not in panel.rows
    assert "invertTmp" not in panel.rows

    # 折りたたんだ区画にある属性の外部変更で別の区画が更新される
    _set_scalar("handBDMainShape.rateTmp", 0.25)
    _set_scalar("handBDMainShape.drawStyle", 0)
    _events()
    assert panel.rows["drawStyle"].binding is style
    assert "drawWidth" not in panel.rows
    assert panel.rows["invertTmp"].isVisible()
    rate = panel.rows["rateTmp"].editor
    assert isinstance(rate, FloatSliderSpinBox)
    assert rate.isVisible() and rate.spin_box.value() == 0.25
    cmds.undo()
    _events()
    assert panel.rows["rateTmp"].binding.is_disposed and not rate.isVisible()
    assert panel.rows["invertTmp"].binding.is_disposed


def test_draw_style_watched_until_last_group_closes(
    window: CtrlShpEditorWindow,
) -> None:
    """描画の開閉4通りを通り、全閉で監視を外して新しい代表の方式で再開する。"""
    _select_cubes(window)
    panel = window.draw_attributes
    draw = panel.groups["Draw"]
    template = panel.groups["Template"]
    draw.set_expanded(False)
    template.set_expanded(False)
    _show_draw_tab(window)
    rows = panel.rows
    assert not rows

    # DrawだけをFillで開き、外部変更で線幅を追加する
    _set_scalar("handBDMainShape.drawStyle", 1)
    _events()
    assert not rows
    draw.set_expanded(True)
    _events()
    assert tuple(rows) == ("drawOnTop", "transparency", "drawStyle")
    assert _watched_names(rows) == set(rows)
    style = rows["drawStyle"].binding
    _set_scalar("handBDMainShape.drawStyle", 0)
    _events()
    assert rows["drawWidth"].isVisible() and len(rows) == 4

    # Templateを開いた後でDrawを閉じても、方式の監視は付け替えない
    template.set_expanded(True)
    _events()
    assert len(_watched_names(rows)) == 11
    assert rows["drawStyle"].binding is style
    draw.set_expanded(False)
    _events()
    visible = {name for name, row in rows.items() if row.isVisible()}
    assert len(visible) == 7 and "drawStyle" not in visible
    assert _watched_names(rows) == visible | {"drawStyle"}
    assert rows["drawStyle"].binding is style

    # 両方を閉じてから代表を変更し、Templateだけを開いて方式を取り直す
    template.set_expanded(False)
    _events()
    assert not _watched_names(rows)
    _set_scalar("armBDMainShape.drawStyle", 1)
    cmds.select("arm", replace=True)
    _events()
    assert panel.controller_names == ("arm",)
    assert not _watched_names(rows) and rows["drawStyle"].binding is style
    template.set_expanded(True)
    _events()
    linear = {"rateTmp", "invertTmp"}
    assert _watched_names(rows) == (visible - linear) | {"drawStyle"}
    assert all(not rows[name].isVisible() for name in linear)
    _set_scalar("armBDMainShape.drawStyle", 0)
    _events()
    assert all(rows[name].isVisible() for name in linear)
    assert _watched_names(rows) == visible | {"drawStyle"}


@pytest.mark.parametrize("locked", [False, True])
def test_draw_value_drag_ladder_applied_delta(
    window: CtrlShpEditorWindow, locked: bool
) -> None:
    """線幅の下限やロックを反映し、同時に選んだ透明度は固定刻みで動かす。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"drawWidth": 20, "transparency": 0.625})
    editor.set_values("hand", values={"drawWidth": 2, "transparency": 0.625})
    if locked:
        cmds.setAttr("handBDMainShape.drawWidth", lock=True)
    _show_draw_tab(window)
    panel = window.draw_attributes
    width = panel.rows["drawWidth"]
    slider = panel.rows["transparency"].editor
    assert isinstance(width.editor, FloatValueStepSpinBox)
    assert isinstance(slider, FloatSliderSpinBox)
    width.editor.setSingleStep(1)
    slider.spin_box.setSingleStep(0.125)
    _click_attribute(window, "transparency")
    _click_attribute(window, "drawWidth", _CTRL)
    names = ("drawWidth", "transparency")
    before = editor.get_values("arm", "hand", names=names)
    label = width.name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 線幅だけを10刻みに変更し、代表の実際の変化量を表示する
    popup = _start_ladder(window, label)
    height = popup.row_rect(0).height()
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, 6, -height)
    assert editor.get_values("arm", "hand", names=names) == before
    wait_ladder_unlock()
    _attribute_mouse(label, kind.MouseMove, -4, -height)
    assert popup.info.current_text == ("2" if locked else "1")
    assert popup.info.result_text == ("0" if locked else "-1")
    _attribute_mouse(label, kind.MouseButtonRelease, -4, -height)
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"drawWidth": 10, "transparency": 0.5},
        "hand": {"drawWidth": 2 if locked else 1, "transparency": 0.5},
    }
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_draw_value_drag_from_slider_keeps_fixed_steps(
    window: CtrlShpEditorWindow,
) -> None:
    """透明度から始めると、線幅を選択中でもラダーを使わず両方の刻みを保つ。"""
    _select_cubes(window)
    window.editor.set_values("arm", "hand", values={"transparency": 0.25})
    _show_draw_tab(window)
    rows = window.draw_attributes.rows
    width = rows["drawWidth"].editor
    slider = rows["transparency"].editor
    assert isinstance(width, FloatValueStepSpinBox)
    assert isinstance(slider, FloatSliderSpinBox)
    width.setSingleStep(2)
    slider.spin_box.setSingleStep(0.125)
    _click_attribute(window, "drawWidth")
    _click_attribute(window, "transparency", _CTRL)
    label = rows["transparency"].name_label
    kind = qt.QEvent.Type
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 10)
    _attribute_mouse(label, kind.MouseMove, 20, -50)
    assert window.findChild(ValueLadder) is None
    assert (width.spin_box.value(), slider.spin_box.value()) == (5, 0.5)
    _attribute_mouse(label, kind.MouseButtonRelease, 20, -50)


def test_draw_value_drag_survives_hidden_selected_rows(
    window: CtrlShpEditorWindow,
) -> None:
    """描画方式で選択中の線幅が隠れても、途中でドラッグを解除しない。"""
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    _click_attribute(window, "drawStyle")
    _click_attribute(window, "drawWidth", _CTRL)
    label = panel.rows["drawStyle"].name_label
    width = panel.rows["drawWidth"]
    kind = qt.QEvent.Type
    cmds.flushUndo()

    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 10)
    assert panel.value_drag.is_active and width.isHidden()
    _attribute_mouse(label, kind.MouseMove, 0)
    assert panel.value_drag.is_active and width.isVisible()
    _attribute_mouse(label, kind.MouseButtonRelease, 10)
    assert width.isHidden()
    assert panel.selection.selected_names() == ("drawStyle",)
    for node in ("arm", "hand"):
        assert cmds.getAttr(node + "BDMainShape.drawStyle") == 1
        assert cmds.getAttr(node + "BDMainShape.drawWidth") == 1
    cmds.undo()
    _events()
    assert width.isVisible()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_draw_line_representative_edits_fill_width(
    window: CtrlShpEditorWindow,
) -> None:
    """代表がLineなら、Fillの本体にも線幅を設定し、選択順と外部変更に追従する。"""
    _select_cubes(window)
    _set_scalar("armBDMainShape.drawStyle", 1)
    _show_draw_tab(window)
    panel = window.draw_attributes
    row = panel.rows["drawWidth"]
    width = row.editor
    assert row.isVisible() and isinstance(width, FloatValueStepSpinBox)
    width.spin_box.setValue(4)
    assert cmds.getAttr("armBDMainShape.drawStyle") == 1
    assert cmds.getAttr("armBDMainShape.drawWidth") == 4
    assert cmds.getAttr("handBDMainShape.drawWidth") == 4

    # 代表だけが変わっても非表示条件を再判定する
    cmds.select("hand", "arm", replace=True)
    _events()
    assert row.isHidden()
    _set_scalar("armBDMainShape.drawStyle", 0)
    _events()
    assert row.isVisible() and width.spin_box.value() == 4
    _assert_synced(window, "hand", "arm")


def test_draw_slider_fields_exclude_locked_plugs(
    window: CtrlShpEditorWindow,
) -> None:
    """代表がロック中なら他の本体だけに透明度を設定し、代表の値は保つ。"""
    _select_cubes(window)
    cmds.setAttr("handBDMainShape.transparency", lock=True)
    _show_draw_tab(window)
    row = window.draw_attributes.rows["transparency"]
    field = row.editor
    assert isinstance(field, FloatSliderSpinBox)
    assert row.input_indicator.input_state == "locked"
    assert field.spin_box.isEnabled() and field.slider.isEnabled()
    field.spin_box.setValue(0.5)
    _events()
    assert cmds.getAttr("armBDMainShape.transparency") == 0.5
    assert cmds.getAttr("handBDMainShape.transparency") == 0
    assert field.spin_box.value() == 0
    cmds.select("hand", replace=True)
    _events()
    assert not field.spin_box.isEnabled() and not field.slider.isEnabled()


@pytest.mark.parametrize("attribute", ["rateTmp", "transparency"])
def test_draw_slider_drag_is_one_undo(
    window: CtrlShpEditorWindow, attribute: str
) -> None:
    """ドラッグの途中値も両方に適用し、1回のUndoで元の異なる値へ戻す。"""
    _select_cubes(window)
    arm = f"armBDMainShape.{attribute}"
    hand = f"handBDMainShape.{attribute}"
    _set_scalar(arm, 0.125)
    _set_scalar(hand, 0.25)
    _show_draw_tab(window)
    editor = window.draw_attributes.rows[attribute].editor
    assert isinstance(editor, FloatSliderSpinBox)
    slider = editor.slider
    cmds.flushUndo()
    slider.sliderPressed.emit()
    slider.sliderReleased.emit()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 途中でMayaからの属性変更通知が届いても操作区間を分けない
    slider.sliderPressed.emit()
    for value in (0.5, 0.75):
        slider.setValue(round(slider.maximum() * value))
        _events()
        assert cmds.getAttr(arm) == cmds.getAttr(hand) == value
        assert editor.spin_box.value() == value
    slider.sliderReleased.emit()
    cmds.undo()
    _events()
    assert cmds.getAttr(arm) == 0.125 and cmds.getAttr(hand) == 0.25
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.spin_box.value() == 0.25
    cmds.redo()
    _events()
    assert cmds.getAttr(arm) == cmds.getAttr(hand) == 0.75
    assert slider.value() == round(slider.maximum() * 0.75)


def test_draw_slider_drag_with_locked_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """代表がロック中でも残りの対象へ連続入力し、除外警告は1回にまとめる。"""
    _select_cubes(window)
    _show_draw_tab(window)
    cmds.setAttr("handBDMainShape.transparency", lock=True)
    _events()
    field = window.draw_attributes.rows["transparency"].editor
    assert isinstance(field, FloatSliderSpinBox)
    slider = field.slider
    warnings: list[str] = []

    def record(message: str, kind: int, _data: object) -> None:
        """この属性の除外通知だけを数える。"""
        if (
            kind == om.MCommandMessage.kWarning
            and "hand.transparency" in message
        ):
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        cmds.flushUndo()
        slider.sliderPressed.emit()
        for value in (0.25, 0.5):
            slider.setValue(round(slider.maximum() * value))
            _events()
            assert slider.isEnabled() and field.spin_box.value() == 0
            assert cmds.getAttr("armBDMainShape.transparency") == value
            assert cmds.getAttr("handBDMainShape.transparency") == 0
        slider.sliderReleased.emit()
        assert len(warnings) == 1
        cmds.undo()
        _events()
        assert cmds.getAttr("armBDMainShape.transparency") == 0
        assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    finally:
        om.MMessage.removeCallback(callback)


def test_draw_slider_tab_switch_finishes_drag(
    window: CtrlShpEditorWindow,
) -> None:
    """押下中にタブを移っても次の入力を同じUndoに含めない。"""
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    editor = panel.rows["transparency"].editor
    assert isinstance(editor, FloatSliderSpinBox)
    cmds.flushUndo()
    editor.slider.sliderPressed.emit()
    editor.slider.setValue(editor.slider.maximum() // 2)
    window.tabs.setCurrentIndex(0)
    _events()
    _offset_editor(window).spin_box.setValue(2)
    cmds.undo()
    _events()
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    assert cmds.getAttr("handBDMainShape.transparency") == 0.5
    cmds.undo()
    _events()
    assert cmds.getAttr("handBDMainShape.transparency") == 0
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _show_draw_tab(window)
    assert editor.spin_box.value() == 0


def test_draw_slider_finishes_with_same_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """代表を保ったまま対象を減らしても、スライダーの押下とUndo区間を終える。"""
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    editor = panel.rows["transparency"].editor
    assert isinstance(editor, FloatSliderSpinBox)
    slider = editor.slider
    slider.setSliderDown(True)
    slider.setValue(slider.maximum() // 2)
    assert panel.slider_edit.is_editing
    cmds.select("hand", replace=True)
    _events()
    assert not panel.slider_edit.is_editing
    assert not slider.isSliderDown()

    # 新しい対象だけを編集し、最初のドラッグ結果まで1回で戻せる
    editor.spin_box.setValue(0.25)
    _events()
    assert cmds.getAttr("armBDMainShape.transparency") == 0.5
    assert cmds.getAttr("handBDMainShape.transparency") == 0.25
    cmds.undo()
    _events()
    assert editor.spin_box.value() == 0.5
    assert cmds.getAttr("handBDMainShape.transparency") == 0.5


def test_draw_arithmetic_range_and_lock(
    window: CtrlShpEditorWindow,
) -> None:
    """範囲超過時は全件を中止し、該当属性をロックすると残りだけを変更する。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"transparency": 0.25, "drawWidth": 2})
    editor.set_values("hand", values={"transparency": 0.75, "drawWidth": 3})
    _show_draw_tab(window)
    _click_attribute(window, "transparency")
    _click_attribute(window, "drawWidth", _CTRL)
    field = window.draw_attributes.rows["transparency"].editor
    assert isinstance(field, FloatSliderSpinBox)
    spin = field.spin_box
    names = ("transparency", "drawWidth")
    before = editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()
    _type_attribute(spin, "*=2")
    _press(spin, qt.Qt.Key.Key_Return)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", "hand", names=names) == before

    # ロックされた代表の透明度を表示しつつ、変更可能な3件に適用する
    cmds.setAttr("handBDMainShape.transparency", lock=True)
    _events()
    _type_attribute(spin, "*=2")
    _press(spin, qt.Qt.Key.Key_Return)
    assert spin.value() == 0.75
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"transparency": 0.5, "drawWidth": 4},
        "hand": {"transparency": 0.75, "drawWidth": 6},
    }


@pytest.mark.parametrize("source", ["drawWidth", "transparency"])
def test_draw_multiplier_drag_limits_all_editable_values(
    window: CtrlShpEditorWindow, source: str
) -> None:
    """線幅からのラダーと透明度からの通常操作で、共通倍率の制限を照合する。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"transparency": 0.5, "drawWidth": 2})
    editor.set_values("hand", values={"transparency": 1, "drawWidth": 3})
    cmds.setAttr("handBDMainShape.transparency", lock=True)
    _show_draw_tab(window)
    _click_attribute(window, "transparency")
    _click_attribute(window, "drawWidth", _CTRL)
    field = window.draw_attributes.rows["transparency"].editor
    assert isinstance(field, FloatSliderSpinBox)
    names = ("transparency", "drawWidth")
    before = editor.get_values("arm", "hand", names=names)
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 代表の透明度はロック中。armの線幅と透明度で倍率を0.5～2倍に抑える
    label = window.draw_attributes.rows[source].name_label
    if source == "drawWidth":
        popup = _start_ladder(window, label, button=_MIDDLE)
        dy = -popup.row_rect(0).height()
        _attribute_mouse(label, kind.MouseMove, 0, dy, button=_MIDDLE)
        wait_ladder_unlock()
        _attribute_mouse(label, kind.MouseMove, -150, dy, button=_MIDDLE)
        assert popup.info.current_text == "1.5"
        assert popup.info.result_text == "×0.500"
        _attribute_mouse(label, kind.MouseMove, 300, dy, button=_MIDDLE)
        assert popup.info.current_text == "6"
        assert popup.info.result_text == "×2.000"
    else:
        _attribute_mouse(label, kind.MouseButtonPress, button=_MIDDLE)
        _attribute_mouse(label, kind.MouseMove, 300, button=_MIDDLE)
        assert window.findChild(ValueLadder) is None
    assert editor.get_values("arm", "hand", names=names) == {
        "arm": {"transparency": 1, "drawWidth": 4},
        "hand": {"transparency": 1, "drawWidth": 6},
    }
    _attribute_mouse(label, kind.MouseButtonRelease, 300, button=_MIDDLE)
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", "hand", names=names) == before


def test_draw_slider_rejects_out_of_range_group(
    window: CtrlShpEditorWindow,
) -> None:
    """同型の線幅も選択中なら範囲外の一括入力を全て取り消し、履歴を残さない。"""
    _select_cubes(window)
    _show_draw_tab(window)
    panel = window.draw_attributes
    _click_attribute(window, "drawWidth")
    _click_attribute(window, "transparency", _CTRL)
    editor = panel.rows["transparency"].editor
    assert isinstance(editor, FloatSliderSpinBox)
    cmds.flushUndo()
    editor.slider.sliderPressed.emit()
    editor.slider.setValue(editor.slider.maximum() // 2)
    editor.slider.sliderReleased.emit()
    _events()
    assert not panel.slider_edit.is_editing
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.spin_box.value() == 0
    for node in ("arm", "hand"):
        assert cmds.getAttr(node + "BDMainShape.transparency") == 0
        assert cmds.getAttr(node + "BDMainShape.drawWidth") == 1


def test_draw_group_reset_includes_hidden_attributes(
    window: CtrlShpEditorWindow,
) -> None:
    """Fillでの見出し初期化は他の区画に触れず、隠れた属性もまとめて戻す。"""
    _select_cubes(window)
    values = {
        "rateTmp": 0.25,
        "invertTmp": True,
        "drawStyle": 1,
        "drawWidth": 3,
    }
    window.editor.set_values("arm", "hand", values=values)
    _show_draw_tab(window)
    panel = window.draw_attributes
    assert "rateTmp" not in panel.rows
    menu = panel.groups["Template"].create_context_menu()
    cmds.flushUndo()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    reset = {**values, "rateTmp": 0.7, "invertTmp": False}
    assert window.editor.get_values("arm", "hand", names=values) == {
        "arm": reset,
        "hand": reset,
    }
    assert "drawWidth" not in panel.rows
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert window.editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }


def test_draw_rows_respect_target_and_tab_changes(
    window: CtrlShpEditorWindow,
) -> None:
    """一括入力は表示中の描画行に限り、末尾の本体がなくなれば監視を解除する。"""
    _select_cubes(window)
    _click_attribute(window, "axisSwap")
    _show_draw_tab(window)
    panel = window.draw_attributes
    _click_attribute(window, "bodyTmp")
    _click_attribute(window, "drawOnTop", _CTRL)
    body = panel.rows["bodyTmp"].editor
    assert isinstance(body, BoolCheckBox)
    body.click()
    _events()
    for node in ("arm", "hand"):
        assert cmds.getAttr(node + "BDMainShape.bodyTmp")
        assert cmds.getAttr(node + "BDMainShape.drawOnTop")
        assert not cmds.getAttr(node + "BDMainShape.axisSwap")

    # 末尾に本体がない間は形状に移り、変形版ができたら描画に復帰する
    bindings = [row.binding for row in panel.rows.values()]
    cmds.delete("handBDMainShape")
    _events()
    assert not panel.isVisible() and not panel.controller_names
    assert all(binding.is_disposed for binding in bindings)
    assert window.tabs.currentIndex() == 0
    cmds.createNode("bdCtrlShp_DeformableCube", parent="hand", skipSelect=True)
    _events()
    assert window.tabs.currentIndex() == 1
    assert panel.isVisible() and panel.controller_names == ("arm", "hand")
    assert not panel.selection.selected_names()
    cmds.select("arm", replace=True)
    _events()
    assert panel.isVisible() and panel.controller_names == ("arm",)
    assert not panel.selection.selected_names()


def test_draw_restore_groups_and_reset_shared_steps(
    window: CtrlShpEditorWindow,
) -> None:
    """再起動時に各タブの開閉状態とStepを復元し、全初期化を反映する。"""
    _select_cubes(window)
    _offset_editor(window).setSingleStep(0.125)
    _show_draw_tab(window)
    panel = window.draw_attributes
    panel.groups["Template"].set_expanded(False)
    width = panel.rows["drawWidth"].editor
    assert isinstance(width, FloatValueStepSpinBox)
    width.setSingleStep(0.5)
    _show_color_tab(window)
    window.color_attributes.groups["Joint"].set_expanded(False)
    window.color_attributes.groups["DrawOverride"].set_expanded(False)
    window.dock_closed.emit()

    reopened = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(reopened, True)
        reopened.dock_attached.emit()
        reopened.editor.add_controllers("arm")
        cmds.select("arm", replace=True)
        reopened.refresh()
        reopened.tabs.setCurrentIndex(0)
        _events()
        assert _offset_editor(reopened).singleStep() == 0.125
        _show_draw_tab(reopened)
        panel = reopened.draw_attributes
        assert not panel.groups["Template"].is_expanded()
        assert panel.groups["Draw"].is_expanded()
        width = panel.rows["drawWidth"].editor
        assert isinstance(width, FloatValueStepSpinBox)
        assert width.singleStep() == 0.5

        # 表示タブ外に保存されたStepも初期値に戻す
        menu = panel.create_row_menu("drawWidth")
        steps = _attribute_action(menu, "Step設定").menu()
        assert isinstance(steps, qt.QMenu)
        _attribute_action(steps, "初期値に戻す: 全ての属性").trigger()
        assert width.singleStep() == 1
        reopened.tabs.setCurrentIndex(0)
        _events()
        assert _offset_editor(reopened).singleStep() == 1

        # 代表がtransformの間はDraw Overrideの開閉だけを反映する
        _show_color_tab(reopened)
        color = reopened.color_attributes
        group = color.groups["DrawOverride"]
        assert not group.is_expanded() and not color.rows
        group.set_expanded(True)
        _events()
        assert all(section.isVisible() for section in color.sections.values())

        # 後から表示されるJointも、独立した前回の開閉状態を引き継ぐ
        reopened.editor.add_controllers("hand")
        cmds.select("hand", replace=True)
        _events()
        assert not color.groups["Joint"].is_expanded()
        assert color.groups["DrawOverride"].is_expanded()
        assert "drawStyle" not in color.rows
    finally:
        reopened.dock_closed.emit()
        reopened.deleteLater()
        _events()


def _show_color_tab(window: CtrlShpEditorWindow) -> None:
    """表示タブを開き、代表の色と入力欄の同期を待つ。"""
    window.tabs.setCurrentIndex(2)
    _events()


def _color_attribute_names() -> tuple[str, ...]:
    """親jointの属性を除き、非表示分を含むDraw Overrideの定義順を返す。"""
    return tuple(
        attr.name
        for group in ctrl_shp.attribute_groups("Cube")
        if group.category == "color"
        for attr in group.attributes
    )


def _open_highlight_menu(widget: qt.QWidget) -> qt.QMenu:
    """子ウィジェットからの右クリックで開いたメニューを取得する。"""
    point = widget.rect().center()
    event = qt.QtGui.QContextMenuEvent(
        qt.QtGui.QContextMenuEvent.Reason.Mouse,
        point,
        widget.mapToGlobal(point),
    )
    qt.QApplication.sendEvent(widget, event)
    _events()
    menu = qt.QApplication.activePopupWidget()
    assert isinstance(menu, qt.QMenu)
    return menu


def _assert_highlight_section(menu: qt.QMenu) -> None:
    """最後のセクションがビューの個別切り替えと一括指定を持つことを調べる。"""
    labels = [item.text() for item in menu.actions()]
    assert labels.count("選択項目のハイライト") == 1
    section, active, views = menu.actions()[-3:]
    assert section.text() == "選択項目のハイライト"
    assert active.text().startswith("アクティブビュー")
    assert active.isCheckable()
    assert views.text() == "全てのビュー"
    submenu = views.menu()
    assert isinstance(submenu, qt.QMenu)
    assert [item.text() for item in submenu.actions()] == ["ON", "OFF"]


def test_highlight_menu_on_rows_and_header(
    window: CtrlShpEditorWindow,
) -> None:
    """形状、描画、表示、フォーカスで属性行と見出しの末尾に追加する。"""
    _select_cubes(window)
    window.editor.set_focus("arm", "hand", enabled=True)
    for index, panel, name, group in (
        (0, window.shape_attributes, "offset1P", "Axis"),
        (1, window.draw_attributes, "drawWidth", "Draw"),
        (4, window.focus_tab.attributes, "offset1P", "Offset"),
    ):
        window.tabs.setCurrentIndex(index)
        _events()
        menu = _open_highlight_menu(panel.rows[name].name_label)
        assert menu.actions()[-4].text() == "Step設定"
        _assert_highlight_section(menu)
        menu.close()
        _events()
        menu = panel.groups[group].create_context_menu()
        assert menu.actions()[-4].text() == "初期値に戻す"
        _assert_highlight_section(menu)
        menu.deleteLater()
    menu = window.focus_tab.deform_group.create_context_menu()
    _assert_highlight_section(menu)
    menu.deleteLater()

    _show_color_tab(window)
    panel = window.color_attributes
    row = panel.rows["overrideColor"]
    assert isinstance(row.editor, IntSliderSpinBox)
    text = row.editor.spin_box.findChild(qt.QLineEdit)
    assert isinstance(text, qt.QLineEdit)
    for widget in (row.name_label, text, row.editor.slider):
        menu = _open_highlight_menu(widget)
        assert menu.actions()[-4].text() == "Step設定"
        _assert_highlight_section(menu)
        menu.close()
        _events()
        assert not qt.isValid(menu)

    # 固定見出しはその区画の初期化とビュー操作に限り、開閉操作を含めない
    for name in ("Color", "Display"):
        label = panel.sections[name].findChild(qt.QLabel)
        assert isinstance(label, qt.QLabel) and label.text() == name
        menu = _open_highlight_menu(label)
        assert [a.text() for a in menu.actions()[:-3]] == [
            "属性",
            "初期値に戻す",
        ]
        _assert_highlight_section(menu)
        menu.close()
        _events()
        assert not qt.isValid(menu)

    header = panel.groups["DrawOverride"]
    header.set_expanded(False)
    menu = header.create_context_menu()
    assert menu.actions()[-4].text() == "初期値に戻す"
    _assert_highlight_section(menu)


def test_highlight_menu_on_shape_type_tabs_and_tree(
    window: CtrlShpEditorWindow,
) -> None:
    """各タブの余白と形状タイプ、ツリーから形状や選択を変更せずに開く。"""
    tree = window.controller_tree
    menu = _open_highlight_menu(tree.viewport())
    assert menu.actions()[-4].text() == "全て折りたたむ"
    _assert_highlight_section(menu)
    menu.close()
    _events()

    _select_cubes(window)
    window.editor.set_deformable("arm", "hand", deformable=True)
    _events()
    before = window.editor.capture_settings("arm", "hand")
    cmds.flushUndo()
    for index in range(window.tabs.count()):
        window.tabs.setCurrentIndex(index)
        _events()
        widgets = [window.tabs.currentWidget()]
        if index == 0:
            widgets.append(window.shape_combo)
            widgets.append(window.shape_attributes.viewport())
        if index == 3:
            panel = window.deform_panel
            widgets.append(window.deformable_check)
            widgets.append(panel.type_combo)
            widgets.append(
                panel.rows["deformMatrix"].attribute_picker.combo_box
            )
        for widget in widgets:
            menu = _open_highlight_menu(widget)
            assert len(menu.actions()) == 3
            _assert_highlight_section(menu)
            menu.close()
            _events()
            assert not qt.isValid(menu)
        assert window.tabs.currentIndex() == index

    _assert_synced(window, "arm", "hand")
    assert window.editor.capture_settings("arm", "hand") == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("rgb", [False, True])
def test_color_highlight_menu_on_swatches(
    window: CtrlShpEditorWindow, rgb: bool
) -> None:
    """パレットとRGB見本はハイライトだけを表示し、色・選択・履歴を保つ。"""
    _select_cubes(window)
    if rgb:
        _set_scalar("handBDMainShape.overrideRGBColors", True)
    _show_color_tab(window)
    panel = window.color_attributes
    colors = panel.colors
    assert colors is not None
    _click_attribute(window, "overrideEnabled")
    names = _color_attribute_names()
    before = window.editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()

    widget = colors.swatch if rgb else colors.index_palette.button(13)
    menu = _open_highlight_menu(widget)
    assert len(menu.actions()) == 3
    _assert_highlight_section(menu)
    assert colors.findChild(qt.QtWidgets.QColorDialog) is None
    assert panel.selection.selected_names() == ("overrideEnabled",)
    _assert_synced(window, "arm", "hand")
    assert window.editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 右クリックで開いたメニューは他の属性メニューと同様にタブ移動で破棄する
    _show_draw_tab(window)
    assert not qt.isValid(menu)


def test_color_layout_and_wheel_settings(window: CtrlShpEditorWindow) -> None:
    """表示タイプは常に色の下に置き、モードに応じて色の入力欄を切り替える。"""
    _select_cubes(window)
    cmds.flushUndo()
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    assert tuple(panel.groups) == ("DrawOverride", "Joint")
    assert tuple(panel.rows) == (
        "overrideEnabled",
        "overrideRGBColors",
        "overrideColor",
        "overrideDisplayType",
        "drawStyle",
    )
    display = panel.rows["overrideDisplayType"]
    assert display.name_label.text() == "Display Type"
    assert isinstance(display.editor, EnumComboBox)
    assert display.editor.currentText() == "Normal"
    assert [display.editor.itemText(i) for i in range(3)] == [
        "Normal",
        "Template",
        "Reference",
    ]
    # 親の先頭に有効化、固定見出しの下にそれぞれの入力欄を配置する
    outer = panel.groups["DrawOverride"].content_widget.layout()
    assert isinstance(outer, qt.QVBoxLayout)
    color = panel.sections["Color"]
    display_section = panel.sections["Display"]
    assert outer.indexOf(panel.rows["overrideEnabled"]) == 0
    assert outer.indexOf(color) == 1 and outer.indexOf(display_section) == 2
    assert color.isAncestorOf(panel.rows["overrideRGBColors"])
    assert color.isAncestorOf(panel.rows["overrideColor"])
    assert color.isAncestorOf(panel.colors)
    assert display_section.isAncestorOf(display)
    assert display_section.y() > color.geometry().bottom()
    assert panel.horizontalScrollBar().maximum() == 0
    enabled = panel.rows["overrideEnabled"].editor
    mode = panel.rows["overrideRGBColors"].editor
    index = panel.rows["overrideColor"].editor
    assert isinstance(enabled, BoolCheckBox) and not enabled.isChecked()
    assert isinstance(mode, BoolComboBox)
    assert mode.currentText() == "インデックスカラー"
    assert isinstance(index, IntSliderSpinBox) and index.isVisible()
    assert (index.spin_box.minimum(), index.spin_box.maximum()) == (0, 31)
    assert panel.colors.index_palette.isVisible()
    assert panel.colors.index_palette.current_index() == 0
    assert not panel.colors.swatch.isVisible()
    assert (
        mode.wheel_requires_focus() and index.spin_box.wheel_requires_focus()
    )
    window.wheel_menu.common_action.setChecked(True)
    assert not mode.wheel_requires_focus()
    assert not index.spin_box.wheel_requires_focus()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 未作成のRGBA行にもホイール設定を反映し、元のモードへ戻すと監視を外す
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    _events()
    assert tuple(panel.rows) == (*_color_attribute_names(), "drawStyle")
    assert display.isVisible() and not display.editor.wheel_requires_focus()
    assert display_section.y() > color.geometry().bottom()
    assert panel.rows["overrideColor"].binding.is_disposed
    for channel in "RGBA":
        row = panel.rows[f"overrideColor{channel}"]
        assert color.isAncestorOf(row) and row.isVisible()
        assert isinstance(row.editor, FloatSliderSpinBox)
        assert row.editor.slider.floatRange() == (0.0, 1.0)
        assert not row.editor.spin_box.wheel_requires_focus()
    cmds.undo()
    _events()
    assert index.isVisible()
    for channel in "RGBA":
        row = panel.rows[f"overrideColor{channel}"]
        assert row.isHidden() and row.binding.is_disposed
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_tab_skips_section_headers(window: CtrlShpEditorWindow) -> None:
    """親から色、色から表示タイプへ固定見出しと非表示行を飛ばして往復する。"""
    _select_cubes(window)
    _show_color_tab(window)
    window.activateWindow()
    panel = window.color_attributes
    enabled = panel.rows["overrideEnabled"].editor
    mode = panel.rows["overrideRGBColors"].editor
    display = panel.rows["overrideDisplayType"].editor
    enabled.setFocus()
    _events()
    _press(enabled, qt.Qt.Key.Key_Tab)
    assert mode.hasFocus()

    # 後から生成したRGBA欄も、生成順ではなく画面上の順で移動する
    for rgb, name in ((False, "overrideColor"), (True, "overrideColorA")):
        if rgb:
            _set_scalar("handBDMainShape.overrideRGBColors", True)
            _events()
        editor = panel.rows[name].editor
        assert isinstance(editor, (IntSliderSpinBox, FloatSliderSpinBox))
        editor.spin_box.setFocus()
        _press(editor.spin_box, qt.Qt.Key.Key_Tab)
        assert display.hasFocus()
        _press(display, qt.Qt.Key.Key_Backtab, _SHIFT)
        assert editor.spin_box.hasFocus()


@pytest.mark.parametrize("display_type", (1, 2))
def test_color_requires_normal_display_type(
    window: CtrlShpEditorWindow, display_type: int
) -> None:
    """上書きのON/OFFによらず代表の表示タイプで色だけを無効にする。"""
    _select_cubes(window)
    _show_color_tab(window)
    panel = window.color_attributes
    color = panel.sections["Color"]
    colors = panel.colors
    assert colors is not None
    assert color.content_widget.isEnabled()
    _click_attribute(window, "overrideEnabled")
    _click_attribute(window, "overrideColor", _CTRL)
    _set_scalar("handBDMainShape.overrideDisplayType", display_type)
    _events()
    assert not cmds.getAttr("handBDMainShape.overrideEnabled")
    assert not color.content_widget.isEnabled()
    assert panel.selection.selected_names() == ("overrideEnabled",)
    _assert_disabled_reason(color, "Normal")
    assert panel.rows["overrideDisplayType"].editor.isEnabled()
    assert panel.rows["drawStyle"].editor.isEnabled()
    reset = _attribute_action(color.create_context_menu(), "初期値に戻す")
    assert not reset.isEnabled()

    # パレットは外部変更に追従し、無効なボタンから書き戻さない
    _set_scalar("handBDMainShape.overrideColor", 17)
    _events()
    assert colors.index_palette.current_index() == 17
    assert not colors.index_palette.isEnabled()
    cmds.flushUndo()
    colors.index_palette.button(6).click()
    assert cmds.getAttr("handBDMainShape.overrideColor") == 17
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 無効な状態でもRGBへの切り替えと色見本を読み、代表が替われば有効にする
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    _set_scalar("handBDMainShape.overrideColorB", 1.0)
    _events()
    assert colors.swatch.isVisible() and not colors.swatch.isEnabled()
    assert colors.swatch.text() == "#0000FF"
    assert not panel.rows["overrideColorB"].editor.isEnabled()
    cmds.select("hand", "arm", replace=True)
    _events()
    assert color.content_widget.isEnabled() and not color.toolTip()
    assert (
        colors.index_palette.isVisible() and colors.index_palette.isEnabled()
    )
    assert cmds.getAttr("handBDMainShape.overrideColorB") == 1.0


def test_color_requires_normal_after_drag_and_reactivation(
    window: CtrlShpEditorWindow,
) -> None:
    """色のドラッグ中に無効になれば仮反映を戻し、別タブでの変更も反映する。"""
    _select_cubes(window)
    _show_color_tab(window)
    panel = window.color_attributes
    label = panel.rows["overrideColor"].name_label
    kind = qt.QEvent.Type
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 20)
    assert panel.value_drag.is_active
    assert cmds.getAttr("handBDMainShape.overrideColor") > 0
    _set_scalar("handBDMainShape.overrideDisplayType", 1)
    _events()
    _attribute_mouse(label, kind.MouseButtonRelease, 20)
    assert not panel.value_drag.is_active
    assert not label.isEnabled()
    for node in ("armBDMainShape", "handBDMainShape"):
        assert cmds.getAttr(f"{node}.overrideColor") == 0
        assert not cmds.getAttr(f"{node}.overrideEnabled")

    # 代表を替えずに表示タブへ戻ったときも、最新の状態を使用する
    _show_draw_tab(window)
    _set_scalar("handBDMainShape.overrideDisplayType", 0)
    _events()
    _show_color_tab(window)
    assert label.isEnabled()
    assert not panel.sections["Color"].toolTip()


def test_display_type_links_only_enabled_and_undo(
    window: CtrlShpEditorWindow,
) -> None:
    """色も版も異なる2体で有効化と表示タイプをまとめて取り消せる。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_shape("hand", shape_type="Circle", deformable=True)
    editor.set_values(
        "arm", values={"overrideColor": 13, "overrideDisplayType": 2}
    )
    editor.set_values(
        "hand", values={"overrideRGBColors": True, "overrideColorG": 0.25}
    )
    cmds.setAttr("armBDMainShape.overrideRGBColors", lock=True)
    _show_color_tab(window)
    panel = window.color_attributes
    display = panel.rows["overrideDisplayType"].editor
    enabled = panel.rows["overrideEnabled"].editor
    assert isinstance(display, EnumComboBox)
    assert isinstance(enabled, BoolCheckBox)
    names = _color_attribute_names()
    before = editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()

    # 色の方式やロックはそのままで、上書きと表示タイプだけを変更する
    display.setCurrentIndex(1)
    _events()
    after = {
        node: {**values, "overrideEnabled": True, "overrideDisplayType": 1}
        for node, values in before.items()
    }
    assert editor.get_values("arm", "hand", names=names) == after
    assert display.currentText() == "Template" and enabled.isChecked()
    assert not panel.sections["Color"].content_widget.isEnabled()
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.get_values("arm", "hand", names=names) == before
    assert display.currentText() == "Normal" and not enabled.isChecked()
    assert panel.sections["Color"].content_widget.isEnabled()
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == after
    assert not panel.sections["Color"].content_widget.isEnabled()

    # 上書きを切っても表示タイプは保持し、Normalへの変更でも再度有効にする
    enabled.click()
    _events()
    assert editor.get_values("arm", "hand", names=names) == {
        node: {**values, "overrideEnabled": False}
        for node, values in after.items()
    }
    display.setCurrentIndex(0)
    _events()
    assert editor.get_values("arm", "hand", names=names) == {
        node: {**values, "overrideDisplayType": 0}
        for node, values in after.items()
    }


@pytest.mark.parametrize("locked", ("overrideEnabled", "overrideDisplayType"))
def test_display_type_skips_locked_representative(
    window: CtrlShpEditorWindow, locked: str
) -> None:
    """必要な変更ができない代表には、上書きと表示タイプの片方も書かない。"""
    _select_cubes(window)
    cmds.setAttr("handBDMainShape." + locked, lock=True)
    _show_color_tab(window)
    display = window.color_attributes.rows["overrideDisplayType"].editor
    assert isinstance(display, EnumComboBox) and display.isEnabled()
    cmds.flushUndo()
    display.setCurrentIndex(2)
    _events()
    assert display.currentText() == "Normal"
    assert window.editor.get_values(
        "arm", "hand", names=("overrideDisplayType", "overrideEnabled")
    ) == {
        "arm": {"overrideDisplayType": 2, "overrideEnabled": True},
        "hand": {"overrideDisplayType": 0, "overrideEnabled": False},
    }
    cmds.undo()
    _events()
    assert not cmds.getAttr("armBDMainShape.overrideEnabled")
    assert cmds.getAttr("armBDMainShape.overrideDisplayType") == 0
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_display_type_drag_recreate_and_select_from_tree(
    window: CtrlShpEditorWindow,
) -> None:
    """ドラッグした表示タイプを形状変更と再作成で保ち、ツリーから戻す。"""
    _select_cubes(window)
    _show_color_tab(window)
    panel = window.color_attributes
    label = panel.rows["overrideDisplayType"].name_label
    kind = qt.QEvent.Type
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 10)
    _attribute_mouse(label, kind.MouseButtonRelease, 10)
    _events()
    assert cmds.getAttr("armBDMainShape.overrideDisplayType") == 1
    assert cmds.getAttr("armBDMainShape.overrideEnabled")

    # 置換と削除の間に同じ親の変形版も通す
    window.tabs.setCurrentIndex(0)
    _events()
    _activate_shape(window, "Circle")
    window.editor.set_deformable("arm", deformable=True)
    _events()
    assert cmds.getAttr("armBDMainShape.overrideDisplayType") == 1
    _activate_shape(window, "None")
    _activate_shape(window, "Cube")
    tree = window.controller_tree
    _click_row(tree, tree.topLevelItem(1))
    _click_row(tree, tree.topLevelItem(0))
    _show_color_tab(window)
    _assert_synced(window, "arm")
    display = panel.rows["overrideDisplayType"].editor
    assert isinstance(display, EnumComboBox)
    assert display.currentText() == "Template"
    display.setCurrentIndex(0)
    _events()
    assert cmds.getAttr("armBDMainShape.overrideDisplayType") == 0
    assert cmds.getAttr("handBDMainShape.overrideDisplayType") == 1


def test_joint_draw_style_with_instanced_shape(
    window: CtrlShpEditorWindow,
) -> None:
    """本体を共有する親を切り替えても、選択したjointを表示・編集する。"""
    cmds.createNode("joint", name="finger", skipSelect=True)
    window.editor.add_controllers("hand", "finger")
    window.editor.set_shape("hand", shape_type="Cube")
    cmds.parent("handBDMainShape", "finger", shape=True, addObject=True)
    _set_scalar("hand.drawStyle", 1)
    _set_scalar("finger.drawStyle", 2)
    cmds.select("hand", replace=True)
    window.refresh()
    _show_color_tab(window)
    panel = window.color_attributes
    field = panel.rows["drawStyle"].editor
    assert isinstance(field, EnumComboBox) and field.currentIndex() == 1

    # 同じ本体でも、親の選択と再展開で読み出す値を取り違えない
    cmds.select("finger", replace=True)
    _events()
    assert field.currentIndex() == 2
    panel.groups["Joint"].set_expanded(False)
    _events()
    panel.groups["Joint"].set_expanded(True)
    _events()
    assert field.currentIndex() == 2
    cmds.flushUndo()
    field.setCurrentIndex(3)
    _events()
    assert cmds.getAttr("hand.drawStyle") == 1
    assert cmds.getAttr("finger.drawStyle") == 3
    cmds.undo()
    _events()
    assert field.currentIndex() == 2
    cmds.redo()
    _events()
    assert field.currentIndex() == 3


def test_joint_draw_style_follows_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """同じ形状の選択順を替えても、表示中の代表jointだけを監視する。"""
    _select_cubes(window)
    _set_scalar("hand.drawStyle", 3)
    _show_color_tab(window)
    panel = window.color_attributes
    group = panel.groups["Joint"]
    row = panel.rows["drawStyle"]
    field = row.editor
    assert isinstance(field, EnumComboBox)
    assert row.name_label.text() == "Draw Style"
    assert group.isAncestorOf(row) and row.isVisible()
    assert group.y() > panel.groups["DrawOverride"].geometry().bottom()
    assert field.count() == 4 and field.currentIndex() == 3
    assert field.wheel_requires_focus()
    window.wheel_menu.common_action.setChecked(True)
    assert not field.wheel_requires_focus()

    # Jointだけを閉じ、外部変更を再展開時に読み直す
    binding = row.binding
    group.set_expanded(False)
    _events()
    assert binding.is_disposed
    assert "overrideEnabled" in _watched_names(panel.rows)
    _set_scalar("hand.drawStyle", 1)
    group.set_expanded(True)
    _events()
    assert field.currentIndex() == 1
    _set_scalar("hand.drawStyle", 2)
    _events()
    assert field.currentIndex() == 2

    # 代表がtransformの間は、古いメニューからも親に書き込めない
    binding = row.binding
    menu = group.create_context_menu()
    cmds.select("hand", "arm", replace=True)
    _events()
    assert tuple(panel.groups) == ("DrawOverride",)
    assert "drawStyle" not in panel.rows and binding.is_disposed
    assert not group.isVisible()
    _attribute_action(menu, "初期値に戻す").trigger()
    assert cmds.getAttr("hand.drawStyle") == 2
    cmds.select("arm", "hand", replace=True)
    _events()
    assert panel.groups["Joint"].isVisible()
    assert "drawStyle" in _watched_names(panel.rows)

    # 親が残っていても、代表の本体がなければ編集と監視を終える
    binding = panel.rows["drawStyle"].binding
    window.editor.set_shape("hand", shape_type=None)
    window.refresh()
    _events()
    assert not panel.isVisible() and binding.is_disposed
    assert "Joint" not in panel.groups and "drawStyle" not in panel.rows


def test_joint_draw_style_edit_and_reset(window: CtrlShpEditorWindow) -> None:
    """通常版と変形版の親だけを一括編集し、初期化も一度で取り消す。"""
    _select_cubes(window)
    cmds.createNode("joint", name="finger", skipSelect=True)
    window.editor.add_controllers("finger")
    window.editor.set_shape("finger", shape_type="Circle", deformable=True)
    _set_scalar("finger.drawStyle", 1)
    _set_scalar("handBDMainShape.drawStyle", 1)
    cmds.select("arm", "hand", "finger", replace=True)
    window.refresh()
    _show_color_tab(window)
    panel = window.color_attributes
    field = panel.rows["drawStyle"].editor
    assert isinstance(field, EnumComboBox) and field.currentIndex() == 1
    cmds.flushUndo()
    field.setCurrentIndex(3)
    _events()
    assert cmds.getAttr("hand.drawStyle") == 3
    assert cmds.getAttr("finger.drawStyle") == 3
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr("hand.drawStyle") == 0
    assert cmds.getAttr("finger.drawStyle") == field.currentIndex() == 1
    cmds.redo()
    _events()
    assert field.currentIndex() == 3

    # 本体の同名属性と上書きの有効状態は変更しない
    menu = panel.groups["Joint"].create_context_menu()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    assert cmds.getAttr("hand.drawStyle") == 0
    assert cmds.getAttr("finger.drawStyle") == field.currentIndex() == 0
    cmds.undo()
    _events()
    for parent in ("hand", "finger"):
        assert cmds.getAttr(parent + ".drawStyle") == 3
        assert not cmds.getAttr(parent + "BDMainShape.overrideEnabled")
    assert cmds.getAttr("handBDMainShape.drawStyle") == 1
    assert cmds.getAttr("fingerBDMainShape.drawStyle") == 0
    _assert_synced(window, "arm", "hand", "finger")


@pytest.mark.parametrize("connected", (False, True))
def test_joint_draw_style_skips_protected_representative(
    window: CtrlShpEditorWindow, connected: bool
) -> None:
    """他に選択したtransformを編集可能なjointに数えず、別のjointへだけ適用する。"""
    _select_cubes(window)
    cmds.createNode("joint", name="finger", skipSelect=True)
    window.editor.add_controllers("finger")
    window.editor.set_shape("finger", shape_type="Cube")
    if connected:
        cmds.connectAttr("arm.rotateOrder", "hand.drawStyle")
    else:
        cmds.setAttr("hand.drawStyle", lock=True)
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    _show_color_tab(window)
    field = window.color_attributes.rows["drawStyle"].editor
    assert isinstance(field, EnumComboBox) and not field.isEnabled()
    cmds.select("arm", "finger", "hand", replace=True)
    _events()
    assert field.isEnabled()
    cmds.flushUndo()
    field.setCurrentIndex(2)
    _events()
    assert cmds.getAttr("finger.drawStyle") == 2
    assert cmds.getAttr("hand.drawStyle") == field.currentIndex() == 0
    cmds.undo()
    _events()
    assert cmds.getAttr("finger.drawStyle") == 0
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("source", ("overrideDisplayType", "drawStyle"))
def test_joint_draw_style_and_display_type_drag(
    window: CtrlShpEditorWindow, source: str
) -> None:
    """親と本体の列挙をそれぞれの定義順に動かし、上書きも同じ履歴で戻す。"""
    _select_cubes(window)
    _set_scalar("hand.drawStyle", 1)
    _show_color_tab(window)
    panel = window.color_attributes
    _click_attribute(window, "overrideDisplayType")
    _click_attribute(window, "drawStyle", _CTRL)
    label = panel.rows[source].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 20)
    assert cmds.getAttr("hand.drawStyle") == 3
    _attribute_mouse(label, kind.MouseButtonRelease, 20)
    for shape in ("armBDMainShape", "handBDMainShape"):
        assert cmds.getAttr(shape + ".overrideDisplayType") == 2
        assert cmds.getAttr(shape + ".overrideEnabled")
        assert cmds.getAttr(shape + ".drawStyle") == 0
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr("hand.drawStyle") == 1
    for shape in ("armBDMainShape", "handBDMainShape"):
        assert cmds.getAttr(shape + ".overrideDisplayType") == 0
        assert not cmds.getAttr(shape + ".overrideEnabled")


def test_joint_draw_style_mixed_drag_external_change(
    window: CtrlShpEditorWindow,
) -> None:
    """解放直前に親が外部で変わったら本体だけを先に確定しない。"""
    _select_cubes(window)
    _show_color_tab(window)
    panel = window.color_attributes
    _click_attribute(window, "overrideDisplayType")
    _click_attribute(window, "drawStyle", _CTRL)
    label = panel.rows["drawStyle"].name_label
    kind = qt.QEvent.Type
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseMove, 10)
    assert cmds.getAttr("hand.drawStyle") == 1
    assert cmds.getAttr("armBDMainShape.overrideDisplayType") == 1
    _set_scalar("hand.drawStyle", 3)
    cmds.flushUndo()
    _attribute_mouse(label, kind.MouseButtonRelease, 10)
    assert cmds.getAttr("hand.drawStyle") == 3
    for shape in ("armBDMainShape", "handBDMainShape"):
        assert cmds.getAttr(shape + ".overrideDisplayType") == 0
        assert not cmds.getAttr(shape + ".overrideEnabled")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_joint_draw_style_and_display_type_actions(
    window: CtrlShpEditorWindow,
) -> None:
    """親と本体の表示属性を同時に揃え、初期化も一度のUndoで戻す。"""
    _select_cubes(window)
    cmds.createNode("joint", name="finger", skipSelect=True)
    window.editor.add_controllers("finger")
    window.editor.set_shape("finger", shape_type="Cube")
    _set_scalar("finger.drawStyle", 3)
    _set_scalar("fingerBDMainShape.overrideDisplayType", 1)
    cmds.select("arm", "hand", "finger", replace=True)
    window.refresh()
    _show_color_tab(window)
    panel = window.color_attributes
    _click_attribute(window, "drawStyle")
    _click_attribute(window, "overrideDisplayType", _CTRL)
    cmds.flushUndo()

    # 代表の親と本体から別々の値を取得する
    menu = panel.create_row_menu("drawStyle")
    _attribute_action(menu, "表示されている値に揃える").trigger()
    _events()
    assert cmds.getAttr("hand.drawStyle") == 3
    assert cmds.getAttr("armBDMainShape.overrideDisplayType") == 1
    assert cmds.getAttr("handBDMainShape.drawStyle") == 0
    assert not cmds.getAttr("handBDMainShape.overrideEnabled")

    # 選択行の初期化だけを取り消した後、値を揃えた操作も取り消す
    menu = panel.create_row_menu("overrideDisplayType")
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    assert cmds.getAttr("finger.drawStyle") == 0
    assert cmds.getAttr("handBDMainShape.overrideDisplayType") == 0
    cmds.undo()
    _events()
    assert cmds.getAttr("hand.drawStyle") == 3
    assert cmds.getAttr("handBDMainShape.overrideDisplayType") == 1
    cmds.undo()
    _events()
    assert cmds.getAttr("hand.drawStyle") == 0
    assert cmds.getAttr("handBDMainShape.overrideDisplayType") == 0
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_first_open_rgb_and_insert_index(
    window: CtrlShpEditorWindow,
) -> None:
    """閉じた状態からRGBで初表示し、番号欄は見本の前へ後から挿入する。"""
    _select_cubes(window)
    panel = window.color_attributes
    group = panel.groups["DrawOverride"]
    group.set_expanded(False)
    _show_color_tab(window)
    assert panel.colors is None and tuple(panel.rows) == ("drawStyle",)

    # 右側の監視がなくても、左のツリーはシェイプの色変更に追従する
    _set_scalar("handBDMainShape.overrideEnabled", True)
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    _set_scalar("handBDMainShape.overrideColorG", 1.0)
    _events()
    assert _watched_names(panel.rows) == {"drawStyle"}
    hand = window.controller_tree.topLevelItem(1)
    assert qt.QColor("#00FF00") in _swatch_line(hand)
    group.set_expanded(True)
    _events()
    colors = panel.colors
    assert colors is not None and colors.swatch.isVisible()
    assert colors.swatch.text() == "#00FF00"
    rgb_names = set(_color_attribute_names()) - {"overrideColor"}
    rgb_names.add("drawStyle")
    assert set(panel.rows) == _watched_names(panel.rows) == rgb_names
    layout = panel.sections["Color"].content_widget.layout()
    assert isinstance(layout, qt.QVBoxLayout)
    assert layout.indexOf(panel.rows["overrideRGBColors"]) == 0
    assert layout.indexOf(colors) == 1
    assert layout.indexOf(panel.rows["overrideColorR"]) == 2

    # 折りたたみ中に代表が変わっても、方式を含めて監視を再開しない
    previous = panel.rows["overrideRGBColors"].binding
    group.collapse_all()
    _events()
    assert all(not section.isVisible() for section in panel.sections.values())
    assert not _watched_names(panel.rows)
    _set_scalar("armBDMainShape.overrideColor", 12)
    cmds.select("arm", replace=True)
    _events()
    assert panel.controller_names == ("arm",)
    assert not _watched_names(panel.rows)
    assert panel.rows["overrideRGBColors"].binding is previous
    assert "overrideColor" not in panel.rows

    # 新しい代表のインデックスカラーと表示タイプに必要な4行だけを接続する
    group.expand_all()
    _events()
    assert all(section.isVisible() for section in panel.sections.values())
    assert _watched_names(panel.rows) == {
        "overrideEnabled",
        "overrideRGBColors",
        "overrideColor",
        "overrideDisplayType",
    }
    assert layout.indexOf(panel.rows["overrideColor"]) == 1
    assert layout.indexOf(colors) == 2
    assert colors.index_palette.current_index() == 12
    assert tuple(panel.rows) == _color_attribute_names()


def test_color_reset_while_folded_before_first_open(
    window: CtrlShpEditorWindow,
) -> None:
    """監視も行もない状態で初期化とUndoを行い、初展開で復元した色を表示する。"""
    _select_cubes(window)
    # 代表をtransformにしてJointも含めて行がない状態にする
    cmds.select("hand", "arm", replace=True)
    _events()
    panel = window.color_attributes
    group = panel.groups["DrawOverride"]
    group.set_expanded(False)
    window.editor.set_values(
        "arm", "hand", values={"overrideRGBColors": True, "overrideColorR": 1}
    )
    _show_color_tab(window)
    assert not panel.rows
    menu = group.create_context_menu()
    cmds.flushUndo()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    for node in ("arm", "hand"):
        assert not cmds.getAttr(node + "BDMainShape.overrideRGBColors")
        assert cmds.getAttr(node + "BDMainShape.overrideColorR") == 0
    assert not panel.rows
    cmds.undo()
    _events()
    assert not panel.rows and cmds.undoInfo(query=True, undoQueueEmpty=True)
    group.set_expanded(True)
    _events()
    assert panel.colors is not None and panel.colors.swatch.isVisible()
    assert panel.colors.swatch.text() == "#FF0000"
    assert len(_watched_names(panel.rows)) == 7


def test_color_modes_retain_values(window: CtrlShpEditorWindow) -> None:
    """インデックスとRGBAを往復し、隠れた行は選択から外して値を保つ。"""
    _select_cubes(window)
    window.editor.set_values("arm", "hand", values={"overrideEnabled": True})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    mode = panel.rows["overrideRGBColors"].editor
    index = panel.rows["overrideColor"].editor
    assert isinstance(mode, BoolComboBox)
    assert isinstance(index, IntSliderSpinBox)
    index.spin_box.setValue(31)
    _click_attribute(window, "overrideColor")
    mode.setCurrentIndex(1)
    _events()
    assert mode.currentText() == "RGBカラー"
    assert panel.colors.swatch.isVisible()
    assert not index.isVisible() and not panel.colors.index_palette.isVisible()
    assert not panel.selection.selected_names()
    rgba = {
        "overrideColor" + name: value
        for name, value in zip("RGBA", (1.0, 0.5, 0.25, 0.75))
    }
    for name, value in rgba.items():
        field = panel.rows[name].editor
        assert isinstance(field, FloatSliderSpinBox) and field.isVisible()
        field.spin_box.setValue(value)
    _click_attribute(window, "overrideColorR")

    # インデックス表示中も、各本体のRGBAと描画の透明度を維持する
    mode.setCurrentIndex(0)
    _events()
    assert not panel.selection.selected_names()
    assert (
        index.spin_box.value()
        == panel.colors.index_palette.current_index()
        == 31
    )
    expected = {**rgba, "overrideColor": 31, "transparency": 0.0}
    assert window.editor.get_values("arm", "hand", names=expected) == {
        "arm": expected,
        "hand": expected,
    }
    # 非表示中だけに届いた外部変更も、再表示時に行と色見本の両方へ反映する
    _set_scalar("handBDMainShape.overrideColorB", 0.0)
    _events()
    assert panel.rows["overrideColorB"].binding.is_disposed
    mode.setCurrentIndex(1)
    _events()
    assert panel.colors.swatch.text() == "#FF8000"
    for name, value in {**rgba, "overrideColorB": 0.0}.items():
        field = panel.rows[name].editor
        assert isinstance(field, FloatSliderSpinBox)
        assert field.spin_box.value() == value


def test_color_bool_controls_are_independent(
    window: CtrlShpEditorWindow,
) -> None:
    """同時に選んだ有効化とモードはどちらを操作しても個別に切り替える。"""
    _select_cubes(window)
    _show_color_tab(window)
    panel = window.color_attributes
    enabled = panel.rows["overrideEnabled"].editor
    mode = panel.rows["overrideRGBColors"].editor
    assert isinstance(enabled, BoolCheckBox)
    assert isinstance(mode, BoolComboBox)
    _click_attribute(window, "overrideEnabled")
    _click_attribute(window, "overrideRGBColors", _CTRL)
    assert set(panel.selection.selected_names()) == {
        "overrideEnabled",
        "overrideRGBColors",
    }
    enabled.click()
    _events()
    assert enabled.isChecked() and mode.currentIndex() == 0
    mode.setCurrentIndex(1)
    mode.setCurrentIndex(0)
    _events()
    for node in ("arm", "hand"):
        assert cmds.getAttr(node + "BDMainShape.overrideEnabled")
        assert not cmds.getAttr(node + "BDMainShape.overrideRGBColors")


def test_color_value_drag_bool_restores_each_initial_value(
    window: CtrlShpEditorWindow,
) -> None:
    """Boolの横ドラッグだけはモードと有効化を連動し、中央で各開始値へ戻す。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"overrideRGBColors": True})
    editor.set_values("hand", values={"overrideEnabled": True})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    _click_attribute(window, "overrideEnabled")
    _click_attribute(window, "overrideRGBColors", _CTRL)
    names = panel.selection.selected_names()
    before = editor.get_values("arm", "hand", names=names)
    label = panel.rows["overrideRGBColors"].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()

    # 代表のRGB表示を切り替えながら、両方の本体の混在値を復元する
    _attribute_mouse(label, kind.MouseButtonPress)
    for dx, value in ((10, True), (-10, False)):
        _attribute_mouse(label, kind.MouseMove, dx, modifiers=_SHIFT)
        assert panel.value_drag.is_active
        assert panel.colors.swatch.isVisible() == value
        assert editor.get_values("arm", "hand", names=names) == {
            node: {"overrideEnabled": value, "overrideRGBColors": value}
            for node in ("arm", "hand")
        }
        _attribute_mouse(label, kind.MouseMove, 9)
        assert editor.get_values("arm", "hand", names=names) == before
        assert panel.colors.index_palette.isVisible()
    _attribute_mouse(label, kind.MouseButtonRelease, 0)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # チェックボックス側からも同じ対象を確定し、Undoでモードと色見本を戻す
    label = panel.rows["overrideEnabled"].name_label
    _attribute_mouse(label, kind.MouseButtonPress)
    _attribute_mouse(label, kind.MouseButtonRelease, 10)
    assert panel.colors.swatch.isVisible()
    assert cmds.getAttr("armBDMainShape.overrideEnabled")
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert panel.colors.index_palette.isVisible()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_palette_reselection_is_one_undo(
    window: CtrlShpEditorWindow,
) -> None:
    """代表と同じ色でも本体だけ有効化し、別モードの対象も含めて1回で戻す。"""
    _select_cubes(window)
    _set_scalar("arm.overrideEnabled", True)
    _set_scalar("arm.overrideColor", 6)
    window.editor.set_values(
        "arm", values={"overrideRGBColors": True, "overrideColor": 17}
    )
    window.editor.set_values("hand", values={"overrideColor": 13})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    palette = panel.colors.index_palette
    assert palette.current_index() == 13
    expected = {
        "overrideEnabled": True,
        "overrideRGBColors": False,
        "overrideColor": 13,
    }
    before = window.editor.get_values("arm", "hand", names=expected)
    cmds.flushUndo()
    palette.button(13).click()
    _events()
    assert window.editor.get_values("arm", "hand", names=expected) == {
        "arm": expected,
        "hand": expected,
    }
    assert (
        cmds.getAttr("arm.overrideEnabled")
        and cmds.getAttr("arm.overrideColor") == 6
    )
    assert not cmds.getAttr("hand.overrideEnabled")
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert window.editor.get_values("arm", "hand", names=expected) == before
    cmds.redo()
    _events()
    assert window.editor.get_values("arm", "hand", names=expected) == {
        "arm": expected,
        "hand": expected,
    }
    _assert_synced(window, "arm", "hand")


@pytest.mark.parametrize(
    ("group", "rgb"),
    (
        ("DrawOverride", False),
        ("Color", False),
        ("Color", True),
        ("Display", False),
    ),
)
def test_color_group_reset_includes_hidden_values(
    window: CtrlShpEditorWindow, group: str, rgb: bool
) -> None:
    """親または指定区画だけを非表示の色も含めて初期化し、描画の透明度を保つ。"""
    _select_cubes(window)
    values = {
        "overrideEnabled": group == "DrawOverride" or rgb,
        "overrideRGBColors": rgb,
        "overrideColor": 17,
        "overrideColorR": 0.5,
        "overrideColorG": 0.25,
        "overrideColorB": 1.0,
        "overrideColorA": 0.75,
        "overrideDisplayType": 0 if group == "Color" else 2,
        "transparency": 0.5,
    }
    window.editor.set_values("arm", "hand", values=values)
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    assert ("overrideColor" if rgb else "overrideColorR") not in panel.rows
    _click_attribute(window, "overrideEnabled")
    header = (
        panel.groups[group]
        if group == "DrawOverride"
        else panel.sections[group]
    )
    menu = header.create_context_menu()
    cmds.flushUndo()
    _attribute_action(menu, "初期値に戻す").trigger()
    _events()
    assert panel.selection.selected_names() == ("overrideEnabled",)
    _assert_synced(window, "arm", "hand")
    targets = set(_color_attribute_names())
    if group == "Display":
        targets = {"overrideDisplayType"}
    elif group == "Color":
        targets -= {"overrideEnabled", "overrideDisplayType"}
    reset = dict(values)
    for name in targets:
        reset[name] = ctrl_shp.attribute_definition("Cube", name).default_value
    expected = {"arm": reset, "hand": reset}
    assert window.editor.get_values("arm", "hand", names=values) == expected
    assert panel.colors.index_palette.isVisible()
    assert panel.colors.index_palette.current_index() == reset["overrideColor"]

    # 区画に複数の属性があり本体が複数でも、履歴は1回分だけ作る
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert window.editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }
    if rgb:
        assert panel.colors.swatch.isVisible()
    else:
        assert panel.colors.index_palette.current_index() == 17
    cmds.redo()
    _events()
    assert window.editor.get_values("arm", "hand", names=values) == expected


def test_color_follows_last_cube_and_maya_changes(
    window: CtrlShpEditorWindow,
) -> None:
    """選択順とMayaの外部変更に合わせて代表の色見本とパレットを更新する。"""
    _select_cubes(window)
    window.editor.set_values(
        "arm",
        values={
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColorR": 1.0,
        },
    )
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    palette = panel.colors.index_palette
    swatch = panel.colors.swatch
    _set_scalar("handBDMainShape.overrideColor", 6)
    _events()
    assert palette.current_index() == 6 and palette.button(6).isChecked()
    cmds.select("hand", "arm", replace=True)
    _events()
    assert swatch.isVisible() and swatch.text() == "#FF0000"
    _set_scalar("armBDMainShape.overrideColorB", 1.0)
    _events()
    assert swatch.text() == "#FF00FF"
    _set_scalar("armBDMainShape.overrideRGBColors", False)
    _events()
    assert not swatch.isVisible() and palette.isVisible()
    assert palette.current_index() == 0
    _assert_synced(window, "hand", "arm")


def _open_rgb_picker(window: CtrlShpEditorWindow) -> qt.QtWidgets.QColorDialog:
    """代表の色見本から確認用のピッカーを開く。"""
    colors = window.color_attributes.colors
    assert colors is not None and colors.swatch.isVisible()
    colors.swatch.click()
    _events()
    picker = colors.findChild(qt.QtWidgets.QColorDialog)
    assert isinstance(picker, qt.QtWidgets.QColorDialog) and picker.isVisible()
    return picker


def test_color_picker_applies_rgb_on_accept_only(
    window: CtrlShpEditorWindow,
) -> None:
    """確定時だけ色と有効化とモードを一括変更し、Aと親の色は維持する。"""
    _select_cubes(window)
    window.editor.set_values(
        "arm", values={"overrideColor": 6, "overrideColorA": 0.25}
    )
    window.editor.set_values(
        "hand",
        values={"overrideRGBColors": True, "overrideColorR": 0.5},
    )
    _show_color_tab(window)
    names = _color_attribute_names()
    before = window.editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()
    color = qt.QColor("#336699")
    picker = _open_rgb_picker(window)
    picker.setCurrentColor(color)
    _events()
    assert window.editor.get_values("arm", "hand", names=names) == before
    picker.reject()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    picker = _open_rgb_picker(window)
    picker.setCurrentColor(color)
    picker.accept()
    _events()
    after = window.editor.get_values("arm", "hand", names=names)
    for node in ("arm", "hand"):
        assert after[node]["overrideEnabled"]
        assert after[node]["overrideRGBColors"]
        for channel, value in zip("RGB", (0.2, 0.4, 0.6)):
            assert abs(after[node]["overrideColor" + channel] - value) < 1e-6
        for attr in ("overrideColor", "overrideColorA"):
            assert after[node][attr] == before[node][attr]
        assert not cmds.getAttr(node + ".overrideEnabled")
    cmds.undo()
    _events()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert window.editor.get_values("arm", "hand", names=names) == before
    cmds.redo()
    _events()
    assert window.editor.get_values("arm", "hand", names=names) == after


def test_color_picker_does_not_round_existing_rgb(
    window: CtrlShpEditorWindow,
) -> None:
    """表示域に収まらないRGB値も、スライダーや色見本の再表示で丸めない。"""
    _select_cubes(window)
    values = {
        "overrideRGBColors": True,
        "overrideColorR": 1.5,
        "overrideColorG": -0.25,
        "overrideColorB": 0.1875,
    }
    window.editor.set_values("hand", values=values)
    cmds.flushUndo()
    _show_color_tab(window)
    panel = window.color_attributes
    red = panel.rows["overrideColorR"].editor
    green = panel.rows["overrideColorG"].editor
    assert isinstance(red, FloatSliderSpinBox) and isinstance(
        green, FloatSliderSpinBox
    )
    assert (
        red.spin_box.value() == 1.5
        and red.slider.value() == red.slider.maximum()
    )
    assert green.spin_box.value() == -0.25 and green.slider.value() == 0
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    _open_rgb_picker(window).accept()
    _events()
    assert window.editor.get_values("arm", "hand", names=values) == {
        "arm": values,
        "hand": values,
    }


def test_color_picker_closes_on_selection_change(
    window: CtrlShpEditorWindow,
) -> None:
    """ピッカー表示中に対象が変わったら旧入力を破棄する。"""
    _select_cubes(window)
    window.editor.set_values("hand", values={"overrideRGBColors": True})
    _show_color_tab(window)
    picker = _open_rgb_picker(window)
    picker.setCurrentColor(qt.QColor("#cc44aa"))
    cmds.select("arm", replace=True)
    _events()
    assert not qt.isValid(picker) or not picker.isVisible()
    assert window.color_attributes.controller_names == ("arm",)
    for node in ("arm", "hand"):
        assert not cmds.getAttr(node + "BDMainShape.overrideEnabled")
        assert cmds.getAttr(node + "BDMainShape.overrideColorR") == 0


@pytest.mark.parametrize(
    "name",
    ("overrideColor", "overrideColorA", "overrideColorG", "overrideColorB"),
)
def test_color_numeric_fields_link_mode_and_undo(
    window: CtrlShpEditorWindow, name: str
) -> None:
    """直接入力・上下ボタン・ホイールで、本体の色と設定だけをまとめて変える。"""
    _select_cubes(window)
    editor = window.editor
    rgb = name != "overrideColor"
    editor.set_values(
        "arm",
        values={
            "overrideEnabled": True,
            "overrideRGBColors": not rgb,
            "overrideDisplayType": 2,
            "overrideColor": 13,
            "overrideColorR": 1.0,
            "overrideColorA": 0.5,
        },
    )
    editor.set_values(
        "hand",
        values={
            "overrideRGBColors": rgb,
            "overrideDisplayType": 0,
            "overrideColor": 6,
            "overrideColorR": 0.5,
            "overrideColorA": 0.75,
        },
    )
    _set_scalar("hand.overrideEnabled", True)
    _set_scalar("hand.overrideColor", 13)
    names = _color_attribute_names()
    before = editor.get_values("arm", "hand", names=names)
    assert not before["hand"]["overrideEnabled"]
    cmds.flushUndo()

    # タブ表示とフォーカス移動だけでは代表の親の色を引き続き表示する
    _show_color_tab(window)
    panel = window.color_attributes
    field = panel.rows[name].editor
    assert isinstance(field, (IntSliderSpinBox, FloatSliderSpinBox))
    enabled = panel.rows["overrideEnabled"].editor
    assert isinstance(enabled, BoolCheckBox)
    window.activateWindow()
    spin = field.spin_box
    spin.setFocus()
    _events()
    hand = window.controller_tree.topLevelItem(1)
    assert "親コントローラー" in hand.toolTip(0)
    assert not enabled.isChecked()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # Aだけを変えた場合も各本体のRGBと非表示の番号をすべて照合する
    value = 0.25 if rgb else 17
    if name in ("overrideColorG", "overrideColorB"):
        assert isinstance(field, FloatSliderSpinBox)
        field.spin_box.setSingleStep(0.25)
        if name == "overrideColorG":
            spin.stepBy(1)
        else:
            _wheel(spin, 120)
    else:
        _type_attribute(spin, str(value))
        _press(spin, qt.Qt.Key.Key_Return)
    _events()
    expected = {
        node: {
            **original,
            "overrideEnabled": True,
            "overrideRGBColors": rgb,
            name: value,
        }
        for node, original in before.items()
    }
    assert editor.get_values("arm", "hand", names=names) == expected
    assert enabled.isChecked() and "シェイプ" in hand.toolTip(0)
    assert cmds.getAttr("hand.overrideEnabled")
    assert cmds.getAttr("hand.overrideColor") == 13
    assert not cmds.getAttr("arm.overrideEnabled")
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert not enabled.isChecked() and "親コントローラー" in hand.toolTip(0)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == expected
    assert enabled.isChecked() and "シェイプ" in hand.toolTip(0)


def test_color_retyping_links_only_after_valid_input(
    window: CtrlShpEditorWindow,
) -> None:
    """未編集の確定や一部で範囲外になる演算と、色番号の再入力を区別する。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values(
        "arm", values={"overrideRGBColors": True, "overrideColor": 31}
    )
    editor.set_values("hand", values={"overrideColor": 6})
    _show_color_tab(window)
    field = window.color_attributes.rows["overrideColor"].editor
    assert isinstance(field, IntSliderSpinBox)
    spin = field.spin_box
    spin.setFocus()
    names = _color_attribute_names()
    before = editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()

    # 代表の値は範囲に収まっても、他の本体が上限を超えたら全体を変更しない
    _press(spin, qt.Qt.Key.Key_Return)
    _type_attribute(spin, "+=1")
    _press(spin, qt.Qt.Key.Key_Return)
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 同じ番号の再入力は、パレットで同じ色を選び直した場合と同じ扱いにする
    _type_attribute(spin, "6")
    _press(spin, qt.Qt.Key.Key_Return)
    _events()
    for values in editor.get_values("arm", "hand", names=names).values():
        assert values["overrideColor"] == 6
        assert values["overrideEnabled"] and not values["overrideRGBColors"]
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("blocked", ("overrideEnabled", "overrideRGBColors"))
def test_color_skips_incompatible_override_settings(
    window: CtrlShpEditorWindow, blocked: str
) -> None:
    """必要な設定が変更不可なら本体を除外し、設定済みなら色を編集できる。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values(
        "hand", values={"overrideRGBColors": True, "overrideEnabled": True}
    )
    source = "arm." + blocked
    driven = "armBDMainShape." + blocked
    cmds.connectAttr(source, driven)
    cmds.setAttr("handBDMainShape." + blocked, lock=True)
    _show_color_tab(window)
    field = window.color_attributes.rows["overrideColorA"].editor
    assert isinstance(field, FloatSliderSpinBox)
    names = _color_attribute_names()
    before = editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()

    field.spin_box.setValue(0.5)
    _events()
    after = editor.get_values("arm", "hand", names=names)
    assert after["arm"] == before["arm"]
    assert cmds.isConnected(source, driven)
    assert after["hand"] == {
        **before["hand"],
        "overrideEnabled": True,
        "overrideColorA": 0.5,
    }
    cmds.undo()
    _events()
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_index_drag_skips_locked_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """代表の色番号をロックしたまま他の本体へ入力し、1回のUndoで戻す。"""
    _select_cubes(window)
    cmds.setAttr("handBDMainShape.overrideColor", lock=True)
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    field = panel.rows["overrideColor"].editor
    assert isinstance(field, IntSliderSpinBox)
    cmds.flushUndo()
    field.slider.sliderPressed.emit()
    for index in (6, 13, 31):
        field.slider.setValue(index)
        _events()
        assert field.slider.isEnabled() and field.spin_box.value() == 0
        assert panel.colors.index_palette.current_index() == 0
        assert cmds.getAttr("armBDMainShape.overrideColor") == index
        assert cmds.getAttr("handBDMainShape.overrideColor") == 0
        assert cmds.getAttr("armBDMainShape.overrideEnabled")
        assert not cmds.getAttr("handBDMainShape.overrideEnabled")
    field.slider.sliderReleased.emit()
    cmds.undo()
    _events()
    assert cmds.getAttr("armBDMainShape.overrideColor") == 0
    assert not cmds.getAttr("armBDMainShape.overrideEnabled")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.select("hand", replace=True)
    _events()
    assert not field.spin_box.isEnabled() and not field.slider.isEnabled()


def test_color_arithmetic_rounds_each_index(
    window: CtrlShpEditorWindow,
) -> None:
    """色番号ごとに四捨五入し、除算の中間値も正しい番号で表示する。"""
    _select_cubes(window)
    window.editor.set_values(
        "arm", values={"overrideColor": 3, "overrideRGBColors": True}
    )
    window.editor.set_values("hand", values={"overrideColor": 13})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    field = panel.rows["overrideColor"].editor
    assert isinstance(field, IntSliderSpinBox)
    for text, arm, hand in (
        ("+=2", 5, 15),
        ("-=1", 2, 12),
        ("*=1.5", 5, 20),
        ("/=6", 1, 2),
    ):
        _type_attribute(field.spin_box, text)
        _press(field.spin_box, qt.Qt.Key.Key_Return)
        assert panel.colors.index_palette.current_index() == hand
        for ctrl, expected in (("arm", arm), ("hand", hand)):
            prefix = ctrl + "BDMainShape."
            assert cmds.getAttr(prefix + "overrideColor") == expected
            assert cmds.getAttr(prefix + "overrideEnabled")
            assert not cmds.getAttr(prefix + "overrideRGBColors")
        cmds.undo()
        _events()
        assert panel.colors.index_palette.current_index() == 13
        assert not cmds.getAttr("armBDMainShape.overrideEnabled")
        assert cmds.getAttr("armBDMainShape.overrideRGBColors")


@pytest.mark.parametrize("first_shape", ("Cube", "Circle"))
def test_color_value_drag_uses_index_step_without_step_field(
    window: CtrlShpEditorWindow, first_shape: str
) -> None:
    """Step欄のない色番号をホイールの刻み幅で動かし、各本体の端で止める。"""
    _select_cubes(window)
    window.editor.set_shape("arm", shape_type=first_shape)
    window.editor.set_values("arm", values={"overrideColor": 30})
    window.editor.set_values("hand", values={"overrideColor": 3})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    row = panel.rows["overrideColor"]
    field = row.editor
    assert isinstance(field, IntSliderSpinBox)
    step = field.spin_box.singleStep()
    kind = qt.QEvent.Type
    cmds.flushUndo()

    _attribute_mouse(row.name_label, kind.MouseButtonPress)
    _attribute_mouse(row.name_label, kind.MouseMove, 20)
    assert window.findChild(ValueLadder) is None
    assert field.spin_box.value() == 3 + 2 * step
    assert panel.colors.index_palette.current_index() == 3 + 2 * step
    assert cmds.getAttr("armBDMainShape.overrideColor") == 31
    _attribute_mouse(row.name_label, kind.MouseButtonRelease, -50)
    assert cmds.getAttr("armBDMainShape.overrideColor") == 30 - 5 * step
    assert panel.colors.index_palette.current_index() == 0
    assert cmds.getAttr("handBDMainShape.overrideEnabled")
    assert cmds.getAttr("armBDMainShape.overrideEnabled")
    cmds.undo()
    _events()
    assert not cmds.getAttr("handBDMainShape.overrideEnabled")
    assert not cmds.getAttr("armBDMainShape.overrideEnabled")
    assert cmds.getAttr("armBDMainShape.overrideColor") == 30
    assert panel.colors.index_palette.current_index() == 3
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_switch_connected_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """接続元の遅延更新が次の代表の色や入力可否を上書きしない。"""
    _select_cubes(window)
    window.editor.set_values("arm", "hand", values={"overrideRGBColors": True})
    source = "arm.overrideColorR"
    driven = "handBDMainShape.overrideColorR"
    editable = "armBDMainShape.overrideColorR"
    _set_scalar(source, 0.25)
    _set_scalar(editable, 0.5)
    cmds.connectAttr(source, driven)
    cmds.select("hand", replace=True)
    _show_color_tab(window)
    red = window.color_attributes.rows["overrideColorR"].editor
    assert isinstance(red, FloatSliderSpinBox)
    assert red.spin_box.value() == 0.25
    assert not red.spin_box.isEnabled() and not red.slider.isEnabled()

    # 接続元の変更通知を処理する前に、入力可能な別の代表へ付け替える
    _set_scalar(source, 0.75)
    cmds.select("arm", replace=True)
    window.refresh()
    assert window.color_attributes.controller_names == ("arm",)
    _events()
    assert red.spin_box.isEnabled() and red.slider.isEnabled()
    assert red.spin_box.value() == 0.5
    red.spin_box.setValue(1.0)
    _events()
    assert cmds.getAttr(editable) == 1
    assert cmds.getAttr(driven) == 0.75 and cmds.isConnected(source, driven)

    # 元の代表に戻ると、接続先の最新値とその後の外部変更を反映する
    cmds.select("hand", replace=True)
    _events()
    assert not red.spin_box.isEnabled() and not red.slider.isEnabled()
    assert red.spin_box.value() == 0.75
    _set_scalar(source, 0.125)
    _events()
    assert red.spin_box.value() == 0.125


@pytest.mark.parametrize("button", (_LEFT, _MIDDLE))
def test_color_drag_cancel_restores_settings(
    window: CtrlShpEditorWindow, button: qt.Qt.MouseButton
) -> None:
    """属性名からの加算・乗算を取り消すと、色と各本体の設定が元に戻る。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"overrideColorB": 0.125})
    editor.set_values(
        "hand",
        values={
            "overrideEnabled": True,
            "overrideRGBColors": True,
            "overrideColorB": 0.25,
        },
    )
    _show_color_tab(window)
    row = window.color_attributes.rows["overrideColorB"]
    assert isinstance(row.editor, FloatSliderSpinBox)
    row.editor.spin_box.setSingleStep(0.125)
    names = _color_attribute_names()
    before = editor.get_values("arm", "hand", names=names)
    label = row.name_label
    kind = qt.QEvent.Type
    dx = 10 if button == _LEFT else 150
    cmds.flushUndo()

    _attribute_mouse(label, kind.MouseButtonPress, button=button)
    _attribute_mouse(label, kind.MouseMove, dx, button=button)
    assert cmds.getAttr("armBDMainShape.overrideColorB") == 0.25
    assert cmds.getAttr("armBDMainShape.overrideEnabled")
    assert cmds.getAttr("armBDMainShape.overrideRGBColors")
    _press(label, qt.Qt.Key.Key_Escape)
    _attribute_mouse(label, kind.MouseButtonRelease, dx, button=button)
    assert editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.undoInfo(query=True, redoQueueEmpty=True)


def test_color_value_drag_skips_connected_representative(
    window: CtrlShpEditorWindow,
) -> None:
    """代表の色成分に入力接続があっても、他の本体だけを編集できる。"""
    _select_cubes(window)
    window.editor.set_values("hand", values={"overrideRGBColors": True})
    window.editor.set_values("arm", values={"overrideColorR": 0.25})
    _set_scalar("arm.overrideColorR", 0.5)
    cmds.connectAttr("arm.overrideColorR", "handBDMainShape.overrideColorR")
    _show_color_tab(window)
    row = window.color_attributes.rows["overrideColorR"]
    assert isinstance(row.editor, FloatSliderSpinBox)
    row.editor.spin_box.setSingleStep(0.125)
    kind = qt.QEvent.Type
    cmds.flushUndo()

    _attribute_mouse(row.name_label, kind.MouseButtonPress)
    _attribute_mouse(row.name_label, kind.MouseMove, 10)
    assert row.editor.spin_box.value() == 0.5
    assert cmds.getAttr("armBDMainShape.overrideColorR") == 0.375
    assert cmds.getAttr("armBDMainShape.overrideEnabled")
    assert cmds.getAttr("armBDMainShape.overrideRGBColors")
    _attribute_mouse(row.name_label, kind.MouseButtonRelease, 10)
    assert not cmds.getAttr("handBDMainShape.overrideEnabled")
    assert cmds.getAttr("handBDMainShape.overrideColorR") == 0.5
    assert cmds.isConnected(
        "arm.overrideColorR", "handBDMainShape.overrideColorR"
    )
    cmds.undo()
    _events()
    assert cmds.getAttr("armBDMainShape.overrideColorR") == 0.25
    assert not cmds.getAttr("armBDMainShape.overrideEnabled")
    assert not cmds.getAttr("armBDMainShape.overrideRGBColors")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_color_multiplier_drag_rounds_from_initial_index(
    window: CtrlShpEditorWindow,
) -> None:
    """属性名から色番号を半分にしても、その丸めを次の倍率に持ち越さない。"""
    _select_cubes(window)
    window.editor.set_values("arm", values={"overrideColor": 3})
    window.editor.set_values("hand", values={"overrideColor": 13})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    field = panel.rows["overrideColor"].editor
    assert isinstance(field, IntSliderSpinBox)
    label = panel.rows["overrideColor"].name_label
    kind = qt.QEvent.Type
    cmds.flushUndo()
    _attribute_mouse(label, kind.MouseButtonPress, button=_MIDDLE)
    for dx, arm, hand in ((-150, 2, 7), (150, 6, 26)):
        _attribute_mouse(label, kind.MouseMove, dx, button=_MIDDLE)
        assert window.findChild(ValueLadder) is None
        assert field.spin_box.value() == hand
        assert panel.colors.index_palette.current_index() == hand
        assert cmds.getAttr("armBDMainShape.overrideColor") == arm
        assert cmds.getAttr("handBDMainShape.overrideColor") == hand
    _attribute_mouse(label, kind.MouseButtonRelease, 150, button=_MIDDLE)
    assert cmds.getAttr("handBDMainShape.overrideEnabled")
    cmds.undo()
    _events()
    assert not cmds.getAttr("handBDMainShape.overrideEnabled")
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr("armBDMainShape.overrideColor") == 3
    assert panel.colors.index_palette.current_index() == 13


def test_color_arithmetic_uses_unclipped_rgb(
    window: CtrlShpEditorWindow,
) -> None:
    """スライダー範囲外のRGBも実値を使い、選択した本体をRGB表示に揃える。"""
    _select_cubes(window)
    window.editor.set_values("arm", values={"overrideColorR": 1.25})
    window.editor.set_values(
        "hand", values={"overrideRGBColors": True, "overrideColorR": 1.5}
    )
    _show_color_tab(window)
    _click_attribute(window, "overrideColorR")
    _click_attribute(window, "overrideColorA", _CTRL)
    red = window.color_attributes.rows["overrideColorR"].editor
    assert isinstance(red, FloatSliderSpinBox)
    _type_attribute(red.spin_box, "/=2")
    _press(red.spin_box, qt.Qt.Key.Key_Return)
    for ctrl, expected in (("arm", 0.625), ("hand", 0.75)):
        prefix = ctrl + "BDMainShape."
        assert cmds.getAttr(prefix + "overrideColorR") == expected
        assert cmds.getAttr(prefix + "overrideColorA") == 0.5
        assert cmds.getAttr(prefix + "overrideEnabled")
        assert cmds.getAttr(prefix + "overrideRGBColors")


def test_color_rgb_drag_multiple_components(
    window: CtrlShpEditorWindow,
) -> None:
    """Sliderで複数行を調整し、未選択成分を保ったままRGBを有効にする。"""
    _select_cubes(window)
    window.editor.set_values("hand", values={"overrideRGBColors": True})
    _show_color_tab(window)
    panel = window.color_attributes
    assert panel.colors is not None
    _click_attribute(window, "overrideColorR")
    _click_attribute(window, "overrideColorG", _CTRL)
    red = panel.rows["overrideColorR"].editor
    assert isinstance(red, FloatSliderSpinBox)
    names = _color_attribute_names()
    before = window.editor.get_values("arm", "hand", names=names)
    cmds.flushUndo()
    red.slider.sliderPressed.emit()
    for value in (0.25, 0.5):
        red.slider.setValue(round(red.slider.maximum() * value))
        _events()
        for node in ("arm", "hand"):
            prefix = node + "BDMainShape."
            assert cmds.getAttr(prefix + "overrideColorR") == value
            assert cmds.getAttr(prefix + "overrideColorG") == value
            assert cmds.getAttr(prefix + "overrideColorB") == 0
            assert cmds.getAttr(prefix + "overrideColorA") == 1
            assert cmds.getAttr(prefix + "overrideEnabled")
            assert cmds.getAttr(prefix + "overrideRGBColors")
    red.slider.sliderReleased.emit()
    assert panel.colors.swatch.text() == "#808000"
    cmds.undo()
    _events()
    assert panel.colors.swatch.text() == "#000000"
    assert window.editor.get_values("arm", "hand", names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _tree_label(row: qt.QTreeWidgetItem) -> str:
    """有効な登録のツールチップから名前に続く形状名を取得する。"""
    lines = row.toolTip(0).splitlines()
    assert lines[0] == row.text(0)
    return lines[1]


def _assert_blank_decoration(row: qt.QTreeWidgetItem) -> None:
    """本体を特定できない行では形状も色も描かず同じ幅の余白を残す。"""
    pixmap = row.data(0, qt.Qt.ItemDataRole.DecorationRole)
    assert isinstance(pixmap, qt.QPixmap)
    assert pixmap.size() == qt.QSize(32, 16)
    image = pixmap.toImage()
    assert all(
        not image.pixelColor(x, y).alpha()
        for y in range(image.height())
        for x in range(image.width())
    )


def _tree_swatch(row: qt.QTreeWidgetItem) -> qt.QImage:
    """選択時の画像も照合し、形状の右側にある従来の色見本を切り出す。"""
    icon = row.icon(0)
    assert not icon.isNull()
    size = qt.QSize(32, 16)
    image = icon.pixmap(size).toImage()
    assert image.size() == size
    assert image == icon.pixmap(size, qt.QIcon.Mode.Selected).toImage()
    return image.copy(18, 1, 14, 14)


def _assert_empty_swatch(row: qt.QTreeWidgetItem) -> None:
    """形状アイコンだけの行で色見本の領域が透明なことを確認する。"""
    image = _tree_swatch(row)
    assert all(
        not image.pixelColor(x, y).alpha()
        for y in range(image.height())
        for x in range(image.width())
    )


def _swatch_line(row: qt.QTreeWidgetItem) -> tuple[qt.QColor, ...]:
    """色見本の中央を横切る画素で、塗りつぶしと枠線の両方を検証する。"""
    image = _tree_swatch(row)
    return tuple(
        image.pixelColor(x, image.height() // 2) for x in range(image.width())
    )


@pytest.fixture(params=("keep", "release"))
def tab_watch_policy(
    request: pytest.FixtureRequest, window: CtrlShpEditorWindow
) -> Iterator[str]:
    """計測と同じ2方式で、タブに戻った時点の操作結果を照合する。"""
    from scripts._stage4_tabs import tab_policy

    policy = str(request.param)
    with tab_policy(policy, window=window):
        yield policy


def test_tabs_revisit_after_hidden_changes(
    window: CtrlShpEditorWindow, tab_watch_policy: str
) -> None:
    """同じ代表のまま、非表示中に変わった単位・ロック・接続・方式を再訪時に表示する。"""
    _select_cubes(window)
    cmds.select("hand", replace=True)
    _events()
    _offset_editor(window).setSingleStep(0.25)
    _set_scalar("handBDMainShape.overrideEnabled", True)
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    shape = window.shape_attributes
    original_binding = shape.rows["offset1P"].binding
    assert not window.draw_attributes.rows and not window.color_attributes.rows
    _show_color_tab(window)
    _show_draw_tab(window)
    assert original_binding.is_disposed == (tab_watch_policy == "release")
    original = str(cmds.currentUnit(query=True, linear=True))
    try:
        # 形状とカラーを離れていても、ツリーの色見本は接続元に追従する
        cmds.currentUnit(linear="m")
        _set_scalar("handBDMainShape.offset1P", 2.0)
        cmds.setAttr("handBDMainShape.offset1P", lock=True)
        _set_scalar("handBDMainShape.part", True)
        _set_scalar("handBDMainShape.partType", 1)
        cmds.connectAttr(
            "arm.overrideColorR", "handBDMainShape.overrideColorR"
        )
        _set_scalar("arm.overrideColorR", 1.0)
        _events()
        hand = window.controller_tree.topLevelItem(1)
        assert qt.QColor("red") in _swatch_line(hand)

        # 距離の表示単位と保存したStepを区別し、入力可否も確認する
        window.tabs.setCurrentIndex(0)
        _events()
        assert (shape.rows["offset1P"].binding is original_binding) == (
            tab_watch_policy == "keep"
        )
        assert shape.rows["partMainSize"].isVisible()
        assert shape.rows["offset1P"].input_indicator.input_state == "locked"
        field = _offset_editor(window)
        assert field.spin_box.value() == 2 and not field.spin_box.isEnabled()
        assert field.singleStep() == 0.25
        _show_color_tab(window)
        red = window.color_attributes.rows["overrideColorR"].editor
        assert isinstance(red, FloatSliderSpinBox)
        assert red.spin_box.value() == 1
        assert not red.spin_box.isEnabled() and not red.slider.isEnabled()
    finally:
        cmds.currentUnit(linear=original)
        _events()


@pytest.mark.usefixtures("tab_watch_policy")
def test_tabs_revisit_after_target_change_and_close(
    window: CtrlShpEditorWindow,
) -> None:
    """下書きを次の代表に持ち越さず、往復後の編集は1回で戻り、終了時に監視が残らない。"""
    _select_cubes(window)
    _set_scalar("armBDMainShape.offset1P", 2.0)
    window.activateWindow()
    field = _offset_editor(window)
    field.setSingleStep(0.25)
    _type_attribute(field.spin_box, "*=")
    assert "=" in field.spin_box.text()
    _show_color_tab(window)
    window.tabs.setCurrentIndex(0)
    _events()
    field = _offset_editor(window)
    assert "=" not in field.spin_box.text()
    assert field.spin_box.value() == 0.5
    _type_attribute(field.spin_box, "*=")
    _show_color_tab(window)
    cmds.select("arm", replace=True)
    _events()
    assert not _watched_names(window.shape_attributes.rows)
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    cmds.flushUndo()

    # 最初の代表変更と、その後の同じ代表での往復を区別する
    panels = (
        window.shape_attributes,
        window.draw_attributes,
        window.color_attributes,
    )
    bindings: list[MayaAttributeBinding] = []
    for index in (1, 0, 2, 1, 0, 2, 1, 0):
        window.tabs.setCurrentIndex(index)
        _events()
        panel = panels[index]
        assert panel.controller_names == ("arm",)
        bindings.extend(row.binding for row in panel.rows.values())
        if index == 0:
            field = _offset_editor(window)
            assert "=" not in field.spin_box.text()
            assert field.spin_box.value() == 2 and field.singleStep() == 0.25

    # 復帰後の一入力が重複せず、前の代表にも書き込まれない
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    field.spin_box.stepBy(1)
    _events()
    assert cmds.getAttr("armBDMainShape.offset1P") == 2.25
    assert cmds.getAttr("handBDMainShape.offset1P") == 0.5
    cmds.undo()
    _events()
    assert field.spin_box.value() == 2
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    window.dock_closed.emit()
    assert all(binding.is_disposed for binding in bindings)


def test_stage4_edit_recreate_and_resume(window: CtrlShpEditorWindow) -> None:
    """3タブとMayaから編集した各本体を一括で再作成し、履歴を往復して再編集する。"""
    _select_cubes(window)
    editor = window.editor
    editor.set_values("arm", values={"offset1P": 0.5})
    editor.set_values("hand", values={"offset1P": 1.5})
    _events()

    # 形状は各開始値の2倍にして、描画とインデックスカラーを両方へ適用する
    label = window.shape_attributes.rows["offset1P"].name_label
    kind = qt.QEvent.Type
    _attribute_mouse(label, kind.MouseButtonPress, button=_MIDDLE)
    _attribute_mouse(label, kind.MouseMove, 150, button=_MIDDLE)
    _attribute_mouse(label, kind.MouseButtonRelease, 150, button=_MIDDLE)
    _show_draw_tab(window)
    width = window.draw_attributes.rows["drawWidth"].editor
    assert isinstance(width, FloatValueStepSpinBox)
    width.spin_box.setValue(3.5)
    _show_color_tab(window)
    colors = window.color_attributes.colors
    assert colors is not None
    colors.index_palette.button(17).click()
    _events()

    # 非代表の線幅と代表のカラーを別々に上書きし、再選択せずに最新値を確認する
    _set_scalar("armBDMainShape.drawWidth", 2.5)
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    _set_scalar("handBDMainShape.overrideColorB", 1.0)
    _events()
    assert colors.swatch.text() == "#0000FF"
    latest = editor.get_values("arm", "hand")
    assert [v["offset1P"] for v in latest.values()] == [1.0, 3.0]
    assert [v["drawWidth"] for v in latest.values()] == [2.5, 3.5]
    window.tabs.setCurrentIndex(0)
    _events()
    tree = window.controller_tree
    arm, hand = tree.topLevelItem(0), tree.topLevelItem(1)

    def check_shapes(present: bool) -> None:
        """実属性・色見本・代表の値と選択が同じ履歴位置を示すことを確認する。"""
        _events()
        _assert_synced(window, "arm", "hand")
        assert tree.selection() == ("arm", "hand")
        label = window.shape_combo.currentText()
        assert _tree_label(arm) == _tree_label(hand) == label
        if present:
            assert label == "Cube"
            assert editor.get_values("arm", "hand") == latest
            assert _offset_editor(window).spin_box.value() == 3.0
            assert "17" in arm.toolTip(0) and "RGB" in hand.toolTip(0)
            assert qt.QColor("blue") in _swatch_line(hand)
        else:
            assert label == "None" and not cmds.ls(type="bdCtrlShp_Cube")
            _assert_blank_decoration(arm)
            _assert_blank_decoration(hand)

    # 削除と再作成は各1回のUndoで戻り、表示の同期は履歴を増やさない
    check_shapes(True)
    cmds.flushUndo()
    _activate_shape(window, "None")
    check_shapes(False)
    _activate_shape(window, "Cube")
    check_shapes(True)
    cmds.undo()
    check_shapes(False)
    cmds.undo()
    check_shapes(True)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    check_shapes(False)
    cmds.redo()
    check_shapes(True)

    # 再作成された本体への演算入力も一度だけ適用し、外部変更にも追従する
    spin = _offset_editor(window).spin_box
    _type_attribute(spin, "*=0.5")
    _press(spin, qt.Qt.Key.Key_Return)
    _events()
    assert cmds.getAttr("armBDMainShape.offset1P") == 0.5
    assert cmds.getAttr("handBDMainShape.offset1P") == 1.5
    cmds.undo()
    check_shapes(True)
    _set_scalar("handBDMainShape.offset1P", 2.25)
    _events()
    assert _offset_editor(window).spin_box.value() == 2.25
    _assert_synced(window, "arm", "hand")


def test_tree_appearance_shape_lifecycle(window: CtrlShpEditorWindow) -> None:
    """作成・削除と親の欠損を区別し、グループの名前とアイコンを保つ。"""
    editor = window.editor
    folder = editor.create_group("Body")
    editor.add_controllers("arm", parent=folder)
    _set_scalar("arm.overrideEnabled", True)
    _set_scalar("arm.overrideColor", 13)
    cmds.select("arm", replace=True)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    row = root.child(0)
    assert tree.columnCount() == 1
    assert root.text(0) == "Body"
    assert not root.icon(0).isNull()
    folder_icon = root.icon(0).cacheKey()
    height = tree.visualItemRect(root).height()
    assert (row.text(0), _tree_label(row)) == ("arm", "None")
    _assert_blank_decoration(row)
    _activate_shape(window, "Cube")
    assert _tree_label(row) == "Cube" and "13" in row.toolTip(0)
    assert tree.visualItemRect(row).height() == height
    _activate_shape(window, "None")
    assert _tree_label(row) == "None"
    _assert_blank_decoration(row)
    cmds.undo()
    _events()
    assert _tree_label(row) == "Cube" and "13" in row.toolTip(0)

    # 登録先そのものが消えた場合は本体なしを示すNoneも残さない
    cmds.delete("arm")
    _events()
    assert row.isDisabled()
    _assert_blank_decoration(row)
    assert row.toolTip(0) == "arm\nシーンにコントローラーがありません"
    cmds.undo()
    _events()
    assert not row.isDisabled() and _tree_label(row) == "Cube"
    assert "13" in row.toolTip(0)
    assert root.icon(0).cacheKey() == folder_icon
    assert tree.visualItemRect(root).height() == height


def test_selection_refresh_rebinds_recreated_controller(
    window: CtrlShpEditorWindow,
) -> None:
    """選択名と順序が同じでも、同名で作り直した親と本体の値や色を監視する。"""
    _select_cubes(window)
    cmds.delete("hand")
    cmds.createNode("joint", name="hand", skipSelect=True)
    cmds.createNode(
        "bdCtrlShp_Cube",
        name="handBDMainShape",
        parent="hand",
        skipSelect=True,
    )
    _set_scalar("handBDMainShape.offset1P", 3.0)
    cmds.select("arm", "hand", replace=True)
    _events()
    _assert_synced(window, "arm", "hand")
    assert _offset_editor(window).spin_box.value() == 3

    # 復帰後に変更した親の色と本体の値が、それぞれの表示に届く
    _set_scalar("hand.overrideEnabled", True)
    _set_scalar("hand.overrideColor", 13)
    _set_scalar("handBDMainShape.offset1P", 4.0)
    _events()
    row = window.controller_tree.topLevelItem(1)
    assert _tree_label(row) == "Cube" and "13" in row.toolTip(0)
    assert _offset_editor(window).spin_box.value() == 4


def test_tree_appearance_reparent_and_multiple(
    window: CtrlShpEditorWindow,
) -> None:
    """補助シェイプと本体を区別し、本体の親変更で新旧両方の行を更新する。"""
    cmds.loadPlugin("bdUtilNodes", quiet=True)
    cmds.createNode(
        "bdCtrlShp_FocusBoundingBox", parent="arm", skipSelect=True
    )
    cmds.createNode("bdCtrlShp_DeformableCube", parent="hand", skipSelect=True)
    window.editor.add_controllers("arm", "hand")
    window.refresh()
    tree = window.controller_tree
    arm = tree.topLevelItem(0)
    hand = tree.topLevelItem(1)
    assert _tree_label(arm) == "None"
    _assert_blank_decoration(arm)
    assert _tree_label(hand) == "DeformableCube"
    _assert_empty_swatch(hand)
    shape = cmds.createNode("bdCtrlShp_Sphere", parent="arm", skipSelect=True)
    _set_scalar(f"{shape}.overrideEnabled", True)
    _set_scalar(f"{shape}.overrideRGBColors", True)
    _events()
    assert _tree_label(arm) == "Sphere" and not arm.icon(0).isNull()

    # 選択変更やUndoイベントを伴わないDAGの付け替えを検証する
    selection = om.MSelectionList()
    selection.add(shape)
    selection.add("hand")
    modifier = om.MDagModifier()
    modifier.reparentNode(
        selection.getDependNode(0), selection.getDependNode(1)
    )
    modifier.doIt()
    _events()
    assert _tree_label(arm) == "None"
    assert _tree_label(hand) == "本体が複数"
    _assert_blank_decoration(arm)
    _assert_blank_decoration(hand)
    modifier.undoIt()
    _events()
    assert (
        _tree_label(arm) == "Sphere" and _tree_label(hand) == "DeformableCube"
    )
    assert not arm.icon(0).isNull()
    _assert_empty_swatch(hand)


def test_tree_appearance_rgb_source(window: CtrlShpEditorWindow) -> None:
    """未選択の行で親の赤枠、本体の青、色指定なしの非表示を切り替える。"""
    _select_cubes(window)
    cmds.select("hand", replace=True)
    _events()
    row = window.controller_tree.topLevelItem(0)
    hand = window.controller_tree.topLevelItem(1)
    shared = row.icon(0).cacheKey()
    assert hand.icon(0).cacheKey() == shared
    _assert_empty_swatch(row)
    assert "色指定なし" in row.toolTip(0)

    _set_scalar("arm.overrideEnabled", True)
    _set_scalar("arm.overrideRGBColors", True)
    _set_scalar("arm.overrideColorR", 1.0)
    _events()
    frame = _swatch_line(row)
    assert not frame[len(frame) // 2].alpha()
    assert qt.QColor("red") in frame
    assert "親コントローラー" in row.toolTip(0) and "RGB" in row.toolTip(0)

    _set_scalar("armBDMainShape.overrideEnabled", True)
    _set_scalar("armBDMainShape.overrideColorB", 1.0)
    _set_scalar("armBDMainShape.overrideRGBColors", True)
    _events()
    filled = _swatch_line(row)
    assert filled[len(filled) // 2] == qt.QColor("blue")
    assert "シェイプ" in row.toolTip(0) and "RGB" in row.toolTip(0)
    # 行固有の色を重ねても、形状や他の行の共用画像は変わらない
    assert row.icon(0).cacheKey() != shared
    assert hand.icon(0).cacheKey() == shared
    _assert_empty_swatch(hand)
    assert row.icon(0).pixmap(32, 16).toImage().copy(
        0, 0, 16, 16
    ) == hand.icon(0).pixmap(32, 16).toImage().copy(0, 0, 16, 16)

    # 単独の形状属性を更新した直後でも、RGBの複合親への変更を見落とさない
    _set_scalar("armBDMainShape.offset1P", 3.0)
    set_color = cast(Callable[..., None], cmds.setAttr)
    set_color("armBDMainShape.overrideColorRGB", 1, 1, 0, type="float3")
    _events()
    assert _swatch_line(row)[len(filled) // 2] == qt.QColor("yellow")

    # インデックス0は色指定なしでも親の色を引き継がない
    _set_scalar("armBDMainShape.overrideRGBColors", False)
    _events()
    _assert_empty_swatch(row)
    assert row.icon(0).cacheKey() == shared
    assert "インデックス 0" in row.toolTip(0)
    assert "色指定なし" in row.toolTip(0)
    _set_scalar("armBDMainShape.overrideEnabled", False)
    _events()
    assert _swatch_line(row) == frame
    _assert_synced(window, "hand")


def test_tree_appearance_palette_undo(window: CtrlShpEditorWindow) -> None:
    """パレットの一括編集を全行へ反映し、Undo／Redoで元の設定元も復元する。"""
    _select_cubes(window)
    tree = window.controller_tree
    arm = tree.topLevelItem(0)
    hand = tree.topLevelItem(1)
    _set_scalar("hand.overrideEnabled", True)
    _set_scalar("hand.overrideColor", 13)
    _show_color_tab(window)
    colors = window.color_attributes.colors
    assert colors is not None
    before = arm.toolTip(0), hand.toolTip(0)
    assert "親コントローラー" in before[1] and "13" in before[1]
    cmds.flushUndo()
    colors.index_palette.button(17).click()
    _events()
    after = arm.toolTip(0), hand.toolTip(0)
    assert all("シェイプ" in text and "17" in text for text in after)
    cmds.undo()
    _events()
    assert (arm.toolTip(0), hand.toolTip(0)) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _events()
    assert (arm.toolTip(0), hand.toolTip(0)) == after
    _assert_synced(window, "arm", "hand")


def test_tree_appearance_preserves_filtered_view(
    window: CtrlShpEditorWindow,
) -> None:
    """非表示の間に変えた色と形状を検索解除時に示し、表示位置を保つ。"""
    for i in range(40):
        window.editor.create_group(f"handGroup{i}")
    window.editor.add_controllers("arm", "hand")
    cmds.select("hand", replace=True)
    window.refresh()
    tree = window.controller_tree
    arm = tree.topLevelItem(40)
    hand = tree.topLevelItem(41)
    window.search_edit.setText("hand")
    _events()
    bar = tree.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    position = bar.value()
    assert position > 0 and arm.isHidden()

    window.editor.set_shape("arm", "hand", shape_type="Cube")
    window.editor.set_values(
        "arm", "hand", values={"overrideEnabled": True, "overrideColor": 6}
    )
    _events()
    assert _tree_label(hand) == "Cube" and "6" in hand.toolTip(0)
    assert bar.value() == position and arm.isHidden()
    assert hand.isSelected() and window.search_edit.text() == "hand"
    window.search_edit.clear()
    _events()
    assert not arm.isHidden() and _tree_label(arm) == "Cube"
    assert "6" in arm.toolTip(0)
    _assert_synced(window, "hand")


def test_tree_appearance_external_undo_keeps_scroll(
    window: CtrlShpEditorWindow,
) -> None:
    """シェイプを削除したUndoが同じMaya選択を通知しても、選択行へ戻らない。"""
    _select_cubes(window)
    cmds.select("hand", replace=True)
    for i in range(50):
        window.editor.create_group(f"Group{i}")
    window.refresh()
    _events()
    tree = window.controller_tree
    row = tree.topLevelItem(0)
    bar = tree.verticalScrollBar()
    bar.setValue(bar.maximum() // 2)
    position = bar.value()
    assert position > 0

    cmds.delete("armBDMainShape")
    _events()
    assert _tree_label(row) == "None" and bar.value() == position
    cmds.undo()
    _events()
    assert _tree_label(row) == "Cube" and bar.value() == position
    cmds.redo()
    _events()
    assert _tree_label(row) == "None" and bar.value() == position
    _assert_synced(window, "hand")


def test_tree_appearance_namespace_and_rename(
    window: CtrlShpEditorWindow,
) -> None:
    """同じ短名の別リグや改名前の通知が残らず、移動後も同じ本体を監視する。"""
    _select_cubes(window)
    editor = window.editor
    tree = window.controller_tree
    _set_scalar("armBDMainShape.overrideEnabled", True)
    _set_scalar("armBDMainShape.overrideColor", 17)
    editor.set_namespace("Rig:Sub")
    editor.add_controllers("arm")
    cmds.createNode("bdCtrlShp_Sphere", parent="Rig:Sub:arm", skipSelect=True)
    _set_scalar("Rig:Sub:arm.overrideEnabled", True)
    _set_scalar("Rig:Sub:arm.overrideColor", 6)
    window.refresh()
    _events()
    row = tree.topLevelItem(0)
    assert _tree_label(row) == "Sphere" and "6" in row.toolTip(0)
    _set_scalar("armBDMainShape.overrideColor", 13)
    _events()
    assert "6" in row.toolTip(0)
    editor.set_namespace(":")
    window.refresh()
    row = tree.topLevelItem(0)
    assert _tree_label(row) == "Cube" and "13" in row.toolTip(0)

    cmds.rename("arm", "upperArm")
    _events()
    assert "upperArm" in row.toolTip(0) and "13" in row.toolTip(0)
    editor.group_items("upperArm")
    window.refresh()
    _events()
    row = tree.topLevelItem(0).child(0)
    assert _tree_label(row) == "Cube" and "13" in row.toolTip(0)
    _set_scalar("upperArmBDMainShape.overrideColor", 19)
    _events()
    assert "19" in row.toolTip(0)


def test_tree_appearance_connected_color(window: CtrlShpEditorWindow) -> None:
    """接続元からの変更も反映し、関係のない行の色見本は再生成しない。"""
    _select_cubes(window)
    tree = window.controller_tree
    arm, hand = tree.topLevelItem(0), tree.topLevelItem(1)
    assert {(i.row(), i.column()) for i in tree.selectedIndexes()} == {
        (0, 0),
        (1, 0),
    }
    _set_scalar("handBDMainShape.overrideEnabled", True)
    _set_scalar("handBDMainShape.overrideRGBColors", True)
    _events()
    assert not hand.icon(0).isNull()
    previous = hand.icon(0).cacheKey()
    _set_scalar("armBDMainShape.overrideEnabled", True)
    _set_scalar("armBDMainShape.overrideRGBColors", True)
    cmds.connectAttr("hand.translateX", "armBDMainShape.overrideColorR")
    _events()
    assert qt.QColor("black") in _swatch_line(arm)
    _set_scalar("hand.translateX", 1.0)
    _events()
    assert qt.QColor("red") in _swatch_line(arm)
    assert hand.icon(0).cacheKey() == previous
    _assert_synced(window, "arm", "hand")


def test_tree_selection_sync(window: CtrlShpEditorWindow) -> None:
    """Mayaからは共通部分だけを反映し、ツリー外の選択を上書きしない。"""
    tree = window.controller_tree
    cmds.select("arm", "hand", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    assert tree.topLevelItemCount() == 2

    # 別リグの同名ノードや接続元だけを選んだ場合には編集対象を保つ
    cmds.select("hand", "armMatrix", replace=True)
    _events()
    assert tree.selectedItems() == [tree.topLevelItem(1)]
    assert tree.topLevelItem(1).text(0) == "hand"
    assert cmds.ls(selection=True) == ["hand", "armMatrix"]
    cmds.select("Rig:arm", "armMatrix", replace=True)
    _events()
    assert tree.selectedItems() == [tree.topLevelItem(1)]

    # 選択済みの行も再クリックでMaya側の選択を戻せる
    tree.itemClicked.emit(tree.topLevelItem(1), 0)
    _events()
    assert cmds.ls(selection=True) == ["hand"]

    # UIから複数選択し、登録だけをまとめて解除する
    tree.topLevelItem(0).setSelected(True)
    _events()
    assert set(cmds.ls(selection=True)) == {"arm", "hand"}
    _trigger(window, "コントローラー/解除")
    assert tree.topLevelItemCount() == 0
    assert cmds.objExists("arm") and cmds.objExists("hand")


def test_tree_ctrl_toggles_group_and_descendants(
    window: CtrlShpEditorWindow,
) -> None:
    """親を選択したまま子の一部を外し、枝単位で選択を追加・解除する。"""
    editor = window.editor
    arm = editor.create_group("Arm")
    left = editor.create_group("L", parent=arm)
    right = editor.create_group("R", parent=arm)
    cmds.createNode("transform", name="wrist", skipSelect=True)
    editor.add_controllers("arm", "hand", parent=left)
    editor.add_controllers("wrist", parent=right)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    l_row, r_row = root.child(0), root.child(1)
    hand = l_row.child(1)

    # Mayaから選択通知が返った後も、親と自動選択された子孫を維持する
    _click_row(tree, root)
    _assert_synced(window, "arm", "hand", "wrist")
    assert tree.selection() == (arm,)
    assert len(tree.selectedItems()) == 6
    assert not _menu_actions(window)["コントローラー/解除"].isEnabled()

    # Ctrlで1行、次に子グループ全体を外す
    _click_row(tree, hand, modifiers=_CTRL)
    _assert_synced(window, "arm", "wrist")
    assert root.isSelected() and l_row.isSelected() and not hand.isSelected()
    _click_row(tree, r_row, modifiers=_CTRL)
    _assert_synced(window, "arm")
    assert not r_row.isSelected() and not r_row.child(0).isSelected()
    assert root.isSelected() and l_row.isSelected()

    # 再選択分は末尾に加わり、親を外すと直接選んだ子も全て外れる
    _click_row(tree, r_row, modifiers=_CTRL)
    _click_row(tree, hand, modifiers=_CTRL)
    _assert_synced(window, "arm", "wrist", "hand")
    _click_row(tree, root, modifiers=_CTRL)
    _assert_synced(window)
    assert not tree.selectedItems()


def test_tree_mixed_selection_preserves_first_occurrence(
    window: CtrlShpEditorWindow,
) -> None:
    """個別選択と親の一括選択が重なっても、先に選んだ行の順序を保つ。"""
    editor = window.editor
    for name in ("head", "pelvis"):
        cmds.createNode("transform", name=name, skipSelect=True)
    editor.add_controllers("head", "pelvis")
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=arm)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(2)
    _click_row(tree, root.child(1))
    _click_row(tree, tree.topLevelItem(1), modifiers=_CTRL)
    _click_row(tree, root, modifiers=_CTRL)
    _click_row(tree, tree.topLevelItem(0), modifiers=_CTRL)
    _assert_synced(window, "hand", "pelvis", "arm", "head")

    # 親配下の直接選択も解除し、枝の外の個別選択だけを残す
    _click_row(tree, root, modifiers=_CTRL)
    _assert_synced(window, "pelvis", "head")
    assert _menu_actions(window)["コントローラー/解除"].isEnabled()

    # 親のグループを解体しても、直接選んだ行とMayaの選択は保持する
    _click_row(tree, root, modifiers=_CTRL)
    _trigger(window, "グループ/解除")
    assert tree.selection() == ("pelvis", "head")
    assert window.selected_controllers() == ("pelvis", "head")
    assert cmds.ls(selection=True) == ["pelvis", "head", "arm", "hand"]


def test_tree_shift_selects_collapsed_branches(
    window: CtrlShpEditorWindow,
) -> None:
    """折りたたんだ複数グループの範囲選択で各子孫を含め、展開状態を保つ。"""
    editor = window.editor
    cmds.createNode("transform", name="foot", skipSelect=True)
    for label, name in (("Body", "arm"), ("Arm", "hand"), ("Leg", "foot")):
        group = editor.create_group(label)
        editor.add_controllers(name, parent=group)
    window.refresh()
    tree = window.controller_tree
    tree.collapseAll()

    # Qtの版による合成マウス入力の差を避け、範囲をShift＋下キーで広げる
    _click_row(tree, tree.topLevelItem(0))
    _press(tree, qt.Qt.Key.Key_Down, _SHIFT)
    _press(tree, qt.Qt.Key.Key_Down, _SHIFT)
    _assert_synced(window, "arm", "hand", "foot")
    for index in range(3):
        row = tree.topLevelItem(index)
        assert row.isSelected() and row.child(0).isSelected()
        assert not row.isExpanded()
    _press(tree, qt.Qt.Key.Key_Up, _SHIFT)
    _assert_synced(window, "arm", "hand")
    for index in range(3):
        row = tree.topLevelItem(index)
        assert row.isSelected() == (index < 2)
        assert row.child(0).isSelected() == (index < 2)
    tree.expandAll()
    _events()
    _assert_synced(window, "arm", "hand")


def test_tree_external_selection_does_not_infer_a_group(
    window: CtrlShpEditorWindow,
) -> None:
    """グループ選択を1回でUndoでき、Mayaからは個別の行だけを選択する。"""
    arm = window.editor.create_group("Arm")
    window.editor.add_controllers("arm", "hand", parent=arm)
    cmds.select("armMatrix", replace=True)
    window.refresh()
    tree = window.controller_tree
    group = tree.topLevelItem(0)
    group.setExpanded(False)
    cmds.flushUndo()
    _click_row(tree, group)
    _assert_synced(window, "arm", "hand")
    assert group.isSelected() and not group.isExpanded()
    cmds.undo()
    _events()
    assert cmds.ls(selection=True) == ["armMatrix"]
    assert group.isSelected() and window.selected_controllers() == (
        "arm",
        "hand",
    )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 配下と一致する外部選択でも親に変換せず、未登録ノードはMaya側に残す
    cmds.select("hand", "armMatrix", "arm", replace=True)
    _events()
    assert cmds.ls(selection=True) == ["hand", "armMatrix", "arm"]
    assert window.selected_controllers() == ("hand", "arm")
    assert group.isExpanded() and not group.isSelected()
    assert group.child(0).isSelected() and group.child(1).isSelected()
    cmds.select(clear=True)
    _events()
    assert window.selected_controllers() == ("hand", "arm")
    assert not cmds.ls(selection=True)

    # Mayaで登録外のノードだけを追加しても、外部操作なら個別選択に切り替える
    _click_row(tree, group)
    cmds.select("armMatrix", add=True)
    _events()
    assert group.isExpanded() and not group.isSelected()
    assert tree.selection() == ("arm", "hand")
    assert cmds.ls(selection=True) == ["arm", "hand", "armMatrix"]


def test_tree_empty_or_missing_group_preserves_maya_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """空と欠損だけの枝は登録候補を残し、有効な登録のある枝だけを同期する。"""
    editor = window.editor
    editor.create_group("Empty")
    arm = editor.create_group("Arm")
    missing = editor.create_group("Missing", parent=arm)
    editor.add_controllers("hand", parent=missing)
    editor.add_controllers("arm", parent=arm)
    cmds.delete("hand")
    cmds.select("armMatrix", replace=True)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(1)
    for row in (tree.topLevelItem(0), root.child(0)):
        _click_row(tree, row)
        assert row.isSelected() and window.selected_controllers() == ()
        assert cmds.ls(selection=True) == ["armMatrix"]
    _click_row(tree, root)
    _assert_synced(window, "arm")
    assert not root.child(0).child(0).isSelected()

    # 空グループが残っても、有効な枝を明示的に外した場合はMayaでも解除する
    _click_row(tree, tree.topLevelItem(0), modifiers=_CTRL)
    _click_row(tree, root, modifiers=_CTRL)
    assert tree.topLevelItem(0).isSelected() and not root.isSelected()
    _assert_synced(window)


def test_group_reorder_with_external_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """Mayaでツリー外を選択中に並び替えても元のコントローラーを選択する。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", replace=True)
    window.refresh()
    cmds.select("armMatrix", replace=True)
    window.editor.move_items("arm")
    window.refresh()
    tree = window.controller_tree
    assert tree.topLevelItem(1).text(0) == "arm"
    assert tree.selectedItems() == [tree.topLevelItem(1)]
    assert cmds.ls(selection=True) == ["armMatrix"]


def test_tree_left_drag_selects_and_middle_drag_reorders(
    window: CtrlShpEditorWindow,
) -> None:
    """左ドラッグは範囲選択に使い、中ドラッグでは選択順と並び順を区別する。"""
    editor = window.editor
    for name in ("wrist", "foot"):
        cmds.createNode("transform", name=name, skipSelect=True)
    editor.add_controllers("arm", "hand", "wrist", "foot")
    window.refresh()
    tree = window.controller_tree
    arm, hand, wrist, foot = editor.entries()
    _drag_row(
        tree,
        tree.topLevelItem(0),
        tree.visualItemRect(tree.topLevelItem(2)).center(),
        button=qt.Qt.MouseButton.LeftButton,
    )
    _assert_synced(window, "arm", "hand", "wrist")
    assert editor.entries() == (arm, hand, wrist, foot)

    # 逆順で選んだ2行をfootの後ろへ移し、対象を除いた後の挿入位置を検証する
    _click_row(tree, tree.topLevelItem(2))
    _click_row(tree, tree.topLevelItem(0), modifiers=_CTRL)
    edge = tree.visualItemRect(tree.topLevelItem(3)).bottomLeft()
    _drag_row(tree, tree.topLevelItem(0), edge + qt.QPoint(20, -1))
    assert editor.entries() == (hand, foot, arm, wrist)
    _assert_synced(window, "wrist", "arm")

    # 再構築されたツリーから同じ2行を今度はfootの手前に移す
    edge = tree.visualItemRect(tree.topLevelItem(1)).topLeft()
    _drag_row(tree, tree.topLevelItem(3), edge + qt.QPoint(20, 1))
    assert editor.entries() == (hand, arm, wrist, foot)
    assert tree.topLevelItem(1).isSelected()
    assert tree.topLevelItem(2).isSelected()
    _assert_synced(window, "wrist", "arm")


def test_tree_middle_drag_partial_group_into_closed_target(
    window: CtrlShpEditorWindow,
) -> None:
    """枝と個別行を一緒に移しても、部分選択・開閉状態・Mayaの登録候補を保つ。"""
    editor = window.editor
    for name in ("head", "pelvis"):
        cmds.createNode("transform", name=name, parent="arm", skipSelect=True)
    arm = editor.create_group("Arm")
    left = editor.create_group("L", parent=arm)
    editor.add_controllers("arm", "hand", parent=left)
    editor.add_controllers("head")
    body = editor.create_group("Body")
    editor.add_controllers("pelvis", parent=body)
    window.refresh()
    tree = window.controller_tree
    branch = tree.topLevelItem(0)
    target = tree.topLevelItem(2)
    target.setExpanded(False)
    _click_row(tree, tree.topLevelItem(1))
    _click_row(tree, branch, modifiers=_CTRL)
    _click_row(tree, branch.child(0).child(1), modifiers=_CTRL)
    _assert_synced(window, "head", "arm")

    # 自動選択された子からドラッグしても、外したhandを含めて親ごと移動する
    cmds.select("armMatrix", replace=True)
    _events()
    dag = cmds.ls(long=True)
    cmds.flushUndo()
    _drag_row(
        tree, branch.child(0).child(0), tree.visualItemRect(target).center()
    )
    assert editor.children() == (body,)
    assert editor.children(parent=body) == (
        ControllerEntry("pelvis", True),
        arm,
        ControllerEntry("head", True),
    )
    assert editor.children(parent=arm) == (left,)
    assert editor.controller_names(left) == ("arm", "hand")
    assert tree.selection() == ("head", arm)
    assert window.selected_controllers() == ("head", "arm")
    target = tree.topLevelItem(0)
    assert not target.isExpanded() and not target.child(0).isSelected()
    branch = target.child(1)
    assert branch.isExpanded() and branch.isSelected()
    left_row = branch.child(0)
    assert left_row.isSelected() and left_row.child(0).isSelected()
    assert not left_row.child(1).isSelected()
    assert target.child(2).isSelected()
    assert cmds.ls(long=True) == dag
    assert cmds.ls(selection=True) == ["armMatrix"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_tree_middle_drag_unselected_child_and_root_space(
    window: CtrlShpEditorWindow,
) -> None:
    """Ctrlで外した1行だけを空の子に移し、下部の空白から最上位の末尾に戻す。"""
    editor = window.editor
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=arm)
    body = editor.create_group("Body")
    empty = editor.create_group("Empty", parent=body)
    window.refresh()
    tree = window.controller_tree
    branch = tree.topLevelItem(0)
    hand = branch.child(1)
    _click_row(tree, branch)
    _click_row(tree, hand, modifiers=_CTRL)
    target = tree.topLevelItem(1).child(0)
    _drag_row(tree, hand, tree.visualItemRect(target).center())
    assert editor.controller_names(arm) == ("arm",)
    assert editor.controller_names(empty) == ("hand",)
    assert tree.selection() == (arm,)
    _assert_synced(window, "arm")

    target = tree.topLevelItem(1).child(0)
    target.setExpanded(True)
    hand = target.child(0)
    assert not hand.isSelected()
    blank = tree.viewport().rect().bottomLeft() + qt.QPoint(20, -5)
    assert tree.itemAt(blank) is None
    _drag_row(tree, hand, blank)
    assert editor.children() == (arm, body, ControllerEntry("hand", True))
    assert editor.children(parent=empty) == ()
    assert tree.selection() == (arm,) and not tree.topLevelItem(2).isSelected()
    _assert_synced(window, "arm")


def _editor_preferences() -> qt.QSettings:
    """画面とは別に個人設定を開き、保存した値を検証する。"""
    path = get_ui_settings_file("bd_ctrl_shp_editor/preferences/main")
    return qt.QSettings(str(path), qt.QSettings.Format.IniFormat)


def test_tree_auto_expand_settings(window: CtrlShpEditorWindow) -> None:
    """600ミリ秒の待機時間の最後に100ミリ秒ずつ2回点滅する。"""
    tree = window.controller_tree
    assert tree.autoExpandDelay() == 600
    assert tree.autoExpandBlinkInterval() == 100
    assert tree.autoExpandBlinkCount() == 2


def test_tree_middle_drag_rejects_invalid_or_cancelled_move(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """同名確認の取消し・循環・欠損行単体・Escでは構成を保つ。"""
    editor = window.editor
    source = editor.create_group("Source")
    arm = editor.create_group("Arm", parent=source)
    editor.add_controllers("hand", parent=arm)
    target = editor.create_group("Target")
    editor.create_group("Arm", parent=target)
    editor.add_controllers("arm")
    cmds.delete("hand")
    window.refresh()
    tree = window.controller_tree
    branch = tree.topLevelItem(0)
    _click_row(tree, branch.child(0))
    _click_row(tree, tree.topLevelItem(2), modifiers=_CTRL)
    before = editor.tree_rows()
    point = tree.visualItemRect(tree.topLevelItem(1)).center()
    dialogs: list[MovePreview] = []

    def cancel(parent: qt.QWidget, preview: MovePreview) -> None:
        """確認を取り消し、同名グループがある場合だけ表示されたか記録する。"""
        dialogs.append(preview)

    # 確認を取り消すと、衝突のないコントローラーも元の位置に残る
    monkeypatch.setattr(editor_window, "choose_move_conflict", cancel)
    expected = editor.preview_move(arm, "arm", parent=target)
    _drag_row(tree, branch.child(0), point)
    assert dialogs == [expected]
    assert editor.tree_rows() == before
    branch = tree.topLevelItem(0)
    _drag_row(tree, branch, tree.visualItemRect(branch.child(0)).center())
    _drag_row(tree, tree.topLevelItem(0).child(0).child(0), point)
    _drag_row(
        tree,
        tree.topLevelItem(0),
        point,
        before_release=lambda: _press(tree, qt.Qt.Key.Key_Escape),
    )
    assert editor.tree_rows() == before
    assert tree.selection() == (arm, "arm")
    _assert_synced(window, "arm")

    _drag_row(tree, tree.topLevelItem(0), point)
    assert dialogs == [expected]
    assert arm.long_name == "Target / Source / Arm"
    assert editor.children(parent=arm) == (ControllerEntry("hand", False),)
    assert tree.selection() == (arm, "arm")
    _assert_synced(window, "arm")
    assert not _editor_preferences().contains(_CONFLICT_KEY)


@pytest.mark.parametrize(
    ("button", "expected"),
    (
        ("連番を付ける", "rename"),
        ("中身を統合する", "merge"),
        ("Enter", None),
        ("Esc", None),
        ("キャンセル", None),
        ("閉じる", None),
    ),
)
def test_move_conflict_dialog(
    window: CtrlShpEditorWindow,
    monkeypatch: pytest.MonkeyPatch,
    button: str,
    expected: MoveConflict | None,
) -> None:
    """列幅とボタン位置を保って候補を切り替え、確認だけでは設定を保存しない。"""
    destination = "Body / " * 20 + "Arm"
    preview = MovePreview(
        True,
        (GroupMove("Arm", destination + "1"),),
        (
            GroupMove("Arm", destination),
            GroupMove("Arm / L", destination + " / L"),
        ),
    )

    def interact(
        dialog: qt.QDialog, anchor: qt.QPoint, *, track_child_messages: bool
    ) -> int:
        """モーダル待機を省き、実際の候補一覧とボタンを操作する。"""
        assert not track_child_messages
        dialog.show()
        _events()
        children = dialog.children()
        (method,) = [w for w in children if isinstance(w, qt.QComboBox)]
        (view,) = [w for w in children if isinstance(w, qt.QTreeWidget)]
        question, warning = [w for w in children if isinstance(w, qt.QLabel)]
        assert question.text() == (
            "同名グループがあります。どちらの方法で移動しますか？"
            "（この操作は元に戻せません。）"
        )
        assert method.count() == 2 and method.currentIndex() == 0
        assert method.itemText(0) == "連番を付ける（1件）"
        assert method.itemText(1) == "中身を統合する（2件）"
        execute, cancel = [
            w for w in children if isinstance(w, qt.QPushButton)
        ]
        assert cancel.text() == "キャンセル" and cancel.isDefault()
        assert "削除" in warning.text() and not warning.isVisible()
        assert question.y() < method.y() < view.y() < execute.y()

        # 利用者が縦横を広げ、列の境界も移動した状態で両方を見比べる
        old_height = view.height()
        dialog.resize(dialog.width() + 60, dialog.height() + 120)
        view.setColumnWidth(0, 265)
        _events()
        assert view.height() > old_height
        size = dialog.size()
        rect = view.geometry()
        button_rect = execute.geometry()
        widths = (view.columnWidth(0), view.columnWidth(1))
        for index, moves in enumerate((preview.renames, preview.merges)):
            method.setCurrentIndex(index)
            _events()
            assert dialog.size() == size
            assert view.geometry() == rect
            assert execute.geometry() == button_rect
            assert (view.columnWidth(0), view.columnWidth(1)) == widths
            assert warning.isVisible() == (index == 1)
            assert execute.text() == ("連番を付ける", "中身を統合する")[index]
            assert view.topLevelItemCount() == len(moves)
            for i, move in enumerate(moves):
                item = view.topLevelItem(i)
                assert (item.text(0), item.text(1)) == (
                    move.source,
                    move.destination,
                )
            assert view.horizontalScrollBar().maximum() > 0
        if button == "Enter":
            _press(method, qt.Qt.Key.Key_Return)
        elif button == "Esc":
            _press(dialog, qt.Qt.Key.Key_Escape)
        elif button == "閉じる":
            dialog.close()
        elif button == "キャンセル":
            cancel.click()
        else:
            if expected == "rename":
                method.setCurrentIndex(0)
                assert not warning.isVisible()
            assert execute.text() == button
            execute.click()
        assert not dialog.isVisible()
        return dialog.result()

    monkeypatch.setattr(move_dialog, "exec_dialog_near", interact)
    assert move_dialog.choose_move_conflict(window, preview) == expected
    assert not _editor_preferences().contains(_CONFLICT_KEY)


def test_move_conflict_dialog_many_merges(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """統合だけが縦スクロールを必要とするときも、左右の列幅を維持する。"""
    preview = MovePreview(
        True,
        (GroupMove("Arm", "Body / Arm1"),),
        (GroupMove("Arm", "Body / Arm"),)
        + tuple(
            GroupMove(f"Arm / {i}", f"Body / Arm / {i}") for i in range(30)
        ),
    )

    def compare(
        dialog: qt.QDialog, anchor: qt.QPoint, *, track_child_messages: bool
    ) -> int:
        """一覧の高さを変えずに末尾の項目を確認し、連番へ戻す。"""
        dialog.show()
        _events()
        children = dialog.children()
        (method,) = [w for w in children if isinstance(w, qt.QComboBox)]
        (view,) = [w for w in children if isinstance(w, qt.QTreeWidget)]
        before = (view.geometry(), view.columnWidth(0), view.columnWidth(1))
        assert view.verticalScrollBar().maximum() == 0
        method.setCurrentIndex(1)
        _events()
        assert view.verticalScrollBar().maximum() > 0
        assert before == (
            view.geometry(),
            view.columnWidth(0),
            view.columnWidth(1),
        )
        view.scrollToBottom()
        assert view.topLevelItem(30).text(1) == "Body / Arm / 29"
        method.setCurrentIndex(0)
        _events()
        assert view.verticalScrollBar().value() == 0
        assert view.topLevelItemCount() == 1
        dialog.reject()
        return dialog.result()

    monkeypatch.setattr(move_dialog, "exec_dialog_near", compare)
    assert move_dialog.choose_move_conflict(window, preview) is None


def test_conflict_preference_survives_cancel_and_new_scene(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """別リグや新規シーンでも前回の統合を復元し、連番を見て閉じても上書きしない。"""
    editor = window.editor
    editor.create_group("Arm")
    target = editor.create_group("Target")
    editor.create_group("Arm", parent=target)
    window.refresh()
    observed: list[str] = []

    def interact(
        dialog: qt.QDialog, anchor: qt.QPoint, *, track_child_messages: bool
    ) -> int:
        """最初だけ統合を実行し、以降は連番へ切り替えて取り消す。"""
        children = dialog.children()
        (method,) = [w for w in children if isinstance(w, qt.QComboBox)]
        execute, cancel = [
            w for w in children if isinstance(w, qt.QPushButton)
        ]
        observed.append(execute.text())
        if len(observed) == 1:
            method.setCurrentIndex(1)
            execute.click()
        else:
            method.setCurrentIndex(0)
            cancel.click()
        return dialog.result()

    monkeypatch.setattr(move_dialog, "exec_dialog_near", interact)
    tree = window.controller_tree
    _drag_row(
        tree,
        tree.topLevelItem(0),
        tree.visualItemRect(tree.topLevelItem(1)).center(),
    )
    assert editor.children() == (target,)
    assert _editor_preferences().value(_CONFLICT_KEY) == "merge"

    # 連番をプレビューして取り消しても、次のシーンでは統合を復元する
    preview = MovePreview(
        True, (GroupMove("Arm", "Arm1"),), (GroupMove("Arm", "Arm"),)
    )
    editor.set_namespace("Rig")
    window.refresh()
    assert move_dialog.choose_move_conflict(window, preview) is None
    _new_scene()
    _events()
    assert move_dialog.choose_move_conflict(window, preview) is None
    assert observed == ["連番を付ける", "中身を統合する", "中身を統合する"]
    assert _editor_preferences().value(_CONFLICT_KEY) == "merge"


@pytest.mark.parametrize("conflict", ("rename", "merge"))
def test_middle_drag_resolves_all_group_conflicts_once(
    window: CtrlShpEditorWindow,
    monkeypatch: pytest.MonkeyPatch,
    conflict: MoveConflict,
) -> None:
    """複数の同名グループを一度に確認し、連番付与・再帰統合後も部分選択を保つ。"""
    editor = window.editor
    for name in ("head", "foot", "pelvis"):
        cmds.createNode("transform", name=name, skipSelect=True)
    source = editor.create_group("Source")
    arm = editor.create_group("Arm", parent=source)
    left = editor.create_group("L", parent=arm)
    editor.add_controllers("arm", "hand", parent=left)
    leg = editor.create_group("Leg", parent=source)
    editor.add_controllers("foot", parent=leg)
    target = editor.create_group("Target")
    existing_arm = editor.create_group("Arm", parent=target)
    existing_left = editor.create_group("L", parent=existing_arm)
    editor.add_controllers("pelvis", parent=existing_left)
    existing_leg = editor.create_group("Leg", parent=target)
    editor.add_controllers("head")
    window.refresh()

    # ツリー順と逆に選び、再帰統合で消えるLの配下からhandだけを外す
    tree = window.controller_tree
    branch = tree.topLevelItem(0)
    destination = tree.topLevelItem(1)
    destination.setExpanded(False)
    _click_row(tree, tree.topLevelItem(2))
    _click_row(tree, branch.child(1), modifiers=_CTRL)
    _click_row(tree, branch.child(0), modifiers=_CTRL)
    _click_row(tree, branch.child(0).child(0).child(1), modifiers=_CTRL)
    _assert_synced(window, "head", "foot", "arm")
    dag = cmds.ls(long=True)
    cmds.flushUndo()
    dialogs: list[MovePreview] = []

    def choose(parent: qt.QWidget, preview: MovePreview) -> MoveConflict:
        """処理ごとの候補を記録し、全件共通の操作を選ぶ。"""
        dialogs.append(preview)
        return conflict

    monkeypatch.setattr(editor_window, "choose_move_conflict", choose)
    _drag_row(tree, branch.child(0), tree.visualItemRect(destination).center())
    (preview,) = dialogs
    assert _editor_preferences().value(_CONFLICT_KEY) == conflict
    assert preview.renames == (
        GroupMove("Source / Arm", "Target / Arm1"),
        GroupMove("Source / Leg", "Target / Leg1"),
    )
    assert preview.merges == (
        GroupMove("Source / Arm", "Target / Arm"),
        GroupMove("Source / Arm / L", "Target / Arm / L"),
        GroupMove("Source / Leg", "Target / Leg"),
    )

    # 既存の枝を選び直さず、衝突しないheadも含めて移動する
    assert editor.children(parent=source) == ()
    head = ControllerEntry("head", True)
    destination = tree.topLevelItem(1)
    assert not destination.isExpanded()
    assert not destination.child(0).isSelected()
    assert not destination.child(0).child(0).isSelected()
    assert not destination.child(1).isSelected()
    if conflict == "rename":
        assert (arm.name, leg.name) == ("Arm1", "Leg1")
        assert editor.children(parent=target) == (
            existing_arm,
            existing_leg,
            arm,
            leg,
            head,
        )
        assert tree.selection() == ("head", leg, arm)
    else:
        assert editor.children(parent=target) == (
            existing_arm,
            existing_leg,
            head,
        )
        assert editor.controller_names(existing_left) == (
            "pelvis",
            "arm",
            "hand",
        )
        assert editor.controller_names(existing_leg) == ("foot",)
        merged_left = destination.child(0).child(0)
        assert not merged_left.child(0).isSelected()
        assert merged_left.child(1).isSelected()
        assert not merged_left.child(2).isSelected()
        assert destination.child(1).child(0).isSelected()
    _assert_synced(window, "head", "foot", "arm")
    assert cmds.ls(long=True) == dag
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_middle_drag_cancel_if_merge_target_replaced(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """確認中に同名の統合先が作り直されたら、表示名が変わらなくても中止する。"""
    editor = window.editor
    arm = editor.create_group("Arm")
    editor.add_controllers("hand", parent=arm)
    target = editor.create_group("Target")
    original = editor.create_group("Arm", parent=target)
    window.refresh()

    def replace_group(
        parent: qt.QWidget, preview: MovePreview
    ) -> MoveConflict:
        """確認中にスクリプトが統合先を置換し、表示を更新する状況を再現する。"""
        editor.ungroup(original)
        editor.create_group("Arm", parent=target)
        window.refresh()
        return "merge"

    monkeypatch.setattr(editor_window, "choose_move_conflict", replace_group)
    tree = window.controller_tree
    point = tree.visualItemRect(tree.topLevelItem(1)).center()
    _drag_row(tree, tree.topLevelItem(0), point)
    (replacement,) = editor.children(parent=target)
    assert replacement is not original and replacement.name == "Arm"
    assert editor.children() == (arm, target)
    assert editor.controller_names(arm) == ("hand",)
    assert not _editor_preferences().contains(_CONFLICT_KEY)


def test_middle_drag_preserves_scrolled_closed_group(
    window: CtrlShpEditorWindow,
) -> None:
    """長いツリーで閉じた親に入れた後も、同じ位置の矢印で展開できる。"""
    editor = window.editor
    for i in range(20):
        editor.create_group(f"Upper{i}")
    editor.add_controllers("arm")
    target = editor.create_group("Target")
    editor.add_controllers("hand", parent=target)
    for i in range(25):
        editor.create_group(f"Lower{i}")
    window.refresh()

    # スクロールの上下端から離れた位置で、現在行をその直下の親に移す
    tree = window.controller_tree
    branch = tree.topLevelItem(21)
    branch.setExpanded(False)
    tree.scrollToItem(branch, qt.QAbstractItemView.ScrollHint.PositionAtCenter)
    _events()
    source = tree.topLevelItem(20)
    _click_row(tree, source)
    point = tree.visualItemRect(branch).center()
    _drag_row(tree, source, point)
    assert editor.controller_names(target) == ("hand", "arm")
    branch = tree.topLevelItem(20)
    assert not branch.isExpanded()
    assert tree.visualItemRect(branch).center() == point
    assert tree.currentItem() is branch.child(1)
    _assert_synced(window, "arm")


def test_middle_drag_uses_visible_position_when_name_is_shadowed(
    window: CtrlShpEditorWindow,
) -> None:
    """同名の欠損登録をUndo用に保ち、見えている行の後ろへ移動する。"""
    editor = window.editor
    editor.add_controllers("arm", "hand")
    body = editor.create_group("Body")
    cmds.delete("arm")
    cmds.rename("hand", "arm")
    window.refresh()
    tree = window.controller_tree
    assert tree.topLevelItemCount() == 2
    edge = tree.visualItemRect(tree.topLevelItem(1)).bottomLeft()
    _drag_row(tree, tree.topLevelItem(0), edge + qt.QPoint(20, -1))
    assert editor.children() == (body, ControllerEntry("arm", True))

    # Mayaの改名と削除だけを元に戻し、両方の登録位置を確認する
    cmds.undo()
    cmds.undo()
    assert editor.children() == (
        ControllerEntry("arm", True),
        body,
        ControllerEntry("hand", True),
    )


def test_middle_drag_rechecks_registration_before_moving(
    window: CtrlShpEditorWindow,
) -> None:
    """ドラッグ中にスクリプトが登録を変更したら、古い表示のまま移動しない。"""
    editor = window.editor
    editor.add_controllers("arm")
    body = editor.create_group("Body")
    window.refresh()
    tree = window.controller_tree
    point = tree.visualItemRect(tree.topLevelItem(1)).center()
    _drag_row(
        tree,
        tree.topLevelItem(0),
        point,
        before_release=lambda: editor.add_controllers("hand"),
    )
    assert editor.children() == (
        ControllerEntry("arm", True),
        body,
        ControllerEntry("hand", True),
    )
    assert tree.topLevelItemCount() == 3


def test_tree_menu_actions(window: CtrlShpEditorWindow) -> None:
    """メニューの順番と、登録・解除の実行条件を選択に応じて確認する。"""
    cmds.select("Rig:arm", "armMatrix", replace=True)
    _events()
    actions = _menu_actions(window)
    assert list(actions) == [
        "コントローラー/登録",
        "コントローラー/解除",
        "グループ/作成",
        "グループ/解除",
        "グループ/名前の変更",
        _REMOVE_EMPTY,
        _SELECT_ALL,
        "展開/全て展開",
        "展開/全て折りたたむ",
        "選択項目のハイライト/アクティブビュー",
        "選択項目のハイライト/全てのビュー",
    ]
    enabled = [name for name, action in actions.items() if action.isEnabled()]
    assert enabled == ["グループ/作成"]

    # 登録済みの行だけなら再登録できず、グループの解除とも区別する
    cmds.select("arm", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    actions = _menu_actions(window)
    assert not actions["コントローラー/登録"].isEnabled()
    assert actions["コントローラー/解除"].isEnabled()
    assert not actions["グループ/解除"].isEnabled()
    _trigger(window, "グループ/作成")
    _commit_name(window.controller_tree, "Arm")
    actions = _menu_actions(window)
    assert not actions["コントローラー/解除"].isEnabled()
    assert actions["グループ/解除"].isEnabled()
    assert actions["グループ/名前の変更"].isEnabled()
    assert actions["空グループ/子に作成"].isEnabled()
    assert not actions[_REMOVE_EMPTY].isEnabled()
    assert {name: a.shortcut().toString() for name, a in actions.items()} == {
        "コントローラー/登録": "Ctrl+R",
        "コントローラー/解除": "Ctrl+Shift+R",
        "グループ/作成": "Ctrl+G",
        "グループ/解除": "Ctrl+Shift+G",
        "グループ/名前の変更": "F2",
        "空グループ/子に作成": "Ctrl+Alt+G",
        _REMOVE_EMPTY: "",
        _SELECT_ALL: "Ctrl+A",
        "展開/全て展開": "Ctrl+E",
        "展開/全て折りたたむ": "Ctrl+Shift+E",
        "選択項目のハイライト/アクティブビュー": "",
        "選択項目のハイライト/全てのビュー": "",
    }
    for action in actions.values():
        if not action.shortcut().isEmpty():
            assert action.isShortcutVisibleInContextMenu()
            assert (
                action.shortcutContext()
                == qt.Qt.ShortcutContext.WidgetShortcut
            )

    # コントローラーの解除では親グループとシーンの実体を残す
    tree = window.controller_tree
    tree.setCurrentItem(tree.topLevelItem(0).child(0))
    _trigger(window, "コントローラー/解除")
    assert tree.topLevelItem(0).childCount() == 0
    assert window.editor.entries() == () and cmds.objExists("arm")
    assert _menu_actions(window)[_REMOVE_EMPTY].isEnabled()


def test_tree_shortcuts_register_from_blank(
    window: CtrlShpEditorWindow,
) -> None:
    """空白クリックから登録し、登録解除してもシーンの実体を維持する。"""
    tree = window.controller_tree
    cmds.select("arm", replace=True)
    _events()
    window.search_edit.setFocus()
    _click_row(tree, None)
    assert tree.hasFocus() and cmds.ls(selection=True) == ["arm"]
    _press(tree, qt.Qt.Key.Key_R, _CTRL)
    _assert_synced(window, "arm")
    _press(tree, qt.Qt.Key.Key_G, _CTRL)
    _commit_name(tree, "Arm")
    (group,) = window.editor.children()
    assert isinstance(group, Group)

    # グループの選択を外してもMayaの登録候補は維持する
    cmds.select("hand", replace=True)
    _events()
    assert tree.single_group() is group
    _click_row(tree, None)
    assert not tree.selection() and cmds.ls(selection=True) == ["hand"]
    _press(tree, qt.Qt.Key.Key_R, _CTRL)
    assert window.editor.children() == (group, ControllerEntry("hand", True))
    _press(tree, qt.Qt.Key.Key_R, _CTRL | _SHIFT)
    assert window.editor.children() == (group,)
    assert cmds.objExists("hand") and cmds.ls(selection=True) == ["hand"]


def test_tree_shortcuts_group_and_expand(
    window: CtrlShpEditorWindow,
) -> None:
    """子の作成、展開、折りたたみ、単独グループの改名と解除に対応する。"""
    tree = window.controller_tree
    tree.setFocus()
    _press(tree, qt.Qt.Key.Key_G, _CTRL)
    _commit_name(tree, "Body")
    _press(tree, qt.Qt.Key.Key_G, _CTRL | _ALT)
    _commit_name(tree, "Arm")
    _press(tree, qt.Qt.Key.Key_F2)
    _commit_name(tree, "Left")
    parent = tree.topLevelItem(0)
    assert parent.child(0).text(0) == "Left"
    cmds.select("arm", "hand", replace=True)
    _events()
    _press(tree, qt.Qt.Key.Key_R, _CTRL)
    parent = tree.topLevelItem(0)
    child = parent.child(0)
    assert child.childCount() == 2
    _press(tree, qt.Qt.Key.Key_E, _CTRL | _SHIFT)
    assert not parent.isExpanded() and not child.isExpanded()
    _press(tree, qt.Qt.Key.Key_E, _CTRL)
    assert parent.isExpanded() and child.isExpanded()
    _assert_synced(window, "arm", "hand")

    # 全選択からの解除は直接選んだ最上位だけに作用する
    _press(tree, qt.Qt.Key.Key_A, _CTRL)
    assert tree.single_group() is tree.group_for(parent)
    _press(tree, qt.Qt.Key.Key_G, _CTRL | _SHIFT)
    assert tree.topLevelItem(0).text(0) == "Left"
    assert tree.topLevelItem(0).childCount() == 2


def test_tree_shortcuts_respect_focus_and_editing(
    window: CtrlShpEditorWindow,
) -> None:
    """入力欄の文字選択や、親へ伝わる未処理のキーでツリーを操作しない。"""
    tree = window.controller_tree
    group = window.editor.create_group("Body")
    window.editor.add_controllers("arm", "hand", parent=group)
    cmds.select("arm", replace=True)
    window.refresh()
    field = window.search_edit
    field.setText("arm")
    field.setFocus()
    _press(field, qt.Qt.Key.Key_A, _CTRL)
    assert field.selectedText() == "arm"
    _press(field, qt.Qt.Key.Key_G, _CTRL)
    assert window.editor.children() == (group,)
    _assert_synced(window, "arm")
    field.clear()

    _click_row(tree, tree.topLevelItem(0))
    _press(tree, qt.Qt.Key.Key_F2)
    edit = tree.findChild(qt.QLineEdit)
    assert isinstance(edit, qt.QLineEdit) and edit.hasFocus()
    edit.deselect()
    _press(edit, qt.Qt.Key.Key_A, _CTRL)
    assert edit.selectedText() == "Body"
    _press(edit, qt.Qt.Key.Key_G, _CTRL | _SHIFT)
    _press(edit, qt.Qt.Key.Key_E, _CTRL | _SHIFT)
    assert tree.topLevelItem(0).isExpanded()
    assert window.editor.children() == (group,)
    _commit_name(tree, "Arm")
    assert group.name == "Arm"


def test_tree_shortcuts_ignore_disabled_and_repeated_keys(
    window: CtrlShpEditorWindow,
) -> None:
    """検索中に無効なキーはMayaに渡さず、押し続けても操作を繰り返さない。"""
    tree = window.controller_tree
    group = window.editor.create_group("Body")
    window.editor.add_controllers("arm", parent=group)
    window.refresh()
    _click_row(tree, tree.topLevelItem(0))
    window.search_edit.setText("arm")
    actions = _menu_actions(window)
    for path, modifiers in (
        ("グループ/解除", _CTRL | _SHIFT),
        ("空グループ/子に作成", _CTRL | _ALT),
    ):
        assert not actions[path].isEnabled()
        for kind in (qt.QEvent.Type.ShortcutOverride, qt.QEvent.Type.KeyPress):
            event = qt.QtGui.QKeyEvent(kind, qt.Qt.Key.Key_G, modifiers)
            event.ignore()
            qt.QApplication.sendEvent(tree, event)
            assert event.isAccepted()
    window.search_edit.clear()
    repeat = qt.QtGui.QKeyEvent(
        qt.QEvent.Type.KeyPress, qt.Qt.Key.Key_G, _CTRL, "g", True
    )
    qt.QApplication.sendEvent(tree, repeat)
    _events()
    assert window.editor.children() == (group,)
    assert window.editor.children(parent=group) == (
        ControllerEntry("arm", True),
    )
    assert tree.findChild(qt.QLineEdit) is None
    _assert_synced(window, "arm")


def test_tree_select_all_preserves_view_and_order(
    window: CtrlShpEditorWindow,
) -> None:
    """先に選んだ行や欠損に影響されず、閉じた枝を含めツリー順に選ぶ。"""
    editor = window.editor
    tree = window.controller_tree
    root = editor.create_group("Body")
    arm = editor.create_group("Arm", parent=root)
    cmds.createNode("transform", name="missing", skipSelect=True)
    editor.add_controllers("arm", "missing", parent=arm)
    editor.add_controllers("hand")
    for i in range(32):
        editor.create_group(f"Empty{i}")
    cmds.delete("missing")
    cmds.select("hand", replace=True)
    window.refresh()
    tree.collapseAll()
    tree.setFocus()
    _events()
    bar = tree.verticalScrollBar()
    bar.setValue(bar.maximum())
    scroll = bar.value()
    assert scroll > 0
    _press(tree, qt.Qt.Key.Key_A, _CTRL)
    _assert_synced(window, "arm", "hand")
    body = tree.topLevelItem(0)
    assert not body.isExpanded() and not body.child(0).isExpanded()
    assert bar.value() == scroll
    assert tree.selection()[:2] == (root, "hand")
    assert body.child(0).child(0).isSelected()
    assert not body.child(0).child(1).isSelected()
    assert tree.topLevelItem(33).isSelected()
    _press(tree, qt.Qt.Key.Key_F2)
    assert tree.findChild(qt.QLineEdit) is None


@pytest.mark.parametrize("show", [True, False])
def test_tree_select_all_filtered(
    window: CtrlShpEditorWindow, show: bool
) -> None:
    """検索対象の子だけを選び、表示OFFなら無所属の最上位行は選ばない。"""
    tree = window.controller_tree
    root = window.editor.create_group("Body")
    window.editor.add_controllers("arm", "hand", parent=root)
    cmds.createNode("transform", name="armLoose", skipSelect=True)
    window.editor.add_controllers("armLoose")
    cmds.select("hand", "armLoose", replace=True)
    window.refresh()
    window.show_controllers_check.setChecked(show)
    window.search_target_combo.setCurrentIndex(1)
    window.search_edit.setText("arm")
    tree.collapseAll()
    _trigger(window, _SELECT_ALL)
    names = ("arm", "armLoose") if show else ("arm",)
    _assert_synced(window, *names)
    states = window.editor.shape_states(*window.selected_controllers())
    assert tuple(state.controller_name for state in states) == names
    assert not tree.topLevelItem(0).isExpanded()
    assert tree.selection() == ((root, "armLoose") if show else (root,))

    window.search_edit.clear()
    window.show_controllers_check.setChecked(True)
    _events()
    _assert_synced(window, *names)
    assert tree.topLevelItem(0).child(0).isSelected()
    assert not tree.topLevelItem(0).child(1).isSelected()
    assert tree.topLevelItem(1).isSelected() == show


def test_tree_select_all_without_controllers(
    window: CtrlShpEditorWindow,
) -> None:
    """対象なしなら何も変えず、空グループだけの全選択ではMayaの選択を保つ。"""
    tree = window.controller_tree
    window.editor.add_controllers("arm")
    cmds.select("arm", replace=True)
    window.refresh()
    window.show_controllers_check.setChecked(False)
    tree.setFocus()
    assert not _menu_actions(window)[_SELECT_ALL].isEnabled()
    _press(tree, qt.Qt.Key.Key_A, _CTRL)
    _assert_synced(window, "arm")
    empty = window.editor.create_group("Empty")
    window.refresh()
    _press(tree, qt.Qt.Key.Key_A, _CTRL)
    assert tree.selection() == (empty,)
    assert not window.selected_controllers()
    assert cmds.ls(selection=True) == ["arm"]


def test_tree_right_click_preserves_maya_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """別の登録行で右クリックしてもMayaで選んだ未登録のjointを登録できる。"""
    tree = window.controller_tree
    cmds.createNode("transform", name="wrist", skipSelect=True)
    window.editor.add_controllers("arm", "wrist")
    cmds.select("arm", replace=True)
    window.refresh()
    cmds.select("hand", replace=True)
    _events()
    assert tree.selection() == ("arm",)

    _click_row(tree, tree.topLevelItem(1), qt.Qt.MouseButton.RightButton)
    assert cmds.ls(selection=True) == ["hand"]
    _trigger(window, "コントローラー/登録")
    assert tree.topLevelItem(2).text(0) == "hand"


def test_tree_group_creation_and_ungroup(window: CtrlShpEditorWindow) -> None:
    """複数行も単独グループも親にまとめ、解除後に子の登録と順序を保つ。"""
    tree = window.controller_tree
    cmds.select("arm", "hand", replace=True)
    _trigger(window, "コントローラー/登録")
    _trigger(window, "グループ/作成")
    _commit_name(tree, "左腕")
    (left,) = window.editor.children()
    assert isinstance(left, Group) and left.name == "左腕"
    assert tree.selection() == (left,) and tree.topLevelItem(0).isSelected()
    assert not _menu_actions(window)["コントローラー/解除"].isEnabled()
    assert window.editor.controller_names(left) == ("arm", "hand")

    # 単独のグループを選んだときも通常の作成では新しい親で包む
    _trigger(window, "グループ/作成")
    _commit_name(tree, "Arm")
    assert tree.topLevelItem(0).text(0) == "Arm"
    assert tree.topLevelItem(0).child(0).text(0) == "左腕"
    _trigger(window, "グループ/解除")
    assert window.editor.children() == (left,)
    assert tree.topLevelItem(0).text(0) == "左腕"
    assert window.editor.controller_names(left) == ("arm", "hand")
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_group_actions_use_the_explicit_parent(
    window: CtrlShpEditorWindow,
) -> None:
    """親選択による子の自動選択を、グループ操作や登録の指定に含めない。"""
    editor = window.editor
    arm = editor.create_group("Arm")
    left = editor.create_group("L", parent=arm)
    editor.add_controllers("arm", parent=left)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    child = root.child(0)

    # 最後の有効な行を外した場合はMaya選択を空にし、親の再クリックで戻す
    _click_row(tree, child)
    _click_row(tree, child.child(0), modifiers=_CTRL)
    _assert_synced(window)
    assert child.isSelected() and tree.selection() == (left,)
    _click_row(tree, child)
    _assert_synced(window, "arm")

    _click_row(tree, root)
    assert child.isSelected()
    assert tree.selection() == (arm,)
    actions = _menu_actions(window)
    assert actions["グループ/名前の変更"].isEnabled()
    assert actions["空グループ/子に作成"].isEnabled()
    assert not actions["コントローラー/解除"].isEnabled()

    # 未登録のjointを親の末尾へ登録する
    cmds.select("hand", replace=True)
    _events()
    _click_row(tree, root, qt.Qt.MouseButton.RightButton)
    _trigger(window, "コントローラー/登録")
    assert editor.children(parent=arm) == (left, ControllerEntry("hand", True))
    assert cmds.ls(selection=True) == ["hand"]

    # Maya上の別ノードの選択と子グループを残し、親だけを解除する
    _click_row(tree, tree.topLevelItem(0))
    cmds.select("armMatrix", replace=True)
    _events()
    _trigger(window, "グループ/解除")
    assert editor.children() == (left, ControllerEntry("hand", True))
    assert not tree.selectedItems() and window.selected_controllers() == ()
    assert cmds.ls(selection=True) == ["armMatrix"]


def test_tree_empty_child_and_registration(
    window: CtrlShpEditorWindow,
) -> None:
    """閉じた親を展開して空の子を作り、Mayaの未登録の選択をそこに追加する。"""
    tree = window.controller_tree
    _trigger(window, "グループ/作成")
    _commit_name(tree, "Arm")
    tree.topLevelItem(0).setExpanded(False)
    _trigger(window, "空グループ/子に作成")
    _commit_name(tree, "L")
    parent = tree.topLevelItem(0)
    assert parent.isExpanded()
    assert tree.selectedItems() == [parent.child(0)]
    assert parent.child(0).childCount() == 0

    # 登録先を維持し、単独のグループ以外には子の作成を提示しない
    cmds.select("arm", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    child = tree.topLevelItem(0).child(0)
    controller = child.child(0)
    assert controller.text(0) == "arm"
    assert not controller.flags() & qt.Qt.ItemFlag.ItemIsEditable
    tree.setCurrentItem(controller)
    child.setSelected(True)
    actions = _menu_actions(window)
    assert "空グループ/子に作成" not in actions
    assert not actions["コントローラー/解除"].isEnabled()
    assert actions["グループ/解除"].isEnabled()
    assert not actions["グループ/名前の変更"].isEnabled()
    cmds.select("hand", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    assert tree.topLevelItem(1).text(0) == "hand"


def test_tree_group_rename(window: CtrlShpEditorWindow) -> None:
    """改名の各入口を確認し、重複と空欄は元の表示名と構成を維持する。"""
    tree = window.controller_tree
    group = window.editor.create_group("Arm")
    window.editor.create_group("Leg")
    window.editor.add_controllers("arm", parent=group)
    cmds.select("armMatrix", replace=True)
    window.refresh()
    _click_row(tree, tree.topLevelItem(0), qt.Qt.MouseButton.RightButton)
    _press(tree, qt.Qt.Key.Key_F2)
    _commit_name(tree, "腕")
    assert group.name == "腕"
    _trigger(window, "グループ/名前の変更")
    _commit_name(tree, "Leg")
    assert group.name == tree.topLevelItem(0).text(0) == "腕"
    assert cmds.ls(selection=True) == ["armMatrix"]

    # 名前のダブルクリックで開閉せずに編集を始める
    _click_row(tree, tree.topLevelItem(0), double=True)
    before = cmds.ls(selection=True)
    _commit_name(tree, "")
    assert tree.topLevelItem(0).isExpanded()
    assert group.name == tree.topLevelItem(0).text(0) == "腕"
    assert window.editor.controller_names(group) == ("arm",)
    assert cmds.ls(selection=True) == before


def test_tree_expansion_per_namespace(window: CtrlShpEditorWindow) -> None:
    """同名グループの開閉状態をリグ別に保ち、Maya選択の親だけを開く。"""
    editor = window.editor
    tree = window.controller_tree
    for namespace in (":", "Rig"):
        editor.set_namespace(namespace)
        arm = editor.create_group("Arm")
        left = editor.create_group("L", parent=arm)
        editor.add_controllers("arm", parent=left)
        editor.create_group("R", parent=arm)
        window.refresh()
        assert tree.topLevelItem(0).isExpanded()
        if namespace == ":":
            _trigger(window, "展開/全て折りたたむ")

    # 別のリグを開いて戻っても折りたたみを維持する
    editor.set_namespace(":")
    window.refresh()
    root = tree.topLevelItem(0)
    assert not root.isExpanded() and not root.child(0).isExpanded()
    cmds.select("arm", replace=True)
    _events()
    assert root.isExpanded() and root.child(0).isExpanded()
    assert not root.child(1).isExpanded()
    assert tree.selectedItems() == [root.child(0).child(0)]
    _trigger(window, "展開/全て折りたたむ")
    _trigger(window, "展開/全て展開")
    assert root.isExpanded() and root.child(0).isExpanded()


def test_tree_compact_filter_layout(window: CtrlShpEditorWindow) -> None:
    """検索と表示切り替えを一枠にまとめ、名前空間と検索欄の高さを揃える。"""
    namespace = window.namespace_combo
    group = window.filter_group
    combo = window.search_target_combo
    field = window.search_edit
    check = window.show_controllers_check
    assert type(group) is GroupBox
    assert group.title() == "フィルター"
    assert not group.isAncestorOf(namespace)
    assert all(group.isAncestorOf(w) for w in (combo, field, check))
    namespace_top = namespace.mapTo(window, qt.QPoint(0, 0)).y()
    group_top = group.mapTo(window, qt.QPoint(0, 0)).y()
    assert namespace_top + namespace.height() <= group_top
    assert group.geometry().bottom() < window.controller_tree.geometry().top()
    assert combo.y() == field.y()
    assert field.geometry().bottom() < check.geometry().top()
    buttons = {
        w.text() for w in window.children() if isinstance(w, qt.QPushButton)
    }
    assert buttons.isdisjoint({"選択を登録", "登録解除", "グループを作成"})

    # 共通の高さを使い、矢印を除いた領域に最長の候補が収まることを確認する
    controls = namespace, combo, field
    height = max(maya_standard_control_height(w) for w in controls)
    assert all(w.height() == height for w in controls)
    option = qt.QtWidgets.QStyleOptionComboBox()
    option.initFrom(combo)
    style = qt.QtWidgets.QStyle
    rect = combo.style().subControlRect(
        style.ComplexControl.CC_ComboBox,
        option,
        style.SubControl.SC_ComboBoxEditField,
        combo,
    )
    text_width = combo.fontMetrics().horizontalAdvance("コントローラー")
    assert combo.minimumWidth() == combo.maximumWidth()
    assert rect.width() >= text_width


def test_tree_empty_registration_message(window: CtrlShpEditorWindow) -> None:
    """空のリグだけに登録方法を示し、検索や表示設定による0件と区別する。"""
    tree = window.controller_tree
    message = tree.viewport().findChild(qt.QLabel, "search_empty_message")
    assert isinstance(message, qt.QLabel)
    guide = "コントローラーを選択し、\n右クリックメニューから登録してください\n（Ctrl + R）"
    assert message.isVisible() and message.text() == guide
    assert message.testAttribute(
        qt.Qt.WidgetAttribute.WA_TransparentForMouseEvents
    )
    assert tree.topLevelItemCount() == 0

    # 登録済みの行がすべて隠れた場合も、空リグの案内と混同しない
    cmds.select("arm", replace=True)
    _trigger(window, "コントローラー/登録")
    assert not message.isVisible()
    window.search_edit.setText("missing")
    assert message.isVisible() and message.text() == "該当する項目がありません"
    window.search_edit.clear()
    window.show_controllers_check.click()
    assert message.isVisible()
    assert message.text() == "表示するグループがありません"
    window.show_controllers_check.click()
    _trigger(window, "コントローラー/解除")
    assert message.isVisible() and message.text().startswith(guide)

    # コントローラーがなくても空グループがあればツリーを使える
    _trigger(window, "グループ/作成")
    _commit_name(tree, "Arm")
    assert not message.isVisible()
    _trigger(window, "グループ/解除")
    assert message.isVisible() and message.text().startswith(guide)


def test_tree_search_filters_existing_rows(
    window: CtrlShpEditorWindow,
) -> None:
    """同じ行の表示だけを切り替え、一致した枝と必要な祖先を開く。"""
    editor = window.editor
    tree = window.controller_tree
    body = editor.create_group("Body")
    left = editor.create_group("Left", parent=body)
    editor.add_controllers("hand", "arm", parent=left)
    editor.create_group("Empty", parent=left)
    editor.create_group("Right", parent=body)
    window.refresh()
    root = tree.topLevelItem(0)
    branch = root.child(0)
    tree.collapseAll()
    field = window.search_edit
    combo = window.search_target_combo
    assert [combo.itemText(i) for i in range(combo.count())] == [
        "全て",
        "コントローラー",
        "グループ",
    ]
    assert combo.currentIndex() == 0
    assert field.isClearButtonEnabled()
    widths = combo.width(), field.width()
    window.resize(window.width() + 100, window.height())
    _events()
    assert combo.width() == widths[0] and field.width() > widths[1]

    # 全語が一致する手と祖先だけを表示し、選択なしの作成は無効にする
    field.setText("HAND body")
    assert root.isExpanded() and branch.isExpanded()
    assert not branch.child(0).isHidden() and branch.child(1).isHidden()
    assert branch.child(2).isHidden() and root.child(1).isHidden()
    actions = _menu_actions(window)
    assert not actions["グループ/作成"].isEnabled()
    assert not actions[_REMOVE_EMPTY].isEnabled()
    _trigger(window, "展開/全て折りたたむ")
    assert not root.isExpanded()
    _trigger(window, "展開/全て展開")
    assert branch.isExpanded() and branch.child(1).isHidden()

    # 同じ検索語で対象を変えると空グループを含む枝全体が一致する
    field.setText("left")
    combo.setCurrentIndex(1)
    assert root.isHidden()
    combo.setCurrentIndex(2)
    assert field.text() == "left" and not root.isHidden()
    assert all(not branch.child(i).isHidden() for i in range(3))
    assert root.child(1).isHidden()
    field.setText("　 ")
    assert tree.topLevelItem(0) is root and not root.child(1).isHidden()
    assert not root.isExpanded() and not branch.isExpanded()
    assert _menu_actions(window)["グループ/作成"].isEnabled()


def test_tree_search_empty_message_and_keys(
    window: CtrlShpEditorWindow,
) -> None:
    """0件の案内は行に含めず、検索操作だけではMayaの選択を書き換えない。"""
    tree = window.controller_tree
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", replace=True)
    window.refresh()
    field = window.search_edit
    field.setText("missing")
    label = tree.viewport().findChild(qt.QLabel, "search_empty_message")
    assert isinstance(label, qt.QLabel)
    for i, name in enumerate(("項目", "コントローラー", "グループ")):
        window.search_target_combo.setCurrentIndex(i)
        _events()
        assert label.isVisible()
        assert label.text() == f"該当する{name}がありません"
        assert tree.topLevelItemCount() == 2
        assert all(tree.topLevelItem(j).isHidden() for j in range(2))

    # ツリーから検索欄を呼び出し、Enterで結果を選択せずEscで戻る
    window.search_target_combo.setCurrentIndex(1)
    tree.setFocus()
    _press(tree, qt.Qt.Key.Key_F, _CTRL)
    assert field.hasFocus() and field.selectedText() == "missing"
    field.setText("hand")
    _press(field, qt.Qt.Key.Key_Return)
    assert not label.isVisible() and tree.topLevelItem(0).isHidden()
    assert not tree.topLevelItem(1).isSelected()
    _press(field, qt.Qt.Key.Key_Escape)
    assert not field.text() and not tree.topLevelItem(0).isHidden()
    field.setText("arm")
    clear = field.findChild(qt.QtWidgets.QToolButton)
    assert isinstance(clear, qt.QtWidgets.QToolButton)
    clear.click()
    assert not field.text() and not tree.topLevelItem(1).isHidden()
    assert cmds.ls(selection=True) == ["arm"]


def test_tree_search_registration_and_actions(
    window: CtrlShpEditorWindow,
) -> None:
    """検索中もグループへの登録を許可し、解除や空グループ整理を制限する。"""
    tree = window.controller_tree
    editor = window.editor
    group = editor.create_group("Body")
    editor.add_controllers("arm", parent=group)
    editor.create_group("Empty")
    cmds.select("hand", replace=True)
    window.refresh()
    window.search_edit.setText("arm")
    assert not _menu_actions(window)["グループ/作成"].isEnabled()

    # 右クリックで親を指定し、検索条件に合わないjointもその中に登録する
    _click_row(tree, tree.topLevelItem(0), qt.Qt.MouseButton.RightButton)
    actions = _menu_actions(window)
    assert actions["コントローラー/登録"].isEnabled()
    assert actions["グループ/作成"].isEnabled()
    assert actions["グループ/名前の変更"].isEnabled()
    assert not actions["グループ/解除"].isEnabled()
    assert not actions["空グループ/子に作成"].isEnabled()
    assert not actions[_REMOVE_EMPTY].isEnabled()
    assert not actions["コントローラー/解除"].isEnabled()
    _trigger(window, "コントローラー/登録")
    assert editor.controller_names(group) == ("arm", "hand")
    assert tree.topLevelItem(0).child(1).isHidden()
    assert not _menu_actions(window)["コントローラー/登録"].isEnabled()
    assert cmds.ls(selection=True) == ["hand"]

    _press(tree, qt.Qt.Key.Key_Escape)
    assert not tree.topLevelItem(0).child(1).isHidden()
    assert _menu_actions(window)[_REMOVE_EMPTY].isEnabled()


def test_tree_search_unregisters_only_visible_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """登録解除の成功後は、検索前に選んでいた非表示の登録を選び直さない。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    window.search_edit.setText("arm")
    _trigger(window, "コントローラー/解除")
    assert window.editor.entries() == (ControllerEntry("hand", True),)
    assert not _menu_actions(window)["コントローラー/解除"].isEnabled()
    window.search_edit.clear()
    _events()
    assert not window.controller_tree.selectedItems()
    assert window.selected_controllers() == ()
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_search_groups_the_whole_selected_branch(
    window: CtrlShpEditorWindow,
) -> None:
    """選択した親は隠れた子も一緒にまとめ、編集対象は一致する子だけに保つ。"""
    editor = window.editor
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", "hand", parent=arm)
    window.refresh()
    tree = window.controller_tree
    window.search_edit.setText("hand")
    _click_row(tree, tree.topLevelItem(0))
    _trigger(window, "グループ/作成")
    _commit_name(tree, "Body")
    (body,) = editor.children()
    assert isinstance(body, Group) and body.name == "Body"
    assert editor.children(parent=body) == (arm,)
    assert editor.controller_names(body) == ("arm", "hand")
    assert tree.selection() == (body,)
    _assert_synced(window, "hand")
    window.search_edit.clear()
    _assert_synced(window, "hand")


@pytest.mark.parametrize("cancel", (False, True))
def test_tree_search_shows_new_group_until_edit_ends(
    window: CtrlShpEditorWindow, cancel: bool
) -> None:
    """共通の親にまとめて条件から外れた枝も、名前の確定や取消までは表示する。"""
    editor = window.editor
    body = editor.create_group("Body")
    left = editor.create_group("ArmL", parent=body)
    right = editor.create_group("ArmR", parent=body)
    cmds.createNode("transform", name="otherHand", skipSelect=True)
    editor.add_controllers("hand", parent=left)
    editor.add_controllers("otherHand", parent=right)
    window.refresh()
    tree = window.controller_tree
    window.search_edit.setText("arm hand")
    root = tree.topLevelItem(0)
    _click_row(tree, root.child(0).child(0))
    _click_row(tree, root.child(1).child(0), modifiers=_CTRL)
    _trigger(window, "グループ/作成")

    # 移動後の既定名では祖先にも一致行がないため、入力中だけ経路を開く
    wrapper = editor.children(parent=body)[0]
    assert isinstance(wrapper, Group) and wrapper.name == "Group"
    assert editor.controller_names(wrapper) == ("hand", "otherHand")
    root = tree.topLevelItem(0)
    assert not root.isHidden() and root.isExpanded()
    assert not root.child(0).isHidden()
    field = tree.findChild(qt.QLineEdit)
    assert isinstance(field, qt.QLineEdit) and field.isVisible()
    field.setText("BothArms")
    _press(field, qt.Qt.Key.Key_Escape if cancel else qt.Qt.Key.Key_Return)

    # Escは入力だけを破棄し、新しい親は既定名で残す
    assert window.search_edit.text() == "arm hand"
    assert wrapper.name == ("Group" if cancel else "BothArms")
    assert tree.topLevelItem(0).isHidden() == cancel
    assert tree.topLevelItem(0).child(0).isHidden() == cancel
    assert _menu_actions(window)["グループ/作成"].isEnabled() != cancel
    window.search_edit.clear()
    assert tree.selection() == (() if cancel else (wrapper,))
    assert cmds.ls(selection=True) == ["hand", "otherHand"]


def test_tree_search_rename_checks_hidden_siblings(
    window: CtrlShpEditorWindow,
) -> None:
    """非表示の兄弟との重複は拒否し、改名が成功したら検索条件を再適用する。"""
    tree = window.controller_tree
    arm = window.editor.create_group("Arm")
    window.editor.create_group("Leg")
    window.refresh()
    window.search_edit.setText("Arm")
    _click_row(tree, tree.topLevelItem(0))
    _press(tree, qt.Qt.Key.Key_F2)
    _commit_name(tree, "Leg")
    assert arm.name == "Arm" and not tree.topLevelItem(0).isHidden()
    _trigger(window, "グループ/名前の変更")
    _commit_name(tree, "Upper")
    assert arm.name == "Upper" and tree.topLevelItem(0).isHidden()
    assert window.search_edit.text() == "Arm"
    _press(tree, qt.Qt.Key.Key_F2)
    assert tree.findChild(qt.QLineEdit) is None
    window.search_edit.clear()
    assert not tree.selection()
    window.search_edit.setText("Upper")
    _click_row(tree, tree.topLevelItem(0), double=True)
    _commit_name(tree, "UpperArm")
    assert arm.name == "UpperArm" and not tree.topLevelItem(0).isHidden()


def test_tree_search_commits_selection_only_on_actual_edit(
    window: CtrlShpEditorWindow,
) -> None:
    """重複登録と改名失敗では隠れた選択を維持し、改名成功時だけ確定する。"""
    tree = window.controller_tree
    group = window.editor.create_group("Body")
    window.editor.add_controllers("arm", "hand", parent=group)
    window.editor.create_group("Leg")
    window.refresh()
    _click_row(tree, tree.topLevelItem(0))
    window.search_edit.setText("hand")
    add = _menu_actions(window)["コントローラー/登録"]
    assert not add.isEnabled()
    add.trigger()
    _press(tree, qt.Qt.Key.Key_F2)
    _commit_name(tree, "Leg")
    window.search_edit.clear()
    assert group.name == "Body" and tree.selection() == (group,)
    _assert_synced(window, "arm", "hand")

    window.search_edit.setText("hand")
    _press(tree, qt.Qt.Key.Key_F2)
    _commit_name(tree, "Upper")
    window.search_edit.clear()
    assert group.name == "Upper" and tree.selection() == (group,)
    assert window.selected_controllers() == ("hand",)
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_search_only_target_persists(window: CtrlShpEditorWindow) -> None:
    """検索対象は変更直後に保存し、検索文字列は新規シーンや別画面に渡さない。"""
    window.search_target_combo.setCurrentIndex(2)
    key = "preferences/main/search_target"
    assert _editor_preferences().value(key) == "group"
    window.search_edit.setText("arm")
    _new_scene()
    _events()
    assert window.search_target_combo.currentIndex() == 2
    assert not window.search_edit.text()
    assert window.controller_tree.topLevelItemCount() == 0

    window.search_edit.setText("hand")
    window.dock_closed.emit()
    reopened = CtrlShpEditorWindow()
    try:
        assert reopened.search_target_combo.currentIndex() == 2
        assert not reopened.search_edit.text()
    finally:
        reopened.dock_closed.emit()
        reopened.deleteLater()
        _events()


def test_tree_search_new_match_reopens_branch(
    window: CtrlShpEditorWindow,
) -> None:
    """手で閉じた枝を通常の更新で開き直さず、新たに一致した行を表示する。"""
    body = window.editor.create_group("Body")
    window.editor.add_controllers("hand", "arm", parent=body)
    window.refresh()
    branch = window.controller_tree.topLevelItem(0)
    window.search_edit.setText("hand")
    branch.setExpanded(False)
    window.refresh()
    assert not branch.isExpanded() and branch.child(1).isHidden()

    # 改名、新しい欠損、復旧、改名の取消しまで同じ検索条件を使う
    cmds.rename("arm", "otherHand")
    _events()
    row = branch.child(1)
    assert branch.isExpanded() and not row.isHidden()
    cmds.delete("otherHand")
    _events()
    assert row.isDisabled() and not row.isHidden()
    cmds.undo()
    _events()
    assert not row.isDisabled() and not row.isHidden()
    cmds.undo()
    _events()
    assert row.isHidden()
    cmds.redo()
    _events()
    assert not row.isHidden()


def test_tree_search_restores_each_namespace(
    window: CtrlShpEditorWindow,
) -> None:
    """別のリグで検索を解除しても、通常時の開閉と先頭行をリグごとに保つ。"""
    tree = window.controller_tree
    editor = window.editor
    for namespace, index in ((":", 12), ("Rig", 22)):
        editor.set_namespace(namespace)
        group = editor.create_group("Body")
        editor.add_controllers("arm", parent=group)
        for i in range(55):
            editor.create_group(f"Extra{i}")
        window.refresh()
        tree.topLevelItem(0).setExpanded(namespace == "Rig")
        tree.scrollToItem(
            tree.topLevelItem(index),
            qt.QAbstractItemView.ScrollHint.PositionAtTop,
        )
        _events()
        assert tree.itemAt(qt.QPoint(5, 1)) is tree.topLevelItem(index)

    # リグ間を移動して条件を変更しても、通常時の記録を上書きしない
    window.search_target_combo.setCurrentIndex(1)
    window.search_edit.setText("arm")
    tree.collapseAll()
    window.namespace_combo.setCurrentIndex(0)
    assert window.search_target_combo.currentIndex() == 1
    assert window.search_edit.text() == "arm"
    assert tree.topLevelItem(0).isExpanded()
    tree.collapseAll()
    window.search_edit.setText("ar")
    assert tree.topLevelItem(0).isExpanded()

    # 検索中に先頭へ行が増えても、解除後は元の先頭行までスクロールする
    extra = editor.create_group("Inserted")
    editor.move_items(extra, index=0)
    window.refresh()
    window.search_edit.clear()
    _events()
    assert not tree.topLevelItem(1).isExpanded()
    assert tree.itemAt(qt.QPoint(5, 1)) is tree.topLevelItem(13)
    combo = window.namespace_combo
    combo.setCurrentIndex(combo.findText("Rig"))
    _events()
    assert tree.topLevelItem(0).isExpanded()
    assert tree.itemAt(qt.QPoint(5, 1)) is tree.topLevelItem(22)


def test_tree_search_restores_scroll_when_first_row_disappears(
    window: CtrlShpEditorWindow,
) -> None:
    """ピクセル単位の表示位置と、先頭行が消えた場合の代替位置を確認する。"""
    tree = window.controller_tree
    tree.setVerticalScrollMode(qt.QAbstractItemView.ScrollMode.ScrollPerPixel)
    groups = [window.editor.create_group(f"Group{i}") for i in range(60)]
    window.refresh()
    _events()
    scroll = tree.verticalScrollBar()
    scroll.setValue(173)
    first = tree.itemAt(qt.QPoint(5, 0))
    index = tree.indexOfTopLevelItem(first)
    assert index > 0 and tree.visualItemRect(first).top() < 0
    for remove in (False, True):
        window.search_edit.setText("missing")
        _events()
        if remove:
            window.editor.ungroup(groups[index])
            window.refresh()
        window.search_edit.clear()
        _events()
        assert scroll.value() == 173


def _register_search_arms(window: CtrlShpEditorWindow) -> Group:
    """左右を交互に登録し、選択範囲の途中にも検索で隠れる行を用意する。"""
    arm = window.editor.create_group("Arm")
    for part in ("shoulder", "elbow", "hand"):
        for side in ("L", "R"):
            name = f"{side}_{part}"
            cmds.createNode("transform", name=name, skipSelect=True)
            window.editor.add_controllers(name, parent=arm)
    window.refresh()
    return arm


@pytest.mark.parametrize("upper_edge", (False, True))
def test_tree_search_inserts_before_next_visible_sibling(
    window: CtrlShpEditorWindow, upper_edge: bool
) -> None:
    """同じ挿入線なら、どちらの行を指しても隠れた右肩の直後に置く。"""
    arm = _register_search_arms(window)
    tree = window.controller_tree
    cmds.select("R_hand", "L_hand", replace=True)
    window.refresh()
    window.search_edit.setText("L_")
    root = tree.topLevelItem(0)
    point = (
        tree.visualItemRect(root.child(2)).topLeft()
        if upper_edge
        else tree.visualItemRect(root.child(0)).bottomLeft()
    )
    _drag_row(tree, root.child(4), point)
    assert window.editor.controller_names(arm) == (
        "L_shoulder",
        "R_shoulder",
        "L_hand",
        "L_elbow",
        "R_elbow",
        "R_hand",
    )
    assert window.search_edit.text() == "L_"
    window.search_edit.clear()
    assert window.selected_controllers() == ("L_hand",)
    assert cmds.ls(selection=True) == ["R_hand", "L_hand"]


def test_tree_search_cancel_and_noop_preserve_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """非表示行だけを越える移動とEscによる中止では、検索前の選択を復元する。"""
    arm = _register_search_arms(window)
    tree = window.controller_tree
    before = window.editor.controller_names(arm)
    cmds.select("R_hand", "L_shoulder", replace=True)
    window.refresh()
    window.search_edit.setText("L_")
    root = tree.topLevelItem(0)
    _drag_row(
        tree, root.child(0), tree.visualItemRect(root.child(2)).topLeft()
    )
    assert window.editor.controller_names(arm) == before
    end = tree.visualItemRect(root.child(4)).bottomLeft()
    _drag_row(
        tree,
        root.child(0),
        end,
        before_release=lambda: _press(tree, qt.Qt.Key.Key_Escape),
    )
    assert window.editor.controller_names(arm) == before
    assert window.search_edit.text() == "L_"
    window.search_edit.clear()
    _assert_synced(window, "R_hand", "L_shoulder")

    # 最後の表示行の下は非表示の右手も含めた末尾
    window.search_edit.setText("L_")
    _drag_row(tree, root.child(0), end)
    assert window.editor.controller_names(arm) == (*before[1:], before[0])


def test_tree_search_keeps_drop_target_closed_on_new_matches(
    window: CtrlShpEditorWindow,
) -> None:
    """移動先の名前で子が新しく一致しても、すぐにドロップした親は開かない。"""
    editor = window.editor
    source = editor.create_group("Body")
    editor.add_controllers("arm", "hand", parent=source)
    target = editor.create_group("Arm")
    editor.create_group("L", parent=target)
    window.refresh()
    window.search_edit.setText("arm")
    tree = window.controller_tree
    branch = tree.topLevelItem(0)
    assert branch.child(1).isHidden()
    _click_row(tree, branch)
    destination = tree.topLevelItem(1)
    destination.setExpanded(False)
    _drag_row(tree, branch, tree.visualItemRect(destination).center())
    assert source.long_name == "Arm / Body"
    destination = tree.topLevelItem(0)
    assert not destination.isExpanded()
    assert not destination.child(1).child(1).isHidden()
    _assert_synced(window, "arm")


def test_tree_search_drop_outside_matching_parent(
    window: CtrlShpEditorWindow,
) -> None:
    """親の名前で一致していた子を移すと、再検索で表示と選択から外れる。"""
    editor = window.editor
    arm = editor.create_group("Arm")
    target = editor.create_group("Target")
    sibling = editor.create_group("Arm", parent=target)
    editor.add_controllers("hand", parent=arm)
    editor.add_controllers("arm", parent=target)
    window.refresh()
    window.search_target_combo.setCurrentIndex(2)
    window.search_edit.setText("Arm")
    tree = window.controller_tree
    hand = tree.topLevelItem(0).child(0)
    _click_row(tree, hand)
    _drag_row(tree, hand, tree.visualItemRect(tree.topLevelItem(1)).center())
    assert editor.children(parent=target) == (
        sibling,
        ControllerEntry("arm", True),
        ControllerEntry("hand", True),
    )
    assert tree.topLevelItem(1).child(2).isHidden()
    assert not _menu_actions(window)["コントローラー/解除"].isEnabled()
    window.search_edit.clear()
    assert not window.selected_controllers()
    assert cmds.ls(selection=True) == ["hand"]


@pytest.mark.parametrize("choice", ("rename", "merge", None))
def test_tree_search_move_checks_hidden_conflicts(
    window: CtrlShpEditorWindow,
    monkeypatch: pytest.MonkeyPatch,
    choice: MoveConflict | None,
) -> None:
    """隠れた同名グループも再帰的に確認し、移動の成否に合わせて選択を保つ。"""
    editor = window.editor
    for name in ("L_hand", "L_foot"):
        cmds.createNode("transform", name=name, skipSelect=True)
    source = editor.create_group("Source")
    arm = editor.create_group("Arm", parent=source)
    editor.add_controllers("L_hand", parent=arm)
    right = editor.create_group("R", parent=arm)
    editor.add_controllers("hand", parent=right)
    target = editor.create_group("Target")
    editor.add_controllers("L_foot", parent=target)
    existing = editor.create_group("Arm", parent=target)
    existing_right = editor.create_group("R", parent=existing)
    editor.add_controllers("arm", parent=existing_right)
    cmds.select("hand", "L_foot", replace=True)
    window.refresh()
    window.search_target_combo.setCurrentIndex(1)
    window.search_edit.setText("L_")
    tree = window.controller_tree
    branch = tree.topLevelItem(0).child(0)
    destination = tree.topLevelItem(1)
    assert branch.child(1).isHidden() and destination.child(1).isHidden()
    dialogs: list[MovePreview] = []

    def choose(
        parent: qt.QWidget, preview: MovePreview
    ) -> MoveConflict | None:
        """同名の確認で提示された移動先を記録する。"""
        dialogs.append(preview)
        return choice

    monkeypatch.setattr(editor_window, "choose_move_conflict", choose)
    _drag_row(tree, branch, tree.visualItemRect(destination).center())
    (preview,) = dialogs
    assert preview.renames == (GroupMove("Source / Arm", "Target / Arm1"),)
    assert preview.merges == (
        GroupMove("Source / Arm", "Target / Arm"),
        GroupMove("Source / Arm / R", "Target / Arm / R"),
    )
    assert tree.topLevelItem(0).isHidden() == (choice is not None)
    window.search_edit.clear()
    assert cmds.ls(selection=True) == ["hand", "L_foot"]
    if choice is None:
        assert editor.children(parent=source) == (arm,)
        assert window.selected_controllers() == ("hand", "L_foot")
        return
    assert window.selected_controllers() == ("L_foot",)
    assert editor.children(parent=source) == ()
    if choice == "rename":
        assert arm.long_name == "Target / Arm1"
        assert editor.controller_names(arm) == ("L_hand", "hand")
    else:
        assert editor.controller_names(existing_right) == ("arm", "hand")
        assert editor.controller_names(existing) == ("arm", "hand", "L_hand")


def test_tree_search_restores_partial_selection_in_order(
    window: CtrlShpEditorWindow,
) -> None:
    """0件を経ても個別に選んだ順序と、親から外した行をそのまま復元する。"""
    arm = _register_search_arms(window)
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    _click_row(tree, root.child(5))
    _click_row(tree, root, modifiers=_CTRL)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    before = ("R_hand", "L_shoulder", "R_shoulder", "R_elbow", "L_hand")
    _assert_synced(window, *before)
    cmds.flushUndo()

    # 表示から外した行はQtでも選択を外し、Mayaの選択だけは維持する
    window.search_edit.setText("L_")
    assert tree.selection() == (arm,)
    assert window.selected_controllers() == ("L_shoulder", "L_hand")
    assert not root.child(5).isSelected() and not root.child(2).isSelected()
    assert tuple(cmds.ls(selection=True)) == before
    window.search_target_combo.setCurrentIndex(2)
    assert not tree.selectedItems() and not root.isSelected()
    assert not window.selected_controllers()
    window.search_edit.clear()
    _events()
    assert tree.selection() == ("R_hand", arm)
    assert root.isSelected() and root.child(5).isSelected()
    assert not root.child(2).isSelected()
    _assert_synced(window, *before)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_tree_search_reselects_only_matching_descendants(
    window: CtrlShpEditorWindow,
) -> None:
    """折りたたんで親を選び直し、解除後も絞り込んだ枝だけを選択する。"""
    arm = _register_search_arms(window)
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    window.search_edit.setText("L_")
    root.setExpanded(False)
    _click_row(tree, root)
    assert not root.isExpanded()
    _assert_synced(window, "L_shoulder", "L_elbow", "L_hand")

    # 部分解除の結果は検索終了後も残し、再クリックで初めて左右を選び直す
    root.setExpanded(True)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    window.search_edit.clear()
    _events()
    assert tree.selection() == (arm,)
    assert root.isSelected() and not root.child(2).isSelected()
    assert all(not root.child(i).isSelected() for i in (1, 3, 5))
    _assert_synced(window, "L_shoulder", "L_hand")
    _click_row(tree, root)
    _assert_synced(window, *window.editor.controller_names(arm))


@pytest.mark.parametrize("drag", (False, True))
def test_tree_search_range_skips_filtered_rows(
    window: CtrlShpEditorWindow, drag: bool
) -> None:
    """Shiftと左ドラッグのどちらでも範囲内の非表示行を選択に含めない。"""
    _register_search_arms(window)
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    window.search_edit.setText("L_")
    if drag:
        _drag_row(
            tree,
            root.child(0),
            tree.visualItemRect(root.child(4)).center(),
            button=qt.Qt.MouseButton.LeftButton,
        )
    else:
        _click_row(tree, root.child(0))
        _press(tree, qt.Qt.Key.Key_Down, _SHIFT)
        _press(tree, qt.Qt.Key.Key_Down, _SHIFT)
    _assert_synced(window, "L_shoulder", "L_elbow", "L_hand")
    window.search_edit.clear()
    assert not root.child(1).isSelected() and not root.child(3).isSelected()
    assert tree.selection() == ("L_shoulder", "L_elbow", "L_hand")


def test_tree_search_external_selection_commits_only_matches(
    window: CtrlShpEditorWindow,
) -> None:
    """Mayaから一致した行だけを選択順に受け取り、検索前の親選択は戻さない。"""
    _register_search_arms(window)
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    window.search_edit.setText("L_")
    mixed = ("L_hand", "R_hand", "armMatrix", "L_shoulder")
    cmds.select(*mixed, replace=True)
    _events()
    expected = ("L_hand", "L_shoulder")
    assert tree.selection() == expected and not root.isSelected()
    assert tuple(cmds.ls(selection=True)) == mixed

    # 非表示の登録だけ、未登録だけ、選択なしの通知は直前の有効な選択を保つ
    for name in ("R_hand", "armMatrix", None):
        if name is None:
            cmds.select(clear=True)
        else:
            cmds.select(name, replace=True)
        _events()
        assert window.search_edit.text() == "L_"
        assert window.selected_controllers() == expected
    window.search_edit.clear()
    _events()
    assert tree.selection() == expected
    assert window.selected_controllers() == expected
    assert not cmds.ls(selection=True)


def test_tree_show_controllers_preference(window: CtrlShpEditorWindow) -> None:
    """表示設定はリグやシーンをまたいで維持し、次のウィンドウにも復元する。"""
    check = window.show_controllers_check
    assert check.text() == "コントローラーをリストに表示する"
    assert check.isChecked()

    # Maya標準の目が表示と非表示で切り替わることを描画範囲で確認する
    option = qt.QtWidgets.QStyleOptionButton()
    option.initFrom(check)
    indicator = qt.QtWidgets.QStyle.SubElement.SE_CheckBoxIndicator
    rect = check.style().subElementRect(indicator, option, check)
    assert rect.size() == qt.QSize(16, 16)
    visible = check.grab(rect).toImage()
    check.click()
    assert check.grab(rect).toImage() != visible
    key = "preferences/main/show_controllers"
    assert _editor_preferences().value(key) == "false"

    # 別のリグで新しく登録した行にも同じ表示設定を適用する
    combo = window.namespace_combo
    combo.setCurrentIndex(combo.findText("Rig"))
    cmds.select("Rig:arm", replace=True)
    _trigger(window, "コントローラー/登録")
    assert not check.isChecked()
    assert window.controller_tree.topLevelItem(0).isHidden()
    _new_scene()
    _events()
    assert not check.isChecked()

    window.dock_closed.emit()
    reopened = CtrlShpEditorWindow()
    try:
        assert not reopened.show_controllers_check.isChecked()
        reopened.show_controllers_check.click()
        assert _editor_preferences().value(key) == "true"
    finally:
        reopened.dock_closed.emit()
        reopened.deleteLater()
        _events()


def test_tree_show_controllers_preserves_partial_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """個別選択の順序、親から外した行、開閉状態を表示切り替え後も保つ。"""
    arm = _register_search_arms(window)
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    _click_row(tree, root.child(5))
    _click_row(tree, root, modifiers=_CTRL)
    _click_row(tree, root.child(2), modifiers=_CTRL)
    root.setExpanded(False)
    before = ("R_hand", "L_shoulder", "R_shoulder", "R_elbow", "L_hand")
    cmds.flushUndo()
    window.show_controllers_check.click()
    assert tree.selection() == (arm,)
    assert all(root.child(i).isHidden() for i in range(6))
    _assert_synced(window, *before)

    # 表示設定を変えても検索対象と検索語、検索前の部分選択を失わない
    window.search_target_combo.setCurrentIndex(1)
    window.search_edit.setText("L_")
    assert not root.isHidden()
    assert window.selected_controllers() == ("L_shoulder", "L_hand")
    window.show_controllers_check.click()
    assert window.search_edit.text() == "L_"
    assert window.search_target_combo.currentIndex() == 1
    assert not root.child(0).isHidden() and root.child(1).isHidden()
    window.search_edit.clear()
    _events()
    assert not root.isExpanded() and root.isSelected()
    assert root.child(5).isSelected() and not root.child(2).isSelected()
    assert tree.selection() == ("R_hand", arm)
    _assert_synced(window, *before)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_tree_hidden_controllers_follow_search(
    window: CtrlShpEditorWindow,
) -> None:
    """グループだけの表示でも一致した子の祖先が残り、選択には検索条件が効く。"""
    editor = window.editor
    body = editor.create_group("Body")
    left = editor.create_group("L", parent=body)
    right = editor.create_group("R", parent=body)
    editor.add_controllers("hand", parent=left)
    editor.add_controllers("arm", parent=right)
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    window.show_controllers_check.click()
    _click_row(tree, root)
    _assert_synced(window, "hand", "arm")
    assert window.shape_combo.isVisible()

    # 親の再選択もMayaからの個別選択も、絞り込んだ子だけを対象にする
    window.search_target_combo.setCurrentIndex(1)
    window.search_edit.setText("hand")
    assert not root.isHidden() and not root.child(0).isHidden()
    assert root.child(0).child(0).isHidden() and root.child(1).isHidden()
    _click_row(tree, root)
    _assert_synced(window, "hand")
    assert not _menu_actions(window)["グループ/解除"].isEnabled()
    cmds.select("arm", "hand", replace=True)
    _events()
    assert not tree.selection() and not root.isSelected()
    assert window.selected_controllers() == ("hand",)
    assert not _menu_actions(window)["グループ/作成"].isEnabled()
    window.search_edit.clear()
    assert not root.child(1).isHidden() and root.child(1).child(0).isHidden()
    window.show_controllers_check.click()
    assert tree.selection() == ("hand",)
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_hidden_controllers_sync_without_scrolling(
    window: CtrlShpEditorWindow,
) -> None:
    """非表示中にMayaで選択しても、親を選択・展開せずに表示位置を保つ。"""
    editor = window.editor
    parent = editor.create_group("Body")
    editor.add_controllers("arm", "hand", parent=parent)
    for index in range(50):
        editor.create_group(f"Extra{index}")
    window.refresh()
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    root.setExpanded(False)
    window.show_controllers_check.click()
    tree.scrollToBottom()
    _events()
    before = tree.verticalScrollBar().value()
    assert before > 0
    cmds.select("hand", "arm", replace=True)
    _events()
    _assert_synced(window, "hand", "arm")
    assert not tree.selection() and not root.isSelected()
    assert not root.isExpanded()
    assert not window.show_controllers_check.isChecked()
    assert tree.verticalScrollBar().value() == before

    window.show_controllers_check.click()
    assert not root.isExpanded() and tree.selection() == ("hand", "arm")
    assert root.child(0).isSelected() and root.child(1).isSelected()
    assert _menu_actions(window)["コントローラー/解除"].isEnabled()


def test_tree_hidden_controllers_excluded_from_group_creation(
    window: CtrlShpEditorWindow,
) -> None:
    """個別選択だけを隠した状態では登録解除できず、新規グループにも含めない。"""
    tree = window.controller_tree
    cmds.select("arm", "hand", replace=True)
    _trigger(window, "コントローラー/登録")
    window.show_controllers_check.click()
    label = tree.viewport().findChild(qt.QLabel, "search_empty_message")
    assert isinstance(label, qt.QLabel)
    assert label.isVisible() and label.text() == "表示するグループがありません"
    assert not tree.selection()
    assert not _menu_actions(window)["コントローラー/解除"].isEnabled()
    _assert_synced(window, "arm", "hand")
    window.search_edit.setText("hand")
    assert label.isVisible() and label.text() == "表示するグループがありません"
    assert window.selected_controllers() == ("hand",)
    window.search_edit.clear()
    _trigger(window, "グループ/作成")
    _commit_name(tree, "Empty")
    assert not label.isVisible()
    (empty,) = window.editor.empty_groups()
    assert window.editor.children() == (
        ControllerEntry("arm", True),
        ControllerEntry("hand", True),
        empty,
    )
    assert empty.name == "Empty" and cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_hidden_controllers_register_and_ungroup(
    window: CtrlShpEditorWindow,
) -> None:
    """非表示のままグループへ登録し、親の作成・解除後も所属を保つ。"""
    tree = window.controller_tree
    check = window.show_controllers_check
    check.click()
    arm = window.editor.create_group("Arm")
    window.refresh()
    _click_row(tree, tree.topLevelItem(0))
    cmds.select("hand", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    assert tree.topLevelItem(0).child(0).isHidden()
    assert not window.editor.empty_groups()
    _assert_synced(window, "hand")

    # チェック欄にフォーカスがあるときも、検索と解除は表示設定から独立させる
    window.search_edit.setText("hand")
    check.setFocus()
    _press(check, qt.Qt.Key.Key_F, _CTRL)
    assert window.search_edit.selectedText() == "hand"
    check.setFocus()
    _press(check, qt.Qt.Key.Key_Escape)
    assert not window.search_edit.text() and not check.isChecked()

    _click_row(tree, tree.topLevelItem(0))
    _trigger(window, "グループ/作成")
    _commit_name(tree, "Body")
    assert arm.long_name == "Body / Arm"
    _trigger(window, "グループ/解除")
    assert window.editor.children() == (arm,)
    assert window.editor.controller_names(arm) == ("hand",)
    assert tree.topLevelItem(0).child(0).isHidden()


def test_tree_hidden_controllers_group_toggle_and_drag(
    window: CtrlShpEditorWindow,
) -> None:
    """Ctrlで枝だけを追加・解除し、移動時は枝に属さない非表示行を残す。"""
    editor = window.editor
    editor.add_controllers("hand")
    arm = editor.create_group("Arm")
    editor.add_controllers("arm", parent=arm)
    target = editor.create_group("Target")
    window.refresh()
    tree = window.controller_tree
    _click_row(tree, tree.topLevelItem(0))
    window.show_controllers_check.click()
    branch = tree.topLevelItem(1)
    _click_row(tree, branch, modifiers=_CTRL)
    _assert_synced(window, "hand", "arm")
    _click_row(tree, branch, modifiers=_CTRL)
    _assert_synced(window, "hand")
    _click_row(tree, branch, modifiers=_CTRL)
    assert tree.selection() == (arm,)

    # 枝の中の非表示行は一緒に移動し、子のあるグループは空と判定しない
    _drag_row(tree, branch, tree.visualItemRect(tree.topLevelItem(2)).center())
    assert editor.children() == (ControllerEntry("hand", True), target)
    assert editor.children(parent=target) == (arm,)
    assert editor.controller_names(arm) == ("arm",)
    assert not _menu_actions(window)[_REMOVE_EMPTY].isEnabled()
    _assert_synced(window, "hand", "arm")


def test_tree_remove_empty_groups(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """確認したリグの空の枝だけをまとめて削除し、欠損登録の親を保つ。"""
    editor = window.editor
    editor.set_namespace("Rig")
    foreign = editor.create_group("Arm")
    editor.set_namespace(":")
    arm = editor.create_group("Arm")
    editor.create_group("L", parent=arm)
    editor.create_group("R", parent=arm)
    leg = editor.create_group("Leg")
    left = editor.create_group("L", parent=leg)
    editor.create_group("R", parent=leg)
    editor.create_group("Other")
    editor.add_controllers("hand", parent=left)
    editor.add_controllers("arm")
    cmds.delete("hand")
    cmds.select("arm", replace=True)
    window.refresh()
    window.controller_tree.collapseAll()
    before = editor.tree_rows()
    nodes = cmds.ls(long=True)
    cmds.flushUndo()
    dialogs: list[tuple[str, tuple[str, ...], str, str]] = []

    def confirm(
        parent: qt.QWidget,
        title: str,
        text: str,
        items: Sequence[str],
        anchor: qt.QPoint,
        *,
        label: str,
        warning: str,
    ) -> bool:
        """表示内容を記録し、初回はキャンセル、2回目だけ承認する。"""
        dialogs.append((text, tuple(items), label, warning))
        return len(dialogs) == 2

    # 折りたたんだ枝も親からツリー順に提示し、Noなら構成を維持する
    monkeypatch.setattr(editor_window, "confirm_items_near", confirm)
    _trigger(window, _REMOVE_EMPTY)
    ((message, names, label, warning),) = dialogs
    assert message == "空グループを全て削除してよろしいですか？"
    assert names == ("Arm", "Arm / L", "Arm / R", "Leg / R", "Other")
    assert "5グループ" in label and "元に戻せません" in warning
    assert editor.tree_rows() == before

    # Yesの後も既存の選択、別リグ、MayaのDAGとUndo履歴を変更しない
    _trigger(window, _REMOVE_EMPTY)
    assert dialogs == [dialogs[0], dialogs[0]]
    assert editor.tree_rows() == (
        (None, leg),
        (leg, left),
        (left, ControllerEntry("hand", False)),
        (None, ControllerEntry("arm", True)),
    )
    assert not _menu_actions(window)[_REMOVE_EMPTY].isEnabled()
    assert window.controller_tree.selection() == ("arm",)
    assert cmds.ls(selection=True) == ["arm"]
    assert cmds.ls(long=True) == nodes
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    editor.set_namespace("Rig")
    assert editor.empty_groups() == (foreign,)


def test_tree_cancel_if_empty_groups_changed(
    window: CtrlShpEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """確認中に同名の別グループへ置き換わったら、承認しても削除しない。"""
    editor = window.editor
    original = editor.create_group("Arm")
    window.refresh()

    def replace_group(*_args: object, **_kwargs: object) -> bool:
        """ダイアログを開いている間のスクリプト操作を再現する。"""
        editor.ungroup(original)
        editor.create_group("Arm")
        return True

    monkeypatch.setattr(editor_window, "confirm_items_near", replace_group)
    _trigger(window, _REMOVE_EMPTY)
    (remaining,) = editor.empty_groups()
    assert remaining is not original and remaining.name == "Arm"


def test_root_namespace_label(window: CtrlShpEditorWindow) -> None:
    """先頭の空欄と実名がRootのネームスペースを区別して切り替える。"""
    combo = window.namespace_combo
    assert combo.currentIndex() == 0
    assert combo.currentText() == ""
    assert window.editor.namespace == ":"

    # 候補が増えてもルートは空欄のまま選択できる
    cmds.namespace(addNamespace="Root")
    window.refresh()
    assert combo.itemText(0) == ""
    index = combo.findText("Root")
    assert index > 0
    combo.setCurrentIndex(index)
    assert combo.currentText() == "Root"
    assert window.editor.namespace == "Root"
    combo.setCurrentIndex(0)
    assert combo.currentText() == ""
    assert window.editor.namespace == ":"


def test_tree_namespace_and_scene_change(window: CtrlShpEditorWindow) -> None:
    """リグ切替時に登録を分け、新規シーンへ以前の登録を持ち越さない。"""
    combo = window.namespace_combo
    tree = window.controller_tree
    cmds.select("arm", "Rig:arm", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    assert tree.topLevelItemCount() == 1
    combo.setCurrentIndex(combo.findText("Rig"))
    _events()
    assert window.editor.namespace == "Rig"
    assert tree.topLevelItemCount() == 0
    cmds.select("Rig:arm", replace=True)
    _events()
    _trigger(window, "コントローラー/登録")
    assert tree.topLevelItemCount() == 1

    # Pythonから同名のルート登録へ切り替えても別リグの選択を引き継がない
    window.editor.set_namespace(":")
    window.refresh()
    assert not tree.selectedItems()
    assert window.selected_controllers() == ()
    assert cmds.ls(selection=True) == ["Rig:arm"]

    _new_scene()
    _events()
    assert window.editor.namespace == ":"
    assert tree.topLevelItemCount() == 0
    assert window.selected_controllers() == ()
    assert combo.findText("Rig") == -1


def test_rename_then_delete_without_event_loop(
    window: CtrlShpEditorWindow,
) -> None:
    """一連のスクリプト内で改名・削除した場合も最後の名前を保持する。"""
    cmds.select("arm", replace=True)
    _trigger(window, "コントローラー/登録")
    cmds.rename("arm", "upperArm")
    cmds.delete("upperArm")
    _events()
    assert window.controller_tree.topLevelItem(0).text(0) == "upperArm"
    cmds.createNode("joint", name="upperArm")
    _events()
    assert window.editor.entries()[0].exists


def test_tree_search_single_row_click_commits_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """絞り込んだ1件の選び直しを、Qtの選択変更がなくても確定する。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    tree = window.controller_tree
    window.search_edit.setText("hand")
    _click_row(tree, tree.topLevelItem(1))
    window.search_edit.setText("missing")
    window.search_edit.clear()
    _events()
    assert tree.selection() == ("hand",)
    _assert_synced(window, "hand")


def test_tree_search_handles_queued_maya_selection(
    window: CtrlShpEditorWindow,
) -> None:
    """Mayaの選択直後に検索を解除しても、選んだ時点での一致行だけを残す。"""
    window.editor.add_controllers("arm", "hand")
    window.refresh()
    window.search_edit.setText("hand")
    cmds.select("arm", "hand", replace=True)
    window.search_edit.clear()
    _events()
    assert window.selected_controllers() == ("hand",)
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_selection_refresh_renamed_match_before_search_clear(
    window: CtrlShpEditorWindow,
) -> None:
    """検索中のグループ選択を、改名後に検索条件と一致したMaya選択で置き換える。"""
    arm = _register_search_arms(window)
    window.editor.set_shape(arm, shape_type="Cube")
    _events()
    tree = window.controller_tree
    window.search_edit.setText("L_")
    window.show_controllers_check.setChecked(False)
    _click_row(tree, tree.topLevelItem(0))
    _assert_synced(window, "L_shoulder", "L_elbow", "L_hand")

    # 改名と選択の通知を処理する前に、検索を解除する
    cmds.rename("R_hand", "L_finger")
    mixed = ("L_elbow", "R_elbow", "L_finger")
    cmds.select(*mixed, replace=True)
    window.search_edit.clear()
    _events()
    assert window.selected_controllers() == ("L_elbow", "L_finger")
    assert not tree.selection()
    assert tuple(cmds.ls(selection=True)) == mixed

    # 元のグループの残りと、選択時に検索対象外だった右肘は編集しない
    _offset_editor(window).spin_box.setValue(2)
    _events()
    values = window.editor.get_values(arm, names="offset1P")
    assert {n for n, v in values.items() if v["offset1P"] == 2} == {
        "L_elbow",
        "L_finger",
    }
    window.show_controllers_check.setChecked(True)
    assert tree.selection() == ("L_elbow", "L_finger")


def test_tree_search_repeated_selection_notification(
    window: CtrlShpEditorWindow,
) -> None:
    """ツリー発の選択の再通知と、登録外の選択が加わる外部操作を区別する。"""
    arm = _register_search_arms(window)
    tree = window.controller_tree
    root = tree.topLevelItem(0)
    _click_row(tree, root)
    names = window.editor.controller_names(arm)
    window.search_edit.setText("L_")
    root.setExpanded(False)
    cmds.select(*names, replace=True)
    _events()
    assert tree.selection() == (arm,) and not root.isExpanded()
    window.search_edit.clear()
    _assert_synced(window, *names)

    # 登録行が同じでも、未登録のノードを追加した場合はMayaの選択を採用する
    window.search_edit.setText("L_")
    cmds.select("armMatrix", add=True)
    _events()
    window.search_edit.clear()
    assert tree.selection() == ("L_shoulder", "L_elbow", "L_hand")
    assert tuple(cmds.ls(selection=True)) == (*names, "armMatrix")


def test_tree_search_selection_tracks_rename_and_undo(
    window: CtrlShpEditorWindow,
) -> None:
    """改名と欠損は登録単位で再評価し、解除時も存在する行だけを選択する。"""
    window.editor.add_controllers("arm", "hand")
    cmds.select("hand", "arm", replace=True)
    window.refresh()
    cmds.select("armMatrix", replace=True)
    _events()
    window.search_edit.setText("arm")
    cmds.rename("hand", "otherArm")
    _events()
    assert window.selected_controllers() == ("otherArm", "arm")
    cmds.delete("otherArm")
    _events()
    assert window.selected_controllers() == ("arm",)
    cmds.undo()
    _events()
    assert window.selected_controllers() == ("otherArm", "arm")
    cmds.redo()
    _events()
    window.search_edit.clear()
    assert window.controller_tree.selection() == ("arm",)
    assert cmds.ls(selection=True) == ["armMatrix"]


def test_tree_search_does_not_transfer_selection_between_rigs(
    window: CtrlShpEditorWindow,
) -> None:
    """同名の登録が別リグにもあっても、元の選択を別の行へ復元しない。"""
    editor = window.editor
    editor.set_namespace("Rig")
    editor.add_controllers("arm")
    editor.set_namespace(":")
    editor.add_controllers("arm", "hand")
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    window.search_edit.setText("arm")
    combo = window.namespace_combo
    combo.setCurrentIndex(combo.findText("Rig"))
    window.search_edit.clear()
    _events()
    assert not window.controller_tree.selectedItems()
    assert not window.selected_controllers()
    assert cmds.ls(selection=True) == ["arm", "hand"]


def test_tree_rename_delete_undo_and_close(
    window: CtrlShpEditorWindow,
) -> None:
    """改名・削除後も親と位置を保ち、Undoで操作可能に戻す。"""
    tree = window.controller_tree
    group = window.editor.create_group("Arm")
    window.editor.add_controllers("arm", "hand", parent=group)
    cmds.select("arm", "hand", replace=True)
    window.refresh()
    tree.topLevelItem(0).setExpanded(True)
    cmds.rename("arm", "upperArm")
    _events()
    assert tree.topLevelItem(0).child(0).text(0) == "upperArm"
    assert tree.topLevelItem(0).child(0).isSelected()
    assert window.selected_controllers() == ("upperArm", "hand")

    # 削除中の行は選択できず、UndoとRedoで有効状態が戻る
    enabled = qt.Qt.ItemFlag.ItemIsEnabled
    cmds.delete("upperArm")
    _events()
    parent = tree.topLevelItem(0)
    assert parent.isExpanded()
    assert parent.childCount() == 2
    assert parent.child(0).text(0) == "upperArm"
    assert not parent.child(0).flags() & enabled
    assert not parent.child(0).isSelected()
    assert parent.child(1).text(0) == "hand"
    assert window.selected_controllers() == ("hand",)
    cmds.undo()
    _events()
    assert tree.topLevelItem(0).child(0).flags() & enabled
    cmds.redo()
    _events()
    assert not tree.topLevelItem(0).child(0).flags() & enabled

    # 更新予約が残っていても閉じられる
    cmds.undo()
    window.dock_closed.emit()
    _events()
    assert window.is_disposed
