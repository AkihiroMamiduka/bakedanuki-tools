# coding: utf-8
"""属性グループの開閉と方式の切り替えで選択時と再表示時の負荷を分ける。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from _stage4_profile import Recorder
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow

__all__ = ["exercise_visibility"]


def exercise_visibility(
    panel: CtrlShpEditorWindow,
    nodes: Sequence[str],
    counts: Sequence[int],
    meter: Recorder,
    flush: Callable[[], None],
) -> dict[str, object]:
    """選択変更を反復し、隠れた属性への外部変更と再表示を別区間で確かめる。"""
    from maya import cmds

    shape = panel.shape_attributes
    draw = panel.draw_attributes
    folded = ("Axis", "Offset")

    def plug(node: str, name: str) -> str:
        """専用シーンでコントローラーに対応する本体の属性を返す。"""
        return f"{node}BDMainShape.{name}"

    def alternate(key: str, count: int, attr: str) -> None:
        """末尾の代表を交互に変え、毎回の選択順と代表値を照合する。"""
        tab = shape if attr == "offset1P" else draw
        sets = (nodes[:count], nodes[1 : count + 1])
        for targets, value in zip(sets, (0.25, 0.75), strict=True):
            cmds.setAttr(plug(targets[-1], attr), value)
        flush()
        for index in meter.trials:
            targets = sets[index % 2]
            meter.step(
                f"{key}_{count}", partial(cmds.select, targets, replace=True)
            )
            assert panel.selected_controllers() == tuple(targets)
            row = tab.rows[attr]
            assert row.isVisible()
            assert row.editor.spin_box.value() == cmds.getAttr(
                plug(targets[-1], attr)
            )

    # 全59行を表示するため、代表になる本体だけ3機能をON、Partを両端にする
    switches = ("fin", "part", "wide")
    representatives = [
        node for count in counts for node in nodes[count - 1 : count + 1]
    ]
    for node in representatives:
        for switch in switches:
            cmds.setAttr(plug(node, switch), True)
        cmds.setAttr(plug(node, "partType"), 1)
    assert all(group.is_expanded() for group in shape.groups.values())
    for count in counts:
        alternate("expanded_select", count, "offset1P")
        assert sum(row.isVisible() for row in shape.rows.values()) == 59
    for name, group in shape.groups.items():
        group.set_expanded(name in folded)
    for count in counts:
        alternate("folded_select", count, "offset1P")

    # 折りたたみ中の値変更は計測外で行い、Transformだけを再展開する
    cmds.select(nodes[0], replace=True)
    flush()
    transform = shape.groups["Transform"]
    for index in meter.trials:
        value = 1.25 + index * 0.25
        cmds.setAttr(plug(nodes[0], "geoScaleX"), value)
        flush()
        meter.step("expand_transform", partial(transform.set_expanded, True))
        row = shape.rows["geoScaleX"]
        assert row.isVisible() and row.editor.spin_box.value() == value
        transform.set_expanded(False)
        flush()

    # 全展開で3機能をOFFにし、旧版の無効行と新版の非表示行を同じ条件で除く
    for node in representatives:
        for switch in switches:
            cmds.setAttr(plug(node, switch), False)
    shape.groups["Axis"].expand_all()
    flush()
    for count in counts:
        alternate("off_select", count, "offset1P")
        assert (
            sum(
                row.isVisible() and row.isEnabled()
                for row in shape.rows.values()
            )
            == 46
        )

    # PartのOFF中に方式と倍率を変更し、ONに戻す操作だけを計測する
    node = nodes[0]
    cmds.select(node, replace=True)
    flush()
    set_part = partial(cmds.setAttr, plug(node, "part"))
    for kind, (label, key, attr) in enumerate(
        (
            ("AtEnd", "part_on_at_end", "partSize"),
            ("AtEnds", "part_on_at_ends", "partMainSize"),
        )
    ):
        cmds.setAttr(plug(node, "partType"), kind)
        for index in meter.trials:
            value = 1.25 + index * 0.25
            cmds.setAttr(plug(node, attr), value)
            flush()
            meter.step(key, partial(set_part, True))
            assert shape.rows["partType"].editor.currentText() == label
            for name in ("partMainSize", "partSubSize"):
                assert shape.rows[name].isVisible() == bool(kind)
            row = shape.rows[attr]
            assert row.isVisible() and row.isEnabled()
            assert row.editor.spin_box.value() == value
            set_part(False)
            flush()

    # 描画タブで線専用の3行を隠し、同じ選択操作と方式変更による再表示を測る
    panel.tabs.setCurrentIndex(1)
    flush()
    for style, key in enumerate(("line_select", "fill_select")):
        for node in nodes[:2]:
            cmds.setAttr(plug(node, "drawStyle"), style)
        alternate(key, 1, "transparency")
        for name in ("rateTmp", "invertTmp", "drawWidth"):
            line = draw.rows.get(name)
            assert (line is not None and line.isVisible()) == (style == 0)

    node = panel.selected_controllers()[-1]
    set_style = partial(cmds.setAttr, plug(node, "drawStyle"))
    for index in meter.trials:
        value = 1.25 + index * 0.25
        cmds.setAttr(plug(node, "drawWidth"), value)
        flush()
        meter.step("fill_to_line", partial(set_style, 0))
        row = draw.rows["drawWidth"]
        assert row.isVisible() and row.editor.spin_box.value() == value
        set_style(1)
        flush()

    return {
        "registered": [len(nodes)],
        "expanded_switches_on": switches,
        "off_switches": switches,
        "part_type": "AtEnds",
        "part_on": {"AtEnd": "partSize", "AtEnds": "partMainSize"},
        "folded_expanded_groups": folded,
        "reopen": ["Transform", "geoScaleX"],
        "draw": ["Line", "Fill", "transparency", "drawWidth"],
    }
