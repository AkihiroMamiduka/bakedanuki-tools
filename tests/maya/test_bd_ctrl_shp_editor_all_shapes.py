# coding: utf-8
"""全形状での属性欄の差し替えと、固有の設定を含む往復を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya import ctrl_shp
from bd_util.ui import (
    EnumComboBox,
    FloatSliderSpinBox,
    FloatValueStepSpinBox,
    qt,
)

_scene = cast(Callable[..., str], cmds.file)


def _events() -> None:
    """選択通知と再配置、遅延した行の破棄を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """通常版と変形版を同時に選び、後者を代表として表示する。"""
    _scene(new=True, force=True)
    widget = CtrlShpEditorWindow()
    try:
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        for name in ("arm", "hand"):
            cmds.createNode("transform", name=name, skipSelect=True)
        widget.editor.add_controllers("arm", "hand")
        widget.editor.set_shape("arm", shape_type="Cube")
        widget.editor.set_shape("hand", shape_type="Cube", deformable=True)
        cmds.select("arm", "hand", replace=True)
        widget.refresh()
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        _scene(new=True, force=True)


def _choose(window: CtrlShpEditorWindow, shape: str) -> None:
    """形状タイプを確定し、両版を混在させたまま表示を同期する。"""
    combo = window.shape_combo
    index = combo.findText(shape)
    assert index >= 0 and combo.isEnabled()
    combo.setCurrentIndex(index)
    combo.activated.emit(index)
    _events()
    assert combo.currentText() == shape
    assert window.selected_controllers() == ("arm", "hand")
    if shape != "None":
        assert cmds.nodeType("armBDMainShape") == f"bdCtrlShp_{shape}"
        assert (
            cmds.nodeType("handBDMainShape") == f"bdCtrlShp_Deformable{shape}"
        )


def test_all_shape_layouts_and_bindings(window: CtrlShpEditorWindow) -> None:
    """全64型を順に作り、表示中の区画、行の順序、不要になった監視を調べる。"""
    panel = window.shape_attributes
    shapes = ctrl_shp.editable_shape_names()
    assert len(shapes) == len(set(shapes)) == 32
    assert set(shapes) == set(ctrl_shp.shape_names())
    for shape in shapes:
        old = dict(panel.rows)
        _choose(window, shape)
        groups = tuple(
            group
            for group in ctrl_shp.attribute_groups(shape)
            if group.category == "shape"
        )
        attrs = {a.name for g in groups for a in g.attributes}
        # 既定では隠れている詳細行も表示して配置順を照合する
        values = {"fin": True, "part": True, "partType": 1, "wide": True}
        window.editor.set_values(
            "arm",
            "hand",
            values={k: v for k, v in values.items() if k in attrs},
        )
        _events()
        assert tuple(panel.groups) == tuple(g.name for g in groups)
        assert ("Corner" in panel.groups) == (shape == "ColorCornerCube")
        assert tuple(panel.rows) == tuple(
            a.name for g in groups for a in g.attributes
        ), shape
        for group in groups:
            box = panel.groups[group.name]
            assert box.isVisible() and box.is_expanded()
            layout = box.content_widget.layout()
            assert isinstance(layout, qt.QVBoxLayout)
            for index, attr in enumerate(group.attributes):
                row = panel.rows[attr.name]
                assert row.isVisible() and not row.binding.is_disposed
                assert layout.indexOf(row) == index
        for name in old.keys() - attrs:
            assert old[name].isHidden() and old[name].binding.is_disposed
        if "partType" in attrs:
            field = panel.rows["partType"].editor
            assert isinstance(field, EnumComboBox)
            assert (field.findText("AtApex") >= 0) == ("Arc" in shape)
        # 同じ属性行を再利用しても更新先は毎回新しい本体になる
        size = panel.rows["rootSize"].editor
        assert isinstance(size, FloatValueStepSpinBox)
        size.spin_box.setValue(float(shapes.index(shape) + 2))
        for name in ("arm", "hand"):
            assert (
                cmds.getAttr(name + "BDMainShape.rootSize")
                == size.spin_box.value()
            )


