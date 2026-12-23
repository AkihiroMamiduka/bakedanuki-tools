# coding: utf-8
"""同時に開いた属性編集ツールの個人設定とラダー、監視の寿命を検証する。"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable, Generator
from contextlib import contextmanager
from math import isclose
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, cast

import pytest

if TYPE_CHECKING:
    from bd_tools.bd_channel_box.ui import ChannelBoxWindow
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.maya.ui import MayaDockableWindow
    from bd_util.ui import FloatValueStepSpinBox


def test_editor_and_channel_box_lifecycle(tmp_path: Path) -> None:
    """両packageのreloadと設定保存を別のmayapyと専用の設定先に隔離する。"""
    result = subprocess.run(
        [sys.executable, "-B", __file__],
        env={
            **os.environ,
            "MAYA_APP_DIR": str(tmp_path),
            "QT_QPA_PLATFORM": "offscreen",
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=90,
    )
    # Qtの通知内で発生した例外はプロセスの終了コードに反映されないことがある
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert "Traceback (most recent call last)" not in output, output


def _events() -> None:
    """予約済みの更新と旧Windowの遅延削除を処理する。"""
    from bd_util.ui import qt

    for _ in range(3):
        qt.QApplication.processEvents()
        qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


def _install_host(
    patch: pytest.MonkeyPatch, windows: dict[str, MayaDockableWindow]
) -> None:
    """standaloneでは作れないworkspaceControlの表示・削除だけを代替する。"""
    from bd_util.maya.ui import MayaDockableWindow
    from bd_util.maya.ui.dock import workspace_control
    from bd_util.ui import qt

    def show(window: MayaDockableWindow, **_options: object) -> None:
        """各controlに実Qt Windowを保持する。"""
        windows[window.objectName() + "WorkspaceControl"] = window
        qt.QWidget.setVisible(window, True)

    def delete(name: str) -> None:
        """controlが所有するWindowの遅延削除を再現する。"""
        window = windows.pop(name)
        window.hide()
        window.deleteLater()

    restore: Callable[[str], None] = lambda _n: None
    schedule: Callable[[str, qt.QWidget], None] = lambda _n, _w: None
    patch.setattr(MayaDockableWindow, "show", show)
    patch.setattr(workspace_control, "exists", windows.__contains__)
    patch.setattr(workspace_control, "restore", restore)
    patch.setattr(workspace_control, "delete", delete)
    patch.setattr(workspace_control, "schedule_ensure_on_screen", schedule)


def _callbacks() -> tuple[int, int]:
    """transformとCubeに残っているMaya callback数を返す。"""
    from maya.api import OpenMaya as om

    def count(name: str) -> int:
        """指定ノードに対する登録をMayaから直接取得する。"""
        nodes = om.MSelectionList()
        nodes.add(name)
        return len(
            cast(
                om.MCallbackIdArray,
                om.MMessage.nodeCallbacks(nodes.getDependNode(0)),
            )
        )

    return count("arm"), count("armBDMainShape")


def _offset_fields(
    editor: CtrlShpEditorWindow, box: ChannelBoxWindow
) -> tuple[FloatValueStepSpinBox, FloatValueStepSpinBox]:
    """同名の距離属性を表示し、現在の世代の入力欄を取得する。"""
    from maya import cmds

    from bd_util.ui import FloatValueStepSpinBox

    editor.editor.add_controllers("arm")
    cmds.select("arm", replace=True)
    editor.refresh()
    _events()
    shape = editor.shape_attributes.rows["offset1P"].editor
    channel = next(
        row.editor
        for row in box.widget.row_widgets
        if row.row.attribute.path == "offset1P"
    )
    assert isinstance(shape, FloatValueStepSpinBox)
    assert isinstance(channel, FloatValueStepSpinBox)
    return shape, channel


def _tab_round_trip(editor: CtrlShpEditorWindow) -> tuple[int, int]:
    """カラー・描画を経由し、形状に戻ったときのノード監視数を取得する。"""
    for index, panel in (
        (2, editor.color_attributes),
        (1, editor.draw_attributes),
        (0, editor.shape_attributes),
    ):
        editor.tabs.setCurrentIndex(index)
        _events()
        assert panel.controller_names == ("arm",)
        assert any(not row.binding.is_disposed for row in panel.rows.values())
    return _callbacks()


@contextmanager
def _active_ladder(
    field: FloatValueStepSpinBox, plug: str, *, multiply: bool = False
) -> Generator[None, None, None]:
    """再利用したラダーで仮反映中に終了し、実値の復元と小窓の破棄を確認する。"""
    from maya import cmds

    from bd_util.maya.ui import MayaAttributeRow
    from bd_util.ui import ValueLadder, qt

    row = field.parentWidget()
    assert isinstance(row, MayaAttributeRow)
    label = row.name_label
    origin = label.screen().availableGeometry().center()
    kind = qt.QEvent.Type
    buttons = qt.Qt.MouseButton
    none = buttons.NoButton
    button = buttons.MiddleButton if multiply else buttons.LeftButton
    start = 0 if multiply else 6

    def send(event_type: qt.QEvent.Type, dx: int, dy: int = 0) -> None:
        """画面端の補正を避け、中央を起点に属性名へ入力する。"""
        offset = qt.QPoint(dx, dy)
        event = qt.QtGui.QMouseEvent(
            event_type,
            qt.QPointF(label.rect().center() + offset),
            qt.QPointF(origin + offset),
            none if event_type == kind.MouseMove else button,
            none if event_type == kind.MouseButtonRelease else button,
            qt.Qt.KeyboardModifier.NoModifier,
        )
        qt.QApplication.sendEvent(label, event)
        _events()

    # 最初は値を変えずに解放し、次の操作で同じ小窓を使う
    before = field.spin_box.value()
    step = field.singleStep()
    cmds.flushUndo()
    send(kind.MouseButtonPress, 0)
    send(kind.MouseMove, start)
    popup = field.window().findChild(ValueLadder)
    assert isinstance(popup, ValueLadder)
    info = popup.info

    def check_info(dx: int, dy: int) -> None:
        """加算・乗算とも情報窓の上辺中央がカーソルの真下にあるか調べる。"""
        assert popup.isVisible() and info.isVisible()
        rect = info.geometry()
        assert abs(rect.center().x() - (origin.x() + dx)) <= 1
        assert rect.top() == origin.y() + dy + 14

    check_info(start, 0)
    send(kind.MouseButtonRelease, start)
    assert not popup.isVisible() and not info.isVisible()
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 横ロックのまま1段上までずらし、解除タイマーが有効な状態で終了処理へ進む
    send(kind.MouseButtonPress, 0)
    send(kind.MouseMove, start)
    dy = -popup.row_rect(0).height()
    dx = start + (150 if multiply else 10)
    send(kind.MouseMove, dx)
    check_info(dx, 0)
    send(kind.MouseMove, dx, dy)
    check_info(dx, dy)
    assert info.direction == "horizontal"
    expected = before * 2 if multiply else before + step
    assert before != expected and isclose(cmds.getAttr(plug), expected)
    assert field.singleStep() == step
    yield
    _events()
    assert not qt.isValid(popup) and not qt.isValid(info)
    assert cmds.getAttr(plug) == before
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)


def _reload_windows(
    editor: CtrlShpEditorWindow,
    box: ChannelBoxWindow,
    windows: dict[str, MayaDockableWindow],
    *,
    reload_util: bool,
) -> tuple[CtrlShpEditorWindow, ChannelBoxWindow]:
    """全タブの旧監視が解除され、両ツールが自動復元されることを確認する。"""
    import bd_tools
    from bd_util.ui import qt

    # 非表示中のタブも含め、各行が最後に使った接続を保管する
    bindings = [
        row.binding
        for panel in (
            editor.shape_attributes,
            editor.draw_attributes,
            editor.color_attributes,
        )
        for row in panel.rows.values()
    ]
    controller = box.widget.controller
    bd_tools.reload_package(reload_util=reload_util)
    assert editor.is_disposed and controller.is_disposed
    assert all(binding.is_disposed for binding in bindings)
    _events()
    assert not qt.isValid(editor) and not qt.isValid(box)

    # 明示的にshowする前に、新世代の両Windowが復元済みであることを調べる
    from bd_tools import bd_channel_box, bd_ctrl_shp_editor

    assert set(windows) == {
        bd_ctrl_shp_editor.WORKSPACE_CONTROL_NAME,
        bd_channel_box.WORKSPACE_CONTROL_NAME,
    }
    return bd_ctrl_shp_editor.show(), bd_channel_box.show()


def _check_lifecycle(patch: pytest.MonkeyPatch) -> None:
    """Stepとホイール設定の復元、reload前後の監視の付け替えを調べる。"""
    from maya import cmds

    import bd_util
    from bd_tools import bd_channel_box, bd_ctrl_shp_editor
    from bd_util.maya.ui.settings import get_ui_settings_root

    assert get_ui_settings_root().is_relative_to(
        Path(os.environ["MAYA_APP_DIR"])
    )
    windows: dict[str, MayaDockableWindow] = {}
    _install_host(patch, windows)
    reload_util = bd_util.reload_package

    def reload_with_host(clear_pycache: bool) -> ModuleType:
        """実utilのreload後、新世代のWindowにも同じ表示先を使う。"""
        package = reload_util(clear_pycache)
        _install_host(patch, windows)
        return package

    patch.setattr(bd_util, "reload_package", reload_with_host)

    # 親にも同じ属性を作り、両ツールが同一の属性パス・単位を使うようにする
    cmds.createNode("transform", name="arm")
    cmds.addAttr(
        "arm",
        longName="offset1P",
        attributeType="doubleLinear",
        defaultValue=1,
        keyable=True,
    )
    model = bd_ctrl_shp_editor.Editor()
    model.add_controllers("arm")
    model.set_shape("arm", shape_type="Cube")
    baseline = _callbacks()
    editor = bd_ctrl_shp_editor.show()
    box = bd_channel_box.show()
    shape, channel = _offset_fields(editor, box)
    editor.wheel_menu.override_actions[False].trigger()
    box.widget.wheel_menu.common_action.trigger()
    shape.setSingleStep(0.125)
    channel.setSingleStep(0.5)
    _events()
    assert shape.singleStep() == 0.125 and channel.singleStep() == 0.5
    (shape_entry,) = editor.shape_attributes.step_profile.entries
    (channel_entry,) = box.widget.step_profile.entries
    assert shape_entry.key == channel_entry.key
    assert shape_entry.unit_kind == channel_entry.unit_kind
    active = _tab_round_trip(editor)
    assert active[0] > baseline[0] and active[1] > baseline[1]

    # tools単独とutil込みの両方で、タブ往復やreloadによる監視の重複を検出する
    for include_util in (False, True):
        assert _tab_round_trip(editor) == active
        field = channel if include_util else shape
        plug = "arm.offset1P" if include_util else "armBDMainShape.offset1P"
        with _active_ladder(field, plug):
            editor, box = _reload_windows(
                editor, box, windows, reload_util=include_util
            )
        shape, channel = _offset_fields(editor, box)
        assert shape.singleStep() == 0.125 and channel.singleStep() == 0.5

        # 同じ属性でも個別OFFと共通ONが別々に復元され、再表示後も同期する
        assert editor.wheel_menu.common_action.isChecked()
        assert editor.wheel_menu.override_actions[False].isChecked()
        assert box.widget.wheel_menu.override_actions[None].isChecked()
        assert shape.spin_box.wheel_requires_focus()
        assert not channel.spin_box.wheel_requires_focus()
        editor.wheel_menu.common_action.trigger()
        assert channel.spin_box.wheel_requires_focus()
        box.widget.wheel_menu.common_action.trigger()
        assert not channel.spin_box.wheel_requires_focus()
        assert shape.spin_box.wheel_requires_focus()
        assert _tab_round_trip(editor) == active

    # 片方だけを終了しても残ったツールの外部変更監視は有効
    from bd_tools import bd_channel_box as new_box
    from bd_tools import bd_ctrl_shp_editor as new_editor

    with _active_ladder(channel, "arm.offset1P", multiply=True):
        new_box.close()
    set_value = cast(Callable[[str, float], None], cmds.setAttr)
    set_value("armBDMainShape.offset1P", 3.5)
    _events()
    assert shape.spin_box.value() == 3.5
    with _active_ladder(shape, "armBDMainShape.offset1P", multiply=True):
        new_editor.close()
    assert not windows
    assert _callbacks() == baseline


if __name__ == "__main__":
    import maya.standalone

    from bd_util.ui import qt

    application = qt.QApplication([])
    maya.standalone.initialize(name="python")
    with pytest.MonkeyPatch.context() as monkeypatch:
        _check_lifecycle(monkeypatch)
