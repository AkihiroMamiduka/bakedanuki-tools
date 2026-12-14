# coding: utf-8
"""既存のリグコントローラーのシェイプを管理するツール。"""

from importlib import import_module
from typing import TYPE_CHECKING, cast

from . import icon

if TYPE_CHECKING:
    from .editor import ControllerEntry, Editor
    from .ui import WORKSPACE_CONTROL_NAME, close, dispose, restore, show
    from .window import CtrlShpEditorWindow

__all__ = [
    "ControllerEntry",
    "CtrlShpEditorWindow",
    "Editor",
    "WORKSPACE_CONTROL_NAME",
    "close",
    "dispose",
    "icon",
    "restore",
    "show",
]


def __getattr__(name: str) -> object:
    """スクリプトからの利用時にはUIを読み込まず、公開名ごとに解決する。"""
    if name in {"ControllerEntry", "Editor"}:
        module_name = ".editor"
    elif name == "CtrlShpEditorWindow":
        module_name = ".window"
    elif name in __all__ and name != "icon":
        module_name = ".ui"
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

    # 一度解決した公開APIは通常のmodule属性として保持する
    value = cast(object, getattr(import_module(module_name, __name__), name))
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """UIを読み込まずに公開APIを属性候補へ含める。"""
    return sorted(set(globals()) | set(__all__))
