# coding: utf-8
"""全形状を復元したシーンを、Editorの一時保持がない状態で読み直す。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import Editor
from bd_util.maya import ctrl_shp

_scene = cast(Callable[..., str], cmds.file)
_pairs = {
    shape: ("plain_" + shape, "flex_" + shape)
    for shape in ctrl_shp.editable_shape_names()
}
_parents = tuple(name for pair in _pairs.values() for name in pair)


def _apply_shapes(editor: Editor) -> None:
    """親ごとの版を維持し、各形状を通常版と変形版のペアに戻す。"""
    for shape, pair in _pairs.items():
        editor.set_shape(*pair, shape_type=shape)


@pytest.fixture
def editor() -> Iterator[Editor]:
    """円弧固有の設定を退避し、両版の色と本体・枠の接続先を区別する。"""
    _scene(new=True, force=True)
    try:
        for parent in (*_parents, "driver"):
            cmds.createNode("transform", name=parent, skipSelect=True)
        plain, flex = _parents[::2], _parents[1::2]
        editor = Editor()
        editor.add_controllers(*_parents)
        editor.set_shape(*_parents, shape_type="ArcRadial")
        editor.set_values(
            *_parents,
            values={
                "part": True,
                "partType": 2,
                "arcAngle": 45.0,
                "overrideEnabled": True,
            },
        )
        editor.set_values(*plain, values={"overrideColor": 14})
        editor.set_values(
            *flex, values={"overrideRGBColors": True, "overrideColorG": 0.25}
        )
        editor.set_shape(*_parents, shape_type="Line")

        # 軸カラーでも使えるScaleを本体に、Matrixをフォーカスに接続する
        editor.set_focus(*_parents, enabled=True)
        editor.set_values(*_parents, role="focus", values={"offset1P": 2.5})
        editor.set_deformable(*flex, deformable=True)
        editor.set_deformable(*flex, role="focus", deformable=True)
        editor.deform_inputs().set_type(*flex, deform_type=1)
        editor.deform_inputs().connect(
            *flex, destination="deformScale", source="driver.scale"
        )
        editor.deform_inputs(role="focus").connect(
            *flex, destination="deformMatrix", source="driver.matrix"
        )
        _apply_shapes(editor)
        yield editor
    finally:
        _scene(new=True, force=True)


def _check_scene() -> None:
    """編集中のEditorを参照せず、親ごとに型、子順、配線と転送値を照合する。"""
    assert len(_pairs) == 32
    focus = ctrl_shp.FOCUS_DEFINITION
    for shape, pair in _pairs.items():
        definition = ctrl_shp.shape_definition(shape)
        for parent, flex in zip(pair, (False, True), strict=True):
            body, box = parent + "BDMainShape", parent + "BDFocusBBShape"
            assert cmds.listRelatives(parent, shapes=True) == [box, body]
            assert cmds.nodeType(body) == definition.node_type_for(
                deformable=flex
            )
            assert cmds.nodeType(box) == focus.node_type_for(deformable=flex)
            assert cmds.getAttr(box + ".offset1P") == 2.5
            assert cmds.getAttr(body + ".overrideEnabled")
            if "Arc" in shape:
                assert cmds.getAttr(body + ".partType") == 2
                assert cmds.getAttr(body + ".arcAngle") == 45.0
            if flex:
                assert cmds.getAttr(body + ".overrideRGBColors")
                assert cmds.getAttr(body + ".overrideColorG") == 0.25
                assert cmds.isConnected("driver.scale", body + ".deformScale")
                assert cmds.isConnected("driver.matrix", box + ".deformMatrix")
                if definition.has_deform_type:
                    assert cmds.getAttr(body + ".deformType") == 1
            else:
                assert cmds.getAttr(body + ".overrideColor") == 14


@pytest.mark.parametrize(
    "suffix,kind", [("ma", "mayaAscii"), ("mb", "mayaBinary")]
)
def test_all_shapes_after_recreation_and_reopen(
    editor: Editor, tmp_path: Path, suffix: str, kind: str
) -> None:
    """全64型を一括削除し、履歴と再作成、保存・再読込の各結果を確認する。"""
    _check_scene()
    expected = editor.capture_settings(*_parents)
    cmds.flushUndo()
    editor.set_shape(*_parents, shape_type=None)
    cmds.undo()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
    assert editor.capture_settings(*_parents) == expected
    cmds.redo()
    assert all(not cmds.listRelatives(p, shapes=True) for p in _parents)
    _apply_shapes(editor)
    assert editor.capture_settings(*_parents) == expected

    # 履歴や一時保持を使わず、保存したシーンだけで復元できることを確かめる
    path = str(tmp_path / f"restored.{suffix}")
    _scene(rename=path)
    _scene(save=True, type=kind, force=True)
    _scene(new=True, force=True)
    _scene(path, open=True, force=True)
    _check_scene()

    # 再読込で接続元の実体が変わるため、静的設定は配線と分けて全項目を比較する
    reopened = ctrl_shp.capture_settings(*_parents)
    for parent, current in zip(_parents, reopened, strict=True):
        original = expected[parent]
        assert original.main is not None and current.main is not None
        assert original.focus is not None and current.focus is not None
        assert current.main.values == original.main.values, parent
        assert current.focus.values == original.focus.values, parent
