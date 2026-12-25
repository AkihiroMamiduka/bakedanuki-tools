# coding: utf-8
"""リグごとにコントローラーを登録・整理・検索し、選択やシェイプの編集を行う。"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from typing import cast

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.node.inspection import inspect_node_selection

from ._deform_inputs import EditorDeformInputs
from ._hierarchy import (
    ControllerEntry,
    Group,
    Hierarchy,
    MoveConflict,
    MovePreview,
    Registration,
)
from ._search import SearchTarget, matching_items
from ._shape_memory import ShapeMemory

__all__ = ["ControllerEntry", "ControllerQuery", "Editor", "Group"]

_EDIT_DEFINITIONS: dict[ctrl_shp.ShapeRole, ctrl_shp.ShapeDefinition] = {
    "main": ctrl_shp.shape_definition(ctrl_shp.names.CUBE),
    "focus": ctrl_shp.FOCUS_DEFINITION,
}
_COMMON_ATTRIBUTES = {
    role: tuple(
        attribute.name
        for group in ctrl_shp.attribute_groups(definition.name)
        for attribute in group.attributes
    )
    for role, definition in _EDIT_DEFINITIONS.items()
}


def _namespace_of(name: str) -> str:
    """ノードの絶対名から直接所属するネームスペースを取得する。"""
    return name[1:].rpartition(":")[0] or ":"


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
    """Mayaの選択を調べたときの経路から、名前を再検索せず親を取り出す。"""
    for path in inspect_node_selection().dag_paths:
        if path is not None and path.hasFn(om.MFn.kTransform):
            yield path.node()


class _EditorShapeQuery(ctrl_shp.ShapeQuery):
    """Editorで設定を退避・復元できる本体だけに変更を限定する。"""

    def _check_main(
        self, preview: ctrl_shp.ShapePreview, shape_type: str | None
    ) -> ctrl_shp.ShapePreview:
        """表示と実行直前の照会で、同じ親の情報から変更元と変更先を確認する。"""
        main = _EDIT_DEFINITIONS["main"]
        allowed = (main.node_type, main.deformable_node_type)
        changes = list(preview.changes)
        for index, state in enumerate(self.summaries):
            change = changes[index]
            if change.reason or change.action == "unchanged":
                continue
            current = state.main_shapes
            if current and current[0].node_type not in allowed:
                unsupported = current[0].node_type
            elif shape_type is not None and shape_type != main.name:
                unsupported = shape_type
            else:
                continue
            changes[index] = replace(
                change, reason=f"Editorでは {unsupported} の変更は未対応です。"
            )
        return ctrl_shp.ShapePreview(tuple(changes))

    def preview_shape(
        self, *, shape_type: str | None, deformable: bool | None = None
    ) -> ctrl_shp.ShapePreview:
        """一時保持に未対応の本体を削除・置換しない。"""
        preview = super().preview_shape(
            shape_type=shape_type, deformable=deformable
        )
        return self._check_main(preview, shape_type)

    def preview_deformable(
        self, *, deformable: bool, role: ctrl_shp.ShapeRole = "main"
    ) -> ctrl_shp.ShapePreview:
        """本体の版だけ変える場合にも、形状変更と同じ制限を適用する。"""
        preview = super().preview_deformable(deformable=deformable, role=role)
        return self._check_main(preview, None) if role == "main" else preview


@dataclass(frozen=True, slots=True)
class ControllerQuery:
    """1回の表示更新で照合済みの登録を共有する。次の操作には持ち越さない。"""

    revision: object
    tree_rows: Callable[
        [], tuple[tuple[Group | None, Group | ControllerEntry], ...]
    ]
    selected_keys: Callable[[], tuple[object, ...]]
    _shapes: Callable[[tuple[str, ...]], ctrl_shp.ShapeQuery]
    _inputs: Callable[[ctrl_shp.ShapeRole], ctrl_shp.DeformInputs]

    def shape_states(self, *names: str) -> tuple[ctrl_shp.ShapeState, ...]:
        """同じ照会で取得したシェイプを操作オブジェクト付きで返す。"""
        return self._shapes(names).states

    def shape_summaries(
        self, *names: str
    ) -> tuple[ctrl_shp.ShapeSummary, ...]:
        """形状表示と候補判定で共有する親と子の実体、型を返す。"""
        return self._shapes(names).summaries

    def deform_states(
        self, *names: str, role: ctrl_shp.ShapeRole = "main"
    ) -> tuple[ctrl_shp.DeformInputState, ...]:
        """表示中の役割の変形設定を、保護判定と同じ配線から取得する。"""
        return self._inputs(role).states_for_query(self._shapes(names))

    def preview_shape(
        self,
        *names: str,
        shape_type: str | None,
        deformable: bool | None = None,
    ) -> ctrl_shp.ShapePreview:
        """表示した形状から、候補の可否と変更できない理由を照会する。"""
        return self._shapes(names).preview_shape(
            shape_type=shape_type, deformable=deformable
        )

    def preview_deformable(
        self,
        *names: str,
        deformable: bool,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.ShapePreview:
        """表示した本体と同じ照会結果から、指定した役割の切替可否を返す。"""
        return self._shapes(names).preview_deformable(
            deformable=deformable, role=role
        )

    def preview_focus(
        self, *names: str, enabled: bool
    ) -> ctrl_shp.ShapePreview:
        """表示用の照会結果から、フォーカスの作成・削除の可否を返す。"""
        return self._shapes(names).preview_focus(enabled=enabled)

    def preview_move_focus_first(self, *names: str) -> ctrl_shp.ShapePreview:
        """表示中のフォーカスを最初のシェイプに移せるか調べる。"""
        return self._shapes(names).preview_move_focus_first()


class Editor:
    """1つのシーン内で、UIと独立してリグごとの階層とノードを管理する。"""

    def __init__(self) -> None:
        """ルートネームスペースを対象に空の階層で開始する。"""
        self._namespace = ":"
        self._trees: defaultdict[str, Hierarchy] = defaultdict(Hierarchy)
        self._handles: dict[Registration, om.MObjectHandle] = {}
        self._shapes = ShapeMemory()

    @property
    def _tree(self) -> Hierarchy:
        """現在のリグの階層を取得する。"""
        return self._trees[self._namespace]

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
        for namespace, tree in self._trees.items():
            if (
                namespace != ":"
                and namespace not in available
                and tree.children()
            ):
                available.add(namespace)
        return (":", *sorted(available))

    def set_namespace(self, namespace: str) -> None:
        """Mayaのカレント名前空間を保ち、編集するリグを切り替える。"""
        target = namespace.removeprefix(":") or ":"
        if target not in self.namespaces():
            raise ValueError(f"対象のネームスペースがありません: {namespace}")
        self._namespace = target

    def _qualified(self, name: object) -> str:
        """リグ内の短名または名前空間付きの指定を絶対名に揃える。"""
        if not isinstance(name, str):
            raise TypeError(
                "ノード名は文字列で指定し、リストは*で展開してください"
            )
        if not name or any(char in name for char in "|.*?[]"):
            raise ValueError(f"コントローラーの短名を指定してください: {name}")
        if ":" in name:
            absolute = ":" + name.removeprefix(":")
            if _namespace_of(absolute) != self._namespace:
                raise ValueError(f"別のネームスペースの指定です: {name}")
            return absolute
        if self._namespace == ":":
            return f":{name}"
        return f":{self._namespace}:{name}"

    def refresh_names(self) -> None:
        """改名直後の削除に備え、存在する登録の絶対名を記録する。"""
        outgoing: defaultdict[str, set[Registration]] = defaultdict(set)
        incoming: defaultdict[str, list[Registration]] = defaultdict(list)
        for entry, handle in self._handles.items():
            if not handle.isValid():
                continue
            name = _absolute_name(handle.object())
            if name == entry.name:
                continue

            old = _namespace_of(entry.name)
            new = _namespace_of(name)
            if old != new:
                outgoing[old].add(entry)
                incoming[new].append(entry)
            else:
                self._trees[old].mark_changed()
            entry.name = name

        # 名前空間をまたぐ変更だけをまとめ、元のリグでの所属をUndo用に保つ
        for source, removed in outgoing.items():
            self._trees[source].detach(removed)
        for target, added in incoming.items():
            self._trees[target].restore(added)

    def _registered(self) -> dict[str, Registration]:
        """現在のリグの登録を、改名と欠損からの復帰を反映して返す。"""
        self.refresh_names()
        rows = tuple(self._tree.registrations())
        live = {row.name for row in rows if self._handles[row].isValid()}
        current: dict[str, Registration] = {}
        for entry in rows:
            if not self._handles[entry].isValid():
                # 別の登録が一時的に欠損名を使っていてもUndo用の行を失わない
                if entry.name in live:
                    continue
                replacement = _transform(entry.name)
                if replacement is not None:
                    self._handles[entry] = om.MObjectHandle(replacement)
                    self._tree.mark_changed()
            current[entry.name] = entry
        return current

    def controller_query(self) -> ControllerQuery:
        """ツリー・選択・形状の照会を1回の登録照合にまとめる。"""
        current = self._registered()
        previous: ctrl_shp.ShapeQuery | None = None
        previous_names: tuple[str, ...] = ()

        def shapes(names: tuple[str, ...]) -> ctrl_shp.ShapeQuery:
            """本体のない親などを除いた後も、この表示更新内の直接接続は再利用する。"""
            nonlocal previous, previous_names
            if previous is None or names != previous_names:
                previous = _EditorShapeQuery(
                    *self._target_nodes(names, current),
                    share_connections_with=previous,
                )
                previous_names = names
            return previous

        return ControllerQuery(
            self._tree.revision,
            lambda: tuple(self._iter_rows(None, current)),
            lambda: tuple(row.key for row in self._selected(current)),
            shapes,
            self._shapes.inputs,
        )

    def _snapshot(self, entry: Registration) -> ControllerEntry:
        """ツリー上の登録を公開用の短名と存在状態に変換する。"""
        return ControllerEntry(
            entry.name.rpartition(":")[2],
            self._handles[entry].isValid(),
            entry.key,
        )

    def entries(self) -> tuple[ControllerEntry, ...]:
        """編集中のリグにある登録と欠損行をツリー順に返す。"""
        return tuple(
            self._snapshot(row) for row in self._registered().values()
        )

    def children(
        self, *, parent: Group | None = None
    ) -> tuple[Group | ControllerEntry, ...]:
        """指定した親の直下にあるグループと登録を並び順どおりに返す。"""
        return self._children(parent, self._registered())

    def _children(
        self, parent: Group | None, current: dict[str, Registration]
    ) -> tuple[Group | ControllerEntry, ...]:
        """確認済みの登録から、現在の階層に表示する項目だけを取り出す。"""
        return tuple(
            row if isinstance(row, Group) else self._snapshot(row)
            for row in self._tree.children(parent)
            if isinstance(row, Group) or current.get(row.name) is row
        )

    def _iter_rows(
        self, parent: Group | None, current: dict[str, Registration]
    ) -> Iterator[tuple[Group | None, Group | ControllerEntry]]:
        """照合済みの登録から、指定した親の子孫を親から順にたどる。"""
        stack: list[tuple[Group | None, Group | ControllerEntry]] = [
            (parent, row) for row in reversed(self._children(parent, current))
        ]
        while stack:
            owner, item = stack.pop()
            yield owner, item
            if isinstance(item, Group):
                children = self._children(item, current)
                stack.extend((item, child) for child in reversed(children))

    def tree_rows(
        self,
    ) -> tuple[tuple[Group | None, Group | ControllerEntry], ...]:
        """シーンを一度照合し、直上の親と項目の組をツリー順に返す。"""
        return tuple(self._iter_rows(None, self._registered()))

    def search_controllers(
        self,
        query: str,
        *,
        target: SearchTarget = "all",
        parent: Group | None = None,
        include_missing: bool = False,
    ) -> tuple[str, ...]:
        """現在のリグで条件に合う短名を、Mayaの選択を変えずにツリー順で返す。

        空白区切りの全語を大小文字を区別せず部分一致で探す。空欄は全件に一致する。
        `target`は短名のみの`"controller"`、所属グループのロングネームのみの
        `"group"`、両方にまたがる`"all"`から選ぶ。
        `parent`で検索範囲を配下に絞っても祖先名は照合に含める。
        `include_missing=True`で欠損した登録も返す。
        """
        matches = matching_items(
            self._iter_rows(parent, self._registered()),
            query,
            target=target,
            include_missing=include_missing,
        )
        return tuple(
            row.name for row in matches if isinstance(row, ControllerEntry)
        )

    def search_groups(
        self, query: str, *, parent: Group | None = None
    ) -> tuple[Group, ...]:
        """ロングネームが全検索語に一致するグループを空の枝も含めツリー順で返す。

        `parent`を指定すると、親自身を除いた子孫を検索する。
        空欄は範囲内の全グループに一致する。
        """
        matches = matching_items(
            self._iter_rows(parent, self._registered()), query, target="group"
        )
        return tuple(row for row in matches if isinstance(row, Group))

    def _new_controllers(
        self, node_names: tuple[str, ...]
    ) -> dict[Registration, om.MObjectHandle]:
        """全件を検証し、階層を変更せずに新規登録分だけを用意する。"""
        current = self._registered()
        additions: dict[Registration, om.MObjectHandle] = {}
        for name in node_names:
            absolute = self._qualified(name)
            node = _transform(absolute)
            if node is None or not om.MFnDagNode(node).hasUniqueName():
                raise ValueError(f"transform系ノードを特定できません: {name}")
            if absolute not in current:
                entry = Registration(absolute)
                current[absolute] = entry
                additions[entry] = om.MObjectHandle(node)
        return additions

    def add_controllers(
        self, *node_names: str, parent: Group | None = None
    ) -> None:
        """指定したリグ内のtransform系を追加する。全件の確認後に登録を確定する。"""
        additions = self._new_controllers(node_names)
        self._tree.append(additions, parent)
        self._handles.update(additions)

    def _selection_names(self) -> tuple[str, ...]:
        """Mayaの選択から現在のリグのtransform系だけを選択順で取り出す。"""
        names = (_absolute_name(node) for node in _selected_transforms())
        return tuple(
            name for name in names if _namespace_of(name) == self._namespace
        )

    def can_add_selection(self) -> bool:
        """現在の選択を一括で登録でき、未登録の対象がある場合にTrueを返す。"""
        try:
            return bool(self._new_controllers(self._selection_names()))
        except ValueError:
            return False

    def add_selection(self, *, parent: Group | None = None) -> None:
        """Mayaで選択した対象リグのtransform系だけを選択順で登録する。"""
        self.add_controllers(*self._selection_names(), parent=parent)

    def remove_controllers(self, *node_names: str) -> None:
        """シーンのノードを維持して対象リグの登録を解除する。"""
        self.refresh_names()
        names = {self._qualified(name) for name in node_names}
        # 改名先と同名の欠損行も外し、解除したノードの再捕捉を防ぐ
        removed = [entry for entry in self._handles if entry.name in names]
        self._tree.remove(removed)
        for row in removed:
            del self._handles[row]

    def create_group(
        self, name: str | None = None, *, parent: Group | None = None
    ) -> Group:
        """最上位または指定した親の末尾に空のグループを作成する。"""
        return self._tree.create(name, parent)

    def rename_group(self, group: Group, name: str) -> None:
        """グループの位置と内部の項目を保って名前を変更する。"""
        self._tree.validate(group)
        group.rename(name)

    def _resolve(
        self, items: tuple[str | Group, ...], current: dict[str, Registration]
    ) -> Iterator[Registration | Group]:
        """指定順に現在のリグ内の登録とグループを特定する。"""
        for item in items:
            if isinstance(item, Group):
                self._tree.validate(item)
                yield item
            else:
                row = current.get(self._qualified(item))
                if row is None:
                    raise ValueError(f"未登録のコントローラーです: {item}")
                yield row

    def group_items(
        self, *items: str | Group, name: str | None = None
    ) -> Group:
        """選択項目を新しい親にまとめる。項目がない場合は最上位に作成する。"""
        return self._tree.group(self._resolve(items, self._registered()), name)

    def _resolve_move(
        self,
        items: tuple[str | Group, ...],
        parent: Group | None,
        index: int | None,
    ) -> tuple[set[Registration | Group], int | None]:
        """children()での挿入位置を、Undo用に隠れた登録も含む位置に変換する。"""
        current = self._registered()
        moving = set(self._resolve(items, current))
        if index is None or index == 0:
            return moving, index

        # 改名先と同名の欠損登録は、表示上の行数に含まれない
        siblings = (
            row for row in self._tree.children(parent) if row not in moving
        )
        for position, row in enumerate(siblings):
            if position >= index:
                break
            if (
                isinstance(row, Registration)
                and current.get(row.name) is not row
            ):
                index += 1
        return moving, index

    def preview_move(
        self,
        *items: str | Group,
        parent: Group | None = None,
        index: int | None = None,
    ) -> MovePreview:
        """移動せずに、並びの変化と同名グループの連番付与・統合先を返す。"""
        moving, index = self._resolve_move(items, parent, index)
        return self._tree.preview_move(moving, parent, index)

    def move_items(
        self,
        *items: str | Group,
        parent: Group | None = None,
        index: int | None = None,
        conflict: MoveConflict = "error",
    ) -> None:
        """移動対象を除いたchildren()の指定位置へ移す。省略時は末尾に追加する。

        同名のグループがある場合は既定で中止し、renameで移動元に連番を付け、
        mergeで移動先に中身を再帰的に統合する。
        """
        moving, index = self._resolve_move(items, parent, index)
        self._tree.move(moving, parent, index, conflict=conflict)

    def ungroup(self, *groups: Group) -> None:
        """コントローラーの登録を維持して指定したグループを解除する。"""
        self._tree.ungroup(groups)

    def empty_groups(self) -> tuple[Group, ...]:
        """現在のリグで欠損を含む登録が配下にないグループをツリー順に返す。"""
        self.refresh_names()
        return self._tree.empty_groups()

    def remove_empty_groups(self) -> None:
        """現在のリグの空グループと、その削除で空になる親を確認なしで削除する。"""
        groups = self.empty_groups()
        if groups:
            self._tree.ungroup(groups)

    def _targets(
        self, items: tuple[str | Group, ...], current: dict[str, Registration]
    ) -> Iterator[Registration]:
        """個別指定とグループ配下を展開し、有効な登録を最初の出現順に返す。"""
        seen: set[Registration] = set()
        for item in self._resolve(items, current):
            rows = (
                self._tree.registrations(item)
                if isinstance(item, Group)
                else (item,)
            )
            for row in rows:
                if row not in seen and self._handles[row].isValid():
                    seen.add(row)
                    yield row

    def _target_nodes(
        self,
        items: tuple[str | Group, ...],
        current: dict[str, Registration] | None = None,
    ) -> Iterator[om.MObject]:
        """表示更新内だけ照合結果を共有し、独立した照会や編集では毎回取り直す。"""
        if current is None:
            current = self._registered()
        for row in self._targets(items, current):
            yield cast(om.MObject, self._handles[row].object())

    def controller_names(self, *items: str | Group) -> tuple[str, ...]:
        """Mayaの選択を変更せずに指定項目の編集対象を短名で取得する。"""
        return tuple(
            row.name.rpartition(":")[2]
            for row in self._targets(items, self._registered())
        )

    def shape_states(
        self, *items: str | Group
    ) -> tuple[ctrl_shp.ShapeState, ...]:
        """現在のリグの登録名やグループから、直下のシェイプの状態を取得する。

        controller_names()と同じ順で重複と欠損を除き、引数なしでは空の
        タプルを返す。結果のcontroller_nameはネームスペースを含む。
        未登録の名前や別のリグの項目を指定するとValueErrorを送出する。
        """
        return ctrl_shp.shape_states(*self._target_nodes(items))

    def capture_settings(
        self, *items: str | Group
    ) -> dict[str, ctrl_shp.ControllerSettings]:
        """現在の本体とフォーカスの設定を登録短名ごとに取得する。

        本体は全32形状の両版から `MainSettings` を取得する。登録の重複と
        欠損を除き、未作成の役割は `None`、同じ役割の重複はエラーにする。
        未使用の変形タイプの直接接続も含む。退避した設定や手動切断した
        候補は含めない。
        """
        nodes = tuple(self._target_nodes(items))
        return {
            _absolute_name(node).rpartition(":")[2]: settings
            for node, settings in zip(
                nodes, ctrl_shp.capture_settings(*nodes), strict=True
            )
        }

    def deform_inputs(
        self, *, role: ctrl_shp.ShapeRole = "main"
    ) -> EditorDeformInputs:
        """本体（`main`）またはフォーカス（`focus`）の変形入力を操作する。

        取得し直しても同じEditorの同じ役割では方式や切断後の候補を共有する。
        対象の登録名やグループは各メソッドの呼び出し時に指定する。
        """
        return EditorDeformInputs(
            self._target_nodes, self._shapes.inputs(role)
        )

    def preview_deformable(
        self,
        *items: str | Group,
        deformable: bool,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.ShapePreview:
        """既存の本体またはフォーカスの切り替え可否をシーン変更なしで返す。"""
        return _EditorShapeQuery(
            *self._target_nodes(items)
        ).preview_deformable(deformable=deformable, role=role)

    def set_deformable(
        self,
        *items: str | Group,
        deformable: bool,
        role: ctrl_shp.ShapeRole = "main",
    ) -> None:
        """既存の本体（`main`）またはフォーカス（`focus`）だけを切り替える。

        `False` で通常版に置換する前に変形設定を退避し、`True` で変形版に
        戻すときに復元する。指定の役割がない親と同じ版の親はそのまま残す。
        退避した入力は警告せず、失われる配線や復元時の接続元の消失は警告する。
        追加属性のある置換対象は警告して除き、成功分を1回でUndoできる。
        """
        nodes = tuple(self._target_nodes(items))
        preview = _EditorShapeQuery(*nodes).preview_deformable(
            deformable=deformable, role=role
        )
        self._shapes.apply(nodes, preview, deformable, role=role)

    def preview_focus(
        self, *items: str | Group, enabled: bool
    ) -> ctrl_shp.ShapePreview:
        """登録名やグループごとにフォーカスの作成・削除を事前確認する。"""
        return ctrl_shp.preview_focus(
            *self._target_nodes(items), enabled=enabled
        )

    def set_focus(self, *items: str | Group, enabled: bool) -> None:
        """本体を維持してフォーカスだけを作成・削除する。

        初回は本体のある親に通常版を最初のシェイプとして作成する。
        再度有効にすると、同じEditorで削除したときの名前、範囲、調整枠の
        表示と変形設定を親ごとに復元する。追加属性のある削除対象は警告して
        除外し、変更をまとめて1回でUndoできる。

        既存のフォーカスの順序は変更しない。先頭に移すには
        `move_focus_first()` を使用する。
        """
        nodes = tuple(self._target_nodes(items))
        preview = ctrl_shp.preview_focus(*nodes, enabled=enabled)
        self._shapes.apply_focus(nodes, preview, enabled)

    def preview_move_focus_first(
        self, *items: str | Group
    ) -> ctrl_shp.ShapePreview:
        """フォーカスを最初のシェイプに移す必要性と可否を返す。"""
        return ctrl_shp.preview_move_focus_first(*self._target_nodes(items))

    def move_focus_first(self, *items: str | Group) -> None:
        """他の子の相対順を保ち、既存のフォーカスを最初のシェイプに移す。"""
        ctrl_shp.move_focus_first(*self._target_nodes(items))

    def fit_focus(
        self, *items: str | Group, mode: ctrl_shp.FocusFitMode = "shape"
    ) -> ctrl_shp.AttributeEditResult:
        """各本体の変形前の境界から同じ親のフォーカスの範囲を設定する。

        `shape` はそのまま、`center` は各軸の幅を維持して原点中心に、
        `contain` は原点中心で形状全体を含むように設定する。
        """
        return ctrl_shp.fit_focus(*self._target_nodes(items), mode=mode)

    def copy_deformation_to_focus(self, *items: str | Group) -> None:
        """本体とフォーカスが両方とも変形版の親ごとに設定と接続を複製する。"""
        self._shapes.inputs("focus").copy_from_main(
            *self._target_nodes(items), source=self._shapes.inputs("main")
        )

    def preview_shape(
        self,
        *items: str | Group,
        shape_type: str | None,
        deformable: bool | None = None,
    ) -> ctrl_shp.ShapePreview:
        """登録名やグループを指定し、シェイプの変更内容と変更できない理由を返す。

        shape_states()と同じ対象を同じ順で調べる。事前確認ではシーン、
        Mayaの選択、Undo履歴を変更しない。追加属性で保護される親は
        `skipped`、操作全体を中止する理由がある親は`errors`に含まれる。
        """
        return _EditorShapeQuery(*self._target_nodes(items)).preview_shape(
            shape_type=shape_type,
            deformable=deformable,
        )

    def set_shape(
        self,
        *items: str | Group,
        shape_type: str | None,
        deformable: bool | None = None,
    ) -> None:
        """登録名やグループを指定し、Cubeの作成・置換・削除をまとめて行う。

        `deformable` を省略すると既存の版を維持し、初回は通常版を作る。
        `True` は変形版、`False` は通常版に揃える。`set_deformable()` と同じ
        変形設定を使い、既存の名前や色、形状、描画設定を優先する。

        `shape_type=None` は両版の本体とフォーカスをまとめて削除し、
        同じEditorでの再作成時に版、設定、変形入力を親ごとに復元する。
        フォーカスがOFFなら明示的にONにするまで復元しない。
        変形入力以外の接続は警告し、削除のUndo時だけ復旧する。
        追加属性を保護する親は警告して除き、ロックなどでは全件を中止する。
        """
        nodes = tuple(self._target_nodes(items))
        preview = _EditorShapeQuery(*nodes).preview_shape(
            shape_type=shape_type, deformable=deformable
        )
        self._shapes.apply(nodes, preview, deformable, shape_type=shape_type)

    def get_values(
        self,
        *items: str | Group,
        names: Iterable[str] = (),
        role: ctrl_shp.ShapeRole = "main",
    ) -> dict[str, dict[str, ctrl_shp.AttributeValue]]:
        """登録短名ごとに本体（`main`）またはフォーカス（`focus`）の現在値を返す。

        `names`には末端属性のロングネームを1つ、または列で指定する。
        省略時や空の列では指定した役割の両版に共通する全項目を取得する。
        距離はcm、角度は度で返す。ロック中の値も取得できる。
        変形タイプや接続の取得には `capture_settings()` を使用する。
        `controller_names()`と同じ順で重複と欠損を除き、対象なし・対象の重複・
        未対応の形状は登録短名を残して空の辞書にする。
        """
        definition = _EDIT_DEFINITIONS.get(role)
        if definition is None:
            raise ValueError(f"未定義の役割です: {role!r}")
        # ジェネレーターで指定された場合も全コントローラーで同じ属性を読む
        keys = (names,) if isinstance(names, str) else tuple(names)
        types = (definition.node_type, definition.deformable_node_type)
        values: dict[str, dict[str, ctrl_shp.AttributeValue]] = {}
        for state in self.shape_states(*items):
            name = state.controller_name.rpartition(":")[2]
            shapes = (
                state.focus_bounding_boxes
                if role == "focus"
                else state.main_shapes
            )
            if len(shapes) != 1 or shapes[0].NODE_TYPE not in types:
                values[name] = {}
                continue
            # 変形専用の属性は共通の編集APIへ渡す値に混ぜない
            if "deformType" in keys:
                raise ValueError(
                    "変形タイプはcapture_settings()で取得してください"
                )
            deformable = shapes[0].NODE_TYPE == definition.deformable_node_type
            attributes = (
                _COMMON_ATTRIBUTES[role] if deformable and not keys else keys
            )
            values[name] = ctrl_shp.get_values(shapes[0], *attributes)
        return values

    def attribute_editability(
        self,
        *items: str | Group,
        names: Iterable[str],
        role: ctrl_shp.ShapeRole = "main",
    ) -> tuple[ctrl_shp.AttributeTarget, ...]:
        """指定した役割について、親と属性ごとの編集可否と除外理由を返す。

        `names`には末端属性名を1つ、または列で指定する。欠損した登録は
        除き、対象がない親は除外理由付きで返す。選択やUndo履歴は変えない。
        """
        return ctrl_shp.attribute_editability(
            *self._target_nodes(items), names=names, role=role
        )

    def set_values(
        self,
        *items: str | Group,
        values: Mapping[str, ctrl_shp.AttributeValue],
        linked_values: Mapping[str, ctrl_shp.AttributeValue] | None = None,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.AttributeEditResult:
        """登録名やグループから本体（`main`）またはフォーカス（`focus`）の値を揃える。

        `values`に末端属性名と値を指定する。重複と欠損を除き、ロックや入力接続などの
        除外理由は結果の`skipped`から取得できる。編集可能な項目のうち
        1件でも範囲外なら全体を中止する。変更分は1回のUndoで戻せる。
        `linked_values`は同じシェイプに同時に設定する別の属性と絶対値。
        この値に揃えられない対象は除外する。省略時は指定した属性だけを変更する。
        """
        return ctrl_shp.set_values(
            *self._target_nodes(items),
            values=values,
            linked_values=linked_values,
            role=role,
        )

    def add_values(
        self,
        *items: str | Group,
        values: Mapping[str, int | float],
        linked_values: Mapping[str, ctrl_shp.AttributeValue] | None = None,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.AttributeEditResult:
        """指定した役割の各値に加算し、`linked_values`は絶対値で設定する。"""
        return ctrl_shp.add_values(
            *self._target_nodes(items),
            values=values,
            linked_values=linked_values,
            role=role,
        )

    def multiply_values(
        self,
        *items: str | Group,
        values: Mapping[str, int | float],
        linked_values: Mapping[str, ctrl_shp.AttributeValue] | None = None,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.AttributeEditResult:
        """指定した役割の現在値に、末端属性ごとに指定した倍率を掛ける。

        0倍と負の倍率も指定できる。編集可能な項目で結果が1件でも範囲外なら
        全体を中止する。整数属性の中間値は0から遠い方の整数に丸める。
        `linked_values`には倍率を掛けず、絶対値で設定する。
        """
        return ctrl_shp.multiply_values(
            *self._target_nodes(items),
            values=values,
            linked_values=linked_values,
            role=role,
        )

    def begin_value_drag_edit(
        self,
        *items: str | Group,
        names: Iterable[str],
        linked_values: Mapping[str, ctrl_shp.AttributeValue] | None = None,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.ValueDragEdit:
        """指定した役割の開始値を控え、段数や真偽値を仮反映する操作を作る。

        数値は `preview_steps()` に各属性の1段分の増分を渡し、列挙は段数だけを
        渡す。真偽値は `preview_bool(None)` で対象ごとの開始値に戻せる。
        `linked_values`は値が変化している間だけ、指定した絶対値を仮反映する。
        最後に `commit()` で差分を確定するか、`cancel()` で復元する。
        """
        return ctrl_shp.ValueDragEdit(
            *self._target_nodes(items),
            names=names,
            linked_values=linked_values,
            role=role,
        )

    def begin_scale_edit(
        self,
        *items: str | Group,
        names: Iterable[str],
        linked_values: Mapping[str, ctrl_shp.AttributeValue] | None = None,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.ValueScaleEdit:
        """指定した役割の開始値を控え、正の倍率で数値属性を仮反映する操作を作る。

        `preview()` で倍率を変え、`commit()` で最終値だけを1回のUndoに
        まとめる。確定しない場合は必ず `cancel()` で開始値に戻す。
        `linked_values`は倍率に含めず、値が変化している間だけ仮反映する。
        """
        return ctrl_shp.ValueScaleEdit(
            *self._target_nodes(items),
            names=names,
            linked_values=linked_values,
            role=role,
        )

    def divide_values(
        self,
        *items: str | Group,
        values: Mapping[str, int | float],
        linked_values: Mapping[str, ctrl_shp.AttributeValue] | None = None,
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.AttributeEditResult:
        """指定した役割の現在値を末端属性ごとの除数で割り、整数の商を四捨五入する。

        編集可能な属性の除数が0なら全体を中止し、`ZeroDivisionError`を送出する。
        `linked_values`は除算せず、絶対値で設定する。
        """
        return ctrl_shp.divide_values(
            *self._target_nodes(items),
            values=values,
            linked_values=linked_values,
            role=role,
        )

    def can_negate_values(
        self,
        *items: str | Group,
        names: Iterable[str],
        role: ctrl_shp.ShapeRole = "main",
    ) -> bool:
        """指定した役割に、正負反転で変更できる数値があるかを返す。"""
        return ctrl_shp.can_negate_values(
            *self._target_nodes(items), names=names, role=role
        )

    def negate_values(
        self,
        *items: str | Group,
        names: Iterable[str],
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.AttributeEditResult:
        """指定した役割の属性の正負を反転し、反転できない項目は`skipped`に返す。"""
        return ctrl_shp.negate_values(
            *self._target_nodes(items), names=names, role=role
        )

    def reset_values(
        self,
        *items: str | Group,
        names: Iterable[str] = (),
        groups: Iterable[str] = (),
        role: ctrl_shp.ShapeRole = "main",
    ) -> ctrl_shp.AttributeEditResult:
        """本体（`main`）またはフォーカス（`focus`）の属性を既定値に戻す。

        `items`の`Group`は対象のコントローラーをまとめたもの。
        `names`は末端属性名、`groups`は`Axis`などの属性グループ名で、
        それぞれ文字列か列を受け取る。両方を省略した場合は何も変更しない。
        """
        return ctrl_shp.reset_values(
            *self._target_nodes(items), names=names, groups=groups, role=role
        )

    def _selected(
        self, current: dict[str, Registration]
    ) -> Iterator[Registration]:
        """Maya選択から、照合済みの登録と実体が一致するものだけを返す。"""
        for node in _selected_transforms():
            entry = current.get(_absolute_name(node))
            if entry is not None and self._handles[entry].object() == node:
                yield entry

    def selected_names(self) -> tuple[str, ...]:
        """Maya選択と対象リグの登録の共通部分を選択順で返す。"""
        return tuple(
            row.name.rpartition(":")[2]
            for row in self._selected(self._registered())
        )

    def select_controllers(self, *items: str | Group) -> None:
        """有効な指定項目でMayaの選択を置き換える。空なら選択を解除する。"""
        self.select_with_paths(*items)

    def select_with_paths(self, *items: str | Group) -> tuple[str, ...]:
        """選択を反映し、他の選択通知との照合用にMayaへ渡したパスを返す。"""
        selection = om.MSelectionList()
        for node in self._target_nodes(items):
            selection.add(om.MDagPath.getAPathTo(node))

        # 行の選択変更とクリックが続いても同じ操作をUndoに重複させない
        active = om.MGlobal.getActiveSelectionList()
        requested = tuple(selection.getSelectionStrings())
        if requested != tuple(active.getSelectionStrings()):
            om.MGlobal.selectCommand(selection)
        return requested
