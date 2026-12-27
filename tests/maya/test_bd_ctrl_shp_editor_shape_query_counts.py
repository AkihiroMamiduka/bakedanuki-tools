# coding: utf-8
"""形状タイプと一覧を同時に表示する際のシーン照会回数を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import cast
from unittest.mock import patch

import pytest
from maya import cmds

from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
from bd_util.maya.ctrl_shp import _connections, inspection, operation
from bd_util.ui import qt


def _events() -> None:
    """選択通知と後続の表示更新を処理する。"""
    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def window() -> Iterator[CtrlShpEditorWindow]:
    """通常版と変形版に枠を付け、Cubeの入力だけを切断できなくする。"""
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    widget = CtrlShpEditorWindow()
    try:
        for name in ("box", "ring", "driver"):
            cmds.createNode("transform", name=name, skipSelect=True)
        editor = widget.editor
        editor.add_controllers("box", "ring")
        editor.set_shape("box", shape_type="Cube")
        editor.set_shape("ring", shape_type="Circle", deformable=True)
        editor.set_focus("box", "ring", enabled=True)
        cmds.connectAttr("driver.matrix", "ringBDMainShape.deformMatrix")
        cmds.connectAttr("driver.visibility", "boxBDMainShape.visibility")
        cmds.setAttr("boxBDMainShape.visibility", lock=True)
        cmds.select(clear=True)
        qt.QWidget.setVisible(widget, True)
        widget.dock_attached.emit()
        widget.refresh()
        _events()
        yield widget
    finally:
        widget.dock_closed.emit()
        widget.deleteLater()
        _events()
        scene(new=True, force=True)


@pytest.mark.parametrize("expanded", (True, False))
def test_shape_choices_share_queries_on_selection_and_search(
    window: CtrlShpEditorWindow, expanded: bool
) -> None:
    """32候補の判定を共有し、開閉、カテゴリの閲覧、検索では再照会しない。"""
    icons = window.shape_icons
    combo = window.shape_combo
    icons.set_expanded(expanded)
    _events()
    with (
        patch.object(
            inspection, "_inspect", wraps=getattr(inspection, "_inspect")
        ) as parents,
        patch.object(
            operation,
            "user_attributes",
            wraps=getattr(operation, "user_attributes"),
        ) as protection,
        patch.object(
            _connections,
            "_direct_connections",
            wraps=getattr(_connections, "_direct_connections"),
        ) as connections,
        patch.object(
            operation, "_check_links", wraps=getattr(operation, "_check_links")
        ) as checks,
    ):
        cmds.select("box", "ring", replace=True)
        _events()
        assert combo.placeholderText() == "Mixed"
        assert combo.count() == 33 and len(icons.buttons) == 32

        # カテゴリを往復してもロックした入力を残すCubeだけが有効
        icons.set_expanded(not expanded)
        _events()
        icons.category_action.trigger()
        icons.categories.button(1).click()
        _events()
        assert not icons.buttons["Circle"].isEnabled()
        icons.categories.button(2).click()
        _events()
        assert icons.buttons["Cube"].isEnabled()
        icons.list_action.trigger()
        combo.showPopup()
        combo.search_edit.setText("Cube")
        _events()
        assert combo.results_view.currentIndex().isValid()
        combo.hidePopup()
        _events()
        assert not combo.is_selectable(0)
        for i, (name, button) in enumerate(icons.buttons.items(), start=1):
            assert (
                combo.is_selectable(i)
                == button.isEnabled()
                == (name == "Cube")
            )

        # 親2件、本体と枠の計4件。配線の両端はNone・Cube・Circle・他30形状で照合
        assert parents.call_count == 2
        assert protection.call_count == connections.call_count == 4
        assert checks.call_count == 4
