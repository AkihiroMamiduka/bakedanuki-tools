# coding: utf-8
"""通常版を経由する変形入力の一時保持と履歴をUIなしで確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_ctrl_shp_editor import Editor
from bd_util.maya import ctrl_shp

_scene = cast(Callable[..., str], cmds.file)
_set = cast(Callable[[str, float], None], cmds.setAttr)


@pytest.fixture
def editor() -> Iterator[Editor]:
    """登録した関節と2つの接続元を新規シーンに用意する。"""
    _scene(new=True, force=True)
    try:
        cmds.createNode("joint", name="arm")
        cmds.createNode("transform", name="first")
        cmds.createNode("transform", name="second")
        result = Editor()
        result.add_controllers("arm")
        result.set_shape("arm", shape_type="Cube", deformable=True)
        yield result
    finally:
        _scene(new=True, force=True)


def test_previous_values_and_connections_survive_independent_switches(
    editor: Editor,
) -> None:
    """役割ごとの全タイプの接続を戻し、通常版の新しい静的設定を優先する。"""
    cmds.rename("armBDMainShape", "body")
    cmds.createNode(
        "bdCtrlShp_DeformableFocusBoundingBox", name="frame", parent="arm"
    )
    main = editor.deform_inputs()
    focus = editor.deform_inputs(role="focus")
    main.set_type("arm", deform_type=1)
    main.connect("arm", destination="deformScale", source="first.scale")
    main.connect(
        "arm", destination="deformMatrix", source="first.worldMatrix[0]"
    )
    focus.set_type("arm", deform_type=3)
    focus.connect("arm", destination="deformRotate", source="second.rotate")
    focus.connect("arm", destination="deformRotateOrder", source="second")
    cmds.connectAttr("first.visibility", "body.visibility")
    before = editor.capture_settings("arm")["arm"]
    assert before.main is not None and before.focus is not None

    # 本体とフォーカスを別々の経路で通常版にする
    editor.set_shape("arm", shape_type="Cube", deformable=False)
    assert editor.capture_settings("arm")["arm"].focus == before.focus
    editor.set_deformable("arm", role="focus", deformable=False)
    _set("body.offset1P", 2.5)
    _set("frame.offset1P", 4.5)
    cmds.rename("first", "moved")
    cmds.createNode("transform", name="first")
    cmds.rename("arm", "upperArm", ignoreShape=True)
    cmds.parent("upperArm", "first")
    cmds.flushUndo()

    # 接続元が改名されても実体に追従し、復元も含めて1回ずつ取り消せる
    ordinary = editor.capture_settings("upperArm")
    editor.set_deformable("upperArm", role="focus", deformable=True)
    focus_only = editor.capture_settings("upperArm")
    editor.set_deformable("upperArm", deformable=True)
    after = editor.capture_settings("upperArm")["upperArm"]
    assert after.main is not None and after.focus is not None
    assert after.main.deformation == before.main.deformation
    assert after.focus.deformation == before.focus.deformation
    assert dict(after.main.values)["offset1P"] == 2.5
    assert dict(after.focus.values)["offset1P"] == 4.5
    assert cmds.isConnected("moved.visibility", "body.visibility")
    assert cmds.isConnected("moved.scale", "body.deformScale")
    cmds.undo()
    assert editor.capture_settings("upperArm") == focus_only
    cmds.undo()
    assert editor.capture_settings("upperArm") == ordinary
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    cmds.redo()
    assert editor.capture_settings("upperArm")["upperArm"] == after


@pytest.mark.parametrize("explicit", [False, True])
def test_regular_cube_recreation_keeps_dormant_deformation(
    editor: Editor, explicit: bool
) -> None:
    """通常版を削除して再作成しても、変形ONまで退避中の設定を適用しない。"""
    inputs = editor.deform_inputs()
    inputs.set_type("arm", deform_type=1)
    inputs.connect("arm", destination="deformScale", source="first.scale")
    inputs.set_mode("arm", group="deformScale", mode="components")
    inputs.disconnect("arm", destination="deformScaleY")
    inputs.set_mode("arm", group="deformScale", mode="compound")
    editor.set_deformable("arm", deformable=False)
    _set("armBDMainShape.geoScaleX", 2.0)
    editor.set_shape("arm", shape_type=None)
    assert editor.capture_settings("arm")["arm"].main is None
    if not explicit:
        editor.set_shape("arm", shape_type="Cube")
        assert editor.shape_states("arm")[0].deformable is False
    editor.set_shape("arm", shape_type="Cube", deformable=True)

    # 以前に手動切断した成分だけ、再接続を明示するまで未接続のままにする
    assert cmds.getAttr("armBDMainShape.geoScaleX") == 2.0
    assert cmds.getAttr("armBDMainShape.deformType") == 1
    assert cmds.isConnected("first.scale", "armBDMainShape.deformScale")
    inputs.set_mode("arm", group="deformScale", mode="components")
    assert cmds.isConnected("first.scaleX", "armBDMainShape.deformScaleX")
    assert not cmds.isConnected("first.scaleY", "armBDMainShape.deformScaleY")
    inputs.reconnect("arm", destination="deformScaleY")
    assert cmds.isConnected("first.scaleY", "armBDMainShape.deformScaleY")


def test_restoration_after_undo_uses_previous_regular_shape(
    editor: Editor,
) -> None:
    """2回目の通常版を取り消して最初の通常版へ戻ったら、当時の配線を使う。"""
    inputs = editor.deform_inputs()
    inputs.connect("arm", destination="deformScale", source="first.scale")
    editor.set_deformable("arm", deformable=False)
    cmds.flushUndo()
    editor.set_deformable("arm", deformable=True)
    inputs.connect("arm", destination="deformScale", source="second.scale")
    editor.set_deformable("arm", deformable=False)
    for _ in range(3):
        cmds.undo()
    assert editor.shape_states("arm")[0].deformable is False
    editor.set_deformable("arm", deformable=True)
    assert cmds.isConnected("first.scale", "armBDMainShape.deformScale")


def test_missing_source_on_restore_keeps_candidate_and_mode(
    editor: Editor,
) -> None:
    """外部でつないだ最後の成分が欠損しても同名の別実体は使わない。"""
    plug = "armBDMainShape.deformScaleY"
    cmds.connectAttr("first.scaleY", plug)
    editor.set_deformable("arm", deformable=False)
    cmds.delete("first")
    cmds.createNode("transform", name="first")
    cmds.flushUndo()
    warnings: list[str] = []

    def record(message: str, kind: int, data: object) -> None:
        """復元時に出力された警告だけを集める。"""
        if kind == om.MCommandMessage.kWarning and "deformScaleY" in message:
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        editor.set_deformable("arm", deformable=True)
    finally:
        om.MMessage.removeCallback(callback)
    assert len(warnings) == 1
    assert not cmds.connectionInfo(plug, isDestination=True)
    assert cmds.getAttr(plug) == 1.0
    inputs = editor.deform_inputs()
    assert inputs.mode("arm", group="deformScale") == "components"
    candidate = inputs.candidate("arm", destination="deformScaleY")
    assert candidate is not None and candidate.source_name == "first"
    assert not candidate.source_node.isValid()
    inputs.reset("arm", destination="deformScaleY")
    assert inputs.candidate("arm", destination="deformScaleY") is None


def test_driver_and_destination_replaced_together(editor: Editor) -> None:
    """変形の接続元も同時に置換するときは新しい本体同士をつなぐ。"""
    editor.add_controllers("first")
    editor.set_shape("first", shape_type="Cube", deformable=True)
    source = "firstBDMainShape.geoScaleX"
    destination = "armBDMainShape.deformScaleX"
    cmds.connectAttr(source, destination)
    editor.set_deformable("arm", "first", deformable=False)
    cmds.flushUndo()
    editor.set_deformable("first", "arm", deformable=True)
    assert cmds.isConnected(source, destination)
    cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert cmds.isConnected(source, destination)


def test_inactive_and_disconnected_sources_follow_replacement(
    editor: Editor,
) -> None:
    """同時に置換した入力元を退避中の方式と切断候補からも参照する。"""
    editor.add_controllers("first")
    editor.set_shape("first", shape_type="Cube", deformable=True)
    inputs = editor.deform_inputs()
    source = "firstBDMainShape.geoScale"
    target = "armBDMainShape.deformScale"
    for axis in "XY":
        cmds.connectAttr(source + axis, target + axis)
    inputs.disconnect("arm", destination="deformScaleY")
    inputs.set_mode("arm", group="deformScale", mode="compound")
    editor.set_deformable("first", "arm", deformable=False)
    cmds.flushUndo()
    editor.set_deformable("arm", "first", deformable=True)
    assert not cmds.isConnected(source + "X", target + "X")
    inputs.set_mode("arm", group="deformScale", mode="components")
    assert cmds.isConnected(source + "X", target + "X")
    assert not cmds.isConnected(source + "Y", target + "Y")
    candidate = inputs.candidate("arm", destination="deformScaleY")
    assert candidate is not None and candidate.source_node.isValid()
    inputs.reconnect("arm", destination="deformScaleY")
    assert cmds.isConnected(source + "Y", target + "Y")


def test_deformation_is_local_to_editor_parent_and_scene(
    editor: Editor,
) -> None:
    """別リグの同名登録や作り直した親、新規シーンと退避情報を共有しない。"""
    inputs = editor.deform_inputs()
    inputs.set_type("arm", deform_type=3)
    inputs.connect("arm", destination="deformRotateOrder", source="first")
    inputs.disconnect("arm", destination="deformRotateOrder")
    editor.set_deformable("arm", deformable=False)
    cmds.namespace(addNamespace="Rig")
    cmds.createNode("transform", name="Rig:arm")
    editor.set_namespace("Rig")
    editor.add_controllers("arm")
    editor.set_shape("arm", shape_type="Cube", deformable=True)
    assert inputs.candidate("arm", destination="deformRotateOrder") is None
    assert cmds.getAttr("Rig:armBDMainShape.deformType") == 0
    editor.set_namespace(":")
    editor.set_deformable("arm", deformable=True)
    assert cmds.getAttr("armBDMainShape.deformType") == 3
    assert inputs.candidate("arm", destination="deformRotateOrder") is not None

    # 登録が再び有効になっても削除前の実体から設定を引き継がない
    for new_scene in (False, True):
        inputs.set_type("arm", deform_type=3)
        editor.set_deformable("arm", deformable=False)
        if new_scene:
            _scene(new=True, force=True)
        else:
            cmds.delete("arm")
        cmds.createNode("transform", name="arm")
        editor.set_shape("arm", shape_type="Cube", deformable=True)
        result = editor.capture_settings("arm")["arm"].main
        assert result is not None
        assert result.deformation == ctrl_shp.DeformationSettings(0)
        assert inputs.candidate("arm", destination="deformRotateOrder") is None
