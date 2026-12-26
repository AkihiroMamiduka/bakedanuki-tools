# coding: utf-8
"""専用の Maya 本体でアウトライナの切り替えから復元後の操作までを測る。"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from time import perf_counter

from bd_util.ui import qt
from maya import OpenMayaUI as omui, cmds, utils

_MODES = ("keep", "hide", "ufe", "paint", "lock")


class _Panel(qt.QObject):
    """アウトライナ本体のペイントとメインリストの状態を観測する。"""

    def __init__(self, editor: str, flush: Callable[[], None]) -> None:
        """専用環境の初期状態を確認し、対象パネルだけを監視する。"""
        super().__init__()
        self.editor = editor
        self.flush = flush
        self.paints = 0
        path = cmds.outlinerEditor(editor, query=True, control=True)
        ptr = omui.MQtUtil.findControl(path)
        assert ptr
        self.widget = qt.wrapInstance(int(ptr), qt.QWidget)
        self.check("keep")
        self.widget.installEventFilter(self)

    def eventFilter(self, obj: qt.QObject, event: qt.QEvent) -> bool:
        """ペイントの開始だけを数え、イベントはそのまま通す。"""
        if event.type() == qt.QEvent.Type.Paint:
            self.paints += 1
        return False

    def check(self, mode: str) -> None:
        """対象とした項目だけが切り替わり、復元時に初期状態へ戻るか調べる。"""
        visible = cmds.workspaceControl("Outliner", query=True, visible=True)
        ufe = cmds.outlinerEditor(self.editor, query=True, showUfeItems=True)
        source = cmds.outlinerEditor(
            self.editor, query=True, mainListConnection=True
        )
        locked = cmds.selectionConnection(source, query=True, lock=True)
        assert visible == (mode != "hide"), (mode, visible)
        assert ufe == (mode != "ufe"), (mode, ufe)
        assert self.widget.updatesEnabled() == (mode != "paint"), mode
        assert locked == (mode == "lock"), (mode, source, locked)
        if mode != "lock":
            assert source == "worldList", source
        if mode == "keep":
            assert self.widget.isVisible()

    def active(self, mode: str) -> bool:
        """検証条件がすでに成立している場合は、設定を変更しない。"""
        if mode == "hide":
            return not cmds.workspaceControl(
                "Outliner", query=True, visible=True
            )
        if mode == "ufe":
            return not cmds.outlinerEditor(
                self.editor, query=True, showUfeItems=True
            )
        if mode == "paint":
            return not self.widget.updatesEnabled()
        if mode == "keep":
            return True
        raise ValueError(mode)

    def switch(self, mode: str, restore: bool) -> None:
        """指定した1条件だけを変更または復元する。"""
        if mode == "hide":
            if restore:
                cmds.workspaceControl("Outliner", edit=True, restore=True)
            else:
                cmds.workspaceControl("Outliner", edit=True, visible=False)
        elif mode == "ufe":
            cmds.outlinerEditor(self.editor, edit=True, showUfeItems=restore)
        elif mode == "paint":
            self.widget.setUpdatesEnabled(restore)
        elif mode == "lock":
            flag = "unlockMainConnection" if restore else "lockMainConnection"
            cmds.outlinerEditor(self.editor, edit=True, **{flag: True})
        else:
            assert mode == "keep"

    def settle(self) -> int:
        """遅延キューが空で、パネルの追加描画が2巡続けてないことを確認する。"""
        quiet = 0
        for turn in range(1, 513):
            before = self.paints
            utils.processIdleEvents()
            self.flush()
            if cmds.evalDeferred(list=True) or before != self.paints:
                quiet = 0
            else:
                quiet += 1
            if quiet >= 2:
                return turn
        raise RuntimeError("アウトライナの更新が安定しません")

    def sample(
        self,
        mode: str,
        timing: str,
        change: Callable[[int], None],
    ) -> dict[str, object]:
        """変更なし、各区間で通知を処理、即時復元の3条件を区別する。"""
        result = {}
        started = perf_counter()
        before = self.paints

        def mark(key: str) -> None:
            """開始からの累計時間とパネルの描画回数を記録する。"""
            result[key] = round((perf_counter() - started) * 1000, 3)
            result[key + "_paints"] = self.paints - before

        try:
            self.switch(mode, False)
            mark("switch")
            if timing != "immediate":
                result["enter_turns"] = self.settle()
                self.check(mode)
            mark("entered")
            if timing != "empty":
                change(0)
            mark("command")
            if timing == "split":
                result["change_turns"] = self.settle()
            mark("changed")
        finally:
            self.switch(mode, True)
        mark("restore")
        result["exit_turns"] = self.settle()
        mark("total")
        self.check("keep")
        return result


@contextmanager
def temporary_mode(panel: _Panel, mode: str) -> Iterator[None]:
    """計測用パネルだけを切り替え、自分で変更した設定を例外時も復元する。"""
    changed = not panel.active(mode)
    try:
        if changed:
            panel.switch(mode, False)
        panel.settle()
        yield
    finally:
        if changed:
            panel.switch(mode, True)
        panel.settle()


def measure_cycles(
    editor: str,
    targets: tuple[str, ...],
    trials: range,
    change: Callable[[int], None],
    check: Callable[[str], None] | None,
    flush: Callable[[], None],
    records: dict[str, object],
    label: str,
) -> None:
    """各方式を順序を変えて試し、直後の同一操作に処理が移っていないか調べる。"""
    panel = _Panel(editor, flush)
    rows = []
    records[label] = rows
    try:
        panel.settle()
        for trial in trials:
            # 順序をずらし、各方式で同じ形状から始める
            modes = _MODES[trial:] + _MODES[:trial]
            for mode in modes:
                for timing in ("empty", "split", "immediate"):
                    row = panel.sample(mode, timing, change)
                    row.update(trial=trial, mode=mode, timing=timing)
                    rows.append(row)
                    assert tuple(cmds.ls(selection=True)) == targets
                    if timing == "empty":
                        continue
                    if check:
                        check("Circle")
                    # 元の設定での初回置換を集計から除かず、個別に測る
                    before = panel.paints
                    start = perf_counter()
                    change(1)
                    row["next_turns"] = panel.settle()
                    row["next"] = round((perf_counter() - start) * 1000, 3)
                    row["next_paints"] = panel.paints - before
                    assert tuple(cmds.ls(selection=True)) == targets
                    if check:
                        check("Cube")
    finally:
        panel.widget.removeEventFilter(panel)
