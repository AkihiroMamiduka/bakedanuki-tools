# coding: utf-8
"""MayaやQtに依存せず、コントローラーとグループの登録行を検索する。"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Literal, TypeAlias

from ._hierarchy import ControllerEntry, Group

__all__ = ["SearchTarget", "matching_items"]

SearchTarget: TypeAlias = Literal["all", "controller", "group"]


def _search_terms(query: object) -> tuple[str, ...]:
    """空白の種類と英字の大小を区別せずに検索語を取り出す。"""
    if not isinstance(query, str):
        raise TypeError("検索文字列を指定してください")
    return tuple(query.casefold().split())


def _unmatched(terms: tuple[str, ...], name: str) -> tuple[str, ...]:
    """指定した名前でまだ一致しなかった語だけを返す。"""
    folded = name.casefold()
    return tuple(term for term in terms if term not in folded)


def matching_items(
    rows: Iterable[tuple[Group | None, Group | ControllerEntry]],
    query: str,
    *,
    target: SearchTarget = "all",
    include_missing: bool = False,
) -> Iterator[Group | ControllerEntry]:
    """親から子の順で行を照合し、条件に一致した項目だけを元の順に返す。

    空白だけなら全件を返す。表示のためだけに必要な祖先は結果に加えない。
    """
    if target not in ("all", "controller", "group"):
        raise ValueError(f"未対応の検索対象です: {target}")
    terms = _search_terms(query)
    remaining: dict[Group | None, tuple[str, ...]] = {None: terms}

    for parent, item in rows:
        if isinstance(item, ControllerEntry) and not (
            item.exists or include_missing
        ):
            continue
        if not terms:
            yield item
            continue

        # 部分木の検索では、範囲外の祖先も最初に一度だけ照合する
        pending = terms
        if target != "controller":
            if parent is not None and parent not in remaining:
                remaining[parent] = _unmatched(terms, parent.long_name)
            pending = remaining[parent]

        # ロングネームを行ごとに作らず、祖先で一致しなかった語を子に渡す
        if isinstance(item, Group):
            if target == "controller":
                continue
            name = item.name if parent is None else " / " + item.name
            remaining[item] = _unmatched(pending, name) if pending else ()
            if not remaining[item]:
                yield item
        elif not pending or (
            target != "group" and not _unmatched(pending, item.name)
        ):
            yield item
