# coding: utf-8
"""アイコン撮影ツールの起動、再表示と撮影対象の指定を検証する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, cast

import pytest
from maya import cmds

from bd_tools._dev.reopen_targets import CTRL_SHP_ICON_EDITOR_REOPEN
from bd_util.ui import qt

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_tools.bd_ctrl_shp_icon_editor import CtrlShpIconEditorWindow
    from bd_util.maya.ui import ToolMenuBar


class _Viewport(qt.QWidget):
    """standaloneでは作れない専用パネルだけを置き換える。"""

    def __init__(self, parent: qt.QWidget, *, camera: str) -> None:
        """調整用ビューに指定されたカメラを記録する。"""
        super().__init__(parent)
        # 終了時の cleanupModelPanelBar が空の階層を含むパスを受け取らない
        layout = parent.layout()
        assert layout is not None and layout.objectName()
        self.camera = camera
        self.is_disposed = False

    def dispose(self) -> None:
        """モデルパネルが同期的に解放されたことを記録する。"""
        self.is_disposed = True


def _flush() -> None:
    """古いウィンドウのQt破棄通知を処理する。"""
    qt.QApplication.sendPostedEvents(None, qt.QEvent.Type.DeferredDelete)


@pytest.fixture
def editor(monkeypatch: pytest.MonkeyPatch) -> Iterator[CtrlShpEditorWindow]:
    """通常の編集画面を作り、テスト終了時に両方のウィンドウを破棄する。"""
    # 先行テストでリロードした後も、メニューと同じモジュールのビューを差し替える
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_tools.bd_ctrl_shp_icon_editor import window as icon_window

    monkeypatch.setattr(icon_window, "ModelEditorWidget", _Viewport)
    main = CtrlShpEditorWindow()
    qt.QWidget.setVisible(main, True)
    main.dock_attached.emit()
    try:
        yield main
    finally:
        icons.dispose()
        main.dock_closed.emit()
        main.deleteLater()
        _flush()


def _enable(bar: ToolMenuBar) -> qt.QAction:
    """通常のメニューバーで開発用の起動項目を有効にする。"""
    assert [a.text() for a in bar.actions() if a.isVisible()] == ["設定"]
    modifier = qt.Qt.KeyboardModifier
    pos = qt.QPoint(3, 3)
    event = qt.QtGui.QContextMenuEvent(
        qt.QtGui.QContextMenuEvent.Reason.Mouse,
        pos,
        bar.mapToGlobal(pos),
        modifier.ControlModifier
        | modifier.AltModifier
        | modifier.ShiftModifier,
    )
    qt.QApplication.sendEvent(bar, event)
    popup = qt.QApplication.activePopupWidget()
    assert isinstance(popup, qt.QMenu)
    try:
        toggle = popup.actions()[-1]
        assert toggle.text() == "開発メニューを表示"
        toggle.trigger()
    finally:
        popup.hide()
    visible = [a for a in bar.actions() if a.isVisible()]
    assert [a.text() for a in visible] == ["設定", "開発"]
    menu = visible[-1].menu()
    assert isinstance(menu, qt.QMenu)
    (launch,) = menu.actions()
    assert launch.text() == "bdCtrlShpIconEditor"
    return launch


def test_menu_and_script_share_one_window(editor: CtrlShpEditorWindow) -> None:
    """通常の編集や表示設定だけではビューを作らず、起動時に1つだけ作る。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya import ui

    assert not any(
        isinstance(w, _Viewport) for w in qt.QApplication.allWidgets()
    )
    launch = _enable(editor.menu_bar)
    assert not any(
        isinstance(w, _Viewport) for w in qt.QApplication.allWidgets()
    )
    launch.trigger()
    assert CTRL_SHP_ICON_EDITOR_REOPEN in ui.snapshot_open_tools("bd_tools")
    opened = icons.show()
    assert opened.isWindow() and opened.isVisible()
    assert opened.windowTitle() == "bdCtrlShpIconEditor"
    assert opened.viewport.camera == "|persp"
    opened.showMinimized()
    launch.trigger()
    assert not opened.isMinimized()
    assert icons.show() is opened
    views = [
        w for w in qt.QApplication.allWidgets() if isinstance(w, _Viewport)
    ]
    assert views == [opened.viewport]
    assert (
        ui.snapshot_open_tools("bd_tools").count(CTRL_SHP_ICON_EDITOR_REOPEN)
        == 1
    )


def test_close_and_reopen_before_deferred_delete(
    editor: CtrlShpEditorWindow,
) -> None:
    """スクリプトで直接開き、閉じた直後に新しい画面を開いても登録を保つ。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya import ui

    first = icons.show()
    first.resize(540, 420)
    first.close()
    assert first.is_disposed
    assert CTRL_SHP_ICON_EDITOR_REOPEN not in ui.snapshot_open_tools(
        "bd_tools"
    )
    second = icons.show()
    assert first is not second and not second.is_disposed
    _flush()
    assert not qt.isValid(first) and qt.isValid(second)
    assert second.size() == qt.QSize(540, 420)
    assert CTRL_SHP_ICON_EDITOR_REOPEN in ui.snapshot_open_tools("bd_tools")
    icons.close()
    assert second.is_disposed
    icons.dispose()
    _flush()
    assert not qt.isValid(second)
    assert CTRL_SHP_ICON_EDITOR_REOPEN not in ui.snapshot_open_tools(
        "bd_tools"
    )
    assert not editor.is_disposed


def test_reopen_only_live_windows(editor: CtrlShpEditorWindow) -> None:
    """リロード時は新しい画面を再表示し、Qtから破棄されたものは開かない。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_util.maya import ui

    first = icons.show()
    registered = ui.snapshot_open_tools("bd_tools")
    assert CTRL_SHP_ICON_EDITOR_REOPEN in registered
    icons.dispose()
    assert first.is_disposed
    ui.reopen_tools((CTRL_SHP_ICON_EDITOR_REOPEN,))
    second = icons.show()
    assert second is not first and not second.is_disposed
    second.deleteLater()
    _flush()
    assert CTRL_SHP_ICON_EDITOR_REOPEN not in ui.snapshot_open_tools(
        "bd_tools"
    )
    assert not editor.is_disposed