def test_corner_width_layout_and_memory(window: CtrlShpEditorWindow) -> None:
    """両版の幅と、Corner固有の開閉状態・Stepを別の形状を経て復元する。"""
    panel = window.shape_attributes
    _choose(window, "ColorCornerCube")
    corner = panel.groups["Corner"]
    assert tuple(panel.groups)[:5] == (
        "Axis",
        "Offset",
        "Scale",
        "Corner",
        "Fin",
    )
    assert panel.groups["Scale"].y() < corner.y() < panel.groups["Fin"].y()
    row = panel.rows["cornerWidth"]
    layout = corner.content_widget.layout()
    assert isinstance(layout, qt.QVBoxLayout)
    assert layout.count() == 1 and layout.indexOf(row) == 0
    width = row.editor
    assert isinstance(width, FloatValueStepSpinBox)
    width.step_spin_box.setValue(0.025)
    width.spin_box.setValue(0.375)
    window.editor.set_values("arm", values={"cornerWidth": 0.125})
    _events()

    # 非表示の区画を一括展開の対象から外し、復帰するまで監視を再開しない
    corner.set_expanded(False)
    _choose(window, "ColorCube")
    assert "Corner" not in panel.groups and corner.isHidden()
    assert "cornerWidth" not in panel.rows and row.binding.is_disposed
    panel.groups["Axis"].expand_all()
    _choose(window, "ColorCornerCube")
    assert not corner.is_expanded() and corner.isVisible()
    assert row.binding.is_disposed
    corner.set_expanded(True)
    _events()
    assert panel.rows["cornerWidth"].editor is width
    assert width.spin_box.value() == 0.375
    assert width.step_spin_box.value() == 0.025
    assert cmds.getAttr("armBDMainShape.cornerWidth") == 0.125
    assert cmds.getAttr("handBDMainShape.cornerWidth") == 0.375


def test_corner_width_group_reset(window: CtrlShpEditorWindow) -> None:
    """AxisとCornerを別々に初期化し、通常版・変形版とも同じ履歴で戻す。"""
    _choose(window, "ColorCornerCube")
    window.editor.set_values(
        "arm", "hand", values={"axisSwap": True, "cornerWidth": 0.375}
    )
    _events()
    groups = window.shape_attributes.groups

    def reset(group: str) -> None:
        """区画の見出しからグループ初期化を実行する。"""
        menu = groups[group].create_context_menu()
        next(a for a in menu.actions() if a.text() == "初期値に戻す").trigger()
        _events()

    def check(swap: bool, width: float) -> None:
        """各本体の実属性で初期化の範囲を照合する。"""
        for body in ("armBDMainShape", "handBDMainShape"):
            assert cmds.getAttr(body + ".axisSwap") == swap
            assert cmds.getAttr(body + ".cornerWidth") == width

    groups["Corner"].set_expanded(False)
    cmds.flushUndo()
    reset("Axis")
    check(False, 0.375)
    cmds.undo()
    _events()
    check(True, 0.375)
    reset("Corner")
    check(True, 0.2)
    cmds.undo()
    _events()
    check(True, 0.375)
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


@pytest.mark.parametrize("intermediate", ["Cube", "Gear", "None"])
def test_arc_memory_and_hidden_groups(
    window: CtrlShpEditorWindow, intermediate: str
) -> None:
    """円弧固有の値、Step、区画の開閉を、非該当の形状と削除を経ても復元する。"""
    panel = window.shape_attributes
    _choose(window, "ArcRadial")
    window.editor.set_values(
        "arm", "hand", values={"part": True, "partType": 2, "arcAngle": 123.0}
    )
    _events()
    arc = panel.groups["Arc"]
    angle = panel.rows["arcAngle"].editor
    assert isinstance(angle, FloatSliderSpinBox)
    offset = panel.rows["offset1P"].editor
    assert isinstance(offset, FloatValueStepSpinBox)
    offset.step_spin_box.setValue(0.25)
    arc.set_expanded(False)
    _choose(window, intermediate)
    if intermediate != "None":
        assert "Arc" not in panel.groups and arc.isHidden()
        panel.groups["Axis"].expand_all()
        assert not arc.is_expanded()
    _choose(window, "CrossArcAxial")
    assert panel.groups["Arc"] is arc and not arc.is_expanded()
    arc.set_expanded(True)
    assert panel.rows["arcAngle"].editor is angle
    assert offset.step_spin_box.value() == 0.25
    assert abs(angle.spin_box.value() - 123.0) < 1e-5
    kind = panel.rows["partType"].editor
    assert isinstance(kind, EnumComboBox) and kind.currentText() == "AtApex"

    # 補完された共通項目を手で変更した場合は、戻した先も最新の指定に従う
    _choose(window, "Cube")
    kind = panel.rows["partType"].editor
    assert isinstance(kind, EnumComboBox) and kind.currentText() == "AtEnd"
    kind.setCurrentIndex(kind.findText("AtEnds"))
    _choose(window, "ArcAxial")
    for name in ("arm", "hand"):
        assert cmds.getAttr(name + "BDMainShape.partType") == 1
