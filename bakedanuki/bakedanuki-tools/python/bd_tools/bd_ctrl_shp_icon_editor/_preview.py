# coding: utf-8
"""配布中のアイコンと同じ撮影手順で作った見本を並べる。"""

from __future__ import annotations

from typing import Final, Literal

from bd_util.maya import ctrl_shp
from bd_util.maya.ui import maya_standard_control_height
from bd_util.ui import (
    CollapsibleGroup,
    HorizontalSeparator,
    apply_standard_control_style,
    qt,
)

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


def _button_grid(group: CollapsibleGroup) -> qt.QGridLayout:
    """両グループでボタンの左右の位置と間隔を揃える。"""
    grid = qt.QGridLayout(group.content_widget)
    grid.setContentsMargins(0, 4, 0, 0)
    grid.setHorizontalSpacing(6)
    grid.setVerticalSpacing(4)
    grid.setColumnStretch(0, 1)
    grid.setColumnStretch(1, 1)
    return grid


class Preview(qt.QWidget):
    """上下の比較画像と、撮影方向または撮影できない理由を表示する。"""

    def __init__(self, parent: qt.QWidget) -> None:
        """ビュー直下の撮影方向と比較画像の下に、操作を役割ごとに並べる。"""
        super().__init__(parent)
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(8, 5, 8, 6)
        layout.setSpacing(4)

        # 長いエラーでもビューの幅を変えず、全文はツールチップで確認できる
        self.message = qt.QLabel(self)
        policy = qt.QSizePolicy.Policy
        self.message.setSizePolicy(policy.Ignored, policy.Preferred)
        self.message.setTextFormat(qt.Qt.TextFormat.PlainText)
        self.message.setAlignment(_CENTER)
        layout.addWidget(self.message)
        layout.addWidget(HorizontalSeparator(self))

        # 配布中の画像と調整中の見本をサイズごとに比較する
        grid = qt.QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(4)
        for col, size in enumerate(_SIZES, start=1):
            grid.addWidget(qt.QLabel(f"{size}px", self), 0, col, _CENTER)
        self.current = _row(self, grid, 1, "現在のアイコン")
        self.sample = _row(self, grid, 2, "調整中の見本")
        layout.addLayout(grid)

        # 撮影設定の受け渡しとファイルの読み書きをまとめる
        self.settings_group = CollapsibleGroup("撮影設定", self)
        settings = _button_grid(self.settings_group)
        content = self.settings_group.content_widget
        self._width_label = qt.QLabel("線幅", content)
        self.line_width_mode = qt.QComboBox(content)
        self.line_width_mode.addItem("自動調整")
        self.line_width_mode.addItem("ビューポートに合わせる")
        self._width_label.setBuddy(self.line_width_mode)
        apply_standard_control_style(
            self.line_width_mode, height=maya_standard_control_height(self)
        )
        self.line_width_mode.setToolTip(
            "自動調整では小さなアイコンでも見やすい太さに揃えます。\n"
            "ビューポートに合わせる場合は、本体の大きさに対する"
            "Draw Width の割合を使います。"
        )
        width_row = qt.QHBoxLayout()
        width_row.addWidget(self._width_label)
        width_row.addWidget(self.line_width_mode, 1)
        settings.addLayout(width_row, 0, 0, 1, 2)

        self.copy_button = qt.QPushButton("コピーする", content)
        self.paste_button = qt.QPushButton("貼り付ける", content)
        self.save_button = qt.QPushButton("保存する", content)
        self.load_button = qt.QPushButton("既存の設定を取得する", content)
        self.copy_button.setToolTip(
            "現在の向き、形状属性、描画スタイルと線幅の設定をJSONでコピーします。"
        )
        tip = (
            "撮影対象の形状属性、描画スタイルと persp に反映します。"
            "\nビューポートに合わせた設定では元の Draw Width も復元します。"
            "\n1回のUndoで戻せます。"
        )
        self.paste_button.setToolTip("クリップボードの撮影設定を" + tip)
        self.load_button.setToolTip("保存済みの撮影設定を" + tip)
        settings.addWidget(self.copy_button, 1, 0)
        settings.addWidget(self.paste_button, 1, 1)
        settings.addWidget(HorizontalSeparator(content), 2, 0, 1, 2)
        settings.addWidget(self.save_button, 3, 0)
        settings.addWidget(self.load_button, 3, 1)
        layout.addWidget(self.settings_group)

        # 画像を更新する操作は使用する設定を選べるように横に並べる
        self.capture_group = CollapsibleGroup("撮影", self)
        capture = _button_grid(self.capture_group)
        content = self.capture_group.content_widget
        self.recapture_button = qt.QPushButton("保存済みの設定で撮影", content)
        self.publish_button = qt.QPushButton("設定を保存して撮影", content)
        capture.addWidget(self.recapture_button, 0, 0)
        capture.addWidget(self.publish_button, 0, 1)
        layout.addWidget(self.capture_group)

        # グループの開閉と独立して、ファイルを書き換える操作だけを制限する
        self.file_buttons = (
            self.save_button,
            self.recapture_button,
            self.publish_button,
        )
        for button in self.file_buttons:
            button.setEnabled(False)
        self._missing_icon = False
        self._description = ""
        self._busy_name: str | None = None
        self._shape_name: str | None = None
        self.set_source(None)

    def show_line_width(self, visible: bool) -> None:
        """Fill や対象未指定の間は、選んだ線幅の方式を保ったまま欄を隠す。"""
        self._width_label.setVisible(visible)
        self.line_width_mode.setVisible(visible)

    def set_busy(self, name: str | None) -> None:
        """再撮影が終わるまで進捗を優先し、完了時は最新の構図の表示に戻す。"""
        self._busy_name = name
        self._update_message()

    def set_source(self, definition: ctrl_shp.ShapeDefinition | None) -> None:
        """確定した対象に応じて配布画像を読み直し、以前の見本を消す。"""
        self._shape_name = definition.name if definition is not None else None
        self.copy_button.setEnabled(definition is not None)
        self.paste_button.setEnabled(definition is not None)
        self.load_button.setEnabled(definition is not None)
        for label in self.current:
            label.clear()
        self._missing_icon = False
        if definition is None:
            self.show_line_width(False)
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
            self._update_message()

    def _update_message(self) -> None:
        """撮影状況や見本の向き、表示できない理由をビュー直下の1行に収める。"""
        text = self._description
        if self._busy_name is not None:
            text = f"{self._busy_name} を再撮影中…"
        elif self._missing_icon:
            text = "配布画像を読み込めません。 " + text
        self.message.setText(" ".join(text.splitlines()))
        self.message.setToolTip(text)

    def clear_sample(self, reason: str) -> None:
        """撮影条件と異なる見本を残さず、理由を案内する。"""
        for label in self.sample:
            label.clear()
        self._description = reason
        self._update_message()

    def set_sample(
        self, image: qt.QImage, settings: ctrl_shp.IconCaptureSettings
    ) -> None:
        """調整中の画像と、撮影に使った本体基準の角度を表示する。"""
        _display(self.sample, image)
        self._description = (
            f"方位角 {settings.azimuth:.1f}°　仰角 {settings.elevation:.1f}°　"
            f"ロール {settings.roll:.1f}°"
        )
        self._update_message()
