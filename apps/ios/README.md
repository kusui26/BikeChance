# apps/ios — BikeChance（iPhone）

地図（ポートの現在値と、到着時刻の確率）・ポートの画面（いまの台数・これから 3 時間の予測・
ふだんの傾向）・行程チェック（行き先は検索か地図で選ぶ）・お気に入り・データについて（クレジット）の
5 つの画面。**`/v1` だけを叩く**（CLAUDE.md §2 の 3）。
実測値には観測時刻を、予測値には予測時刻を添える（CLAUDE.md §2 の 7。まだ欠けている画面は
W6 プランの所見 196 と PR J）。

## 構成

| 場所 | 中身 | どう検証するか |
|---|---|---|
| `BikeChanceCore/` | **Swift Package。純粋ロジックと `/v1` の型。** UIKit / SwiftUI / MapKit に依存しない | `swift test`（シミュレータ不要） |
| `BikeChance/` | SwiftUI の画面（`Map`・シート・クレジット・予測の棒・傾向の色の表） | `xcodebuild build` とシミュレータ |
| `BikeChance.xcodeproj` | アプリのターゲット 1 つだけ。**同期グループ**なので、ファイルを足しても `.pbxproj` を触らない | — |

**判断の入るものはすべて `BikeChanceCore` に置く。** 画面側は表示だけを持つ。状態機械
（`StationsModel`）もパッケージ側にあり、`swift test` で全分岐を通してある。

## 動かす

```bash
# 純粋ロジックのテスト（いちばん速い。ここが本体）
cd apps/ios/BikeChanceCore && swift test

# 書式（Xcode 同梱の swift-format。追加のツールは要らない）
cd apps/ios
xcrun swift-format lint --parallel --recursive --configuration .swift-format \
  BikeChanceCore/Sources BikeChanceCore/Tests BikeChance

# アプリのビルド
xcodebuild -project BikeChance.xcodeproj -scheme BikeChance \
  -destination 'platform=iOS Simulator,name=iPhone 17 Pro' build

# シミュレータで動かす
xcrun simctl boot "iPhone 17 Pro"
xcrun simctl install booted "$(xcodebuild -project BikeChance.xcodeproj -scheme BikeChance \
  -destination 'platform=iOS Simulator,name=iPhone 17 Pro' -showBuildSettings 2>/dev/null \
  | awk -F' = ' '/ BUILT_PRODUCTS_DIR/{d=$2} / FULL_PRODUCT_NAME/{n=$2} END{print d"/"n}')"
xcrun simctl launch booted app.bikechance.BikeChance
```

接続先は既定で本番の `/v1`。開発中はスキームの環境変数 `BIKECHANCE_API_BASE_URL` で
差し替えられる（**Info.plist には置かない**。配布物に開発用の設定を混ぜないため）。

## `/v1` の使い方で守っていること

