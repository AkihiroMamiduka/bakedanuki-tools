# coding: utf-8
"""専用シーンでアウトライナの表示、選択、履歴への副作用を調べる。"""

from __future__ import annotations

from collections.abc import Callable

from bd_util.ui import qt
from maya import cmds
from _stage6_outliner import _Panel, temporary_mode


def _scrollbar(panel: _Panel) -> qt.QtWidgets.QScrollBar:
    """Maya のアウトライナ本体から縦スクロールバーを取得する。"""
    bars = panel.widget.findChildren(qt.QtWidgets.QScrollBar)
    return next(
        b for b in bars if b.orientation() == qt.Qt.Orientation.Vertical
    )


def _position(panel: _Panel) -> tuple[int, int]:
    """現在位置と、展開行数によって変わる最大位置を取得する。"""
    bar = _scrollbar(panel)
    return bar.value(), bar.maximum()


def _settings(panel: _Panel) -> tuple[bool, bool, bool]:
    """表示、UFE 項目、ペイントの有効状態を取得する。"""
    return (
        cmds.workspaceControl("Outliner", query=True, visible=True),
        cmds.outlinerEditor(panel.editor, query=True, showUfeItems=True),
        panel.widget.updatesEnabled(),
    )


def _nested(panel: _Panel, mode: str, initial: bool) -> dict[str, object]:
    """例外を挟んだ同一方式の入れ子と、変更済みの状態からの復元を試す。"""

    class Interrupted(Exception):
        """検証のために内側と外側で発生させる例外。"""

    if initial:
        panel.switch(mode, False)
        panel.settle()
    try:
        before = _settings(panel)
        cmds.flushUndo()
        try:
            with temporary_mode(panel, mode):
                active = _settings(panel)
                panel.check(mode)
                try:
                    with temporary_mode(panel, mode):
                        assert _settings(panel) == active
                        raise Interrupted
                except Interrupted:
                    assert _settings(panel) == active
                raise Interrupted
        except Interrupted:
            assert _settings(panel) == before
        return {
            "before": before,
            "active": active,
            "after": _settings(panel),
            "undo_empty": cmds.undoInfo(query=True, undoQueueEmpty=True),
        }
    finally:
        if initial:
            panel.switch(mode, True)
            panel.settle()


def exercise_state(
    panel: _Panel,
    targets: tuple[str, ...],
    change: Callable[[int], None],
    check: Callable[[str], None],
    records: dict[str, object],
) -> None:
    """表示設定の変更を挟んだ3回の置換と、全履歴の往復を検証する。"""
    data = {}
    records["state"] = data
    panel.check("keep")
    check("Cube")
    assert not cmds.outlinerEditor(panel.editor, query=True, showShapes=True)

    def identity() -> tuple[str, ...]:
        """同名の Cube に戻った場合も作成前と区別する。"""
        assert tuple(cmds.ls(selection=True)) == targets
        return tuple(
            cmds.ls(parent + "BDMainShape", uuid=True)[0] for parent in targets
        )

    def expand(enabled: bool) -> int:
        """テスト用の子階層を展開または閉じて最大位置を測る。"""
        cmds.outlinerEditor(panel.editor, edit=True, expandAllItems=enabled)
        panel.settle()
        return _position(panel)[1]

    # 計測用の親とは別に、展開状態を識別できる階層を1つ用意する
    group = cmds.createNode("transform", name="probeTree", skipSelect=True)
    try:
        for _ in range(16):
            cmds.createNode("transform", parent=group, skipSelect=True)
        panel.settle()
        data["collapsed"] = expand(False)
        data["expanded"] = expand(True)
        assert data["expanded"] > data["collapsed"] > 0, data

        for mode in ("keep", "hide", "ufe", "paint"):
            # 選択中の親から離れた位置へ移動し、切り替え前後を照合する
            row = {}
            data[mode] = row
            maximum = expand(True)
            _scrollbar(panel).setValue(maximum // 2)
            panel.settle()
            row["before"] = _position(panel)
            assert row["before"][0] > 0
            cmds.flushUndo()
            bodies = [identity()]
            with temporary_mode(panel, mode):
                panel.check(mode)
                for i, name in enumerate(("Circle", "Cube", "Circle")):
                    change(i % 2)
                    panel.settle()
                    check(name)
                    bodies.append(identity())
            assert len(set(bodies)) == 4
            panel.check("keep")
            row["after"] = _position(panel)

            # 表示設定の操作が履歴に入っても、追加の手数と順序を残す
            for action, step, expected in (
                ("undo", cmds.undo, [2, 1, 0]),
                ("redo", cmds.redo, [1, 2, 3]),
            ):
                history = []
                row[action] = history
                empty = {action + "QueueEmpty": True}
                while not cmds.undoInfo(query=True, **empty):
                    assert len(history) < 16, history
                    label = cmds.undoInfo(
                        query=True, **{action + "Name": True}
                    )
                    step()
                    panel.settle()
                    index = bodies.index(identity())
                    check("Circle" if index % 2 else "Cube")
                    history.append((label, index, _settings(panel)))
                assert history and history[-1][1] == expected[-1], history
                row[action + "_exact"] = [h[1] for h in history] == expected
                row[action + "_position"] = _position(panel)
            panel.check("keep")
            change(1)
            panel.settle()
            check("Cube")
            row["exception"] = _nested(panel, mode, False)
            if mode != "keep":
                row["already_active"] = _nested(panel, mode, True)
            panel.check("keep")
    finally:
        cmds.delete(group)
        panel.settle()
        cmds.flushUndo()
