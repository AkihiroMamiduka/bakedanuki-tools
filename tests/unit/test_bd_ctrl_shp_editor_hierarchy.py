# coding: utf-8
"""Mayaに依存しないグループと登録の配置規則を検証する。"""

import pytest

from bd_tools.bd_ctrl_shp_editor._hierarchy import (
    Hierarchy,
    Registration,
)


def test_empty_groups_and_sibling_names() -> None:
    """選択なしの作成と空の子の作成を区別し、親ごとに初期名を決める。"""
    tree = Hierarchy()
    first = tree.group((), None)
    second = tree.create(None, None)
    child = tree.create(None, first)
    assert first.name == child.name == "Group"
    assert second.name == "Group1"
    assert tree.children() == (first, second)
    assert tree.children(first) == (child,)
    assert tree.children(child) == ()

    # 不正な名前で既存のグループや順番を変えない
    with pytest.raises(ValueError):
        tree.create("", first)
    with pytest.raises(ValueError):
        first.rename("   ")
    with pytest.raises(ValueError):
        first.rename(second.name)
    assert first.name == "Group"
    assert tree.children(first) == (child,)


def test_group_across_branches_then_ungroup_nested_parents() -> None:
    """共通の親の先頭対象の枝に挿入し、解除では指定した階層だけを外す。"""
    tree = Hierarchy()
    arm = tree.create("Arm", None)
    root = Registration("root")
    tree.append((root,), arm)
    left = tree.create("L", arm)
    right = tree.create("R", arm)
    elbow = Registration("elbow")
    wrist = Registration("wrist")
    hand = Registration("hand")
    tree.append((elbow, wrist), left)
    tree.append((hand,), right)

    # 選択順が逆でもツリーの順にまとめ、親と同時に選んだ子は元の位置に残す
    mixed = tree.group((right, hand, elbow), "Mixed")
    assert tree.children(arm) == (root, mixed, left)
    assert tree.children(mixed) == (elbow, right)
    assert tree.children(right) == (hand,)
    assert tree.children(left) == (wrist,)

    # 単独のグループにも親を作り、入れ子の親だけを一度に解除する
    wrapper = tree.group((mixed,), None)
    assert tree.children(wrapper) == (mixed,)
    tree.ungroup((arm, wrapper, mixed))
    assert tree.children() == (root, elbow, right, left)
    assert tuple(tree.registrations()) == (root, elbow, hand, wrist)
    with pytest.raises(ValueError):
        tree.create("Child", mixed)


def test_move_uses_remaining_siblings_and_preserves_tree_order() -> None:
    """対象を外した後の位置へ、親子の重複を除いて元の順番で移す。"""
    tree = Hierarchy()
    root = Registration("root")
    foot = Registration("foot")
    head = Registration("head")
    hand = Registration("hand")
    tree.append((root, foot))
    arm = tree.create("Arm", None)
    tree.append((hand,), arm)
    tree.append((head,))

    # rootとArmを除いたfootとheadの間に挿入する
    tree.move((hand, arm, root, root), None, 1)
    assert tree.children() == (foot, root, arm, head)
    assert tree.children(arm) == (hand,)
    tree.move((head, foot), arm, None)
    assert tree.children() == (root, arm)
    assert tree.children(arm) == (hand, foot, head)


def test_invalid_edits_preserve_all_branches() -> None:
    """循環、移動後の範囲外、グループ名衝突による部分的な変更を防ぐ。"""
    tree = Hierarchy()
    left = tree.create("L", None)
    right = tree.create("R", None)
    left_fk = tree.create("FK", left)
    right_fk = tree.create("FK", right)
    hand = Registration("hand")
    tree.append((hand,), left)

    # 同一階層の挿入先は移動するhandを除いた後に検証する
    for index in (-1, 2):
        with pytest.raises(ValueError):
            tree.move((hand,), left, index)
    for target in (left, left_fk):
        with pytest.raises(ValueError):
            tree.move((left,), target, None)

    # 名前の衝突箇所が移動先、新しい親、解除後の最上位のいずれでも元を保つ
    with pytest.raises(ValueError):
        tree.move((hand, left_fk), right, 0)
    with pytest.raises(ValueError):
        tree.group((left_fk, right_fk), "Both")
    with pytest.raises(ValueError):
        tree.ungroup((left, right))
    with pytest.raises(ValueError):
        tree.ungroup((left, Hierarchy().create("R", None)))
    assert tree.children() == (left, right)
    assert tree.children(left) == (left_fk, hand)
    assert tree.children(right) == (right_fk,)
    assert tree.children(left_fk) == tree.children(right_fk) == ()