| 約束 | なぜ | どこ |
|---|---|---|
| **`Authorization` を付けない** | 付けると CDN のキャッシュが効かない（開発プラン §8.3） | `V1Client` |
| **矩形を 0.01 度の格子に丸めてから送る** | 細かい位置を送らない（CLAUDE.md §5）。近い要求が同じ URL になりキャッシュが効く。**丸めた範囲は「おおよその位置」としてプライバシーラベルに申告する**（Vercel のログに最長 30 日残るため。開発プランの D-43） | `Bbox.quantized()` |
| **位置の許可は、現在地のボタンを押したときにだけ求める** | 起動時には求めない（許可が無くても使える。開発プラン §9.2）。システムの `MapUserLocationButton` は自分では許可を求めず、未決定のまま回り続けた（W6 プランの所見 224）。断られていたら設定への案内を出し、許可の印（`UserAnnotation`）は許されているときだけ出す | `LocationButtonAction`（Core）・`LocationAuthorizer`・`MapScreen.locationButton` |
| **現在地へは、現在地が届いてから動かす** | 押したら（許したら）`requestLocation()` で 1 度だけ取り、届いた座標へいつもの縮尺で動かす。**`.userLocation(fallback:)` は使わない**——地図が現在地をまだ知らないうちに置くと代わりの位置に留まり、あとで分かっても動かない（許可した直後・起動直後。W7 プランの所見 226） | `LocationCentering`（Core）・`LocationAuthorizer`・`MapScreen.center(on:)` |
| **丸めた後の長辺が 0.08 度を超えたら問い合わせない** | サーバーはそれより広い矩形に、ポートではなく格子のセル（`aggregation: cell`）を返す。**同じ値をサーバーと iOS の両方の検査が書く**（W6 の契約 41）。**比べるのは格子の数**——度の引き算は端数でずれる（139.84 − 139.76 ＝ 0.0800000000000125。W6 プランの所見 205） | `Bbox.requestMaxSpanDegrees`・`isRequestable` |
| **応答の粒度を先に読む** | セル応答には `stations` が無い。そのまま読むと失敗の帯になっていた（W6 プランの所見 194）。**`aggregation` が無い（古い）応答はポート、知らない値はポートとして読まない** | `StationsAggregation`・`V1Error.aggregated` |
| **「多すぎる」「セルが返った」は失敗ではなく案内** | 地図を拡大すれば解決する。エラーとして出さない | `StationsModel.State.needsZoom` |
| **表示は 300 マーカーまで、中心に近い順** | 描画の負荷（開発プラン §9.1）。ID 順で捨てると再描画のたびに違うポートが消える | `MarkerSelection` |
| **同じ場所（1 m 以内）のポートは 1 つの印にまとめ、灰色に数を出す。押すと系統の一覧** | 2 つの系統が同じ座標に立つ所が 25 か所あり、印を重ねると下の系統に地図から辿り着けなかった（W7 プランの所見 232）。**色はどれか 1 つの色にしない**——HELLO の自転車は HELLO にしか返せず、同じ場所でも確率は大きく違う（例：ドコモ 99%・HELLO 5%）。一覧の点は 1 つずつ出したときの色で、文字はふつうの色（緑の強調色で塗ると、どの行も「ほぼ大丈夫」に見える）。**表示上限（300）は印の数で数える**。選ぶと一覧を閉じきってから詳細へ進む（W8-11） | `MarkerGrouping`・`MarkerChoice`（Core）・`MarkerChooser` |
| **未観測は `—`。0 と区別する** | `-1`（未観測）は 0 台とは違う（データ辞書 §2 の (3)） | `StationDetail.unknownValue`（`StationDetailScreen`） |
| **鮮度が切れた値は「現在値」として出さない** | ODPT ガイドライン 2.1、CLAUDE.md §2 の 8。灰色にして観測時刻を添える | `Freshness` |
| **地図の時計と取り直しは、ポートの詳細を開いているあいだも止めない** | 詳細は地図の時計（30 秒）と最新の行を借りている。**`.task` を地図そのものに付けると、詳細を開いて覆われるたびに取り消され、戻るたびに始め直す**——「N 分前の観測」が進まず、鮮度を超えた台数を現在値として出し続けた（W7 プランの所見 233） | `MapScreen`（2 つの `.task` は `NavigationStack` の外側） |
| **クレジットを常時出す** | CC BY 4.0 と ODPT ガイドライン 3.1。文言は `/v1/meta` から取り、アプリに焼き込まない。**データを出す画面から見えること**で確かめる——お気に入りはシートで開き、地図の下の 1 行が隠れるので、シートにも行の応答の前置きと `attribution` を出し、「データについて」へ行けるようにする（W7-08、W6 プランの所見 219）。行き先を選ぶ画面もシートなので、下に同じ 1 行を出す（D-58） | `CreditFooter` / `CreditLabel` / `CreditsScreen` / `FavoritesCredits`（`FavoritesScreen`） |
| **取れなくてもクレジットを出す** | 表示義務は通信に依存しない。最後に取れた `/v1/meta` をバイトのまま取っておき、**サーバーが作った時刻つきで**出す（W6 の契約 42）。**起動時に 1 度取って取っておく**ので、「データについて」を 1 度も開かずに通信できなくなった端末でも空にならない（中身はアプリに 1 つ。W7-08）。「いつの内容か」はファイルの日時から作らない（読むとプライバシーマニフェストに理由の申告が要る） | `CreditsModel`・`FileMetaCache`・`BikeChanceApp` |
| **予測値には予測時刻、実測値には観測時刻を添える** | CLAUDE.md §2 の 7（W6 の契約 43）。文言は 1 か所で作る | `ForecastDisplay.basisText`・`StationCurrent.currentLine` |
| **ポートの画面は「いま → これから 3 時間 → ふだん」の順。台数は小さく、確率は大きく** | 見出しだけで、実測・予測・過去の割合の違いが分かる。台数を上に置いても、無彩色の小さな字にして、確率が主であることを崩さない（D-06・D-58） | `StationDetailScreen`・`NowCard`・`ForecastCard` |
| **予測は、予測のある時刻ごとの数字つきの棒で出す。線でつながない** | 曲線は補間していない生の 10 点で、水平の境目では森と B3 が切り替わって段が立つ（W7 プラン §10.2 の 7・§10.3）。線にすると段が「動き」に見えるので、棒のない時刻は予測していないと添える。**高さは 0〜100% に固定**（自動にすると 5% の差が崖に見える）。過ぎた到着の棒は出さない。**棒の下の時刻は、幅に収まるいちばん大きい字にする**（iPhone SE に 10 本並ぶと触れ合う）。XXL 以上の字では、同じ中身を一覧で出す | `ForecastTimeline`（Core）・`ForecastBars`・`ForecastRows` |
| **大きな字が何の話をしているかを、取り違えさせない** | はじめは地図で選んだ到着（ピンと同じ値。点線で位置を示す）、選んでいなければいちばん近い棒。棒を押すとその時刻の話になり、もう一度押すと戻る。予測が新しくなって棒の時刻がずれたら、いちばん近い棒に移る。**大きな字（地図の行）と棒（詳細の応答）で基の観測が違えば、両方の時刻を書く** | `ForecastOutlook`（Core） |
| **いまの台数と予測が食い違って見えるとき、「台数が変わりました」と言うのは本当に変わったときだけ** | 予測の基の観測より後に台数が変わったかを `last_changed_at` で見る。変わっていないのに 0 台と 75% が並ぶのは「着く頃には戻る」という予測そのもの。台数があるほうは、50% を切ったときだけ食い違いに数える——1 台で 55% は自然な予測（D-58。12/22 の測りは `docs/261222_PLAN_UI_UX.md` の付録 A） | `ForecastOutlook.changedNote` |
| **ポートの画面は、開いているあいだ 5 分ごとに取り直す** | 予測は 5 分ごとに新しくなる。取り直さないと「数分で新しい予測に変わります」が本当にならない。地図の行に新しい予測が届いたとき・台数が変わって食い違ったときは、すぐ取り直す。**それでも古い予測が返ったら（CDN は 1 つ前の応答を最大 3 分返す）、追いつくまで 60 秒ごと**。背面にいるあいだは取りに行かない | `StationDetailModel.keepFresh`・`StationDetailScreen` |
| **直近 24 時間（`recent`）は読まない** | 画面から外した（D-58）。**サーバーは返し続ける**——版 1.0 のアプリには必須の欄で、無いと応答ごと読めない | `StationDetailResponse` |
| **公式アプリへの行き先と名前は、サーバーに決めさせる** | アプリに URL を焼き付けると、事業者が変えるたびに審査が要る（ドコモ・バイクシェアは 2026-11-24 に NOLL に変わった）。**https の行き先だけを開き**、知らない種類（`target`）でも行は出す。**この欄の形が違っても、応答ごと捨てない**——行だけを出さない。返さないサーバーでも、ほかの欄は同じに出る（D-60） | `OfficialApp`・`OfficialAppRow`（Core）・`OfficialAppLink` |
| **行き先を選ぶ画面は、いちばん上に検索の欄、その下に地図** | **iOS 26 の `.searchable` は検索の欄を画面の下の端に置く**ので、自前の欄を `.safeAreaInset(edge: .top)` に置く。上に説明だけの行を置かない——入力の欄に見えて押された（D-58）。行き先が無い行程チェックは、開いたらすぐこの画面を出す | `DestinationPicker`・`PlaceSearchField`・`TripCheckScreen` |
| **行き先に出すのは、出発と同じ事業者のポートだけ。ピンの色は「いま返せるか」だけ** | 行程は 1 つの系統で完結する（W4-21）。出発ポートは黒い札にして、選べなくする。**確率は塗らない**——着く時刻は選んだポートまでの所要で決まるので、選ぶ前に 1 つの時刻で塗ると、遠いポートの色が別の時刻の話になる | `DestinationModel`・`ReturnNow`（Core） |
| **選んだポートを、黙って入れ替えない** | 検索したらいちばん近いポートを選んでおくが、人が選んだものは上書きしない。**近いポートの一覧は検索した場所のまわりで 1 度だけ決め、地図を動かしても変えない**。地図で一覧に無いポートを選んだら、一覧の先頭に足す。決めるのは「このポートに返す」だけ | `DestinationModel`（Core）・`DestinationPanel` |
| **候補が無い理由を分けて言う** | まだ探している・見つからない・つながらない、の 3 つ。前は打つたびに「見つかりませんでした。」が一瞬出て、つながらないときも同じ文だった | `PlaceCompleter`・`PlaceSuggestions` |
| **行き先を決めたら、欄を押し直すまで、文字が変わっても候補を開かない** | 日本語の変換中に候補を選ぶと、そのあとで「変換の確定」が届いて欄の文字が変わる。文字が変わったことだけを見て開くと、選んだ直後に候補の一覧がまた地図を覆う | `SearchDraft`（Core） |
| **行き先の地図は、下の欄が伸びても動かさない。選んだピンが欄の陰なら、少しだけ寄せる** | 下の欄の高さを地図の安全域に入れると、ピンを押すたびに地図がずれ、押したピンが検索の欄に隠れた | `DestinationPicker.mapBottomInset`・`Bbox.centerToReveal`（Core） |
| **ふだんの傾向は「予測」と書かず、版の日付を添える** | 過去 4 週の統計で、いまの台数を見ない（開発プランの D-47、W9-06）。見出しは「ふだんの傾向」、注記に版の日付と「予測ではありません」。**色の段と丸めは地図と同じ**（読み方を 1 つにする）。**出せない時間は灰色**（0% と読ませない）、今日の過ぎた時間は薄く。**時刻は JST で数える**（端末の時間帯で読み替えると別の時間の色になる）。`trend` の無い応答（W9 の PR B より前のサーバー）も読め、欄は「まだ出せません」。**字が大きいときは日付の欄を広げ、アクセシビリティの大きな字では日付をマスの上に置く**（左のままだと 1 字ずつ折り返す）。読み上げは行ごとに、帯ごとの時間の範囲を言う | `TrendHeatmap`（Core）・`TrendHeatmapView` |

