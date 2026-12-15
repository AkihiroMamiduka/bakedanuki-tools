# coding: utf-8
"""Mayaに依存しないグループと登録の配置規則を検証する。"""

from typing import cast

import pytest

from bd_tools.bd_ctrl_shp_editor._hierarchy import (
    GroupMove,
    Hierarchy,
    MoveConflict,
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


def test_long_name_tracks_the_current_hierarchy() -> None:
    """ロングネームは改名、移動、グループ化、解除のたびに現在の階層を表す。"""
    tree = Hierarchy()
    arm = tree.create("Arm", None)
    left = tree.create("L", arm)
    hand = tree.create("Hand", left)
    assert arm.long_name == "Arm"
    assert hand.long_name == "Arm / L / Hand"

    # 祖先の名前や位置が変わっても同じグループを参照できる
    left.rename("左")
    assert hand.long_name == "Arm / 左 / Hand"
    tree.move((left,), None, 0)
    assert hand.long_name == "左 / Hand"
    wrapper = tree.group((arm, left), "Body")
    assert hand.long_name == "Body / 左 / Hand"
    tree.ungroup((wrapper, left))
    assert hand.long_name == "Hand"
    with pytest.raises(ValueError):
        _ = left.long_name


def test_empty_groups_include_empty_parents_in_tree_order() -> None:
    """登録を持つ枝を残し、空の兄弟と親だけを作成順に依存せずまとめて外す。"""
    tree = Hierarchy()
    arm = tree.create("Arm", None)
    leg = tree.create("Leg", None)
    other = tree.create("Other", None)
    foot = Registration("foot")
    tree.append((foot,), tree.create("L", leg))
    leg_r = tree.create("R", leg)
    arm_l = tree.create("L", arm)
    arm_r = tree.create("R", arm)

    # 親子をまとめて除いてもほかの枝とその登録はそのまま残す
    empty = tree.empty_groups()
    assert empty == (arm, arm_l, arm_r, leg_r, other)
    assert [item.long_name for item in empty] == [
        "Arm",
        "Arm / L",
        "Arm / R",
        "Leg / R",
        "Other",
    ]
    tree.ungroup(empty)
    assert tree.empty_groups() == ()
    assert tree.children() == (leg,)
    assert tuple(tree.registrations(leg)) == (foot,)


def test_empty_groups_at_great_depth() -> None:
    """深い階層も再帰上限に依存せず末端の登録と空グループを判定する。"""
    tree = Hierarchy()
    groups = [tree.create("Root", None)]
    for _ in range(1100):
        groups.append(tree.create("Child", groups[-1]))
    assert groups[-1].long_name == "Root" + " / Child" * 1100
    assert tree.empty_groups() == tuple(groups)
    tree.append((Registration("hand"),), groups[-1])
    assert tree.empty_groups() == ()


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


def test_move_preview_detects_unchanged_order() -> None:
    """親子の重複を除いた後の挿入位置で、移動による変化の有無を判定する。"""
    tree = Hierarchy()
    body = tree.create("Body", None)
    arm = tree.create("Arm", None)
    left = tree.create("L", arm)
    items = (left, arm, arm)

    same = tree.preview_move(items, None, 1)
    assert not same.would_change and not same.has_conflicts
    assert same.renames == same.merges == ()
    assert tree.preview_move(items, None, 0).would_change
    assert tree.children() == (body, arm)
    assert tree.children(arm) == (left,)


def test_move_rename_reserves_names_of_later_items() -> None:
    """同時に移動する別のグループの名前を奪わずに連番を付ける。"""
    tree = Hierarchy()
    source = tree.create("Source", None)
    target = tree.create("Target", None)
    arm = tree.create("Arm", source)
    left = tree.create("L", arm)
    arm1 = tree.create("Arm1", source)
    existing = tree.create("Arm", target)
    arm2 = tree.create("Arm2", target)
    items = (arm1, left, arm)

    # 事前確認も既定の衝突エラーも、元の名前・所属・順序を保つ
    preview = tree.preview_move(items, target, 1)
    assert preview.would_change and preview.has_conflicts
    (rename,) = preview.renames
    assert rename.source == "Source / Arm"
    assert rename.destination == "Target / Arm3"
    with pytest.raises(ValueError):
        tree.move(items, target, 1)
    assert tree.children(source) == (arm, arm1)
    assert tree.children(target) == (existing, arm2)
    assert left.long_name == "Source / Arm / L"

    # 事前確認時の記録を残し、同じインスタンスで移動後の名前を取得する
    tree.move(items, target, 1, conflict="rename")
    assert tree.children(source) == ()
    assert tree.children(target) == (existing, arm, arm1, arm2)
    assert arm.long_name == rename.destination
    assert arm1.name == "Arm1" and existing.name == "Arm"
    assert left.long_name == "Target / Arm3 / L"
    assert rename.source == "Source / Arm"


def test_move_merge_keeps_existing_groups_and_registration_order() -> None:
    """同名の枝だけを再帰的に統合し、既存の末尾へ登録と別名の枝を移す。"""
    tree = Hierarchy()
    source = tree.create("Source", None)
    target = tree.create("Target", None)
    arm = tree.create("Arm", source)
    left = tree.create("L", arm)
    right = tree.create("R", arm)
    leg = tree.create("Leg", source)
    target_arm = tree.create("Arm", target)
    target_left = tree.create("L", target_arm)
    existing = Registration("existing")
    missing = Registration("missing")
    wrist = Registration("wrist")
    hand = Registration("hand")
    tree.append((existing,), target_left)
    tree.append((missing, wrist), left)
    tree.append((hand,), arm)

    # 親の改名だけで済む場合と、親子とも統合する場合の対象を区別する
    items = (leg, left, arm)
    preview = tree.preview_move(items, target, 0)
    assert len(preview.renames) == 1
    assert [(row.source, row.destination) for row in preview.merges] == [
        ("Source / Arm", "Target / Arm"),
        ("Source / Arm / L", "Target / Arm / L"),
    ]
    assert tree.children(arm) == (left, right, hand)
    assert tree.children(target_left) == (existing,)

    # 統合先の位置を保ち、同名でないLegだけを指定した先頭に挿入する
    tree.move(items, target, 0, conflict="merge")
    assert tree.children(source) == ()
    assert tree.children(target) == (leg, target_arm)
    assert tree.children(target_arm) == (target_left, right, hand)
    assert tree.children(target_left) == (existing, missing, wrist)
    assert right.long_name == "Target / Arm / R"
    assert tuple(tree.registrations()) == (existing, missing, wrist, hand)
    for removed in (arm, left):
        with pytest.raises(ValueError):
            tree.children(removed)
    assert preview.merges[1].source == "Source / Arm / L"


@pytest.mark.parametrize("conflict", ("rename", "merge"))
def test_move_from_matching_branches_uses_tree_order(
    conflict: MoveConflict,
) -> None:
    """移動先に同名がなければ、指定順によらずツリー上で先の枝を残す。"""
    tree = Hierarchy()
    first = tree.create("Arm", tree.create("A", None))
    second = tree.create("Arm", tree.create("B", None))
    left = tree.create("L", first)
    other = tree.create("L", second)
    hand = Registration("hand")
    tree.append((hand,), other)
    target = tree.create("Target", None)
    items = (second, first)

    # 先の枝も同時に移動するので、統合先の表示には新しいロングネームを使う
    preview = tree.preview_move(items, target, None)
    assert preview.renames == (GroupMove("B / Arm", "Target / Arm1"),)
    assert preview.merges == (
        GroupMove("B / Arm", "Target / Arm"),
        GroupMove("B / Arm / L", "Target / Arm / L"),
    )
    with pytest.raises(ValueError):
        tree.move(items, target, None)
    assert tree.children(target) == ()
    assert first.long_name == "A / Arm" and second.long_name == "B / Arm"

    tree.move(items, target, None, conflict=conflict)
    assert first.long_name == "Target / Arm"
    if conflict == "rename":
        assert tree.children(target) == (first, second)
        assert second.long_name == "Target / Arm1"
        assert tree.children(other) == (hand,)
    else:
        assert tree.children(target) == (first,)
        assert tree.children(left) == (hand,)


def test_move_rechecks_multiple_conflicts_after_preview() -> None:
    """確認後に移動先が変わっても、最新の空き名を使い、確認済みの表示名は保つ。"""
    tree = Hierarchy()
    source = tree.create("Source", None)
    arm = tree.create("Arm", source)
    leg = tree.create("Leg", source)
    tree.create("Arm", None)
    tree.create("Leg", None)

    preview = tree.preview_move((leg, arm), None, None)
    assert preview.renames == (
        GroupMove("Source / Arm", "Arm1"),
        GroupMove("Source / Leg", "Leg1"),
    )
    assert preview.merges == (
        GroupMove("Source / Arm", "Arm"),
        GroupMove("Source / Leg", "Leg"),
    )

    # 確認後に使われたArm1は避け、移動元だけにあるLeg1は候補にできる
    tree.create("Arm1", None)
    remaining = tree.create("Leg1", source)
    tree.move((leg, arm), None, None, conflict="rename")
    assert tree.children(source) == (remaining,)
    assert tree.children()[-2:] == (arm, leg)
    assert (arm.long_name, leg.long_name) == ("Arm2", "Leg1")
    assert preview.renames[0].destination == "Arm1"


def test_move_prefers_target_even_if_also_reordering_it() -> None:
    """移動先のグループ自身も選択したときは、ツリー順より元の所属を優先する。"""
    tree = Hierarchy()
    source = tree.create("Arm", tree.create("Source", None))
    target = tree.create("Target", None)
    leg = tree.create("Leg", target)
    arm = tree.create("Arm", target)

    preview = tree.preview_move((source, arm), target, 0)
    assert preview.merges == (GroupMove("Source / Arm", "Target / Arm"),)
    tree.move((source, arm), target, 0, conflict="merge")
    assert tree.children(target) == (arm, leg)


def test_move_merge_at_great_depth() -> None:
    """深い同名の枝も再帰上限に依存せずに事前確認し、末端まで統合する。"""
    tree = Hierarchy()
    source = tree.create("Source", None)
    target = tree.create("Target", None)
    arm = tree.create("Arm", source)
    tip = arm
    destination = tree.create("Arm", target)
    for _ in range(1100):
        tip = tree.create("X", tip)
        destination = tree.create("X", destination)
    hand = Registration("hand")
    tree.append((hand,), tip)

    preview = tree.preview_move((arm,), target, None)
    assert len(preview.merges) == 1101
    assert preview.merges[-1].destination == destination.long_name
    tree.move((arm,), target, None, conflict="merge")
    assert tree.children(destination) == (hand,)
    assert tuple(tree.registrations()) == (hand,)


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
            tree.preview_move((hand,), left, index)
        with pytest.raises(ValueError):
            tree.move((hand,), left, index)
    for target in (left, left_fk):
        with pytest.raises(ValueError):
            tree.preview_move((left,), target, None)
        with pytest.raises(ValueError):
            tree.move((left,), target, None)

    # 名前の衝突を解消する指定でも、挿入位置や移動先が不正なら中止する
    with pytest.raises(ValueError):
        tree.move((hand, left_fk), right, 2, conflict="rename")
    with pytest.raises(ValueError):
        tree.move((right_fk, left), left_fk, None, conflict="merge")
    with pytest.raises(ValueError):
        tree.move((hand,), right, None, conflict=cast(MoveConflict, "invalid"))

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
    assert left_fk.long_name == "L / FK"
    assert right_fk.long_name == "R / FK"
