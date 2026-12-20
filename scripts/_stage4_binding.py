# coding: utf-8
"""通常版Cubeの代表だけを変える選択と、代表を維持する選択を比較する。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from scripts._stage4_profile import Recorder

__all__ = ["exercise_binding"]


def exercise_binding(
    panel: CtrlShpEditorWindow,
    nodes: Sequence[str],
    meter: Recorder,
    flush: Callable[[], None],
) -> dict[str, object]:
    """選択後に代表と表示を照合し、計測した3組の選択順と行数を返す。"""
    from maya import cmds
    from maya.api import OpenMaya as om

    shape = panel.shape_attributes
    assert panel.tabs.currentIndex() == 0
    assert all(group.is_expanded() for group in shape.groups.values())
    orders = {
        "select_1": ((0,), (1,)),
        "same_2": ((0, 2), (1, 2)),
        "change_2": ((0, 1), (0, 2)),
    }

    # 異なる値を設定し、末尾が変わっても前の値のままなら検出する
    switches = ("fin", "part", "wide")
    values = (0.25, 0.5, 0.75)
    cubes = om.MSelectionList()
    for node, value in zip(nodes[:3], values, strict=True):
        cube = node + "BDMainShape"
        cubes.add(cube)
        assert not any(cmds.getAttr(f"{cube}.{key}") for key in switches)
        cmds.setAttr(cube + ".offset1P", value)
    flush()

    for key, pair in orders.items():
        choices = [tuple(nodes[i] for i in indices) for indices in pair]
        # 最初の試行も規定の組から切り替え、行の初回生成を含めない
        cmds.select(choices[1], replace=True)
        flush()
        for index in meter.trials:
            targets = choices[index % 2]
            meter.step(key, partial(cmds.select, targets, replace=True))

            # 選択順、代表本体、表示中の接続、入力欄を計測区間の外で検証する
            assert tuple(cmds.ls(selection=True)) == targets
            assert panel.selected_controllers() == targets
            assert shape.controller_names == targets
            last = pair[index % 2][-1]
            handle = shape.representative
            assert handle is not None and handle.isValid()
            assert handle.object() == cubes.getDependNode(last)
            assert sum(row.isVisible() for row in shape.rows.values()) == 46
            assert (
                sum(not row.binding.is_disposed for row in shape.rows.values())
                == 46
            )
            spin = shape.rows["offset1P"].editor.spin_box
            assert spin.value() == values[last]
    return {"order": orders, "rows": 46, "off": switches, "values": values}