## 契約テスト

`BikeChanceCore/Tests/BikeChanceCoreTests/Fixtures/` は **本番の `/v1` が実際に返した応答**
（書き換えない）。サーバー側のスキーマを変えたらここが落ちて気づける。

- `stations*.json`（5 つ。2026-09-09〜13。下の名前の付いたものを除く）… `/v1/stations` のポート応答。**`aggregation` を足す前**の形
- `stations_aggregation.json`（2026-09-27）… ポート応答（`aggregation: station`）。**前置きを足す前**の形
- `stations_preface.json`（2026-10-14）… いまのポート応答（`139.76,35.68,139.77,35.69`、9 ポート）。**クレジットの前置き `attribution_preface` つき**（W6 の PR J）
- `stations_unbounded.json`（2026-10-22）… ポート応答（`139.62,35.47,139.64,35.49`、42 ポート）。**上限なしの印 `capacity_unbounded` つき**——横浜の HELLO の 20110・20111（宣言の容量 1000）だけが true（W7 の PR C、W7-05）
- `stations_cells.json`（2026-09-27）… **セル応答**（`139.76,35.67,139.85,35.70`、9 格子。`stations` が無い）
- `station_detail*.json`（2026-09-13。`_unbounded`・`_trend` を除く）… ポート詳細（予測の曲線あり・なし）。**`trend` を足す前**の形
- `station_detail_unbounded.json`（2026-10-22）… ポート詳細（ドコモの 4161。空き枠 32767・容量なし・`capacity_unbounded` true）
- `station_detail_trend.json`（2026-11-12）… いまのポート詳細（ドコモの 7569）。**ふだんの傾向 `trend` つき**——版は 11-11、今日から 7 日。土曜の行が丸ごと、日曜の 0〜4 時が null（データを集めている時間。W9 の PR B）
- `trip_check*.json`（2026-09-13。`_unbounded` を除く）… 行程チェック
- `trip_check_unbounded.json`（2026-10-22）… 行程チェック（HELLO の 13499 → 20110。到着と、代わりの候補の 20111 が `capacity_unbounded` true）
- `meta.json`（2026-09-09）… `/v1/meta`。**前置きと出典を足す前**の形（いまの iOS も読めることを確かめる）
- `meta_sources.json`（2026-10-14）… いまの `/v1/meta`（前置き `attribution_preface` と、ODPT 以外の出典 `sources` つき。W6 の PR J）
- `problem_*.json` … RFC 9457 のエラー

