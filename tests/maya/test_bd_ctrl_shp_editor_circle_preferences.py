# coding: utf-8
"""形状をまたいだ個人設定と、Circleを代表にした描画・カラー編集を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.ui import EnumComboBox, FloatValueStepSpinBox, qt


def _events() -> None:
    """シーン変更後の表示更新とウィンドウの遅延削除を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture(autouse=True)
def controller_scene() -> Iterator[None]:
    """個人設定を分離したテストごとに通常版Cubeと変形版Circleを用意する。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.createNode("transform", name="arm", skipSelect=True)
        cmds.createNode("joint", name="hand", skipSelect=True)
        ctrl_shp.set_shape("arm", shape_type="Cube")
        ctrl_shp.set_shape("hand", shape_type="Circle", deformable=True)
        yield
    finally:
        scene(new=True, force=True)


@contextmanager
def _window(*names: str) -> Generator[CtrlShpEditorWindow, None, None]:
    """同じシーンで画面を開き直し、終了時に個人設定を保存して監視を外す。"""
    window = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(window, True)
        window.dock_attached.emit()
        window.editor.add_controllers(*names)
        cmds.select(*names, replace=True)
        window.refresh()
        _events()
        yield window
    finally:
        window.dock_closed.emit()
        window.deleteLater()
        _events()


def _field(window: CtrlShpEditorWindow, name: str) -> FloatValueStepSpinBox:
    """形状タブに表示中のStep付き数値欄を返す。"""
    row = window.shape_attributes.rows[name]
    assert row.isVisible() and isinstance(row.editor, FloatValueStepSpinBox)
    return row.editor


def test_steps_and_expansion_survive_shape_changes_and_reopening() -> None:
    """同じ末端名のStepと開閉を共有し、表示していない固有のStepも復元する。"""
    with _window("arm") as window:
        panel = window.shape_attributes
        panel.groups["Axis"].set_expanded(False)
        _field(window, "scale1P3").setSingleStep(0.25)
        _field(window, "offset2P").setSingleStep(0.125)

        # Cubeの複合属性の子がCircleの独立属性に変わってもStepを共有する
        window.editor.set_shape("arm", shape_type="Circle")
        _events()
        assert not panel.groups["Axis"].is_expanded()
        assert _field(window, "scale1P3").singleStep() == 0.25
        _field(window, "scale1P3").setSingleStep(0.375)
        _field(window, "offset2").setSingleStep(0.0625)
        window.editor.set_shape("arm", shape_type="Cube")
        _events()
        assert _field(window, "scale1P3").singleStep() == 0.375
        assert _field(window, "offset2P").singleStep() == 0.125

    # Cubeを表示したまま閉じ、別の親のCircleで設定を読み直す
    with _window("hand") as reopened:
        assert not reopened.shape_attributes.groups["Axis"].is_expanded()
        assert _field(reopened, "scale1P3").singleStep() == 0.375
        assert _field(reopened, "offset2").singleStep() == 0.0625
        reopened.editor.set_shape("hand", shape_type="Cube")
        _events()
        assert _field(reopened, "offset2P").singleStep() == 0.125


def test_circle_representative_edits_draw_and_color_for_both_shapes() -> None:
    """変形版Circleの表示条件に従い、両形状の描画と上書き色を一括変更する。"""
    with _window("arm", "hand") as window:
        window.tabs.setCurrentIndex(1)
        _events()
        draw = window.draw_attributes
        assert draw.controller_names == ("arm", "hand")
        style = draw.rows["drawStyle"].editor
        assert isinstance(style, EnumComboBox)
        style.setCurrentIndex(style.findText("Fill"))
        _events()
        for name in ("drawWidth", "rateTmp", "invertTmp"):
            assert draw.rows[name].isHidden()
            assert draw.rows[name].binding.is_disposed

        # 非代表だけRGBモードでも、代表のパレットからインデックス色に揃える
        window.editor.set_values("arm", values={"overrideRGBColors": True})
        window.tabs.setCurrentIndex(2)
        _events()
        colors = window.color_attributes.colors
        assert colors is not None and colors.index_palette.isVisible()
        colors.index_palette.button(17).click()
        _events()
        expected = {
            "drawStyle": 1,
            "overrideEnabled": True,
            "overrideRGBColors": False,
            "overrideColor": 17,
        }
        assert window.editor.get_values("arm", "hand", names=expected) == {
            "arm": expected,
            "hand": expected,
        }
