# coding: utf-8
"""bdCtrlShpEditorの表示・復元・終了処理。"""

from __future__ import annotations

from bd_util.maya.ui import (
    DockArea,
    DockOptions,
    DockRestoreSpec,
    MayaDockableWindowController,
)
from bd_util.ui import qt

from .._dev.lifecycle import register_reload_disposer
from .._dev.reopen_targets import CTRL_SHP_EDITOR_CONTROL_ID
from .window import INITIAL_HEIGHT, INITIAL_WIDTH, CtrlShpEditorWindow

__all__ = ["WORKSPACE_CONTROL_NAME", "show", "restore", "close", "dispose"]


_controller = MayaDockableWindowController(
    CtrlShpEditorWindow,
    control_id=CTRL_SHP_EDITOR_CONTROL_ID,
    restore=DockRestoreSpec(module="bd_tools.bd_ctrl_shp_editor.ui"),
    dock_options=DockOptions(
        area=DockArea.RIGHT,
        allowed_area=DockArea.ALL,
        floating=True,
        initial_width=INITIAL_WIDTH,
        initial_height=INITIAL_HEIGHT,
        retain=False,
    ),
)
WORKSPACE_CONTROL_NAME: str = _controller.workspace_control_name


def show() -> CtrlShpEditorWindow:
    """既に開いている場合はその編集状態を保って前面に表示する。"""
    # Maya側で閉じて遅延削除待ちのWindowを再利用しない
    window = _controller.window
    if window is not None and qt.isValid(window) and window.is_disposed:
        _controller.dispose()
    window = _controller.show()
    window.register_reopen()
    return window


def restore() -> CtrlShpEditorWindow:
    """MayaのuiScriptから保存済みworkspaceControlへ画面を接続する。"""
    window = _controller.restore()
    window.register_reopen()
    return window


def close() -> None:
    """配置を保存してコントローラーの編集を終了する。"""
    _controller.close()


def dispose() -> None:
    """WindowとMaya callbackを破棄し、reload前の参照を解放する。"""
    _controller.dispose()


register_reload_disposer(dispose)