`Bbox` の丸めがサーバーと一致していることも、この応答の `bbox`（サーバーが返す実効矩形）と
突き合わせて確かめている。

## TestFlight に上げる（W6 の PR K）

配布に要る 2 つは、リポジトリに入っている。CI（`ios.yml`）が、ビルドした `.app` に
両方が入っていることを毎回確かめる。

| もの | どこ | 中身 |
|---|---|---|
| プライバシーマニフェスト | `BikeChance/PrivacyInfo.xcprivacy` | **追跡しない・集めるのは「おおよその位置」と「製品の操作」の 2 つ（どちらもユーザーに連結しない・目的はアプリの機能）・理由の要る API を使わない**（W6-33、W7-07、開発プランの D-43。製品の操作は 2026-11-08 に足した）。CI（`ios.yml`）が `.app` の中身を確かめる。同期グループなので、置くだけで `.app` の直下に入る。**UserDefaults を使い始めたら、理由 `CA92.1` を足す** |
| 暗号化の申告 | `project.pbxproj` の `INFOPLIST_KEY_ITSAppUsesNonExemptEncryption = NO` | 使う暗号は `URLSession` の HTTPS だけで、輸出規制の対象外。**これがあると、アップロードのたびに輸出コンプライアンスの質問票が出ない** |