@pytest.fixture
def source_window(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[CtrlShpIconEditorWindow]:
    """通常版、先頭にフォーカスのある変形版、対象外の親を用意する。"""
    from bd_tools import bd_ctrl_shp_icon_editor as icons
    from bd_tools.bd_ctrl_shp_icon_editor import window as icon_window

    monkeypatch.setattr(icon_window, "ModelEditorWidget", _Viewport)
    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    try:
        cmds.loadPlugin("bdUtilNodes", quiet=True)
        cmds.createNode("transform", name="rig")
        cmds.createNode("transform", name="branch", parent="rig")
        cmds.createNode("transform", name="hand", parent="branch")
        cmds.createNode("bdCtrlShp_Circle", name="ring", parent="hand")
        cmds.createNode("joint", name="arm", parent="rig")
        cmds.createNode("bdCtrlShp_FocusBoundingBox", name="box", parent="arm")
        cmds.createNode("bdCtrlShp_DeformableCube", name="body", parent="arm")
        cmds.createNode("transform", name="driver")
        cmds.connectAttr("driver.matrix", "body.deformMatrix")
        yield icons.show()
    finally:
        icons.dispose()
        _flush()
        scene(new=True, force=True)


def _enter(window: CtrlShpIconEditorWindow, text: str) -> None:
    """撮影対象のノード名を手入力して確定する。"""
    line = window.source_picker.line_edit
    line.setText(text)
    line.editingFinished.emit()


def test_pick_source_and_read_current_settings(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """親を選択しても本体を表示し、取得時の静的設定だけを読み取る。"""
    picker = source_window.source_picker
    cmds.select("arm", replace=True)
    cmds.flushUndo()
    picker.button.click()
    assert picker.line_edit.text() == "body"
    assert source_window.source is not None
    assert source_window.capture_settings().shape_type == "Cube"
    assert cmds.undoInfo(query=True, undoQueueEmpty=True)

    # 指定後の編集にも追従し、変形入力と描画の設定は撮影情報に含めない
    set_scalar = cast(Callable[[str, float], None], cmds.setAttr)
    set_scalar("body.rootSize", 2.5)
    set_scalar("body.overrideColor", 6)
    assert source_window.capture_settings().attributes == {"rootSize": 2.5}
    assert cmds.isConnected("driver.matrix", "body.deformMatrix")
    assert cmds.ls(selection=True) == ["arm"]


def test_drop_parent_uses_nearest_body(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """選択とは異なる親をドロップし、先の枝の深い本体より浅い本体を選ぶ。"""
    _enter(source_window, "ring")
    assert source_window.capture_settings().shape_type == "Circle"
    cmds.select("hand", replace=True)
    picker = source_window.source_picker
    data = qt.QtCore.QMimeData()
    data.setText("|rig")
    action = qt.Qt.DropAction.CopyAction
    button = qt.Qt.MouseButton.MiddleButton
    modifier = qt.Qt.KeyboardModifier.NoModifier
    enter = qt.QtGui.QDragEnterEvent(
        qt.QPoint(2, 2), action, data, button, modifier
    )
    qt.QApplication.sendEvent(picker, enter)
    assert enter.isAccepted() and picker.node_name == "ring"
    drop = qt.QtGui.QDropEvent(
        qt.QtCore.QPointF(2, 2), action, data, button, modifier
    )
    qt.QApplication.sendEvent(picker, drop)
    assert drop.isAccepted() and picker.node_name == "body"
    assert cmds.ls(selection=True) == ["hand"]


def test_invalid_source_preserves_previous_until_cleared(
    source_window: CtrlShpIconEditorWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    """無効な指定には1回ずつ案内を出し、空入力のときだけ対象を解除する。"""
    messages: list[str] = []

    def warn(*args: object) -> qt.QMessageBox.StandardButton:
        """モーダル表示を置き換え、対象を指定する案内を記録する。"""
        messages.append(str(args[2]))
        return qt.QMessageBox.StandardButton.Ok

    monkeypatch.setattr(qt.QMessageBox, "warning", warn)
    _enter(source_window, "hand")
    original = source_window.source
    assert original is not None
    for name in ("box", "driver", "notFound"):
        _enter(source_window, name)
        assert source_window.source == original
        assert source_window.source_picker.line_edit.text() == "ring"
    _enter(source_window, "")
    assert len(messages) == 3 and all("bdCtrlShp" in m for m in messages)
    assert source_window.source is None
    with pytest.raises(ValueError):
        source_window.capture_settings()


def test_source_follows_body_through_undo(
    source_window: CtrlShpIconEditorWindow,
) -> None:
    """指定後の改名と削除を追跡し、Undoで同じ実体の設定を再び取得する。"""
    _enter(source_window, "arm")
    original = source_window.source
    assert original is not None
    cmds.rename("body", "renamed")
    qt.QApplication.processEvents()
    assert source_window.source_picker.node_name == "renamed"
    cmds.delete("renamed")
    qt.QApplication.processEvents()
    assert source_window.source is None
    with pytest.raises(ValueError):
        source_window.capture_settings()
    cmds.undo()
    qt.QApplication.processEvents()
    assert source_window.source == original
    assert source_window.capture_settings().shape_type == "Cube"
