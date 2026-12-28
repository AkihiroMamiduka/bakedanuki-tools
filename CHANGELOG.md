# Changelog

このプロジェクトの主な変更を記録します。

形式は [Keep a Changelog](https://keepachangelog.com/ja/1.1.0/) を参考にし、
バージョンは [Semantic Versioning](https://semver.org/lang/ja/) に従います。

## [Unreleased]

### Changed

- `bdCtrlShpEditor` の[フォーカス範囲の取得](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#変形前の範囲を取得する)を
  Offset の先頭へ移しました。方式を選んで「取得」を押すと反映されます。前回選んだ方式を
  個人設定に保存します。初回は「現在の形状から」で、シーンや既存設定の移行は不要です。
  Python から従来の `focus_tab.fit_button.menu()` を操作していた場合は、`Editor.fit_focus()` に
  `mode` を指定してください。

- `bdCtrlShpEditor` で[Guide Line・Offset Line・Color の編集可否](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#グループの有効条件)を
  最後に選択したコントローラーの設定に合わせて切り替えます。編集できない間も値は残り、
  見出しにカーソルを合わせると理由と有効にする方法を確認できます。
  工程6-18-5の `bakedanuki-util` の Python も併せて更新してください。シーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` の「表示」タブから、[親 joint の Draw Style](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#joint-の-draw-style)
  を編集できるようになりました。複数選択時は編集可能な joint にだけ適用し、本体の線と塗りの設定を
  維持します。Python の `Editor` では `role="joint"` を指定します。工程6-18-4の
  `bakedanuki-util` も併せて更新してください。`bdEditCtrlShpAttributes` に `-joint` が加わるため、
  起動中の Maya は更新後に再起動してください。シーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` の[「表示」タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#表示タブの構成)で
  Draw Override の中を Color と Display に分けました。各見出しを右クリックすると、色の設定だけ、
  または表示タイプだけを初期値に戻せます。工程6-18-2の `SectionGroup` を含む
  `bakedanuki-util` が必要です。シーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` の[形状・変形・フォーカスの表示](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#形状変形フォーカスの表示)を調整しました。
  Gear のカテゴリ名を「その他」に変更し、縦スクロール時にも形状一覧の8列を収めやすくしました。
  軸カラーの変形タイプは `Scale` だけを選べる状態で表示します。本体・フォーカスの有効化と
  設定欄の間に仕切り線を追加しました。カテゴリ名の変更には工程6-18-1の `bakedanuki-util` も
  併せて更新してください。シーンや個人設定の移行は不要です。

- `bdCtrlShpIconEditor` の[撮影用Mayaの起動](bakedanuki/bakedanuki-tools/docs/architecture.md#工程6-17-mayaの別プロセス実行)に
  `bakedanuki-util` の共通APIを使用します。操作中と同じインストール先のMayaで撮影し、
  設定の保存と画像更新の手順は変わりません。工程6-17に対応したutilに更新してください。

- `bdCtrlShpIconEditor` の「撮影設定」に[線幅の選択](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影設定と描画の追加計画)を
  追加しました。「ビューポートに合わせる」では表示寸法に対する線幅の割合を見本と撮影に使用し、
  読み込み時は本体のDraw Widthを復元します。従来の設定は移行不要で、自動調整を使います。
  `bakedanuki-util` も併せて更新してください。
- `bdCtrlShpIconEditor` で本体の[Draw Style](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影設定と描画の追加計画)を
  見本、コピー、保存、読み込み、撮影に反映します。Fillを扱うには `bakedanuki-util` も更新してください。
  既存の撮影設定は移行不要です。`drawStyle` のない従来の設定を適用すると本体はLineに戻り、線幅は維持されます。

- `bdCtrlShpIconEditor` の「撮影情報」を「撮影設定」に変更し、通知やエラーの表記も統一しました。
  4ツールで[共通の仕切り線](bakedanuki/bakedanuki-tools/docs/architecture.md#仕切り線の共通化)を使うため、
  `HorizontalSeparator` を含む `bakedanuki-util` と一緒に更新してください。開閉状態は引き継がれます。
- `bdCtrlShpIconEditor` の[操作エリア](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影ツールの操作エリア)を
  「撮影設定」と「撮影」に分け、開閉状態を個別に保存します。撮影方向と進捗はビュー直下に表示します。
  見本は自動更新されます。「プレビューを更新」ボタンを廃止したため、`window.preview_button`
  または `window.preview.button` をクリックしていたスクリプトは `window.refresh_preview()` を
  呼び出してください。既存の撮影設定、アイコン、シーンの移行は不要です。

- `bdCtrlShpEditor` の[形状アイコン](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#形状タイプとアイコン一覧)を
  `bakedanuki-util` の各形状のディレクトリに移しました。Pythonと各形状の `icon.png` を一緒に更新してください。
  旧パスを直接参照していた場合は `ctrl_shp.icons.CUBE` や `ctrl_shp.shape_definition(name).icon_path` を使ってください。
  シーンや個人設定の移行は不要です。
- `bdCtrlShpEditor` の [ColorCornerCube](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#colorcornercubeの通常版と変形版) で、
  通常版・変形版ともに Corner Width を Scale と Fin の間の独立した Corner に移しました。
  幅を初期化する場合は Corner を指定します。従来のシーンと Step 設定はそのまま使えます。
  対応する `bakedanuki-util` の Python と `bdUtilNodes.mll` を一緒に更新してください。
- `bdCtrlShpEditor` のコントローラーリストを[形状アイコン、色見本、名前の1列表示](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#ツリーのアイコンと色見本)に変更しました。
  変形版はアイコン右下の印で区別できます。版を含む形状名は行のツールチップで確認できます。
  シーンや個人設定の移行は不要です。
- `bdCtrlShpEditor` の「カラー」タブを「表示」に変更し、[Display Type](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#選択項目のハイライトと表示タブ)を追加しました。
  各本体の色を保ったまま Normal、Template、Reference を切り替えられます。
  工程6-15-6の `bakedanuki-util` のPythonが必要です。シーンや個人設定の移行は不要です。
  `Editor.get_values()` で全項目を取得すると本体ごとに1項目増えるため、固定の位置で参照する処理は属性名を使ってください。
- `bdCtrlShpEditor` の形状タイプ、形状一覧、各タブ、コントローラーリストから
  [選択項目のハイライト](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-12-5-1-ビューポートの選択項目のハイライト切替)を
  右クリックで切り替えられるようにしました。シーンや設定の移行は不要です。
- `bdCtrlShpEditor` の「形状一覧」を右クリックし、[一覧表示とカテゴリ表示](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#形状一覧の表示形式と同期)を
  切り替えられるようにしました。カテゴリ表示では8つのカテゴリから選んだ形状を1行に並べます。
  初回は一覧表示で、次回からは前回の表示形式を使います。
  工程6-15-4の `bakedanuki-util` のPythonが必要です。シーンや設定の移行は不要です。
- `bdCtrlShpEditor` の「形状」タブで、形状タイプだけを上部に固定し、
  [形状一覧と属性欄を一緒にスクロール](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#形状の表示順とスクロール)できるようにしました。
  シーンや設定の移行は不要です。
- `bdCtrlShpEditor` の形状タイプと形状一覧を[8カテゴリの表示順](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#形状の表示順とスクロール)に揃えました。
  最初の形状は Line、最後は Gear です。ホイールで通過する順序も変わります。
  工程6-15-2の `bakedanuki-util` のPythonが必要です。シーンや設定の移行は不要です。
- `bdCtrlShpEditor` で編集対象がない間は、右側の[設定パネル](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#編集対象と設定パネル)を隠し、
  リストの幅を維持します。本体がないコントローラーを選ぶと「形状」タブから作成できます。
  シーンや設定の移行は不要です。
- `bdCtrlShpEditor` で[複数のシェイプを一括置換](bakedanuki/bakedanuki-tools/docs/testing.md#工程6-14-5-一括置換の前後の照会)するときに、
  設定の退避と変形入力の復元にかかる時間を短縮しました。
  工程6-14-5の `bakedanuki-util` のPythonが必要です。シーンや設定の移行は不要です。
- `bdCtrlShpEditor` の[フォーカスタブの表示更新](bakedanuki/bakedanuki-tools/docs/testing.md#工程6-14-4-フォーカスの調整枠の表示更新)で、
  調整枠の表示と編集可否の確認に同じ親と枠の情報を使うようにしました。
  工程6-14-4の `bakedanuki-util` のPythonが必要です。シーンや設定の移行は不要です。
- `bdCtrlShpEditor` の形状タイプ直下に[折りたためる形状一覧](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#形状タイプとアイコン一覧)を追加しました。
  32形状をアイコンから選べます。形状タイプ欄と変更可否・選択表示を共有し、一覧の開閉状態を個人設定に保存します。
  工程6-11の `bakedanuki-util` のPythonと同梱PNGが必要です。シーンと既存の設定の移行は不要です。
- `bdCtrlShpEditor` の形状タイプと `Editor.set_shape()` から
  [全32形状の通常版・変形版](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-10-全32形状の編集)を選べます。
  形状固有の属性や変形入力を一時保持し、軸カラーで編集した Scale も引き継ぎます。
  工程6-10に対応した `bakedanuki-util` と合わせて更新してください。シーンや個人設定の移行は不要です。
- `bdCtrlShpEditor` で最後にCircleを選んだときも、[形状に応じた属性欄](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-8-形状ごとの属性編集uiの切り替え)と
  5つのタブを使えるようになりました。CubeとCircleを一緒に選び、対応する属性をまとめて編集できます。
  共通する属性のStepとグループの開閉状態を引き継ぎます。シーンと個人設定の移行は不要です。

- `bdCtrlShpEditor` の[形状タイプ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-7-形状タイプの検索と変更可否の一括判定)から
  `None`・`Cube`・`Circle` を検索し、確定した形状へすぐ変更できます。既存のCircleも
  置換・削除の対象になります。ホイールでCubeとCircleを切り替えられますが、削除はできません。
  工程6-7対応の `bakedanuki-util` と一緒にPythonを更新してください。
  シーンと個人設定の移行は不要です。

- `bdCtrlShpEditor` の `Editor.fit_focus()` が[全32形状の通常版・変形版](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-6-全形状の変形前の範囲取得)に対応しました。
  グループに含まれるCube以外の本体も、既存のフォーカスがあれば更新されます。
  Cubeだけを対象にしたい場合は登録名を絞ってください。Mayaを終了して工程6-6対応の
  `bakedanuki-util` のPythonと `bdUtilNodes.mll` を一緒に更新してください。
  シーンと個人設定の移行は不要です。

- `bdCtrlShpEditor` の [属性照会・一括編集](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-5-異なる形状の属性照会一括編集)が
  CubeとCircleの通常版・変形版に対応しました。画面ではCubeが代表のとき、選択中のCircleにも
  互換属性の編集を反映します。従来どおりCubeだけに適用する場合は対象を絞ってください。
  `Editor.get_values()` は属性名省略時の順序を両版とも各形状の定義順に統一しました。
  順序を固定したい場合は `names` を指定してください。工程6-5対応の `bakedanuki-util` と一緒に
  Pythonを更新し、旧コマンドをロード済みの場合は作業を保存してMayaを再起動してください。
  シーンと個人設定の移行は不要です。

- `bdCtrlShpEditor` の `Editor.set_shape()` で[CubeとCircleの固有値を一時保持](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-4-異なる形状間の設定の引き継ぎと一時保持)し、
  往復時は共通属性の最新値を優先します。Pythonからの置換・削除・版の切り替えは既存のCircleも対象です。
  Cubeだけを変更するスクリプトは `shape_states()` の `shape_type` で対象を絞ってください。
  工程6-4対応の `bakedanuki-util` と
  一緒にPythonを更新してください。シーン・個人設定の移行は不要です。

- `bdCtrlShpEditor` の [`Editor.capture_settings()`](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程6-2-全形状の定義と設定の照会)
  で、全32形状の通常版・変形版を照会できます。工程6-2対応の `bakedanuki-util` と一緒にPythonを更新してください。
  取得した本体の型は `ctrl_shp.CubeSettings` から `ctrl_shp.MainSettings` に変更しました。
  型を直接参照する場合は新しい型名に変更し、形状は `main.shape_type` で確認してください。
  既存のシーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` で本体やフォーカスの「変形可能にする」をOFFにした際、
  [一時保持した変形入力](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-17-シェイプ置換時の警告条件の整理)の警告を省きます。
  復元できない接続の警告は残ります。工程5-17対応の `bakedanuki-util` と一緒に
  Pythonを更新してください。既存のシーン・個人設定の移行は不要です。

- `bdCtrlShpEditor` で[通常版と変形版の一括置換](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-16-4-一括置換の高速化)を高速化しました。
  ツリーの形状列の幅をまとめて調整します。設定の引き継ぎと削除可否の確認も高速化するには、
  工程5-16-4対応の `bakedanuki-util` と一緒にPythonを更新してください。シーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` の[変形・フォーカスタブの接続照会](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-16-2-変形とフォーカスの接続照会)を1回の表示更新内で共有します。
  `ControllerQuery.deform_states()` を追加しました。`ControllerQuery` を直接生成していた場合は
  `Editor.controller_query()` から取得してください。工程5-16-2対応の `bakedanuki-util` と
  一緒にPythonを更新してください。既存のシーン、個人設定、プラグインの変更は不要です。

- `bdCtrlShpEditor` の形状欄と `Editor.set_shape(..., shape_type=None)` で、
  [通常版・変形版Cubeとフォーカスを一括削除](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-14-noneとoffを経由した復元)できるようになりました。
  同じ `Editor` で再作成すると各親の設定と変形入力が戻ります。管理外の配線は警告して切断し、
  削除のUndoでのみ戻ります。本体かフォーカスに追加属性がある場合は、両方を残します。
  以前は拒否された接続済みの本体やフォーカス付きの構成も、確認なしで削除されます。
  既存スクリプトでは `shape_states()` で削除対象を確認し、必要な親だけを渡してください。
  工程5-14対応の `bakedanuki-util` が必要です。既存のシーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` のフォーカスタブで、[本体の変形前の範囲を取得](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#変形前の範囲を取得する)し、
  原点中心にも変換できます。変形グループの右クリックから[本体の変形設定をコピー](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#本体の変形設定をコピー)できます。
  Pythonでは `Editor.fit_focus()` と `Editor.copy_deformation_to_focus()` を使います。
  Maya 2025／2026／2027の各版で、範囲取得には `bdCtrlShpBaseBounds` を含む
  `bdUtilNodes.mll` が必要です。Mayaを終了して工程5-13対応の `bakedanuki-util` と
  使用する版のプラグインを更新し、Mayaを再起動してください。既存のシーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` の[フォーカスタブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#フォーカスタブ)で、
  Fキーの範囲、調整用の枠、変形と接続を本体とは別に編集できます。開閉状態とStepも個別に保存します。
  `Editor` の属性操作に `role="focus"` を指定すると、フォーカスの属性を照会・編集できます。
  省略時の対象は従来どおり本体です。工程5-12対応の `bakedanuki-util` と合わせて更新してください。
  既存のシーン、スクリプト、個人設定の移行は不要です。

- `bdCtrlShpEditor` のPython APIに[フォーカスの作成・削除・先頭配置と設定復元](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-11-フォーカスの作成削除先頭配置と設定復元)を
  追加しました。`Editor.set_focus()` で削除後に再作成すると、各親の範囲と変形入力を復元します。
  既存のフォーカスは `Editor.move_focus_first()` で移動できます。新しいコマンド
  `bdEditCtrlShpFocus` を含む工程5-11対応の `bakedanuki-util` に更新してください。
  旧版の `bdUtilCommands.py` をロード済みならMayaを再起動してください。シーンや設定の移行は不要です。

- `bdCtrlShpEditor` の[変形タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#変形タブ)で
  変形タイプ、接続方式、入力ごとの接続元を編集できます。複数選択時も接続中・未接続・
  混在を区別し、手動切断後は各本体の元の接続を復元できます。
  `Editor.deform_inputs()` に `states()` と `set_sources()` を追加しました。
  工程5-10対応の `bakedanuki-util` と合わせて更新してください。シーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` の[変形タブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-6-本体の変形可能状態の切り替え)で
  既存のCubeの通常版と変形版を一括で切り替えられます。両版が混在していても、
  UIと `Editor` の属性操作で形状・描画・カラーの共通77項目を編集できます。
  変形版を含む既存スクリプトでも編集対象が広がります。通常版に限定する場合は
  `shape_states()` で対象を絞ってください。工程5-6対応の `bakedanuki-util` が必要です。
  シーンや個人設定の移行は不要です。

- `bdCtrlShpEditor` で変形版Cubeと本体のない親を同時に選択して `Cube` を指定すると、
  既存の変形版と接続を維持し、空の親だけに通常版を作成します。工程5-3対応の
  `bakedanuki-util` が必要です。シーンと個人設定の移行は不要です。

- `bdCtrlShpEditor` の `None` で削除予定のシェイプにユーザー追加属性がある場合、
  その親だけを警告して残します。形状欄のツールチップと `Editor.preview_shape()` の
  `skipped` で理由を確認できます。工程5-2対応の `bakedanuki-util` が必要です。
  旧版の `bdUtilCommands.py` をロード済みなら Maya を再起動してください。シーン移行は不要です。

- `bdCtrlShpEditor` で変形版フォーカスを認識し、通常版と同様に本体だけの削除を防ぎます。
  外部からの追加・削除にも追従し、本体とフォーカスの判定には `bd_util.maya.ctrl_shp` の
  共通定義を使います。工程5-1対応の `bakedanuki-util` と工程5-0以降の `bdUtilNodes.mll` を
  使用してください。既存のシーンや設定の移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` の[ラダー編集](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#操作の開始と終了)で、
  横移動中は値だけ、縦移動中は段だけが変わります。ボタンを押したまま0.2秒止めると
  情報窓の枠の強調が消え、方向を切り替えられます。標準段高を24論理px、遊びを3論理pxに戻しました。
  工程4-12-8の方向ロックに対応した `bakedanuki-util` に更新してください。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` のドラッグ中、[現在値と変化量の情報窓](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-12-78-ラダーと現在値の表示)が
  カーソルの下に追従し、桁数に合わせて伸縮します。ラダーと情報窓の背景は不透明度75%にし、
  重なったときは情報窓を手前に表示します。工程4-12-8対応の `bakedanuki-util` に更新してください。
  設定やシーンの移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` の[ラダー](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-11-ドラッグ編集中のstepと感度の切り替え)を
  属性名の左に固定し、カーソルの高さを赤い横線で示します。標準の段高は72論理px、
  最初の切り替えは36論理px、戻りの遊びは6論理pxです。工程4-12-7対応の
  `bakedanuki-util` に更新してください。Stepの設定やシーンの移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` の値編集で、数値の値欄・Step欄から
  [縦にドラッグして行を選び](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-12-属性編集uiの調整)、
  そのまま押し始めた欄に入力できます。ドラッグ中から同じ列の編集対象の文字を全選択し、
  Enterで確定すると、次の通常入力で編集できる欄の文字を全選択し直します。
  `bdChannelBox` のString欄と数値の一時入力欄にも対応します。
  選択を始める前の下書きは破棄します。横ドラッグは文字選択に使えます。
  `FieldTextSelection` と `AttributeRowSelection.set_rows(field_names=...)` 対応版の `bakedanuki-util` に更新してください。
  設定やシーンの移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` の値編集で、[TabとShift＋Tab](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-12-6-1-tabで主入力欄を移動)
  が表示順に各行の主入力欄を移動します。Step欄とSlider本体はクリックで操作できます。
  `MayaAttributeRow.focus_adjacent()` に対応した `bakedanuki-util` に更新してください。
  既存の設定やシーンの移行は不要です。
- `bdCtrlShpEditor` の[カラータブ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-12-5-色の編集と同時に上書きを有効化)
  で、色番号やRGBAを数値欄、Slider、属性名のドラッグで編集すると、シェイプの上書きがONになり、
  番号ならインデックスカラー、Aを含む各成分ならRGBカラーに切り替わります。色と設定は一緒にUndoできます。
  パレット・ピッカーを含め、必要な設定を変更できない本体は除外します。
  `linked_values` に対応した `bakedanuki-util` に更新してください。既存のスクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` の「設定」にある「未フォーカス時のホイール編集」を
  [共通設定とツール個別設定](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-12-属性編集uiの調整)
  に変更しました。初期状態は共通OFF・個別は「共通設定を使用」です。以前のON／OFFは引き継ぎません。
  両方で有効にする場合は「共通設定」をONにし、一方だけで有効にする場合はそのツールの
  「ツール個別設定」で「ON」を選んでください。Stepやシーンの移行は不要です。
  `bd_util.ui.UnfocusedWheelMenu` を含むutilも更新してください。
  Pythonからは旧 `wheel_editing_action` の代わりに、各画面の `wheel_menu.settings.enabled` で
  現在の動作を取得します。`wheel_menu.settings.set_override(True)` でON、`False` でOFF、
  `None` で継承に戻します。
- `bdCtrlShpEditor` の右側の属性編集タブを340論理pxに固定し、ウィンドウの横幅に合わせて
  左側のコントローラーリストが伸縮するようにしました。中央の仕切りを廃止し、旧設定の分割位置は
  読み込みません。他の個人設定はそのまま使えます。`bdChannelBox` の最小幅と共用する
  `bd_util.ui.STANDARD_ATTRIBUTE_EDITOR_WIDTH` を含む `bakedanuki-util` に更新してください。
  設定ファイルの削除やシーンの移行は不要です。
- `bdCtrlShpEditor` の形状表示と候補判定で、各本体の操作オブジェクトの生成と
  選択ノードの名前の再検索を省きました。`ShapeQuery.summaries` と `shape_summary()` を含む
  `bakedanuki-util` と組み合わせてください。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` の代表変更時に、同じ本体の監視と属性行の再接続の重複を減らしました。
  `shared_plugs_events(share_node_callbacks=True)` に対応した `bakedanuki-util` と
  組み合わせてください。設定やシーンの移行は不要です。
- `bdChannelBox` の複数選択時に、UUIDの取得や監視のために同じ名前からノードを
  解決し直す処理を省きました。`bd_util.maya.node.inspection.inspect_node_selection()` を含む
  `bakedanuki-util` と組み合わせてください。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` で、Partを閉じたときやOFFにしたとき、Draw Overrideを閉じたときは
  表示方式の監視も休止し、再表示時に最新の設定を読み込みます。描画方式はDrawとTemplateの
  両方を閉じたときに監視を休止します。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` の形状タブで、Fin・Part・Wide が OFF のときは各グループのチェック行だけを
  表示します。詳細の値は保持され、ON に戻すと非表示中の変更も反映されます。
  設定やシーンの移行は不要です。起動中の Maya には `bd_tools.reload_package()` で反映できます。
- `bdCtrlShpEditor` でグループを折りたたんでいる間や、設定に応じて属性行が隠れている間は、
  表示条件の判定に必要な行を除いて監視を休止します。代表の切り替え時の処理を減らし、
  再表示時に最新の値と編集可否を取得します。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` で通常版 Cube の複数選択時に、属性の一括入力と左・中ボタンドラッグを
  高速化しました。色に関係しない単独属性の変更時は、ツリーの色見本用の属性名取得を省きます。
  本体と属性の照会を改善した `bakedanuki-util` と組み合わせてください。設定やシーンの移行は不要です。
- `bdCtrlShpEditor`の形状欄で、現在の形状と各候補の変更可否を調べる際に親直下の照会を
  1回にまとめました。`bd_util.maya.ctrl_shp.ShapeQuery` を含む `bakedanuki-util` と
  組み合わせてください。シーンや個人設定の移行は不要です。
- `bdCtrlShpEditor`で選択だけを変更したとき、ツリーの全行と色見本の照合を省き、
  画面更新ごとに登録情報を一度だけ取得するようにしました。操作や設定、シーンの移行は不要です。
- `bdCtrlShpEditor`で別のCubeを選択したとき、属性行の再利用判定と入力元の切り替えを
  まとめました。`MayaAttributeRow.try_set_binding()` を含む `bakedanuki-util` と
  組み合わせてください。シーンや個人設定の移行は不要です。
- `bdCtrlShpEditor`で代表のCubeを保ったまま他の選択を変更するとき、属性行の接続を維持します。
  未確定の入力は従来どおり取り消し、確定したStepを保ちます。`MayaAttributeRow.discard_pending_input()`
  を含む`bakedanuki-util`と組み合わせてください。シーンや個人設定の移行は不要です。
- `bdCtrlShpEditor`で[ドラッグによる値編集](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-7-7-bdctrlshpeditorへの導入)を
  属性名から開始するように変更しました。倍率を調整するときは、数値行の属性名を中ボタンでドラッグしてください。
  左ボタンで範囲選択するときは属性名を縦にドラッグします。値欄では引き続き文字を選択できます。
- **破壊的変更**　`bdCtrlShpEditor`の`Editor`と`bd_util.maya.ctrl_shp`で
  [値操作API](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-7-四則演算入力と倍率編集)の名前を揃え、旧名を廃止しました。
  `attribute_values()`は`get_values()`、`reset_attributes()`は`reset_values()`に置き換えてください。
  `set_attributes()`は`relative`引数を外し、省略時・`False`時は`set_values()`、`True`時は
  `add_values()`を使います。`bakedanuki-util`も工程4-7-7以降の版へ更新し、起動中のMayaには
  `bd_tools.reload_package(reload_util=True)`で反映してください。設定・シーンの移行は不要です。
- `bdChannelBox`の値編集行に共通部品`bd_util.maya.ui.MayaAttributeRow`を採用しました。
  行の配置や操作方法は従来どおりです。`bakedanuki-util`もこの部品を含む版へ更新してください。
  既存のStep設定、ウィンドウ配置、シーンの移行は不要です。
- `bdCtrlShpEditor`の検索と表示設定を「フィルター」にまとめ、上部の3ボタンを撤去しました。
  登録・登録解除・グループ作成にはツリーの右クリックメニューやショートカットを使います。ツリーが空のときは
  中央に登録方法を表示します。`window.add_button`、`window.remove_button`、`window.group_button`を
  操作していたスクリプトでは、`window.editor`の`add_selection()`、`remove_controllers()`、
  `group_items()`に対象を指定し、変更後に`window.refresh(edited=True)`を呼んでください。
  「フィルター」のタイトルとメニューの見出しは不透明度70%で表示します。
  `bd_util.ui.GroupBox`を利用するため、`bakedanuki-util`も更新してください。設定とシーンの移行は不要です。
- `bdCtrlShpEditor`でグループ名をクリックすると配下の行も選択し、有効なコントローラーを
  Mayaでまとめて選択します。Ctrlクリックで一部を外せます。登録先の指定やグループ解除には
  直接選んだ行だけを使います。ウィンドウを直接操作するコードで`controller_tree.selectedItems()`
  からグループ操作の対象を取得していた場合は、`controller_tree.selection()`で
  直接選んだ`Group`とコントローラーの短名を取得してください。設定とシーンの移行は不要です。
- `bdCtrlShpEditor`の右クリックメニューを操作対象ごとに分類し、利用できない項目を
  グレーアウトします。「空の子グループを作成」は「空グループ」→「子に作成」に移りました。
  コントローラーの登録・解除にも対応し、右クリック時はMaya側の登録候補を維持します。
  toolsと一緒に、`bd_util.ui`の`add_menu_section`と`confirm_items_near`を含む
  `bakedanuki-util`へ更新してください。
- `bdCtrlShpEditor`の一覧をツリーに変更しました。ウィンドウを直接操作するコードは
  `window.controller_list`を`window.controller_tree`に変更してください。
  最上位の取得は`item(i)`から`topLevelItem(i)`へ、表示名は`text()`から`text(0)`へ移行します。
  `bd_util.ui.TreeWidget`を含む`bakedanuki-util`と`bakedanuki-tools`を一緒に更新し、
  起動中のMayaには`bd_tools.reload_package(reload_util=True)`で反映してください。
  既存設定とシーンの移行は不要です。
- `bdCtrlShpEditor`の`Editor.add_controllers()`、`select_controllers()`、`remove_controllers()`は
  操作対象を可変長位置引数で受け取ります。リストを直接渡す呼び出しは変更が必要です。
  `editor.add_controllers(ctrls)`は`editor.add_controllers(*ctrls)`に、
  `editor.select_controllers(["arm"])`は`editor.select_controllers("arm")`に、
  `editor.remove_controllers(ctrls)`は`editor.remove_controllers(*ctrls)`に書き換えてください。
  `entries()`はグループ階層をたどった順でコントローラーを返します。設定とシーンの移行は不要です。
- bdChannelBoxはアニメーション再生中、再生直前の表示を保って属性の監視と編集を休止する。
  再生が止まると、前面にあるときだけ停止フレームの値と現在の選択を同期する。
- bdChannelBoxの下部の通知欄を廃止し、属性一覧の高さを確保する。操作の失敗と報告対象の
  除外理由は、Mayaのスクリプトエディタ履歴に`[bdChannelBox]`の警告として残す。
  通常の成功通知を廃止し、編集中の外部改名は名前欄の警告アイコンで知らせる。
- bdChannelBoxの値編集と表示・ロックの属性行を、Maya標準の16論理pxを基準に表示倍率に合わせて揃える。
  値・Step・直接入力欄の縦余白を詰め、大きいフォントでは文字が収まる行高を確保する。
  上部のモード・プリセット・属性フィルターにも同じ高さを使い、3行の間隔を詰める。
  入力部品の基準高とスタイルをutilへ共通化するため、toolsとutilを合わせて更新する。
- bdChannelBoxがドックの背面タブにある間は、Mayaの選択・属性・時刻などの監視と
  画面更新を休止する。タブを前面に戻すと、現在のシーンから表示を同期する。
- bdChannelBoxの値編集Modeで、表示用Bindingの構築範囲内だけ固定Mayaイベントの
  登録を共有する。表示・ロックModeは共有対象外とし、各Bindingの対象・値・検証と
  node固有の監視は個別に管理する。utilの複数属性Bindingは初回取得のsnapshotを
  外部通知前に一回だけ消費し、取得中の変更・削除・再入時は全対象を再取得する。
  通常refresh・入力前の再検証と、選択変更時の旧Bindingの即時終了を維持する。
  前回の選択切替改善の完了後に、追加の改善として実装。読取りと通知登録回数の削減、
  同process内の時間比較とばらつきは`docs/bd_channel_box.md`の検証記録へ記載する。
  scene・設定の移行は不要。toolsとutilを更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの選択変更・表示更新で、正式属性path・型・入力形式が共通する行と
  入力欄を再利用し、追加・削除・数値範囲や表示精度の変更は該当行だけ更新する。
  表の並べ替えでも残存行を維持する。旧選択のBinding・未確定入力・連続操作は
  終了させ、新しいBindingへ接続し直す。`row_widgets`の各行は選択変更後も
  存続する場合があるため、属性情報やBindingは使用時に`row.row`から取得する。
  `ChannelTableView.rows`は読み取り専用となり、構成の変更には`set_rows()`を使う。
  設定・sceneの移行は不要。toolsとutilを更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxのUndo／Redoで、選択実体・属性構成・数値入力範囲が同じ場合は
  既存の入力行と監視を保持し、値と編集可否だけを同期するよう変更。
  属性の追加・削除・改名、表示対象やhard limitの変更では再構築する。
  未確定入力・選択肢・連続編集と一時対象はUndo時に終了し、古い値の再確定を防ぐ。
  utilの複数属性BindingはUndo／Redo中の途中値の読取りを最終状態の同期へまとめる。
  設定・sceneの移行は不要。toolsとutilを更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの「手動登録の表示順」を、左ドラッグの範囲選択と中ボタンドラッグの
  並び替えに対応。非連続の選択行も元の表示順を保って移動先へまとめて挿入し、
  挿入線・上下端の自動スクロール・Escと一覧外での取消・移動後の選択保持を提供する。
  左のボタンを除外・上へ・下へに変更し、除外20×20を維持して残りの高さを上下へ均等配分する。
  上下ボタンの一段移動、保存・破棄、JSON形式とsceneは維持し、設定の移行は不要。
  toolsとutilを両方更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
  2026-11-03に利用者の動作確認・コミット・プッシュが完了し、今回の拡張を完了とした。
  利用者の確認Maya versionは未申告。
- bdChannelBoxのカスタムフィルターに、ノード型ごとの標準属性追加を導入。
  手動登録を優先して重複を除き、Keyable・ChannelBox・両方の条件に合う現在の属性を
  先頭または末尾へ追加できる。初期値は追加OFF・両方・末尾で、「含めない」は手動登録だけを外す。
  フィルターの新規・明示保存は型ごとの`include`と`standard`を持つschema version 3へ更新。
  version 1/2は追加OFFで読み、読込だけでは書き換えない。version 3を共有する全環境もtoolsを更新する。
  utilの共通ComboBoxは画面内で可能な限り全件を表示し、収まらない場合はスクロールする。
  toolsとutilを両方更新し、`bd_tools.reload_package(reload_util=True)`で反映する。sceneの移行は不要。
  2026-11-01に利用者の動作確認・コミット・プッシュが完了し、今回の拡張を完了とした。
  利用者の確認Maya versionは未申告。
- bdChannelBoxの値編集・表示ロックの属性行から、属性名・入力欄・接続色帯・状態ボタンの
  説明tooltipを削除。float・整数のStep欄の操作説明も、このツール内では表示しない。
  接続色・入力制限・Step操作・操作時の通知と、メニュー・管理画面の補助tooltipは維持する。
  toolsだけを更新し、`bd_tools.reload_package()`で反映する。設定・sceneの移行は不要。
- bdChannelBoxの共通ヘッダーを、Mode・プリセット・Attribute Filterの順へ変更。
  設定Modeのプリセット新規作成・名前変更も同じ行へ移し、3行のラベルと選択欄の左端を揃える。
  区切り線と全体保存・破棄・管理は3行の下へ配置し、Mode切替でも列位置を維持する。
  JSON・個人設定の移行は不要で、toolsのreloadで反映する。
- bdChannelBoxの実削除確認を、概要・削除対象のコンボボックス・対象別の参照元一覧へ整理。
  切替時は実際に書き換える共有JSONと件数だけを更新し、削除対象の全件は維持する。
  確定ボタンへ全削除件数を表示し、参照元0件は件数と空の一覧で示す。
  グループの登録情報整理は維持し、削除確認での内部処理の説明は省く。
  JSON・個人設定の形式変更はなく、toolsのreloadで反映する。
- bdChannelBoxの新規作成・追加・複製・移動・エクスポートのパス選択をMaya標準画面へ統一。
  初期寸法は`bd_channel_box/config.py`の`PATH_DIALOG_WIDTH`と`PATH_DIALOG_HEIGHT`で指定する。
  旧`EXPORT_DIRECTORY_DIALOG_WIDTH/HEIGHT`を変更していた場合は、値を新しい2変数へ移す。
  3一覧の読込成功を「済」、読込エラーの文字色をRGB(255, 96, 96)へ変更。
  リネーム右に実ファイルの移動、除外右に実ファイルの削除を追加し、全段で複数選択に対応。
  配下の実ファイルを残して全既知参照を更新し、失敗時はファイル・登録・選択を復元する。
  未保存変更は保存してから続行し、実削除は対象と参照元件数を確認してから確定する。
  「登録から削除」を「除外」とし、追加・除外のアイコンを変更。
  toolsとutilを更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの管理画面3一覧に、右クリックした行のパスをExplorerで開く・コピーする
  メニューを追加。選択と下段表示を保持し、未保存の改名先も表示中のフルパスを扱う。
  エクスポート完了画面は読み取り専用のパス欄に変更し、標準のコピー操作と同じメニューを提供。
  ファイルは親で選択、ディレクトリは中身を開く共通仕様をutil側で提供する。
  toolsとutilを更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxのエクスポート先選択を、上部のパス欄を編集できるMaya標準画面へ変更。
  初期幅・高さは`bd_channel_box/config.py`の`EXPORT_DIRECTORY_DIALOG_WIDTH`と
  `EXPORT_DIRECTORY_DIALOG_HEIGHT`へ集約し、Qtの論理ピクセルで直接指定する。
  初期値は1200×650。操作起点への配置と画面端補正を維持し、表示後も手動で調整できる。
  toolsとutilを更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの未保存確認、エラー通知、既存JSONの追加画面を、操作開始位置を
  中心に表示する。画面端ではクリックしたモニターの作業領域へ外枠まで収める。
  確認を挟む後続画面とQt標準の上書き確認も同じ起点を使い、キーボード操作では
  操作元の部品付近へ表示する。追加画面は保存画面と同じQt版へ統一する。
  本体と継続作業用Windowは保存配置を優先する。scene・JSON・個人設定の移行は不要。
  utilとtoolsを両方更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
  `CustomFilterManagerDialog`を直接構築する場合、`confirm_create`のcallbackを
  引数なしから操作起点の`QPoint`を受け取る形へ移行する。
- 上部の`bakedanuki`と`tools`を、メニュー先頭の点線から切り離して表示可能に変更。
  切り離し側からも各ツールの起動と起動時表示の設定を操作できる。
  対応するutilへ更新し、Maya再起動または`bd_tools.reload_package(reload_util=True)`で
  メニューを再生成して反映する。scene・保存設定の移行は不要。
- 上部メニューの3ツール起動項目を、公開`show()`を呼ぶMEL文字列へ変更。
  メニューからShelfへ登録したコマンドを、そのまま標準マーキングメニューにも利用できる。
  各コマンドは毎回importし、メニュー自動登録OFFや開発reload後も独立して実行する。
  toolsとutilを更新し、実行中のMayaでは`bd_tools.reload_package(reload_util=True)`で反映する。
  scene・設定の移行は不要。
- bdChannelBoxのフィルター・プリセットの新規作成・リネーム画面を、操作開始時のカーソル位置付近へ表示。
  モニターの作業領域へタイトルバー・外枠まで収め、未保存確認を挟んでも最初の位置を維持する。
  共用する管理画面の作成・複製・改名も同じ表示を使う。保存先選択はWindows標準版からQt版へ変更し、
  初期フォルダー・`_copy`初期名・既存ファイルの保護を引き継ぐ。
  utilにも配置APIを追加したため、toolsとutilを更新し`reload_package(reload_util=True)`で反映する。
- bdChannelBoxのカスタムフィルター設定で、共通の保存・破棄・管理アイコンを右寄せに変更。
  管理画面の新規作成・追加は各段の選択中の現在行、設定画面の新規作成は編集中の項目の
  親フォルダーを初期表示する。未選択・親フォルダー消失時は種類別prefsへ戻す。
  複数選択時も現在行を基準にし、読込エラーだけなら既存の親フォルダーを使用する。
  複製は元フォルダーと`_copy`初期名を維持する。設定・JSONの移行は不要。
- bdChannelBoxへ共有JSONによる「プリセットグループ → プリセット → カスタムフィルター」を追加。
  プリセットごとにフィルターの登録・順序・表示ON/OFFを保持し、全Mode共通の行で切り替える。
  管理画面を縦3段の複数選択一覧へ拡張し、現在行の内容を次の段に表示する。
  保存・破棄・管理を設定Modeの共通操作へ移し、管理画面も同じ構成と属性編集の下書きを扱う。
  選択情報だけは個人設定へ自動保存し、構成変更は共通の保存で確定する。
  旧登録一覧は最初のグループ・プリセットへ移行し、既存フィルターの場所・順序・ON/OFFを維持する。
- カスタムフィルター・プリセット・グループの表示名を、拡張子を除いた実ファイル名へ統一。
  新規・明示保存するフィルターは`name`のないschema version 2を使い、version 1も読込可能とする。
  旧JSONの`name`とファイル名が異なる場合は表示がファイル名へ変わる。読込だけでは書き換えない。
  version 2で保存したフィルターを使う環境も、この版以降のtoolsへ更新する。
  実ファイルの改名時は登録済みグループから参照をたどり、既知の参照元も更新する。
  未登録ファイルや別環境へ配布済みのコピーは、関連ファイルを改めて共有する。
- 新規作成の初期フォルダーを、使用中Mayaの`prefs/bakedanuki/tools/bd_channel_box/custom_filter/`配下の
  `preset_group`・`preset`・`filter`へ種類別に分ける。複製は元ファイルのフォルダーを初期表示する。
  既存ファイルの自動移動は行わず、任意の共有先も引き続き指定できる。
- bdChannelBoxのカスタムフィルター管理を、設定メニュー・歯車の操作位置付近へ毎回表示する。
  表示中も同じWindowを再配置して前面に出し、選択・現在行・手動サイズを維持する。
  操作したモニターの作業領域へタイトルバー・外枠まで収め、画面より大きい場合だけ縮小する。
  JSON・登録設定の移行は不要。
- bdChannelBoxのカスタムフィルター管理で、名前左の表示チェックを目のアイコンへ変更。
  ONは`ghostingVisible.png`、OFFは`ghostingHidden.png`を16×16で描画し、
  約20×20の領域をクリックし、選択内なら選択全件をクリック行の反対状態へ揃える。
  選択外ならその1件だけを切り替え、複数選択とcurrentは維持する。
  一覧と操作ボタンではSpaceによる行選択・ボタン押下を行わず、
  予約・押下・解放をMayaへ受け流して標準Hotboxを優先する。
  その他のキー操作と、作成・名前変更などで開く入力ダイアログのキー処理は維持する。
  長いファイルパスは左側を省略し、末尾のファイル名を優先して表示する。
  registryへ`set_enabled_many()`を追加し、一括切替の保存と通知を一度にまとめる。
  3列構成・列幅配分・読込状態の表示と公開`tree_widget`の型は維持する。
  内部のチェック状態と登録設定を引き継ぐため、JSON・個人設定の移行は不要。
- bdChannelBoxのカスタムフィルター管理で、名前と読込状態の列幅を内容に合わせ、
  ファイルパス列は残りの幅いっぱいに広げる。Windowの拡縮時もパス列だけが追従する。
  JSON・登録設定の移行は不要。
- bdChannelBoxのカスタムフィルター管理を、説明・操作アイコン・3列一覧の順に配置。
  階層なしのQTreeWidgetでフィルター名・ファイルパス・読込状態を表示し、列幅調整と
  Ctrl／Shiftによる行の複数選択に対応する。表示チェックと操作対象の行選択は独立する。
  登録削除と上下移動は選択全件を対象とし、相対順を保って1段移動する。選択に端を含む方向は
  移動不可とし、複製は正常な1件選択時だけ有効にする。再読込・移動・チェックで選択とcurrentを維持する。
  パス全文と読込エラー理由は各行のtooltipで確認し、下部には登録設定自体の読込・保存エラーだけを表示する。
  UI直接参照は`list_widget`（QListWidget）から`tree_widget`（QTreeWidget）へ移行し、
  `details_label`を廃止して`storage_error_label`を追加する。
  registryへ`remove_many()`・`move_many()`を追加。JSON・個人設定の形式と既存登録の移行は不要。
- bdChannelBoxのカスタムフィルター管理の操作を、設定画面と同じ20×20のアイコンボタンへ変更。
  新規作成・追加・複製・登録削除・上へ・下へ・全て再読込を左寄せで並べ、操作名をtooltipに表示。
  追加は`item_add.png`、複製は`polyCopyUV.png`、全て再読込は`UVTkRotateCW.png`を使用する。
  個別の再読込ボタンを廃止し、UI直接参照は`reload_button`から`reload_all_button`へ移行する。
  管理ボタン7個の型は`QPushButton`から`QToolButton`へ変更。JSON・個人設定の移行は不要。
- bdChannelBoxのカスタムフィルター設定でQToolBoxの背景をMayaのWindow配色へ統一。
  操作行の右端に`QR_settings.png`の管理ボタンを追加し、未保存編集を保持して
  メニューと同じ管理ウィンドウを開く。フィルター未選択でも使用可能。設定・JSONの移行は不要。
- bdChannelBoxのカスタムフィルター新規作成・複製を保存先ダイアログに一本化し、
  選んだJSONファイル名から表示名を決める。既存ファイルは上書きせず保存先を選び直せる。
  名前変更は同じフォルダーのJSONファイル名と表示名を保存時に合わせて変更し、
  衝突・不正名は入力中に説明してOKを無効にする。保存直前にも衝突と外部変更を検査する。
  登録順・ON/OFF・各モードの選択と値編集の保存済み選択は新pathへ引き継ぐ。
  既存JSONは自動改名せず、名前が重複する編集候補はファイル名・フォルダーで区別する。
  JSON・個人設定の形式変更は不要。ほかの環境で旧pathを登録している場合は新pathを登録し直す。
- カスタムフィルター設定の表示順と属性候補を、縦分割からQToolBoxの2ページへ変更。
  初回は属性候補を開き、Window内のページ選択、検索、一覧選択・スクロール位置を保持する。
  ページ切替で未保存編集を維持し、見出しの重複をなくす。
- bdChannelBoxのAttribute Filter直下の横線を、全モードで
  「移動・回転をセット（子を維持）」と同じフラットな表示へ変更。
- bdChannelBoxのカスタムフィルター設定では、画面の右クリックでStep設定を表示しない。
  表示順一覧に「除外する」を追加し、選択内の右クリックでは複数選択を維持、選択外ではその1行を対象にする。
  余白・空一覧は選択を保ってメニューを出さない。除外は既存ボタンと同じ下書きの操作に統一する。
  設定モードの属性検索欄は標準メニューと親への右クリック伝播を抑止し、文字入力と標準編集キーを維持する。
  値編集・表示とロックのStepメニュー、JSON・個人設定・sceneの形式は維持し、移行は不要。
- bdChannelBoxのMode・Attribute Filterを全モード共通のヘッダーへ分離し、直下へ横線を追加。
  Attribute Searchを線の下へ移し、モードや検索表示の切替で上2行の幅が変わらない配置にする。
- カスタムフィルター設定の選択行右端に、新規作成・表示名変更・保存・破棄の20×20アイコンを集約。
  表示名変更は`fileTextureEdit.png`、保存は`fileSave.png`、破棄は`redo_s.png`を使用する。
  名前変更はダイアログから下書きへ反映し、JSONのファイル名・pathは維持する。
  保存前の名前と未保存印`*`を編集用ComboBoxに表示し、保存・破棄は変更時だけ有効にする。
  常設の名前入力欄・状態ラベルと下部ボタン行は廃止し、型調査失敗は共通通知欄へ移す。
  UI直接参照では`setup_panel.name_edit`から`rename_button`経由の操作へ移行する。
  `status_label`は廃止し、保存・破棄ボタンの型は`QToolButton`へ変更する。JSON・設定の移行は不要。
- bdChannelBoxの新規カスタムフィルターの初期保存先を、使用中Mayaの
  `prefs/bakedanuki/tools/bd_channel_box/custom_filter`へ変更。未作成ならフォルダーを用意する。
  任意の保存先と、複製時に元JSONのフォルダーを開く動作は維持する。既存JSONの移動は不要。
- 値編集モードのAttribute Filter選択をMaya version別に自動保存し、再表示・reload・再起動で復元する。
  標準IDまたはカスタムJSON pathを`ui.ini`の`preferences/main/values_attribute_filter`へ保存する。
  利用不能なカスタムと不正・未設定の保存値は`keyable + channelbox`へ戻す。
  ほかのモードの選択・Mode自体・検索文字列は保存しない。既存設定の移行は不要。
- カスタムフィルター設定の新規作成をComboBox右隣の`fileNew.png`、型定義削除を
  ノード型ComboBox右隣の`RS_delete.png`の20×20ボタンへ変更。
  候補全件の含める／含めないボタンと0件定義ボタンを削除する。
  複数選択した候補への所属操作と、既存JSONの空配列の意味は維持する。JSON・sceneの移行は不要。

### Fixed

- `bdCtrlShpEditor` で Wide と Guide Line を選び、Guide Line から両方を OFF に
  ドラッグしたときも、1回の Undo で元に戻せるようにしました。ドラッグ中に外部から
  編集対象の一部が無効になった場合は、まとめて仮反映を取り消します。
- `geoOffset` を3成分まとめて変更したときにも Offset Line の編集可否を更新します。
  また、複数の joint が同じ本体シェイプを共有している場合に、表示タブの Draw Style が
  別の親の値を示す問題を修正しました。シーンと個人設定の移行は不要です。
- `bdCtrlShpIconEditor` で作成直後の変形版が見本に写り込む問題を修正しました。
  工程6-16-5-10-1に対応した `bakedanuki-util` を使用してください。既存の撮影設定はそのまま使えます。
- `bdCtrlShpIconEditor` を閉じると `cleanupModelPanelBar` で構文エラーが出る問題を修正しました。
  パネルの作成前に親レイアウトに名前を付け、終了処理が未定義の場合にも対応しました。
- `bdCtrlShpEditor` で変形版の形状タイプを連続変更した後や `None` で削除した直後に、
  Undo で形状名だけが戻り、ビューに表示されない問題を修正しました。
  工程6-10-4に対応した `bakedanuki-util` を使用してください。シーンと個人設定の移行は不要です。
- `bdCtrlShpEditor` の数値欄にフォーカスが残ったまま形状を置換したり、`None` を経て
  再作成したりすると、属性欄が末尾までスクロールすることがありました。
  旧シェイプの入力欄が無効になるときのフォーカス移動を修正しました。
  シーンと個人設定の移行は不要です。
- `bdCtrlShpEditor` で通常版と変形版を切り替えた後、別の形状に置換すると、
  退避した接続の更新中に `dictionary changed size during iteration` が発生する場合がありました。
  Undo履歴から消えた実体を除いて接続情報を更新するように修正しました。
  シーンと個人設定の移行は不要です。
- `bdCtrlShpEditor` をドックに表示した後、複数行の登録や一括置換でツリーの更新が
  止まる場合がありました。形状列の幅を調整するときに現在のヘッダーを取得するように
  修正しました。既存のシーンや個人設定の移行は不要です。
- `bdChannelBox` の[数値の直接入力](bakedanuki/bakedanuki-tools/docs/bd_channel_box.md#数値の直接入力)で、
  Tabを押すと行の選択だけが移り、Enterで確定すると値欄からフォーカスが外れる問題を修正しました。
  Tab／Shift＋Tabは移動先の1行、Enterは元の選択範囲へ続けて入力できます。
  設定やシーンの移行は不要です。
- `bdCtrlShpEditor` と `bdChannelBox` で、縦位置の違うモニターへドラッグしたときに
  横移動だけでラダーの段が変わる問題を修正しました。工程4-11-7の `bakedanuki-util` に
  更新してください。設定やシーンの移行は不要です。
- Maya 2025の`bdCtrlShpEditor`で、数値の直接入力やフォーカス移動、ホイール、
  中ボタンドラッグで`QValidator`のエラーが繰り返し出る不具合を修正しました。
  共通の数値欄を修正した`bakedanuki-util`も更新してください。設定・シーンの移行は不要です。
- `bdCtrlShpEditor`で欠損中の登録と同名に改名された行があるとき、
  `preview_move()`と`move_items()`の挿入位置がずれる問題を修正しました。
  `index`は移動対象を除いた`children()`の順で指定してください。設定とシーンの移行は不要です。
- bdChannelBoxの管理画面から新規作成・複製した後に、管理画面まで閉じる挙動を修正。
  管理画面は開いたまま作成行を選択し、設定モードの編集対象にも引き続き反映する。
- Maya 2027のQt型定義差で、bdChannelBoxの一括数値入力に出るPyright警告を修正。
  `findChild()`の呼出し境界に型を明示し、入力動作・scene・設定は変更しない。
- `overrideColor`など、byte属性の下限0または上限255を持つ狭い範囲で
  Step欄が表示される判定をutil側で修正。0～31などは`[値][Slider]`を表示する。
  型既定の全範囲0～255はStep表示を維持する。utilも更新して
  `bd_tools.reload_package(reload_util=True)`で反映する。設定・sceneの移行は不要。

### Added

- `bdCtrlShpIconEditor` で[更新したアイコンを即時反映](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#更新したアイコンの即時反映)するようになりました。
  撮影に成功した形状だけが、比較欄の上段と同じMayaで開いている `bdCtrlShpEditor` の
  形状一覧・カテゴリ・ツリーで切り替わります。既存設定やシーンの移行は不要です。
- `bdCtrlShpIconEditor` に[保存済みの設定で撮影、設定を保存して撮影](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影設定の保存とアイコンの更新)を追加しました。
  工程6-16-5-3対応の `bakedanuki-util` が必要です。操作中のMayaと同じ年版で1形状だけを
  非同期に撮影します。既存設定の移行は不要です。開発版のファイル更新はUndoの対象外です。
- `bdCtrlShpIconEditor` に[撮影設定を保存](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影設定の保存とアイコンの更新)を追加しました。
  工程6-16-5-2対応の `bakedanuki-util` が必要です。開発環境で指定した形状のJSONだけを更新します。
  通常版と変形版は同じファイルを使用し、既存の設定はそのまま使えます。
- `bdCtrlShpIconEditor` に[撮影設定のコピー・貼り付けと既存設定の取得](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影設定の共有と再撮影)を追加しました。
  読み込み時は同じ形状の本体と共有カメラ `persp` が変更されます。1回のUndoで両方を戻せます。
  工程6-16-5-1対応の `bakedanuki-util` と `bdUtilCommands.py` が必要です。更新前のコマンドを
  ロード済みの場合はシーンを保存してMayaを再起動してください。既存の撮影設定はそのまま使えます。
- `bdCtrlShpIconEditor` にノード型名と[完成見本の比較](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#構図の調整と完成見本)を追加しました。
  `window.capture_settings()` の角度は本体を基準とした `|persp` の向きになります。以前の0度固定の
  設定が必要な場合は `ctrl_shp.icon_capture.settings_from_source()` を使えます。
  工程6-16-4対応の `bakedanuki-util` と一緒に更新してください。シーンや設定の移行は不要です。
- `bdCtrlShpIconEditor` に[撮影対象](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#撮影条件の取得元)の
  指定欄を追加しました。本体または親を手入力、選択、ドロップで指定し、変形前の形状設定を取得できます。
  工程6-16-3-3対応の `bakedanuki-util` と一緒に更新してください。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` の[開発メニュー](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#開発メニューと起動方法)と
  `bd_ctrl_shp_icon_editor.show()` から、標準の `persp` で構図を調整する
  `bdCtrlShpIconEditor` を開けるようにしました。工程6-16-3-1対応の `bakedanuki-util` が必要です。
  既存のシーンや設定の移行は不要です。
- `bdCtrlShpEditor` の[Python API](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程5-5-editorから変形を操作する)に
  `capture_settings()`、`preview_deformable()`、`set_deformable()`、`deform_inputs()` を追加しました。
  `preview_shape()` と `set_shape()` でも `deformable` を明示できます。省略時の挙動は従来どおりです。
  工程5-5対応の `bakedanuki-util` を使用してください。シーンや設定の移行は不要です。
- `bdCtrlShpEditor` のカラータブから、ビューポートの[選択項目のハイライト](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-12-5-1-ビューポートの選択項目のハイライト切替)
  を切り替えられるようにしました。アクティブビューだけの切替と、非表示を含む全ビューへのON／OFFに対応します。
  `bd_util.maya.ui.add_selection_highlighting_menu()` を含む `bakedanuki-util` に更新してください。
  設定やシーンの移行は不要です。
- `bdChannelBox` の値編集モードで、Step欄がある数値行の属性名からドラッグ中に
  [上下移動で加算の刻み幅と乗算の感度を切り替えられるようにしました](bakedanuki/bakedanuki-tools/docs/help/tool/bd-channel-box/index.md#属性名をドラッグして値を変える)。
  `ChannelBoxController` に `value_drag_step_keys()` と `preview_value_drag_deltas()` を追加しました。
  工程4-11-6以降の `bakedanuki-util` が必要です。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` のStep欄がある数値行で、属性名を中ボタンでドラッグしながら
  [×2・×10・×100の感度を切り替えられるようにしました](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#中ドラッグの乗算)。
  情報窓に代表の現在値と、全対象に適用した倍率を表示します。
  工程4-11-5以降の `bakedanuki-util` が必要です。設定やシーンの移行は不要です。
- `bdCtrlShpEditor` のStep欄がある数値行で、属性名を左ボタンで横にドラッグした後、
  上下に動かすと[一時的に刻み幅を切り替えられるようにしました](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#工程4-11-ドラッグ編集中のstepと感度の切り替え)。
  情報窓に代表の現在値と増減量、ラダーにStepの候補を表示します。
  工程4-11-4以降の `bakedanuki-util` と組み合わせてください。起動中のMayaでは
  `bd_tools.reload_package(reload_util=True)` で反映できます。設定やシーンの移行は不要です。
- `bdCtrlShpEditor`の`Editor.controller_query()`を追加しました。同じ表示更新で
  ツリー・選択・形状・変更可否をまとめて照会できます。選択時に要求したパスも取得できる
  `Editor.select_with_paths()` を追加しました。既存のPython APIはそのまま利用できます。
- `bdChannelBox`の値編集モードで[属性名からのドラッグ編集](bakedanuki/bakedanuki-tools/docs/help/tool/bd-channel-box/index.md#属性名をドラッグして値を変える)と
  右クリックの「正負を反転する」に対応しました。左の横ドラッグで数値・真偽値・列挙を、
  中ドラッグで数値の倍率を変更できます。工程4-7-9以降の`bakedanuki-util`が必要です。
  設定・シーンの移行は不要です。
- `bdChannelBox`の数値欄と一括入力欄に[四則演算入力](bakedanuki/bakedanuki-tools/docs/bd_channel_box.md#工程4-7-四則演算入力と倍率編集)を追加しました。
  `+=`・`-=`は同じ型・単位の行へ、`*=`・`/=`は選択した各数値行へ適用します。
  `ChannelBoxController.apply_numeric_arithmetic()`からも利用できます。
  工程4-7-8以降の`bakedanuki-util`が必要です。設定・シーンの移行は不要です。
- `bdCtrlShpEditor`の形状・描画・カラーで[属性名を左ボタンで横にドラッグ](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-7-6-属性名のドラッグ操作)して値を編集できます。
  数値は各行のStepで加減算し、Boolは左右でOFF／ON、Enumは各行の項目順で切り替えます。
  `Editor.begin_value_drag_edit()`でPythonからも仮反映・確定・取消ができます。
  工程4-7-7以降の`bakedanuki-util`が必要です。設定・シーンの移行は不要です。
- `bdCtrlShpEditor`の形状・描画・カラーに[中ボタンドラッグによる倍率編集](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-7-5-中ボタンドラッグによる倍率編集)を追加しました。
  数値行の属性名を左右にドラッグすると、各Cubeの開始値に同じ倍率を掛けて即時反映します。
  Shiftで微調整、Escで取消、中ボタンを離して確定できます。複数行・複数本体でも1回でUndoできます。
  `Editor.begin_scale_edit()`を使うと、Pythonからも倍率を仮反映・確定・取消できます。
- `bdCtrlShpEditor`の形状・描画・カラーに[四則演算入力と「正負を反転する」](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#4-7-3-値欄への入力と右クリック操作)を追加しました。
  値欄に`+=2`や`*=1.5`などを入力すると、各本体・各属性の現在値から一括計算します。
  属性行の右クリックからは反転できる項目だけ符号を変えられます。
  `Editor`にも除算用の`divide_values()`と反転可否を調べる`can_negate_values()`を追加しました。
  設定・シーンの移行は不要です。
- `bdCtrlShpEditor`の`Editor`に`multiply_values()`と`negate_values()`を追加しました。
  登録名やグループを指定して各本体の現在値に倍率を掛けたり、反転できる属性だけ正負を
  入れ替えたりできます。複数の本体と属性を1回のUndo／Redoで戻せます。
- `bdCtrlShpEditor`のツリーに形状名と色見本を追加しました。本体の設定色は塗りつぶし、
  親の設定色は枠線で示します。未選択の行もMaya側の変更やUndo／Redoに追従します。
  設定・シーンの移行は不要です。工程4-5対応版の`bakedanuki-util`を使用中なら、
  toolsだけを更新し、`bd_tools.reload_package()`で反映できます。
- `bdCtrlShpEditor`に「カラー」タブを追加しました。通常版CubeのDraw Overrideの7項目を編集でき、
  インデックスカラーとRGBカラーの値をそれぞれ保持します。パレットやカラーピッカーで色を選ぶと、
  有効化、モードの設定、色の適用をまとめて1回でUndoできます。親の設定は変わりません。
  Draw Overrideの開閉状態を個人設定に保存します。既存の設定やシーンの移行は不要です。
  `bakedanuki-util`も工程4-5対応版へ更新し、起動中のMayaには
  `bd_tools.reload_package(reload_util=True)`で反映してください。
- `bdCtrlShpEditor`に「描画」タブを追加しました。通常版CubeのTemplateとDrawの計11項目を
  複数のコントローラーで一括編集できます。`Fill`の間は線幅など3行を非表示にして値を保持します。
  `rateTmp`と`transparency`のSliderは1回のドラッグをまとめてUndoできます。
  グループの開閉状態と線幅のStepを個人設定に保存します。既存の設定やシーンの移行は不要です。
  `bakedanuki-util`も工程4-4対応版へ更新し、起動中のMayaには
  `bd_tools.reload_package(reload_util=True)`で反映してください。
- `bdCtrlShpEditor`の「形状」タブにScale、Fin、Part、Wide、Guide Line、Offset Line、
  Transformを追加し、通常版Cubeの9グループ59項目を編集できるようにしました。
  最後に選んだコントローラーの設定に応じて詳細行の表示を切り替え、各行の値は保持します。
  追加グループの開閉状態とStepも個人設定に保存します。既存の設定やシーンの移行は不要です。
  工程4-2-4対応版の`bakedanuki-util`を使用中なら、toolsだけを更新し、`bd_tools.reload_package()`で反映できます。
- `bdCtrlShpEditor`の「形状」タブで複数の属性行を選び、選択中のCubeへ一括入力できます。
  右クリックに「表示されている値に揃える」、属性行・グループの初期化、Step設定を追加しました。
  開閉状態とStepは`bd_ctrl_shp_editor/preferences/main`に保存します。
  `bd_util.ui.AttributeRowSelection`を含む工程4-2-4対応版の`bakedanuki-util`に更新し、
  起動中のMayaには`bd_tools.reload_package(reload_util=True)`で反映してください。
  既存コード・設定・シーンの移行は不要です。
- `bdCtrlShpEditor`の「形状」タブにAxisとOffsetの9項目を追加しました。通常版Cubeの軸と
  各面の位置を一括編集できます。Offsetは直接入力で値を揃え、値欄の上下操作で各本体の
  現在値から増減できます。ロックされた属性は除外し、Mayaの警告で理由を知らせます。
  `bakedanuki-util`は`CollapsibleGroup`と`MayaAttributeRow`を含む工程4-2-2対応版を
  使用してください。既存コード・設定・シーンの移行は不要です。
- `bdCtrlShpEditor`の`Editor`に`attribute_values()`、`attribute_editability()`、
  `set_attributes()`、`reset_attributes()`を追加しました。登録名と`Group`を組み合わせて
  通常版Cubeの現在値と編集可否を調べ、指定属性を一括編集・初期化できます。
  `bakedanuki-util`は工程4-1-2対応版を使用し、旧版の`bdUtilCommands.py`をロード済みの場合は
  作業を保存してMayaを再起動してください。既存コード・設定・シーンの移行は不要です。
- `bdCtrlShpEditor`で選択中のコントローラーに対し、Maya上でシェイプを追加・削除したり、
  別の親に移したりすると、「形状」タブの表示と操作可否が自動で更新されます。
  一括編集やUndo／Redoの後も、検索条件、部分選択、開閉状態、スクロール位置を維持します。
  既存の設定・シーンの移行は不要です。
- `bdCtrlShpEditor`の右側に「形状」タブを追加しました。形状タイプで`Cube`を選ぶと
  通常版Cubeを作成・復元し、`None`を選ぶと確認なしで本体を削除します。
  混在時は`Mixed`を表示し、ホイールでの削除を防ぎます。
  左右の分割位置と「設定」→「未フォーカス時のホイール編集」（初期OFF）は
  ツールごとに保存します。既存の設定・シーンの移行は不要です。
- `bdCtrlShpEditor`で`Editor.set_shape(*items, shape_type=None)`を実行すると、確認なしで
  通常版Cubeを一括削除します。親と登録を維持し、同じ`Editor`で`shape_type="Cube"`を
  指定すると短名、色、形状、描画設定が戻ります。削除可否は`Editor.preview_shape()`で
  確認できます。工程3-2で`None`を渡していたスクリプトは削除の意図を確認してください。
  `bakedanuki-util`も工程3-3対応版へ更新してください。旧版の`bdUtilCommands.py`をロード済みなら、
  シーンを保存してMayaを再起動し、utilを追加でリロードせずに試してください。
  画面の変更や設定・シーンの移行はありません。
- `bdCtrlShpEditor`に`Editor.preview_shape()`と`Editor.set_shape()`を追加しました。
  Pythonから変更内容とエラー理由を確認し、`shape_type="Cube"`で本体のない親に通常版Cubeを
  一括作成できます。既存の通常版Cubeと選択を維持し、作成分は1回でUndoできます。
  `bakedanuki-util`も工程3-2対応版へ更新し、旧版の`bdUtilCommands.py`をロード済みの場合は
  Mayaを再起動してください。画面の変更や設定・シーンの移行はありません。
- `bdCtrlShpEditor`に`Editor.shape_states(*items)`を追加しました。Pythonから登録名やグループを
  指定し、Mayaの選択を変えずに現在の形状、変形可能状態、FocusBoundingBoxの有無を確認できます。
  工程3-1-1の`bd_util.maya.ctrl_shp`を含む`bakedanuki-util`に更新してください。
  画面の変更はありません。既存のスクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`に「選択」→「全て選択する」（Ctrl＋A）を追加しました。検索条件に従い、
  折りたたんだ枝も含めてツリー順に選択します。コントローラーの表示がOFFのときは、
  表示対象のグループとその配下だけを選択します。登録・解除、グループ操作、展開・折りたたみにも
  ツリー専用の[ショートカット](bakedanuki/bakedanuki-tools/docs/bd_ctrl_shp_editor.md#右クリックメニュー)を用意し、
  右クリックメニューの各項目に表示します。設定とシーンの移行は不要です。
- `bdCtrlShpEditor`の検索欄の下に「コントローラーをリストに表示する」を追加しました。
  `bdChannelBox`のカスタムフィルターと同じ目のアイコンで表示状態を示します。
  初期状態はONです。OFFにするとグループだけを表示し、検索条件に合うコントローラーの
  一括選択とMayaとの選択同期を維持します。設定は`bd_ctrl_shp_editor/ui.ini`の
  `preferences/main/show_controllers`に保存します。既存スクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`の検索中も、コントローラーの登録・登録解除、グループの作成・改名、
  中ボタンドラッグによる移動ができます。グループ自体を移動すると非表示の子も一緒に移り、
  移動先で隠れている同名グループも確認できます。操作の確定後は同じ条件で再検索します。
  `bakedanuki-util`も非表示行を考慮した挿入位置の判定に対応した版へ更新し、
  起動中のMayaには`bd_tools.reload_package(reload_util=True)`で反映してください。
  既存スクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`の検索中も、条件に合う有効なコントローラーに限り、ツリーとMayaの
  選択を双方向に同期します。検索しただけなら解除時に元の選択と順序を復元し、選び直した場合は
  その選択を維持します。既存スクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`に検索欄を追加しました。Ctrl＋Fで入力を始め、クリアボタンかEscで
  検索を解除すると、リグごとに元の開閉状態とスクロール位置に戻ります。
  検索対象は`bd_ctrl_shp_editor/ui.ini`の`preferences/main/search_target`に保存します。
  検索文字列は保存しません。既存スクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`に`Editor.search_controllers()`、`Editor.search_groups()`と検索対象の型
  `SearchTarget`を追加しました。コントローラーの短名と所属グループの階層にまたがる
  AND検索、`parent`による範囲指定、`include_missing=True`での欠損登録の取得に対応します。
  既存スクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`のツリーで、中ボタンドラッグによる並び替えとグループ間の移動に対応しました。
  左ドラッグによる複数選択を維持し、未選択の行も選択を変えずに移動できます。
  同名グループが生じる場合は、プルダウンで連番付与と再帰的な統合の結果を切り替え、
  選んだ方法を全件に適用します。移動に成功したときだけ、その方法を個人設定に保存します。
  自動展開の直前にグループの枠が2回点滅し、上下端では自動スクロールします。
  キャンセル時には開閉状態とスクロール位置を戻します。
  `ControllerTree.apply_reorder(request)`を直接使う場合は、`MovePreview`を受け取って
  `"rename"`、`"merge"`、キャンセル時は`None`を返す関数を第2引数に追加してください。
  `apply_reorder()`は同名グループの移動に成功した場合に限り、選んだ方法を返すようになりました。
  自動展開前の点滅と`exec_dialog_near()`の`track_child_messages`に対応した`bakedanuki-util`も更新し、
  起動中のMayaには`bd_tools.reload_package(reload_util=True)`で反映してください。
  設定とシーンの移行は不要です。
- `bdCtrlShpEditor`の`Editor.preview_move()`で、移動前に同名グループの連番付与と
  再帰的な統合の結果を確認できます。`Editor.move_items()`に`conflict="rename"`または
  `conflict="merge"`を指定して実行します。省略時は従来どおり同名グループが生じると
  `ValueError`で中止します。既存スクリプト、設定、シーンの移行は不要です。
- `bdCtrlShpEditor`の`window.selected_controllers()`で、ツリー上の選択から重複・欠損を除いた
  コントローラーの短名を選択順のタプルで取得できます。
- `bdCtrlShpEditor`に現在のネームスペースの空グループを一括削除する機能を追加。
  UIでは削除対象の件数とロングネームを表示し、Yesで実行します。
  Pythonからは`Group.long_name`、`Editor.can_add_selection()`、`Editor.empty_groups()`、
  確認画面を開かず削除する`Editor.remove_empty_groups()`を利用できます。
- `bdCtrlShpEditor`のツリーに親グループと空の子グループの作成、改名、解除を追加。
  展開矢印のShiftクリックで配下をまとめて開閉できます。`Editor.tree_rows()`は
  直上の親と項目の組をツリー順に返します。
- `bdCtrlShpEditor`のPython APIに`Group`とグループの作成・改名・解除、移動、並び替えを追加。
  ネームスペースごとに階層を管理し、配下のコントローラーをまとめて選択できます。
- `bdCtrlShpEditor`の第1段階を追加。既存のtransform・jointをネームスペースごとに
  登録・解除し、リストとMayaで複数選択を同期できます。ルートネームスペースは先頭の空欄で選べます。
  欠損行と改名はUndo／Redoに追従します。
  `bd_tools.bd_ctrl_shp_editor.Editor`はUIを開かずに利用できます。
  登録は編集インスタンス内に保持します。
- `bd_tools.help`へ変更不能な`HelpPage`、読み取り専用の`PAGES`、
  `get_url()`・`open_page()`を追加。初回読込で同梱`help/pages.json`を検証・保持し、
  URL生成・明示起動時だけ対応するutilのサイト・ブラウザーAPIを利用する。
  bdChannelBoxの「ヘルプ > オンラインヘルプ」から開き、起動失敗を既存の通知欄へ示す。
  `pages.json`はPythonパッケージと一緒に配布する。公開原稿と3枚のPNGは
  `docs/help/tool/bd-channel-box/`へまとめ、対応表の`source`を配置へ追従させる。
  ページID`bd_channel_box`と公開パス`tools/tool/bd-channel-box/`は維持し、
  原稿・画像はタグ付きソースへ含める。一般公開原稿のrootは`docs/help/`とする。
  個別ヘルプのWeb公開は未実施。`bd_util.site`と`bd_util.py.web`を含む対応utilが必要。
  toolsだけの更新は`bd_tools.reload_package()`、utilも更新する場合は
  `bd_tools.reload_package(reload_util=True)`で反映する。既存設定・sceneの移行は不要。
- bdChannelBoxのカスタムフィルター管理へ、各段の右端にエクスポートボタンを追加。
  グループ・プリセットは選択1件と配下の参照先、フィルターは選択した複数件を出力する。
  保存先内の`export_custom_filter`へ種類別にコピーし、相対参照をその中へ閉じる。
  OFFの参照・順序・共有を維持し、同名ファイルと既存の出力フォルダーは連番で区別する。
  未保存変更は「保存してエクスポート」「キャンセル」で確認し、保存失敗時も出力しない。
  元のJSON・登録形式の移行は不要。utilとtoolsを更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxのカスタムフィルター管理に「複製...」を追加。
  初期名は`元の名前_copy`で、全ノード型・属性順・0件定義を別JSONへ複製する。
  設定画面内の「新規作成...」と、選択ノードまたは登録済みノード型を選ぶComboBoxも追加。
  ノードなしで型の標準属性と保存済みpathを追加・除外・並べ替えできる。
  型情報未確認の保存済み候補は「全て」で表示し、個別ノードの追加属性は「選択ノード」で取得する。
  属性検索を一括操作の下へ移動し、表示順操作を一覧左側の20×20アイコンへ変更。
  新規作成・複製前に未保存変更を確認し、中止時は新しいファイル・登録を残さない。
  utilも更新して`bd_tools.reload_package(reload_util=True)`で反映する。
  JSON形式・保存設定・sceneの移行は不要。
- bdChannelBoxへ「値編集（多数ノード）」モード（`bulk_values`）を追加。
  50ノード以上でも基準ノードの属性・値を表示し、明示的な操作時にだけ
  全選択ノードの対応属性を解決して一括編集する。Step、Slider、右クリック操作は維持する。
  値・ロック・接続状態の混在と全対象の編集可能件数は常時集計せず、表示は基準ノードに限定する。
  操作時の型・範囲・lock検証、途中失敗の復旧、一操作一回のUndoは維持する。
  通常の値編集・表示とロック・カスタムフィルター設定は既存の50ノード制限を維持する。
  utilも更新して`bd_tools.reload_package(reload_util=True)`で反映する。
  モードはWindow内だけで保持し、scene・保存設定・clipboardの移行は不要。
- bdChannelBoxの両側hard limit付き整数行へ`IntSliderSpinBox`を組込み、
  `[値][Slider]`表示と複数の整数・float属性へのライブ入力、一操作一回のUndoに対応。
  制限違反ではその更新全体を拒否し、時刻・選択・ロック変更などで操作を終了する。
  型固有範囲・片側制限・soft limit・同値制限だけの行は`[値][Step]`を使用する。
  保存済み整数StepはSlider表示中も保持し、Step表示へ戻ると復元する。
  行の`editor`は`IntSliderSpinBox | IntValueStepSpinBox`となる。
  値欄の操作は引き続き`editor.spin_box`を使用し、View固有APIの利用前に型を分岐する。
  utilも更新して`bd_tools.reload_package(reload_util=True)`で反映する。
  scene・設定・clipboardの移行は不要。
- bdChannelBoxの整数行にStep欄を追加。既定1の10倍方式と任意の正整数入力に対応し、
  複数行への設定、属性型・正式pathごとの保存、選択属性／全属性リセットを行う。
  floatとの混在選択は全対象を検証し、小数Stepを整数行へ適用する操作は全体を拒否する。
  整数設定は`integer_attribute_steps`へ保存し、既存float設定とsceneの移行は不要。
  Step付き行の`editor`は`IntValueStepSpinBox`で、値欄の直接操作は`editor.spin_box`を使用する。

- bdChannelBoxでMayaのbyte・short・long属性を整数欄として表示・編集できるようにした。
  単一属性とcompound子属性に対応し、複数ノード編集、整列、表示・ロック、
  Copy／Paste、Undoでも整数値と型固有の範囲を保つ。
  clipboard書込みはschema version 3に変わるため、旧版の利用側へ貼り付ける場合は
  利用側も更新する。version 1・2のコピー内容は引き続き読み込める。

### Fixed

- Maya 2027のPyright型検査エラー5件を解消。
  カスタムフィルター設定の`QSplitter.setSizes()`はQt呼び出しの境界で引数型を明示し、
  テストの`QLayout.itemAt()`は項目の存在を確認してからWidgetを取得する。
  分割領域の設定値・UI動作・scene・保存設定は変更しない。

### Changed

- bdChannelBoxの「表示・ロック」も選択数の上限を撤廃し、基準ノードだけを常時表示・監視する。
  混在マーカー・三状態lock・全対象の変更可能件数は表示せず、操作時に必要な属性だけを
  全選択から確認する。表示状態の再選択と同状態の行をなぞる操作も、他の対象へ適用する。
  lockは基準がOFFなら全対象をロック、ONなら全対象を解除する。単発は選択属性全体、
  なぞりは開始列の通過行だけへ一回ずつ適用し、一操作一回Undoと既存の失敗復旧を保つ。
  `ChannelStateRow.state_binding`と`target_names`は表示用の基準一個だけを保持する。
  状態の全対象編集はcontrollerの`set_selected_display`／`set_selected_locked`を使用する。
  カスタムフィルター設定の含める／含めないにも同じ列のなぞりを追加し、未保存データだけを
  通過順で変更する。表示順の更新は終了時にまとめ、保存は「JSONに保存」で確定する。
  utilも更新して`bd_tools.reload_package(reload_util=True)`で反映する。
  scene・JSON・保存設定の移行は不要。
- bdChannelBoxの「カスタムフィルター設定」は選択数によらず基準ノード一個だけを対象にする。
  属性取得・識別情報・構成監視を基準だけに限定し、50ノード以上でも設定画面を表示する。
  設定対象は基準ノードの型で、別の型の定義・未保存データ・Mayaの選択は保持する。
  `controller.node_names`もこのモードでは基準一個だけを返し、値編集へ戻ると全選択を取得する。
  JSON・scene・保存設定の移行は不要。
  toolsのみ更新し、`bd_tools.reload_package()`で反映する。
- bdChannelBoxの値編集を、基準ノードだけを常時表示する方式へ一本化。
  Mode先頭・初期選択は「値編集」とし、選択数の上限を設けず、操作時に全対象を照合する。
  混在値の「•」・接続やlockの混在情報・全対象の編集可能件数は常時計算しない。
  Step・Slider・右クリック・操作時の検証と除外・Undo／復旧を維持する。
  `ChannelBoxMode`から`bulk_values`を削除したため、呼出し側は`set_mode("values")`へ変更する。
  `AttributeRowWidget`の`representative_only`引数は削除し、呼出し側は指定を外す。
  モードは保存しないためscene・設定の移行は不要。utilの変更はない。
- bdChannelBoxの角度（doubleAngle）のSlider付き行で、値欄の上下・ホイールの刻み幅を1へ変更。
  utilの`FloatSliderSpinBox`がstep未指定時に単位種別から選び、通常数値・距離は0.1を維持する。
  Slider分割数・小数精度・Step付き角度行の既定15・保存済みStepは変更しない。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。scene・設定の移行は不要。
- bdChannelBoxの多数ノードモードで、フィルター対象の複数行を構築する間にもnode情報を共有。
  「値を揃える」「丸める」の準備を軽量化し、通常モードと単一行は従来の構築経路を使う。
  utilでは複数属性の値Pasteにも構築中だけ同じ共有を適用し、書込み前に索引を解放する。
  混在判定・型と範囲の検証・除外規則・Undo・失敗復旧、Step・Slider・右クリック操作を維持する。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。scene・設定の移行は不要。
- bdChannelBoxの多数ノード編集で、同時に構築する複数行のノード操作オブジェクトを
  構築中だけ共有し、初期準備の繰り返しを削減。名前・実体・DAG経路と各属性の型を
  再確認し、既存の入力検証・Undo・失敗復旧は維持する。
  enum値Pasteの重複検証をutilで整理し、非表示メニューではPaste説明文のための
  clipboard全量解析を省く。説明文はメニュー表示時、実際のPasteは実行時に最新内容を読む。
  Step・Slider・右クリック操作は維持する。utilも更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。scene・設定・clipboardの移行は不要。
- bdChannelBoxの多数ノード編集で、選択キー全体の有効性を確認した後、操作する型の
  行だけを一括編集用Bindingへ結ぶ。数値・bool・enum・string入力と丸めで非対応型の
  準備を省き、適用候補は操作する型の編集可能件数だけを数え、非対応型は行ごとに報告する。
  フィルター対象の揃え・丸めでは基準以外を正式path・型だけで照合し、丸めはfloat系に限定する。
  選択カーブCopyは値Bindingを作らず対象名を取得し、定義差のあるenum・選択順・曲線の対応を維持。
  Step・Slider・右クリック操作、型・範囲・lock検証、一回Undoと失敗復旧を維持する。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。scene・設定の移行は不要。
- bdChannelBoxの多数ノード操作で、対象照合は正式path・型だけを取得し、
  同時に生成する値Bindingの削除監視をnodeごとに共有する。
  各Bindingの検証・削除履歴・Undo・失敗復旧と、Step／Sliderは維持する。
  値編集行の右クリックメニューは初回利用時に生成・接続し、表示・Undo時の準備を削減。
  UI参照コードの`row.align_action`などは`row.context_menu.align_action`へ移行する。
  `context_menu`は型付きの`AttributeRowMenu`を返す。未使用メニューの終了処理には
  `close_context_menu()`を使う。utilも更新し、`bd_tools.reload_package(reload_util=True)`
  で反映する。scene・設定・clipboardの移行は不要。
- bdChannelBoxの選択カーブのカット・削除で値Bindingの準備を省き、
  一属性選択時はその正式pathだけを調査する。曖昧名は全列挙へ戻し、
  複数属性のnode内順序、異種型の対象、共有曲線の除外とUndoを維持する。
  多数ノードのキー・Layer・mute・lock・表示操作も対象名の照合を値Bindingから分離。
  enum定義が異なる対応先も従来どおり扱い、lock・表示の候補件数と除外理由は
  値編集ではなく各状態操作の可否で通知する。Step・Slider・メニュー構成は維持する。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
  scene・設定・clipboardの移行は不要。
- bdChannelBoxの多数ノード数値入力で、入力前は基準の編集可否と表示単位だけを確認し、
  全対象の値・状態同期を適用後へ集約。書込み前の検証・削除監視・失敗復旧は維持する。
  カーブ貼付は候補の正式pathだけを調べ、値Bindingの準備と全曲線の反復探索を省く。
  コピー時のノード順とキーなしノードの除外順、型をまたぐ貼付・Undoを維持する。
  メニューの移動Freeze可否は、最初の対応transformで判定を終える。
  Step・Slider・右クリック操作・scene・保存設定の変更や移行は不要。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの多数ノードモードで、連続する数値入力の対象準備を短期再利用。
  最初の単発入力は保持せず、同じ対象への次の入力が処理終了後500ms以内に続いた場合に保持する。
  値欄wheelの相対値、Slider wheelの同値適用、各イベントの独立Undoを維持する。
  値・Step・単位・lock・範囲・接続は毎入力で確認し、期限・中断・失敗時に監視を解放する。
  UI・右クリックメニュー・scene・保存設定は変更しない。utilも更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。移行処理は不要。
- bdChannelBoxの多数ノードモードで、Sliderの押下から解放まで対象の照合と一時Bindingを再利用。
  値・lock・範囲・接続の再検証と毎回の復旧値取得、一回Undoを維持する。
  全対象の削除と属性構成変更を監視し、変更・中断・失敗時は旧対象を解放する。
  操作専用Bindingの表示用キー状態取得も省き、常設の基準表示は維持する。
  属性行の選択通知と描画を集約し、途中集合を繰り返し通知しない。
  UI・Step・Slider・右クリックメニュー、wheelの一イベント一Undoは維持する。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。
  scene・保存設定・clipboardの移行は不要。
- bdChannelBoxのlock・表示状態編集で、util側の実体索引を使って多数対象の重複走査を削減。
  値Pasteもutilの共通書込み処理を使い、対象ごとの表示用Binding生成を省く。
  既存の対象判定、状態編集のcallback本数、Undoと失敗復旧は維持する。
  Paste中の対象削除を記録し、同名で再作成された別実体へ追従しない。
  外部処理による削除・再作成自体は復旧対象外とする。
  UI・メニュー・公開API・scene・設定形式は変更しない。utilも更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。移行処理は不要。
- bdChannelBoxの「値編集（多数ノード）」で、enumの明示入力・値揃え・値Pasteに
  utilの`enum_validation="operation"`を使用する。開始時の全定義を固定し、
  書込み直前の基準と当該対象、終了時の全対象を確認して重複検証を減らす。
  後続・既適用・未書込み対象や別行の変更検出が終了時まで遅れる場合がある。
  変更時は値の復旧を試みるが、外部callbackの副作用と定義自体は復旧対象外で、
  復旧不能時はエラーにする。通常モードは従来の検証方式を維持する。
  新しいUIモードは増やさず、Step・Slider・メニュー、scene・設定形式は変更しない。
  utilも更新し、`bd_tools.reload_package(reload_util=True)`で反映する。移行処理は不要。
- bdChannelBoxのenum一括入力で、utilが共有する属性定義の重複検証を削減。
  `drawStyle`など同じ属性実体を持つ対象は、検証のたびに共有定義を一度だけ取得する。
  別実体のカスタムenumは個別に検証し、定義変更の検出・Undo・失敗復旧を維持する。
  UI・メニュー・設定形式は変更しない。utilも更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。scene・設定の移行は不要。
- utilのパス解決API改名に合わせ、3ツールのアイコン定義を`resolve_relative_path()`へ変更。
  `icon_path()`を直接利用するスクリプトは新しい関数名へ置き換え、utilとtoolsを同時に更新する。
  画像pathの組み立て方・表示・scene・保存設定は変更しない。
- 3ツールの`MENU`は共通の`bd_util.py.path.resolve_relative_path(__file__, 画像名)`で解決する。
  メニューの画像情報は登録時に読み込み、`import bd_tools`だけではutilを読み込まない。
  アイコン取得にはutilを利用するが、ツールのUI本体は読み込まない。
  このAPIを含むutilとの同時更新が必要。sceneと保存設定の移行は不要。
- 3ツールの画像pathを各`icon/__init__.py`の`MENU: Final[Path]`へ移した。
  親packageの公開関数・Window classは初回の属性参照時に読み込み、
  メニュー登録時はUI本体を読み込まずに定数を利用する。既存APIと型補完は維持する。
  仮アイコンは文字を拡大し、長い方向の外周に2〜3px程度の余白を残す。
  sceneと保存設定の移行は不要。
- bdChannelBoxの整数欄で、時間カーブ・SDK・short／longのAnimation Layerへの
  入力・上下・整列・値Pasteを既存型と同じAuto Key規則で処理する。
  Enterの欄内受理と初回クリックの全選択も揃えた。小数カーブの整数評価による
  Key Alteredの誤判定を修正。利用側は対応するutilへ同時更新し、開いているMayaでは
  `bd_tools.reload_package(reload_util=True)`で反映する。scene・設定・clipboardの移行は不要。
- `bd_util.Nodes` の操作入口を保持する推奨変数名を `bd_nodes` に統一。
  内部コードと開発規約を揃え、ノード名の集合と区別する。
- bdChannelBoxの数値欄を150 pxから156 px、共通入力列を216 pxから222 pxへ広げた。
  Maya 2027でも20文字程度の数値が入力欄内に収まるようにし、sceneと保存設定は変更しない。
- bdChannelBoxの3つの値設定メニューから開くWindowを、単独起動できる
  `bd_tools.bd_child_compensated_set`と`bd_tools.bd_rotation_preserving_pose`へ分離。
  bdChannelBoxは公開`show()`を呼ぶ入口とし、共通の選択監視・XYZ入力部品は
  `bd_tools._shared`へ移した。旧`bd_channel_box`配下のWindow moduleとdialogは削除。
  両WindowのworkspaceControl IDとMayaの復元経路を新package名に変更したため、
  旧ドック配置は引き継がれない。子維持ツールの設定先も
  `bd_child_compensated_set/ui.ini`へ変更し、旧`bd_channel_box/ui.ini`のタブ・
  入力空間・補償設定・浮動サイズは移行しない。sceneの移行は不要。
- bdChannelBoxの「回転をセット（姿勢を維持）」を独立したdockable Windowへ変更。
  Mayaへのドッキングと再起動時の配置復元に対応し、初回の浮動表示だけ右クリック位置へ
  配置する。`rotation_set_ui.show()`の戻り値は入力ページからdockable Windowへ変更し、
  入力ページは`rotation_page`から参照する。scene・保存設定の移行は不要。
- bdChannelBoxの「移動・回転をセット（子を維持）」と「回転をセット（姿勢を維持）」
  では、設定対象が一意な場合は短名を表示し、同名ノードやインスタンスの場合は
  選択中のフルパスを表示する。操作対象のフルパスやscene・保存設定は変更しない。
- bdChannelBoxの「回転をセット（子を維持）」で、Jointの設定先候補を
  `jointOrient`→`rotate`→`rotateAxis`、子Jointの補償先候補を
  `jointOrient`→`rotate`の順に変更。Transformの設定先候補と補償先の初期値
  `rotate`は維持する。選択と保存は属性名で扱うため設定の移行は不要。
- bdChannelBoxの「移動・回転をセット（子を維持）」で、移動・回転それぞれの入力空間、
  回転の子の維持範囲と子Jointの補償属性を`bd_channel_box/ui.ini`へ保存し、
  再表示・Maya再起動時に復元する。既存設定はそのまま使え、未保存項目には従来の
  初期値を適用する。sceneの移行は不要。
- bdChannelBoxの「移動をセット（子を維持）」と「回転をセット（子を維持）」を
  1つのdockable Windowの「移動」「回転」タブへ統合。右クリックした属性に対応する
  タブを開き、浮動時のタブ別サイズと選択タブをMaya再起動後も復元する。
  タブ別サイズは浮動枠の寸法で保持し、切替を繰り返しても縮まない。
  回転メニューから初回起動しても、未表示の移動タブの初期サイズを上書きしない。
  ドック中のサイズはMayaの配置に従い、scene・既存設定の移行は不要。
- bdChannelBoxの3つの即時設定Windowでは、XYZ値・Step欄のEnter確定を欄内で受理し、
  Outlinerのノード名編集へ伝播させない。XYZの行間を2論理pxに縮め、縦リサイズ後も維持。
- bdChannelBoxの子を維持する設定Windowでは、入力空間の候補をWorld→Localの順にし、
  初期選択はLocalのまま維持。「回転をセット（姿勢を維持）」では属性ラベルと選択欄を
  横に並べた2行とし、設定対象との間に仕切り線を追加。
- bdChannelBoxの「移動をセット（子を維持）」「回転をセット（子を維持）」
  「回転をセット（姿勢を維持）」を、Mayaの選択に追従するモデルレスWindowへ変更。
  対象は現在選択の末尾にある基準ノード1個とし、選択変更時は未確定の文字入力を破棄して
  実値を読み直す。XYZのEnter／フォーカス移動による確定、ホイール・上下操作を即時反映し、
  各軸にbdChannelBox本体と独立したStep欄を設ける。OK／Cancelでの確定は廃止。
  既存の`bdUtilCommands`を使用し、scene・保存設定の移行は不要。
- bdChannelBoxの「回転をセット（姿勢を維持）」は画面上部の基準ノード1個だけを
  対象にする。複数選択中のほかのノードへは適用しない。既存のscene・保存設定の
  移行は不要。
- bdChannelBoxの回転属性行では、姿勢維持の回転設定と回転集約を丸め項目より上へ移動。
  回転設定Windowはクリック位置を中心に画面内へ配置し、設定先と補償先を縦2行に並べる。
  XYZ欄は初回マウスフォーカス時に全選択する。scene・保存設定の移行は不要。

### Added

- `bakedanuki > tools`の3項目へ、各ツールの`icon`フォルダに同梱した仮アイコンを追加。
  黒背景・白文字の64px PNGを絶対pathで設定し、Mayaのメニュー画像表示設定に従う。
  画像を差し替えて再登録でき、画像不備では警告して文字だけで起動する。
  `register_menu_item(icon_path=...)`に対応したutilとの同時更新が必要。
  sceneと保存設定の移行は不要。
- 起動時に共通基盤の個人用`prefs/bakedanuki/config.toml`を初回作成する。
  既存メニュー配下への配置は`bd_util`が行い、toolsの3項目と内部UI名は維持する。
  sceneの移行は不要。
- bdChannelBoxの移動・回転属性行へ「移動をセット（子を維持）」と
  「回転をセット（子を維持）」を追加。基準ノードのXYZをlocal属性値またはworldの
  位置・最終姿勢で入力し、直接の子を補償する。ダイアログ内の空間切替では編集中の
  目標値を換算し、sceneは変更しない。回転では子の座標も維持するかと子Jointの
  姿勢補償先を選べる。ダイアログの初期サイズは移動・回転で個別に調整でき、
  回転側の選択欄はラベル幅を揃えて縦に配置する。
  `bdUtilCommands`で1回のUndoに対応する。scene・保存設定の
  移行は不要。
- bdChannelBoxの回転属性行へ「回転をセット（姿勢を維持）」を追加。ダイアログで
  設定先・補償先・XYZ目標値を指定し、`bdUtilCommands`で基準ノードの
  現在姿勢を保ったまま変更する。Jointでは各設定先に二つの補償先を用意する。
  1回Undoに対応。scene・保存設定の移行は不要。
- bdChannelBoxの値編集行へ、`translate`、`rotate`、`rotateAxis`、`jointOrient`の
  XYZを子のworld座標・姿勢を保持して丸めるメニューを追加。表示単位で丸め、
  桁数候補は右クリックした行の表示桁数までとする。`bdUtilCommands`で
  選択ノードを一度のUndoにまとめ、`jointOrient`はJointだけを対象にする。
  scene・保存設定の移行は不要。
- bdChannelBoxの回転属性行へ「回転を集約」を追加。選択したTransform／Jointの現在回転を
  `rotate`、`rotateAxis`、Jointでは`jointOrient`へ集約し、local matrixを維持する。
  lock・入力接続の対象外処理、1回Undo、同値時の無Undoに対応する。scene・設定の移行は不要。
- bdChannelBoxの値編集行へfloat系属性用「小数点の四捨五入」を追加。
  選択属性または表示状態別の全属性について、各選択ノードの実値を表示単位で個別に丸める。
  桁数候補の上限はその行の現在の表示桁数とし、Maya設定の変更は表示更新後に反映する。
  1回Undo、同値時の無Undoに対応。scene・保存設定の移行は不要。
- bdChannelBoxのカスタムフィルター設定モードの表示順一覧でCtrl／Shift複数選択に対応。
  選択属性を相対順と間隔を保って一段ずつ上下に移動し、「除外」も選択全件へ適用する。
  JSON形式と保存設定の移行は不要。保存前の操作はsceneとUndo履歴を変更しない。
- bdChannelBoxのカスタムフィルター設定モードで、属性名のCtrl／Shiftクリックと
  ドラッグによる複数選択に対応。選択中の行のラジオは選択属性すべてに、選択外の行は
  その1行だけに適用する。検索・標準フィルターで隠れた選択は外し、候補一覧の余白で
  選択を解除できる。JSON形式と保存設定の移行は不要。
- bdChannelBoxのカスタムフィルター設定モードで、表示順一覧と属性候補の境界をドラッグして
  表示範囲を調整できる。標準Attribute Filterと検索に一致する候補を、スクロール外も含め
  一括で含める／含めないに変更できる。編集は保存までJSONの作業中データに留まり、
  sceneとUndo履歴を変更しない。JSON形式と保存設定の移行は不要。
- bdChannelBoxの管理画面から共有カスタムフィルターJSONを新規作成して自動登録できる。
  新しい「カスタムフィルター設定」モードで、基準ノード型の属性所属とJSON内の表示順を
  編集・保存できる。保存前の変更確認と共有ファイルの外部変更検出に対応する。
  `node_types`が空のJSONも有効になり、既存定義の移行は不要。設定モードはsceneと
  Undo履歴を変更しない。既存JSONの形式と登録設定はそのまま利用できる。

### Changed

- bdChannelBoxは対象objectが50ノード以上の選択で、全モードのノード固有の表示・編集を
  休止し、理由と49ノード以下への減らし方を画面に表示する。component・plugは数えず、
  DAG instanceの重複は同一nodeとして扱う。49ノード以下へ戻すと自動再開する。
  Mayaの選択・scene・Undoと保存設定の移行は不要。対応するutilと同時更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの通常時間キーへの値入力をMayaのAuto Keyへ連動させ、SDKとAnimation Layerの
  値入力を許可。Auto Key OFFでは一時値だけを変更し、ONではMayaのレイヤ選択に従って
  既存アニメーションへキーを設定する。SDKはAuto Keyによらず一時値の変更のみ。
  数値、上下、Slider、bool、enum、整列、各Paste経路へ同じ方針を適用する。
  constraintはLayerなどの上流にある場合も除外し、一般のpairBlend、Mute、Clip、
  unitConversion、expression等は入力不可を維持する。tooltipに入力方針とレイヤ設定先を表示。
  以前の「常に現在キーを更新」に相当する操作にはMayaのAuto KeyをONにする。
  scene・保存設定の変換は不要。対応するutilと同時更新し、
  `bd_tools.reload_package(reload_util=True)`で反映する。
- bdChannelBoxの基準ノード名欄を、閲覧中は周囲の背景になじむ枠なし表示に変更。
  編集可能なフォーカス中と外部改名との競合中は従来の入力外観を使用する。
  読み取り専用時も文字の選択・コピーは可能。scene・保存設定の移行は不要。
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの基準ノード名欄の右に、複数選択時だけ「2 ノード」などの件数を表示する。
  件数は属性編集の対象となるノード数で、名前欄は従来どおり末尾の基準ノードだけを改名する。
  scene・保存設定の移行は不要。`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの上部に、選択末尾の基準ノードだけを改名する名前欄を追加。
  同名衝突はMayaの確定名を表示し、Undo／Redo・外部改名・編集不可状態にも追従する。
  選択切替では旧ノードの未確定入力を破棄し、名前欄のEnterをOutlinerへ伝播させない。
  選択中の名前表示Widgetは`header_label`から`node_name_edit`へ移るため、
  Widgetを直接参照するコードは移行する。scene・保存設定の移行は不要。
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの基準ノードを、対象objectを抽出した現在の選択リストの先頭から末尾へ変更。
  ノード名・属性行・表示値・編集可否・接続色、値を揃える操作、値のコピー元、
  表示条件付きペーストとフリーズメニューの判定を同じ末尾ノードへ統一する。
  component・plugの除外と同一nodeの重複除去、Mayaの選択履歴設定は従来どおり。
  選択リスト自体の順序を維持し、複数ノードのアニメーションカーブは元の選択順で対応させる。
  `ChannelBoxController.representative_node_name`で基準名（未選択時は`None`）を取得できる。
  行の`target_names`は基準優先の順となるため、選択順が必要な利用側はcontrollerの
  `node_names`を使用する。
  Maya本体で配置リセット後に再生成されたメニュー区切りを取得し直し、
  フリーズメニューの準備時に削除済みQActionを参照する問題も修正。
  旧仕様で先頭に選んでいた基準ノードは最後に選択する。scene・保存設定の移行は不要で、
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューで「この値に揃える」を
  「表示ノードの値に揃える > 選択属性／全て／Keyable + ChannelBox／Keyable／
  ChannelBox／Hide」へ変更し、アニメーションレイヤ操作と値のコピー・ペーストの間へ移動。
  広い対象範囲は表示ノードの属性状態で決め、検索・表示フィルター・行選択に依存しない。
  属性ごとの未丸め値と従来の編集可否・Undoを維持し、OSクリップボードには触れない。
  sceneの値は変更され得るが、保存設定の移行は不要。
- bdChannelBoxの値編集行と画面余白の右クリックメニューから「表示を更新」を削除。
  通常の値変更は引き続き自動同期し、属性構成の手動再読込が必要な場合はノードを
  一度選択解除して選び直す。内部の`refresh()`は維持するが、行Widgetの`refresh_requested`と
  両メニューの`refresh_action`は廃止。scene・保存設定の移行は不要。
- bdChannelBoxの「表示・ロック」モードでは行の右クリックメニューを廃止し、
  右クリックによる属性選択も行わない。表示・ロックは行内のボタン、
  アニメーションレイヤ操作は値編集モードの行メニューで行う。
  状態行Widgetのメニュー関連属性はなくなるが、scene・保存設定の移行は不要。
- bdChannelBoxのカーブ貼り付け項目を「選択属性」「コピー元と同じ属性」の順に変更。
  属性値の「ペースト」は行メニューと「編集」メニューの両方で2階層へ浅くし、
  「選択属性」の後に「コピー元と同じ属性：全て／Keyable + ChannelBox／Keyable／
  ChannelBox／Hide」を並べる。貼り付け動作と保存設定に変更はなく、移行は不要。
- bdChannelBoxのアニメーションカーブ貼り付けで、属性の型とenum定義の一致制限を撤廃。
  double・角度・距離・bool・enum間でも、キー設定可能な同名属性または選択属性へ貼り付ける。
  ツール独自の値変換・丸めは加えず、Mayaの`pasteKey`の評価に任せる。
  異種型の同名属性を持つ複数ノードも個別に対象判定する。sceneのカーブは変更され得るが、
  保存設定の移行は不要。`bd_tools.reload_package()`で反映できる。

### Added

- `bakedanuki > tools`へ「移動・回転をセット（子を維持）」と
  「回転をセット（姿勢を維持）」を追加。クリック時に各独立ツールの公開`show()`を呼び、
  既存のドック配置とタブ・設定先を使用する。scene・保存設定の移行は不要。
- `bakedanuki`メニューの起動時表示設定に対応。OFFの次回起動では`bd_tools`の自動登録を
  スキップする。現在のセッションのメニューと明示的な`install_menu()`は維持する。
  共有設定は`bakedanuki-util`に保存され、既存設定がない環境ではONのまま動作する。
  再有効化には共通`installer.py`の再D&DとMaya再起動を利用できる。
- Maya Module内の`userSetup.py`からinteractive起動後に`bakedanuki > tools > bdChannelBox`
  を登録する。ユーザーの`userSetup.py`は変更せず、batchでは登録しない。
  メニュー未表示の場合は`bd_tools.install_menu()`で手動登録できる。
  `bd_tools.uninstall_menu()`はtools所有項目だけを解除する。
  開発reloadでは登録済み項目を新しいcallbackで戻す。
  共有メニュー基盤を備えた`bakedanuki-util`との同時更新が必要。
  scene・保存設定の移行は不要。
- bdChannelBoxのAttribute Filterに、ノード型別の正式属性pathを定義したJSONファイルを
  任意数登録できるカスタムフィルターを追加。登録順の並べ替え、ON/OFF、削除、再読込に対応し、
  有効なファイルを標準5項目の末尾へ表示する。登録パス・順序・ON/OFFはユーザー設定へ保存し、
  JSON本体とsceneには書き込まない。属性はJSONの記載順で表示状態に依存せず選び、
  ノード型は完全一致で照合する。未定義ノード型ではKeyable + ChannelBoxへ切り替える。
  既存のフィルター選択と設定はそのまま利用でき、移行操作は不要。
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの属性行メニューで、アニメーションカーブ操作の直後に
  「アニメーションレイヤ：追加／除去 > 選択属性／全 Keyable」を追加。
  アニメーションレイヤエディタで選択中の実レイヤすべてを対象にし、値編集・状態編集の
  両モードで利用できる。除去するとそのレイヤ上のキーも失われるが、1回のUndoで戻せる。
  sceneのレイヤ所属とキーに影響するが設定移行は不要。`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューに「フリーズ > 移動／回転／スケール／全て」を追加。
  基準ノードがtransform系の場合だけ表示し、選択中のtransform系ノードへ
  Maya標準の`makeIdentity -apply true`を適用する。jointの移動は対象外。
  形状・子階層とsceneの値に影響するが保存設定の移行は不要。
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューに「アニメーションカーブ：カット >
  選択属性／全アニメーション属性」を追加。全時間の曲線をMaya標準のキー用clipboardと
  画面内の貼り付け情報へコピーしてから削除する。型の異なる同名属性も対象にし、
  共有曲線は除外する。sceneの曲線と値に影響するが保存設定の移行は不要。
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューに「アニメーションカーブ：削除 >
  選択属性／全アニメーション属性」を追加。選択属性は同名の全選択ノードと明示した
  Hide属性、全属性側は各ノードのKeyable／ChannelBox表示属性を対象にする。
  Maya標準の`cutKey -clear`で全時間のキーを削除し、キー用clipboardは保持する。
  出力先を共有する曲線は除外し、一操作を1回のUndoで戻せる。sceneの曲線と値に
  影響するが保存設定の移行は不要。`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューへ「アニメーションカーブ：コピー／ペースト」を追加。
  選択属性または各選択ノードのKeyable／ChannelBox表示属性の全時間のキーをコピーし、
  コピー元と同じ正式pathまたは選択属性へ現在時刻から貼り付ける。複数カーブは
  別名属性へ順序だけで割り当てず、複数ノードのコピーは選択順で一対一に対応させる。
  Mayaのキー用clipboardを更新するが、属性値用のOS clipboardは変更しない。
  貼り付けは1回のUndoで戻せる。sceneのキーとカーブに影響し、保存設定の移行は不要。
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューへ「ミュート」「ミュート解除」を追加し、
  それぞれ「選択属性」「全アニメーション属性」から操作できるようにする。
  全属性側は選択ノードのKeyable／ChannelBox表示属性を画面の検索・フィルターと独立して扱い、
  選択属性側はHide属性も明示的に対象にできる。未接続・変更不可の属性は静かに除外する。
  解除時に`force`を使わずミュート状態のキーを保持し、一操作を1回のUndoへまとめる。
  sceneにはMayaのmuteノードが作成され得る。保存設定の移行は不要で、
  `bd_tools.reload_package()`で反映できる。
- bdChannelBoxの値編集行メニューに「キーフレーム／ブレイクダウンフレーム >
  選択属性／全 Keyable」を追加。現在時刻の既存キーも選んだ種別へ切り替える。
  全Keyableは選択ノード自身のKeyable属性、選択属性は選択行と各ノードの対応属性を現在時刻に
  キー設定する。キーを打てない属性は静かに除外し、通常接続にpairBlendを暗黙に挿入しない。
  状態編集モードには表示しない。scene・保存設定の移行は不要。
  toolsのみの変更で、`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの接続色へDriven Key、Expression、Animation Layer、
  Animation Clip（Time Editor）、Muted、Key Altered、Nonkeyableを追加。
  直結元の実接続、muteの有効状態、現在値とカーブ評価値、keyableフラグで判定する。
  ロック色を優先し、実接続はtooltipへ残す。scene・保存設定の移行は不要。
  `MayaPlugInputState`の網羅的な分岐には新状態を追加し、対応する
  `bakedanuki-util`へ更新してください。
- bdChannelBoxの接続色へpairBlendの淡い緑、constraintの淡い青を追加。
  属性自身かcompound親へ直結するノード型で判定し、属性名には依存しない。
  自身または親がロックされた場合は青みのある灰色を優先し、元の接続状態は
  tooltipへ残す。scene・保存設定の移行は不要。新しい`bakedanuki-util`が必要。
- bdChannelBoxの値編集行へ、入力接続を示す6pxの色帯を追加。現在キーは赤、
  時間カーブ上で現在キーがない場合は淡い赤、その他の入力接続は淡い黄、
  未接続はMayaの通常背景色とする。色帯の上下に各1pxの余白を設ける。
  基準ノードの状態を描画し、複数ノードの混在はtooltipへ表示する。
  時刻・キー・接続の変更とUndo／Redoに追従し、値入力可否とは独立する。
  scene・保存設定の移行は不要。対応する`bakedanuki-util`が必要。

- 開いているbdChannelBoxを`bd_tools.reload_package()`の後に自動再表示する。
  `reload_util=True`にも対応し、閉じていたWindowは再表示しない。
  汎用の開閉記録・再表示は`bakedanuki-util`のMaya UI基盤を利用する。

- bdChannelBoxへ単一typed string属性の一行入力を追加。既存の複数ノード・複数行編集、
  混在表示、表示・ロック、検索・表示フィルター、「この値に揃える」、Copy/Paste、
  Undoの規則を適用する。`.otherType`を含む個別属性の特例は設けない。
  Clipboard書込みはschema version 2とし、従来のversion 1は読み込める。
  `ChannelBinding`と行の`editor`の公開union型へstringを追加するため、利用側で
  数値Viewを決め打ちするコードは型を確認してください。scene・保存設定の移行は不要。
  対応する`bakedanuki-util`への更新と`bd_tools.reload_package(reload_util=True)`が必要。

### Changed

- Maya上部の共有メニュー表示名を`bd`から`bakedanuki`へ変更した。
  `bdChannelBox`の起動経路は`bakedanuki > tools > bdChannelBox`となる。
  内部UI識別子と保存設定は維持する。
- bdChannelBoxのキー操作を2階層へ整理し、選択属性を全Keyableより先に表示する。
  コピーの両メニューとStep設定も選択属性を先に揃える。操作対象、scene、保存設定は
  変更せず、`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの属性行の右クリックメニューで、「ロック／解除」を「ロック」、
  「Keyable／ChannelBox／Hide」を「表示」のサブメニューへ整理する。
  操作対象・Undo・scene・保存設定の変更はなく、`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの属性行では、属性名・値・Step・Slider・bool・enum・stringと
  表示／ロック入力欄のどこから右クリックしても、その行の操作メニューを開く。
  一括数値入力中も入力元の行メニューを開き、未確定値はフォーカス移動として確定する。
  Qt標準の右クリック編集メニューは表示しない。キーボードでの文字編集は維持する。
  scene・保存設定の移行は不要。toolsのみの変更で、`bd_tools.reload_package()`で反映できる。
- bdChannelBoxで、対応する既存アニメーション属性の値を編集できるようにする。
  直接接続された単独の時間カーブを対象とし、値が変わる場合に現在時刻のキーを追加・更新する。
  値欄・上下・Slider・bool・enum・「この値に揃える」・Pasteで同じ方針を使い、
  未接続属性は通常の値設定を維持する。Auto KeyのON/OFFには依存しない。
  書込み後は評価済みplugを再取得し、通常値との混在編集も一回のUndoで戻せる。
  Slider中の時刻変更で操作を確定終了し、未確定数値を次の時刻へ持ち越さない。
  lockや未対応の接続、Animation Layer・SDK・pairBlendなどは表示専用を維持する。
  既存scene・保存設定の移行は不要だが、これまで表示専用だった対応キー付き属性が編集可能になる。
  対応する`bakedanuki-util`への更新と`bd_tools.reload_package(reload_util=True)`が必要。
- bdChannelBoxのfloat値欄を90 pxから150 pxへ広げ、
  `1234.123456789123456`の20文字程度を一度に見渡せるようにする。
  Slider付き値欄にも同じ幅を適用し、Step／Sliderの60 pxと欄間6 pxは維持する。
  共通入力列は216 pxとなり、enum・stringもこの幅を使用する。
  属性名を見やすくするため初期Window幅を380 px、最小幅を340 pxに設定する。
  表示小数桁数とMayaの数値精度は変更しない。
  toolsのみの変更で、scene・保存設定の移行は不要。`bd_tools.reload_package()`で反映できる。
- bdChannelBoxの表示・ロック行で`hide`と`lock`の間の伸縮余白をなくし、
  操作欄の幅をボタンの必要幅に合わせる。空いた幅を属性名欄へ戻し、
  パネルを狭くした際も名前が見やすいようにする。scene・保存設定の移行は不要。
- bdChannelBoxのstring入力は、編集中に基準または後続ノードの値が外部変更された場合、
  未確定入力を破棄して基準ノードの最新値へ同期する。入力可能なままの状態通知では入力を
  維持し、同期だけでsceneやUndo履歴は変更しない。設定とsceneの移行は不要。
  対応する`bakedanuki-util`への更新と`bd_tools.reload_package(reload_util=True)`が必要。
- bdChannelBoxのfloat値欄、Step欄、Slider付き値欄は、マウスで初回フォーカスした
  左クリックだけ入力文字全体を選択する。そのまま入力すれば既存値を置換でき、
  フォーカス中の再クリック、横ドラッグの文字選択、上下ボタンは従来動作を維持する。
  utilの汎用opt-in APIを有効化するtools・utilの変更で、scene・保存設定の移行は不要。
- bdChannelBoxの属性選択色を属性名だけへ適用し、float値欄は未選択時と同じ
  Qt paletteを維持する。値欄のフォーカス・文字選択、縦ドラッグによる属性選択、
  複数属性入力は従来どおり利用できる。属性名の右側へ4pxの内側余白を設け、
  属性名と入力Viewの外側spacingを0pxにして、Maya標準と同様に選択色が文字の右側から
  入力欄まで続くようにする。bool・enum・Step・Sliderを含む入力部品の配色を
  属性選択から独立させるtoolsのみの変更で、scene・保存設定の移行は不要。
- bdChannelBoxの属性ごとのStep設定を`bd_channel_box/preferences/main`へ保存し、
  Window再表示・tools/util reload・Maya再起動後へ復元する。識別子は正式な相対属性pathと
  `number`／`distance`／`angle`の組で、現在の表示単位における数値だけを保持する。
  初期値と同じStepは保存せず、radiusは0.1、angleは15、その他は1へ戻る。
  値編集行と画面余白の右クリックメニューへ`Step設定`を追加し、
  `初期値に戻す: 選択属性`、`初期値に戻す: 全ての属性`の順で表示する。
  全属性は画面外の保存値も削除し、選択属性は選択中でStep欄を持つ行だけを戻す。
  成功通知と確認dialogは表示せず、scene・Undo履歴・`reset_layout()`へ影響しない。
  対応する`bakedanuki-util`への更新と`bd_tools.reload_package(reload_util=True)`が必要。
- bdChannelBoxへ属性検索を追加する。Nice Name・属性名・正式pathを大文字小文字を
  区別せず、空白区切りのAND条件で検索し、既存のAttribute Filterと組み合わせる。
  Maya属性・Bindingを再生成せずTable行だけを絞り込み、隠れた行は属性選択から外す。
  設定メニューの「検索欄の表示」で`非表示`／`「全て」の場合のみ表示`／`常に表示`を
  排他的に選択し、初期値は「全て」の場合のみ表示とする。検索欄が見えない間は
  検索条件を適用せず、表示方針だけをuser preferencesへ保存する。
  検索文字列、scene、Undo履歴、Copy/Pasteの全属性・同path対象は変更しない。
  既存設定に表示方針がなければ初期値を使うため、設定移行は不要。
  READMEで未フォーカス時のホイール編集が初期ONと読める説明も、実装どおり初期OFFへ修正する。
- bdChannelBoxの「表示・ロック」で、選択中の行の`key / ch / hide / lock`を
  直接操作した場合に、操作後の状態を選択属性すべてへ適用する。
  選択外の行は従来どおりその行だけを変更し、キーボード操作も同じ対象とする。
  ドラッグのなぞり操作は選択集合へ展開せず、通過行だけを従来の一回Undoで
  変更する。既存の状態Bindingと一括操作APIを使うtoolsのみの変更で、
  scene・保存設定の移行は不要。
- bdChannelBoxの「編集」メニューと値編集モードの属性名メニューへ、
  `コピー > 選択属性／全属性`と`ペースト > コピー元と同じ属性／選択属性`を追加。
  Copyは基準nodeの全対応属性または選択属性の未丸め値と型・単位・enum定義を
  OSクリップボードへ保存する。「コピー元と同じ属性」は`全て`に加え、貼り付け時の
  基準nodeを使う`keyable + channelbox`／`keyable`／`channelbox`／`hide`で
  コピー済みの正式pathを絞り込み、同じpathを全選択nodeへ適用する。
  「選択属性」は複数のコピー値なら選択属性と同じ正式pathだけを1個または複数nodeへ適用する。
  コピー値が一つなら、「選択属性」はその値を選択した互換属性すべてへ展開する。
  Paste時にコピー元pathを改めて右クリックする必要はない。表示行順・クリック順による
  対応付けは行わず、欠落・型違い・enum定義違い・編集不可属性を内部結果の対象外とし、
  適用対象は全件事前検証・一回Undo・失敗時復旧で変更する。
  一値の選択属性Pasteは、数値・距離・角度・boolを同じ型区分、enumを同じ定義へだけ展開する。
  Pasteの成功・部分適用・対象0件では画面へ操作通知を出さず、以前の通知を消去する。
  clipboardの不正形式など、処理を開始できない場合だけ簡潔なエラーを表示する。
  表示条件で0項目になった場合はsceneとUndo履歴を変更しない。
  OSクリップボードを使うため別Maya process間でも搬送できる。
  対応する`bakedanuki-util`への更新が必要。scene・保存設定の移行は不要。
- bdChannelBox上部へ「設定」メニューを追加し、「未フォーカス時のホイール編集」で
  数値の値欄・Step欄・enum欄のマウスオーバー操作をまとめてON／OFFできるようにする。
  初期値はOFFとし、OFFではフォーカス中だけ値を変更して、未フォーカス時のホイールを
  一覧のスクロールへ渡す。通常行・Slider付き行の値欄とenum欄へ適用し、行の再構築後も維持する。
  OFFでも値欄がホイール入力時に自動でフォーカスを取得して値を変更する不具合を修正する。
  クリック・Tabでフォーカスを得た欄の操作と、ON時の従来動作は維持する。
  選択は配置と別のuser preferencesへ保存し、Maya再起動後も復元する。
  `reset_layout()`、scene、Undo履歴には影響しない。Slider本体とboolは対象外。
  対応する`bakedanuki-util`への更新と`bd_tools.reload_package(reload_util=True)`が必要。
- bdChannelBoxで選択中の複数属性へ、既存の値欄の上下操作、Slider、bool、enum入力を一括適用する。
  上下操作は操作元のStepから求めた同じ表示増減量を各数値の現在値へ加え、値の差を維持する。
  Sliderは選択数値を同じ表示値へ揃え、1ドラッグを1回のUndoへまとめる。
  boolは同じ状態へ揃え、enumは操作元と項目定義が一致する選択属性だけへ適用する。
  Step欄の入力は、選択中でStep欄を持つ属性へ同じ表示stepを反映し、各行の増減方式を維持する。
  Step欄はクリック前のマウスオーバー中もホイール操作を受け付ける。
  異なる型や互換性のない行、Step欄のない行は対象外として理由を表示する。
  Stepだけの変更は属性値とUndo履歴へ影響しない。
  対応する`bakedanuki-util`への更新が必要。既存scene・保存設定の移行は不要。
- bdChannelBoxの一覧・属性名・入力部品の周囲をMaya UIの通常背景色へ変更。
  数値・Stepなどの入力欄の暗い背景と、選択中の属性名の青い強調表示は維持し、
  入力箇所とOFFのboolチェックボックスを見分けやすくした。
  toolsのみの変更で、既存API・scene・保存設定の移行は不要。
- bdChannelBoxの属性一覧を`QTableView`とdelegateへ移行し、既存の行Viewを常時表示する。
  Ctrl／Shift・属性名ドラッグ・値欄の縦ドラッグによる複数属性選択を追加。
  選択属性への数値文字入力・貼付けを、各行の表示単位で換算して一括適用する。
  Enter／フォーカス移動で確定、Escapeで取消。全対象を事前検証し、書込み失敗時は復旧し、
  成功時は全属性・全ノードを1回のUndoへまとめる。属性選択だけでは書き込まない。
  「この値に揃える」を選択した各属性の基準ノード値への一括操作へ拡張し、
  両モードへロック／解除・Keyable／ChannelBox／Hideの選択メニューを追加する。
  この初回変更時点では上下・Step・Slider・bool・enumの通常操作を1行へ適用した。
  対象ノードの変更で属性選択を解除し、同じノードの表示更新・Undoでは残存する属性の選択を維持する。
  `widget.scroll_area`の型は`QScrollArea`から`ChannelTableView`へ変更。
  内容の取得は`widget.scroll_area.widget()`から`widget.table_view.viewport()`へ移行する。
  Maya側のviewport交換後も再構築できるよう、行の親は使用時に取得する。
  `row_widgets`、各行の`editor`、公開`show()`とWindowの復元入口は維持する。
  `ChannelRow` / `ChannelStateRow`の直接構築時は対応ノード名の`target_names`引数を追加する。
  同時変更の`bakedanuki-util`への更新が必要。scene・保存設定の移行は不要。
- bdChannelBoxの選択切替を軽くするutilの属性検索・step入力欄初期化の改善に対応。
  属性検索は一意な名前を直接取得し、step欄は生成途中の不要な極小値表示を省く。
  値・状態の編集、Undo、精度、表示順、選択監視は維持する。
  `bakedanuki-util`の更新が必要。既存API・scene・保存設定の移行は不要。
- ツール名をbdChannelBox、公開packageを`bd_tools.bd_channel_box`へ統一。
  Windowタイトル、workspaceControl ID、復元入口、設定path、テスト、ドキュメントも
  新名称に揃える。pre-1.0.0の未公開ツールのため互換用の入口は設けない。
- bdChannelBoxの先頭10属性をvisibility、translate X/Y/Z、rotate X/Y/Z、
  scale X/Y/Zへ変更し、残りの相対順を維持。
  優先順を`bd_tools.bd_channel_box.config.ATTRIBUTE_PRIORITY_PATHS`へ分離し、
  `config.py`のtupleを編集してtoolsを再読込みすると変更できるようにした。
  両モード・全フィルターへ共通適用し、既存呼出し・scene・保存設定の移行は不要。
- bdChannelBoxの`lock`へ左ドラッグでのなぞり操作を追加。
  開始時がOFF・混在ならロック、ONなら解除へ通過行を揃え、往復でも再反転しない。
  ラジオボタンと操作対象を分離し、一操作を一回のUndo／Redoにまとめる。
  対応する`bakedanuki-util`への更新が必要。既存の呼出し・scene・保存設定の移行は不要。
- bdChannelBoxの`key / ch / hide`へ左ドラッグでのなぞり選択を追加。
  通過した表示中の有効なボタンを選択し、一操作を一回のUndo／Redoにまとめる。
  なぞり中のフィルター再構築は終了まで保留し、選択・scene・属性構成の変更では終了する。
  ラジオボタン操作中の`lock`変更と自動スクロールは対象外。対応する`bakedanuki-util`への更新が必要。
  既存の呼出し・scene・保存設定の移行は不要。
- bdChannelBoxの表示状態入力を`key / ch / hide`のラジオボタンへ変更し、
  ロックの表記を`lock`へ変更。設定モードの操作欄を200 pxに広げる。
  混在時は3つとも未選択にし、既存の印とtooltipで示す。一括操作・Undo／Redoは維持する。
  Viewを参照するコードは`display_combo`から`display_buttons`へ移行し、
  状態名（`"keyable"`、`"channel_box"`、`"hidden"`）をキーにしたボタンの
  `isChecked()`／`click()`を使う。
  値編集は156 pxを維持し、scene・保存設定の移行やutilの追加変更は不要。
- bdChannelBox上部のComboBoxへ`Mode:`と`Attribute Filter:`のラベルを追加。
  ラベルは右揃えの共通列へ配置し、選択欄の左端と幅を揃える。
  操作・scene・保存設定の変更や移行は不要。
- bdChannelBoxの属性表示を、visibilityからtransform・jointの指定32属性、
  drawOverride配下、その他の順へ変更。存在し、フィルターに一致する属性だけを
  両モード共通の順で表示し、drawOverride内はoverrideEnabledを先頭にする。
  残りのdrawOverride内とその他の属性は元の相対順を維持する。
  tools内の表示方針だけを変更し、sceneの属性順・値・状態は変更しない。
  scene・保存設定の移行やutilの追加変更は不要。
- bdChannelBoxの値同期を高速化したutilに対応。bool・float・enumの一括Bindingは
  変更に関係する属性だけを再同期し、複数選択時も通知nodeの対象だけを照合する。
  「全て」表示時の無関係な行の再読取りを抑える。UIの操作方法・公開APIは変更しない。
  利用には同時変更の`bakedanuki-util`を更新すること。scene・保存設定の移行は不要。
- bdChannelBoxの縦スクロールバーを必要時だけ表示する。モードやフィルターにより
  名前列の幅・入力列の位置が変わることを許容し、入力グループの156 pxは維持する。
  scene・保存設定の移行は不要。
- bdChannelBoxのbool入力をutilの`BoolCheckBox`へ変更し、属性名のすぐ右へ左詰めにする。
  行の`editor`を直接操作するコードは`BoolComboBox`から`BoolCheckBox`へ型判定を移行し、
  `currentText()` / `setCurrentIndex()`を`isChecked()` / `setChecked()`へ置き換える。
  初期Window幅を420から320 px、最小幅を360から280 pxへ縮小し、
  `ui.py`の`_INITIAL_WIDTH`・`_MINIMUM_WIDTH`と`widget.py`の
  `_NAME_FIELD_MINIMUM_WIDTH`で属性名側の余白を調整できるようにする。
  sceneの移行は不要。保存配置を縮める場合はパネル幅の変更か`reset_layout()`を使用する。
- bdChannelBoxのfloat値欄を110 pxから90 pxへ縮小し、step欄・Sliderを共通の
  60 pxに固定する。Slider行はutilの`layout_order="value_slider"`を使って
  `[Value][Slider]`へ変更し、通常float行の`[Value][Step]`と値欄の位置を揃える。
  数値入力グループを156 pxで右寄せし、画面を広げても数値入力後方に余白を作らない。
  値、scene、設定ファイルの移行は不要。
- bdChannelBoxの値欄・step欄の単位文字（cm / degなど）を非表示にする。
  Slider付きの値欄にも適用する。表示単位への数値換算とstepの扱いは維持し、
  scene・設定ファイルの移行は不要。
- bdChannelBoxをutilの `MayaDockableWindowController` に移行し、Maya右側へのドッキング、
  タブ化、floating、workspaceControlによる配置復元へ対応。
  `show()` の戻り値は同名の `ChannelBoxWindow` だが、基底は `QDialog` から
  `MayaDockableWindow` へ変更する。`exec()` / `reject()` は使用せず、表示は `show()`、
  終了はタイトルバーまたは新しい `bd_channel_box.close()` / `dispose()` へ移行する。
  Escapeではパネル全体を閉じない。closeで入力・callbackを破棄し、再表示で作り直す。
  固定IDは `bdChannelBoxWindowWorkspaceControl`、復元入口は
  `bd_tools.bd_channel_box.ui.restore`。`reset_layout()` はutilの統合reset APIを利用する。
  初回は右ドックから開始し、保存したworkspaceControl配置を再利用する。
  sceneの移行は不要。保存配置は明示的な `reset_layout()` で削除できる。
- bdChannelBoxの常設ボタン・件数欄・「基準:」表記を削除し、属性名を右揃えに変更。
  混在は属性名の左の小さな印、対象数と除外理由はtooltipへ集約する。
  属性名の右クリックメニューへ「この値に揃える」「表示を更新」を移し、余白からも更新可能。
  初回Windowサイズを420×360へ縮小する。保存済みの配置とsceneの移行は不要。
  UI部品を直接参照するコードでは `align_button` を `align_action`、`refresh_button` を
  `refresh_action` へ置き換え、操作は `trigger()` で実行する。
  `status_label.toolTip()` は `name_label.toolTip()` へ移行する。
  `widget.refresh()` とBindingによる一括編集APIは引き続き利用できる。

### Added

- bdChannelBoxへ両モード共通の表示フィルターComboBoxを追加。
  全て／keyable + channelbox／keyable／channelbox／hideの5種類を、基準ノードで判定する。
  channelbox単独は非keyableの表示属性を指す。値編集はkeyable + channelbox、
  表示・ロックは全てを初期値とし、モードごとの最終選択を独立して保持する。
  値編集の選択は次回起動時にも復元する。
  Hide属性の値入力にも対応し、従来のロック・入力接続による編集制限を維持する。
  絞り込み中の状態変更は全対象への操作完了後に表示へ反映し、Undo／Redoにも追従する。
  `controller.attribute_filter`、`set_attribute_filter()`、`ChannelAttributeFilter`、
  `widget.filter_combo`を追加。scene・保存設定の移行やutilの追加変更は不要。
- bdChannelBoxに「値編集／表示・ロック」の切替を追加。表示・ロックでは非表示の
  対応scalarも列挙し、Keyable／ChannelBox／HideとLock／Unlockを独立して一括操作する。
  混在表示、外部変更、Maya標準Undo／Redoへ対応し、全てフィルターではHideへ変更した行も維持する。
  属性定義によりkeyableとchannelBoxが両方Trueの属性は、Maya標準Undoで復元できないため
  表示変更だけを不可とし、理由をtooltipへ表示する。基準属性なら行の表示変更を停止し、
  後続の対象だけなら除外する。ロック／解除は通常どおり操作でき、自動修正や移行は行わない。
  両モードで右列156 pxを共用し、長い属性名は省略表示とtooltipへ変更する。
  名前欄の幅調整定数は`_NAME_FIELD_MINIMUM_WIDTH`から`_NAME_FIELD_PREFERRED_WIDTH`へ変更する。
  モード切替はscene・Undoを変更せず、Window内のstep設定を維持する。
  utilの`MayaChannelStateBinding`が必要なため、toolsとutilを組み合わせて更新する。
  `controller.rows`へ`ChannelStateRow`、`widget.row_widgets`へ`AttributeStateRowWidget`が
  加わるため、値編集用の`binding`／`editor`を参照する利用コードは`isinstance()`で
  行の型を絞ること。既存scene・保存設定の移行は不要。
- bdChannelBoxのenum入力を追加。utilの`EnumComboBox` / `MayaEnumPlugsBinding`を使用し、
  同じ正式属性path・整数値と項目名の対応を持つ対象へ、明示操作時だけ一括適用する。
  飛び番・未定義値・混在・定義不一致の除外、Undo／Redo、選択肢の終了に対応する。
  対応するutilのenum属性列挙と`read_enum_definition()`が必要なため、両packageを更新する。
  行の`editor`と`ChannelBinding`のunionにenum型が加わる。数値Viewとしてアクセスする
  利用コードは`isinstance()`で型を絞ること。既存scene・保存設定の移行は不要。

- bdChannelBoxのSlider以外のfloat系入力に、utilの `FloatValueStepSpinBox` を採用。
  距離・通常数値はmultiplicative/1、角度はadditive/15、radiusはmultiplicative/0.1とする。
  stepの変更は値やUndo履歴へ影響せず、選択変更やUndo後もWindow内で属性ごとに保持する。
  step欄は名称の接頭辞を省略し、4桁程度を表示できるコンパクトな幅とする。
  行の公開 `editor` 型が `FloatSpinBox` から複合Viewへ変わるため、利用コードでは
  値欄へのアクセスを `editor.spin_box`、刻み幅の変更を `editor.setSingleStep()` へ移行する。
  対応するutilの更新が必要。既存scene・設定ファイルの移行は不要。
- 最初のツール `bd_tools.bd_channel_box` を追加。`show()` で通常Windowを開き、
  選択リストの先頭を基準に bool・float・距離・角度の属性を入力できる。
  `keyable OR channelBox` のscalar属性を表示し、両側hard limit付きfloatにはSliderを使う。
  ユーザーの編集時だけ、同名・同種の編集可能な属性へ一括適用する。
  混在値の表示、明示的な「揃える」、Undo / Redo、選択追従、close / reload時の解放に対応。
  キー付き・入力接続済み・ロックされた属性は表示専用とする。
  利用には同時追加された `bakedanuki-util` の複数属性Binding・inspection APIが必要。
  新規ツールのため既存sceneの移行は不要。配置設定は `bd_channel_box/windows/main` に保存する。
- Maya Module 形式の `bd_tools` パッケージ骨格。
- Black、Pyright、pytest、VS Code の開発環境。
- Maya 2025 / 2026 / 2027 用のテストと開発 launcher。
- module reload 前の終了処理を登録できる reload lifecycle。
- `bakedanuki-util`、`bakedanuki-rig` との依存方向と責務境界。
