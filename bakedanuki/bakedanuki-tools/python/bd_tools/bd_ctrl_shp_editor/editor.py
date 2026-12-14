# coding: utf-8
"""既存のリグコントローラーをネームスペース単位で登録・選択する。"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import cast

from maya.api import OpenMaya as om

from bd_util.maya.node import selected_node_names

__all__ = ["ControllerEntry", "Editor"]


@dataclass(frozen=True)
class ControllerEntry:
    """選択中のリグ内でのショートネームとシーン上の存在状態。"""

    name: str
    exists: bool


@dataclass
class _Registration:
    """削除とUndoをまたいで同じ実体と最後の絶対名を追跡する。"""

    name: str
    handle: om.MObjectHandle


def _transform(name: str) -> om.MObject | None:
    """指定パスまたは絶対名が示す単一のtransform系ノードを取得する。"""
    selection = om.MSelectionList()
    try:
        selection.add(name)
    except RuntimeError:
        return None
    if selection.length() != 1:
        return None
    node = cast(om.MObject, selection.getDependNode(0))
    return node if node.hasFn(om.MFn.kTransform) else None


def _absolute_name(node: om.MObject) -> str:
    """Mayaの相対名モードに左右されない名前を返す。"""
    return cast(str, om.MFnDependencyNode(node).absoluteName())


def _selected_transforms() -> Iterator[om.MObject]:
    """コンポーネントや属性を除いたMayaの選択からtransform系を取り出す。"""
    for path in selected_node_names():
        if path.startswith("|"):
            node = _transform(path)
            if node is not None:
                yield node


class Editor:
    """1つのMayaシーン内で、UIと独立してコントローラーの登録順を保持する。"""

    def __init__(self) -> None:
        """ルートネームスペースを対象に空のリストで開始する。"""
        self._namespace = ":"
        self._controllers: list[_Registration] = []

    @property
    def namespace(self) -> str:
        """編集中のネームスペースを返す。ルートは「:」で表す。"""
        return self._namespace

    def namespaces(self) -> tuple[str, ...]:
        """ルート、シーンの名前空間、欠損した登録の名前空間を列挙する。"""
        names = cast(list[str], om.MNamespace.getNamespaces(":", True))
        available = {
            name[1:] for name in names if name not in (":UI", ":shared")
        }
        for entry in self._controllers:
            if not entry.handle.isValid():
                namespace = entry.name[1:].rpartition(":")[0]
                if namespace:
                    available.add(namespace)
        return (":", *sorted(available))

    def set_namespace(self, namespace: str) -> None:
        """Mayaのカレント名前空間を保ち、編集するリグを切り替える。"""
        target = namespace.removeprefix(":") or ":"
        if target not in self.namespaces():
            raise ValueError(f"対象のネームスペースがありません: {namespace}")
        self._namespace = target

    def _in_namespace(self, name: str) -> bool:
        """絶対名が示すノードが現在のリグに直接所属するかを返す。"""
        return (name[1:].rpartition(":")[0] or ":") == self._namespace

    def _qualified(self, name: str) -> str:
        """リグ内の短名または名前空間付きの指定を絶対名に揃える。"""
        if not name or any(char in name for char in "|.*?[]"):
            raise ValueError(f"コントローラーの短名を指定してください: {name}")
        if ":" in name:
            absolute = ":" + name.removeprefix(":")
            if not self._in_namespace(absolute):
                raise ValueError(f"別のネームスペースの指定です: {name}")
            return absolute
        if self._namespace == ":":
            return f":{name}"
        return f":{self._namespace}:{name}"

    def refresh_names(self) -> None:
        """改名直後の削除に備え、存在する登録の絶対名を記録する。"""
        for entry in self._controllers:
            if entry.handle.isValid():
                entry.name = _absolute_name(entry.handle.object())

    def _registered(self) -> dict[str, _Registration]:
        """現在のリグの登録を、改名と欠損からの復帰を反映して返す。"""
        self.refresh_names()
        live = {
            entry.name for entry in self._controllers if entry.handle.isValid()
        }
        current: dict[str, _Registration] = {}
        for entry in self._controllers:
            if not self._in_namespace(entry.name):
                continue
            if not entry.handle.isValid():
                # 別の登録が一時的に欠損名を使っていてもUndo用の行を失わない
                if entry.name in live:
                    continue
                replacement = _transform(entry.name)
                if replacement is not None:
                    entry.handle = om.MObjectHandle(replacement)
            current[entry.name] = entry
        return current

    def entries(self) -> tuple[ControllerEntry, ...]:
        """編集中のリグにある登録と欠損行を登録順に返す。"""
        return tuple(
            ControllerEntry(name.rpartition(":")[2], entry.handle.isValid())
            for name, entry in self._registered().items()
        )

    def add_controllers(self, node_names: Sequence[str]) -> None:
        """指定したリグ内のtransform系を追加する。全件の確認後に登録を確定する。"""
        current = self._registered()
        additions: dict[str, _Registration] = {}
        for name in node_names:
            absolute = self._qualified(name)
            node = _transform(absolute)
            if node is None or not om.MFnDagNode(node).hasUniqueName():
                raise ValueError(f"transform系ノードを特定できません: {name}")
            if absolute not in current:
                additions[absolute] = _Registration(
                    absolute, om.MObjectHandle(node)
                )
        self._controllers.extend(additions.values())

    def add_selection(self) -> None:
        """Mayaで選択した対象リグのtransform系だけを選択順で登録する。"""
        names = tuple(_absolute_name(node) for node in _selected_transforms())
        self.add_controllers(
            [name for name in names if self._in_namespace(name)]
        )

    def remove_controllers(self, names: Sequence[str]) -> None:
        """シーンのノードを維持して対象リグの登録を解除する。"""
        self.refresh_names()
        removed = {self._qualified(name) for name in names}
        self._controllers = [
            entry for entry in self._controllers if entry.name not in removed
        ]

    def selected_names(self) -> tuple[str, ...]:
        """Maya選択と対象リグの登録の共通部分を選択順で返す。"""
        current = self._registered()
        selected: list[str] = []
        for node in _selected_transforms():
            name = _absolute_name(node)
            entry = current.get(name)
            if entry is not None and entry.handle.object() == node:
                selected.append(name.rpartition(":")[2])
        return tuple(selected)

    def select_controllers(self, names: Sequence[str]) -> None:
        """登録したコントローラーでMayaの選択を置き換える。空なら選択を解除する。"""
        current = self._registered()
        selection = om.MSelectionList()
        for name in names:
            entry = current.get(self._qualified(name))
            if entry is None or not entry.handle.isValid():
                raise ValueError(f"選択できないコントローラーです: {name}")
            selection.add(om.MDagPath.getAPathTo(entry.handle.object()))

        # 行の選択変更とクリックが続いても同じ操作をUndoに重複させない
        active = om.MGlobal.getActiveSelectionList()
        if selection.getSelectionStrings() != active.getSelectionStrings():
            om.MGlobal.selectCommand(selection)
