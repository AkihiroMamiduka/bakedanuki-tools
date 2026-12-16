# coding: utf-8
"""移動で同名になるグループの連番付与と統合の結果を比較する。"""

from __future__ import annotations

from bd_util.maya.ui import get_ui_settings_file
from bd_util.ui import exec_dialog_near, qt

from ._hierarchy import GroupMove, MoveConflict, MovePreview

__all__ = ["choose_move_conflict", "save_move_conflict"]

_SETTINGS_KEY = "preferences/main/move_conflict"


def _settings() -> qt.QSettings:
    """シーンやリグをまたいで使うMayaユーザーの操作設定を開く。"""
    path = get_ui_settings_file("bd_ctrl_shp_editor/preferences/main")
    return qt.QSettings(str(path), qt.QSettings.Format.IniFormat)


def save_move_conflict(choice: MoveConflict) -> bool:
    """ツリーの移動が成功した後に、実行した解決方法だけを保存する。"""
    settings = _settings()
    settings.setValue(_SETTINGS_KEY, choice)
    settings.sync()
    return settings.status() == qt.QSettings.Status.NoError


class _MoveList(qt.QTreeWidget):
    """移動元と移動後のロングネームを左右で比較する一覧。"""

    def __init__(self, parent: qt.QWidget, preview: MovePreview) -> None:
        """両候補の長い名前に合わせて初期幅を決め、切り替え後も列幅を保つ。"""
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
        # 表示方法を変えても、長い名前を横スクロールで最後まで確認できるようにする
        moves = preview.renames + preview.merges
        self._max_rows = max(len(preview.renames), len(preview.merges))
        measure = self.fontMetrics().horizontalAdvance
        source = max(measure(move.source) for move in moves)
        destination = max(measure(move.destination) for move in moves)
        self.setColumnWidth(0, max(220, source + 16))
        self.setColumnWidth(1, max(220, destination + 16))

    def set_moves(self, moves: tuple[GroupMove, ...]) -> None:
        """選択した解決方法で変わるグループだけを一覧に表示する。"""
        self.clear()
        for move in moves:
            qt.QTreeWidgetItem(self, [move.source, move.destination])

    def sizeHint(self) -> qt.QSize:
        """件数に応じて初期の高さを決め、長い一覧も画面に収める。"""
        row_height = max(self.fontMetrics().height(), self.sizeHintForRow(0))
        rows = min(10, max(4, self._max_rows))
        height = self.header().sizeHint().height() + rows * row_height
        return qt.QSize(480, height + 2 * self.frameWidth())

    def resizeEvent(self, event: qt.QtGui.QResizeEvent) -> None:
        """片方だけ縦にあふれる場合も、スクロールバーの分だけ列幅が変わるのを防ぐ。"""
        super().resizeEvent(event)
        policy = qt.Qt.ScrollBarPolicy
        height = self._max_rows * self.sizeHintForRow(0)
        self.setVerticalScrollBarPolicy(
            policy.ScrollBarAlwaysOn
            if height > self.viewport().height()
            else policy.ScrollBarAsNeeded
        )


def choose_move_conflict(
    parent: qt.QWidget, preview: MovePreview
) -> MoveConflict | None:
    """移動全体に共通の同名処理を取得し、取り消した場合はNoneを返す。"""
    dialog = qt.QDialog(parent)
    dialog.setWindowTitle("同名グループの移動")
    layout = qt.QVBoxLayout(dialog)
    try:
        question = qt.QLabel(
            "同名グループがあります。どちらの方法で移動しますか？"
            "（この操作は元に戻せません。）",
            dialog,
        )
        question.setWordWrap(True)
        layout.addWidget(question)
        method = qt.QComboBox(dialog)
        method.setAccessibleName("解決方法")
        question.setBuddy(method)
        rename = "連番を付ける"
        merge = "中身を統合する"
        method.addItem(f"{rename}（{len(preview.renames)}件）", "rename")
        method.addItem(f"{merge}（{len(preview.merges)}件）", "merge")
        if _settings().value(_SETTINGS_KEY, "rename", str) == "merge":
            method.setCurrentIndex(1)
        layout.addWidget(method)
        view = _MoveList(dialog, preview)
        layout.addWidget(view, 1)

        # 注意文を隠しているときも、一覧とボタンの位置を変えない
        warning = qt.QLabel(
            "統合すると、一覧の移動元グループは削除されます。", dialog
        )
        warning.setWordWrap(True)
        policy = warning.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        warning.setSizePolicy(policy)
        layout.addWidget(warning)

        # Enterの押し間違いや閉じる操作では移動を実行しない
        buttons = qt.QHBoxLayout()
        buttons.addStretch()
        execute = qt.QPushButton(merge, dialog)
        cancel = qt.QPushButton("キャンセル", dialog)
        width = max(110, execute.sizeHint().width(), cancel.sizeHint().width())
        for button in (execute, cancel):
            button.setFixedWidth(width)
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        execute.clicked.connect(dialog.accept)
        cancel.clicked.connect(dialog.reject)
        cancel.setDefault(True)
        cancel.setFocus()

        def update_preview() -> None:
            """一覧、注意文と実行ボタンをプルダウンの選択に揃える。"""
            merging = method.currentData() == "merge"
            view.set_moves(preview.merges if merging else preview.renames)
            view.setAccessibleName(merge if merging else rename)
            warning.setVisible(merging)
            execute.setText(merge if merging else rename)

        method.currentIndexChanged.connect(update_preview)
        update_preview()
        result = exec_dialog_near(
            dialog, qt.QCursor.pos(), track_child_messages=False
        )
        if result != qt.QDialog.DialogCode.Accepted or not qt.isValid(method):
            return None
        return "merge" if method.currentData() == "merge" else "rename"
    finally:
        if qt.isValid(dialog):
            dialog.deleteLater()
