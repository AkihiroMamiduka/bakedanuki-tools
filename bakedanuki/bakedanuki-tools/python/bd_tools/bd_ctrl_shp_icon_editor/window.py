# coding: utf-8
"""標準の透視カメラを使ってアイコンの構図を調整するウィンドウ。"""

from __future__ import annotations

from bd_util.maya.ui import (
    ModelEditorWidget,
    register_open_tool,
    unregister_open_tool,
)
from bd_util.ui import qt

from .._dev.reopen_targets import CTRL_SHP_ICON_EDITOR_REOPEN

__all__ = ["CtrlShpIconEditorWindow"]


def _unregister(token: object) -> None:
    """遅れて届いた破棄通知では、新しい画面の再表示登録を残す。"""
    owner, tool_id, _, _ = CTRL_SHP_ICON_EDITOR_REOPEN
    unregister_open_tool(owner, tool_id, token=token)


class CtrlShpIconEditorWindow(qt.QWidget):
    """シーンの `persp` を共有し、表示設定を専用ビューに分離する。"""

    def __init__(self, parent: qt.QWidget | None = None) -> None:
        """Maya本体を親とする独立した調整用ウィンドウを作る。"""
        super().__init__(parent, qt.Qt.WindowType.Window)
        self.setObjectName("bdCtrlShpIconEditorWindow")
        self.setWindowTitle("bdCtrlShpIconEditor")
        self.resize(480, 480)

        # リグ内の同名カメラと区別して、シーン直下の標準カメラを使う
        try:
            self.viewport = ModelEditorWidget(self, camera="|persp")
        except Exception:
            self.deleteLater()
            raise
        self.viewport.setMinimumSize(256, 256)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.viewport)

        # 親の破棄でcloseEventを経由しない場合にも再表示の登録を外す
        token = self._reopen_token = object()
        self.destroyed.connect(lambda: _unregister(token))

    @property
    def is_disposed(self) -> bool:
        """専用のモデルパネルを解放済みか返す。"""
        return self.viewport.is_disposed

    def register_reopen(self) -> None:
        """開発リロード後に新しいモジュールから画面を開き直す。"""
        register_open_tool(
            *CTRL_SHP_ICON_EDITOR_REOPEN, token=self._reopen_token
        )

    def closeEvent(self, event: qt.QCloseEvent) -> None:
        """Qtの遅延破棄より先に、表示対象リストとモデルパネルを解放する。"""
        _unregister(self._reopen_token)
        self.viewport.dispose()
        super().closeEvent(event)
