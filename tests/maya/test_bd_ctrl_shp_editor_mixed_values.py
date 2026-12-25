# coding: utf-8
"""CubeとCircleを同じグループから照会・編集するときの対象と履歴を確認する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import Editor, Group
from bd_util.maya import ctrl_shp


@pytest.fixture
def pair() -> Iterator[tuple[Editor, Group]]:
    """通常版Cubeと変形版Circleの親を同じリグに登録する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.namespace(addNamespace="Rig")
        cmds.createNode("joint", name="Rig:arm")
        cmds.createNode("transform", name="Rig:hand")
        editor = Editor()
        editor.set_namespace("Rig")
        group = editor.create_group("Arm")
        editor.add_controllers("arm", "hand", parent=group)
        editor.set_shape("arm", shape_type=ctrl_shp.names.CUBE)
        editor.set_shape(
            "hand", shape_type=ctrl_shp.names.CIRCLE, deformable=True
        )
        yield editor, group
    finally:
        scene(new=True, force=True)


@pytest.mark.parametrize("swap_versions", (False, True))
def test_read_static_values_in_requested_order(
    pair: tuple[Editor, Group], swap_versions: bool
) -> None:
    """版にかかわらず各形状の静的な末端だけを返し、指定順と空の結果を保つ。"""
    editor, group = pair
    if swap_versions:
        editor.set_deformable("arm", deformable=True)
        editor.set_deformable("hand", deformable=False)
    cmds.select("Rig:hand", replace=True)
    cmds.flushUndo()

    values = editor.get_values(group)
    assert len(values["arm"]) == 77
    assert len(values["hand"]) == 67
    for key, settings in editor.capture_settings(group).items():
        assert settings.main is not None
        assert values[key] == dict(settings.main.values)

    # どの指定も存在しない親で、全項目の取得に切り替わらない
    names = ("offset2", "scale1P3", "scale1P2", "offset2", "rootSize")
    result = editor.get_values("hand", group, "arm", names=iter(names))
    assert tuple(result) == ("hand", "arm")
    assert tuple(result["hand"]) == ("offset2", "scale1P3", "rootSize")
    assert tuple(result["arm"]) == ("scale1P3", "scale1P2", "rootSize")
    assert editor.get_values("hand", names="scale1P2") == {"hand": {}}
    assert editor.get_values("arm", names="offset2") == {"arm": {}}
    for name in ("unknownAttr", "deformType"):
        with pytest.raises(ValueError):
            editor.get_values(group, names=("size", name))
    assert cmds.ls(selection=True) == ["Rig:hand"]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_editability_and_arithmetic_follow_each_shape(
    pair: tuple[Editor, Group],
) -> None:
    """Cubeの複合親のロックは同名の独立属性を持つCircleの編集を妨げない。"""
    editor, group = pair
    names = ("scale1P3", "offset2P", "offset2")
    editor.set_values(group, values={"scale1P3": 0.5, "offset2": 2})
    cmds.setAttr("Rig:armBDMainShape.scale1P", lock=True)
    before = editor.get_values(group, names=names)
    cmds.flushUndo()

    # グループと短名の重複を除き、指定順で親ごとに編集可否を調べる
    targets = editor.attribute_editability(
        "hand", group, names=(*names, "offset2")
    )
    assert [(t.controller_name, t.name, t.editable) for t in targets] == [
        ("Rig:hand", "scale1P3", True),
        ("Rig:hand", "offset2P", False),
        ("Rig:hand", "offset2", True),
        ("Rig:arm", "scale1P3", False),
        ("Rig:arm", "offset2P", True),
        ("Rig:arm", "offset2", False),
    ]
    assert all(t.reason for t in targets if not t.editable)
    result = editor.multiply_values(
        "hand", group, values={"scale1P3": 0.5, "offset2P": 3, "offset2": 2}
    )
    assert result.changed == tuple(t for t in targets if t.editable)
    assert result.skipped == tuple(t for t in targets if not t.editable)
    after = editor.get_values(group, names=names)
    assert after == {
        "arm": {"scale1P3": 0.5, "offset2P": 1.5},
        "hand": {"scale1P3": 0.25, "offset2": 4.0},
    }
    cmds.undo()
    assert editor.get_values(group, names=names) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert editor.get_values(group, names=names) == after


def test_group_reset_uses_each_shapes_attributes_and_order(
    pair: tuple[Editor, Group],
) -> None:
    """グループの初期化は形状ごとの構成に従い、個別に指定した属性は重複させない。"""
    editor, group = pair
    expected: dict[str, dict[str, ctrl_shp.AttributeValue]] = {}
    for key, shape in (("arm", "Cube"), ("hand", "Circle")):
        expected[key] = {
            a.name: a.default_value
            for g in ctrl_shp.attribute_groups(shape)
            if g.name == "Offset"
            for a in g.attributes
        }
        editor.set_values(key, values=dict.fromkeys(expected[key], 4.0))
    before = editor.get_values(group)
    cmds.flushUndo()

    result = editor.reset_values(
        group, "hand", names="offset1P", groups=iter(("Offset", "Offset"))
    )
    assert not result.skipped and not result.unchanged
    assert [(t.controller_name, t.name) for t in result.changed] == [
        (f"Rig:{key}", name) for key in expected for name in expected[key]
    ]
    names = (*expected["arm"], "offset2")
    assert editor.get_values(group, names=names) == expected
    cmds.undo()
    assert editor.get_values(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_edit_and_reset_do_not_overwrite_dormant_values(
    pair: tuple[Editor, Group],
) -> None:
    """一括操作の対象に含まれない形状固有値を、再び形状を戻したときに復元する。"""
    editor, group = pair
    editor.set_values(group, values={"scale1P2": 0.25, "offset2": 3.0})
    editor.set_shape("arm", shape_type="Circle")
    editor.set_shape("hand", shape_type="Cube")
    editor.set_values(group, values={"offset2": 5.0, "scale1P2": 0.75})
    cmds.flushUndo()

    # 未定義名が混ざれば全体を中止し、他形状の既知の名前ならその親だけ除外する
    with pytest.raises(ValueError):
        editor.set_values(group, values={"size": 7, "unknownAttr": 1})
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    reset = editor.reset_values(group, names="scale1P2")
    assert [t.controller_name for t in reset.skipped] == ["Rig:arm"]
    assert editor.can_negate_values(group, names="offset2")
    editor.negate_values(group, names="offset2")
    assert editor.get_values(group, names="offset2") == {
        "arm": {"offset2": -5.0},
        "hand": {},
    }

    # 現在の共通値と退避していた各親の固有値を同時に確認する
    editor.add_values(group, values={"size": 2.0})
    editor.set_shape("arm", shape_type="Cube")
    editor.set_shape("hand", shape_type="Circle")
    assert editor.get_values(group, names=("scale1P2", "offset2", "size")) == {
        "arm": {"scale1P2": 0.25, "size": 3.0},
        "hand": {"offset2": 3.0, "size": 3.0},
    }
