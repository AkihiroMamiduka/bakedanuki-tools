# coding: utf-8
"""移動で同名になるグループの連番付与と統合の結果を比較する。"""

from __future__ import annotations

from bd_util.ui import exec_dialog_near, qt

from ._hierarchy import GroupMove, MoveConflict, MovePreview

__all__ = ["choose_move_conflict"]


class _MoveList(qt.QTreeWidget):
    """移動元と移動後のロングネームを左右で比較する一覧。"""

    def __init__(
        self, parent: qt.QWidget, moves: tuple[GroupMove, ...]
    ) -> None:
        """階層を作らず、長い名前は横スクロールで最後まで見せる。"""
        super().__init__(parent)
        self.setColumnCount(2)
        self.headerItem().setText(0, "移動元")
        self.headerItem().setText(1, "移動後")
        self.setRootIsDecorated(False)
        self.setUniformRowHeights(True)
        self.setSelectionMode(qt.QAbstractItemView.SelectionMode.NoSelection)
        self.setEditTriggers(qt.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setHorizontalScrollMode(
            qt.QAbstractItemView.ScrollMode.ScrollPerPixel
        )
        self.setTextElideMode(qt.Qt.TextElideMode.ElideNone)
        for move in moves:
            qt.QTreeWidgetItem(self, [move.source, move.destination])

        # 短い名前でも左右を揃え、長い列だけ内容に合わせて広げる
        self.header().setMinimumSectionSize(220)
        self.header().setResizeContentsPrecision(-1)
        self.resizeColumnToContents(0)
        self.resizeColumnToContents(1)

    def sizeHint(self) -> qt.QSize:
        """件数に応じて初期の高さを決め、長い一覧も画面に収める。"""
        row_height = max(self.fontMetrics().height(), self.sizeHintForRow(0))
        rows = min(7, max(2, self.topLevelItemCount()))
        height = self.header().sizeHint().height() + rows * row_height
        return qt.QSize(480, height + 2 * self.frameWidth())


def choose_move_conflict(
    parent: qt.QWidget, preview: MovePreview
) -> MoveConflict | None:
    """移動全体に共通の同名処理を取得し、取り消した場合はNoneを返す。"""
    dialog = qt.QDialog(parent)
    dialog.setWindowTitle("同名グループの移動")
    layout = qt.QVBoxLayout(dialog)
    choice: MoveConflict | None = None

    def decide(action: MoveConflict) -> None:
        """押されたボタンの処理を記録して確認を終了する。"""
        nonlocal choice
        choice = action
        dialog.accept()

    try:
        layout.addWidget(
            qt.QLabel(
                "同名のグループがあります。どちらの方法で移動しますか？",
                dialog,
            )
        )
        # 同名の子グループを含め、処理ごとに異なる件数と結果を示す
        for title, moves in (
            ("連番を付ける", preview.renames),
            ("中身を統合する", preview.merges),
        ):
            layout.addSpacing(4)
            label = qt.QLabel(f"{title}（{len(moves)}件）", dialog)
            label.setStyleSheet("font-weight: bold")
            view = _MoveList(dialog, moves)
            view.setAccessibleName(title)
            label.setBuddy(view)
            layout.addWidget(label)
            layout.addWidget(view)

        layout.addWidget(
            qt.QLabel(
                "統合すると、一覧の移動元グループは削除されます。\n"
                "この操作は元に戻せません。",
                dialog,
            )
        )

        # Enterの押し間違いや閉じる操作では移動を実行しない
        buttons = qt.QHBoxLayout()
        buttons.addStretch()
        rename = qt.QPushButton("連番を付ける", dialog)
        merge = qt.QPushButton("中身を統合する", dialog)
        cancel = qt.QPushButton("キャンセル", dialog)
        for button in (rename, merge, cancel):
            button.setMinimumWidth(max(110, button.sizeHint().width()))
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        rename.clicked.connect(lambda: decide("rename"))
        merge.clicked.connect(lambda: decide("merge"))
        cancel.clicked.connect(dialog.reject)
        cancel.setDefault(True)
        cancel.setFocus()
        exec_dialog_near(dialog, qt.QCursor.pos(), track_child_messages=False)
        return choice
    finally:
        if qt.isValid(dialog):
            dialog.deleteLater()
