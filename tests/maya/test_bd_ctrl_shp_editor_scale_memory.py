# coding: utf-8
"""軸カラーで変更した Scale と、対応形状に戻すまで退避する入力を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_ctrl_shp_editor import Editor


@pytest.fixture
def editor() -> Iterator[Editor]:
    """Rotate を使用中の本体に Matrix と Scale も同時に接続する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        for name in ("arm", "hand", "driver", "other"):
            cmds.createNode("transform", name=name)
        result = Editor()
        result.add_controllers("arm", "hand")
        result.set_shape("arm", shape_type="Cube", deformable=True)
        inputs = result.deform_inputs()
        inputs.set_type("arm", deform_type=3)
        inputs.set_sources(
            "arm",
            sources={
                "deformMatrix": "driver.matrix",
                "deformScale": "driver.scale",
                "deformRotate": "driver.rotate",
                "deformRotateOrder": "driver",
            },
        )
        cmds.flushUndo()
        yield result
    finally:
        scene(new=True, force=True)


def _check_restored(driver: str = "driver") -> None:
    """選択中だった回転タイプと、Scale 以外の全配線を確認する。"""
    assert cmds.getAttr("armBDMainShape.deformType") == 3
    for name in ("Matrix", "Rotate", "RotateOrder"):
        assert cmds.isConnected(
            driver + "." + name[0].lower() + name[1:],
            "armBDMainShape.deform" + name,
        )


@pytest.mark.parametrize(
    "via",
    ("direct", "color", "none", "regular", "regular_none", "none_regular"),
)
def test_latest_scale_overrides_dormant_inputs(
    editor: Editor, via: str
) -> None:
    """軸カラーで変更・切断した成分を優先し、他の入力は警告なしで復元する。"""
    warnings: list[str] = []

    def record(message: str, kind: int, data: object) -> None:
        """退避できる変形入力の欠落が警告されていないか調べる。"""
        if kind == om.MCommandMessage.kWarning and ".deform" in message:
            warnings.append(message)

    callback = om.MCommandMessage.addCommandOutputCallback(record)
    try:
        editor.set_shape("arm", shape_type="ColorCube")
        inputs = editor.deform_inputs()
        (color,) = inputs.states("arm")
        assert color.scale_only and color.settings.deform_type == 1
        assert cmds.isConnected("driver.scale", "armBDMainShape.deformScale")
        inputs.set_mode("arm", group="deformScale", mode="components")
        inputs.connect("arm", destination="deformScaleX", source="other.sy")
        inputs.disconnect("arm", destination="deformScaleZ")

        # 続けて別の軸カラー、通常版、削除を経ても退避した配線を使う
        if via == "color":
            editor.set_shape("arm", shape_type="ColorCrossLine3Axis")
        if via in ("regular", "regular_none"):
            editor.set_deformable("arm", deformable=False)
        if "none" in via:
            editor.set_shape("arm", shape_type=None)
        if via == "none_regular":
            editor.set_shape("arm", shape_type="ColorSphere", deformable=False)
        cmds.flushUndo()
        editor.set_shape("arm", shape_type="Circle")
        if "regular" in via:
            assert not inputs.states("arm")
            editor.set_deformable("arm", deformable=True)
    finally:
        om.MMessage.removeCallback(callback)

    _check_restored()
    assert not warnings
    assert cmds.isConnected("other.sy", "armBDMainShape.deformScaleX")
    assert cmds.isConnected("driver.sy", "armBDMainShape.deformScaleY")
    assert not cmds.isConnected("driver.sz", "armBDMainShape.deformScaleZ")
    inputs.reconnect("arm", destination="deformScaleZ")
    assert cmds.isConnected("driver.sz", "armBDMainShape.deformScaleZ")


@pytest.mark.parametrize("via_none", (False, True))
def test_recreate_scale_only_then_restore_after_undo(
    editor: Editor, via_none: bool
) -> None:
    """退避中に軸カラーへ移り、全 Scale を切断してから置換を取り消して分岐する。"""
    if via_none:
        editor.set_shape("arm", shape_type=None)
        editor.set_shape("arm", shape_type="ColorCornerCube")
    else:
        editor.set_deformable("arm", deformable=False)
        editor.set_shape("arm", shape_type="ColorCornerCube", deformable=True)
    before = editor.capture_settings("arm")
    inputs = editor.deform_inputs()
    cmds.flushUndo()
    inputs.disconnect("arm", destination="deformScale")
    editor.set_shape("arm", shape_type="Circle")
    _check_restored()
    assert not cmds.isConnected("driver.scale", "armBDMainShape.deformScale")
    assert inputs.candidate("arm", destination="deformScale") is not None

    # Undo と Redo のどちらを経ても、分岐元の配線を優先する
    cmds.undo()
    cmds.redo()
    _check_restored()
    cmds.undo()
    cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.capture_settings("arm") == before
    editor.set_shape("arm", shape_type="Cube")
    _check_restored()
    assert cmds.isConnected("driver.scale", "armBDMainShape.deformScale")
    assert inputs.candidate("arm", destination="deformScale") is None


@pytest.mark.parametrize("deleted", (False, True))
def test_dormant_matrix_follows_source_shape_replacement(
    editor: Editor, deleted: bool
) -> None:
    """退避中の入力元のシェイプ置換と改名を追い、同名の別ノードと区別する。"""
    editor.set_shape("hand", shape_type="Circle")
    source = "handBDMainShape.worldMatrix[0]"
    inputs = editor.deform_inputs()
    inputs.connect("arm", destination="deformMatrix", source=source)
    editor.set_shape("arm", shape_type="ColorSphere")
    if deleted:
        editor.set_shape("arm", shape_type=None)
    editor.set_shape("hand", shape_type="Cube")
    cmds.rename("handBDMainShape", "newSource")
    cmds.createNode("transform", name="handBDMainShape")
    cmds.flushUndo()
    editor.set_shape("arm", shape_type="Circle")
    assert cmds.isConnected(
        "newSource.worldMatrix[0]", "armBDMainShape.deformMatrix"
    )
    assert cmds.getAttr("armBDMainShape.deformType") == 3
    assert inputs.candidate("arm", destination="deformMatrix") is None
