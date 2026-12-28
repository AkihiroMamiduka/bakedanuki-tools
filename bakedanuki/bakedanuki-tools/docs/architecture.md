# Architecture

## Dependency Direction

現在の依存方向は次の一方向です。

```text
bd_tools -> bd_util -> Maya API / Qt
bd_rig   -> bd_util
```

将来、rig UI から tools の機能を呼び出す場合は次の形を許容します。

```text
bd_rig -> bd_tools -> bd_util -> Maya API / Qt
```

`bd_util` から上位 package を import してはいけません。`bd_tools` から `bd_rig` も
import しません。この制約により、tools は rig の導入有無にかかわらず独立して動作します。

## Responsibility Boundaries

### `bd_util`

- 再利用可能な Maya / OpenMaya 操作
- 値型、node 操作、undo を扱う共通基盤
- Qt binding facade
- Window、workspaceControl、callback、UI 状態保存の共通 lifecycle
- 操作元の入力方法によるダイアログ起点の取得と、画面内への共通配置
- Maya上部または設定された既存メニュー配下の`bakedanuki`メニュー、categoryと
  ownerごとの項目登録・解除、起動設定TOMLの読込み

### `bd_tools`

- ユーザーに提供する個別ツール
- UI とユーザー操作
- ツール固有のユースケースと設定
- `bd_util` の汎用 API を組み合わせた Maya scene 操作
- `tools` categoryと4ツールの項目、起動時登録hookと設定TOMLの初回作成

### `bd_rig`

- リグ固有の domain model、保存形式、builder
- リグシステム全体の UI
- 必要になった場合の `bd_tools` 公開 UI の呼び出し

ある処理が複数の Maya ツールで再利用でき、ツール固有の意味を持たない場合は
`bd_util` に置きます。単に現時点で2か所から呼ばれるという理由だけで移動せず、責務と
依存方向を先に確認します。

`bd_util.Nodes` の操作入口を保持する変数名は `bd_nodes` を基本にします。
ノード名の集合は `node_names` など、役割が分かる名前で区別します。

```python
import bd_util as bdu

bd_nodes = bdu.Nodes()
operator = bd_nodes.existing("ctrl")
```

## 公開ヘルプとの連携

util・tools・webの共通契約は[ヘルプ連携仕様](help_integration.md)に定義します。
utilのサイトJSON・公開定数・URL組み立て・汎用ブラウザーAPIは実装済みです。
toolsのページ対応表・ヘルプAPI、bdChannelBoxの原稿・画像とヘルプメニューも実装済みです。
対応するReleaseの公開とwebの集約・個別ヘルプ公開は未実施です。

- utilがサイト基点URLのJSONを所有し、初回読込で公開定数へ保持する。
- 個別パッケージがページ対応表・原稿・画像とヘルプ操作を所有する。
- 固定URLを`tools/tool/bd-channel-box/`のように定め、分類は別の情報として持つ。
- webは明示的に採用した公開ReleaseのJSONと原稿を取得してサイトを生成する。
- tools・rigからwebへの実行時依存は追加せず、webもPythonパッケージをimportしない。

JSONの正本と実行時のキャッシュ、配布対象、型、reload、採用版の固定方法は
同仕様に従います。既存の開発向け`docs/`全体を公開用原稿として取り込みません。
公開用原稿のrootは`docs/help/`とし、個別ツールは`tool/<slug>/`へまとめます。
パッケージ紹介・導入・FAQなどはroot直下へ追加でき、公開URLはページ対応表で決めます。

`bd_tools.help.__init__`は`HelpPage`・`PAGES`・`get_url()`・`open_page()`の
公開だけを担当します。`_registry.py`が同梱`pages.json`を初回読込時に検証し、
frozen dataclassと読み取り専用Mappingへ保持します。`_api.py`がページIDを解決し、
URL生成時にutilのsite、明示起動時にutilのwebを読み込みます。
対応表の読込だけではutil・Maya・Qtを読み込まず、原稿の実在も要求しません。
bdChannelBoxの`widget.py`は「ヘルプ > オンラインヘルプ」を所有し、
起動失敗や例外をMayaのスクリプトエディタ履歴へ警告として残します。scene・Undoへは参加しません。

## Tool Package Shape

個別ツールは、最初の機能を実装する段階で `bd_tools` 直下に package を追加します。
外部から開く必要がある UI は、小さく型付けされた `show()` を安定した入口として公開します。

```text
bd_tools/
  <tool_name>/
    __init__.py
    ui.py
    ...
```

最初の実装は `bd_tools.bd_channel_box` です。`ui.py` がWindow、`widget.py` が入力行、
`table.py`が一覧内の属性選択と数値直接入力、`controller.py` が選択ノード・対応属性と
操作対象を組み立てます。`custom_filters.py`は共有JSONの形式と読込みを、
`custom_filter_registry.py`は共有グループ・プリセットの参照graph、構成の下書きと個人設定を扱います。
`custom_filter_presets.py`はグループ・プリセットJSONの検証と相対参照を扱います。
`custom_filter_export.py`は保存済みJSONの依存関係を収集し、出力内で完結する相対参照と
衝突しない名前を割り当て、完成した共有用ディレクトリを公開します。QtやMayaには依存しません。
出力前の保存確認と選択対象の追跡は設定・管理画面、フォルダー選択の配置はutilが担当します。
`custom_filter_editor.py`は共有JSONの作業中データと競合検出・原子的保存を、
`custom_filter_setup.py`はノード型ごとの属性選択・順序・保存UIを扱います。
表示順一覧の複数選択はsetup UIが保持し、選択全件の移動・除外は作業中データへ
一度で適用します。移動後も正式pathで同じ属性の選択を復元します。
汎用の属性列挙と一括編集はutilへ配置します。
「値編集」（`values`）は選択数によらず全選択ノードを操作対象として保持し、
属性列挙・行生成・常設Binding・値監視を基準ノード一個へ限定します。
明示的な操作時だけ必要な属性を全対象から解決し、常時監視を持たない一時Bindingで
既存の一括編集・検証・Undo経路を使用します。対象の解決と操作範囲はtools、
監視を持たないBinding・型・接続・範囲検証・一括書込みと失敗復旧はutilの責務です。
値編集は混在や全対象の編集可能件数を常時計算しません。
「表示・ロック」（`states`）も全選択を保持し、属性列挙・常設Binding・構成監視は基準だけです。
明示入力時に正式pathと型区分だけを全対象から照合し、状態専用の一時Bindingで操作します。
基準の操作可否と対象ごとの除外、通常の複数行入力の一括復旧を維持します。
なぞりは通過行だけを即時変更し、共有Undoを渡して全体を一回Undoにまとめます。
表示とlockの混在・全対象の変更可能件数は常時計算せず、対象を除外した操作で候補と理由を通知します。
controllerは再構築などの失敗を`error_occurred`、報告対象の除外理由を`operation_reported`で通知します。
一括操作用の一時Bindingの失敗は例外としてWidgetまで伝えます。Widgetは受け取った通知や例外を
`MGlobal.displayWarning()`に渡し、`[bdChannelBox]`の警告としてMayaのスクリプトエディタ履歴へ
残します。明示的なヘルプ起動の失敗も同じ経路を使います。
utilのSweepは明示入力先・同状態入力・開始列を指定でき、同じ行への反復入力を避けます。
カスタムフィルターのなぞりは未保存データだけを変え、候補radioを即時同期し、
表示順と状態表示の更新は終了時にまとめます。属性名ドラッグによる選択は維持します。
手動登録順の左ドラッグ選択と中ボタンドラッグ移動は、utilの
`MiddleDragReorderListWidget`を利用します。汎用Widgetは行間の挿入先と移動行を通知し、
表示項目を直接並べ替えません。toolsが正式pathを型別の下書きへまとめて挿入し、
一覧の選択と移動先の表示を復元します。非連続選択のドラッグは元順の塊にし、
上下ボタンは従来どおり間隔を維持した一段移動を担当します。
Step・Slider・メニューの操作と、基準だけを扱うCopy・改名・独立ツールの対象規則は維持します。
Mode先頭・初期選択は値編集で、値編集には選択数上限を設けません。
カスタムフィルター設定も選択数上限を設けず、選択抽出後は基準一個だけを保持します。
属性・識別情報の取得と構成監視も基準に限定し、その型の共有JSON定義を編集します。
別の型の定義と未保存データは保持し、Mayaの選択は変更しません。
値編集・表示とロックへ戻ると現在の全選択を取得し直します。どのモードも選択数上限はありません。
旧`bulk_values`の呼出しは`values`へ移行します。Mode自体はWindow内で保持し、
値編集のフィルター選択だけを個人設定へ保存します。
共通ヘッダーはMode・プリセット・Attribute Filterの順に配置し、その下を横線で区切ります。
3行のラベルと選択欄の左端を揃え、設定時の長いプリセットラベルの幅をあらかじめ確保します。
検索欄は線の下へ分離し、表示切替やモード固有UIが共通3行の列幅を変えない構造にします。
bdChannelBoxは `MayaDockableWindowController` を使い、固定workspaceControl IDと
`bd_tools.bd_channel_box.ui.restore` を維持します。初回は右ドック、close時は完全破棄とし、
workspace配置の復元・resetはutil、入力と選択監視の終了はtoolsが所有します。
ドック用の`ChannelBoxWidget`は`monitor_scene_when_visible=True`で作成し、
Qtの`showEvent`／`hideEvent`で監視を切り替えます。Mayaの`workspaceControl`の`visible`照会は
背面タブでも真を返す場合があるため、復元時も子Widgetが実際に表示された時点で監視を開始します。
前面タブはビューポートにフォーカスを移しても選択に追従します。
休止状態を先に反映し、保留タイマーを止めてシーン・ノードのコールバックを解除します。
編集中の操作を終了し、属性行と名前欄のBindingを解放します。復帰時は現在の選択・時刻・
属性構成を一度読み直し、再利用できる行Widgetを新しいBindingへ接続します。

`ChannelBoxController.set_scene_monitoring()`はWidgetの表示状態を受け取り、
`is_scene_monitoring`は実際にシーン監視が稼働しているかを返します。
再生通知には、シーン監視と別のRegistryで`MConditionMessage.addConditionCallback("playingBack", ...)`を使います。
前面へ出たときと停止後の復帰を実行するときに、`getConditionState("playingBack")`で状態を確認します。

| 表示と再生の状態 | 再生状態の監視 | シーン・ノード・属性の監視 |
| --- | --- | --- |
| 前面かつ停止中、同期済み | 有効 | 有効 |
| 前面で再生中、または停止後の復帰待ち | 有効 | 休止 |
| 背面・非表示 | 解除 | 解除 |

再生開始時は、休止状態を設定してシーン監視を解除してから、名前欄や属性行の未確定入力を取り消し、
Bindingを解放します。フォーカス移動による旧入力の確定を防ぐため、一覧や編集メニューの無効化はその後に行います。
残すのは直前の名前・属性値の表示です。`is_playback_suspended`は表示の再同期待ちも含むため、
背面でMayaが再生を停止した後も、前面に戻って同期するまで真を返すことがあります。

停止通知を受けたらQtの単発タイマーで同期を予約します。再生再開・背面化・終了は保留中の同期を
取り消します。同期中に監視が切り替わった場合は、旧監視用に作りかけたBindingと表示更新を破棄します。
現在の選択と停止フレームを同期してから、操作を再び有効にします。

