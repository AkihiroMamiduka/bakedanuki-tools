# bakedanuki-tools

`bakedanuki-tools` は、UI から Autodesk Maya を操作するユーザー向けツール群です。

現在は **v0.1.0 / pre-1.0.0 の初期開発段階**です。Maya 2025 以降を対象とし、
Python package 名は `bd_tools` です。

## Requirements

- Windows
- Autodesk Maya 2025 / 2026 / 2027
- `bakedanuki-util`

## Installation

配布パッケージでは、`bakedanuki-util` と同じ `bakedanuki/` ルートに配置します。

```text
bakedanuki/
  installer.py
  uninstaller.py
  modules/
    bd_tools.mod
    bd_util.mod
  bakedanuki-tools/
    python/
      bd_tools/
    scripts/
      userSetup.py
  bakedanuki-util/
    python/
      bd_util/
```

共通の `installer.py` を Maya の viewport へドラッグ&ドロップするか、
`bakedanuki/modules` を `MAYA_MODULE_PATH` へ追加してください。

interactive Mayaの起動後、既定では上部メニューバーの`bakedanuki > tools`から
`bdChannelBox`、「移動・回転をセット（子を維持）」、「回転をセット（姿勢を維持）」、
`bdCtrlShpEditor`を開けます。各Module内の`userSetup.py`がメニュー登録を予約します。
`bakedanuki`全体と`tools`は、メニュー先頭の点線から独立Windowへ切り離せます。
切り離し側からも同じツールを起動でき、起動時表示のチェックも元メニューと同期します。
reloadで元メニューを作り直すと切り離しWindowは閉じるため、必要に応じて再度切り離してください。
この起動処理はユーザー自身の`userSetup.py`やsceneを書き換えません。
`prefs/bakedanuki/config.toml`は、初回起動時にコメント例付きで自動作成されます。
`[menu]`の`parent_menu`で既存メニューのUIパスを
指定した場合、`bakedanuki > tools`をそのメニューの下へ配置します。
個人用ファイルの場所、組織・プロジェクト用のTOMLを起動環境から指定する方法、
親メニューを作成する順序は`bakedanuki-util/docs/ui/README.md`の
「起動設定とメニュー配置」を参照してください。
`bakedanuki`内の「Maya 起動時に bakedanuki メニューを表示」をOFFにすると、次回起動からメニューの
自動登録をスキップします。現在のメニューはそのセッション中に残ります。
再び表示するには共通の`installer.py`をviewportへドロップしてONへ戻し、Mayaを
再起動してください。設定は使用中のMayaバージョンごとに保存されます。
共通installerは初回導入やパス変更時に、確認後にMaya.envの`MAYA_MODULE_PATH`を
更新します。batchでは
メニューを登録しません。起動スクリプトを無効にした環境では、Script Editorから
次を実行できます。

```python
import bd_tools

bd_tools.install_menu()
```

`install_menu()`はUI未初期化時に`False`を返します。ツールを直接開く場合は
各packageの公開`show()`も使用できます。メニュー基盤を利用するには、
対応する`bakedanuki-util`を同時に配置してください。
自動表示をOFFにした状態でも、`install_menu()`による明示的な登録は使用できます。

解除するときは、共通の `uninstaller.py` を Maya のビューポートへドロップし、
対象の `Maya.env` とパスを確認してください。同じ `modules` に同梱した tools・util は
Maya の再起動後にまとめて読み込まれなくなります。配布ファイルと個人設定は残ります。
`uninstall_menu()` は現在のセッションの tools メニュー項目だけを外す API です。

## Shelf とマーキングメニュー

上部メニューの4ツールには、MELからPythonの公開`show()`を呼ぶコマンドを登録しています。
Maya標準の操作でメニューからShelfへ登録すると、コマンドと言語`MEL`が引き継がれます。
標準マーキングメニューのコマンド欄にも、各ツールの次の1行をそのまま使用できます。

bdChannelBox:

```mel
python("import bd_tools.bd_channel_box; bd_tools.bd_channel_box.show()");
```

移動・回転をセット（子を維持）:

