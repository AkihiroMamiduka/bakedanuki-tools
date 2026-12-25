# coding: utf-8
"""通常版・None・フォーカスOFFを経由する一時保持と履歴をUIなしで確認する。"""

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


@pytest.fixture
def deformation_warnings() -> Iterator[list[str]]:
    """通常版への置換から変形版への復元まで、変形属性の警告を記録する。"""
    warnings: list[str] = []

    def record(message: str, kind: int, data: object) -> None:
        """変形属性が接続のどちら側にあっても警告を拾う。"""
        if kind == om.MCommandMessage.kWarning and ".deform" in message:
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        yield warnings
    finally:
        om.MMessage.removeCallback(callback)


def test_previous_values_and_connections_survive_independent_switches(
    editor: Editor, deformation_warnings: list[str]
) -> None:
    """両役の入力を警告なく退避・復元し、通常版の新しい静的設定を優先する。"""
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
    assert not deformation_warnings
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
    assert not deformation_warnings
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


def test_warn_only_for_unretained_output_on_same_plug(
    editor: Editor, deformation_warnings: list[str]
) -> None:
    """同じ変形属性への入力は退避し、失われる出力だけを警告する。"""
    plug = "armBDMainShape.deformScaleX"
    cmds.connectAttr("first.scaleX", plug)
    cmds.connectAttr(plug, "second.scaleX")
    editor.set_deformable("arm", deformable=False)
    (warning,) = deformation_warnings
    assert plug in warning and "second.scaleX" in warning
    assert not cmds.connectionInfo("second.scaleX", isDestination=True)

    editor.set_deformable("arm", deformable=True)
    assert cmds.isConnected("first.scaleX", plug)
    assert not cmds.connectionInfo("second.scaleX", isDestination=True)
    assert deformation_warnings == [warning]


def test_missing_source_on_restore_keeps_candidate_and_mode(
    editor: Editor, deformation_warnings: list[str]
) -> None:
    """外部でつないだ最後の成分が欠損しても同名の別実体は使わない。"""
    plug = "armBDMainShape.deformScaleY"
    cmds.connectAttr("first.scaleY", plug)
    editor.set_deformable("arm", deformable=False)
    assert not deformation_warnings
    cmds.delete("first")
    cmds.createNode("transform", name="first")
    cmds.flushUndo()
    editor.set_deformable("arm", deformable=True)
    (warning,) = deformation_warnings
    assert plug in warning and "first.scale" in warning
    assert not cmds.connectionInfo(plug, isDestination=True)
    assert cmds.getAttr(plug) == 1.0
    inputs = editor.deform_inputs()
    assert inputs.mode("arm", group="deformScale") == "components"
    candidate = inputs.candidate("arm", destination="deformScaleY")
    assert candidate is not None and candidate.source_name == "first"
    assert not candidate.source_node.isValid()
    inputs.reset("arm", destination="deformScaleY")
    assert inputs.candidate("arm", destination="deformScaleY") is None


def test_driver_and_destination_replaced_together(
    editor: Editor, deformation_warnings: list[str]
) -> None:
    """入力元も同時に置換するときは警告なく新しい本体同士をつなぐ。"""
    editor.add_controllers("first")
    editor.set_shape("first", shape_type="Cube", deformable=True)
    source = "firstBDMainShape.geoScaleX"
    destination = "armBDMainShape.deformScaleX"
    cmds.connectAttr(source, destination)
    editor.set_deformable("arm", "first", deformable=False)
    cmds.flushUndo()
    editor.set_deformable("first", "arm", deformable=True)
    assert cmds.isConnected(source, destination)
    assert not deformation_warnings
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


@pytest.mark.parametrize("enabled", [False, True])
def test_none_preserves_focus_choice_and_both_deformations(
    editor: Editor, enabled: bool
) -> None:
    """フォーカスの有効状態を維持し、OFFなら明示的なONまで復元を遅らせる。"""
    editor.set_focus("arm", enabled=True)
    editor.set_deformable("arm", deformable=True, role="focus")
    cmds.rename("armBDMainShape", "body")
    cmds.rename("armBDFocusBBShape", "frame")
    cmds.createNode("locator", name="other", parent="arm")
    _set("body.overrideEnabled", True)
    _set("body.overrideColor", 13)
    _set("body.offset1P", 2.5)
    _set("frame.offset1P", 4.5)
    _set("frame.showShape", True)
    main = editor.deform_inputs()
    focus = editor.deform_inputs(role="focus")
    main.set_type("arm", deform_type=1)
    main.connect("arm", destination="deformScale", source="first.scale")
    focus.set_type("arm", deform_type=3)
    focus.connect("arm", destination="deformRotate", source="second.rotate")
    focus.connect("arm", destination="deformMatrix", source="second.matrix")
    before = editor.capture_settings("arm")
    if not enabled:
        editor.set_focus("arm", enabled=False)
    expected = editor.capture_settings("arm")
    cmds.flushUndo()

    # 再度のNoneで退避内容を失わず、親の改名後も同名の別の親へ渡さない
    editor.set_shape("arm", shape_type=None)
    editor.set_shape("arm", shape_type=None)
    assert cmds.listRelatives("arm", shapes=True) == ["other"]
    cmds.undo()
    assert editor.capture_settings("arm") == expected
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    cmds.rename("arm", "elbow")
    cmds.createNode("joint", name="arm", skipSelect=True)
    editor.add_controllers("arm")
    editor.set_shape("arm", "elbow", shape_type="Cube")
    arm, elbow = editor.shape_states("arm", "elbow")
    assert arm.deformable is False and not arm.has_focus_bounding_box
    assert elbow.deformable is True and elbow.has_focus_bounding_box == enabled
    if not enabled:
        editor.set_focus("elbow", enabled=True)
    restored = editor.capture_settings("elbow")["elbow"]
    assert restored.main == before["arm"].main
    assert restored.focus == before["arm"].focus
    assert editor.shape_states("elbow")[0].focus_is_first
    assert cmds.objExists("other")


