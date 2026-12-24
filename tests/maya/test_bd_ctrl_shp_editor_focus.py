# coding: utf-8
"""登録した親のフォーカスの有効化・先頭配置と、一時保持した設定の復元を確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import Editor, Group

_scene = cast(Callable[..., str], cmds.file)
_set = cast(Callable[[str, float], None], cmds.setAttr)
_ARM = "armBDFocusBBShape"
_HAND = "handBDFocusBBShape"


@pytest.fixture
def rig() -> Iterator[tuple[Editor, Group]]:
    """通常版、変形版、本体なしの登録と未登録の接続元を用意する。"""
    _scene(new=True, force=True)
    try:
        cmds.createNode("joint", name="arm")
        for name in ("hand", "empty", "driver"):
            cmds.createNode("transform", name=name)
        editor = Editor()
        group = editor.create_group("Body")
        editor.add_controllers("arm", "hand", "empty", parent=group)
        editor.set_shape("arm", shape_type="Cube", deformable=True)
        editor.set_shape("hand", shape_type="Cube")
        yield editor, group
    finally:
        _scene(new=True, force=True)


def test_group_enable_and_preview(rig: tuple[Editor, Group]) -> None:
    """登録の重複と本体なしを除き、両版の本体に通常版をまとめて作成する。"""
    editor, group = rig
    cmds.select("driver", replace=True)
    cmds.flushUndo()
    preview = editor.preview_focus("hand", group, enabled=True)
    assert [(c.controller_name, c.action) for c in preview.changes] == [
        ("hand", "create"),
        ("arm", "create"),
        ("empty", "unchanged"),
    ]
    names = editor.controller_names("hand", group)
    query = editor.controller_query()
    assert query.preview_focus(*names, enabled=True) == preview
    assert not query.preview_move_focus_first(*names).would_change
    assert all(s.focus_is_first is None for s in query.shape_states(*names))
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    editor.set_focus("hand", group, enabled=True)
    arm, hand, empty = editor.shape_states(group)
    assert arm.focus_deformable is False and hand.focus_deformable is False
    assert arm.focus_is_first and hand.focus_is_first
    assert not empty.has_focus_bounding_box
    assert cmds.ls(selection=True) == ["driver"]
    editor.set_focus(group, enabled=True)
    cmds.undo()
    assert not any(
        s.has_focus_bounding_box for s in editor.shape_states(group)
    )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert cmds.objExists(_ARM) and cmds.objExists(_HAND)


def test_existing_focus_only_moves_on_request(
    rig: tuple[Editor, Group],
) -> None:
    """既存の順序は明示操作まで保ち、移動ではフォーカスを作り直さない。"""
    editor, group = rig
    cmds.createNode("bdCtrlShp_FocusBoundingBox", name="frame", parent="arm")
    editor.set_focus("hand", enabled=True)
    original = cmds.ls("frame", uuid=True)
    cmds.flushUndo()
    editor.set_focus(group, enabled=True)
    assert editor.shape_states("arm")[0].focus_is_first is False
    preview = editor.preview_move_focus_first(group)
    assert [c.action for c in preview.changes] == [
        "reorder",
        "unchanged",
        "unchanged",
    ]
    query = editor.controller_query()
    assert (
        query.preview_move_focus_first(*editor.controller_names(group))
        == preview
    )
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    editor.move_focus_first(group)
    assert editor.shape_states("arm")[0].focus_is_first
    assert cmds.ls("frame", uuid=True) == original
    editor.move_focus_first(group)
    cmds.undo()
    assert editor.shape_states("arm")[0].focus_is_first is False
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert editor.shape_states("arm")[0].focus_is_first


def test_restore_mixed_versions_in_one_undo(rig: tuple[Editor, Group]) -> None:
    """手動で名付けた通常版と変形版の静的設定・接続を親ごとに復元する。"""
    editor, group = rig
    editor.set_focus(group, enabled=True)
    editor.set_deformable("hand", role="focus", deformable=True)
    cmds.rename(_ARM, "frame")
    _set("frame.axis1", 4)
    _set("frame.showShape", True)
    _set("frame.offset1P", 2.5)
    _set(f"{_HAND}.offset3N", 3.25)
    main = editor.deform_inputs()
    main.connect("arm", destination="deformScale", source="driver.scale")
    focus = editor.deform_inputs(role="focus")
    focus.set_type("hand", deform_type=3)
    focus.connect("hand", destination="deformRotate", source="driver.rotate")
    focus.connect("hand", destination="deformRotateOrder", source="driver")
    focus.connect("hand", destination="deformMatrix", source="driver.matrix")
    before = editor.capture_settings(group)
    bodies = cmds.ls("armBDMainShape", "handBDMainShape", uuid=True)
    cmds.flushUndo()

    # OFFでは保持した設定を現在のシーンの値に混ぜない
    editor.set_focus(group, enabled=False)
    hidden = editor.capture_settings(group)
    for name, state in hidden.items():
        assert state.focus is None and state.main == before[name].main
    editor.set_focus(group, enabled=True)
    assert editor.capture_settings(group) == before
    assert cmds.ls("armBDMainShape", "handBDMainShape", uuid=True) == bodies
    cmds.undo()
    assert editor.capture_settings(group) == hidden
    cmds.undo()
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    cmds.redo()
    assert editor.capture_settings(group) == before


@pytest.mark.parametrize("regular", [False, True])
def test_restore_component_memory_after_rename(
    rig: tuple[Editor, Group], regular: bool
) -> None:
    """通常版を経由しても手動切断と退避中の方式を保ち、改名後の実体に戻す。"""
    editor, _ = rig
    editor.set_focus("arm", enabled=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    focus = editor.deform_inputs(role="focus")
    focus.set_type("arm", deform_type=1)
    focus.connect("arm", destination="deformScale", source="driver.scale")
    focus.set_mode("arm", group="deformScale", mode="components")
    focus.disconnect("arm", destination="deformScaleY")
    focus.set_mode("arm", group="deformScale", mode="compound")
    if regular:
        editor.set_deformable("arm", role="focus", deformable=False)
    _set(f"{_ARM}.offset1N", 4.75)
    editor.set_focus("arm", enabled=False)
    cmds.rename("arm", "elbow", ignoreShape=True)
    cmds.rename("driver", "moved")
    cmds.createNode("transform", name="driver")
    editor.set_focus("elbow", enabled=True)
    assert editor.shape_states("elbow")[0].focus_deformable is not regular
    if regular:
        editor.set_deformable("elbow", role="focus", deformable=True)
    assert cmds.getAttr(f"{_ARM}.offset1N") == 4.75
    assert cmds.getAttr(f"{_ARM}.deformType") == 1
    assert cmds.isConnected("moved.scale", f"{_ARM}.deformScale")
    focus.set_mode("elbow", group="deformScale", mode="components")
    assert cmds.isConnected("moved.scaleX", f"{_ARM}.deformScaleX")
    assert not cmds.connectionInfo(f"{_ARM}.deformScaleY", isDestination=True)
    focus.reconnect("elbow", destination="deformScaleY")
    assert cmds.isConnected("moved.scaleY", f"{_ARM}.deformScaleY")


def test_deleted_source_is_not_replaced_by_name(
    rig: tuple[Editor, Group],
) -> None:
    """接続元を作り直した場合、元の指定を候補に残し、新しい実体には接続しない。"""
    editor, _ = rig
    editor.set_focus("arm", enabled=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    focus = editor.deform_inputs(role="focus")
    focus.connect("arm", destination="deformScaleZ", source="driver.scaleZ")
    editor.set_focus("arm", enabled=False)
    cmds.delete("driver")
    cmds.createNode("transform", name="driver")
    editor.set_focus("arm", enabled=True)
    assert not cmds.connectionInfo(f"{_ARM}.deformScaleZ", isDestination=True)
    assert cmds.getAttr(f"{_ARM}.deformScaleZ") == 1.0
    candidate = focus.candidate("arm", destination="deformScaleZ")
    assert candidate is not None and candidate.source_name == "driver"
    assert not candidate.source_node.isValid()
    assert focus.mode("arm", group="deformScale") == "components"


def test_undo_restores_the_settings_of_the_previous_off(
    rig: tuple[Editor, Group],
) -> None:
    """過去のOFF直後へ戻って再編集するときはその時点の範囲を使用する。"""
    editor, _ = rig
    editor.set_focus("arm", enabled=True)
    _set(f"{_ARM}.offset1P", 2.0)
    editor.set_focus("arm", enabled=False)
    cmds.flushUndo()
    editor.set_focus("arm", enabled=True)
    _set(f"{_ARM}.offset1P", 5.0)
    editor.set_focus("arm", enabled=False)
    for _ in range(3):
        cmds.undo()
    assert not cmds.objExists(_ARM)
    editor.set_focus("arm", enabled=True)
    assert cmds.getAttr(f"{_ARM}.offset1P") == 2.0


def test_restore_source_and_destination_together(
    rig: tuple[Editor, Group],
) -> None:
    """接続先を先に指定しても別の親の新しいフォーカスから入力を復元する。"""
    editor, group = rig
    editor.set_focus(group, enabled=True)
    editor.set_deformable(group, role="focus", deformable=True)
    source = f"{_ARM}.deformScaleX"
    target = f"{_HAND}.deformScaleX"
    cmds.connectAttr("driver.scaleX", source)
    cmds.connectAttr(source, target)
    editor.set_focus(group, enabled=False)
    assert not cmds.objExists(_ARM) and not cmds.objExists(_HAND)
    editor.set_focus("hand", "arm", enabled=True)
    assert cmds.isConnected("driver.scaleX", source)
    assert cmds.isConnected(source, target)
    cmds.undo()
    assert not cmds.objExists(_ARM) and not cmds.objExists(_HAND)
    cmds.redo()
    assert cmds.isConnected(source, target)
    cmds.undo()
    editor.set_focus(group, enabled=True)
    assert cmds.isConnected(source, target)


def test_protected_focus_does_not_replace_saved_settings(
    rig: tuple[Editor, Group],
) -> None:
    """保護した親を変更せず、残す本体の追加属性はフォーカスの復元を妨げない。"""
    editor, group = rig
    editor.set_focus(group, enabled=True)
    cmds.addAttr(_ARM, longName="keepMe", attributeType="bool")
    cmds.addAttr("handBDMainShape", longName="extra", attributeType="bool")
    _set(f"{_HAND}.offset2P", 3.0)
    protected = cmds.ls(_ARM, uuid=True)
    preview = editor.preview_focus(group, enabled=False)
    assert [c.controller_name for c in preview.skipped] == ["arm"]
    editor.set_focus(group, enabled=False)
    assert cmds.objExists(f"{_ARM}.keepMe") and not cmds.objExists(_HAND)
    editor.set_focus(group, enabled=True)
    assert cmds.ls(_ARM, uuid=True) == protected
    assert cmds.getAttr(f"{_HAND}.offset2P") == 3.0
    assert cmds.objExists("handBDMainShape.extra")


def test_saved_focus_is_local_to_parent(rig: tuple[Editor, Group]) -> None:
    """別リグの同名登録や作り直した同名の親に退避設定が漏れない。"""
    editor, _ = rig
    editor.set_focus("arm", enabled=True)
    _set(f"{_ARM}.offset1P", 3.25)
    editor.set_focus("arm", enabled=False)
    cmds.namespace(addNamespace="Rig")
    cmds.createNode("transform", name="Rig:arm")
    editor.set_namespace("Rig")
    editor.add_controllers("arm")
    editor.set_shape("arm", shape_type="Cube")
    editor.set_focus("arm", enabled=True)
    assert cmds.getAttr(f"Rig:{_ARM}.offset1P") == 0.5
    editor.set_namespace(":")
    editor.set_focus("arm", enabled=True)
    assert cmds.getAttr(f"{_ARM}.offset1P") == 3.25
    editor.set_focus("arm", enabled=False)
    cmds.delete("arm")
    cmds.createNode("transform", name="arm")
    editor.set_shape("arm", shape_type="Cube")
    editor.set_focus("arm", enabled=True)
    assert cmds.getAttr(f"{_ARM}.offset1P") == 0.5
