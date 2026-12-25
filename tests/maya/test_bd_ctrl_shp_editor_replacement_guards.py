# coding: utf-8
"""登録した親の一括作成・置換で、保護対象と全体を中止する条件を区別する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import Editor, Group
from bd_util.maya import ctrl_shp


@pytest.fixture
def rig() -> Iterator[tuple[Editor, Group]]:
    """一括操作する登録と、操作対象に含めない別リグの同名ノードを用意する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.loadPlugin("bdUtilNodes", quiet=True)
        cmds.namespace(addNamespace="Rig")
        cmds.createNode("transform", name="Rig:arm")
        editor = Editor()
        group = editor.create_group("Arm")
        for name in ("arm", "hand", "wrist", "empty"):
            cmds.createNode("transform", name=name)
            editor.add_controllers(name, parent=group)
        yield editor, group
    finally:
        scene(new=True, force=True)


def test_circle_preview_matches_group_and_shared_query(
    rig: tuple[Editor, Group],
) -> None:
    """形状と版の変更を、登録グループと表示用の照会で同じ条件で判定する。"""
    editor, group = rig
    ctrl_shp.set_shape("arm", shape_type=ctrl_shp.names.CIRCLE)
    editor.set_shape("hand", shape_type="Cube")
    before = editor.capture_settings(group)
    cmds.flushUndo()

    query = editor.controller_query()
    parents = tuple(before)
    for name in (None, "Cube", "Circle"):
        preview = editor.preview_shape(group, shape_type=name)
        assert preview.can_apply and preview.would_change
        assert preview == query.preview_shape(*parents, shape_type=name)
    change = editor.preview_deformable(group, deformable=True)
    assert change.can_apply and change.would_change
    assert change == query.preview_deformable(*parents, deformable=True)
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_explicit_shape_build_creates_and_replaces_in_one_undo(
    rig: tuple[Editor, Group],
) -> None:
    """変形版の指定で新規作成と置換をまとめ、同型と追加属性付きは保つ。"""
    editor, group = rig
    editor.set_shape("arm", "hand", shape_type="Cube")
    editor.set_shape("wrist", shape_type="Cube", deformable=True)
    cmds.addAttr("handBDMainShape", longName="keepMe", attributeType="bool")
    retained = ("handBDMainShape", "wristBDMainShape")
    original = cmds.ls(*retained, uuid=True)
    cmds.select("Rig:arm", replace=True)
    cmds.flushUndo()

    # グループと個別指定の重複を除き、先に指定した親から判定する
    before = editor.capture_settings(group)
    preview = editor.preview_shape(
        "empty", group, shape_type="Cube", deformable=True
    )
    assert preview.would_change and not preview.errors
    assert [(c.controller_name, c.action) for c in preview.changes] == [
        ("empty", "create"),
        ("arm", "replace"),
        ("hand", "replace"),
        ("wrist", "unchanged"),
    ]
    assert [c.controller_name for c in preview.skipped] == ["hand"]
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 保護対象だけが通常版で残り、再指定しても余分な履歴を積まない
    editor.set_shape("empty", group, shape_type="Cube", deformable=True)
    assert [s.deformable for s in editor.shape_states(group)] == [
        True,
        False,
        True,
        True,
    ]
    assert cmds.ls(*retained, uuid=True) == original
    assert cmds.objExists("handBDMainShape.keepMe")
    assert cmds.ls(selection=True) == ["Rig:arm"]
    after = editor.capture_settings(group)
    editor.set_shape(group, shape_type="Cube", deformable=True)
    cmds.undo()
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    cmds.redo()
    assert editor.capture_settings(group) == after


@pytest.mark.parametrize("role", ("main", "focus"))
def test_toggle_replaces_only_unprotected_existing_role(
    rig: tuple[Editor, Group], role: ctrl_shp.ShapeRole
) -> None:
    """対象の役割だけで追加属性を判定し、存在しない役割は作成しない。"""
    editor, group = rig
    editor.set_shape("arm", "hand", "wrist", shape_type="Cube")
    for parent in ("arm", "hand"):
        cmds.createNode(
            "bdCtrlShp_FocusBoundingBox",
            name=f"{parent}Frame",
            parent=parent,
        )

    # armは残す側だけ、handは置換する側に追加属性を持つ
    main = role == "main"
    kept = "armFrame" if main else "armBDMainShape"
    protected = "handBDMainShape" if main else "handFrame"
    for shape in (kept, protected):
        cmds.addAttr(shape, longName="keepMe", attributeType="bool")
    original = cmds.ls(kept, protected, uuid=True)
    cmds.flushUndo()
    preview = editor.preview_deformable(group, role=role, deformable=True)
    assert [c.controller_name for c in preview.skipped] == ["hand"]
    assert [c.action for c in preview.changes] == [
        "replace",
        "replace",
        "replace" if main else "unchanged",
        "unchanged",
    ]
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    editor.set_deformable(group, role=role, deformable=True)
    arm, hand, wrist, empty = editor.shape_states(group)
    assert (arm.deformable, arm.focus_deformable) == (main, not main)
    assert (hand.deformable, hand.focus_deformable) == (False, False)
    assert (wrist.deformable, wrist.focus_deformable) == (main, None)
    assert (empty.deformable, empty.focus_deformable) == (None, None)
    assert cmds.ls(kept, protected, uuid=True) == original

    # 同型・未作成・保護対象しかなければ置換も履歴の追加もない
    cmds.flushUndo()
    assert not editor.preview_deformable(
        group, role=role, deformable=True
    ).would_change
    editor.set_deformable(group, role=role, deformable=True)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def test_toggle_rechecks_locks_and_rejects_unregistered_targets(
    rig: tuple[Editor, Group],
) -> None:
    """事前確認後のロック、未登録・別リグの混在では先頭の親も変更しない。"""
    editor, group = rig
    editor.set_shape("arm", "hand", shape_type="Cube", deformable=True)
    before = editor.capture_settings(group)
    assert editor.preview_deformable(group, deformable=False).would_change
    cmds.lockNode("handBDMainShape", lock=True)
    cmds.flushUndo()

    # 実行時は事前確認の結果を使い回さない
    with pytest.raises(ValueError, match="hand"):
        editor.set_deformable(group, deformable=False)
    preview = editor.preview_deformable(group, deformable=False)
    assert not preview.can_apply
    assert [c.controller_name for c in preview.errors] == ["hand"]
    for invalid in ("missing", "Rig:arm"):
        with pytest.raises(ValueError):
            editor.preview_deformable("arm", invalid, deformable=False)
        with pytest.raises(ValueError):
            editor.set_deformable("arm", invalid, deformable=False)
    assert editor.capture_settings(group) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