```mel
python("import bd_tools.bd_child_compensated_set; bd_tools.bd_child_compensated_set.show()");
```

回転をセット（姿勢を維持）:

```mel
python("import bd_tools.bd_rotation_preserving_pose; bd_tools.bd_rotation_preserving_pose.show()");
```

bdCtrlShpEditor

```mel
python("import bd_tools.bd_ctrl_shp_editor; bd_tools.bd_ctrl_shp_editor.show()");
```

Shelfへ直接記入する場合は、コマンドの言語を`MEL`に設定します。
各コマンドは毎回importするため、事前のスクリプト実行やメニュー登録は不要です。
toolsとutilがPythonから読み込める環境なら、メニュー自動登録OFFや開発reload後も使用できます。
既に開いているWindowは、公開`show()`の仕様に従って再利用します。

## bdCtrlShpEditor

ネームスペースごとに既存のコントローラーを登録し、ツリーで整理できます。
上部で対象のネームスペースを選びます。ネームスペースが付いていない場合は先頭の空欄を選びます。
Mayaでtransformやjointを選び、ツリーを右クリックして「コントローラー」→「登録」で追加します。
グループ名をクリックすると、配下のグループと有効なコントローラー行が選ばれ、
Mayaでもコントローラーを一括選択できます。Ctrlクリックで一部を外し、Shiftクリックで
範囲を選択できます。Mayaからの選択は登録済みのコントローラー行に反映します。