### 最初に 1 回だけ（利用者の作業。W6 プラン §7.4）

1. **アイコン**：1024 × 1024 の PNG（透過なし）を Xcode の Assets の AppIcon に入れる
   （`Assets.xcassets/AppIcon.appiconset/` に置き、`Contents.json` の項目に `"filename"` を足すのと同じ）。
   **無いと、アップロードの検証で止まる**
2. **署名のチーム**：Xcode でターゲット BikeChance → Signing & Capabilities → Team を選ぶ
   （Automatically manage signing は入れたまま）。`project.pbxproj` に `DEVELOPMENT_TEAM` が
   書き込まれる。チーム ID は秘密ではない（配った `.app` の署名に載る）ので、コミットしてよい
3. **App Store Connect のアプリ**：Apps → ＋ → New App で、iOS・Bundle ID
   `app.bikechance.BikeChance` のアプリを作る。作っていなければ、最初のアップロードのときに
   Xcode が必要な情報を聞いて作る

### 毎回

**申請に出すビルドの `MARKETING_VERSION` は、App Store Connect の版と揃える**（いまは **1.2**。1.1 は
12/24 に公開済みで、1.1 のビルドは 1.2 の版に出せない。W11 プランの W11-08、開発プランの D-60）。

1. **メインの作業場所を最新の main に進める**：Xcode で開いているのは `~/Developer/BikeChance` の作業場所で、
   ほかの作業木ではない。そこで `git switch main` と `git pull --ff-only` を済ませてから開く
   （**2026-11-12 は 11/2 の main のままアーカイブし、新しい画面の無いビルドを上げて作り直した**）
