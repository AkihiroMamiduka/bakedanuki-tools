# coding: utf-8
"""通常版Cubeの色見本と、パレット・ピッカーからの一括入力。"""

from __future__ import annotations

from functools import partial

from bd_util.maya.ui import ColorIndexPalette, maya_standard_control_height
from bd_util.ui import qt

__all__ = ["ColorControls", "RGB_NAMES"]

RGB_NAMES = ("overrideColorR", "overrideColorG", "overrideColorB")


class ColorControls(qt.QWidget):
    """確定済みの色を表示し、色を選んだときだけ適用する属性をまとめて渡す。"""

    color_chosen = qt.Signal(object)

    def __init__(self, parent: qt.QWidget) -> None:
        """同じ位置でインデックスパレットとRGBの色見本を切り替える。"""
        super().__init__(parent)
        self.index_palette = ColorIndexPalette(self)
        self.index_palette.index_selected.connect(self._select_index)
        self.swatch = qt.QPushButton(self)
        self.swatch.setFixedHeight(maya_standard_control_height(self) + 6)
        self.swatch.setAccessibleName("RGBカラーを選択")
        self.swatch.setToolTip("クリックしてRGBカラーを選択")
        self.swatch.clicked.connect(self._open_picker)
        self._rgb = (0.0, 0.0, 0.0)
        self._color = qt.QColor()
        self._picker: qt.QtWidgets.QColorDialog | None = None
        layout = qt.QVBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.addWidget(self.index_palette)
        layout.addWidget(self.swatch)

    def set_rgb_mode(self, rgb: bool) -> None:
        """表示の切り替えだけを行い、両方式の設定値を維持する。"""
        if not rgb:
            self.close_picker()
        self.index_palette.setVisible(not rgb)
        self.swatch.setVisible(rgb)

    def set_rgb(self, red: float, green: float, blue: float) -> None:
        """色見本だけを表示域に収め、RGBの元の精度や範囲を維持する。"""
        self._rgb = red, green, blue
        color = qt.QColor.fromRgbF(
            *(max(0.0, min(1.0, value)) for value in self._rgb)
        )
        if color == self._color:
            return
        self._color = color
        # 明るい色と暗い色のどちらでも色番号とフォーカス枠を読めるようにする
        text = "black" if qt.QtGui.qGray(color.rgb()) >= 128 else "white"
        self.swatch.setText(color.name().upper())
        self.swatch.setStyleSheet(
            f"QPushButton {{ background-color: {color.name()}; color: {text};"
            " border: 1px solid palette(mid); }"
            f"QPushButton:hover, QPushButton:focus {{ border-color: {text}; }}"
        )

    def _select_index(self, index: int) -> None:
        """現在と同じ色番号のクリックでも全対象へ有効化と色の適用を要求する。"""
        self.color_chosen.emit(
            {
                "overrideEnabled": True,
                "overrideRGBColors": False,
                "overrideColor": index,
            }
        )

    def _open_picker(self) -> None:
        """確定までシーンへ書き込まず、Aはコントローラーごとに維持する。"""
        if self._picker is not None:
            self._picker.raise_()
            return
        picker = qt.QtWidgets.QColorDialog(self._color, self)
        picker.setOption(
            qt.QtWidgets.QColorDialog.ColorDialogOption.DontUseNativeDialog
        )
        picker.setWindowTitle("RGBカラーを選択")
        picker.setAttribute(qt.Qt.WidgetAttribute.WA_DeleteOnClose)
        self._picker = picker
        picker.finished.connect(partial(self._finish_picker, picker))
        picker.open()

    def _finish_picker(
        self, picker: qt.QtWidgets.QColorDialog, result: int
    ) -> None:
        """選択先が変わって閉じた場合やキャンセルでは何も変更しない。"""
        if self._picker is not picker:
            return
        self._picker = None
        if result != qt.QDialog.DialogCode.Accepted:
            return
        color = picker.currentColor()
        # 同じ色の明示的な再適用ではピッカーの8bit表示で丸めない
        rgb = self._rgb
        if color.rgb() != self._color.rgb():
            rgb = color.redF(), color.greenF(), color.blueF()
        self.color_chosen.emit(
            {
                "overrideEnabled": True,
                "overrideRGBColors": True,
                **dict(zip(RGB_NAMES, rgb)),
            }
        )

    def close_picker(self) -> None:
        """古いコントローラーへの操作を、新しい編集対象に持ち越さない。"""
        picker, self._picker = self._picker, None
        if picker is not None and qt.isValid(picker):
            picker.reject()
