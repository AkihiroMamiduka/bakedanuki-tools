# coding: utf-8
"""配布中のアイコンと同じ撮影手順で作った見本を並べる。"""

from __future__ import annotations

from typing import Final, Literal

from bd_util.maya import ctrl_shp
from bd_util.ui import qt

_SIZES: Final[tuple[Literal[16, 32, 64], ...]] = (16, 32, 64)
_CENTER = qt.Qt.AlignmentFlag.AlignCenter


def _row(
    parent: qt.QWidget, grid: qt.QGridLayout, row: int, title: str
) -> tuple[qt.QLabel, ...]:
    """同じサイズの画像が上下に揃うように、共通の列に配置する。"""
    grid.addWidget(qt.QLabel(title, parent), row, 0)
    images: list[qt.QLabel] = []
    for col, size in enumerate(_SIZES, start=1):
        label = qt.QLabel(parent)
        label.setFixedSize(size, size)
        grid.addWidget(label, row, col, _CENTER)
        images.append(label)
    return tuple(images)


def _display(labels: tuple[qt.QLabel, ...], image: qt.QImage) -> None:
    """一度撮影した配布サイズの画像から各表示用の見本を作る。"""
    for label, size in zip(labels, _SIZES):
        sample = ctrl_shp.icon_capture.preview_image(image, size)
        label.setPixmap(qt.QPixmap.fromImage(sample))


class Preview(qt.QWidget):
    """上下の比較画像と、撮影方向または撮影できない理由を表示する。"""

    def __init__(self, parent: qt.QWidget) -> None:
        """2つの画像欄の下に手動の更新操作を配置する。"""
        super().__init__(parent)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 6)
        layout.setSpacing(6)
        grid = qt.QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        for col, size in enumerate(_SIZES, start=1):
            grid.addWidget(qt.QLabel(f"{size}px", self), 0, col, _CENTER)
        self.current = _row(self, grid, 1, "現在のアイコン")
        self.sample = _row(self, grid, 2, "調整中の見本")
        layout.addLayout(grid)

        # 読み込みエラーが長い場合もビューの横幅を変えない
        controls = qt.QHBoxLayout()
        self.message = qt.QLabel(self)
        policy = qt.QtWidgets.QSizePolicy.Policy
        self.message.setSizePolicy(policy.Ignored, policy.Preferred)
        self.message.setTextFormat(qt.Qt.TextFormat.PlainText)
        controls.addWidget(self.message, 1)
        self._busy = qt.QLabel(self)
        self._busy.setSizePolicy(policy.Ignored, policy.Preferred)
        self._busy.hide()
        controls.addWidget(self._busy, 1)
        self.button = qt.QPushButton("プレビューを更新", self)
        controls.addWidget(self.button)
        layout.addLayout(controls)
        # 配布ファイルと同じ形式で、下段の撮影条件を共有する
        actions = qt.QHBoxLayout()
        self.copy_button = qt.QPushButton("撮影情報をコピーする", self)
        self.paste_button = qt.QPushButton("撮影情報を貼り付ける", self)
        self.load_button = qt.QPushButton(
            "現在のアイコンの撮影設定を取得", self
        )
        self.copy_button.setToolTip(
            "現在の向きと形状属性をJSONでコピーします。"
        )
        tip = "撮影対象の形状属性と persp に反映します。1回のUndoで戻せます。"
        self.paste_button.setToolTip(tip)
        self.load_button.setToolTip(tip)
        actions.addWidget(self.copy_button)
        actions.addWidget(self.paste_button)
        actions.addWidget(self.load_button)
        layout.addLayout(actions)

        # 配布ファイルを変更する操作は、撮影情報を共有する行と分ける
        self.save_button = qt.QPushButton("撮影設定を保存", self)
        self.recapture_button = qt.QPushButton("保存済みの設定で再撮影", self)
        self.publish_button = qt.QPushButton("保存してアイコンを更新", self)
        self.file_buttons = (
            self.save_button,
            self.recapture_button,
            self.publish_button,
        )
        updates = qt.QHBoxLayout()
        for button in self.file_buttons:
            button.setEnabled(False)
            updates.addWidget(button)
        layout.addLayout(updates)
        self._missing_icon = False
        self._description = ""
        self._shape_name: str | None = None
        self.set_source(None)

    def set_busy(self, name: str | None) -> None:
        """見本の更新中も、再撮影中の形状名を表示し続ける。"""
        self._busy.setText(f"{name} を再撮影中…" if name else "")
        self._busy.setVisible(name is not None)
        self.message.setVisible(name is None)

    def set_source(self, definition: ctrl_shp.ShapeDefinition | None) -> None:
        """確定した対象に応じて配布画像を読み直し、以前の見本を消す。"""
        self._shape_name = definition.name if definition is not None else None
        self.button.setEnabled(definition is not None)
        self.copy_button.setEnabled(definition is not None)
        self.paste_button.setEnabled(definition is not None)
        self.load_button.setEnabled(definition is not None)
        for label in self.current:
            label.clear()
        self._missing_icon = False
        if definition is None:
            self.clear_sample("撮影対象を指定してください")
            return
        image = qt.QImage(str(definition.icon_path))
        if image.size() == qt.QSize(64, 64):
            _display(self.current, image)
        else:
            self._missing_icon = True
        self.clear_sample("プレビューを準備中…")

    def refresh_icon(self, name: ctrl_shp.ShapeName, image: qt.QImage) -> None:
        """現在も同じ形状を比較中なら、調整中の見本を保って上段だけを更新する。"""
        if self._shape_name != name:
            return
        _display(self.current, image)
        if self._missing_icon:
            self._missing_icon = False
            self._status(self._description)

    def _status(self, text: str) -> None:
        """配布画像が読めない場合も、調整中の見本を独立して表示する。"""
        self._description = text
        if self._missing_icon:
            text = "配布画像を読み込めません。 " + text
        self.message.setText(text)
        self.message.setToolTip(text)

    def clear_sample(self, reason: str) -> None:
        """撮影条件と異なる見本を残さず、理由を案内する。"""
        for label in self.sample:
            label.clear()
        self._status(reason)

    def set_sample(
        self, image: qt.QImage, settings: ctrl_shp.IconCaptureSettings
    ) -> None:
        """調整中の画像と、撮影に使った本体基準の角度を表示する。"""
        _display(self.sample, image)
        self._status(
            f"方位角 {settings.azimuth:.1f}°　仰角 {settings.elevation:.1f}°　"
            f"ロール {settings.roll:.1f}°"
        )