2. **Xcode の版を見る**（Xcode → About Xcode）：いまは **27.3**（開発プランの D-59）。App Store の更新で
   上がっていたら、アーカイブの前に `ios.yml` の版も合わせて CI を通す（**2026-12-23 は Mac の Xcode だけが
   26.6 → 27.3 に上がり、CI を通ったコードがアーカイブで止まった**）
3. **Archive**：実行先を **Any iOS Device (arm64)** にして Product → Archive。
   終わると Organizer（Window → Organizer → Archives）に並ぶ。**Product メニューの「Archive」のすぐ下の
   「Xcode Cloud」を選ばない**——Xcode Cloud（Apple のクラウドのビルド）を始める道で、
   「Grant Access to Your Source Code」（GitHub への権限）の画面に進む（2026-10-22 の M5 で一度入った。使わない）
4. **確かめる**：Organizer に並んだ Archive の作成時刻が、手順 1 の後であること（古いコードのまま
   アーカイブしていないか）。任意で、Archive を右クリック（Control クリック）→ **Generate Privacy Report** で、
   集めるデータが**おおよその位置（Coarse Location）と製品の操作（Product Interaction）の 2 つ**（どちらも
   ユーザーに連結しない・トラッキングに使わない・目的はアプリの機能）であることを見る。App Store Connect の
   プライバシーの回答と同じ中身になる（W7-07、開発プランの D-43）。**Validate App** で、上げる前の自動の
   検証だけを先に通せる
5. **アップロード**：**Distribute App** → **App Store Connect** → Distribute。いまの Xcode では、以前の
   「TestFlight & App Store」がこの名前になっている（内部・外部のテストにも申請にも使えるビルド。2026-10-22 の M5）。
   この選択肢は**ビルド番号を Xcode が付け直す**ので、リポジトリの `CURRENT_PROJECT_VERSION`（1）を
   毎回上げなくてよい（同じバージョン `MARKETING_VERSION` の中で、アップロードごとに違う番号が要る）。
   チームの中だけで試し、App Store へは出さないと決めた回は **TestFlight Internal Only** を選ぶ
   （その回のビルドは申請に使えない）。**Apple Developer Program の使用許諾契約が更新されていると、署名の段で
   止まる**（ログは `403` の `PLA_NOT_ACCEPTED`、画面の表示は「No signing certificate "iOS Distribution"」）。
   developer.apple.com の Account で同意してから、Distribute をやり直す（2026-11-12）
6. **グループに足す**：処理が終わると（数分〜数十分）App Store Connect の TestFlight にビルドが出る。
   **Internal Testing の自分のグループの「ビルド」に、今日のビルドが「テスト中」で並んでいるかを見る**
   （2026-12-23 の 1.1 は自動で入った）。並んでいなければ、同じ所の「＋」から足す（2026-10-22 の M5 では
   自動配布に印を付けてあっても入らなかった）
7. **入れる**：iPhone の TestFlight アプリで「アップデート」（初めてなら「インストール」）→ 開く。
   TestFlight の版は、ホーム画面の名前の前にオレンジの点が付く

手順の元は Apple の「Distributing your app for beta testing and releases」。メニューや
選択肢の名前は、Xcode の版で変わることがある。

## まだ無いもの

Widget、**低ズームのセル表示**（いまはセルが返ったら拡大の案内を出すだけ。W6-30）、
位置情報の常時利用。申請に要るもののうち、アイコンの画像・署名のチーム・App Store Connect の
アプリは 2026-10-22 の M5 で済んだ（利用者）。App Store の掲載情報（名前・説明・スクリーンショット）と、
新しい版の出し方は `docs/app_store_listing.md`。