`bd_child_compensated_set`は移動・回転の共通2タブWindow、
`bd_rotation_preserving_pose`は姿勢維持の回転Windowを所有します。どちらも独立した
`MayaDockableWindowController`と公開`show()`を持ち、bdChannelBoxは右クリックから
起動する際にだけ各公開入口を呼びます。新ツールからbdChannelBoxをimportしません。
共通の選択監視・XYZ入力部品と画面内配置計算は`bd_tools._shared`に置き、
Maya操作・Undoは`bd_util`のコマンドを使います。Mayaが両Windowのドック配置を保持し、
子維持ツールの選択タブ・入力条件・浮動タブ別サイズは同ツールの`ui.ini`へ保存します。
選択変更・Undo／Redo・scene切替の監視は各画面の寿命に結び付け、現在選択の末尾にある
基準ノード1個の実値へ同期します。表示更新とStep設定はscene・Undo履歴を変更しません。
値とstepの複合View、属性path・数値種別ごとのprofileと保存基盤はutilへ配置します。
属性別の初期step、profileの識別子、操作対象の選別はbdChannelBoxが所有します。
step設定はuser preferencesへ保存し、sceneの値・Undo履歴へ含めません。
bdChannelBoxの`AttributeRowWidget`は`bd_util.maya.ui.MayaAttributeRow`を継承します。
共通部品が入力欄の配置、接続・ロックの色帯、ホイール設定の反映、Bindingの付け替えを担当します。
属性名欄には値編集と表示・ロックの両モードで`bd_util.ui.AttributeNameLabel`を使います。
属性選択、一括編集の対象、右クリックメニュー、個人設定はbdChannelBoxが管理します。
両モードの属性行ではStep欄を含めて説明tooltipを表示しません。
入力可否の判定と操作時の通知、メニュー・管理画面の補助tooltipは維持します。
値編集モードでは値欄のQt標準編集メニューを表示せず、
属性行のどこを右クリックしても同じツール用メニューを開きます。
一覧は`QTableView`へ1属性1セルを置き、delegateが既存の属性行Widgetをpersistent editorとして
常時表示します。modelは行と選択を管理し、値は既存Bindingから同期します。
表は行Widgetの`sizeHint()`から行高を確定してからpersistent editorを開きます。
表示密度の変更は`maya_standard_control_height()`と`apply_standard_control_style()`を使い、
数値・Step・Sliderや表示・ロックの操作部品を行内で同じ高さに揃えます。共通ヘッダーの
3行も同じAPIを使い、列幅や行間、プリセット操作ボタンの配置はtoolsが決めます。
Maya本体がviewportを交換する場合に備え、行の親は構築時に`viewport()`から取得し、
以前のviewportを永続的な参照として保持しません。
既存の数値・Step・Slider・bool・enum・string・状態Viewを維持し、値をmodelへ複製しません。
数値の直接入力・貼付けは元の値欄と同じ位置・寸法の一時的な文字欄で受け付け、
入力開始時の属性集合へ確定します。一時的な文字欄にも共通の入力スタイルを適用します。
共通部品は数値・Slider・bool・enum・stringの入力を`MayaAttributeEdit`でtoolsに通知します。
bdChannelBoxは数値の`display_value`を使い、選択した互換属性ごとに単位を換算します。
ノードの識別子と属性path・型区分を用いて、同じノードの再表示では残存行の選択を維持し、
対象ノードが変わる場合は選択を解除します。属性選択自体はsceneや設定ファイルへ保存しません。
選択色は属性名の`QLabel`だけへ適用し、値・Step・Slider・bool・enum・stringのpaletteは変更しません。
属性名は右側に4pxの内側余白を持ち、選択色の内側で文字が境界へ接しないようにします。
属性名と入力Viewの外側spacingは0pxとし、入力View内部の部品間隔だけを6pxに保ちます。
boolにはutilの`BoolCheckBox`、両側hard limit付きfloatには`FloatSliderSpinBox`、
それ以外のfloatには`FloatValueStepSpinBox`を使います。`MayaAttributeRow`では値欄を左、
StepまたはSliderを右に配置し、単位表記を隠して各欄の幅を揃えます。
stringにはutilの`StringLineEdit`を使い、bdChannelBoxでは確定したMaya値が編集中に
変化した場合の追従を有効にします。入力保持を既定とする汎用Viewと、Maya値を優先する
bdChannelBoxの表示方針を分けます。
ノード名は属性stringとは異なる正本なので、utilの`MayaNodeNameBinding`と
`StringLineEdit`を組み合わせます。Maya名の採番、外部改名の監視、Undo／Redoへの追従、
編集可否はutilへ委譲します。toolsの`_NodeNameLineEdit`は閲覧・入力の外観を切り替え、
未確定入力と外部改名が競合したときは欄内の警告アイコンと補助説明を表示します。
controllerは選択リスト末尾を基準とし、WidgetはそのnodeのUUIDで
名前欄の寿命を判定します。同じ実体の改名や属性行の再構築では入力欄を維持し、
選択実体が変わると旧入力を停止・破棄してから新しいBindingへ接続します。
float値欄とStep欄ではutilの`select_all_on_mouse_focus`を有効にし、初回クリックで
入力文字を置換できる状態にします。再クリックと横ドラッグは通常の文字編集へ渡します。
属性行の優先順もtoolsの表示方針です。`bd_channel_box/config.py`の
`ATTRIBUTE_PRIORITY_PATHS`をcontrollerが行構築時に読み、正式pathで照合します。
既定ではvisibility・translate・rotate・scaleの10属性、残りの指定22属性、
drawOverride配下、その他の順に安定ソートしてから行を構築します。
drawOverride内では設定に含めたoverrideEnabledを先頭にし、残りの相対順を維持します。
両モードと標準5フィルターで共有し、utilの列挙順とscene内の属性順は変更しません。
カスタムフィルターではJSONの`include`順を用い、標準追加ONの型では現在の基準ノードから
条件に合う属性を選びます。手動登録と正式pathで重複する属性は標準側から除き、標準表示と
同じ優先順のブロックを先頭または末尾へ追加します。型未定義の代替表示と明示空定義は区別します。
登録ファイルの順序はComboBoxのカスタム項目の順序にだけ適用します。
ComboBoxの全件表示と画面上限のスクロールはutilの`qt.QComboBox`の既定処理へ委譲します。
共有JSONの新規作成・複製は`custom_filter_dialogs.py`で保存先・登録の経路を共有し、
保存ダイアログの実ファイル名から表示名を決めます。管理画面と設定画面から利用し、
未保存確認はファイル作成前に行います。既存pathは保存処理でも拒否し、再選択へ戻します。
新規作成・追加・複製・移動・エクスポートは`bd_util.maya.ui`のパス選択APIを使います。
ツールの寸法設定は`config.PATH_DIALOG_WIDTH/HEIGHT`へ集約し、設定モードの新規作成も共有します。
Qtだけの汎用画面は従来の`bd_util.ui`のAPIを使い、Maya依存を基盤のQt層へ持ち込みません。
改名は`exec_dialog_near()`で入力画面を実行します。操作開始時のグローバル座標を確認前に記録し、
確認や別画面への委譲後も引き継ぎます。外枠・作業領域・タイマーの扱いはutilが所有します。
管理画面の`rename_requested(path, position)`は、設定画面の`rename_filter_at(position)`へ引き継ぎます。
全モードで同じプリセット行を共有し、設定時だけその行に新規作成・名前変更を表示します。
設定画面は共通ヘッダーの横線の下に保存・破棄・管理を右寄せで置き、
フィルター行には新規作成・名前変更だけを置きます。
全体保存は構成の下書きと現在一件の属性定義を対象とし、管理画面と同じセッションを使用します。
グループ・プリセットの単なる選択は個人設定へ自動保存し、構成編集とは分離します。
管理アイコンの要求は親Widgetへ渡し、設定メニューと同じ管理ウィンドウを再利用します。
両入口は操作時点のグローバルカーソル位置を取得し、管理画面の`show_near()`へ渡します。
回転系の初回配置と共通の`centered_position_within_screen()`で位置を求め、
管理画面は開く操作ごとに位置を調整します。モニターは操作位置・現在の画面・primaryの順に選びます。
手動サイズは維持し、外枠寸法が`availableGeometry()`を超える場合だけclient領域を縮小します。
レイアウトの最小寸法も作業領域へ制限し、外枠確定後に所有QTimerで再補正します。
タイマーは非表示の管理画面を移動せず、画面の再生成や設定の再読込も行いません。
`custom_filter_manager.py`の管理ウィンドウは全体操作と縦3段の一覧を持ち、各段のアイコンを左寄せに並べます。
QSplitterで3段の高さを調整し、各QTreeWidgetは名前・ファイルパス・読込状態の3列を持ちます。
複数選択は一括操作の対象、現在行は次段へ表示する親とし、親の複数選択を合算しません。
最下段だけは名前左に表示ON/OFFの目を描画します。
名前・読込状態列はResizeToContents、パス列はStretchで残り幅を使用します。
パス列専用delegateはElideLeftを指定し、実パスと全文tooltipを保持したまま末尾を優先します。
末尾列の自動Stretchは無効にし、登録順と列ソートを混在させないためソートは無効にします。
行単位のExtendedSelectionを使い、目のアイコンによる表示状態とボタン操作対象の複数選択を分離します。
`custom_filter_manager_view.py`の専用delegateで名前左のチェック領域を目のアイコンに描き換えます。
ONは`ghostingVisible.png`、OFFは`ghostingHidden.png`を16×16で描画し、
約20×20のクリック領域を使用します。名前や行の余白の操作は通常の行選択へ渡します。
treeのマウス処理では目のクリックを行選択より先に扱い、対象行を管理画面へ通知します。
選択内なら選択全件をクリック行の反対状態へ揃え、選択外ならその1件だけを切り替えます。
選択集合とcurrentは変更せず、`registry.set_enabled_many()`で下書きを一括更新し通知を一度にまとめます。
一覧と管理画面専用QToolButtonはSpaceのShortcutOverride・KeyPress・KeyReleaseを
ignoreしてQtの行選択・ボタン操作を避け、Mayaのショートカット配送へ受け流します。
長押しのrepeatも同じ扱いとし、Hotboxを直接呼ばずMaya側の割当を使用します。
この処理は管理画面だけに限定し、その他のキーと別の入力ダイアログには適用しません。
内部は既存のCheckStateRoleを保持し、
プログラムによる個別変更は`registry.set_enabled()`へ接続します。読込エラーは独立した状態列で示します。
公開`tree_widget`は最下段の`qt.QTreeWidget`型を維持し、上2段を`group_tree_widget`・`preset_tree_widget`で公開します。
登録パスの順序が変わらない更新では既存行を書き換え、チェック通知中のQt内部参照を破棄しません。
再構築前に選択pathとcurrent pathを保持し、再読込・移動・表示切替後も残存登録へ戻します。
選択登録の一括解除と上下移動はregistryの`remove_many()`・`move_many()`へ委譲します。
一括操作は構成の下書きを更新し、完了した状態を一度だけ通知します。
共有JSONへの書込みは共通保存で行い、破棄時は構成と属性定義を保存済み状態へ戻します。
実ファイル操作は保存済み状態を前提に、`custom_filter_files.py`が選択JSONと全既知参照元の
移動・削除予定を作ります。配下の実ファイルは残し、参照順・ON/OFFと移動後の相対参照を保持します。
`custom_filter_presets.commit_file_updates()`は参照元の保存、選択ファイルの移動・削除、
registryが渡す個人設定確定callbackを一括で扱います。全件の外部変更・書込可否・衝突を検査し、
途中失敗で元のbytes・登録・選択を復元します。他者の更新で復元できない項目はエラーに含めます。
移動のpath通知は通常の変更通知より先に送り、実削除の`path_removed`は編集対象を解除します。
削除は予定を先に作って件数と参照元を確認し、確認後も対象bytesと参照元を再検査します。
予定には削除対象ごとの参照元も保持し、確認画面ではコンボボックスの閲覧対象に応じて
実際に書き換える共有JSONだけを一覧表示します。共有する親は各対象の一覧へ表示し、
実際の書換えと全体の参照元集計では重複させません。表示切替では削除予定を変更しません。
未保存確認は保存と取消だけで構成し、実削除確認の初期選択は取消です。
上下移動は選択内の相対順を保ち、選択全件を1段移動します。方向の端を含む場合は変更せず、
対応ボタンも無効にします。複製は正常な登録の単独選択だけを受け付けます。
目のtooltipへ表示ON/OFFと操作案内、行tooltipへパス全文と読込エラー理由を出し、通常の下部詳細は置きません。
登録設定そのものの読込・保存失敗は専用の`storage_error_label`で表示します。
管理画面の3一覧は、右クリックの押下で選択を変えず、行の表示中のパスを
`bd_util.ui.add_path_actions()`へ渡します。未保存の改名先も保存済みパスへ置換しません。
パスメニューと読み取り専用の`PathLineEdit`はutil、エクスポート完了画面の構成と
出力先の選定はtoolsが所有します。Explorer操作のOS境界は`bd_util.py.path`に置き、
ファイルは親で選択、ディレクトリは中身を開く共通規則を使用します。
UIの再読込は全登録を対象にまとめ、登録順と有効状態を保持する`registry.reload_all()`へ委譲します。
個別の再読込ボタンとそのUI callbackは廃止し、内部処理で使用する`registry.reload()`は維持します。
管理画面からの新規作成・複製後は、管理画面を非表示にせず作成行を選択します。
新しいpathを設定モードの編集対象へ渡す既存の経路は維持します。
名前変更は入力中にファイル名・宛先衝突を検証し、`CustomFilterDraft.rename()`へ渡して
表示名と`destination_path`の下書きだけを更新します。保存時は外部変更と衝突を再検査し、
実ファイルの名前変更を確定してregistryのpathを順序・有効状態ごと引き継ぎます。
保存直後は検証済みの定義をregistryへ渡し、再読込の失敗で旧pathだけが残る状態を防ぎます。
pathの変更通知を通常の登録変更通知より先に送り、controllerの各モードと値編集の
保存済み選択を新pathへ追従させます。グループ・プリセットの改名も実ファイルの変更です。
登録された全グループから参照元をたどり、各JSONを基準に参照pathを再計算します。
未登録文書や他環境のコピーへの参照修復は対象外で、関連ファイルを再共有します。
編集用ComboBoxは同名時にファイル名・フォルダーを補い、下書き名と未保存印を反映します。
registryの保存済み名は保存後に更新します。常設の状態ラベルは置かず、型調査失敗は
既存の共通通知へ流します。ノード型のComboBoxはフィルター操作の幅に制約されない別行に配置します。
設定モードでは共通WidgetのStepコンテキストメニューを抑止します。表示順一覧はviewportの
右押下を標準処理より先に受け、選択内は集合を維持、選択外は単独選択にして「除外する」を開きます。
除外はゴミ箱ボタンと同じ正式path・下書きの経路を使い、余白では選択を変えずに通知を消費します。
検索欄もContextMenu通知だけを消費し、標準編集キーを維持します。親へ転送するNoContextMenuは
使用しません。専用メニューは一覧再構築・モード切替・Widget破棄で閉じます。
新規作成・追加の初期フォルダーは、管理画面の各段の選択中の現在行を基準にします。
設定画面では編集中の項目を使用し、未保存確認の後に最新の対象pathを取り直します。
`initial_filter_directory()`は既存の親フォルダーだけを使用し、JSON内容は参照しません。
対象なし・親消失時はutilの設定path解決から求めたMaya version別prefs内の
`bd_channel_box/custom_filter/`配下の`preset_group`・`preset`・`filter`を用意します。
共有先の消失フォルダーは自動で作成しません。
複製の初期保存先は元JSONのフォルダーを使います。
表示名は大文字小文字を保持したファイル名から導出し、比較用の正規化pathと区別します。
フィルターの新規・明示保存は`name`のないschema version 3を使います。
型ごとの`include`と`standard`（有効状態・条件・位置）を保存し、version 1/2は標準追加OFFとして読みます。
読込だけで共有ファイルを自動更新しません。`CustomFilterDraft`は標準追加設定も変更判定・複製・
保存・破棄へ含め、標準追加だけの空型定義を手動登録の除外で消しません。
型定義の削除では手動登録と標準追加の両方を消します。
旧版の一段の登録一覧は既定グループ・プリセットへ移行し、既存JSONの場所は維持します。
複製は元ファイルを読み直して全型を別JSONへ保存し、元ファイルを変更しません。
設定画面は選択ノードに追従する編集と、JSON内のノード型を固定した編集を持ちます。
型の標準scalar候補の取得はutilの`inspect_scalar_attributes_by_type()`へ委譲し、
ノードの作成とsceneの変更を行いません。型から照合できない保存済みpathは値種別を
推測せず専用の候補として保持し、標準表示条件が「全て」のときだけ提示します。
編集対象は同じ`CustomFilterDraft`内で切り替え、全型の未保存データを維持します。
設定モードでは表示順と候補をQToolBoxの2ページに配置し、選択中のページへ領域を
配分します。初回は候補を開き、ページ選択はWindow内で保持します。ページを作り直さず
検索・選択・スクロール位置を維持し、切替時はメニューとなぞり・ドラッグを終了します。
QToolBoxのbackgroundRoleはWindowとし、Mayaの通常背景を内部のページと候補へ継承します。
複数選択した候補の変更は選択中の属性pathをまとめて
作業中のJSON定義へ反映し、候補行の表示更新を操作後に行います。候補外の既存pathと
別ノード型の定義は保持し、sceneのBindingとUndoは使用しません。
候補の複数選択はUI内に正式pathの集合として持ち、属性名への入力だけで更新します。
選択中の行のラジオ操作は選択したpathを候補の表示順で既存の一括編集へ渡し、
選択外のラジオはその1件だけを渡します。選択色とtooltipは変更した行だけを更新し、
行の再構築とJSON書込みを選択中に行いません。
`CustomFilterDraft`は設定画面の生存中だけ作業中データを保持し、保存時に共有JSONの
外部変更を確認して書き込みます。登録定義の再読込は保存後に行います。モードと編集対象の
切替は未保存確認を通しますが、Window終了・配置reset・package reloadの破棄経路は
確認を通さず作業中データを捨てます。この経路を変更する場合はworkspaceControlの終了、
配置reset、reloadの各lifecycleとcallbackの解除を併せて検証します。
通常の値変更では並べ替えや行の再構築を行いません。
値編集のAttribute Filter選択はtoolsの`ValueFilterPreferences`が担当します。
controllerの`values_attribute_filter`を正本とし、ほかのモードの表示中もその保持値だけを
`bd_channel_box/ui.ini`の`preferences/main/values_attribute_filter`へ同期します。
保存値は標準ID、または`custom:`に正規化JSON pathを続けた文字列です。
登録一覧を読んでから選択を復元し、カスタムは登録・ON・正常読込済みの定義だけを採用します。
利用不能・不正・未設定は`visible`へ戻します。既存のUiStateManagerが管理する
ホイール・Stepなどのキーとは分け、sceneのBindingとUndoには参加しません。
今後対応型を追加するときも、toolsで汎用BindingやViewを複製せずutilを拡張します。
空の directory は作りません。個別ツール同士の
暗黙の import は避け、共有処理は責務に応じた場所へ抽出します。

