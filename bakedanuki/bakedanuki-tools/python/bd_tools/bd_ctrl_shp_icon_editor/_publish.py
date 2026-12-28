# coding: utf-8
"""保存済みの撮影条件で、1形状のアイコンを非同期に更新する。"""

from __future__ import annotations

from typing import Protocol, cast

from bd_util.maya import ctrl_shp
from bd_util.ui import qt

_JOB_NAME = "bdCtrlShpIconEditorPublishJob"


class _ProcessArguments(Protocol):
    """Maya 2027のQt型定義で型が欠けている引数リストを補う。"""

    def start(self, program: str, arguments: list[str], /) -> None:
        """実行ファイルと引数を個別に渡して起動する。"""
        ...


def active_job() -> PublishJob | None:
    """画面を開き直した場合も、同じMayaで実行中の生成コマンドを探す。"""
    app = qt.QApplication.instance()
    if app is None:
        return None
    # 開発リロードを挟むとPythonのクラスが変わるため、Qtの型と専用名で探す
    job = app.findChild(
        qt.QtCore.QProcess,
        _JOB_NAME,
        qt.Qt.FindChildOption.FindDirectChildrenOnly,
    )
    return cast("PublishJob | None", job)


class PublishJob(qt.QtCore.QProcess):
    """画面の終了とは独立して、生成コマンドがPNGを反映するまで待つ。"""

    completed = qt.Signal(str)

    def __init__(self, name: ctrl_shp.ShapeName, *, saved: bool) -> None:
        """実行前に開発環境を再確認し、年版と対象を固定する。"""
        command = ctrl_shp.icon_capture.publish_command(name)
        super().__init__(qt.QApplication.instance())
        self.setObjectName(_JOB_NAME)
        self.shape_type: ctrl_shp.ShapeName = name
        self.saved = saved
        self.display_error = ""
        self._command = command
        self.errorOccurred.connect(self._failed_to_start)
        self.finished.connect(self._finished)

    def launch(self) -> None:
        """完了通知の接続後にシェルを介さず生成スクリプトを起動する。"""
        program, *arguments = self._command
        cast(_ProcessArguments, self).start(program, arguments)

    def _failed_to_start(self, error: qt.QtCore.QProcess.ProcessError) -> None:
        """終了通知のない起動失敗だけをここで処理する。"""
        if error == self.ProcessError.FailedToStart:
            self._complete(self.errorString())

    def _finished(self) -> None:
        """撮影専用Mayaの終了待ちの警告と、コマンド自体の失敗を区別する。"""
        if (
            self.exitStatus() == self.ExitStatus.NormalExit
            and self.exitCode() == 0
        ):
            # 起動後の開発リロードで再生成された画面にも、現在の通知先から配る
            from .._shared.ctrl_shp_icons import icon_updates

            try:
                icon_updates.reload(self.shape_type)
            except (OSError, ValueError, RuntimeError) as error:
                # ファイル更新後の読み込み失敗を、生成コマンドの失敗と区別する
                self.display_error = str(error)
            self._complete("")
            return

        # 例外の末尾を表示し、長いログでダイアログが画面からはみ出すのを防ぐ
        detail = bytes(self.readAllStandardError().data()).decode(
            "utf-8", "replace"
        )
        reason = "\n".join(detail.strip().splitlines()[-3:])[-500:]
        self._complete(reason or f"生成コマンドの終了コード {self.exitCode()}")

    def _complete(self, error: str) -> None:
        """終了通知から再試行できるように実行中の登録を先に外す。"""
        self.setObjectName("")
        self.deleteLater()
        self.completed.emit(error)
