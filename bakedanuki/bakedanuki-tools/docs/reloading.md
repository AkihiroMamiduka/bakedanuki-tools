# Reloading

## Basic Usage

tools だけを変更した場合です。

```python
import bd_tools

bd_tools.reload_package()
```

同時に util も変更した場合は、依存先を先に reload します。

```python
bd_tools.reload_package(reload_util=True)
```

Mayaで`bd_tools`のWindowを開いている間は、`bd_util.reload_package()`を単独で
実行しません。Windowやcallbackが保持する古いutilのclass参照は自動更新されず、
選択追従などに不整合が生じます。utilを変更した場合は上記のtools側入口を使い、
Windowの破棄から再表示までまとめて実行します。

必要な場合だけ `__pycache__` も削除できます。

```python
bd_tools.reload_package(clear_pycache=True)
```

### bdCtrlShpEditorで形状を置換した後の再読み込み

`bd_tools.reload_package(reload_util=True)` でPython側を更新しても、
Mayaに登録済みの `bdUtilCommands` は自動で再登録されません。
古いコマンドを残したまま再び置換すると、旧版のクラスと再読み込み後のクラスが混在し、
「置換元がシェイプではありません。」や `Unsupported node type` が出ることがあります。
toolsだけを変更した場合は `bd_tools.reload_package()` を使います。

utilも更新する場合、作業中のシーンは保存し、Mayaを再起動すると確実です。
開発用の使い捨てシーンでは、utilの `docs/maya/mpx_command.md` にある
「開発中のplug-in再読み込み」に従い、先にコマンドプラグインを解除する方法もあります。
この手順ではUndo履歴が消えます。Editorが自動で履歴を消すことはありません。

## ヘルプ対応表の再読み込み

`bd_tools.help`は初回読込時に同梱`pages.json`を検証し、読み取り専用の`PAGES`へ
保持します。ファイルを書き換えただけでは更新せず、toolsの正規reloadで作り直します。
初回importと、ヘルプを利用していない状態のreloadはutil・Maya・Qtを読み込みません。

ページ対応表だけを変更した場合は`bd_tools.reload_package()`、utilの`site.json`や
URL処理も変更した場合は`bd_tools.reload_package(reload_util=True)`を使用します。
定数や個別moduleを変数に保持していた場合は、reload後に取り直してください。
ヘルプメニューは再生成したWidgetへ一度だけ接続し、再表示でもブラウザーを開きません。

## External State Lifecycle

Python module を `sys.modules` から外すだけでは、次の Maya 外部状態は破棄されません。

- Qt Window と controller
- workspaceControl
- Maya callback
- scriptJob
- signal connection
- timer やその他の process state
- `bakedanuki > tools` のメニュー項目

外部状態を作成する module は、再読込前に必要な終了処理を登録します。

```python
import bd_tools


def dispose() -> None:
    """このmoduleが所有するUIとcallbackを破棄する。"""
    controller.dispose()


bd_tools.register_reload_disposer(dispose)
```

同じ callable は重複登録されません。終了処理は登録と逆順に一度だけ実行されます。
一部が失敗した場合も残りを実行し、最後に `ReloadDisposalError` でまとめて通知します。
破棄が不完全な状態では reload を続行しません。

## Reload Order

`reload_util=True` の順序です。

1. 開いているtoolsの再表示先をutilの共通UI基盤から文字列として取得
2. tools が登録した外部状態の終了処理
3. `bd_util.reload_package()`
4. `bd_tools` 配下の古い module 参照を削除
5. `bd_tools` の再 import
6. 登録されていたtoolsメニューをMELコマンドで再作成
7. 新しいutilから、リロード前に開いていたtoolsだけを再表示

toolsだけをreloadする場合も、1、2、4、5、6、7の順に実行します。タイトルバーや
`close()`で閉じたtoolは再表示しません。再表示が失敗したtoolがあっても残りを試し、
失敗内容を例外で通知します。Mayaの起動時復元は従来どおり`uiScript`へ任せます。
メニュー未登録の状態でreloadした場合、メニューは自動登録しません。
Shelfやマーキングメニューへ保存したMEL起動コマンドは、毎回importして現在の公開
`show()`を取得します。メニューの有無に依存せず、reload後も同じ文字列を使用できます。
Widget生成を後回しにしたdockは、tools側で定義したworkspaceControl名から検出します。
開発reload時のタブ位置やアクティブなタブの完全復元は対象外です。

Maya Script Editor が保持する古い `bd_tools` 変数にも、新しい package 内容を反映します。
ただし個別 module や class instance を別変数へ保持していた場合、その参照は自動更新されません。

各ツールの親packageは公開APIを属性参照時に遅延解決し、解決後の参照を保持します。
reloadでは親packageと`icon`を含む子moduleをまとめて再作成するため、
新しいpackageからの参照は新しい関数・class・`icon.MENU`へ切り替わります。
アイコンだけを読み込んだ状態でreloadしてもUI本体を読み込む必要はありません。
画像定数はutilの`resolve_relative_path()`で解決します。関数を追加・変更した初回は
`reload_util=True`でutilも先に再作成し、各`icon`が新しい関数を参照する状態にします。

