# coding: utf-8
"""Editorの登録を使った変形入力の編集と一時保持をUIなしで確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_ctrl_shp_editor import Editor, EditorDeformInputs
from bd_util.maya import ctrl_shp


@pytest.fixture
def editor() -> Iterator[Editor]:
    """2つのリグに親を用意し、ルートの片方だけに変形版のフォーカスを追加する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.loadPlugin("bdUtilNodes", quiet=True)
        cmds.namespace(addNamespace="Rig")
        for name in ("arm", "hand", "Rig:arm"):
            cmds.createNode("transform", name=name)
            cmds.createNode(
                "bdCtrlShp_DeformableCube", name=name + "Body", parent=name
            )
        cmds.createNode(
            "bdCtrlShp_DeformableFocusBoundingBox", name="frame", parent="arm"
        )
        cmds.createNode("transform", name="driver")
        result = Editor()
        result.add_controllers("arm", "hand")
        cmds.flushUndo()
        yield result
    finally:
        scene(new=True, force=True)


def test_deform_group_uses_current_registration_and_one_undo(
    editor: Editor,
) -> None:
    """グループと登録名の重複を除き、選択中の別ノードを変更しない。"""
    inputs = editor.deform_inputs()
    assert type(inputs) is EditorDeformInputs
    group = editor.group_items("hand", "arm")
    inputs.connect(
        "arm", group, destination="deformScale", source="driver.scale"
    )
    for body in ("armBody", "handBody"):
        assert cmds.isConnected("driver.scale", body + ".deformScale")
    assert cmds.ls(selection=True) == ["driver"]
    cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    for body in ("armBody", "handBody"):
        assert not cmds.isConnected("driver.scale", body + ".deformScale")
    cmds.redo()

    # 取得済みの操作入口でも、毎回対象の存在と現在の登録名を確認する
    cmds.delete("hand")
    cmds.rename("arm", "upperArm", ignoreShape=True)
    assert inputs.mode("hand", group="deformScale") is None
    assert inputs.candidate("hand", destination="deformScale") is None
    inputs.set_type(group, deform_type=1)
    assert cmds.getAttr("armBody.deformType") == 1
    assert inputs.mode("upperArm", group="deformScale") == "compound"


def test_deform_modes_and_candidates_are_separate_per_role(
    editor: Editor,
) -> None:
    """一方の切断候補と未使用の方式を他方の操作や別のEditorから分離する。"""
    main = editor.deform_inputs()
    focus = editor.deform_inputs(role="focus")
    for inputs in (main, focus):
        inputs.connect(
            "arm", "hand", destination="deformScale", source="driver.scale"
        )
    assert focus.mode("hand", group="deformScale") is None
    focus.set_mode("arm", group="deformScale", mode="components")
    focus.disconnect("arm", destination="deformScaleY")
    candidate = editor.deform_inputs(role="focus").candidate(
        "arm", destination="deformScaleY"
    )
    assert candidate is not None and candidate.source_name == "driver"
    assert main.mode("arm", group="deformScale") == "compound"
    assert main.candidate("arm", destination="deformScaleY") is None
    other = Editor()
    other.add_controllers("arm")
    assert (
        other.deform_inputs(role="focus").candidate(
            "arm", destination="deformScaleY"
        )
        is None
    )

    # 手動切断した成分を、方式の往復だけでつなぎ直さない
    focus.set_mode("arm", group="deformScale", mode="compound")
    focus.set_mode("arm", group="deformScale", mode="components")
    assert not cmds.isConnected("driver.scaleY", "frame.deformScaleY")
    assert cmds.isConnected("driver.scaleX", "frame.deformScaleX")
    editor.deform_inputs(role="focus").reconnect(
        "arm", destination="deformScaleY"
    )
    assert cmds.isConnected("driver.scaleY", "frame.deformScaleY")
    assert cmds.isConnected("driver.scale", "armBody.deformScale")
    focus.reset("arm", destination="deformScale")
    assert focus.mode("arm", group="deformScale") == "compound"
    assert not cmds.isConnected("driver.scaleY", "frame.deformScaleY")
    assert cmds.isConnected("driver.scale", "armBody.deformScale")


def test_deform_restore_resolves_local_keys_in_current_rig(
    editor: Editor,
) -> None:
    """短名の設定を別のリグの対象にだけ変換し、DAGの親が変わっても復元する。"""
    inputs = editor.deform_inputs()
    selection = om.MSelectionList()
    selection.add("driver.worldMatrix[0]")
    inputs.connect(
        "arm", destination="deformMatrix", source=selection.getPlug(0)
    )
    inputs.connect("arm", destination="deformRotateOrder", source="driver")
    inputs.set_type("arm", deform_type=3)
    (saved,) = ctrl_shp.capture_settings("arm")
    assert saved.main is not None and saved.main.deformation is not None
    inputs.reset("arm")
    assert not cmds.isConnected(
        "driver.rotateOrder", "armBody.deformRotateOrder"
    )

    editor.set_namespace("Rig")
    editor.add_controllers("arm")
    cmds.parent("Rig:arm", "hand")
    cmds.flushUndo()
    inputs.restore("Rig:arm", settings={"arm": saved.main.deformation})
    assert cmds.getAttr("Rig:armBody.deformType") == 3
    for source, dest in (
        ("driver.worldMatrix[0]", "deformMatrix"),
        ("driver.rotateOrder", "deformRotateOrder"),
    ):
        assert cmds.isConnected(source, "Rig:armBody." + dest)
        assert not cmds.isConnected(source, "armBody." + dest)
    cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr("Rig:armBody.deformType") == 0


def test_deform_rejects_unregistered_and_foreign_items(editor: Editor) -> None:
    """対象の指定に誤りがあれば有効な登録への変更も実行しない。"""
    inputs = editor.deform_inputs()
    with pytest.raises(ValueError):
        inputs.set_type("arm", "driver", deform_type=2)
    with pytest.raises(ValueError):
        inputs.connect(
            "arm", "Rig:arm", destination="deformScale", source="driver.scale"
        )
    group = editor.group_items("hand")
    editor.set_namespace("Rig")
    editor.add_controllers("arm")
    with pytest.raises(ValueError):
        inputs.set_type("arm", group, deform_type=1)
    inputs.set_type(deform_type=3)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert cmds.getAttr("armBody.deformType") == 0
    assert cmds.getAttr("Rig:armBody.deformType") == 0