### bdCtrlShpEditorの設計方針

[bdCtrlShpEditor](bd_ctrl_shp_editor.md)の`editor.py`はネームスペースごとの登録と
Maya選択を扱います。`Editor`はQtから独立しており、スクリプトから単独で利用できます。
各コントローラーの所属と並び順、最後の絶対名を保持し、`MObjectHandle`で実体を追跡します。
`window.py`は右クリックメニューやショートカットから登録やグループ編集を`Editor`に依頼し、
Mayaの通知を受けて表示を更新します。
`ui.py`はdockの表示・復元・破棄を担当します。

登録や編集状態、JSONの継承は`bd_tools`、シェイプの共通操作と属性入力基盤は
`bd_util`が担当します。実装は[開発計画](roadmap.md#bdctrlshpeditorの開発計画)に沿って進めます。

#### 第2段階のツリー管理の方針

工程2-1で[グループ操作のPython API](bd_ctrl_shp_editor.md#pythonでのグループ操作)を実装しました。
`Editor`はネームスペースごとにグループ階層を持ちます。`_hierarchy.py`ではMayaやQtに依存せず、
並び順の管理とグループ名や移動先の検証を行います。
`Group`インスタンスでグループを識別し、改名や移動の前後で同じインスタンスを使えます。
`children()`で直下の項目、`entries()`で階層をたどった順の全コントローラー、
`controller_names()`で重複と欠損を除いた操作対象を取得します。
`tree_rows()`はシーンを一度照合し、直上の親と項目の組をツリー順に返します。

工程2-2の[ツリー表示](bd_ctrl_shp_editor.md#ツリーでのグループ操作)は
`controller_tree.py`の`ControllerTree`が担当します。`bd_util.ui.TreeWidget`の
展開矢印のShiftクリックによる一括開閉を利用します。
`Group`と`ControllerEntry.key`で各行を識別し、ネームスペースごとに開閉状態を保ちます。
ツリーの再構築はリグや構成が変わったときに限り、改名や欠損は該当行に反映します。

工程2-6-1の[リストの配置と登録案内](bd_ctrl_shp_editor.md#工程2-6-1-リストの配置と登録案内)では、
ネームスペースを切り替える行の下に、検索と表示設定をまとめた「フィルター」を置きます。
`bd_util.ui.GroupBox`を使い、タイトルにはメニューの見出しと共通の不透明度を適用します。
上部の入力欄にはbdChannelBoxと同じ`maya_standard_control_height()`と
`apply_standard_control_style()`を使います。検索対象の幅は最長の候補の文字幅に、
Qtのスタイルが枠と矢印に使う幅と、`_SEARCH_TARGET_EXTRA_WIDTH`の余白を足して決めます。
未登録時の案内は`ControllerTree`の表示領域に重ね、行選択や右クリックを妨げないようにします。

工程2-6-2の[全選択とショートカット](bd_ctrl_shp_editor.md#工程2-6-2-全選択とショートカット)では、
ツリーの操作に対して右クリックメニューとキー入力で同じ実行条件を使います。
キー入力はツリーにフォーカスがあるときだけ処理し、検索欄やグループ名の編集を妨げません。
全選択は検索と表示設定に応じて対象をツリー順に決め、開閉状態やスクロール位置を維持します。
コントローラーの表示がOFFのときは、表示対象のグループを通して配下を選択します。
Mayaからの個別選択とは異なり、グループに所属していない非表示の行は全選択の対象外です。

空グループの判定は`_hierarchy.py`で子から親へ進め、配下に欠損を含む登録がない枝を
親からツリー順に返します。`Group.long_name`は現在の親をたどった表示名です。
`Editor.remove_empty_groups()`はUIに依存せず、現在のリグだけを処理します。
ウィンドウでは`bd_util.ui.add_menu_section()`でメニューを分類し、
`confirm_items_near()`で対象を表示します。承認後にグループの実体と表示名を再照合して
から削除します。右クリックで行を選択したときはMayaで選んだ登録候補を保ちます。

工程2-3の[グループ選択とMayaの同期](bd_ctrl_shp_editor.md#グループ選択とmayaの同期)では、
登録先やグループ操作に使う明示的な選択（`ControllerTree.selection()`）と、
配下の自動選択を含む全行（`selectedItems()`）を区別します。
`CtrlShpEditorWindow.selected_controllers()`は、実際に選択された有効なコントローラーの
短名を選択順に返します。Ctrlで外した子が再び選ばれないよう、Mayaへの同期には
この対象を使います。`Editor.select_controllers(arm)`は従来どおり配下の全件を選択します。

ツリー操作で発生したMayaの選択通知を受けても、グループの選択と開閉状態を維持します。
Maya側からの選択変更は現在のリグの有効な登録行に反映し、該当行がなければ選択を保ちます。
表示更新、グループの整理、ネームスペース切替はMayaへ選択を書き戻しません。

工程2-4-1の[移動用Python API](bd_ctrl_shp_editor.md#移動結果の事前確認と同名グループの処理)は、
UIを開かずに利用できます。`Editor.preview_move()`と`Editor.move_items()`は同じ規則で
対象を親単位にまとめ、挿入位置と同名グループの扱いを検証します。`MovePreview`は連番付与と
再帰的な統合の候補を`GroupMove`のタプルで保持します。統合で移動元の`Group`がなくなっても
ロングネームを確認できるように、移動前後の名前を文字列で記録します。
実行時は現在の階層から結果を求め、全件の検証後に一括で反映します。

工程2-4-2と2-4-3の[中ボタンドラッグ](bd_ctrl_shp_editor.md#工程2-4-移動と並び替え)では、
`ControllerTree`が`TreeWidget`を拡張した`bd_util.ui.MiddleDragReorderTreeWidget`を継承します。

- 共通部品は中ボタンを押した行と選択状態から移動する枝を決め、挿入ラインや親の枠を描きます。
  ドロップ時に`reorder_requested`で`TreeReorderRequest`を通知します。要求には移動元の行、
  移動先の親、移動元を取り除いた後の挿入位置が入ります。共通部品は階層を変更しません。
- `ControllerTree`は空のグループも親として受け付け、`setAutoExpandDelay(600)`で
  自動展開を有効にします。`setAutoExpandBlinkInterval(100)`と`setAutoExpandBlinkCount(2)`で
  展開直前の点滅を指定します。点滅中も共通部品はドロップ先を維持し、枠の描画だけを切り替えます。
  通知前に自動展開とスクロールを止め、途中で開いたグループのうち移動先とその祖先だけを
  開いたままにします。確認を取り消した場合は、同期通知を受けた側が`cancel_reorder()`を呼び、
  開閉とスクロール位置を復元します。
- `ControllerTree.apply_reorder()`はQtの行を`Group`と短名に変換し、表示と登録を照合します。
  `Editor.preview_move()`で同名グループが見つかると、ウィンドウが`move_dialog.py`の
  `choose_move_conflict()`で全件に適用する処理を一度だけ確認します。プルダウンの選択に合わせて
  移動結果の一覧、統合時の注意文と実行ボタンの文言を切り替えます。モーダル画面の前後で
  リグ、検索条件、コントローラーの表示設定、所属、順序、識別子、名前、欠損状態を比較し、
  変更があれば移動を中止します。
- ドラッグ中の入力監視はツリーとその表示領域、所属ウィンドウ、フォーカス先に限定します。
  確認画面から子のダイアログは開かないため、`exec_dialog_near()`には
  `track_child_messages=False`を指定し、Maya全体のイベントを監視せずに配置します。
- 確定後は`Editor.move_items()`で移動し、選択順とCtrlで外した行を保ちます。統合で消えた
  親に代わり、配下で選択中の行のうち最上位のものを直接選択として扱います。
  閉じた親に追加したときは、その親の画面上の位置に合わせてスクロール量を補正します。
- `ControllerTree.apply_reorder()`は同名グループを処理して移動に成功したときだけ
  `"rename"`か`"merge"`を返します。UIはこの結果をMayaのバージョンごとの個人設定
  `bd_ctrl_shp_editor/ui.ini`の`preferences/main/move_conflict`に保存します。
  通常の移動や確認の取り消し、移動失敗では更新しません。`Editor`はこの設定に依存しません。

#### 工程2-5の検索と表示状態の設計

工程2-5-1の[検索用Python API](bd_ctrl_shp_editor.md#2-5-1-検索条件とpython-api)では、
`Editor.search_controllers()`と`Editor.search_groups()`が`tree_rows()`と同じ処理で
シーンを一度照合し、指定範囲をツリー順にたどります。`_hierarchy.py`の`Group`と
`ControllerEntry`を使うため、`_search.py`の照合処理はMayaやQtに依存しません。

グループごとに祖先で一致しなかった検索語だけを子に渡し、行ごとにロングネームを
組み立てる処理を省きます。`parent`を指定した場合も、指定した親のロングネームを
最初に照合するため、検索範囲を狭めても各行の判定は変わりません。
検索だけでは登録順やMayaの選択を変更しません。

工程2-5-2の[検索欄と表示の復元](bd_ctrl_shp_editor.md#2-5-2-検索欄と表示の復元)では、
`CtrlShpEditorWindow`が条件の入力を受け取り、`ControllerTree`が表示を更新します。

- **表示**　入力時は取得済みの行を`_search.matching_items()`に渡し、ツリー側で
  子から親へ順にたどり、一致行とその祖先だけを表示します。入力のたびにシーンを照合したり、
  行を作り直したりしません。0件の案内は表示領域に重ねたラベルで、選択や移動の対象外です。
- **再検索**　条件の変更時には一致行の祖先を展開します。改名や欠損、所属の変更は
  シーン通知や構成更新で再判定し、新たに一致した行の祖先だけを開きます。
  `controller_names()`と`select_controllers()`にはUIの検索条件を渡しません。
- **表示の復元**　検索開始時と通常表示でのリグ切替時に、閉じたグループ、先頭行とその位置、
  スクロール量をリグごとに記録します。検索中の操作では上書きしません。
  `Group`と`ControllerEntry.key`で先頭行を追跡し、見つからなければスクロール量を使います。
- **個人設定**　`_preferences.py`で同名グループの移動方法と検索対象を別々のキーに保存します。
  `preferences/main/search_target`は変更時に更新し、未設定や不明な値なら「全て」に戻します。
  検索文字列はウィンドウ内でリグ間に共有し、シーン切替時にクリアします。

工程2-5-3の[選択の復元とMayaとの同期](bd_ctrl_shp_editor.md#2-5-3-選択の復元とmayaとの同期)では、
表示条件の変更と選択の確定を区別します。

- **選択順と部分選択**　`ControllerTree`は直近の選択を行の識別子で保持し、選択順と
  直接選択・自動選択の区別を記録します。検索時はその中で条件に合う有効な行だけを
  編集対象に反映し、ツリーに表示する行をQtで選択します。折りたたんだ子は含めます。
  検索結果が0件になっても確定内容を保ち、解除時にCtrlで外した行を選び直すこともありません。
- **選び直し**　ツリーでの選択操作や、Mayaからの一致行の選択を新しい確定内容にします。
  親の再クリックも配下の一致行だけで選択を確定します。Maya側に一致行がなければ、
  ツリーの選択は更新しません。ネームスペースやシーンの切替時には以前の選択を破棄します。
- **通知の順序**　ウィンドウは検索条件の変更前に保留中の選択通知を処理します。
  ツリーからMayaへ送った選択は、登録外の項目も含むシーン全体の選択と照合します。
  同じ選択の再通知ではグループと部分選択を保ち、登録外の項目が増えた場合は外部操作として扱います。

工程2-5-4の[検索中のグループ操作と移動](bd_ctrl_shp_editor.md#2-5-4-検索中のグループ操作と移動)では、
表示を絞り込んだまま、`Editor`が保持するリグ全体の階層を編集します。

- **グループ化と改名**　`ControllerTree.selection()`から直接選択した項目を渡します。
  初期名では検索に一致しない新規グループも、名前の入力中は祖先とともに表示します。
  改名の確定時に加え、名前を変更せずに編集欄を閉じた場合も一時表示を解除します。
- **挿入位置**　`MiddleDragReorderTreeWidget`が、非表示行を含む兄弟の中で次の表示行の
  直前か末尾を求め、移動元を取り除いた後の位置に換算します。表示順が変わらない同じ親内の
  移動は通知しません。`ControllerTree`は`preview_move()`と`move_items()`に同じ位置を渡し、
  非表示の同名グループも含めて処理します。
- **選択の確定**　登録や階層の編集が成立した場合は、以前の検索で隠れていた行と、
  再検索で条件から外れた行を選択から除きます。ドラッグや同名確認の取り消し、登録の重複、
  改名の失敗では、検索解除時に復元する選択を変更しません。

工程2-5-5の[コントローラーの表示切り替え](bd_ctrl_shp_editor.md#2-5-5-コントローラーの表示切り替え)では、
検索結果と、ツリーで表示する行を分けて扱います。

- **表示**　`ControllerTree`は既存のコントローラー行の表示だけを切り替えます。
  検索に一致した行の祖先を残し、表示する子がない場合の展開矢印はQtの標準動作に任せます。
- **編集と整理**　`selected_controllers()`は表示設定にかかわらず、検索条件に合う有効な
  コントローラーを選択順に返します。`selection()`は整理対象の直接選択を返し、OFFの間は
  グループだけを含めます。個別に選択中のコントローラーはQtの選択から外しておき、
  グループの移動や登録解除に巻き込みません。
- **Mayaとの同期**　OFFの間も登録の識別子で個別選択を追跡します。Mayaでの選択変更に伴う
  祖先の展開とスクロールは、コントローラーを表示しているときだけ行います。
- **個人設定**　`CtrlShpEditorWindow`は切り替え時に`preferences/main/show_controllers`を
  保存します。初期値はONで、シーンとネームスペースに依存しません。

#### 第3段階のシェイプ操作の分担

[既存シェイプの照会](bd_ctrl_shp_editor.md#工程3-1-1と3-1-2-既存のシェイプの認識)と
[Cubeの事前確認・作成・削除・再作成](bd_ctrl_shp_editor.md#工程3-2と3-3-作成と削除)はUIやMayaの選択に
依存しません。未登録の親も`bd_util.maya.ctrl_shp`から直接操作できます。

- **`Editor`**　`shape_states()`、`preview_shape()`、`set_shape()`は`controller_names()`と
  同じ規則で登録名と`Group`から重複・欠損を除き、登録先の`MObject`をutilに渡します。
  照会で得た`ShapeState`のタプルや事前確認の`ShapePreview`はそのまま返します。
  削除前に本体とフォーカスの設定を取得し、操作に成功した親の`MObjectHandle`ごとに
  [一時情報](bd_ctrl_shp_editor.md#工程5-14-noneとoffを経由した復元)を更新します。
  再作成時には同じ親の現在のDAGフルパスに対応付けて設定を渡します。
  改名やリグの切り替えに追従し、同名の別の親や別の`Editor`へは引き継ぎません。
- **`bd_util.maya.ctrl_shp`**　直下の本体とFocusBoundingBoxの判定、変更予定と理由の生成、
  実行時の全件再検証、通常版・変形版の作成・削除、設定値の取得・適用を担当します。
  作成時は`bdUtilNodes.mll`、作成・削除時は`bdUtilCommands.py`を必要に応じてロードします。
  設定は新規作成分だけに反映し、一括Undo／Redoと途中失敗時の復旧も担います。
  後続の置換、形状アイコンとパスの取得もutil側に置きます。
  共通仕様は`bakedanuki-util`の`bakedanuki/bakedanuki-util/docs/maya/ctrl_shp.md`にまとめています。
- **ウィンドウ（工程3-4）**　`selected_controllers()`で確定した短名をそのまま渡します。
  ツリーの`targets_changed`は、Mayaの選択を変えない空グループや右クリックでも
  形状欄を更新します。検索条件を変えた場合も、絞り込み後の選択から表示を更新します。
  形状タイプと属性欄は`shape_states()`の照会結果を共有し、`_shape_combo.py`は`preview_shape()`で各候補の
  有効状態を決めます。`activated`だけを`Editor.set_shape()`へつなぎ、表示の同期では
  シーンを変更しません。ホイール設定は[共通メニュー](#工程4-12の分担)から変更時に保存します。
  形状の選択値や左右の幅は保存しません。
- **表示の同期（工程3-5）**　`MDagMessage`の子の追加・削除通知で、個別形状と
  FocusBoundingBoxの増減や親変更を検出します。作成途中のパスには依存せず、型だけを
  判定し、Galleryや標準シェイプは除外します。`MayaCallbackRegistry`で監視を管理し、
  同じ操作の通知を既存の単発タイマーでまとめます。親子関係の変更だけなら選択中の
  形状欄だけを再照会し、選択変更やUndo／Redoも届いた場合はツリーから同期します。
  形状の確定時に保留中の選択変更があれば、先に反映してから対象を取得します。

#### 第4段階の属性編集の分担

[通常版Cubeの属性編集](bd_ctrl_shp_editor.md#第4段階-属性編集)の設計方針です。
[工程4-1-3](bd_ctrl_shp_editor.md#工程4-1-3-editorからの照会と編集)までに、utilと
`Editor`からの照会・一括編集に対応しました。[工程4-2-1](bd_ctrl_shp_editor.md#工程4-2-1-折りたたみ可能なグループ)と
[工程4-2-2](bd_ctrl_shp_editor.md#工程4-2-2-属性編集行の共通部品)で用意した共通部品を、
形状タブの[9グループ59項目](bd_ctrl_shp_editor.md#工程4-3-形状タブの残り7区画)、
描画タブの[2グループ11項目](bd_ctrl_shp_editor.md#工程4-4-描画タブ)、
表示タブの[本体の Draw Override 8項目](bd_ctrl_shp_editor.md#選択項目のハイライトと表示タブ)と
[親 joint の Draw Style](bd_ctrl_shp_editor.md#joint-の-draw-style)で使います。

- **`bd_util.maya.ctrl_shp`**　`MainSettings`と編集で属性定義を共有します。
  `attribute_groups()`と`attribute_definition()`からChannel Boxのグループ順・属性順、
  型・単位・範囲・初期値・enum定義を取得します。`get_values()`は指定した本体の
  必要な属性だけを読み取ります。`attribute_editability()`で親と属性ごとの編集可否を調べ、
  設定・加算・乗除算・正負反転・初期化では実行時に全件を検証します。変更がある場合だけ
  `bdUtilCommands.py`を使い、失敗時の復旧と一括Undo／Redoを担当します。
  除外理由は`AttributeEditResult.skipped`の各項目で返し、警告の表示はtools側で扱います。
- **`bd_util.ui.CollapsibleGroup`**　見出しの操作に応じて`content_widget`の表示を切り替えます。
  tools側でタブごとに親を分け、その直下にグループを並べて各`content_widget`に属性行を配置します。
  見出しのメニューにグループ単位の初期化を追加します。
- **`bd_util.ui.AttributeRowSelection`**　属性名のラベルを表示順に受け取り、クリックや
  ドラッグによる範囲選択と名前欄の強調表示を担当します。tools側で折りたたんだグループの配下と
  設定によって無効・非表示になった行を対象から外し、コントローラーやその選択順が変わったら属性選択を解除します。
- **`bd_util.maya.ui.MayaAttributeRow`**　既存の入力部品とBindingを使い、行の表示と入力を
  担当します。bdCtrlShpEditorはutilの共通部品を直接使い、`MayaAttributeEdit.value`を
  公開単位のまま`Editor`へ渡します。bdChannelBoxの専用行やメニューには依存しません。
- **`Editor`**　形状変更と同じ経路で現在のリグの登録名や`Group`を解決し、重複と欠損を除いた
  親の`MObject`を指定順に共通操作へ渡します。`get_values()`は登録短名ごとに値を返し、
  対応する本体を一意に特定できない親も空の辞書で残します。編集可否・編集・初期化は
  utilの結果をそのまま返します。`Group`を直接指定すると検索に関係なく有効な配下全体が対象です。
- **ウィンドウ**　`window.selected_controllers()`の末尾を表示の代表にします。
  形状タイプは選択全体を示し、代表に編集対応の本体が1つあるときだけ属性欄を表示します。
  ツリーでグループの一部を選んだ場合も、選択中の短名だけを渡します。各入力を1回の呼び出しにまとめ、
  直接入力には`Editor.set_values()`、上下操作とホイールによる増減には`Editor.add_values()`を使います。
- **形状タブ**　`ctrl_shp.attribute_groups(shape_type)`のうち`category`が`"shape"`の定義だけを順に使います。
  表示名が「Guide Line」と「Offset Line」のグループも、内部では`GuideLine`と`OffsetLine`で識別します。
  [補助線の有効条件](bd_ctrl_shp_editor.md#グループの有効条件)の計算は `bd_util.maya.ctrl_shp`、
  代表の監視と見出しの説明は Editor が担当します。
  代表の`fin`・`part`・`wide`がONのグループで詳細行を表示します。`partMainSize`と`partSubSize`は、
  さらに`partType`が`AtEnds`の場合に表示します。他の本体で同じ行が非表示になる設定でも、
  互換性があり編集可能なら値を適用します。
- **描画タブ**　`category`が`"draw"`の定義からTemplateとDrawを作ります。代表の`drawStyle`が
  `Fill`なら`rateTmp`、`invertTmp`、`drawWidth`を非表示にし、属性選択から外します。
  表示の切り替えで属性値は変更しません。代表が`Line`なら、`Fill`の本体にも編集可能な線幅を適用します。
  `rateTmp`と`transparency`には値欄とSlider、`drawWidth`には値欄とStepを組み合わせます。
  Sliderのドラッグ中は指定値をその都度反映し、`MayaEditSession`で一連の変更を1回のUndoにまとめます。
- **表示タブ**　既存の `category="color"` と開閉設定を維持し、`DrawOverride` の
  `overrideEnabled` の下に [Color と Display](bd_ctrl_shp_editor.md#表示タブの構成) を配置します。
  Display の `overrideDisplayType` はカラーモードにかかわらず表示する列挙行です。代表の値が
  Normal のときだけ Color を編集できます。無効なときも色見本を代表の値に同期します。`MayaAttributeRow`の
  `bool_labels`で`overrideRGBColors`を`BoolComboBox`に表示します。`overrideEnabled`と
  `overrideRGBColors`は値欄では個別に操作し、両方の属性名を選んで左ボタンで横にドラッグした場合だけ
  Bool同士として連動します。
  RGBの各行に`slider_range=(0.0, 1.0)`を指定し、数値欄は属性本来の範囲を保ちます。
  `overrideColor`は0～31の整数、`overrideColorA`は0～1の実数を扱います。
  代表に本体があり、その親が joint の場合だけ `ctrl_shp.joint_attribute_group()` を追加します。
  Joint の属性行は本体の直上の DAG パスを使い、Draw Override と独立して開閉・監視します。
  代表の形状が同じでも、親の種類が変われば Joint の行を追加または取り外します。
  取り外した入力欄は監視を解除し、次に joint が選ばれたときに再利用します。
- **パレットとRGBの色見本**　`bd_util.maya.ui.ColorIndexPalette`はMayaの色番号を表示し、
  操作時に選択した番号を通知します。tools側でパレットの選択枠と`#RRGGBB`の色見本を代表の実値に
  同期します。パレットの選択時とQtのカラーピッカーの確定時には、色と連動する設定を
  `Editor.set_values()`の1回の呼び出しにまとめます。RGBの確定時はAを渡さず、
  各本体のAを維持します。キャンセルや対象変更で閉じたピッカーからは入力を受け付けません。
- **選択項目のハイライト**　形状選択欄、各タブの属性行・見出し・余白、色見本、ツリーの
  メニューに `bd_util.maya.ui.add_selection_highlighting_menu()` を使います。
  toolsがメニューを生成・破棄し、utilがその都度 `modelPanel` の列挙、アクティブなビューとカメラの照会、
  `selectionHiliteDisplay` の切替を担当します。属性編集や設定保存の経路から独立しています。
- **[複数行の編集と右クリックメニュー](bd_ctrl_shp_editor.md#工程4-2-4-属性行の複数選択と右クリックメニュー)**
  値欄からの絶対値や増減量は同じタブで型・単位・enum定義が一致する選択行に渡します。
  乗除算と正負反転では同じタブの数値行を単位を問わずまとめて編集します。
  「表示されている値に揃える」では代表の選択属性を行ごとに丸めずに取得します。
  「初期値に戻す」では、右クリックした場所に応じて選択行またはグループ全体の属性名を
  `Editor.reset_values()`へ渡します。無効な区画の見出しでは初期化を無効にします。
  親グループ全体の初期化には、無効な Color や非表示の行も含めます。

**個人設定**　`bd_ctrl_shp_editor/preferences/main`でグループの`toggle_action`を
`UiStateManager.register_checkable_action()`に、`FloatStepProfile`を
`register_float_step_profile()`に登録します。開閉状態は`<category>_<グループ内部名の小文字>_expanded`
（例 `shape_guideline_expanded`、`draw_template_expanded`、`color_drawoverride_expanded`）で識別します。
表示単位でのStepは形状・描画タブ共通の`attribute_steps`に保存し、「全ての属性」で両タブのStepを初期化します。
フォーカスタブは別の`FloatStepProfile`を`focus_steps`に登録し、同名のOffsetでも本体と独立して保存・初期化します。
変形グループの展開状態は`focus_deform_expanded`に保存します。
表示タブにStep欄はありません。
Stepは属性パスと単位種別の組で識別し、初期値（角度15、その他1）に戻した項目は保存対象から外します。
Stepの一括変更では、選択中のStep欄に単位種別をまたいで同じ表示数値を設定します。
属性選択と選択中のタブは保存しません。Step設定の変更・初期化ではシーンへの書き込みもUndo履歴の追加も行いません。

**監視と編集対象**　属性欄で常時監視するのは代表の値・ロック・入力接続です。
他の本体の編集可否は操作時に該当属性ごとに確認し、全コントローラーの78項目を常時監視する
処理を避けます。代表の属性がロックされていても、他の本体の編集可能な属性に入力を適用します。
このときも代表を切り替えず、除外理由をMayaの警告で知らせます。
Sliderでは`FloatSlider`と`IntSlider`の`set_delegate_input_enabled()`で複数選択時の入力をtools側へ渡し、
代表のロックや入力接続を維持したまま、他の本体を編集できるようにします。

属性行の選択、タブ構成、条件付き表示、右クリックメニュー、ツリーの色見本はウィンドウの責務です。
形状・描画・表示の各タブは、表示対象がある状態でそのタブを初めて開いたときに行を構築します。
同じ選択でタブを往復するときは行とBindingを再利用します。非表示のタブで対象が変わった場合は
元のBindingを破棄し、次にタブを開いたときに新しい対象を接続します。
[工程4-9-7-3の比較](testing.md#工程4-9-7-3の検証結果)で、同じ選択での再訪を優先してこの方式を維持しました。

**[ツリーの形状と色見本](bd_ctrl_shp_editor.md#工程4-6-ツリーの形状と色見本)**　監視対象は
現在のネームスペースに登録したコントローラーに限定し、未選択の行も更新します。
ツリーの表示には本体の種類とDraw Overrideの色に必要な情報だけを使います。
本体の`overrideEnabled`がOFFのときだけ、直接の親に設定された色を枠線で表示します。
親の値は参照専用です。本体がない場合や複数ある場合は色見本を表示しません。
本体の増減や付け替えでは変更のあった親ごとに再照会し、色だけが変わった場合は該当行の色を読み直します。
形状アイコンと色見本の更新では、ツリーの選択やスクロール位置を維持します。
Undoで同じ選択が再通知されることがあるため、登録外を含むMayaの選択順を前回と照合します。

**通知と終了処理**　複数行で共通のMayaイベントは監視を共有し、連続する通知をまとめます。
本体の削除・再作成後は現在の本体を照会し直します。選択変更、シーン切り替え、終了、reload時には
古い対象への監視と保留中の入力を終了し、別のノードへ持ち越しません。
外部変更やUndo／Redoによる表示更新は読み取りだけにします。
[検証計画](testing.md#第4段階の検証計画)には共通化前後の速度比較も含めます。

**[工程4-7 四則演算入力と倍率編集](bd_ctrl_shp_editor.md#工程4-7-四則演算入力と倍率編集)**

工程4-7-1で`Editor`と`bd_util.maya.ctrl_shp`の値操作APIを統一しました。
`multiply_values()`と`negate_values()`もutil側で各本体の実値から結果を求め、
既存のMayaコマンドに変更前後の値を渡します。Redoでは確定済みの値を復元します。

工程4-7-2で`bd_util.ui.FloatSpinBox`と`IntSpinBox`に四則演算入力を追加しました。
既定はOFFです。`arithmetic_enabled=True`で表示桁数に丸める前の実値を使って計算し、
通常の値入力と同じ経路で反映します。計算には`bd_util.py.arithmetic.calculate_arithmetic()`を使います。
複数対象の編集には`setArithmeticRequestHandler(handler)`で独自処理を登録し、
確定した演算子と入力値を一度だけ受け取ります。この場合は利用側で各対象の実値を更新します。

工程4-7-3で`bdCtrlShpEditor`の形状・描画・カラーの数値欄にこのハンドラーを登録しました。
加減算は入力元と型・単位の一致する行を選び、表示単位から変換した差分を`Editor.add_values()`へ渡します。
乗除算は単位を問わず選択中の数値行に`Editor.multiply_values()`と`Editor.divide_values()`を使います。
除数をそのまま渡すことで、整数の3を6で割った結果を正しく1に丸められます。
選択外の行から入力した場合はその行だけを編集します。Step欄とSliderの操作は従来どおりです。
右クリックの「正負を反転する」は`Editor.can_negate_values()`で値が変わる対象があるときだけ有効にし、
`Editor.negate_values()`で反転できる項目を変更します。いずれの操作もutil側で各本体の実値から
一括計算し、1回のUndoで戻せます。

工程4-7-4で`bd_util.ui.MultiplierDrag`を追加しました。`set_rows()`で登録した属性名・値欄に限り、
中ボタンドラッグの開始・倍率変更・確定・取消を通知します。利用側が開始時に指定した共通の倍率範囲を
カーソル付近の表示と通知に反映します。値の読み書きとUndoは各ツールが担当します。

工程4-7-5で`bdCtrlShpEditor`の形状・描画・カラーに[倍率ドラッグ](bd_ctrl_shp_editor.md#4-7-5-中ボタンドラッグによる倍率編集)を組み込みました。
乗除算と同じ規則で対象行を決め、`Editor.begin_scale_edit()`で`ctrl_shp.ValueScaleEdit`を作成します。
各本体・属性の開始値から求めた共通の上下限を`set_factor_range()`に渡します。
`preview()`は専用の`Nodes`で仮反映し、MayaのUndo履歴を増やしません。
`commit()`は開始値に戻してから最終差分だけを既存の属性編集コマンドで確定します。
`cancel()`は仮反映を取り消します。選択変更やウィンドウの終了、シーン保存・書き出しの際も
中断した入力を持ち越しません。

工程4-7-6で[属性名のドラッグ操作](bd_ctrl_shp_editor.md#4-7-6-属性名のドラッグ操作)を
`bd_util.ui.ValueDrag`にまとめました。`ValueDrag(parent)`に`set_rows({key: (label, field)})`で
属性名と値欄を登録します。値欄の型から数値（SpinBox）、Bool（`QCheckBox`・`BoolComboBox`）、
Enum（`QComboBox`）を判別し、属性名からだけドラッグ編集を開始します。

- `started(key, mode)`で操作元と編集方法（`step`・`enum`・`bool`・`multiply`）を通知します。
- `steps_changed(int)`は数値とEnumに共通で、開始位置からの符号付き段数を通知します。
  Enumでも操作元の項目数で段数を制限せず、利用側で行ごとに移動先を決めます。
- `bool_changed`は`True`・`False`・開始値への復元を表す`None`を、
  `factor_changed(float)`は開始値に掛ける倍率を通知します。
- `finished`で確定、`cancelled`で取消を通知します。値の反映とUndoは各ツールが担当します。

工程4-7-7で[`bdCtrlShpEditor`](bd_ctrl_shp_editor.md#4-7-7-bdctrlshpeditorへの導入)の
`MultiplierDrag`を`ValueDrag`に置き換えました。`AttributeRowSelection`を先に登録し、
クリックや縦ドラッグが確定したときだけ保留した押下を選択処理に渡します。
横ドラッグでは同じタブの対象行とコントローラーを開始時に決めます。
行の表示・有効状態や色見本は仮反映に追従し、選択対象の再登録は操作終了まで保留します。

- 左ボタンでは`Editor.begin_value_drag_edit()`で`ctrl_shp.ValueDragEdit`を作成します。
  数値は型と単位が一致する行の刻み幅を`preview_steps()`に渡します。
  Enumでは段数だけを渡し、属性ごとの定義順で移動します。Boolは`preview_bool()`を使います。
- 中ボタンでは引き続き`Editor.begin_scale_edit()`を使います。
  どちらの操作でもシーンの照会・仮反映・取消と1回のUndoへの確定はQtに依存しない`ctrl_shp`が担当します。

工程4-7-8で[`bdChannelBox`](bd_channel_box.md#工程4-7-四則演算入力と倍率編集)の
数値欄と一括入力欄にも四則演算入力を導入しました。`ChannelTableView`は入力開始時の対象と
操作元を保ち、確定時にSpinBoxと共通の`parse_arithmetic()`で演算子と数値を読み取ります。
`ChannelBoxController.apply_numeric_arithmetic()`は加減算だけを型・単位で絞り、
各行の`MayaArithmeticEdit`を`apply_plugs_values()`にまとめて渡します。
各プラグの評価値を使い、通常時間カーブ・Animation Layer・SDKの編集可否やUndoの処理を共有します。
工程4-7-9では`ChannelTableView`の選択処理を登録した後に`ValueDrag`を属性名へ取り付けます。
`ChannelBoxWidget`は押下時の対象行と表示単位のStepを渡し、`ChannelBoxController`が
操作中のBindingを保持します。`MayaPlugsDragEdit`は開始値から仮反映し、確定時だけ差分を
一括編集として記録します。時刻・選択変更やシーン保存の前には仮反映を取り消します。
正負反転のメニューでは表示時に対象の有無を調べ、実行時にも最新の値と制限を確認します。

#### 工程4-9の分担

[属性編集の高速化](bd_ctrl_shp_editor.md#工程4-9-属性編集の高速化)で検討する更新範囲です。
選択だけが変わったときは、登録や階層の確認を必要な範囲に絞ります。

| 変更 | tools側の更新方針 |
| --- | --- |
| 選択のみ | Mayaとツリーの選択順を合わせ、編集対象・代表・属性欄を更新する。検索中の対象やグループの部分選択を保つ。 |
| 改名・登録の増減・削除・復帰 | 登録と該当行を照合し、必要な場合に階層と検索結果を更新する。 |
| シェイプの増減・付け替え | 該当する行の形状・色見本と監視を更新し、編集対象なら形状欄と属性欄にも反映する。 |
| 色の変更 | 該当行の色見本と、表示中の代表に関係するカラー欄を更新する。 |
| ネームスペース・シーンの切り替え | 対象リグと監視を含めて全体を更新する。 |

変更が重なった場合は、構成の変更を先に反映してから選択を解決します。
toolsは登録情報と表示の更新範囲を管理し、utilは属性行・Bindingの接続、シェイプの照会、
属性編集で共通に使える処理を担当します。bdChannelBoxでも共通部品の変更前後を比較します。

工程4-9-4では、Mayaの選択通知と改名・Undo／Redoなどの通知を分け、同時に届いたら
全体更新を優先します。ツリーには前回表示した `Hierarchy.revision` を記録します。
リグの切り替え、Pythonからの登録・グループ編集、欠損した登録の同名ノードへの付け替えでも
この印が変わるため、選択通知だけが届いた場合も必要に応じて全行を照合できます。
ツリーからMayaに選択を反映した場合、指定した内容と順序がそのまま保たれていれば
同じ通知で再度更新しません。別のコールバックが選び直した場合は最後の選択に合わせます。

`Editor.controller_query()` は現在のリグの登録を一度照合し、`ControllerQuery` を返します。
ツリーの行・Maya選択・形状欄・変更可否の表示で同じ登録を使います。
工程4-9-5では、この照会が直近の短名の並びに対応する `bd_util.maya.ctrl_shp.ShapeQuery` を
1つだけ保持します。`ControllerQuery.shape_states()` で現在の形状を表示し、
同じ短名を同じ順に渡した `preview_shape()` は、調査済みの親と子を使って候補を判定します。
ツリーに追加した行と編集対象が異なる場合は別に調べます。

工程5-16-2では、この `ControllerQuery` の中で削除・置換の保護判定と
`deform_states()` がシェイプ単位で直接接続を共有します。フォーカスの対象を
本体がある親に絞るときも、直前の `ShapeQuery` から配線の照会結果を引き継ぎます。
変形パネルには表示する役割の設定だけを渡し、照会オブジェクトを保持させません。
編集の確定後やMayaからの配線変更通知では、`EditorDeformInputs.states()` で取り直します。

この照会は1回の同期処理で使い切り、次の通知には持ち越しません。
`Editor.shape_states()` と `Editor.preview_shape()` は単独で呼ぶたびに最新の状態を調べます。
Mayaへの選択の書き戻しでも再照合し、シェイプの変更時には実体、ロック、入力接続などを
改めて確認します。

工程4-9-6では、一括入力とドラッグで使う通常版 Cube と末端属性を `bd_util.maya.ctrl_shp` が
解決します。ドラッグ中に本体とプラグを保持する範囲は1操作に限り、確定時は対象と値を再検証します。
tools は引き続き登録済みの編集対象と属性行を決め、ツリーの更新を管理します。
`TreeAppearance` は色見本の変更通知を受けた際、単独属性なら名前の取得を省きます。
`drawOverride` などの複合属性と子属性は名前を確認し、RGB 全体・成分単位の変更を反映します。

工程4-9-7では `ShapeAttributes` がグループの展開状態と代表の方式から接続する行を決めます。
工程4-9-7-1では Fin・Part・Wide の先頭で代表のチェック状態を読み、OFF のグループの
詳細行を隠します。工程4-9-7-2では、表示が必要になった時点で方式を読み、後続の行の
接続を決めます。Part が閉じているか OFF の場合は `partType`、Draw Override が閉じている
場合は `overrideRGBColors` も接続しません。

`drawStyle` は定義順で手前の Template にも影響するため、描画タブでは最初に接続します。
Draw を閉じても Template が開いていれば `rateTmp` と `invertTmp` が描画方式に追従します。
両方を閉じると `drawStyle` の監視も解除します。属性行がすべて未作成でも代表と選択を保持し、
閉じたままのグループ初期化や、代表を変更した後の再展開に使います。

初表示で属性行を定義順に挿入し、Shift選択でもこの順を使います。非表示になる行は未確定入力を
取り消し、Binding を破棄して行を残します。再表示時は現在の本体のパスでプラグを解決し、
`MayaAttributeRow.try_set_binding()` で再利用できる行を付け替え、最新の単位・入力可否・Stepを
反映します。閉じたグループの初期化では属性定義を使い、先頭行が未作成でも代表の本体の
`MObjectHandle` と選択順で実行直前の対象変更を検出します。

**工程4-9-7-2の監視範囲**　tools 側で属性行の表示と、表示判定に必要な監視を分けます。
代表の設定とグループの展開状態に応じて次の3通りを使い分けます。

| 状態 | 行の表示 | 属性の監視 | 例 |
| --- | --- | --- | --- |
| 入力欄または現在値を見せる | あり | あり | 展開したFinの `fin` |
| 別の行の表示判定に使う | なし | あり | Templateのみ展開したときの `drawStyle` |
| 表示にも判定にも使わない | なし | なし | `part` がOFFのときの `partType` と詳細行 |

**工程4-9-7-3の判断**　非アクティブなタブの監視をすべて解除すると、外部変更時の再読込は
減りますが、同じ選択で再訪するたびに接続を作り直す必要があります。Maya 2025～2027では
いずれも接続を維持した方がタブの往復が速いため、解除案は計測とテストに限定しました。
本体の入力先の再検証、ツリーの監視、util の Binding は変更していません。

#### 工程4-10の分担

[追加調査](bd_ctrl_shp_editor.md#工程4-10-属性編集の追加調査と高速化)では、計測と改善を分けます。
toolsの検証用プロセスでMayaの選択通知からQtの表示更新までを追い、共通部品の処理時間と
ツールごとの処理時間を区別します。計測用の監視や処理の差し替えは検証区間で終了します。

| 担当 | 改善を検討する範囲 |
| --- | --- |
| bdChannelBox | 選択同期、基準ノードの決定、表示する属性の収集と行の更新 |
| bdCtrlShpEditor | 登録・選択順の照合、代表と編集対象の決定、形状・候補・ツリーの更新範囲 |
| bakedanuki-util | 選択したノードの名前・実体・経路の取得、汎用の属性行、Binding、Mayaの監視、シェイプの照会、共通のドラッグ処理 |

情報を共有する場合は、保持する側で有効期間と破棄の契機を明確にします。
同一更新内で共有する情報と、選択変更後も有効性を保証できる情報を区別します。
画面表示に使った情報だけで編集の可否を決めず、UIとPython APIのどちらからも実行時に最新の対象を検証します。
共有範囲を広げる案は、[監視・無効化の負荷を含めて比較](testing.md#工程4-10の検証計画)してから採否を決めます。

#### 工程4-11の分担

[ラダーの導入](bd_ctrl_shp_editor.md#工程4-11-ドラッグ編集中のstepと感度の切り替え)では、
1回のドラッグに対する編集対象と開始値を固定し、段の切り替えを同じ操作の中で扱います。

| 担当 | 担当範囲 |
| --- | --- |
| `bd_util.py.value_ladder`（4-11-1で実装） | 開始時のStepから候補を生成し、行ごとの段、累積増減量、共通倍率をMaya・Qtに依存せず計算 |
| `bd_util.ui.ValueLadder`（4-11-2、4-12-7） | 名前欄の左に候補を固定し、選択段とカーソルの高さを描画する。画面端で補正した位置と段高から縦移動量を求める |
| `bd_util.ui.ValueDragInfo`（4-11-3、4-12-8） | カーソルの下に操作元の現在値と累積増減量または適用倍率を表示。文字幅に合わせて拡縮し、作業領域の端で位置を補正 |
| `bd_util.ui.ValueDrag`（4-11-3、4-12-8追加） | ラダー使用時の方向ロック、静止による解除、Shiftの扱い、段の切り替え、小窓の表示と再利用 |
| `bd_util.maya.ui.MayaAttributeRow.begin_step_ladder()`（4-11-4で実装） | 操作元のStep欄でラダーの有無を決め、各行の表示単位と刻みから加算候補を用意 |
| `bd_util.maya.ui.MayaAttributeRow.begin_multiplier_ladder()`（4-11-5で実装） | 操作元にStep欄がある場合に、角度も含めて共通の感度3段を有効化 |
| bdCtrlShpEditor | 形状・描画・カラーの対象行と単位を決め、`ValueDragEdit` と `ValueScaleEdit` で各本体に仮反映 |
| bdChannelBox | 値編集モードの対象行と単位を決め、`MayaPlugsDragEdit` を通じて複数ノードに仮反映 |

両ツールとも `ValueDrag` が開始時に名前欄の左端を `ValueLadder.begin()` へ渡します。
ラダー使用中は共通部品が方向をロックします。縦移動中は値の変更を通知せず、横移動中は段を固定します。
0.2秒静止すると方向の強調を解除します。ツール側での追加のMaya照会やUndoの区切りは発生しません。
候補一覧は開始画面に残し、情報窓だけをカーソルに追従させます。両小窓の背景だけを半透明にし、
重なる場合も位置を変えず情報窓を手前に表示します。横移動だけでは候補一覧を
描き直しません。段の変更だけでMayaに書き込んだり、Stepの個人設定を更新したりしません。

bdCtrlShpEditorの加算では `started` の受信中に同じ型・単位の対象を操作元が先頭になるように並べ、
行選択の順序は保ちます。`begin_step_ladder()` が `set_step_ladders()` で今回の操作に
各行の候補を登録します。操作元にStep欄がなければ従来の `steps_changed` と `preview_steps()` を使います。

加算ラダーでは `deltas_changed` で受け取った各行の累積増減量を表示単位からCubeの公開単位に戻し、
`ValueDragEdit.preview_deltas()` で全本体に仮反映します。操作元のBindingの更新後に代表の開始値との差を
`set_applied_delta()` に渡すため、下限やロックを反映した表示にMayaの追加照会は不要です。

乗算では単位やStep欄の有無を問わず、選択中の数値行から編集可能な対象を決定します。
`ValueScaleEdit` の共通範囲を `ValueDrag.set_factor_range()` で指定し、操作元の
`begin_multiplier_ladder()` を呼びます。ラダーの有無にかかわらず `factor_changed` が
通知する倍率と表示倍率には同じ制限が掛かり、`ValueScaleEdit.preview()` が各開始値に適用します。

bdChannelBoxの値編集モードでは、`ChannelBoxController` がドラッグ開始時に一括編集用の
Bindingを解決します。加算では `value_drag_step_keys()` が操作元を先頭に編集可能な行だけを返し、
`ChannelBoxWidget` はこの順で `begin_step_ladder()` に対象を渡します。ロックで対象外の行が
あっても各行の増減量とBindingの対応を保ち、画面上の選択順は変えません。

`preview_value_drag_deltas()` は `deltas_changed` で受け取った表示単位の累積増減量を
公開単位に換算し、`MayaPlugsDragEdit.preview_deltas()` に渡します。同期済みの操作元の
Bindingから求めた実際の増減量を `set_applied_delta()` へ返します。乗算では共通倍率の範囲を
`set_factor_range()` で指定して `begin_multiplier_ladder()` を呼び、従来の `preview_factor()`
で仮反映します。どちらも段の切り替えを含め、確定か取消まで同じ一括編集用のBindingを使います。

従来の「通算Step数×開始時のStep」では途中の切り替えを表せないため、
加算は各区間の増減量を行ごとに合計し、乗算は区間の倍率を掛け合わせます。
実値への適用、範囲制限、外部変更の検出、確定と取消は各編集処理に集約します。
移動中にノードや属性を再解決せず、保持した対象での検査と確定前の再検証を維持します。

#### 工程4-12の分担

[工程4-12-1](bd_ctrl_shp_editor.md#4-12-1-属性編集エリアの固定幅)では、`bd_util.ui.STANDARD_ATTRIBUTE_EDITOR_WIDTH`
をEditorの `QTabWidget` の固定幅と、bdChannelBoxのWindow・`DockOptions.minimum_width` に共用します。
Editorの `QHBoxLayout` では左側だけに伸縮分を割り当て、リストの最小幅は内容から決めます。
旧 `splitter` の登録を外し、保存済みの分割位置を読み書きしません。他の個人設定は保持します。

後続の[属性編集UIの調整](bd_ctrl_shp_editor.md#工程4-12-属性編集uiの調整)を含む分担は次のとおりです。

| 担当 | 責務 |
| --- | --- |
| utilのUI部品 | 標準幅340論理px、`CollapsibleGroup` の見出し、複合数値入力のTab移動、ドラッグの方向と開始欄の判定、ラダーと情報窓の描画・配置 |
| utilの設定管理 | 共通の真偽値と個別の3状態の保存・復元、実際に適用する値の決定、変更通知、共通のメニュー構成 |
| 両ツール | メニューと属性行への反映、通知の購読・解除、表示行の順序と選択の保持、入力先の決定、編集可能な対象の選別と確定・取消 |
| bdCtrlShpEditor | 固定幅のタブと伸縮するリストの配置、表示タブでの色・上書き・モード・表示タイプの一括編集 |
| bdChannelBox | ドックの最小幅、通常の値欄と一時的な一括入力欄をまたぐ選択・入力の制御 |

工程4-12-3で `bd_util.maya.ui.create_unfocused_wheel_settings()` を追加しました。
工程4-12-4では両画面の `wheel_menu` に `bd_util.ui.UnfocusedWheelMenu` を使い、
保存先に `bd_ctrl_shp_editor/preferences/main` と `bd_channel_box/preferences/main` を指定します。
共通設定のチェックには `settings.common_enabled`、個別の3択には `settings.override` を使います。
個別指定が `None` の場合だけ共通設定を参照します。

初期表示と、後から作る行には `settings.enabled` の実効値を使います。共通メニューが
`settings.changed` を受け、実効値が変わったときだけ `enabled_changed` を両画面それぞれの
入力欄へ送ります。閉じるときは `wheel_menu.dispose()` で接続を解除します。
旧ホイール設定の `QAction` は `UiStateManager` に登録せず、Stepなどの個人設定は保持します。

工程4-12-6-1では、`ShapeAttributes` と `ChannelTableView` が `focusNextPrevChild()` から
表示順の行を `MayaAttributeRow.focus_adjacent()` に渡します。折りたたみや絞り込みの後も
非表示・無効な入力を除外し、戻り値の欄までスクロールします。Qtの生成順による移動では、
後から生成した行や並べ替えて再利用した行が表示順に並ばず、Maya本体でBool欄を飛ばすためです。
移動先がない場合と表示ロックモードでは親の処理を使用します。

bdChannelBoxの一時的な一括入力欄は表の上に重ねた文字欄です。キーで確定するときは、
入力元の値欄を記憶し、入力開始時の対象へ一度だけ適用してから、元の値欄にフォーカスを戻します。
Enterでは属性選択を維持し、Tab／Shift＋Tabでは通常の値欄と同じ経路で隣の主入力欄へ進み、
属性選択と範囲選択の起点を移動先に揃えます。マウス等によるフォーカス移動では戻しません。

`FieldSelectionDrag` が入力欄の縦の範囲選択と横の文字選択を区別します。
縦に決まると `MayaAttributeRow.discard_pending_input()` で開始欄の下書きを破棄します。
bdCtrlShpEditorは `AttributeRowSelection` に表示中の入力欄を渡し、タブごとに選択を管理します。
bdChannelBoxは `ChannelTableView` で属性名と同じ行順・絞り込みを使います。
一時入力欄は独立して監視し、縦の選択中は未確定の文字を消して次の入力先を更新します。
Maya本体で内部文字欄のPython参照が無効になっても入力元を判定できるよう、数値欄は親のSpinBoxで識別します。

範囲選択中の文字の強調には `bd_util.ui.FieldTextSelection` を使います。
bdCtrlShpEditorは `AttributeRowSelection` に同じ列の対象を返す関数を渡し、bdChannelBoxは
一覧の選択行と入力列から対象を決めます。操作元だけがフォーカスを持ち、一時入力欄を開くときは
フォーカスが移る前に監視を引き継ぎます。カーソルが同じ行にある間は範囲を作り直さず、
演算式の入力中も選択への追加・除外があった欄だけを更新します。
Enterで確定すると、`FieldTextSelection.committed` を受けて通常入力の対象を再判定し、
確定後の表示文字を全選択します。bdChannelBoxの数値の一時入力欄では、入力欄からの
範囲選択に限り、Enterで元の値欄に戻った時点で選択表示を復元します。
文字選択には表示中の部品と取得済みの属性情報を使い、Mayaへの追加照会は行いません。

属性名からの加算・乗算は従来の
`ValueDrag` が担当します。表示タブの入力時に `ShapeAttributes.linked_settings()` が
表示タイプには上書きの有効化だけを、色には有効化とカラーモードを指定します。
色番号とRGBAの演算対象に上書きやモードを含めず、`Editor` を経て `bd_util.maya.ctrl_shp` に
`linked_values` として別に渡します。utilが本体ごとに編集可否を検証し、色と設定の仮反映・取消・
確定をまとめます。UIの更新、Undo／Redo、スクリプトによる単独の属性指定では有効状態やモードを変更しません。

#### 第5段階の分担

[変形とフォーカス範囲](bd_ctrl_shp_editor.md#第5段階-変形とフォーカス範囲)の分担です。
UIで選んだ操作は、スクリプトからも同じ編集インスタンスに対して実行できます。

| 担当 | 責務 |
| --- | --- |
| util のネイティブノードとコマンド | 通常版の性能を維持し、変形版の本体とフォーカスに共通の変形入力を提供。フォーカスの境界と調整用の線を更新し、要求時にCubeの変形前の境界を返す |
| `bd_util.maya.ctrl_shp` | 親を可変長引数で受け、役割別の照会、事前確認、追加属性の保護、切断・置換・再接続、初期化、範囲取得、変形設定のコピーを実行。複数件を1操作として復旧・Undo |
| `bd_util.ui`・`bd_util.maya.ui` | 検索可能な候補欄と状態表示、ノードの指定・取得、属性とインデックスの選択。取得待ちや確定・取消を通知 |
| `Editor` | 登録名・グループから対象を解決し、役割ごとに保持する変形入力をコピー元とコピー先に指定。事前確認と実行に同じ復元条件を渡し、成功した親だけ実体と役割ごとに一時情報を更新 |
| ウィンドウ | タブの表示、選択同期の一時停止と再開、コピーなどの操作の受付を担当。本体とフォーカスで同じ変形編集UIを共用 |

工程5-5では `Editor.set_shape()` の `deformable` を省略または `None` にすると
各親の変形状態を維持します。`True`／`False` を明示したときだけ全対象を指定の状態に揃えます。
`Editor.set_deformable()` は既存の役割だけを対象にします。

- `Editor.capture_settings()` は実際の設定を登録短名で返します。
  `Editor.deform_inputs()` が返す `EditorDeformInputs` は、操作のたびに登録名や
  グループを再解決します。接続操作と方式の退避は役割別の `ctrl_shp.DeformInputs` が担います。
- `ShapeMemory` は通常版に切り替える前に全タイプの変形入力を取得し、成功後に親と
  通常版シェイプの実体に対応付けます。Undoで戻せる実体の記録は残し、同名の別ノードには
  引き継ぎません。接続元も同時に置換するときは、置換が確定した新旧の対応を使います。
- 変形版に戻すときは `ctrl_shp` の作成・置換コマンドに現在の親のフルパスで変形設定を渡し、
  通常版で編集した値と配線を1回で復元します。復元後は `remember_restored()` で
  欠損した入力を候補として記録します。シーンの再編集やUndo履歴の追加は行いません。

工程5-6の[変形タブ](bd_ctrl_shp_editor.md#工程5-6-本体の変形可能状態の切り替え)は
既存の3つの属性パネルとは別に管理します。代表の本体に応じてタブを隠す際は、
選択していたタブを記録し、自動切り替えによる照会の重複を防ぎます。
本体の変形タブがアクティブなときだけ `ControllerQuery.preview_deformable()` から
形状欄と同じ `ShapeQuery` を使って置換可否を判定します。明示的なクリックで
`Editor.set_deformable()` を呼び、実行後は除外や失敗も含めて本体から表示を更新します。
本体の属性パネルと `Editor.get_values()` は両版で共通の属性（Cubeは78項目、Circleは68項目）を扱い、
変形入力は独立して管理します。

工程5-10の `DeformPanel` は本体またはフォーカスの `EditorDeformInputs` と登録名を受け取り、
`states()` で変形タイプ、接続方式、実際の配線、手動切断後の候補をまとめて読み取ります。
本体の変形タブとフォーカスタブの変形グループに1つずつ配置します。
`DeformRow` は代表の接続元を `NodePicker` と
`AttributePicker` に表示し、全対象の接続有無を `StatusIndicator` で示します。
接続元が異なっていても全件が接続済みなら接続中です。複数成分へのノード指定は
`set_sources()` にまとめ、シーン上の変更を1回のUndoで戻せるようにします。

表示の同期では接続を変更しません。次の選択を取得する間はツリーへの選択同期を止め、
別の登録済みコントローラーを接続元に選んでも操作開始時の編集対象を維持します。
次の通常選択から同期を再開します。タブを離れると取得待ちを取り消し、
変形版、表示中の入力に関わる単位変換ノードと再接続候補の監視を解除します。

工程5-11の[フォーカス操作](bd_ctrl_shp_editor.md#工程5-11-フォーカスの作成削除先頭配置と設定復元)は
`Editor.set_focus()` と `Editor.move_focus_first()` に分けています。
`ControllerQuery` は同じ `ShapeQuery` から作成・削除・先頭移動を事前確認します。
実行時はutilの `bdEditCtrlShpFocus` が再検証し、1操作を1回のUndoにまとめます。

- `ShapeMemory` は全件の切断前にフォーカスの実体と設定を取得します。削除に成功した親だけ
  退避記録を更新し、削除のUndo／Redoに連動して以前の記録と切り替えます。
- 再作成時は親の実体から現在のフルパスを求め、設定と削除前のフォーカスの対応をutilへ渡します。
  同時に復元するフォーカス間の変形入力には新しい実体を使います。通常版で退避中の変形設定と
  手動切断した候補は独立して管理します。管理外の配線は削除のUndoでのみ復旧します。
- 既存のフォーカスは明示的な移動時だけ先頭に配置します。工程5-12のフォーカスタブからも
  同じAPIを呼び出します。

工程5-12の[フォーカスタブ](bd_ctrl_shp_editor.md#フォーカスタブ)では `FocusTab` が
本体のある親を選択順に抽出し、フォーカスの有無を表示します。全対象に1つずつある場合だけ、
調整枠の表示とAxis・Offset・変形のグループを表示します。

- `ShapeAttributes` でAxis・Offsetの8属性を扱い、枠の表示は `showShape` 専用のチェックで切り替えます。
  本体と同名の属性は、`Editor` の照会・編集・ドラッグ開始時に `role="focus"` を渡して区別します。
  `Editor.get_values()` は通常版・変形版ともにこの9属性を返し、変形入力は含めません。
- `DeformableCheck` と `DeformPanel` は、本体側と同じ操作でフォーカスの版と入力を変更します。
  変形グループを折りたたむと、接続元の取得待ちと変形入力の監視を解除します。
  再展開時は `Editor.deform_inputs(role="focus")` からフォーカスの変形設定を読み直します。
- アクティブな間は追加属性や `showShape` の変更、子の並べ替えを監視し、削除可否・枠の表示・
  順序の注意を更新します。タブを離れると属性行と接続欄を含め、フォーカス用の監視を解除します。

工程5-13では、`FocusTab` から以下の2つの操作を個別に実行できます。
選択や表示の更新だけで本体の境界を計算したり、変形設定を同期したりすることはありません。

- [範囲取得](bd_ctrl_shp_editor.md#変形前の範囲を取得する)では、「取得」を押したときだけ
  `Editor.fit_focus()` が対象の親と取得方法を `ctrl_shp.fit_focus()` に渡します。`bdUtilNodes.mll` の
  `bdCtrlShpBaseBounds` が、通常版・変形版の全32形状の静的な描画形状から変形前のローカル境界を
  cm単位で返します。utilは既存のフォーカスの軸に合わせて6面の距離を計算し、全て編集可能な親だけを
  まとめて更新します。変更・据え置き・除外とその理由は `AttributeEditResult` で返します。
- [変形設定のコピー](bd_ctrl_shp_editor.md#本体の変形設定をコピー)では、
  `Editor.copy_deformation_to_focus()` がフォーカス側の `DeformInputs.copy_from_main()` に
  本体側の `DeformInputs` を渡します。両方が変形版の親について、全タイプの配線と方式、
  手動切断後の候補を親ごとに複製します。入力内の接続方式の混在やロック、循環を全件の変更前に
  確認します。実際の編集と一時情報は同じUndoで復元し、一時情報だけの変更は履歴に残しません。

工程5-14の[`None`とOFFを経由した復元](bd_ctrl_shp_editor.md#工程5-14-noneとoffを経由した復元)では、
`ShapeMemory` が親ごとに削除時の本体の設定とフォーカスの有無を保持します。

- `None` は両役割をまとめて対象とします。フォーカスを明示的にOFFにしていた親では、
  本体の再作成後もフォーカスの設定を退避したままにし、ONにした時点で参照します。
  形状欄の削除可否は、どちらのシェイプに対する追加属性の作成・改名・削除にも追従します。
- utilが全接続を切断してから削除します。再作成では本体とフォーカスを揃えてから変形入力を戻し、
  複数の親をまたぐ配線でも、同時に再作成する旧実体と新実体の対応を使います。
  管理外の配線は警告し、削除をUndoした場合だけ戻します。
- 削除と再作成をそれぞれ1回のUndoにまとめます。削除のUndo／Redoで退避情報も切り替え、
  過去の `None` から再作成した場合はその時点の設定を使います。

工程5-15の[総合確認](testing.md#工程5-15-総合確認と性能比較)では、UIと単独のEditorで
同じ2件を編集し、操作ごとにノード構成、値、配線、Undo／Redoの単位を照合します。
計測では、削除・置換に備えた直接接続の確認と、表示に必要な変形設定の取得を分けます。

選択変更時は同じ更新内のシェイプ照会結果を共有します。形状欄では `None` の可否を判定するため、
選択した本体とフォーカス全件の直接接続を確認します。変形設定をまとめて読み出すのは、
選択した役割の変形編集欄を表示するときです。本体の属性行は同一選択で一度開いたタブの
Bindingを再利用します。代表が変わると非表示タブの接続は外れます。フォーカスと変形編集欄の
監視は、同じ選択でもタブを離れた時点で解除します。

[工程5-16](bd_ctrl_shp_editor.md#工程5-16-安定性の向上と高速化)では、toolsが選択通知から
各タブの表示更新までを測り、utilがシェイプの照会・置換とネイティブノードの評価・描画を
調べます。接続情報の共有は、同じ選択更新で同じ状態を参照する処理に絞って検討します。
選択後に外部から属性や配線が変わっても、実行時の保護判定と復元には最新の状態を使います。

[工程5-17](bd_ctrl_shp_editor.md#工程5-17-シェイプ置換時の警告条件の整理)では、
`ShapeMemory` が通常版への置換で一時保持する変形入力を、旧シェイプの実体ごとに
utilへ渡します。utilは切断前の配線と照合し、退避済みの入力に限って警告を省きます。
Editorは置換に成功した分だけを新しい実体に対応付けます。

#### 第6段階の分担

[形状の拡充](bd_ctrl_shp_editor.md#第6段階-形状の拡充)では、既存の属性構成で表現できる
形状をutil側の定義と配布物の追加だけで扱えるようにします。

- **util**　`bd_util.maya.ctrl_shp` が形状名、通常版・変形版の対応、属性グループと
  互換性、作成・置換・削除、設定と接続の復元を担当します。変形前の境界の取得は
  ネイティブコマンドも拡張します。[工程6-2](bd_ctrl_shp_editor.md#工程6-2-全形状の定義と設定の照会)で
  形状名定数、`ShapeName`、全形状の属性定義と本体設定 `MainSettings` を提供しました。
  [工程6-3](bd_ctrl_shp_editor.md#工程6-3-cubeとcircleの形状間の置換)ではCubeとCircleの相互置換に対応しました。
  [工程6-4](bd_ctrl_shp_editor.md#工程6-4-異なる形状間の設定の引き継ぎと一時保持)では
  `MainValueMemory` が末端属性を比較し、設定を適用する値と次の退避情報に分けます。
  [工程6-5](bd_ctrl_shp_editor.md#工程6-5-異なる形状の属性照会一括編集)では
  `get_controller_values()` と一括編集が形状別の属性定義を共有します。親のフルパスは
  Editor側で登録短名に対応付けます。編集時の検証は同じノード型で共有し、ドラッグ中は
  開始時のプラグと定義を再利用します。
  [工程6-7](bd_ctrl_shp_editor.md#工程6-7-形状タイプの検索と変更可否の一括判定)では
  `editable_shape_names()` が作成可能な形状の順序を、`ShapeQuery.preview_shapes()` が
  削除を含む全候補の判定を提供します。表示更新をまたいで判定を持ち越しません。
  アイコン画像とパスもutil側で提供し、EditorやQtの起動を必要としないPython APIを保ちます。
- **Editor**　`ShapeMemory` が親と本体の `MObjectHandle` の組で退避情報を管理します。
  置換中だけ親のフルパスでutilと受け渡し、置換できた本体に記録を結び付けます。
  Undo／Redoで再び有効になる実体の記録も残します。`None` で削除した場合は削除時の
  本体設定と一緒に退避し、履歴を破棄した後でも別の形状で再作成できます。
  [工程6-10](bd_ctrl_shp_editor.md#工程6-10-全32形状の編集)では、Scale 専用の軸カラーを
  使用中も、本体が持てない入力とタイプを退避します。復帰時は `with_scale_from()` で
  現在の Scale と合わせ、切断済みの成分を古い配線で上書きしません。
- **UI**　形状タイプは `SearchableComboBox` で検索し、`ControllerQuery.preview_shapes()`
  で候補を有効化します。確定時は検索前の行番号を形状名へ変換し、`Editor.set_shape()` に渡します。
  工程6-12のアイコン一覧にも同じ候補順、選択状態、変更可否と確定処理を使います。
  行からの初期化には末端名、見出しからの初期化には区画名を渡し、対象ごとの展開はutilが行います。
  指定した形状に存在しない属性は `AttributeTarget.applies` を使って警告から除きます。
  共通の事前確認は選択更新内で共有し、実行時は最新のシーンで判定します。
  [工程6-8](bd_ctrl_shp_editor.md#工程6-8-形状ごとの属性編集uiの切り替え)では、
  `editable_main()` で代表の本体を判定し、タブの表示と変形・フォーカスの対象判定に使います。
  `ShapeAttributes` は `attribute_group_names()` から全形状の見出しを起動時に登録し、
  代表にある区画だけを表示・一括開閉の対象にします。入力欄は表示が必要になったときだけ作ります。
  代表の変更時は共通行を新しい属性パスに接続します。代表にない行は監視・配置・範囲選択から外し、
  同じ属性を再表示するときに再利用します。Stepの保存には末端名と単位から共通キーを求め、
  従来のCubeの属性には既存の保存パスを使います。
  旧シェイプの入力欄が無効になると、QtはTabを押したときと同じ `focusNextPrevChild()` を呼びます。
  無効になった欄からは属性パネルにフォーカスを移し、後続の入力欄を次々に辿ることを防ぎます。
  有効な欄でのTab・Shift＋Tabは従来どおり属性の表示順に従います。

#### 工程6-15と6-16で予定する分担

[形状選択と表示](bd_ctrl_shp_editor.md#工程6-15-形状選択と表示操作性の改善)では、
utilの形状定義を一覧・カテゴリ・ツリーで共有します。

- `bd_util.maya.ctrl_shp` がカテゴリと表示順、表示タイプを含む本体設定を扱います。
  型ID順とUIの順序を分け、ツールは形状名で候補と設定を対応付けます。
- `bd_util.ui` の `SegmentedButtonGroup` は列数に応じた固定配置と排他選択を担当します。
  Editorはカテゴリの選択と形状の適用を別の操作として扱い、表示形式を個人設定に保存します。
  カテゴリを開く操作でシェイプの照会・置換を繰り返さず、既存の変更可否を再利用します。
- [コントローラーリスト](bd_ctrl_shp_editor.md#ツリーのアイコンと色見本)では、
  Editorがutilの配布画像を16pxに縮小して使い回します。形状アイコンと色見本を
  名前と同じ列の `DecorationRole` にまとめ、版を含む形状名をツールチップに移しました。
  形状名の長さに応じた列幅の再計算は不要です。
- ColorCornerCubeの両版で、utilがChannel Boxの区切りと`ctrl_shp.attribute_groups()`の順序を揃えます。
  Editorは共通の属性定義から[Corner](bd_ctrl_shp_editor.md#colorcornercubeの通常版と変形版)の表示と初期化対象を決めます。

[アイコン撮影環境](bd_ctrl_shp_editor.md#工程6-16-アイコン撮影環境の整備)の工程6-16-2以降では、
共通部品とツール固有の操作を次のように分担します。

- **utilのUI基盤**　`ModelEditorWidget` が埋め込みビューの生成、表示設定、画像取得と破棄を担当します。
  `ToolMenuBar` は、開発用アクションの有無に応じて[開発メニュー](bd_ctrl_shp_editor.md#開発メニューと起動方法)
  と表示切り替え項目を管理します。Mayaの年版ごとに共通設定を保存し、起動中の全ツールは追跡しません。
- **bdCtrlShpEditor**　自身のメニューバーに撮影ツールの起動アクションを登録します。
  撮影ツールのモジュールは起動アクションの実行時に読み込みます。通常起動時には配布画像を使い、
  調整用ビューやカメラを作りません。PNGの更新通知を受けたら該当形状の
  通常版・変形版のアイコンだけを作り直します。
- **bdCtrlShpIconEditor**　メニューとスクリプトから同じ `show()` を呼び、
  `MayaWindowController` で1つの独立したウィンドウを管理します。
  配置の保存先は `bd_ctrl_shp_icon_editor/main` です。ウィンドウは専用の
  `ModelEditorWidget` を所有し、シーンの `|persp` を共有します。
  [撮影対象](bd_ctrl_shp_editor.md#撮影条件の取得元)は `NodePicker` で指定し、
  utilの `icon_capture.resolve_source()` で確定した本体だけを追跡します。
  型名は実際の本体から、撮影条件は `settings_from_camera()` で取得します。
  カメラ・本体・親階層の属性変更をまとめ、`capture_preview()` で撮影した1枚から
  [3サイズの比較表示](bd_ctrl_shp_editor.md#構図の調整と完成見本)を作ります。
  ビュー直下の1行では撮影中の形状名を優先します。進捗の表示中も最新の見本の
  角度やエラーを保持し、終了時に表示します。
  [撮影設定と撮影](bd_ctrl_shp_editor.md#撮影ツールの操作エリア)には共通の
  `CollapsibleGroup` を使い、各 `toggle_action` を `bd_ctrl_shp_icon_editor/preferences`
  に登録します。`MayaUiStateTracker.for_window()` で表示後に復元し、閉じるときに保存します。
  開閉は見本の更新やファイル操作の可否に影響しません。
  クリップボードには `IconCaptureSettings.to_json()` のテキストをそのまま渡します。
  共有されたJSONと保存済みの設定のどちらも同じ形状であることと撮影できることを確認し、
  utilの `icon_capture.apply_settings()` に本体とカメラの同時編集、Undo／Redoを委ねます。
  [撮影設定の保存](bd_ctrl_shp_editor.md#撮影設定の保存とアイコンの更新)は、対象の変更時、
  再撮影の開始・終了時、Pythonからの `refresh_preview()` 呼び出し時に
  `icon_capture.development_root()` で利用可否を確認します。ボタンを押した時点で本体とカメラを
  読み直し、見本と一致する条件を `icon_capture.save_settings()` に渡します。
  再撮影は `icon_capture.publish_command()` から得た引数を `QProcess` に直接渡します。
  生成中の対象は起動時に固定し、正常終了かつ終了コード0の場合だけ成功を通知します。
  プロセスはQtアプリケーションの子として管理し、専用のオブジェクト名で検索します。
  画面を閉じると通知を解除し、再表示・開発リロード後は処理中の二重起動を防ぎます。
  成否の通知を出すのは起動元の画面だけです。画像の更新は撮影画面を閉じた後でも届きます。
- **配布画像の更新**　`PublishJob` は生成に成功した時点で、現在の
  `bd_tools._shared.ctrl_shp_icons.icon_updates` を取得します。開発リロードで再生成した
  画面にも同じ経路で通知できます。対象のPNGを `QImage` で1回読み込み、64px四方であることを
  確認して、形状名と画像を両画面に渡します。ツール同士で相手のウィンドウを検索、起動しません。
  形状一覧とカテゴリは同じボタンを使い、ツリーは登録時に控えた本体の型で対象行を判定します。
  通常版の画像を更新し、変形版は次に必要なときに識別マークを重ねます。両画面の終了時に
  通知の接続を解除します。他形状のキャッシュやQt全体の画像キャッシュは消去しません。
- **utilの撮影処理**　形状別のパス解決と開発環境の照合、設定の検証と保存、
  正投影での撮影・画像加工を担当します。保存済みJSONから配布PNGを作る処理は
  既存の生成スクリプトに集約します。utilから個別ツールを呼び出しません。

#### 仕切り線の共通化

`bd_util.ui` の `HorizontalSeparator` と `VerticalSeparator` をレイアウト内の仕切り線に
使います。どちらも `qt.QFrame` の標準の外観を保ち、向きごとにutil側の
`bd_util/ui/separator.py` で共通の見た目を調整できます。

tools側の横線はbdChannelBoxのヘッダー、bdChildCompensatedSetとbdRotationPreservingPoseの
対象欄、bdCtrlShpIconEditorの比較欄と設定欄の計5本です。util側の文字列付きメニュー見出しも
同じ横線を使います。標準メニューの区切り、ラダーの段境界、挿入位置の線、`QSplitter` は対象外です。

#### アイコンの描画設定の分担

工程6-16-5-7で、utilの撮影条件に `drawStyle` を追加しました。utilが本体からの取得・検証、
JSON化、復元と画像生成を担当します。toolsはこの条件で見本の再利用を判定します。
描画タブから切り替えた場合も同じ処理で見本と配布用PNGに反映できます。

[工程6-16-5-8の検証](testing.md#工程6-16-5-8-draw-widthの検証)を受け、工程6-16-5-9では
[線幅の選択と表示](bd_ctrl_shp_editor.md#撮影設定と描画の追加計画)をtools、投影寸法の計算と
撮影時の換算をutilが担当します。本体復元用の `attributes.drawWidth`（px）と画像生成用の
`lineWidthRatio` を区別します。後者があるときだけ「ビューポートに合わせる」と判断します。

- toolsは本体・親階層・`persp` とそのカメラシェイプの属性変更を監視します。対象を切り替える
  ときは旧対象のコールバックを外します。埋め込みビューのリサイズはイベントフィルターで検知し、
  終了時はパネルの破棄前に外します。連続した変更は250msのタイマーでまとめます。
- Lineで「ビューポートに合わせる」のときだけ、撮影用カメラに切り替える前の調整パネルを
  `settings_from_camera(..., panel=...)` に渡して割合を求めます。コピー・保存時は更新待ちでも
  その場で取得します。自動調整とFillでは追加計測を省き、構図が同じなら見本を再利用します。
- 設定の読み込みは既存の事前撮影と本体・カメラの一括Undoを維持します。適用後に比率を
  照合し、保存時と異なる場合は現在の比率で見本を更新します。保存時の画像に現在の撮影条件を
  結び付けると再撮影を誤って省くため、`_last` は実際に表示した見本と揃えます。

#### 工程6-17 Mayaの別プロセス実行

起動・監視・終了はQtに依存しない `bd_util.maya.process` に集約しています。
詳細な引数と実行例はutilの `docs/maya/process.md` にあります。

| 指定方法 | 同期実行 | 非同期実行 | 受け渡し |
| --- | --- | --- | --- |
| Pythonコード | `run_maya` | `start_maya` | コード文字列 |
| Pythonファイル全体 | `run_maya_script` | `start_maya_script` | ファイルパスと `sys.argv` 用の文字列 |
| ファイル内の関数 | `run_maya_function` | `start_maya_function` | ファイルパス、関数名、位置引数、`kwargs` |
| 関数オブジェクト | `run_maya_function` | `start_maya_function` | 別のMayaでimportできるモジュール直下の関数、位置引数、`kwargs` |

関数オブジェクトはモジュール名と修飾名から実行先で解決します。関数の引数と戻り値は
JSONで渡し、例外のメッセージとトレースバックも取得します。同期実行と非同期の `wait()` は
同じ結果型を返し、IDEから `success`、`return_value`、ログ、経過時間、終了状態を辿れるようにします。
非同期では実行中の確認とキャンセルも行えます。UIのメインスレッドで終了待ちは行いません。

既定は起動中と同じインストール先のMaya、`batch=True`、`visible=False`、`isolated=True` です。
実行ファイル、シーン、プロジェクト、環境変数、制限時間を指定できます。
複数シーンの処理は渡した関数内で行えます。進捗管理や再開の専用APIは保留します。

toolsの `QProcess` が `mayapy.exe` で生成コマンドを呼び、コマンド内の
`run_maya_function()` が別のMayaで撮影を行います。処理待ちは生成コマンド内で完結します。
撮影には `batch=False`、`visible=False`、`isolated=True` を指定します。撮影可能なビューの準備、
対象形状の検証、画像加工、配布先への反映はアイコン生成側に残します。ツール側は
非同期の完了通知、二重起動の防止と表示更新を引き続き担当します。

#### 工程6-18から6-21の分担

[追加の開発計画](roadmap.md#bdctrlshpeditorの開発計画)では、属性の判定・計算・設定適用を
UIを開かずに実行できるようにします。各工程の担当を以下に示します。

| 工程 | bakedanuki-util | bakedanuki-tools |
| --- | --- | --- |
| [6-18](bd_ctrl_shp_editor.md#工程6-18-uiの整理と属性グループの改善) | 形状カテゴリ、共通の見出しと `SectionGroup`、親 joint の属性定義と編集、描画と一致する有効条件の判定 | タブと属性行の配置、選択中の代表に応じた監視、親 joint と本体の編集先の切り替え |
| [6-18-8](bd_ctrl_shp_editor.md#工程6-18-8-属性編集時の初回読み込みの高速化) | 連動値と属性名の検証、グループ初期化時の属性の遅延展開、全形状の互換性確認 | 表示・形状タブの操作結果と Undo／Redo の確認、初回と繰り返しの応答の比較 |
| [6-19](bd_ctrl_shp_editor.md#工程6-19-offsetのマッチ機能) | 本体・フォーカスの座標変換、各軸のOffset計算、編集可否の判定と一括適用 | `NodePicker` の配置、編集対象と指定ノードの区別、選択した属性の絞り込み |
| [6-20](bd_ctrl_shp_editor.md#工程6-20-透明度の移行検証) | Maya標準の挙動調査、ネイティブ描画の試作と比較、採用時の定義・設定更新 | 採否に合わせて表示する属性、編集時の連動、置換と再作成を確認 |
| [6-21](bd_ctrl_shp_editor.md#工程6-21-シェイプ設定のコピーとペースト) | 設定の取得とJSON変換、互換性と接続元の解決、適用処理、閉じずに複数項目を選べる汎用メニュー | OSのクリップボードとの受け渡し、メニュー・ショートカット・個人設定、貼り付け範囲の指定 |

工程6-18-2で util に追加した `SectionGroup` は `CollapsibleGroup` と見出しの描画を共有します。
工程6-18-3で Editor は各区画の `content_widget` に属性行を配置し、
`create_context_menu()` を拡張して区画ごとの初期化を追加しました。
初期化の範囲は Color が非表示分を含む6項目、Display が1項目です。
親の Draw Override は `overrideEnabled` を含む8項目をまとめて初期化し、展開状態も親だけに保存します。

工程6-18-4では同名の属性を役割と組み合わせて識別します。`drawStyle` の操作先は
「表示」タブの Joint で `role="joint"`、「描画」タブで `role="main"` です。
親の値は本体の設定に含めず、`bdEditCtrlShpAttributes` の `-joint` 指定で親を編集します。
Display Type と Joint の Draw Style をまとめてドラッグした場合は、役割ごとに処理を分け、
両方の変更を1回の Undo にまとめます。

工程6-18-5では、形状タブの `LineConditions` が `ctrl_shp.line_condition_attributes()` で
開いている補助線の判定に必要な属性名を取得します。監視が必要な場合に限り、代表の本体に
`MNodeMessage` のコールバックを1件登録します。関連する属性の変更通知をタイマーでまとめ、
`ctrl_shp.line_is_effective()` で有効状態が変わった場合だけ、選択やドラッグの対象を更新します。
条件を決める Wide や Transform が閉じていても、その入力行の Binding を作らず判定できます。
補助線を閉じるとその区画の監視を止め、閉じた見出しにカーソルを合わせたときや初期化メニューを
使うときは最新の状態を照会します。形状タブを離れたときは補助線用の監視と保留中の更新を解除します。

表示タブでは `overrideDisplayType` の既存の Binding を使います。代表が同じままタブに戻ったときも
表示中の区画の条件を再確認します。入力を無効にするときは、未確定の入力を破棄して対象の行を
属性選択と一括編集から外します。シーンの値とグループの開閉状態は維持します。

工程6-18-6では、`FocusTab` が作る取得欄を `ShapeAttributes` の Offset の先頭に置き、
遅延生成する属性行のレイアウトと分けています。変形タブと共通の `PanelChoice` が
未フォーカス時のホイール設定を受け取ります。`UiStateManager.register_combo_box()` に
`focus_fit_mode` を登録し、方式の識別子（`shape`・`center`・`contain`）を個人設定に保存します。
設定がない場合や未知の識別子の場合は先頭の `shape` が選ばれます。

コピーでは既存の `Editor.capture_settings()` を起点に、別プロセスでも解決できる情報を渡します。
Mayaの実体ハンドルやウィジェットには依存させません。工程6-21で扱うのは1件のシェイプ設定で、
[撮影条件のJSON](bd_ctrl_shp_editor.md#撮影設定の共有と再撮影)や、後続工程のリスト構成・継承情報とは
用途を分けます。形状の設定を検証・適用する処理は、将来のファイル入出力でも再利用する方針です。

## UI Lifecycle

UI 基盤は `bd_util.ui` と `bd_util.maya.ui` を利用します。

- Qt class は `bd_util.ui.qt` 経由で使用する。
- Qt標準のウィジェットに対応する共通クラスが`bd_util.ui`にあれば、原則としてそちらを使う。
  例えば、項目を枠でまとめるときは`GroupBox`、ツリーには`TreeWidget`を使う。
  複数のツールで揃えたい外観や操作は、共通クラスに実装する。
- 通常 Window は `MayaWindowController` で重複表示を防ぐ。
- dockable UI は `MayaDockableWindowController` と固定 `control_id` を使用する。
- `settings_path` はツール名を先頭にした固定 path にする。
  例: `bd_child_compensated_set/main`。
- Maya callback は Window owner に関連付ける。
- import 時には UI を表示せず、明示的な `show()` で表示する。
- reload 前には controller、workspaceControl、callback を完全に破棄する。

`bd_tools`のMaya Moduleは、専用の`scripts/userSetup.py`を持ちます。
interactive起動時だけ`maya.utils.executeDeferred()`へメニュー登録を予約し、
`bd_util.maya.ui.register_menu_item()`で`bakedanuki > tools`に`bdChannelBox`、
「移動・回転をセット（子を維持）」、
「回転をセット（姿勢を維持）」をこの順に追加します。各ツール本体はクリックされるまで
読み込みません。上部メニューには毎回importして引数なしの公開`show()`を呼ぶ
MEL文字列を`source_type="mel"`で登録し、既存の配置と
選択タブ・設定先を尊重します。登録のownerは`bd_tools`、
categoryは`tools`とし、将来のrig・physicsは別owner/categoryで同じ`bakedanuki`を共有します。
メニューのMaya UI構築と他ownerを保つ解除処理はutilが所有します。
rootと各categoryはMaya標準の`tearOff=True`で作成し、切り離し側も同じ項目を操作します。
切り離しWindowの同期と終了はMayaへ任せ、最後の項目を解除して元メニューを削除すると閉じます。
画像は各ツールpackageの`icon/<package名>.png`に置き、各`icon/__init__.py`が
`MENU: Final[Path]`で実配置から絶対pathを解決します。パス解決は共通の
`bd_util.py.path.resolve_relative_path(__file__, 画像名)`を利用し、util側へ集約します。
メニュー定義は登録時にこの定数を読み込み、utilの`register_menu_item(icon_path=...)`へ
渡します。`import bd_tools`だけではutilを読み込みませんが、画像定数の取得にはutilを
利用します。親packageは`icon`と軽量な型定義を読み込み、
既存の公開関数・Window classは`__getattr__()`で初回の属性参照時に読み込みます。
型検査時は公開型を明示し、`__all__`と`__dir__()`で公開入口を保持します。
画像pathや属性候補の取得ではUI本体をimportしません。画像の読込み検証とMayaへの設定はutilが
担当し、画像不備では警告して画像なしの項目を登録します。
MayaのShelf転送はコマンドと言語をそのまま引き継ぎ、標準マーキングメニューにも
同じMEL文字列を使用できます。コマンドはprivateな補助関数やメニューのUI pathを
参照せず、メニュー未登録時やtoolsのreload後も公開APIを現在のmoduleから取得します。
具体的なコマンドは[起動コマンド一覧](../README.md#shelf-とマーキングメニュー)を参照してください。
toolsのreload前には所有項目を解除し、reload後にMELコマンドで再登録します。
起動時のdeferred処理だけがutilの共有設定を読み、OFFなら登録をスキップします。
明示的な`install_menu()`と開発reload時の復元は設定の影響を受けません。

各 module が保持する controller の `dispose()` を package の
`register_reload_disposer()` へ登録し、古い UI と callback を残したまま code を
reload しないようにします。

## Public API

利用者や `bd_rig` が直接触る API では次を重視します。

- 明示的な型注釈と `__all__`
- Pylance / Pyright のドットアクセス補完
- 小さく意図が読める入口
- import だけでは scene や UI を変更しないこと
- scene mutation の実行単位と undo 境界が明確であること

公開 API を追加した場合は `tests/typecheck` に contract を追加し、実行時のテストと IDE の
補完品質を別々に確認します。

bdChannelBoxを利用側から開く場合は`bd_tools.bd_channel_box.show()`を使います。
別ツールの実装で必要になる属性列挙や一括編集は、bdChannelBoxのcontrollerを経由せず
utilを直接利用します。[画面寸法の定数](bd_channel_box.md#見た目の調整箇所)はtoolsとutilの内部で管理します。

複数属性への値入力は、toolsのcontrollerが各行の対象と入力値を決め、utilの
`MayaFloatValueEdit` / `MayaFloatOffsetEdit` / `MayaBoolValueEdit` /
`MayaEnumValueEdit` / `MayaStringValueEdit`へまとめます。
`apply_plugs_values()`が全件の事前検証、書込み失敗時の復旧、1回のUndoを所有します。
数値直接入力は各行の表示単位で換算し、「表示ノードの値に揃える」は各属性の
表示ノードの未丸め値を使います。
上下操作は操作元Stepによる表示増減量を各数値の現在値へ加え、Slider・bool・enum・stringは互換属性を
操作後の値へ揃えます。Sliderの連続入力は`MayaEditSession`で1回のUndoへまとめます。
Step欄の入力はtoolsが選択を解釈し、同欄を持つ各Viewへ同じ表示stepを設定します。
属性pathと数値種別ごとの非初期値はutilの`FloatStepProfile`へ集約し、既存の
preferences用`UiStateManager`からWindow再生成とMaya再起動をまたいで保存します。
各Viewの増減方式は維持し、属性path・型ごとのProfileを対象ごとに更新します。
Step欄のない選択行は除外し、sceneとMaya Undo履歴は変更しません。

Copy / Pasteでは、メニュー構成、基準node、選択属性、表示状態による貼付けpathの選別を
toolsが所有します。型・単位・enum定義を保持する`MayaScalarValueTransfer`、値のsnapshot、
JSONのversion・size検証、OS clipboard、全対象の事前検証と一括適用はutilが所有します。
別ツールで値転送が必要な場合も、bdChannelBoxのcontrollerを再利用せずutilの公開APIを使います。

一覧を参照するコードは`widget.table_view`を使います。`scroll_area`は同じ
`ChannelTableView`への参照として残しますが、`QScrollArea.widget()`の代わりに`viewport()`を使います。
`row_widgets`と既存Viewの`editor`は維持します。`ChannelRow` / `ChannelStateRow`の
`target_names`は対応ノード名を保持し、選択属性のメニューが操作先を再解決するために使います。

enumも同じ責務分担です。実定義の取得と比較用の値型はutilの`read_enum_definition()`と
`EnumDefinition`を使用します。controllerが代表と定義の一致する対象を選び、
`MayaEnumPlugsBinding`へ渡します。混在・Undo・定義変更時の入力停止はutil、
除外理由の表示と、ノードの選択し直しによる対象の再選別はtoolsが担当します。

表示・ロック状態はutilの`MayaChannelStateBinding`を使用します。状態の読取り、
複数対象の混在と操作可否、外部変更の監視、表示・ロックごとの一括操作、
Maya標準Undoへの登録はutilが所有します。値入力不可でもロック解除や表示変更を
操作できるよう、値用Bindingと状態用Bindingの可否判定を分離します。
toolsは値編集／表示・ロックのモード、基準属性の表示状態による5種類の標準フィルターと
ノード型別のカスタムフィルター、モードごとの選択保持、非表示属性を含む編集対象の選別、
状態RadioButton・ロックCheckBoxの配置を所有します。属性名の省略表示はutilの共通ラベルを使います。
フィルターは両モードへ適用し、後続ノードとの対応付けは表示状態で除外しません。
表示フラグの通知時はQtの次のイベントで再評価し、状態の一括操作中にBindingを破棄しません。
状態編集ではenum値を変更しないため、enum定義の一致による対象除外を行いません。
この判定は値編集モードの状態メニューにも適用します。複数選択した属性の状態操作は、
各行の基準に対する制約を判定したうえで操作可能なplugを集約し、utilの状態Bindingへ渡します。
標準Channel Boxの選択状態や`channelBoxCommand`には依存しません。

なぞり操作の座標・通過順・中断判定はutilの`RadioButtonSweep`と`CheckBoxSweep`の
内部共通処理、一操作のUndo管理は`MayaEditSession`が担当します。
チェックボックスは押下時に適用値を固定し、登録した入力先へ明示的に渡します。
toolsはラジオボタンとlockの対象登録、lock入力とBindingの接続、共有セッションを
各行へ渡す接続を所有します。なぞり中はフィルターによる行の再構築だけを保留し、
選択・scene・属性構成の変更やWindow終了では操作を終了して既存の破棄処理へ進みます。
