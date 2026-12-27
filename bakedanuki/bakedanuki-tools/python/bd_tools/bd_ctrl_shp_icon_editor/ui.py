# coding: utf-8
"""開発メニューとPythonから同じアイコン撮影ウィンドウを開く。"""

from bd_util.maya.ui import MayaWindowController

from .._dev.lifecycle import register_reload_disposer
from .window import CtrlShpIconEditorWindow

__all__ = ["show", "close", "dispose"]

_controller = MayaWindowController(
    CtrlShpIconEditorWindow,
    settings_path="bd_ctrl_shp_icon_editor/main",
)


def show() -> CtrlShpIconEditorWindow:
    """調整用ビューを開く。表示中ならそのまま前面へ移動する。"""
    # タイトルバーで閉じた直後はQtの遅延削除がまだ届いていない
    window = _controller.window
    if window is not None and window.is_disposed:
        _controller.dispose()
    window = _controller.show()
    window.register_reopen()
    return window


def close() -> None:
    """配置を保存し、調整用ビューとウィンドウを閉じる。"""
    _controller.close()


def dispose() -> None:
    """リロード前に専用ビューを解放してウィンドウを破棄する。"""
    _controller.dispose()


register_reload_disposer(dispose)
