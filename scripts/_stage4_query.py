# coding: utf-8
"""共通の選択件数と代表変更の有無を変えて形状の照会負荷を測る。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from scripts._stage4_profile import Recorder

__all__ = ["exercise_query"]

# 登録番号は1番から始め、両端を含む範囲を選択順に並べる
_Order = tuple[tuple[int, int], ...]


def _orders(size: int) -> dict[str, tuple[_Order, _Order]]:
    """追加・解除・入れ替えで、同じ選択元から代表固定と変更を分ける。"""
    single = ((1, 1),)
    base = ((1, size),)
    extra = (size + 1, size + 1)
    return {
        "select_1": (single, ((2, 2),)),
        f"start_{size}": (single, base),
        "add_same": (base, (extra, (1, size))),
        "add_change": (base, ((1, size + 1),)),
        "remove_same": (base, ((2, size),)),
        "remove_change": (base, ((1, size - 1),)),
        "swap_same": (base, (extra, (2, size))),
        "swap_change": (base, ((2, size + 1),)),
        "swap_all": (base, ((size + 1, 2 * size),)),
    }


def exercise_query(
    panel: CtrlShpEditorWindow,
    nodes: Sequence[str],
    meter: Recorder,
    flush: Callable[[], None],
) -> dict[str, object]:
    """毎回同じ向きに選択を切り替え、計測外で前後の対象と表示を照合する。"""
    from bd_util.ui import qt
    from maya import cmds
    from maya.api import OpenMaya as om

    def targets(order: _Order) -> tuple[str, ...]:
        """記録する範囲から実際に選択するノード列を作る。"""
        return tuple(
            name for start, end in order for name in nodes[start - 1 : end]
        )

    size, remainder = divmod(len(nodes), 2)
    if size < 3 or remainder:
        raise ValueError("3件以上の同数の組を2つ用意してください")
    orders = _orders(size)
    shape = panel.shape_attributes
    combo = panel.shape_combo
    assert panel.tabs.currentIndex() == 0
    assert all(group.is_expanded() for group in shape.groups.values())

    # 各代表に異なる値を与え、選択順だけでなく属性欄の追従も確認する
    last = sorted({order[-1][1] for pair in orders.values() for order in pair})
    cubes = om.MSelectionList()
    values: dict[str, tuple[int, float]] = {}
    for index, number in enumerate(last):
        node = nodes[number - 1]
        cube = node + "BDMainShape"
        cubes.add(cube)
        value = (index + 1) / 8
        values[node] = (index, value)
        cmds.setAttr(cube + ".offset1P", value)
    flush()

    def check(names: tuple[str, ...]) -> None:
        """Mayaとツリーの順序、代表の本体、属性値、全候補の可否を照合する。"""
        assert tuple(cmds.ls(selection=True)) == names
        assert panel.selected_controllers() == shape.controller_names == names
        index, value = values[names[-1]]
        handle = shape.representative
        assert handle is not None and handle.isValid()
        assert handle.object() == cubes.getDependNode(index)
        assert shape.rows["offset1P"].editor.spin_box.value() == value
        assert sum(row.isVisible() for row in shape.rows.values()) == 46
        assert combo.isEnabled() and combo.currentText() == "Cube"
        model = cast(qt.QStandardItemModel, combo.model())
        assert combo.itemText(0) == "None"
        assert all(model.item(i).isEnabled() for i in range(combo.count()))

    selection: dict[str, object] = {}
    for key, (source, destination) in orders.items():
        before, after = targets(source), targets(destination)
        selection[key] = {
            "before": source,
            "after": destination,
            "common": len(set(before).intersection(after)),
            "representative_changed": before[-1] != after[-1],
        }
        select = partial(cmds.select, after, replace=True)
        for _ in meter.trials:
            # 逆向きに戻す時間を混ぜず、最初の2回も同じ条件で操作する
            cmds.select(before, replace=True)
            flush()
            check(before)
            meter.step(key, select)
            check(after)
    return selection
