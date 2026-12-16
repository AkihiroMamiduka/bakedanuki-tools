# coding: utf-8
"""シーン照合後の登録行だけでコントローラーとグループの検索条件を検証する。"""

from typing import cast

import pytest

from bd_tools.bd_ctrl_shp_editor import ControllerEntry, Group, SearchTarget
from bd_tools.bd_ctrl_shp_editor._hierarchy import Hierarchy
from bd_tools.bd_ctrl_shp_editor._search import matching_items


def test_all_terms_can_span_ancestors_and_controller_name() -> None:
    """語順、大小文字、空白の違いを吸収し、別の枝に検索語を持ち越さない。"""
    tree = Hierarchy()
    arm = tree.create("Upper Arm", None)
    left = tree.create("Left", arm)
    right = tree.create("Right", arm)
    hand = ControllerEntry("L_hand_ctrl", True)
    rows = (
        (None, arm),
        (arm, left),
        (left, hand),
        (left, ControllerEntry("L_elbow_ctrl", True)),
        (arm, right),
        (right, ControllerEntry("R_hand_ctrl", True)),
        (None, ControllerEntry("Left_hand_ctrl", True)),
    )
    query = " hand\tLEF　 aRm  "
    assert tuple(matching_items(rows, query)) == (hand,)
    assert tuple(matching_items(rows, query, target="controller")) == ()
    assert tuple(matching_items(rows, query, target="group")) == ()
    assert tuple(matching_items(rows, "HAND l_", target="controller")) == (
        hand,
    )
    assert tuple(matching_items(rows, "arm *")) == ()


def test_matching_group_includes_descendants_and_empty_groups() -> None:
    """グループのロングネームに一致した枝だけを空グループも含めて返す。"""
    tree = Hierarchy()
    root = tree.create("Body", None)
    arm = tree.create("Arm", root)
    empty = tree.create("空", arm)
    hand = ControllerEntry("hand", True)
    rows = ((None, root), (root, arm), (arm, empty), (arm, hand))
    assert tuple(matching_items(rows, "arm")) == (arm, empty, hand)
    assert tuple(matching_items(rows, "arm", target="group")) == (
        arm,
        empty,
        hand,
    )
    assert tuple(matching_items(rows, "arm", target="controller")) == ()
    assert tuple(matching_items(rows, "空 / body")) == (empty,)
    assert tuple(matching_items(rows, "hand", target="group")) == ()

    # 親自身を含まない入力でも、その上の祖先まで検索に使う
    assert tuple(matching_items(rows[2:], "body arm")) == (empty, hand)


def test_empty_query_and_missing_entries() -> None:
    """空欄では検索対象を問わず全件を返し、欠損行だけを指定に応じて除外する。"""
    group = Hierarchy().create("Straße", None)
    missing = ControllerEntry("hand", False)
    live = ControllerEntry("foot", True)
    rows = ((None, group), (group, missing), (None, live))
    targets: tuple[SearchTarget, ...] = ("all", "controller", "group")
    for target in targets:
        assert tuple(matching_items(rows, "", target=target)) == (group, live)
        assert tuple(
            matching_items(rows, "　 \t", target=target, include_missing=True)
        ) == (group, missing, live)
    assert tuple(matching_items(rows, "STRASSE")) == (group,)
    assert tuple(matching_items(rows, "hand")) == ()
    assert tuple(
        matching_items(rows, "STRASSE hand", include_missing=True)
    ) == (missing,)


def test_deep_group_search() -> None:
    """再帰上限より深い枝でも祖先と末端の検索語を組み合わせられる。"""
    tree = Hierarchy()
    parent = tree.create("Top", None)
    rows: list[tuple[Group | None, Group | ControllerEntry]] = [(None, parent)]
    for _ in range(1100):
        child = tree.create("Sub", parent)
        rows.append((parent, child))
        parent = child
    tip = ControllerEntry("tip", True)
    rows.append((parent, tip))
    assert tuple(matching_items(iter(rows), "top tip")) == (tip,)


def test_invalid_search_arguments_on_empty_tree() -> None:
    """登録がない場合も不正な検索対象と検索文字列を拒否する。"""
    with pytest.raises(ValueError):
        tuple(matching_items((), "", target=cast(SearchTarget, "other")))
    with pytest.raises(TypeError):
        tuple(matching_items((), cast(str, None)))
