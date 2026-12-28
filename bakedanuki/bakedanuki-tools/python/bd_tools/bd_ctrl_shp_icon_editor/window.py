# coding: utf-8
"""標準の透視カメラを使ってアイコンの構図を調整するウィンドウ。"""

from __future__ import annotations

from maya import cmds
from maya.api import OpenMaya as om

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import (
    MayaCallbackRegistry,
    ModelEditorWidget,
    NodePicker,
    register_open_tool,
    unregister_open_tool,
)
from bd_util.ui import qt

from .._dev.reopen_targets import CTRL_SHP_ICON_EDITOR_REOPEN
from . import _sharing
from ._preview import Preview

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
        self.resize(480, 620)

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
        self.viewport.setMinimumSize(264, 264)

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
        self.source_type_label = qt.QLabel(self)
        self.source_type_label.setAlignment(qt.Qt.AlignmentFlag.AlignCenter)
        self.source_type_label.setContentsMargins(0, 0, 0, 5)
        layout.addWidget(self.source_type_label)
        layout.addWidget(self.viewport, 1)
        self.preview = Preview(self)
        self.preview_button = self.preview.button
        layout.addWidget(self.preview)

        # カメラ操作や属性の連続変更が落ち着いてから、最新の条件で1回だけ撮影する
        self._watch = MayaCallbackRegistry(self)
        self._last: ctrl_shp.IconCaptureSettings | None = None
        self._timer = qt.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._update_when_idle)
        self.preview_button.clicked.connect(self.refresh_preview)
        self.preview.copy_button.clicked.connect(self._copy_settings)
        self.preview.paste_button.clicked.connect(self._paste_settings)
        self.preview.load_button.clicked.connect(self._load_settings)
        self.preview.save_button.clicked.connect(self._save_settings)
        self.source_picker.changed.connect(self._source_changed)

        # 親の破棄でcloseEventを経由しない場合にも再表示の登録を外す
        token = self._reopen_token = object()
        self.destroyed.connect(lambda: _unregister(token))

    @property
    def source(self) -> om.MObject | None:
        """撮影条件を読み取る本体を返す。未指定または削除済みなら `None`。"""
        return self.source_picker.node

    def capture_settings(self) -> ctrl_shp.IconCaptureSettings:
        """現在の静的な形状属性と、本体から見た標準カメラの向きを取得する。"""
        source = self.source
        if source is None:
            raise ValueError("撮影対象の bdCtrlShp 本体を指定してください。")
        return ctrl_shp.icon_capture.settings_from_camera(source, "|persp")

    def _copy_settings(self) -> None:
        """見本の更新待ちでも、クリック時点の構図を取得する。"""
        try:
            _sharing.copy_settings(self.capture_settings())
        except (ValueError, RuntimeError) as error:
            qt.QMessageBox.warning(
                self, "撮影情報をコピーできません", str(error)
            )
            return
        self._notify(self.preview.copy_button, "撮影情報をコピーしました")

    def _notify(self, button: qt.QPushButton, text: str) -> None:
        """次の作業を妨げないよう、操作したボタンのそばに結果を短く表示する。"""
        qt.QtWidgets.QToolTip.showText(
            button.mapToGlobal(button.rect().topLeft()), text, button
        )

    def _shape_name(self, source: om.MObject) -> ctrl_shp.ShapeName:
        """撮影対象の実体から通常版・変形版に共通の形状名を得る。"""
        node_type = om.MFnDependencyNode(source).typeName
        name = ctrl_shp.ShapeNode(source, node_type).shape_type
        if name is None:
            raise ValueError("撮影対象の本体を指定してください。")
        return name

    def _update_save_button(self) -> None:
        """対象や開発環境を確認できない場合はファイル更新だけを無効にする。"""
        button = self.preview.save_button
        button.setEnabled(False)
        source = self.source
        if source is None:
            button.setToolTip("撮影対象を指定してください。")
            return
        try:
            name = self._shape_name(source)
            ctrl_shp.icon_capture.development_root(name)
        except (OSError, ValueError, RuntimeError) as error:
            button.setToolTip(
                "開発用の bakedanuki-util を確認できないため、"
                f"ファイルを更新できません。\n{error}"
            )
            return
        button.setToolTip(
            f"{name} の撮影設定を上書きします。アイコン画像は変更しません。"
            "\nファイルの変更はMayaのUndoでは戻せません。"
        )
        button.setEnabled(True)

    def _save_settings(self) -> None:
        """見本を作れる最新の条件を、選択した形状の設定ファイルに保存する。"""
        source = self.source
        if source is None or self.is_disposed:
            return
        settings = self._refresh(force=False)
        if settings is None:
            qt.QMessageBox.warning(
                self, "撮影設定を保存できません", self.preview.message.text()
            )
            return
        try:
            name = self._shape_name(source)
            ctrl_shp.icon_capture.save_settings(name, settings)
        except (OSError, ValueError, RuntimeError, OverflowError) as error:
            self._update_save_button()
            qt.QMessageBox.warning(
                self, "撮影設定を保存できません", str(error)
            )
            return
        self._notify(
            self.preview.save_button, f"{name} の撮影設定を保存しました"
        )

    def _paste_settings(self) -> None:
        """同じ形状の通常版と変形版の間で撮影条件を受け渡す。"""
        self._read_settings(saved=False)

    def _load_settings(self) -> None:
        """指定した本体の配布設定だけをその都度読み直す。"""
        self._read_settings(saved=True)

    def _read_settings(self, *, saved: bool) -> None:
        """見本を作れることを確認してから、形状とカメラをまとめて更新する。"""
        source = self.source
        if source is None or self.is_disposed:
            return
        try:
            name = self._shape_name(source)
            settings = (
                ctrl_shp.icon_capture_settings(name)
                if saved
                else _sharing.pasted_settings()
            )
            if name != settings.shape_type:
                raise ValueError(
                    f"撮影対象は {name} です。"
                    f"{settings.shape_type} の設定は使えません。"
                )

            # 見切れや撮影失敗のときは、シーンにも比較欄にも反映しない
            capture = ctrl_shp.icon_capture
            image = capture.capture_preview(self.viewport.panel, settings)
            capture.apply_settings(source, "|persp", settings)
        except (OSError, ValueError, RuntimeError, OverflowError) as error:
            qt.QMessageBox.warning(
                self, "撮影情報を読み込めません", str(error)
            )
            return

        # 角度の別表現や格納精度の違いはシーンの実値に揃え、二重撮影を避ける
        self._timer.stop()
        self._last = self.capture_settings()
        self.preview.set_sample(image, self._last)

    def _source_changed(self) -> None:
        """有効な本体だけを監視し、通常版と変形版を型名で区別する。"""
        self._timer.stop()
        self._watch.remove_many(self._watch.callback_ids)
        self._last = None
        self._update_save_button()
        source = self.source
        if source is None:
            self.source_type_label.clear()
            self.preview.set_source(None)
            return
        name = om.MFnDependencyNode(source).typeName
        self.source_type_label.setText(name)
        self.preview.set_source(ctrl_shp.definition_for_node_type(name))

        # 上位階層の回転も対象にする。通知内ではノードを編集しない
        path = om.MDagPath.getAPathTo(source)
        self._watch_node(om.MSelectionList().add("|persp").getDependNode(0))
        while path.length():
            self._watch_node(path.node())
            path.pop()
        self._schedule()

    def _watch_node(self, node: om.MObject) -> None:
        """ワールド行列の評価を待たず、属性への書き込み時に更新を予約する。"""
        self._watch.register(
            om.MNodeMessage.addAttributeChangedCallback(node, self._attribute)
        )

    def _attribute(self, message: int, *_args: object) -> None:
        """撮影条件の読み取りによる評価通知は無視する。"""
        if message & om.MNodeMessage.kAttributeSet:
            self._schedule()

    def _schedule(self, *_args: object) -> None:
        """入力中の変更通知をまとめる。"""
        if not self._watch.is_disposed:
            self._timer.start()

    def _update_when_idle(self) -> None:
        """再生・ドラッグ中に一時ノードを作成しない。"""
        if self.is_disposed or not self.isVisible() or self.isMinimized():
            return
        if qt.QApplication.mouseButtons() or cmds.play(query=True, state=True):
            self._schedule()
            return
        self._refresh(force=False)

    def refresh_preview(self) -> None:
        """現在の構図で再撮影する。失敗した場合は見本の代わりに理由を表示する。"""
        self._update_save_button()
        self._refresh(force=True)

    def _refresh(self, *, force: bool) -> ctrl_shp.IconCaptureSettings | None:
        """同じ構図の見本を再利用し、保存時も更新待ちの編集まで反映する。"""
        self._timer.stop()
        if self.is_disposed or self.source is None:
            return None
        try:
            settings = self.capture_settings()
            if force or settings != self._last:
                image = ctrl_shp.icon_capture.capture_preview(
                    self.viewport.panel, settings
                )
                self.preview.set_sample(image, settings)
                self._last = settings
            return settings
        except (RuntimeError, ValueError, OverflowError) as error:
            self._last = None
            self.preview.clear_sample(str(error))
            return None

    def showEvent(self, event: qt.QtGui.QShowEvent) -> None:
        """最小化中にカメラが動いた場合も、復帰後に見本を更新する。"""
        super().showEvent(event)
        if self.source is not None:
            self._schedule()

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
        self._timer.stop()
        self._watch.dispose()
        self.source_picker.dispose()
        self.viewport.dispose()
        super().closeEvent(event)
