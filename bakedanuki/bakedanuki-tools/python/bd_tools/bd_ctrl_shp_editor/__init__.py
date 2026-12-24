# coding: utf-8
"""既存のリグコントローラーのシェイプを管理するツール。"""

from importlib import import_module
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from . import icon
    from ._deform_inputs import EditorDeformInputs
    from ._hierarchy import (
        ControllerEntry,
        Group,
        GroupMove,
        MoveConflict,
        MovePreview,
    )
    from ._search import SearchTarget
    from .editor import ControllerQuery, Editor
    from .ui import WORKSPACE_CONTROL_NAME, close, dispose, restore, show
    from .window import CtrlShpEditorWindow

__all__ = [
    "ControllerEntry",
    "ControllerQuery",
    "CtrlShpEditorWindow",
    "Editor",
    "EditorDeformInputs",
    "Group",
    "GroupMove",
    "MoveConflict",
    "MovePreview",
    "SearchTarget",
    "WORKSPACE_CONTROL_NAME",
    "close",
    "dispose",
    "icon",
    "restore",
    "show",
]


def __getattr__(name: str) -> object:
    """スクリプトからの利用時にはUIを読み込まず、公開名ごとに解決する。"""
    if name == "icon":
        return import_module(".icon", __name__)
    if name in {
        "ControllerEntry",
        "Group",
        "GroupMove",
        "MoveConflict",
        "MovePreview",
    }:
        module_name = "._hierarchy"
    elif name == "SearchTarget":
        module_name = "._search"
    elif name == "EditorDeformInputs":
        module_name = "._deform_inputs"
    elif name in {"ControllerQuery", "Editor"}:
        module_name = ".editor"
    elif name == "CtrlShpEditorWindow":
        module_name = ".window"
    elif name in __all__:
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
