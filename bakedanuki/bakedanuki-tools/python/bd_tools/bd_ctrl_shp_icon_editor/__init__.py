# coding: utf-8
"""コントローラーシェイプのアイコン撮影用ツール。"""

from importlib import import_module
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from .ui import close, dispose, show
    from .window import CtrlShpIconEditorWindow

__all__ = ["CtrlShpIconEditorWindow", "close", "dispose", "show"]


def __getattr__(name: str) -> object:
    """公開名の初回参照時に対応するUIモジュールを読み込む。"""
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = ".window" if name == "CtrlShpIconEditorWindow" else ".ui"
    value = cast(object, getattr(import_module(module, __name__), name))
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """ウィンドウを生成せずに公開APIを補完候補へ含める。"""
    return sorted(set(globals()) | set(__all__))
