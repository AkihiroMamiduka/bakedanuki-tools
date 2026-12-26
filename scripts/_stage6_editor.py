# coding: utf-8
"""形状一覧と通常版・変形版が混在する連続置換の応答を測る。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.maya.ctrl_shp import ShapeName
    from _stage4_profile import Recorder


def exercise_shapes(
    window: CtrlShpEditorWindow,
    nodes: Sequence[str],
    meter: Recorder,
    flush: Callable[[], None],
    counts: Sequence[int],
    *,
    first: Literal["icon", "combo"],
) -> dict[str, object]:
    """一覧の開閉と選択を分けて測り、同じ順序で両方の形状選択欄を操作する。"""
    from bd_util.maya import ctrl_shp
    from maya import cmds
    from _stage5_editor import _select

    icons = window.shape_icons
    combo = window.shape_combo
    names = ctrl_shp.editable_shape_names()
    assert len(set(names)) == len(names) == 32
    assert tuple(icons.buttons) == names
    assert [combo.itemText(i) for i in range(1, combo.count())] == list(names)

    # 開閉だけを計測する際は登録数、選択と代表を変えない
    selected = tuple(nodes[: max(counts)])
    cmds.select(selected, replace=True)
    flush()
    assert icons.is_expanded()
    for _ in meter.trials:
        for expanded, label in ((False, "collapse"), (True, "expand")):
            meter.step(label, partial(icons.set_expanded, expanded))
            assert icons.buttons["Cube"].isVisible() == expanded
            assert window.selected_controllers() == selected

    # 新規プロセスでは初めて作る形状の負荷が先に使う入力欄へ偏る
    methods = ("icon", "combo") if first == "icon" else ("combo", "icon")
    for method in methods:
        expanded = method == "icon"
        icons.set_expanded(expanded)
        flush()
        _select(
            window,
            nodes,
            meter,
            flush,
            counts,
            "open" if expanded else "closed",
        )

    # 片方の本体とフォーカスに配線し、軸カラーでの退避と復帰も確認する
    parents = tuple(nodes[:2])
    normal, deform = (n + "BDMainShape" for n in parents)
    target = parents[-1]
    focus = target + "BDFocusBBShape"
    cmds.select(clear=True)
    flush()
    cmds.createNode("transform", name="driver", skipSelect=True)
    editor = window.editor
    editor.set_deformable(target, deformable=True)
    editor.set_focus(target, enabled=True)
    editor.set_deformable(target, role="focus", deformable=True)
    for body in (deform, focus):
        cmds.connectAttr("driver.matrix", body + ".deformMatrix")
    cmds.connectAttr("driver.scale", deform + ".deformScale")
    window.refresh()
    cmds.select(parents, replace=True)
    flush()

    def check(name: ShapeName) -> None:
        """計測外で本体、補助の順序と配線、選択表示を照合する。"""
        definition = ctrl_shp.shape_definition(name)
        assert cmds.nodeType(normal) == definition.node_type
        assert cmds.nodeType(deform) == definition.deformable_node_type
        assert cmds.listRelatives(target, shapes=True) == [focus, deform]
        assert cmds.isConnected("driver.matrix", focus + ".deformMatrix")
        assert cmds.isConnected("driver.scale", deform + ".deformScale")
        if not definition.scale_only:
            assert cmds.isConnected("driver.matrix", deform + ".deformMatrix")
        assert window.selected_controllers() == parents
        assert tuple(cmds.ls(selection=True)) == parents
        assert combo.currentText() == name
        assert [k for k, b in icons.buttons.items() if b.isChecked()] == [name]

    def activate(index: int) -> None:
        """検索時間を除き、形状タイプの確定から計測する。"""
        combo.setCurrentIndex(index)
        combo.activated.emit(index)

    # 表示順をCubeの次から一周し、毎回異なる形状に置換してCubeへ戻る
    start = names.index("Cube") + 1
    order = names[start:] + names[:start]
    check("Cube")
    for trial in meter.trials:
        sequence = methods if trial % 2 == 0 else reversed(methods)
        for label in sequence:
            use_icon = label == "icon"
            icons.set_expanded(use_icon)
            flush()
            cmds.flushUndo()
            for name in order:
                button = icons.buttons[name]
                index = combo.findText(name)
                assert index > 0 and combo.is_selectable(index)
                assert button.isEnabled() and button.isVisible() == use_icon
                change = button.click if use_icon else partial(activate, index)
                meter.step(f"{label}_{name}", change)
                check(name)

            # 末尾の置換が1回で戻り、再実行後にも次の周を開始できること
            cmds.undo()
            flush()
            check(order[-2])
            cmds.redo()
            flush()
            check("Cube")

    return {
        "order": order,
        "parents": parents,
        "methods": methods,
        "alternate": True,
    }


def exercise_outliner(
    nodes: Sequence[str],
    meter: Recorder,
    flush: Callable[[], None],
    *,
    mode: str,
    records: dict[str, object],
) -> None:
    """専用の Maya 本体で、標準ノードと形状置換に対するアウトライナの影響を調べる。"""
    from maya import cmds

    from bd_tools import bd_ctrl_shp_editor as tool

    assert len(nodes) == 1001 and not cmds.about(batch=True)
    assert cmds.workspaceControl("Outliner", query=True, visible=True)
    editor = cmds.outlinerPanel(
        "outlinerPanel1", query=True, outlinerEditor=True
    )
    initial = cmds.outlinerEditor(editor, query=True, showUfeItems=True)
    assert isinstance(initial, (bool, int))
    targets = tuple(nodes[:2])

    def compare(label: str, change: Callable[[int], None]) -> None:
        """同じ初期選択から、表示の切り替えや操作方法を変えて比較する。"""
        if mode != "outliner":
            cmds.select(*targets, replace=True)
            cmds.refresh(force=True)
            flush()
            cmds.flushUndo()
        if mode in ("outliner-batch", "outliner-state"):
            from _stage6_outliner import _Panel

            panel = _Panel(editor, flush)
            try:
                panel.settle()
                if mode == "outliner-state":
                    from _stage6_outliner_state import exercise_state

                    exercise_state(panel, targets, change, check, records)
                else:
                    from _stage6_outliner_batch import exercise_batch

                    exercise_batch(
                        panel,
                        nodes,
                        meter.trials,
                        records,
                        change,
                        window if label == "icon" else None,
                        check if label == "icon" else None,
                    )
            finally:
                panel.widget.removeEventFilter(panel)
            return
        if mode == "outliner-cycle":
            from _stage6_outliner import measure_cycles

            measure_cycles(
                editor,
                targets,
                meter.trials,
                change,
                check if label == "icon" else None,
                flush,
                records,
                label,
            )
            return
        for suffix, enabled in (("on", True), ("off", False), ("back", True)):
            cmds.outlinerEditor(editor, edit=True, showUfeItems=enabled)
            cmds.select(*targets, replace=True)
            cmds.refresh(force=True)
            flush()
            assert cmds.workspaceControl("Outliner", query=True, visible=True)
            assert (
                cmds.outlinerEditor(editor, query=True, showUfeItems=True)
                == enabled
            )
            cmds.flushUndo()
            for i in meter.trials:
                meter.step(f"{label}_{suffix}", partial(change, i))
                assert tuple(cmds.ls(selection=True)) == targets
                if label == "icon":
                    check("Circle" if i % 2 == 0 else "Cube")

    def replace_locators(_: int) -> None:
        """標準コマンドの削除と同名再作成だけを実行する。"""
        for parent in targets:
            shape = parent + "Shape"
            cmds.delete(shape)
            cmds.createNode(
                "locator", name=shape, parent=parent, skipSelect=True
            )

    def replace_bodies(i: int) -> None:
        """同じ2件を選択したままアイコンで異なる形状に変更する。"""
        name = "Circle" if i % 2 == 0 else "Cube"
        window.shape_icons.buttons[name].click()

    def check(name: str) -> None:
        """実体とフォーカスの位置、入力接続、選択表示を確認する。"""
        assert cmds.nodeType(normal) == "bdCtrlShp_" + name
        assert cmds.nodeType(deform) == "bdCtrlShp_Deformable" + name
        assert cmds.listRelatives(target, shapes=True) == [focus, deform]
        for shape in (deform, focus):
            assert cmds.isConnected("driver.matrix", shape + ".deformMatrix")
        assert cmds.isConnected("driver.scale", deform + ".deformScale")
        assert window.selected_controllers() == targets
        assert window.shape_combo.currentText() == name
        assert window.shape_icons.buttons[name].isChecked()

    try:
        # 比較用の標準ノードでは残り999件を空の親のままにする
        for parent in targets:
            cmds.createNode(
                "locator",
                name=parent + "Shape",
                parent=parent,
                skipSelect=True,
            )
        if mode != "outliner-state":
            compare("locator", replace_locators)
        cmds.delete([parent + "Shape" for parent in targets])

        # 本体1,001件のうち、登録するのは通常版と変形版の1件ずつ
        cmds.loadPlugin("bdUtilNodes.mll", quiet=True)
        for parent in nodes:
            cmds.createNode(
                "bdCtrlShp_Cube",
                name=parent + "BDMainShape",
                parent=parent,
                skipSelect=True,
            )
        cmds.createNode("transform", name="driver", skipSelect=True)
        normal, deform = (p + "BDMainShape" for p in targets)
        target = targets[1]
        focus = target + "BDFocusBBShape"
        window = tool.show()
        window.editor.add_controllers(*targets)
        window.editor.set_deformable(target, deformable=True)
        window.editor.set_focus(target, enabled=True)
        window.editor.set_deformable(target, role="focus", deformable=True)
        for shape in (deform, focus):
            cmds.connectAttr("driver.matrix", shape + ".deformMatrix")
        cmds.connectAttr("driver.scale", deform + ".deformScale")
        window.refresh()
        flush()
        assert window.isVisible()
        compare("icon", replace_bodies)
        if mode in ("outliner-batch", "outliner-state"):
            return
        cmds.undo()
        flush()
        check("Circle")
        cmds.redo()
        flush()
        check("Cube")
    finally:
        cmds.outlinerEditor(editor, edit=True, showUfeItems=initial)
        tool.dispose()
