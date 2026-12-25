# coding: utf-8
"""異なる本体から各フォーカスへ変形前の範囲をまとめて反映する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from math import isclose
from typing import cast

import pytest
from maya import cmds
from maya.api import OpenMaya as om

from bd_tools.bd_ctrl_shp_editor import Editor
from bd_util.maya import ctrl_shp

_set = cast(Callable[[str, float], None], cmds.setAttr)
_BODIES = {
    "ring": ctrl_shp.names.CIRCLE,
    "axes": ctrl_shp.names.COLOR_SPHERE,
    "arc": ctrl_shp.names.ARC_RADIAL,
}
_LINKS = (
    ("driver.scale", "Rig:axesBody.deformScale"),
    ("driver.matrix", "Rig:arcBody.deformMatrix"),
    ("driver.matrix", "Rig:arcFocus.deformMatrix"),
)


@pytest.fixture
def rig() -> Iterator[Editor]:
    """シーンに通常版・変形版の本体と調整済みのフォーカスを直接用意する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.loadPlugin("bdUtilNodes", quiet=True)
        cmds.namespace(addNamespace="Rig")
        cmds.createNode("transform", name="driver")
        _set("driver.scaleX", 3.0)
        _set("driver.translateY", 12.0)
        for i, (name, kind) in enumerate(_BODIES.items(), 1):
            parent = f"Rig:{name}"
            cmds.createNode("transform", name=parent)
            _set(parent + ".translateX", 100.0)
            focus = ctrl_shp.FOCUS_DEFINITION.node_type_for(
                deformable=name == "arc"
            )
            cmds.createNode(focus, name=parent + "Focus", parent=parent)
            _set(parent + "Focus.showShape", True)

            # 同じ静的調整の通常版を別の親に置き、Mayaの境界を比較基準にする
            definition = ctrl_shp.shape_definition(kind)
            cmds.createNode("transform", name=name)
            for owner in (name, parent):
                body = owner + "Body"
                kind_name = definition.node_type_for(
                    deformable=owner == parent and name != "ring"
                )
                cmds.createNode(kind_name, name=body, parent=owner)
                _set(body + ".geoOffsetX", 2.0 * i)
                _set(body + ".rootSize", i + 1.0)
                if name == "arc":
                    _set(body + ".arcAngle", 75.0)
        for source, destination in _LINKS:
            cmds.connectAttr(source, destination)
        editor = Editor()
        editor.set_namespace("Rig")
        editor.add_controllers(*_BODIES)
        yield editor
    finally:
        scene(new=True, force=True)


def _expected_offsets(
    name: str, mode: ctrl_shp.FocusFitMode
) -> dict[str, float]:
    """通常版のローカル境界を基に既定軸の正負6端を求める。"""
    selection = om.MSelectionList()
    selection.add(name + "Body")
    node = om.MFnDagNode(selection.getDagPath(0))
    bounds = cast(om.MBoundingBox, node.boundingBox)
    offsets: dict[str, float] = {}
    for axis in range(3):
        low, high = float(bounds.min[axis]), float(bounds.max[axis])
        if mode == "center":
            high = (high - low) / 2
            low = -high
        elif mode == "contain":
            high = max(abs(low), abs(high))
            low = -high
        offsets[f"offset{axis + 1}P"] = high
        offsets[f"offset{axis + 1}N"] = -low
    return offsets


@pytest.mark.parametrize("mode", ("shape", "center", "contain"))
def test_fit_mixed_focus_ranges(
    rig: Editor, mode: ctrl_shp.FocusFitMode
) -> None:
    """本体と枠の変形入力を保ち、混在グループの範囲を一度でUndo／Redoする。"""
    group = rig.group_items(*_BODIES)
    before = rig.get_values(group, role="focus")
    cmds.select("driver", replace=True)
    cmds.flushUndo()

    # 登録名とグループで重なる親を含め、各枠の6端だけを一度ずつ処理する
    result = rig.fit_focus("arc", group, mode=mode)
    assert not result.skipped
    assert len(result.changed) + len(result.unchanged) == 6 * len(_BODIES)
    after = rig.get_values(group, role="focus")
    for name in _BODIES:
        for key, expected in _expected_offsets(name, mode).items():
            assert isclose(after[name][key], expected, abs_tol=1e-6)
        for key in ("showShape", "axis1", "axis2"):
            assert after[name][key] == before[name][key]

    def check_connections() -> None:
        """本体と枠への接続および選択が操作前と同じことを確認する。"""
        assert all(cmds.isConnected(src, dst) for src, dst in _LINKS)
        assert cmds.ls(selection=True) == ["driver"]

    # 一括操作とその取り消し・再実行の各時点で配線と選択を照合する
    check_connections()
    cmds.undo()
    assert rig.get_values(group, role="focus") == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    check_connections()
    cmds.redo()
    assert rig.get_values(group, role="focus") == after
    check_connections()


def test_fit_circle_after_copy(rig: Editor) -> None:
    """Circleの配線をコピーした枠に変形を一度だけ適用し、本体と独立に編集する。"""
    rig.set_deformable("ring", deformable=True)
    rig.set_deformable("ring", role="focus", deformable=True)
    rig.deform_inputs().connect(
        "ring", destination="deformMatrix", source="driver.matrix"
    )
    rig.copy_deformation_to_focus("ring")
    assert not rig.fit_focus("ring").skipped
    expected = _expected_offsets("ring", "shape")

    # ドライバーのX方向3倍、Y方向12移動を含む実際の枠を照合する
    selection = om.MSelectionList()
    selection.add("Rig:ringFocus")
    box = om.MFnDagNode(selection.getDagPath(0))
    bounds = cast(om.MBoundingBox, box.boundingBox)
    assert isclose(bounds.max.x, expected["offset1P"] * 3, abs_tol=1e-6)
    assert isclose(bounds.min.y, 12 - expected["offset2N"], abs_tol=1e-6)

    # 枠だけを切断しても本体の配線と取得した静的範囲を保つ
    rig.deform_inputs(role="focus").disconnect(
        "ring", destination="deformMatrix"
    )
    assert cmds.isConnected("driver.matrix", "Rig:ringBody.deformMatrix")
    assert not cmds.isConnected("driver.matrix", "Rig:ringFocus.deformMatrix")
    restored = cast(om.MBoundingBox, box.boundingBox)
    assert isclose(restored.max.x, expected["offset1P"], abs_tol=1e-6)
    assert isclose(restored.min.y, -expected["offset2N"], abs_tol=1e-6)
