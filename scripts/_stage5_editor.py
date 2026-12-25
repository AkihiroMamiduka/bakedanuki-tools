# coding: utf-8
"""選択と一括置換を測り、別試行で配線照会と監視の範囲を調べる。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from contextlib import ExitStack, nullcontext
from functools import partial
from typing import TYPE_CHECKING
from unittest.mock import patch

if TYPE_CHECKING:
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from scripts._stage4_profile import Recorder


def _select(window, nodes, meter, flush, counts, label, *, keep_first=False):
    """選択の先頭と末尾を1件ずつ入れ替え、常に代表の異なる選択を作る。"""
    from maya import cmds
    from maya.api import OpenMaya as om

    for count in counts:
        cmds.select(nodes[1 : count + 1], replace=True)
        flush()
        trials = len(meter.trials) + int(keep_first)
        for trial in range(trials):
            offset = trial % 2
            target = nodes[offset : offset + count]
            prefix = "first_" if keep_first and trial == 0 else ""
            meter.step(
                f"{prefix}{label}_{count}",
                partial(cmds.select, target, replace=True),
            )
            assert window.selected_controllers() == tuple(target)
            if keep_first:
                # 通常版の反復では毎回、選択順と代表の本体まで照合する
                shape = window.shape_attributes
                assert shape.controller_names == tuple(target)
                body = om.MFnDependencyNode(shape.representative.object())
                assert body.name() == target[-1] + "BDMainShape"
                assert body.typeName == "bdCtrlShp_Cube"


def exercise_cube_selection(
    window: CtrlShpEditorWindow,
    nodes: Sequence[str],
    meter: Recorder,
    flush: Callable[[], None],
    counts: Sequence[int],
) -> int:
    """通常版だけを選択し、各件数の初回と反復を分けて記録する。"""
    assert window.tabs.currentIndex() == 0
    assert all(
        g.is_expanded() for g in window.shape_attributes.groups.values()
    )
    _select(window, nodes, meter, flush, counts, "normal", keep_first=True)
    assert window.shape_combo.currentText() == "Cube"
    rows = window.shape_attributes.rows.values()
    visible = sum(row.isVisible() for row in rows)
    assert visible == 46
    return visible


def measure_cube_checks(nodes: Sequence[str], meter: Recorder) -> None:
    """未接続の通常版で、削除可否に関わる各処理を独立して反復する。"""
    from inspect import signature

    from bd_util.maya.ctrl_shp import operation
    from maya.api import OpenMaya as om

    summaries = operation.ShapeQuery(*nodes).summaries
    assert len(summaries) == len(nodes)
    assert all(
        len(s.main_shapes) == 1 and not s.focus_bounding_boxes
        for s in summaries
    )
    shapes = tuple(s.main_shapes[0].m_obj for s in summaries)
    functions = tuple(om.MFnDagNode(obj) for obj in shapes)
    owners = {om.MObjectHandle(obj): i for i, obj in enumerate(shapes)}
    share_counts = (
        hasattr(operation, "_protection_reason")
        and "type_counts" in signature(operation._protection_reason).parameters
    )

    def protect():
        """第5段階で追加した親ごとの追加属性保護だけを測る。"""
        if share_counts:
            # 対応版では事前確認と同様、1回の計測内だけ型別の属性数を共有する
            type_counts = {}
            return any(
                operation._protection_reason((fn,), type_counts)
                for fn in functions
            )
        return any(operation._protection_reason((fn,)) for fn in functions)

    def connections():
        """第4段階の直接取得、第5段階の退避、表示用の照会を区別する。"""
        if hasattr(operation, "ConnectionQuery"):
            return tuple(operation.ConnectionQuery().for_shapes(owners))
        if hasattr(operation, "shape_connections"):
            return operation.shape_connections(shapes)
        return any(fn.getConnections() for fn in functions)

    # 表示更新をまたいだ再利用を避け、各回で親直下の照会を計測前に済ませる
    for trial in range(meter.samples + 1):
        prefix = "" if trial else "first_"
        query = operation.ShapeQuery(*nodes)
        preview = meter.step(
            prefix + "preview", partial(query.preview_shape, shape_type=None)
        )
        assert len(preview.changes) == len(nodes)
        assert all(
            c.action == "delete" and c.reason is None for c in preview.changes
        )
        if hasattr(operation, "_protection_reason"):
            protected = meter.step(prefix + "protect", protect)
            assert not protected
        connected = meter.step(prefix + "connections", connections)
        assert not connected


def _bindings(window):
    """タブごとの有効な行と、変形・フォーカスが登録した通知の数を返す。"""
    focus = window.focus_tab
    groups = (
        window.shape_attributes,
        window.draw_attributes,
        window.color_attributes,
        focus.attributes,
    )
    return {
        "bindings": [
            sum(not row.binding.is_disposed for row in panel.rows.values())
            for panel in groups
        ],
        "callbacks": [
            len(panel._watching)
            for panel in (window.deform_panel, focus, focus.deform_panel)
        ],
    }


def _inspect(window, nodes, flush, count, tab):
    """表示に使う変形設定と、削除・置換の保護に使う直接接続を別々に集計する。"""
    from bd_util.maya.ctrl_shp import _connections, deform_inputs, operation
    from maya import cmds

    summary = {"deformations": 0, "previews": [], "scans": 0, "links": 0}
    capture = deform_inputs.capture_deformation_settings
    inspect = operation.shape_connections

    def read(shape):
        """変形方式・配線を一式読み出した件数を数える。"""
        summary["scans"] += 1
        summary["deformations"] += 1
        settings = capture(shape)
        summary["links"] += len(settings.connections)
        return settings

    def preview(shapes):
        """事前確認ごとの対象数と実際の配線本数を残す。"""
        targets = tuple(shapes)
        links = inspect(targets)
        summary["previews"].append([len(targets), len(links)])
        summary["scans"] += len(targets)
        summary["links"] += len(links)
        return links

    # 旧版は操作候補ごとに列挙し、新版は初めて参照するシェイプだけを列挙する
    with (
        ExitStack() as stack,
        patch.object(deform_inputs, "capture_deformation_settings", read),
        patch.object(operation, "shape_connections", preview),
    ):
        if hasattr(_connections, "_direct_connections"):
            direct = _connections._direct_connections
            states = deform_inputs.DeformInputs.states_for_query

            def scan(handle):
                """同じ接続の再利用を除き、実際に列挙した件数を数える。"""
                links = direct(handle)
                summary["scans"] += 1
                summary["links"] += len(links)
                return links

            def details(inputs, query):
                """共有済みの配線から作成した変形設定の件数を数える。"""
                result = states(inputs, query)
                summary["deformations"] += len(result)
                return result

            stack.enter_context(
                patch.object(_connections, "_direct_connections", scan)
            )
            stack.enter_context(
                patch.object(
                    deform_inputs.DeformInputs, "states_for_query", details
                )
            )
        cmds.select(nodes[:count], replace=True)
        flush()
    assert window.selected_controllers() == tuple(nodes[:count])
    summary.update(_bindings(window))
    main, boxes, focus = summary["callbacks"]
    if tab != 3:
        assert main == 0
    if tab != 4:
        assert boxes == focus == summary["bindings"][3] == 0
    expanded = tab == 4 and window.focus_tab.deform_group.is_expanded()
    assert summary["deformations"] == (count if tab == 3 or expanded else 0)
    if hasattr(_connections, "_direct_connections"):
        # 全件の本体とフォーカスに、外部から行列を1本ずつ接続した条件
        assert summary["scans"] == summary["links"] == count * 2
    return summary


def _replace(window, nodes, meter, flush, counts, *, keep_first=False):
    """本体を往復置換し、毎回接続と先頭の補助、選択、履歴を計測外で検証する。"""
    from maya import cmds

    switch = window.deformable_check
    # 選択のない状態では変形タブが非表示なので先に本体を選ぶ
    if keep_first:
        cmds.select(nodes[0], replace=True)
        flush()
    window.tabs.setCurrentIndex(3)
    flush()
    assert window.tabs.currentIndex() == 3

    def check(targets, enabled):
        """本体の型と接続、フォーカスの位置と入力を全件照合する。"""
        assert switch.isChecked() == enabled
        assert window.selected_controllers() == tuple(targets)
        expected = "bdCtrlShp_DeformableCube" if enabled else "bdCtrlShp_Cube"
        for name in targets:
            body = name + "BDMainShape"
            focus = name + "BDFocusBBShape"
            assert cmds.nodeType(body) == expected
            assert cmds.listRelatives(name, shapes=True) == [focus, body]
            if enabled:
                assert cmds.isConnected(
                    "driver.matrix", body + ".deformMatrix"
                )
            assert cmds.isConnected("driver.matrix", focus + ".deformMatrix")

    for count in counts:
        targets = nodes[:count]
        cmds.select(targets, replace=True)
        flush()
        for trial in range(len(meter.trials) + int(keep_first)):
            prefix = "first_" if keep_first and trial == 0 else ""
            for enabled, label in ((False, "to_normal"), (True, "to_deform")):
                cmds.flushUndo()
                assert switch.isEnabled() and switch.isChecked() != enabled
                meter.step(f"{prefix}{label}_{count}", switch.click)
                check(targets, enabled)

                # 従来の総合計測では復路のみ、置換専用では両方向を検証する
                if enabled or keep_first:
                    cmds.undo()
                    flush()
                    assert cmds.undoInfo(query=True, undoQueueEmpty=True)
                    check(targets, not enabled)
                    cmds.redo()
                    flush()
                    check(targets, enabled)


def exercise_replacement(
    window: CtrlShpEditorWindow,
    nodes: Sequence[str],
    meter: Recorder,
    flush: Callable[[], None],
    counts: Sequence[int],
    *,
    detail: bool,
) -> None:
    """同じ行列を共有する変形版2種を準備し、本体の置換だけを計測する。"""
    _prepare_deformation(window, nodes, flush)
    profile = (
        meter.profile(editor=True, replacement=True)
        if detail
        else nullcontext()
    )
    with profile:
        _replace(window, nodes, meter, flush, counts, keep_first=True)


def _prepare_deformation(window, nodes, flush):
    """本体とフォーカスの全件に同じ接続元を指定し、準備時の履歴を消す。"""
    from maya import cmds

    cmds.select(clear=True)
    flush()
    editor = window.editor
    cmds.createNode("transform", name="driver", skipSelect=True)
    editor.set_deformable(*nodes, deformable=True)
    editor.set_focus(*nodes, enabled=True)
    editor.set_deformable(*nodes, role="focus", deformable=True)
    for role in ("main", "focus"):
        editor.deform_inputs(role=role).connect(
            *nodes, destination="deformMatrix", source="driver.matrix"
        )
    window.refresh()
    flush()
    cmds.flushUndo()


def exercise_stage5(window, nodes, meter, flush, result):
    """同一の通常版で旧版と比較し、現行版では接続ありの各タブを分ける。"""
    conditions = result["conditions"]
    counts = conditions["selection"]["counts"]
    audit = result["inspection"] = {}
    if conditions["mode"] in ("cube", "cube-detail"):
        audit["visible_rows"] = exercise_cube_selection(
            window, nodes, meter, flush, counts
        )
        return
    replace = conditions["mode"] in ("replace", "replace-detail")
    if not replace:
        _select(window, nodes, meter, flush, counts, "normal")
        if conditions["mode"] == "reference":
            return
    conditions["input"] = "driver.matrix"
    conditions["focus"] = "bdCtrlShp_DeformableFocusBoundingBox"
    if replace:
        exercise_replacement(
            window,
            nodes,
            meter,
            flush,
            counts,
            detail=conditions["mode"] == "replace-detail",
        )
        return
    _prepare_deformation(window, nodes, flush)
    group = window.focus_tab.deform_group
    for label, index in (
        ("shape", 0),
        ("deform", 3),
        ("focus", 4),
        ("folded", 4),
    ):
        window.tabs.setCurrentIndex(index)
        if index == 4:
            group.set_expanded(label == "focus")
        flush()
        assert window.tabs.currentIndex() == index
        _select(window, nodes, meter, flush, counts, label)
        if conditions["mode"] == "connections":
            for count in counts:
                audit[f"{label}_{count}"] = _inspect(
                    window, nodes, flush, count, index
                )
        else:
            audit[label] = _inspect(window, nodes, flush, max(counts), index)

    # 同じ代表での再利用と、代表変更後の非表示タブの解除を区別する
    group.set_expanded(True)
    flush()
    for index in (0, 1, 2, 3, 4):
        window.tabs.setCurrentIndex(index)
        flush()
    audit["same"] = _bindings(window)
    window.tabs.setCurrentIndex(0)
    flush()
    audit["return"] = _bindings(window)
    if conditions["mode"] == "full":
        _replace(window, nodes, meter, flush, counts)


def exercise_frame(result, flush):
    """親を選択してFキーの対象範囲と枠の表示による違いを照合する。"""
    from maya import cmds, mel
    from bd_tools import bd_ctrl_shp_editor as tool

    cmds.file(new=True, force=True)
    cmds.currentUnit(linear="cm", angle="deg")
    cmds.optionVar(intValue=("animateRoll", 0))
    panel = next(
        p
        for p in cmds.getPanel(type="modelPanel")
        if "persp" in cmds.modelPanel(p, query=True, camera=True)
    )
    result["runtime_command"] = cmds.runTimeCommand(
        "FrameSelected", query=True, command=True
    )

    def frame(parent):
        """毎回同じ正面視点から選択対象に寄り、中心と距離を返す。"""
        cmds.select(parent, replace=True)
        flush()
        cmds.setAttr("persp.rotate", 0, 0, 0)
        cmds.setAttr("persp.translate", 0, 0, 100)
        cmds.setAttr("perspShape.centerOfInterest", 100)
        cmds.setFocus(panel)
        cmds.refresh(force=True)
        focused = cmds.getPanel(underPointer=True) or cmds.getPanel(
            withFocus=True
        )
        if focused == panel:
            mel.eval("FrameSelected;")
            command = "FrameSelected"
        else:
            # 別パネルにマウスがある場合は対象カメラを明示する
            cmds.viewFit("persp", animate=False, noChildren=True)
            command = "viewFit"
        result[command] = result.get(command, 0) + 1
        cmds.refresh(force=True)
        flush()
        assert cmds.ls(selection=True) == [parent]
        return [
            *cmds.xform(
                "persp", query=True, worldSpace=True, translation=True
            ),
            cmds.getAttr("perspShape.centerOfInterest"),
        ]

    window = tool.show()
    editor = window.editor
    cases = result["cases"] = []
    try:
        for main, focus in ((0, 0), (0, 1), (1, 0), (1, 1)):
            # 変形版の本体だけを枠から左へはみ出させる
            parent = f"arm{main}{focus}"
            box = parent + "BDFocusBBShape"
            body = parent + "BDMainShape"
            record = {"parent": parent}
            cases.append(record)
            cmds.createNode("transform", name=parent, skipSelect=True)
            editor.add_controllers(parent)
            editor.set_shape(parent, shape_type="Cube", deformable=bool(main))
            if main:
                driver = cmds.createNode("transform", skipSelect=True)
                cmds.connectAttr(driver + ".matrix", body + ".deformMatrix")
                cmds.setAttr(driver + ".translateX", -4)
            window.refresh()
            record["body"] = frame(parent)
            assert abs(record["body"][0] - (-4 if main else 0)) < 1e-5

            # 枠が先頭であることを確認し、変形前後の中心を比較する
            editor.set_focus(parent, enabled=True)
            if focus:
                editor.set_deformable(parent, role="focus", deformable=True)
                driver = cmds.createNode("transform", skipSelect=True)
                cmds.connectAttr(driver + ".matrix", box + ".deformMatrix")
            editor.set_values(
                parent, role="focus", values={"offset1P": 6, "offset1N": 2}
            )
            assert cmds.listRelatives(parent, shapes=True) == [box, body]
            window.refresh()
            window.tabs.setCurrentIndex(4)
            flush()
            record["static"] = frame(parent)
            assert abs(record["static"][0] - (0.75 if main else 2)) < 1e-5
            if focus:
                cmds.setAttr(driver + ".scaleX", 2)
                cmds.setAttr(driver + ".translateX", 3)

            # 調整枠の表示だけを切り替え、親の範囲とカメラが一致するか調べる
            for key, show in (("off", False), ("on", True), ("again", False)):
                editor.set_values(
                    parent, role="focus", values={"showShape": show}
                )
                flush()
                assert cmds.getAttr(box + ".showShape") == show
                record[key] = frame(parent)
            for node in (box, parent):
                record[node] = [
                    cmds.getAttr(node + ".boundingBox" + edge)[0][0]
                    for edge in ("Min", "Max")
                ]
            left, right = record[box]
            assert (left, right) == ((-1, 15) if focus else (-2, 6))
            assert record[parent] == [(-4.5 if main else left), right]
            assert abs(record["off"][0] - sum(record[parent]) / 2) < 1e-5
            for values in zip(record["off"], record["on"], record["again"]):
                assert max(values) - min(values) < 1e-5
    finally:
        tool.close()
        flush()
