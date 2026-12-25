# coding: utf-8
"""通常版と変形版の往復置換で、計測範囲と接続・設定の維持を確認する。"""

from collections.abc import Callable
from typing import cast

import pytest
from maya import cmds

from scripts._stage4_profile import Recorder
from scripts._stage5_editor import exercise_replacement


@pytest.mark.parametrize("detail", [False, True])
def test_editor_replacement_profile(detail: bool) -> None:
    """全体と内訳で同じ往復を行い、Undo／Redoの処理を計測対象から外す。"""
    from bd_tools.bd_ctrl_shp_editor import CtrlShpEditorWindow
    from bd_util.maya import ctrl_shp
    from bd_util.ui import qt

    def flush() -> None:
        """実際の計測と同じ回数だけタイマーと遅延削除を処理する。"""
        for _ in range(3):
            qt.QApplication.processEvents()
            qt.QApplication.sendPostedEvents(
                None, qt.QEvent.Type.DeferredDelete
            )

    scene = cast(Callable[..., str], cmds.file)
    scene(new=True, force=True)
    panel = CtrlShpEditorWindow()
    original = ctrl_shp.preview_deformable
    meter = Recorder(flush, samples=1, warmup=0)
    try:
        qt.QWidget.setVisible(panel, True)
        panel.dock_attached.emit()
        nodes = ("arm", "hand")
        for name in nodes:
            cmds.createNode("transform", name=name, skipSelect=True)
        panel.editor.add_controllers(*nodes)
        panel.editor.set_shape(*nodes, shape_type="Cube")
        panel.editor.set_values("arm", values={"offset1P": 2.5})
        panel.refresh()
        flush()

        # 選択のない状態から開始し、初回と反復で同じ設定を往復させる
        exercise_replacement(panel, nodes, meter, flush, (1, 2), detail=detail)
        main = panel.editor.capture_settings("arm")["arm"].main
        assert main is not None and dict(main.values)["offset1P"] == 2.5
    finally:
        panel.dock_closed.emit()
        panel.deleteLater()
        flush()
        scene(new=True, force=True)
    assert ctrl_shp.preview_deformable is original

    # 通常版への置換だけが、復元先のない変形入力を件数分警告する
    result = meter.report()
    for prefix in ("first_", ""):
        for count in (1, 2):
            for label in ("to_normal", "to_deform"):
                record = result[f"{prefix}{label}_{count}"]
                assert len(cast(list[float], record["ms"])) == 1
                if not detail:
                    assert "parts" not in record
                    continue
                parts = cast(dict[str, dict[str, list[int]]], record["parts"])
                expected = {
                    "Editor.set_deformable": 1,
                    "_build.plan_build": 1,
                    "_build._capture": count,
                    "_build.delete_planned_shapes": 1,
                    "operation.disconnect_shapes": 1,
                    "_build._create": count,
                    "_build.queue_shape_settings": count,
                    "_build.reconnect_shapes": 1,
                    "TreeAppearance.flush": 1,
                    "MGlobal.displayWarning": (
                        count if label == "to_normal" else 0
                    ),
                    "events": 1,
                }
                for key, calls in expected.items():
                    assert parts[key]["calls"] == [calls], (key, label)