右側の[「形状」タブ](docs/bd_ctrl_shp_editor.md#工程3-4-形状タブとホイール編集)で
`Cube`を選ぶと本体のない親に通常版Cubeを作成し、`None`を選ぶと確認なしで本体を削除します。
同じ画面で再作成すると名前・色・形状・描画設定を復元します。各操作はまとめてUndoできます。
Mayaでシェイプを追加・削除したり、親を変更したりすると、選び直さずに形状表示が更新されます。

ツリーの[右クリックメニュー](docs/bd_ctrl_shp_editor.md#右クリックメニュー)には
ショートカットも表示します。ツリーにフォーカスがあるときは、**Ctrl＋R**で登録、
**Ctrl＋Shift＋R**で登録解除、**Ctrl＋G**でグループ作成、**Ctrl＋Shift＋G**でグループ解除ができます。
ツリーの空白を左クリックすると、Mayaの選択を保ったままツリーにフォーカスを移せます。

左ドラッグで複数の行を選び、中ボタンでドラッグすると、選んだ項目をツリー順にまとめて移動できます。
未選択の行を中ボタンでドラッグすると、選択を保ったままその項目だけが移動します。
並び替えるときは挿入ラインを、グループに入れるときはグループ行の枠を確認してボタンを離します。
閉じたグループの中央にすぐドロップすると、閉じたまま末尾に追加します。
中ボタンを押したまま約0.6秒待つと、枠が2回点滅して配下を表示します。上下端では自動スクロールします。
同名グループがある場合は、プルダウンで「連番を付ける」と「中身を統合する」を切り替え、
件数と移動前後の名前を確認して、選んだ方法と同じ名前のボタンを押します。
移動に成功すると、次回もその方法が選ばれます。
ドラッグ中や確認中にEscを押すと、移動全体を中止し、開閉状態とスクロール位置を戻します。

右クリックの「グループ」→「作成」で直接選んだ行を親グループにまとめます。
グループを1つ選択すると、「空グループ」→「子に作成」で登録先を用意できます。
「コントローラー」→「解除」は選んだコントローラーをツリーから外します。
「空グループ」→「全ての空グループを削除」では、
現在のリグで空になる親も含めた一覧を確認し、Yesでまとめて削除します。
登録はウィンドウを閉じるかシーンを切り替えるまで有効です。
[ツリーの操作とPythonの使用例](docs/bd_ctrl_shp_editor.md#第2段階のツリー管理)も参照してください。

**Ctrl＋F**で「フィルター」内の[検索欄](docs/bd_ctrl_shp_editor.md#2-5-2-検索欄と表示の復元)に移動し、
「全て」「コントローラー」「グループ」から対象を選んで絞り込めます。
検索中は条件に合うコントローラーに限り、[ツリーとMayaの選択を同期](docs/bd_ctrl_shp_editor.md#2-5-3-選択の復元とmayaとの同期)します。
検索しただけなら解除時に元の選択順まで戻り、選び直した場合はその選択が残ります。
クリアボタンか**Esc**で検索を解除すると、リグごとに検索前の開閉状態とスクロール位置に戻ります。
検索中も登録・登録解除、[グループの作成・改名と中ボタンドラッグ](docs/bd_ctrl_shp_editor.md#2-5-4-検索中のグループ操作と移動)ができます。
グループ自体を移動すると、検索で隠れている子も一緒に移ります。

検索欄の下で[「コントローラーをリストに表示する」](docs/bd_ctrl_shp_editor.md#2-5-5-コントローラーの表示切り替え)を
OFFにすると、グループだけを表示して整理できます。Maya上の表示は変わらず、検索条件に合う
コントローラーの一括選択とMayaとの選択同期も続きます。次回起動時もこの設定を使います。
ツリーで[Ctrl＋A](docs/bd_ctrl_shp_editor.md#工程2-6-2-全選択とショートカット)を押すと、
折りたたんだ枝も含めて全選択します。表示がOFFのときは、グループに所属していない
最上位のコントローラーを除きます。

[検索用Python API](docs/bd_ctrl_shp_editor.md#2-5-1-検索条件とpython-api)では、
`Editor.search_controllers()`で登録済みのコントローラーを、`Editor.search_groups()`で
グループをツリー順に取得できます。

`bakedanuki-util`も更新してください。`bd_util.ui.MiddleDragReorderTreeWidget`には、
自動展開前の点滅と、非表示行を考慮した挿入位置の判定が必要です。
`TreeReorderRequest`、`add_menu_section`、`confirm_items_near`、
`exec_dialog_near`（`track_child_messages`対応版）も利用します。
起動中のMayaでは、toolsだけを更新した場合は`bd_tools.reload_package()`、
utilも更新した場合は`bd_tools.reload_package(reload_util=True)`で読み込み直します。
このときツリーの登録も初期化されます。

## オンラインヘルプ

bdChannelBox上部の **ヘルプ > オンラインヘルプ** から、既定ブラウザーへ
登録されたヘルプのURLを渡せます。`bd_util.site`と`bd_util.py.web`を含む
対応する`bakedanuki-util`を配置してください。ヘルプ操作はsceneやUndoを変更しません。

現在の公開先はHello Worldの段階で、個別ヘルプは未公開です。
操作説明は[bdChannelBoxの使い方](docs/help/tool/bd-channel-box/index.md)で確認できます。
PythonからURLだけを取得する場合は、次の公開APIを使います。

```python
from bd_tools import help as tool_help

tool_help.get_url("bd_channel_box")
```

`tool_help.open_page("bd_channel_box")`は明示的にブラウザーを起動し、起動依頼の成否を返します。
`python/bd_tools/help/pages.json`はPythonパッケージと一緒に配布します。
公開原稿と画像はタグ付きソースへ保持し、Maya実行用の配布物から省略できます。
詳細は[ヘルプ連携仕様](docs/help_integration.md)を参照してください。

## Import Check

Maya の Script Editor で次を実行します。

```python
import bd_tools
import bd_util

print(bd_tools.__version__)
print(bd_tools.__file__)
```

## Development Reload

tools の Python module を開発中に再読込できます。

```python
import bd_tools

bd_tools.reload_package()
```

同時に変更した `bd_util` も先に再読込する場合です。

```python
bd_tools.reload_package(reload_util=True)
```

callback や UI など Maya 外部状態の終了処理については
[Reloading](docs/reloading.md) を参照してください。

## Documentation

- [Development](docs/development.md)
- [Architecture](docs/architecture.md)
- [bdCtrlShpEditor](docs/bd_ctrl_shp_editor.md)
- [ヘルプ連携仕様](docs/help_integration.md)
- [Testing](docs/testing.md)
- [Reloading](docs/reloading.md)
- [Roadmap](docs/roadmap.md)

## License

MIT License
