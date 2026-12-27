# coding: utf-8
"""標準の透視カメラを使ってアイコンの構図を調整するウィンドウ。"""

from __future__ import annotations

from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import (
    ModelEditorWidget,
    NodePicker,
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

        # パネル生成前に親レイアウトを命名し、終了時の MEL パスに空の階層を作らない
        layout = qt.QVBoxLayout(self)
        layout.setObjectName("bdCtrlShpIconEditorLayout")
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # リグ内の同名カメラと区別して、シーン直下の標準カメラを使う
        try:
            self.viewport = ModelEditorWidget(self, camera="|persp")
        except Exception:
            self.deleteLater()
            raise
        self.viewport.setMinimumSize(256, 256)

        # 指定した本体の設定だけを読み、調整用ビューの表示対象は変えない
        self.source_picker = NodePicker(
            self, node_resolver=ctrl_shp.icon_capture.resolve_source
        )
        self.source_picker.line_edit.setPlaceholderText(
            "bdCtrlShp 本体または親ノード"
        )
        self.source_picker.rejected.connect(self._warn_source)
        label = qt.QLabel("撮影対象", self)
        label.setBuddy(self.source_picker.line_edit)
        row = qt.QHBoxLayout()
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(6)
        row.addWidget(label)
        row.addWidget(self.source_picker, 1)
        layout.addLayout(row)
        layout.addWidget(self.viewport, 1)

        # 親の破棄でcloseEventを経由しない場合にも再表示の登録を外す
        token = self._reopen_token = object()
        self.destroyed.connect(lambda: _unregister(token))

    @property
    def source(self) -> om.MObject | None:
        """撮影条件を読み取る本体を返す。未指定または削除済みなら `None`。"""
        return self.source_picker.node

    def capture_settings(self) -> ctrl_shp.IconCaptureSettings:
        """現在の静的な形状属性を取得する。撮影角度は既定の0度とする。"""
        source = self.source
        if source is None:
            raise ValueError("撮影対象の bdCtrlShp 本体を指定してください。")
        return ctrl_shp.icon_capture.settings_from_source(source)

    def _warn_source(self, reason: str) -> None:
        """直前の指定を保ったまま、指定できる対象を案内する。"""
        qt.QMessageBox.warning(
            self,
            "撮影対象を指定できません",
            f"{reason}\n\nbdCtrlShp 本体またはその親ノードを指定してください。",
        )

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
        """Qtの遅延破棄より先に、対象の監視と専用パネルを解放する。"""
        _unregister(self._reopen_token)
        self.source_picker.dispose()
        self.viewport.dispose()
        super().closeEvent(event)
