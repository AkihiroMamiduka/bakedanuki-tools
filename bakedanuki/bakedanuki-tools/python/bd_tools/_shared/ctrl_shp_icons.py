# coding: utf-8
"""撮影に成功した形状の配布画像を表示中のツールで共有する。"""

from bd_util.maya import ctrl_shp
from bd_util.ui import qt

__all__ = ["icon_updates"]


class _IconUpdates(qt.QtCore.QObject):
    """撮影画面と編集画面が互いの起動状態を知らずに画像を更新できる通知。"""

    changed = qt.Signal(str, qt.QImage)

    def reload(self, name: ctrl_shp.ShapeName) -> None:
        """同じパスの古いPixmapを使わず、検証した1枚をそのまま配る。"""
        path = ctrl_shp.shape_definition(name).icon_path
        image = qt.QImage(str(path))
        if image.size() != qt.QSize(64, 64):
            raise ValueError(f"64pxの配布画像を読み込めません。\n{path}")
        self.changed.emit(name, image)


icon_updates = _IconUpdates()
