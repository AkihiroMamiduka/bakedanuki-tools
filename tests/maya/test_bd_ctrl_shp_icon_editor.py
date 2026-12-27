# coding: utf-8
"""アイコン撮影ツールのメニュー、単一ウィンドウと再表示登録を検証する。"""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING

import pytest

from bd_tools._dev.reopen_targets import CTRL_SHP_ICON_EDITOR_REOPEN
from bd_util.ui import qt

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.maya.ui import ToolMenuBar


class _Viewport(qt.QWidget):
    """standaloneでは作れない専用パネルだけを置き換える。"""

    def __init__(self, parent: qt.QWidget, *, camera: str) -> None:
        """調整用ビューに指定されたカメラを記録する。"""
        super().__init__(parent)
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
