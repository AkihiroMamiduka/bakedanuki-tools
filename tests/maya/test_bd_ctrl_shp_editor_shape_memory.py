# coding: utf-8
"""CubeとCircleの間で、親ごとの一時保持と共通属性の優先順位を確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast
from unittest.mock import patch

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import Editor
from bd_util.maya import ctrl_shp

_scene = cast(Callable[..., str], cmds.file)
_set = cast(Callable[[str, float], None], cmds.setAttr)


@pytest.fixture
def editor() -> Iterator[Editor]:
    """通常版と変形版の両方を作れる親を登録する。"""
    _scene(new=True, force=True)
    try:
        cmds.createNode("joint", name="arm")
        cmds.createNode("transform", name="hand")
        result = Editor()
        result.add_controllers("arm", "hand")
        yield result
    finally:
        _scene(new=True, force=True)


def test_current_values_override_saved_values_on_round_trip(
    editor: Editor,
) -> None:
    """親属性が異なる同名の末端は引き継ぎ、名前が異なる値は個別に復元する。"""
    editor.set_shape("arm", shape_type=ctrl_shp.names.CUBE)
    body = "armBDMainShape"
    _set(body + ".scale1P2", 0.75)
    _set(body + ".scale1P3", 0.5)
    _set(body + ".offset2P", 4.0)
    _set(body + ".offset2N", -3.0)
    _set(body + ".rootSize", 2.0)
    _set(body + ".geoScaleX", 1.5)
    editor.set_shape("arm", shape_type=ctrl_shp.names.CIRCLE)
    assert cmds.getAttr(body + ".scale1P3") == 0.5
    assert cmds.getAttr(body + ".offset2") == 0.0
    assert cmds.getAttr(body + ".rootSize") == 2.0

    # シーンで調整した最新値を、以前のCubeの共通値で上書きしない
    _set(body + ".offset2", 5.0)
    _set(body + ".scale1P3", 0.25)
    _set(body + ".geoScaleX", 3.0)
    _set(body + ".overrideColor", 18)
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr(body + ".scale1P2") == 0.75
    assert cmds.getAttr(body + ".scale1P3") == 0.25
    assert cmds.getAttr(body + ".geoScaleX") == 3.0
    assert cmds.getAttr(body + ".overrideColor") == 18
    assert cmds.getAttr(body + ".offset2P") == 4.0
    assert cmds.getAttr(body + ".offset2N") == -3.0
    _set(body + ".geoScaleX", 4.0)
    editor.set_shape("arm", shape_type="Circle")
    assert cmds.getAttr(body + ".offset2") == 5.0
    assert cmds.getAttr(body + ".geoScaleX") == 4.0


@pytest.mark.parametrize("branch", (False, True))
def test_rebuild_after_redo_or_branch(editor: Editor, branch: bool) -> None:
    """削除のRedo後と、過去のCircleに戻って分岐した場合の両設定を区別する。"""
    editor.set_shape("arm", shape_type="Cube")
    body = "armBDMainShape"
    _set(body + ".scale1P2", 0.25)
    editor.set_shape("arm", shape_type="Circle")
    _set(body + ".offset2", 3.0)
    cmds.flushUndo()

    # 両方の固有値を変更し、本体を削除するまでの5操作を往復する
    editor.set_shape("arm", shape_type="Cube")
    _set(body + ".scale1P2", 0.75)
    editor.set_shape("arm", shape_type="Circle")
    _set(body + ".offset2", 5.0)
    editor.set_shape("arm", shape_type=None)
    for _ in range(5):
        cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr(body + ".offset2") == 3.0
    for _ in range(5):
        cmds.redo()
    assert not cmds.objExists(body)

    # 取り消した時点より後の退避情報を新しい編集に混ぜない
    if branch:
        for _ in range(5):
            cmds.undo()
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.getAttr(body + ".scale1P2") == (0.25 if branch else 0.75)
    editor.set_shape("arm", shape_type="Circle")
    assert cmds.getAttr(body + ".offset2") == (3.0 if branch else 5.0)


def test_none_and_regular_body_preserve_both_roles(editor: Editor) -> None:
    """別形状で再作成し、通常版を経由しても本体とフォーカスの入力を分ける。"""
    editor.set_shape("arm", shape_type="Cube", deformable=True)
    editor.set_focus("arm", enabled=True)
    editor.set_deformable("arm", role="focus", deformable=True)
    cmds.rename("armBDMainShape", "body")
    cmds.rename("armBDFocusBBShape", "frame")
    _set("body.scale1P2", 0.5)
    _set("body.rootSize", 2.5)
    _set("body.deformType", 1)
    _set("frame.offset1P", 4.5)
    cmds.connectAttr("hand.scale", "body.deformScale")
    cmds.connectAttr("hand.matrix", "frame.deformMatrix")
    before = editor.capture_settings("arm")["arm"]

    # Noneの前の版と両役の短名・接続は、新しい形状にも復元する
    editor.set_shape("arm", shape_type=None)
    cmds.flushUndo()
    editor.set_shape("arm", shape_type="Circle")
    assert cmds.nodeType("body") == "bdCtrlShp_DeformableCircle"
    assert cmds.getAttr("body.rootSize") == 2.5
    assert cmds.isConnected("hand.scale", "body.deformScale")
    assert cmds.isConnected("hand.matrix", "frame.deformMatrix")
    assert editor.shape_states("arm")[0].focus_is_first
    assert editor.capture_settings("arm")["arm"].focus == before.focus

    # 通常版同士の置換中は接続せず、変形版に戻した時点で復元する
    _set("body.offset2", 2.0)
    editor.set_deformable("arm", deformable=False)
    editor.set_shape("arm", shape_type="Cube")
    assert cmds.nodeType("body") == "bdCtrlShp_Cube"
    assert cmds.isConnected("hand.matrix", "frame.deformMatrix")
    editor.set_deformable("arm", deformable=True)
    assert editor.capture_settings("arm")["arm"] == before
    editor.set_shape("arm", shape_type="Circle")
    assert cmds.getAttr("body.offset2") == 2.0
    assert cmds.isConnected("hand.scale", "body.deformScale")


def test_mixed_shape_and_version_changes_in_one_call(editor: Editor) -> None:
    """形状ごと変える親と版だけ変える親に、固有値と変形接続を別々に戻す。"""
    cmds.createNode("transform", name="driver")
    parents = ("arm", "hand")
    editor.set_shape(*parents, shape_type="Cube", deformable=True)
    _set("armBDMainShape.scale1P2", 0.25)
    _set("handBDMainShape.scale1P2", 0.75)
    cmds.connectAttr("driver.matrix", "armBDMainShape.deformMatrix")
    cmds.connectAttr("driver.scale", "handBDMainShape.deformScale")
    editor.set_deformable(*parents, deformable=False)
    editor.set_shape("hand", shape_type="Circle")
    _set("handBDMainShape.offset2", 4.0)
    before = editor.capture_settings(*parents)
    cmds.flushUndo()

    # arm は形状と版、hand は版だけを変える。両方を一度に取り消せる
    editor.set_shape(*parents, shape_type="Circle", deformable=True)
    assert cmds.isConnected("driver.matrix", "armBDMainShape.deformMatrix")
    assert cmds.isConnected("driver.scale", "handBDMainShape.deformScale")
    cmds.undo()
    assert editor.capture_settings(*parents) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    _set("armBDMainShape.offset2", 2.0)
    editor.set_shape(*parents, shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.scale1P2") == 0.25
    assert cmds.getAttr("handBDMainShape.scale1P2") == 0.75
    editor.set_shape(*parents, shape_type="Circle")
    assert cmds.getAttr("armBDMainShape.offset2") == 2.0
    assert cmds.getAttr("handBDMainShape.offset2") == 4.0


def test_dormant_inputs_with_short_undo_queue(editor: Editor) -> None:
    """古いシェイプが履歴から消えても、別の親とUndo可能な本体の配線を保つ。"""
    parents = ("arm", "hand")
    cmds.createNode("transform", name="driver")
    editor.set_shape(*parents, shape_type="Cube", deformable=True)
    cmds.connectAttr("driver.matrix", "armBDMainShape.deformMatrix")
    cmds.connectAttr("driver.scale", "handBDMainShape.deformScale")
    undo_info = cast(Callable[..., int], cmds.undoInfo)
    infinite = bool(undo_info(query=True, infinity=True))
    length = undo_info(query=True, length=True)

    def check_connections() -> None:
        """2つの親で異なる入力が同じ接続元に戻ることを確認する。"""
        assert cmds.isConnected("driver.matrix", "armBDMainShape.deformMatrix")
        assert cmds.isConnected("driver.scale", "handBDMainShape.deformScale")

    try:
        # 短い履歴から押し出される本体と、まだ復元可能な本体を混在させる
        cmds.flushUndo()
        undo_info(infinity=False, length=1)
        editor.set_deformable(*parents, deformable=False)
        for _ in range(3):
            editor.set_shape("hand", shape_type="Circle")
            editor.set_shape(*parents, shape_type="Circle", deformable=True)
            check_connections()
            editor.set_shape(*parents, shape_type="Cube")
            editor.set_deformable(*parents, deformable=False)
            cmds.undo()
            check_connections()
            cmds.redo()
    finally:
        cmds.flushUndo()
        undo_info(length=length, infinity=infinite)


def test_partial_protection_and_failed_replacement(editor: Editor) -> None:
    """置換できた親だけ退避し、保護や失敗を経ても親ごとの固有値を保つ。"""
    editor.set_shape("arm", shape_type="Cube")
    editor.set_shape("hand", shape_type="Cube", deformable=True)
    _set("armBDMainShape.scale1P2", 0.25)
    _set("handBDMainShape.scale1P2", 0.75)
    editor.set_shape("arm", "hand", shape_type="Circle")
    _set("armBDMainShape.offset2", 2.0)
    _set("handBDMainShape.offset2", 3.0)
    cmds.addAttr("handBDMainShape", longName="keep", attributeType="bool")
    editor.set_shape("arm", "hand", shape_type="Cube")
    assert cmds.getAttr("armBDMainShape.scale1P2") == 0.25
    assert cmds.getAttr("handBDMainShape.offset2") == 3.0
    cmds.deleteAttr("handBDMainShape.keep")
    _set("handBDMainShape.offset2", 4.0)
    before = editor.capture_settings("arm", "hand")
    cmds.flushUndo()

    # 事前確認を通過しても、実行失敗時は復元候補を消費しない
    with patch.object(ctrl_shp, "set_shape", side_effect=RuntimeError):
        with pytest.raises(RuntimeError):
            editor.set_shape("hand", "arm", shape_type="Cube")
    assert editor.capture_settings("arm", "hand") == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    editor.set_shape("hand", "arm", shape_type="Cube")
    assert cmds.getAttr("handBDMainShape.scale1P2") == 0.75
    editor.set_shape("arm", "hand", shape_type="Circle")
    assert cmds.getAttr("armBDMainShape.offset2") == 2.0
    assert cmds.getAttr("handBDMainShape.offset2") == 4.0
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_Circle"
    assert cmds.nodeType("handBDMainShape") == "bdCtrlShp_DeformableCircle"


def test_shape_memory_follows_parent_in_one_editor(editor: Editor) -> None:
    """親の改名に追従し、同じ名前の新しい親や別のEditorへ退避値を渡さない。"""
    editor.set_shape("arm", "hand", shape_type="Cube")
    name = "scale1P2"
    default = ctrl_shp.attribute_definition("Cube", name).default_value
    _set("armBDMainShape.scale1P2", 0.25)
    _set("handBDMainShape.scale1P2", 0.75)
    editor.set_shape("arm", "hand", shape_type="Circle")
    cmds.rename("arm", "elbow")
    cmds.createNode("joint", name="arm")
    editor.add_controllers("arm")
    editor.set_shape("elbow", "arm", shape_type="Cube")
    result = editor.capture_settings("elbow", "arm")
    elbow, arm = result["elbow"].main, result["arm"].main
    assert elbow is not None and arm is not None
    assert dict(elbow.values)[name] == 0.25
    assert dict(arm.values)[name] == default

    # 同じシーン・同じ親を登録しても他の編集インスタンスからは参照しない
    other = Editor()
    other.add_controllers("hand")
    other.set_shape("hand", shape_type="Cube")
    assert cmds.getAttr("handBDMainShape.scale1P2") == default


def test_external_replacement_starts_with_fresh_memory(editor: Editor) -> None:
    """同じ親に外部で作り直した同名・同型の本体に、古い本体の退避値を混ぜない。"""
    editor.set_shape("arm", shape_type="Cube")
    _set("armBDMainShape.scale1P2", 0.25)
    editor.set_shape("arm", shape_type="Circle")
    cmds.delete("armBDMainShape")
    cmds.createNode("bdCtrlShp_Circle", parent="arm", name="armBDMainShape")
    editor.set_shape("arm", shape_type="Cube")
    attr = ctrl_shp.attribute_definition("Cube", "scale1P2")
    assert cmds.getAttr("armBDMainShape.scale1P2") == attr.default_value