def test_none_override_main_version_and_preserve_disconnected_candidates(
    editor: Editor,
) -> None:
    """通常版を明示した本体と、既に通常版だったフォーカスの退避入力を分ける。"""
    editor.set_focus("arm", enabled=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    main = editor.deform_inputs()
    focus = editor.deform_inputs(role="focus")
    for inputs, source in ((main, "first.scale"), (focus, "second.scale")):
        inputs.connect("arm", destination="deformScale", source=source)
        inputs.set_mode("arm", group="deformScale", mode="components")
        inputs.disconnect("arm", destination="deformScaleY")
        inputs.set_mode("arm", group="deformScale", mode="compound")
    editor.set_deformable("arm", role="focus", deformable=False)
    editor.set_shape("arm", shape_type=None)
    cmds.rename("second", "moved")
    cmds.createNode("transform", name="second")
    editor.set_shape("arm", shape_type="Cube", deformable=False)
    (state,) = editor.shape_states("arm")
    assert state.deformable is False and state.focus_deformable is False

    # それぞれの変形を再度有効にし、手動で切断していた成分を再接続する
    editor.set_deformable("arm", deformable=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    for inputs, shape, source in (
        (main, "armBDMainShape", "first.scale"),
        (focus, "armBDFocusBBShape", "moved.scale"),
    ):
        target = f"{shape}.deformScale"
        assert cmds.isConnected(source, target)
        inputs.set_mode("arm", group="deformScale", mode="components")
        assert cmds.isConnected(source + "X", target + "X")
        assert not cmds.connectionInfo(target + "Y", isDestination=True)
        inputs.reconnect("arm", destination="deformScaleY")
        assert cmds.isConnected(source + "Y", target + "Y")


def test_none_undo_restores_previous_deleted_pair(editor: Editor) -> None:
    """2回目の削除を取り消し、最初のNoneから分岐して元の両設定で再作成する。"""
    editor.set_focus("arm", enabled=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    inputs = editor.deform_inputs()
    inputs.connect("arm", destination="deformScale", source="first.scale")
    editor.set_values("arm", role="focus", values={"offset1P": 2})
    first = editor.capture_settings("arm")
    editor.set_shape("arm", shape_type=None)
    cmds.flushUndo()
    editor.set_shape("arm", shape_type="Cube")
    inputs.connect("arm", destination="deformScale", source="second.scale")
    editor.set_values("arm", role="focus", values={"offset1P": 5})
    editor.set_focus("arm", enabled=False)
    editor.set_shape("arm", shape_type=None)
    for _ in range(5):
        cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert not cmds.listRelatives("arm", shapes=True)
    editor.set_shape("arm", shape_type="Cube")
    assert editor.capture_settings("arm") == first


@pytest.mark.parametrize("flush", [False, True])
def test_none_rebinds_recreated_sources_across_roles(
    editor: Editor, flush: bool
) -> None:
    """複数の親の本体とフォーカスを連結し、作成順に依存せず両端を復元する。"""
    editor.add_controllers("first")
    editor.set_shape("first", shape_type="Cube", deformable=True)
    editor.set_focus("arm", "first", enabled=True)
    editor.set_deformable("arm", "first", role="focus", deformable=True)
    source = "firstBDMainShape.geoScaleX"
    middle = "armBDFocusBBShape.deformScaleX"
    target = "armBDMainShape.deformScaleX"
    cmds.connectAttr(source, middle)
    cmds.connectAttr(middle, target)
    editor.set_shape("first", "arm", shape_type=None)
    if flush:
        cmds.flushUndo()
    for order in (("arm", "first"), ("first", "arm")):
        editor.set_shape(*order, shape_type="Cube")
        assert cmds.isConnected(source, middle)
        assert cmds.isConnected(middle, target)
        cmds.undo()
        assert not cmds.objExists("armBDMainShape")


def test_undo_first_none_removes_uncommitted_settings(editor: Editor) -> None:
    """最初のNoneを取り消した後の外部削除から、取り消した設定を復元しない。"""
    editor.set_focus("arm", enabled=True)
    cmds.createNode("locator", name="other", parent="arm")
    _set("armBDMainShape.size", 2.0)
    editor.set_shape("arm", shape_type=None)
    cmds.undo()
    cmds.delete("armBDMainShape", "armBDFocusBBShape")
    editor.set_shape("arm", shape_type="Cube")
    (state,) = editor.shape_states("arm")
    assert not state.has_focus_bounding_box and state.deformable is False
    assert cmds.getAttr("armBDMainShape.size") == 1.0
