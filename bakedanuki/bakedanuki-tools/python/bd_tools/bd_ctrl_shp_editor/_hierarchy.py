# coding: utf-8
"""1つのリグのグループとコントローラーの所属・表示順を管理する。"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field

__all__ = ["Group", "Hierarchy", "Registration"]


@dataclass(eq=False, slots=True)
class Group:
    """改名・移動後も同じインスタンスで識別するグループ。"""

    _name: str
    _owner: Hierarchy = field(repr=False)

    def __repr__(self) -> str:
        """スクリプトから階層を確認できるように現在の名前を表示する。"""
        return f"Group(name={self.name!r})"

    @property
    def name(self) -> str:
        """現在のグループ名を返す。"""
        return self._name

    @property
    def long_name(self) -> str:
        """現在の最上位から自身までのグループ名を「 / 」でつないで返す。"""
        return self._owner.long_name(self)

    def rename(self, name: str) -> None:
        """所属先で名前を検証し、同じグループのまま改名する。"""
        self._owner.check_rename(self, name)
        self._name = name


@dataclass(eq=False, slots=True)
class Registration:
    """改名や欠損にかかわらずツリー内で位置を保つコントローラーの登録。"""

    name: str
    key: object = field(default_factory=object, init=False, repr=False)
    positions: dict[Hierarchy, tuple[Group | None, int]] = field(
        default_factory=dict["Hierarchy", tuple[Group | None, int]],
        init=False,
        repr=False,
    )


_Item = Registration | Group
_Children = dict[Group | None, list[_Item]]


def _check_siblings(items: Iterable[_Item]) -> None:
    """同じ親の直下でグループ名が重複する操作を拒否する。"""
    names: set[str] = set()
    for item in items:
        if isinstance(item, Group):
            if item.name in names:
                raise ValueError(f"同名のグループがあります: {item.name}")
            names.add(item.name)


def _check_name(name: str) -> None:
    """空の名前を拒否する。"""
    if not name.strip():
        raise ValueError("グループ名を入力してください")


def _group_name(name: str | None, siblings: Iterable[_Item]) -> str:
    """未指定なら兄弟と重複しない初期名を採番する。"""
    if name is not None:
        _check_name(name)
        return name

    used = {item.name for item in siblings if isinstance(item, Group)}
    number = 0
    while True:
        candidate = f"Group{number}" if number else "Group"
        if candidate not in used:
            return candidate
        number += 1


class Hierarchy:
    """親ごとに直下の項目を順番に保持する。最上位の親はNoneとする。"""

    def __init__(self) -> None:
        """最上位だけを用意する。"""
        self._children: _Children = {None: []}
        self._group_parents: dict[Group, Group | None] = {}

    def _replace_groups(self, updated: _Children) -> None:
        """検証済みの階層と、ロングネーム取得用の親の対応を同時に更新する。"""
        self._children = updated
        self._group_parents = {
            row: parent
            for parent, rows in updated.items()
            for row in rows
            if isinstance(row, Group)
        }

    def validate(self, group: object) -> None:
        """他のリグや解除済みのグループを使った操作を拒否する。"""
        if not isinstance(group, Group) or group not in self._children:
            raise ValueError("現在のリグに所属していないグループです")

    def children(self, parent: Group | None = None) -> tuple[_Item, ...]:
        """指定した親の直下を表示順に返す。"""
        if parent is not None:
            self.validate(parent)
        return tuple(self._children[parent])

    def long_name(self, group: Group) -> str:
        """各グループの直上の親をたどり、改名や移動を反映した表示名を返す。"""
        self.validate(group)
        names = [group.name]
        parent = self._group_parents[group]
        while parent is not None:
            names.append(parent.name)
            parent = self._group_parents[parent]
        return " / ".join(reversed(names))

    def append(
        self, entries: Iterable[Registration], parent: Group | None = None
    ) -> None:
        """新しい登録を指定された親の末尾に追加する。"""
        if parent is not None:
            self.validate(parent)
        self._children[parent].extend(entries)

    def _without(self, removed: set[_Item]) -> _Children:
        """一括操作の検証用に、対象項目を取り外した仮の並びを返す。"""
        return {
            parent: [row for row in rows if row not in removed]
            for parent, rows in self._children.items()
        }

    def remove(self, entries: Iterable[Registration]) -> None:
        """グループを残したまま指定された登録を外す。"""
        self._children = self._without(set(entries))

    def detach(self, entries: set[Registration]) -> None:
        """別リグに移る登録の元の位置を、一括改名で順番がずれる前に記録する。"""
        for parent, rows in self._children.items():
            for index, row in enumerate(rows):
                if isinstance(row, Registration) and row in entries:
                    row.positions[self] = (parent, index)
        self.remove(entries)

    def restore(self, entries: Iterable[Registration]) -> None:
        """戻ってきた登録を元の位置に復元し、初めての登録は最上位に置く。"""
        returning: list[tuple[int, Group | None, Registration]] = []
        additions: list[Registration] = []
        for entry in entries:
            previous = entry.positions.pop(self, None)
            if previous is None or previous[0] not in self._children:
                additions.append(entry)
            else:
                parent, index = previous
                returning.append((index, parent, entry))

        # 元の位置が若い順に戻してから新しい登録を追加する
        for index, parent, entry in sorted(returning, key=lambda row: row[0]):
            self._children[parent].insert(index, entry)
        self.append(additions)

    def _walk(self, parent: Group | None, stop: set[_Item]) -> Iterator[_Item]:
        """ツリー順にたどり、移動対象のグループでは子孫をまとめて飛ばす。"""
        stack = list(reversed(self._children[parent]))
        while stack:
            row = stack.pop()
            yield row
            if isinstance(row, Group) and row not in stop:
                stack.extend(reversed(self._children[row]))

    def registrations(
        self, parent: Group | None = None
    ) -> Iterator[Registration]:
        """配下のコントローラーをグループの深さにかかわらず順に返す。"""
        if parent is not None:
            self.validate(parent)
        for row in self._walk(parent, set()):
            if isinstance(row, Registration):
                yield row

    def empty_groups(self) -> tuple[Group, ...]:
        """子孫に登録がないグループを、空の親も含めてツリー順に返す。"""
        groups = [
            row for row in self._walk(None, set()) if isinstance(row, Group)
        ]
        # 子から判定し、欠損を含めて登録が1つでもある枝は残す
        empty: set[Group] = set()
        for group in reversed(groups):
            if all(
                isinstance(row, Group) and row in empty
                for row in self._children[group]
            ):
                empty.add(group)
        return tuple(group for group in groups if group in empty)

    def create(self, name: str | None, parent: Group | None) -> Group:
        """空のグループを末尾に追加する。"""
        siblings = self.children(parent)
        group = Group(_group_name(name, siblings), self)
        _check_siblings((*siblings, group))
        self._children[parent].append(group)
        self._children[group] = []
        self._group_parents[group] = parent
        return group

    def _parents(self) -> dict[_Item, Group | None]:
        """現在の各項目から直上の親を引けるようにする。"""
        return {
            row: parent
            for parent, rows in self._children.items()
            for row in rows
        }

    def check_rename(self, group: Group, name: str) -> None:
        """改名先が空欄や同じ親の別グループの名前でないことを確認する。"""
        self.validate(group)
        _check_name(name)
        siblings = self._children[self._group_parents[group]]
        if any(
            isinstance(row, Group) and row is not group and row.name == name
            for row in siblings
        ):
            raise ValueError(f"同名のグループがあります: {name}")

    def _roots(self, items: set[_Item]) -> list[_Item]:
        """重複選択した子孫を除き、対象の枝をツリー上の順番に並べる。"""
        return [row for row in self._walk(None, items) if row in items]

    def group(self, items: Iterable[_Item], name: str | None) -> Group:
        """選択した枝を最も近い共通の親の下に順番を保ってまとめる。"""
        roots = self._roots(set(items))
        if not roots:
            return self.create(name, None)

        # 先頭の枝から共通の親まで上がり、その枝の位置に挿入する
        parents = self._parents()
        anchor = roots[0]
        for row in roots[1:]:
            ancestors: set[Group | None] = {None}
            parent = parents[row]
            while parent is not None:
                ancestors.add(parent)
                parent = parents[parent]
            while (branch := parents[anchor]) is not None:
                if branch in ancestors:
                    break
                anchor = branch
        parent = parents[anchor]
        siblings = self._children[parent]
        index = siblings.index(anchor)

        # まとめた子同士と、移動後に残る兄弟の両方を確認してから確定する
        _check_siblings(roots)
        group = Group(_group_name(name, siblings), self)
        updated = self._without(set(roots))
        updated[parent].insert(index, group)
        _check_siblings(updated[parent])
        updated[group] = roots
        self._replace_groups(updated)
        return group

    def move(
        self,
        items: Iterable[_Item],
        parent: Group | None,
        index: int | None,
    ) -> None:
        """移動する枝を外した後の挿入位置に一括で移す。"""
        selected = set(items)
        if parent is not None:
            self.validate(parent)
            target: Group | None = parent
            while target is not None:
                if target in selected:
                    raise ValueError("自身や子孫には移動できません")
                target = self._group_parents[target]

        # 移動先での位置と名前を検証し、失敗した場合は元の階層を維持する
        roots = self._roots(selected)
        updated = self._without(set(roots))
        rows = updated[parent]
        position = len(rows) if index is None else index
        if not 0 <= position <= len(rows):
            raise ValueError(f"挿入位置が範囲外です: {position}")
        rows[position:position] = roots
        _check_siblings(rows)
        self._replace_groups(updated)

    def ungroup(self, groups: Iterable[Group]) -> None:
        """指定グループだけを取り除き、子の順序と未指定の階層を保つ。"""
        removed = set(groups)
        for group in removed:
            self.validate(group)

        # 親子を同時に解除した場合も、最終状態での名前衝突を検証する
        updated: _Children = {}
        for parent, rows in self._children.items():
            if parent in removed:
                continue
            promoted: list[_Item] = []
            stack = list(reversed(rows))
            while stack:
                row = stack.pop()
                if isinstance(row, Group) and row in removed:
                    stack.extend(reversed(self._children[row]))
                else:
                    promoted.append(row)
            _check_siblings(promoted)
            updated[parent] = promoted
        self._replace_groups(updated)
