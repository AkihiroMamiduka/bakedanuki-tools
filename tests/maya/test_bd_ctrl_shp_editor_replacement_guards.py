# coding: utf-8
"""登録した親の一括作成・置換で、保護対象と全体を中止する条件を区別する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast
from unittest.mock import patch

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import Editor, Group
from bd_util.maya import ctrl_shp
from bd_util.maya.ctrl_shp import _connections, inspection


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


@pytest.mark.parametrize("recreate", (False, True))
def test_shape_queries_before_and_after_replacement(
    rig: tuple[Editor, Group], recreate: bool
) -> None:
    """置換前は事前確認、置換後は同名の新しい本体と枠の照会を共有する。"""
    editor, group = rig
    editor.set_shape(group, shape_type="Cube", deformable=True)
    editor.set_focus(group, enabled=True)
    editor.set_deformable(group, role="focus", deformable=True)
    for name in ("arm", "hand", "wrist", "empty"):
        for suffix in ("BDMainShape", "BDFocusBBShape"):
            cmds.connectAttr("Rig:arm.matrix", name + suffix + ".deformMatrix")
    if recreate:
        editor.set_shape(group, shape_type=None)

    # util自身の再検証を計測から分け、Editorが事前確認と退避で使った分を数える
    execute = cast(Callable[..., None], ctrl_shp.set_shape)
    with (
        patch.object(
            inspection, "_inspect", wraps=getattr(inspection, "_inspect")
        ) as parents,
        patch.object(
            _connections,
            "_direct_connections",
            wraps=getattr(_connections, "_direct_connections"),
        ) as links,
    ):

        def build(*args: object, **kwargs: object) -> None:
            """実行直前の保護確認を含むコマンドの前後で計器を分ける。"""
            assert parents.call_count == 4
            assert links.call_count == (0 if recreate else 4)
            execute(*args, **kwargs)
            parents.reset_mock()

        with patch.object(ctrl_shp, "set_shape", side_effect=build) as run:
            editor.set_shape(group, shape_type="Circle")
            run.assert_called_once()
        # 本体と枠をともに再作成しても、新しい実体の取得は各親で1回
        assert parents.call_count == 4
    for state in editor.shape_states(group):
        assert state.shape_type == "Circle"
        assert state.deformable and state.focus_deformable
        for shape in (state.main_shape, state.focus_bounding_box):
            assert shape is not None
            assert cmds.isConnected(
                "Rig:arm.matrix", shape.name + ".deformMatrix"
            )


def test_recreated_pair_tracks_sources_through_mixed_replacement(
    rig: tuple[Editor, Group],
) -> None:
    """同名で再作成した枠の接続と切断候補が、履歴ごとの本体を参照する。"""
    editor, group = rig
    editor.set_shape(
        "arm", "hand", "empty", shape_type="Cube", deformable=True
    )
    editor.set_shape("wrist", shape_type="Circle")
    cmds.addAttr("handBDMainShape", longName="keep", attributeType="bool")
    editor.set_focus("empty", enabled=True)
    editor.set_deformable("empty", role="focus", deformable=True)
    editor.set_values("empty", values={"scale1P2": 0.25})
    editor.set_values("empty", role="focus", values={"offset1P": 2.5})

    # 本体から枠へのX入力を残し、Y入力だけを再接続の候補にする
    body, frame = "emptyBDMainShape", "emptyBDFocusBBShape"
    source, target = body + ".geoScale", frame + ".deformScale"
    for axis in "XY":
        cmds.connectAttr(source + axis, target + axis)
    inputs = editor.deform_inputs(role="focus")
    inputs.disconnect("empty", destination="deformScaleY")

    def check_pair() -> None:
        """同じ名前の旧本体がUndo履歴にあっても現在の実体だけを使う。"""
        assert cmds.getAttr(frame + ".offset1P") == 2.5
        assert cmds.isConnected(source + "X", target + "X")
        assert not cmds.connectionInfo(target + "Y", isDestination=True)
        candidate = inputs.candidate("empty", destination="deformScaleY")
        main = editor.shape_states("empty")[0].main_shape
        assert candidate is not None and main is not None
        assert candidate.source_node.object() == main.m_obj

    # armは置換、handは保護、wristは同型維持、emptyは本体と枠を同時に復元する
    kept = cmds.ls("handBDMainShape", "wristBDMainShape", uuid=True)
    old = cmds.ls(body, frame, uuid=True)
    cmds.flushUndo()
    editor.set_shape("empty", shape_type=None)
    editor.set_shape(group, shape_type="Circle")
    restored = cmds.ls(body, frame, uuid=True)
    assert set(old).isdisjoint(restored)
    assert cmds.nodeType(body) == "bdCtrlShp_DeformableCircle"
    assert cmds.nodeType("armBDMainShape") == "bdCtrlShp_DeformableCircle"
    assert cmds.ls("handBDMainShape", "wristBDMainShape", uuid=True) == kept
    check_pair()

    # 2回の操作を往復してから手動で再接続し、Cube固有の値も取り戻す
    cmds.undo()
    assert not cmds.objExists(body) and not cmds.objExists(frame)
    cmds.undo()
    assert cmds.ls(body, frame, uuid=True) == old
    check_pair()
    cmds.redo()
    cmds.redo()
    assert cmds.ls(body, frame, uuid=True) == restored
    check_pair()
    inputs.reconnect("empty", destination="deformScaleY")
    assert cmds.isConnected(source + "Y", target + "Y")
    editor.set_shape("empty", shape_type="Cube")
    assert cmds.getAttr(body + ".scale1P2") == 0.25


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