現在の`bd_tools.reload_package(reload_util=True)`が退避・再表示するのは
`bd_tools`が所有するtoolだけです。将来`bd_rig`や`bd_physics`など別packageのUIも
起動する場合、utilの単独reloadやこの入口だけでは、他packageの古い参照とUIを
更新できません。変更したpackageと、それを参照する稼働中のpackageを対象に、
全対象の表示情報を退避→依存する側から外部状態を破棄→依存先からreload→
新しいmoduleから再表示、という一括入口を必要になった時点で整備します。
例えばrigがtoolsを利用する場合のreload順はutil→tools→rigです。
一括入口を用意するまでは、複数packageのUIを同時起動しているMayaで依存先を
reloadする必要が生じたら、Mayaを再起動します。

## 新しいtoolを再表示対象に追加する

1. `show()`とdockの`restore()`が成功した後、
   `bd_util.maya.ui.register_open_tool()`で
   `owner="bd_tools"`、固有のtool ID、import可能な再表示module/function名、
   Windowごとの`token`を登録します。再表示関数は引数なしで呼べるようにします。
2. タイトルバーのclose、Maya側のdock終了、`dispose()`など、Windowが終わる
   全経路で同じ`token`を使って`unregister_open_tool()`を呼びます。古いWindowの
   遅延通知が新しい登録を消さないためです。
3. dockable toolは、固定のworkspaceControl名も`_dev/reopen_targets.py`の
   `KNOWN_DOCK_TOOLS`へ追加します。Mayaが`uiScript`の実行を遅らせ、Widgetが
   まだ登録されていないdockを見つけるためです。
4. `dispose()`を`register_reload_disposer()`へ登録し、reload後に開いていたtool
   だけが戻ること、閉じたtoolは戻らないこと、callbackやworkspaceControlが
   重複しないことを確認します。複数dockをタブ化した場合は、非アクティブな
   タブも再表示対象に入ることをMaya本体で確認します。

登録・解除の実例は[bdChannelBoxのUI実装](../python/bd_tools/bd_channel_box/ui.py)、
[子維持ツール](../python/bd_tools/bd_child_compensated_set/ui.py)、
[姿勢維持ツール](../python/bd_tools/bd_rotation_preserving_pose/ui.py)、
[bdCtrlShpEditor](../python/bd_tools/bd_ctrl_shp_editor/ui.py)、
[bdCtrlShpIconEditor](../python/bd_tools/bd_ctrl_shp_icon_editor/ui.py)、
再表示対象の識別情報は[reopen_targets.py](../python/bd_tools/_dev/reopen_targets.py)を
参照してください。

bdCtrlShpIconEditorは独立した通常ウィンドウです。終了時に見本の更新予約を止め、
撮影対象・親階層・カメラの監視と専用パネルを解放します。
リロード時は開いていた場合だけ新しいモジュールの `show()` で開き直します。
ウィンドウの配置は復元し、撮影対象は空欄に戻します。閉じた直後に開き直したときは、
古いウィンドウの遅延破棄で新しい再表示登録を解除しないよう、登録ごとにトークンを分けています。

## Development Guidance

bdChannelBoxは `bd_channel_box.dispose()` を登録します。dock controllerの
`dock_about_to_dispose` で各Binding・選択監視・開いたUndoを終了してから
workspaceControlとWindowを破棄します。Maya側のcloseも `dock_closed` で同じ終了処理へ接続します。
この終了処理で、`playingBack`の購読と保留中の再生停止後の同期も解除します。
再表示したWindowは、前面に出た時点の再生状態から監視を開始するか判断します。
`show()`とMayaの`restore()`の両方で、utilへ再表示情報を登録します。reload前に
開いていたbdChannelBoxは自動的に再表示されるため、手動の`show()`は不要です。
子維持・姿勢維持の独立ツールも各UI moduleの`dispose()`を登録し、開いていた
dockだけをreload後に再表示します。
bdCtrlShpEditorは保留中のリスト更新を取り消し、描画・表示タブで操作中のSliderの編集を終了します。
属性名の左・中ボタンドラッグで編集中の場合は操作を取り消し、各本体の開始値に戻します。
RGBのカラーピッカーを開いている場合は、未確定の色を適用せずに閉じます。
代表の本体の属性と、Mayaの選択・改名・ノード増減・Undo／Redo・シーン切替の監視を解除します。
登録したコントローラーと本体の[形状アイコン・色見本](bd_ctrl_shp_editor.md#ツリーのアイコンと色見本)を
更新するための監視も終了します。
[アイコンの再撮影](bd_ctrl_shp_editor.md#更新したアイコンの即時反映)はリロード中も続きます。
完了したときに開いている画面に新しい画像を反映し、閉じた画面の完了メッセージや警告は出しません。
登録情報と属性選択はウィンドウ内で保持するため、reload後のリストは空になります。
[各グループの開閉状態と形状・描画タブのStep](bd_ctrl_shp_editor.md#工程4-2-4-属性行の複数選択と右クリックメニュー)は
個人設定から復元します。選択中のタブは保存しません。
[属性名のドラッグ編集](bd_ctrl_shp_editor.md#4-7-7-bdctrlshpeditorへの導入)に対応した工程4-7-7以降のutilが必要です。
utilも更新する場合は`bd_tools.reload_package(reload_util=True)`を実行してください。
対応版のutilをすでに読み込んでいてtoolsだけを更新した場合は`bd_tools.reload_package()`を使います。
個別moduleやclass instanceを変数へ保持した場合は、必要に応じて取り直してください。

- UI module の import 時に Window を表示しない。
- controller は module 単位で1つにする。
- `dispose()` は複数回呼ばれても安全にする。
- reload 後に callback や workspaceControl が重複していないことを確認する。
- 外部状態の終了処理が失敗した場合、その例外を握りつぶさない。
