# coding: utf-8
"""同じCubeを選んだまま、タブの往復と非表示中の属性更新を計測する。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import partial
from typing import TYPE_CHECKING
from unittest.mock import patch

if TYPE_CHECKING:
    from _stage4_profile import Recorder
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow

__all__ = ["exercise_tabs", "tab_policy"]


@contextmanager
def tab_policy(policy: str, *, window: CtrlShpEditorWindow) -> Iterator[None]:
    """検証区間だけ、指定したウィンドウと同じ型の属性欄で監視方式を切り替える。"""
    if policy == "keep":
        yield
        return
    if policy != "release":
        raise ValueError(f"未対応のタブ監視方式です。{policy}")

    # 先行テストでreloadされても、検証中のウィンドウが使っているクラスを切り替える
    panel_type = type(window.shape_attributes)
    current = panel_type.sync

    def sync(panel, names, states, *, active):
        """離れたタブは行を残して監視を外し、再訪時は通常の接続を使う。"""
        if active:
            current(panel, names, states, active=True)
        elif panel.controller_names:
            panel.clear_selection()

    with patch.object(panel_type, "sync", sync):
        yield


def exercise_tabs(
    window: CtrlShpEditorWindow,
    node: str,
    meter: Recorder,
    flush: Callable[[], None],
    policy: str,
) -> dict[str, object]:
    """初回は一度だけ測り、再訪は同じ代表と展開状態で繰り返す。"""
    from maya import cmds

    shape = window.shape_attributes
    draw = window.draw_attributes
    color = window.color_attributes
    panels = (shape, draw, color)
    select_tab = window.tabs.setCurrentIndex
    path = node + "BDMainShape."
    offsets = tuple(f"offset{i}{sign}" for i in "123" for sign in "PN")
    folded = ("Axis", "Offset")

    def check(active: int, shape_count: int) -> None:
        """各タブの監視数と選択を、計測時間に含めず検査する。"""
        assert window.tabs.currentIndex() == active
        assert window.selected_controllers() == (node,)
        for index, count in enumerate((shape_count, 11, 6)):
            rows = panels[index].rows
            watched = sum(not r.binding.is_disposed for r in rows.values())
            expected = count if policy == "keep" or index == active else 0
            assert watched == expected, (index, watched, expected)

    def cycle() -> None:
        """カラーと描画の表示処理を待ち、形状に戻った後の処理は計測器に任せる。"""
        select_tab(2)
        flush()
        select_tab(1)
        flush()
        select_tab(0)

    def batch(value: float) -> None:
        """形状と描画の両方に対して、まとめて外部変更を行う。"""
        for attr in offsets:
            cmds.setAttr(path + attr, value)
        cmds.setAttr(path + "drawWidth", value)

    # 全展開で通常版Cubeの形状59行、描画11行、カラー6行を表示できるようにする
    for attr in ("fin", "part", "wide", "overrideRGBColors"):
        cmds.setAttr(path + attr, True)
    cmds.setAttr(path + "partType", 1)
    flush()
    with tab_policy(policy, window=window):
        meter.step("first_shape", partial(cmds.select, node, replace=True))
        for name, index in (("color", 2), ("draw", 1), ("return", 0)):
            meter.step(f"first_{name}", partial(select_tab, index))
            assert panels[index].isVisible()
        check(0, 59)

        for label, count in (("full", 59), ("folded", 9)):
            if label == "folded":
                for key, group in shape.groups.items():
                    group.set_expanded(key in folded)
                flush()
            for _ in meter.trials:
                meter.step(label + "_cycle", cycle)
                check(0, count)

            # カラーを表示中に形状・描画を変更し、復帰後の値を別途照合する
            select_tab(2)
            flush()
            check(2, count)
            for index in meter.trials:
                value = 1.25 + index * 0.25
                meter.step(
                    label + "_hidden_one",
                    partial(cmds.setAttr, path + offsets[0], -value),
                )
                meter.step(label + "_hidden_batch", partial(batch, value))
            check(2, count)
            select_tab(1)
            flush()
            check(1, count)
            assert draw.rows["drawWidth"].editor.spin_box.value() == value
            select_tab(0)
            flush()
            check(0, count)
            for attr in offsets:
                assert shape.rows[attr].editor.spin_box.value() == value

    return {
        "cycle": ["shape", "color", "draw", "shape"],
        "folded_expanded_groups": folded,
        "hidden_one": offsets[0],
        "hidden_batch": [*offsets, "drawWidth"],
    }
