# App Store の掲載情報（公開中：1.1、次の版：1.2）

## 0. この文書について

- **目的**：App Store Connect の版に入れる文と設定（W11 プランの W11-07。開発プラン §9.5）。**いまは 1.2 の分**（1.0 は 12/7、1.1 は 12/24 に公開済み。§4 の文は 1.2 に直した。前の版の記録は残してある）。**利用者が直して App Store Connect に入れる**。入れた後は、入れた文をこの文書に写して正にする
- **正の所在**：クレジット・免責・通知文の文言の正は `packages/shared/src/attribution.ts`（アプリ・Web・`/v1` と同じ文。下の説明文の「データについて」はそこから写した）。数字（水平・刻み・鮮度の切り・取得の間隔）の正は `packages/shared/src/constants.ts` と `/support`（`apps/web/lib/site/support.ts`）。**食い違ったらコードが正で、この文書を直す**
- **欄の上限**（2026-11-14 に Apple の App Store Connect ヘルプで確かめた）：名前 2〜30 字、サブタイトル 30 字、プロモーションテキスト 170 字（審査なしでいつでも直せる）、説明 4,000 字、**キーワード 100 バイト**（日本語は 1 字 3 バイト。**1 語 3 字以上**。自分の名前と会社名は検索に既に効くので入れない。**ほかのアプリや会社の名前は入れられない**）。下の数は `len()` と UTF-8 のバイト数で数えた
- **変更履歴**：**v0.12（2026-12-28）説明の誤りを 2 文直した**（1.0 から入っていた。利用者が 12/27 に決めた）：§4.2。①確率に添えているのは、予測を作った時刻ではなく、もとになった観測の時刻。②予測を出さなくなるのは一律 15 分ではなく、更新が滞ったと見なしたとき（HELLO CYCLING は約 16 分、NOLL は約 5 分）。サポートのページの同じ誤りは、12/25 に直してある（#281）。**v0.11（2026-12-25）1.2 の画像を撮り、「休」の 1 行を足した**：§4.6 の 2 枚（12/25 17:45）、§4.5 のメモと §4.7 の文（ふだんの傾向の表で、年末年始とお盆の日を「祝」ではなく「休」と書く直しも 1.2 に入るため）。**v0.10（2026-12-24）1.2 の文を用意した**（開発プランの D-60。「予約・利用は公式アプリで」の行と、サービスの名前の NOLL）：§4.2 の説明の 3 か所、§4.5 の審査のメモ、§4.6 のスクリーンショット、§4.7 の新機能の文、§5.1 の出し方。**v0.9（2026-12-24）1.1 を公開した**（12/23 の夜に審査に出し、12/24 の朝に合格、12/24 12:13 ごろに公開。どれも利用者。審査の 12/28 と公開の 1/5〜1/8 の予定を前倒しした。開発プランの D-58）：地図の上の段の直し（#275）に合わせて、§4.5 のメモと §4.7 の文を 1 か所ずつ足し、§4.6 の 1 枚目を撮り直した。§5.1 に大型の枠の開き方、§6。**v0.8（2026-12-22）1.1 の文を用意した**（開発プランの D-58。画面を直した所に合わせた）：§4.2 の説明の 2 つの項、§4.5 の審査のメモ、§4.6 のスクリーンショット、§4.7 の新機能の文、§5.1 の出し方。**v0.7（2026-12-07）審査に合格・公開した**（12/6 に合格、12/7 23:48 に利用者が公開。§6）。**v0.6（2026-12-05）再提出した**（利用者）：§4.5 の英文のメモの 3 を画面の表示に合わせて直した（「したいこと」「到着」「お気に入り」「現在地へ移動」は読み上げ用の名前で、画面には出ない）。収録は起動から撮り直し、返信に添付した。§6。**v0.5（2026-11-30）審査から 2.1（情報が要る）が来た**（11/29 に利用者が受け取った。新しいアプリの申請に、実機の画面収録と 6 項目を求めるもの。不具合の指摘ではない）：§4.5 に英文のメモ（3,770 バイト）と収録の段取り、§6。再提出は利用者（11/30 の時点でまだ）。**v0.4（2026-11-27）審査に出した**（利用者。§4.6 を App Store Connect の新しい枠に合わせた：中型ディスプレイが必須・アルファ不可、「ヘッダと検索結果」は空。§4.4 に著作権の表記の確かめ方。§5・§6）。**v0.3（2026-11-26）スクリーンショットを推奨の 5 枚に決めた**（利用者、11/25。§4.6 にファイル名と入れる順、§6 に決めたこと）。**v0.2（2026-11-21）著作権の名義を本名に決めた**（利用者。名前はこの文書に書かない）。§4.6・§5 を W12 プラン（`docs/261120_week12_app_store_submission.md`）に合わせた（1.0 の PR は #213 で済み、`/support` は PR U、スクリーンショットは 11/24、審査に出すのは 11/26）。**v0.1（2026-11-14）下書き**。名前（説明つき）と版のリリース（承認の後に手動）を利用者が決めた

---

## 1. App 情報（日本語）

| 欄 | 案 | 数 |
|---|---|---|
| 名前 | `BikeChance – シェアサイクル予報` | 22 / 30 字 |
| サブタイトル | `着いたときに借りられる・返せる確率` | 17 / 30 字 |
| カテゴリ | 主：**ナビゲーション**、副：**旅行**（W11-07） | — |
| コンテンツの権利 | 第三者のコンテンツを**含む**（ODPT のポートの状況・Open-Meteo の天気。どちらも CC BY 4.0 で、表示と改変が許されている）→ 必要な権利を**持っている** | — |
| 年齢区分 | **4+**（質問票はすべて「なし」。利用者どうしのやり取り・Web の閲覧・位置の共有なし） | — |

- **名前**：**11/14 に説明つきの形に決めた**（利用者）。ホーム画面の名前（`BikeChance`）は変わらない。検索で「シェアサイクル」に当たる。**事業者の名前は名前・サブタイトルに入れない**（公式と取り違えられない。App Store の審査ガイドライン 2.3.7・5.2）

## 2. 価格と配信

- 価格：**無料**、App 内課金なし（W11-06、開発プランの D-13）
- 配信：**日本だけ**（対応しているポートが日本にしかない）

## 3. App のプライバシー

- **11/11 に利用者が回答して公開済み**：データを収集する → おおよその位置・製品の操作（どちらも App の機能のため、身元に結び付けない、トラッキングに使わない）。開発プランの D-43
- プライバシーポリシーの URL：`https://bike-chance.vercel.app/privacy`

## 4. 版の情報（1.2）

### 4.1 プロモーションテキスト（75 / 170 字。1.0 から変えない）

```text
ポートに着いたとき、自転車を借りられるか・返せるかを、降水確率のように確率で表示します。5 分先から 3 時間先まで、5 分ごとに作り直した予測です。
```

### 4.2 説明（1975 / 4,000 字。1.2 で直した）

```text
BikeChance は、シェアサイクルのポートに着いたとき、自転車を「借りられる確率」と、返す場所が空いていて「返せる確率」を、降水確率のように表示する iPhone アプリです。

いまの台数だけでは、着いたときに借りられるかは分かりません。BikeChance は、事業者が公開しているポートのデータを約 1 分ごとに集め、5 分ごとに、すべてのポートについて 5 分先から 3 時間先まで（10 の時点）の確率を作り直しています。

■ できること
・地図：到着する時刻（15 分後から 3 時間後まで）を選ぶと、その時刻に借りられる・返せる確率でポートを色分けします。「いま」を選ぶと、いまの台数で色分けします
・ポートの画面：いまの台数（観測した時刻つき）と、5 分先から 3 時間先までの確率を、時刻ごとの数字つきの棒で表示します。借りる・返すを切り替えられます
・ふだんの傾向：過去 4 週の観測から作った、曜日（平日・土曜・日曜と祝日）と時間ごとの借りやすさ・返しやすさ。いまの台数を見ていないので予測ではありませんが、来週までの予定を立てる目安になります
・行程チェック：行き先を検索するか地図から選び、出発の時刻を決めると、出発のポートで借りられる確率と、行き先のポートで返せる確率を並べて表示します。近くのほかのポートも、徒歩の距離つきで出します
・公式アプリへ：予約や利用に使う公式アプリへ、ポートの画面から進めます（HELLO CYCLING はそのポート、NOLL は App Store のページを開きます）
・お気に入り：よく使うポートを 20 か所まで登録できます。通信できないときは、最後に取得した値を、何分前の値かを添えて表示します
・文字の大きさの設定とダークモードに対応しています

■ 確率の読み方
「借りられる 80%」は、同じような状況が 10 回あれば、そのうち 8 回ほどは着いたときに自転車が 1 台以上ある、という意味です。返せる確率は、着いたときに返す場所が 1 つ以上空いている見込みです。必ず借りられる・返せることを約束するものではありません。表示は 5% 刻みで、99% までにしています。

台数には観測した時刻を、確率には、もとになった観測の時刻を添えています。事業者のデータは HELLO CYCLING が約 5 分ごと、NOLL（ドコモ・バイクシェア）が約 80 秒ごとに更新されるため、現地の台数とずれることがあります。データの更新が 10 分を超えて止まっているあいだに作った予測には「参考値」と添えます。更新が止まると（HELLO CYCLING は約 16 分、NOLL は約 5 分）、台数の代わりに「更新が滞っています」と出し、予測も出しません。

■ 対応している事業者
HELLO CYCLING と NOLL（ドコモ・バイクシェア）の、公共交通オープンデータセンターで公開されているポートに対応しています。ほかの事業者には対応していません。

■ ご注意
・本アプリは、各事業者の公式アプリではありません。自転車の予約や、借りる・返す手続きはできません。各事業者のアプリやサイトをお使いください
・表示される台数・確率は公共交通オープンデータセンターで提供されるデータを基に当アプリが独自に予測したものであり、各事業者が提供・保証するものではありません。本アプリの表示について、事業者に問い合わせることはお控えください

■ 位置情報とプライバシー
位置情報は、地図の現在地のボタンを押したときにだけ使います。現在地の座標はサーバーに送らず、地図に表示している範囲を丸めたものだけを送ります。アカウントの登録は要りません。

■ データについて
このアプリは、以下の著作物を改変して利用しています。
OpenStreet株式会社 / 公共交通オープンデータ協議会、OpenStreet（ハローサイクリング） バイクシェア関連情報、クリエイティブ・コモンズ・ライセンス 表示4.0国際（https://creativecommons.org/licenses/by/4.0/deed.ja）
株式会社ドコモ・バイクシェア / 公共交通オープンデータ協議会、ドコモ・バイクシェア バイクシェア関連情報、クリエイティブ・コモンズ・ライセンス 表示4.0国際（https://creativecommons.org/licenses/by/4.0/deed.ja）
天気予報は、Open-Meteo（Weather data by Open-Meteo.com）のデータを予測の材料に加工して利用しています（クリエイティブ・コモンズ・ライセンス 表示4.0国際）。
```

- **1.2 で直した所**：「■ できること」に「公式アプリへ」の項を足し、事業者の名前を「NOLL（ドコモ・バイクシェア）」にした（更新の間隔の文と、対応している事業者）。**確率に添える時刻と、更新が止まったときの 2 文は、1.0 からの誤りを直した**（v0.12）。**「データについて」のクレジットは変えない**（会社とデータの名前は前のまま）
- **1.1 で直した所**：「■ できること」の 2 つの項（ポートの画面・行程チェック）だけ。直近 24 時間の台数の動きは、アプリから外したので消した
- **断定しない**（CLAUDE.md §2 の 7）：「必ず借りられる」とは書かず、確率の読み方と保証しないことを書いた
- 事業者の名前は、**対応している事業者として事実を書く所だけ**に出す（公式ではないことを同じ節に書いた）
- クレジットは CC BY 4.0 の「改変して利用する場合」の書式（開発プラン §3.7）。祝日（内閣府）と行政区域（総務省）の出典は、アプリの「データについて」には在るが、説明文には入れていない（予測そのものの材料ではないため。入れるなら `DATA_SOURCES` の文をそのまま写す）

### 4.3 キーワード（95 / 100 バイト）

```text
レンタサイクル,バイクシェア,自転車,駐輪場,空き状況,サイクルポート
```

- 入れていない語：`シェアサイクル`（名前に入っている）、`HELLO CYCLING`・`ドコモ`（ほかの会社の名前は入れられない）、`確率`・`予測`・`空き`（2 字の語は入れられない）
- `バイクシェア` はほかの会社の名前の一部でもあるが、一般の語として入れた。審査で問われたら外す

### 4.4 そのほかの欄

| 欄 | 案 |
|---|---|
| サポート URL | `https://bike-chance.vercel.app/support` |
| マーケティング URL | 空（任意） |
| 著作権 | `2026 ＜利用者の本名＞`（© は自動で付く。**表記は App Store Connect の「ビジネス」に出る法的な氏名と同じ**——個人で登録した場合、販売元は登録した法的な氏名と同じになる。メンバーシップの詳細には出ない）。**11/21 に決めた：本名**（個人で登録した Developer Program で販売元に出る名前と同じ表記にする。**名前はこの文書に書かない**——入れるのは利用者）。Apple の説明は「アプリの独占的な権利を持つ人か団体の名前を、権利を得た年に続けて書く」 |
| 版のリリース | **審査の承認の後に手動で出す**（11/14 に決めた。承認された時刻ではなく、朝の点検の後に出す）。**1.1 も手動で、12/24 に出した**（1/5〜1/8 の予定を前倒しした。D-58）。**段階的なリリース（7 日かけて配る）は使わない**——利用者がまだ少なく、分ける意味が無い |
| 輸出コンプライアンス | `ITSAppUsesNonExemptEncryption = NO`（HTTPS だけ。ビルドの設定に入っている） |

### 4.5 App Review に関する情報

- **サインインは不要**（「サインインが必要です」のチェックを外す。TestFlight の外部テストと同じ）
- 連絡先：利用者の氏名・電話・メール（TestFlight の審査の連絡先と同じ）
- **1.2 で入れるメモ**（英文。3,506 / 4,000 バイト。1.1 のメモの 1 を「1.2 で変わった所」に替え、名前を NOLL に合わせた。1.1 で出した文は、この文書の履歴（12/24 の版）に在る）：

```text
1. WHAT IS NEW IN 1.2
One row was added to the port screen. No new permission, data collection, account, paid content or third-party SDK was added.
- "予約・利用は公式アプリで" (Reserve and ride in the official app), below "ここから行程をチェック", opens the bike-share operator's own page. For HELLO CYCLING it opens the official link of that port (their app if installed, otherwise their website). For NOLL it opens the App Store page of their app. BikeChance itself cannot reserve, rent or return bikes.
- docomo bike share was renamed NOLL in November 2026, so the app now shows "NOLL（ドコモ・バイクシェア）".
- In the weekly pattern ("ふだんの傾向"), year-end and Obon days are now labeled "休" (day off) instead of "祝" (holiday).

2. PURPOSE AND AUDIENCE
BikeChance shows, like a chance of rain, the probability that you can rent a bike, or return one, when you arrive at a bike-share station ("port") in Japan. It covers HELLO CYCLING and NOLL (docomo bike share). The current count does not tell you whether a bike or an empty dock will still be there when you arrive. BikeChance updates predictions for every port every 5 minutes, from 5 minutes to 3 hours ahead. It is for riders of these services, such as commuters and visitors in Tokyo. It is not an official app of either operator.

3. HOW TO USE
- On launch, a map around Tokyo Station shows ports colored by availability.
- At the top left, the clock button ("いまの空き") sets the arrival time: now, or 15 minutes to 3 hours later. After you choose a later time, a "借りる | 返す" (rent | return) switch appears, and the colors show the probability at that time.
- Tap a port to see its count now ("いま"), the next 3 hours as bars ("これから 3 時間"; tap a bar to read that time) and the usual pattern by day and hour. The star adds it to favorites.
- "ここから行程をチェック" checks a trip: search for a destination or tap a port on the map, then tap "このポートに返す". The app shows the chance to rent at the start and to return at the destination.
- At the top right, the star button lists favorites. "データについて" at the bottom shows the credits.
- The arrow button at the top right moves the map to your location. It asks for permission only when tapped and is optional. Reviewers outside Japan: please use the default Tokyo map.
No account is needed. An internet connection is required. The interface is in Japanese.

4. EXTERNAL SERVICES
- ODPT (Public Transportation Open Data Center, Japan): station status (GBFS), CC BY 4.0. The core data.
- Open-Meteo: hourly weather forecasts, used only on our server as an input to the model. CC BY 4.0, under its free non-commercial terms; the app has no ads or subscriptions.
- Our backend API (bike-chance.vercel.app) on Vercel, with Supabase. Predictions come from our own model; no third-party AI service is used.
- Apple MapKit: the map, destination search and cycling travel-time estimates.
No analytics or advertising SDK is used.

5. REGION AND THIRD-PARTY MATERIAL
The app is available only on the Japanese App Store and covers ports in Japan only. The station data is open data published by ODPT under CC BY 4.0, which allows commercial use with attribution. The app shows the attribution and ODPT's notice on the "データについて" screen and in the App Store description. It is not affiliated with or endorsed by OpenStreet Corp. (HELLO CYCLING) or docomo bike share, Inc. (NOLL).
```

- 1.0 のときは新しいアプリの申請だったので、画面収録と 6 項目を求められた（下の 11/29）。**1.2 でも求められたら、TestFlight の 1.2 で撮り直して返信に付ける**（1.0 の収録は前の画面なので使わない）

**以下は 1.0 のときの記録。**

- メモ（614 / 4,000 字）：

```text
・ログインは不要です。すべての機能をアカウントなしで使えます。
・本アプリは、公共交通オープンデータセンター（ODPT）が CC BY 4.0 で公開している、HELLO CYCLING とドコモ・バイクシェアのポートの状況（GBFS）を使い、ポートに着いたときに自転車を借りられる・返せる確率を予測して表示します。予測は確率で、借りられる・返せることを保証するものではありません。クレジットと免責は、地図の下の「データについて」の画面と説明文に掲示しています。本アプリは各事業者の公式アプリではなく、予約や貸し出しの機能はありません。
・位置情報：地図の上の現在地のボタンを押したときにだけ許可を求め、地図を現在地へ動かすためだけに使います。現在地の座標はサーバーに送りません（送るのは、地図に表示している範囲を 0.01 度に丸めたものだけです）。許可しなくても、地図を動かして使えます。
・確かめ方の例：起動すると東京駅のまわりの地図が出ます。ポートの印を押すと、詳細（いまの台数・5 分先から 3 時間先までの確率・ふだんの傾向）が出ます。地図の上の時計のボタンで到着の時刻を選ぶと、その時刻の確率で印が色分けされます。詳細の「ここから行程をチェック」から、目的地までの行程の見通しを調べられます。
・対応しているのは、HELLO CYCLING とドコモ・バイクシェアのポートがある地域です（東京都心に多くあります）。
```

- **11/29：審査から Guideline 2.1「Information Needed」**（新しいアプリの申請。不具合の指摘ではない）。次の 2 つを、このメモに入れて再提出する：
  - ①実機・最新の iOS の画面収録。起動から、ふだんの流れを映す。アカウント・投稿・有料の機能は無いので映さなくてよい
  - ②目的と対象・使い方・外部サービス・地域差・規制と第三者の素材の 6 項目
- **メモの上限は 4,000 バイト**（Apple の App Store Connect ヘルプ。どの言語でもよい）。日本語は 1 字 3 バイトなので、上の日本語のメモ（614 字 ≒ 1,800 バイト）と英文の両方は入らない → **英文に置き換える**（12/5 の版は 3,894 バイト。改行を 2 バイトに数えても 3,920）
- 収録は、出したビルド 1.0 (1) を TestFlight から入れて撮る（**アプリの起動から映す**）。`[iPhone model]`・`[version]` には、その iPhone の機種名と iOS の版（設定 → 一般 → 情報）を入れる。動画は「App Review に関する情報」の添付ファイルに入れ（上がらないときは拡張子を小文字の `.mp4` に）、メッセージに一言返してから再提出する
- 現在地のボタンで許可すると、いる場所が動画に映る。家で撮るなら「許可しない」を選び、許可しなくても使えることを見せる

- **12/5：再提出した**（利用者）。出したもの：
  - メモ：下の英文（12/5 の版）。11/29 の版の 3 は、画面に出ない名前（「したいこと」「到着」「お気に入り」「現在地へ移動」）で書いていたので、画面の表示（左上の時計のボタン「いまの空き」、先の時刻を選ぶと右に出る「借りる｜返す」、右上の星と矢印のボタン、行程の「選ぶ」）に合わせて直した
  - 収録：起動から撮り直した（1 回目は地図が開いた所から始まっていた）。58.4 秒を H.264・884×1920・30 fps・音なしの 12.6 MB の `.mp4` にして、「App Reviewに返信」の「ファイルを添付」で送った
  - 再提出の前に編集できるのは 1 回だけ（Apple のヘルプ）なので、動画とメモをそろえてから「編集」→「審査用に追加」→「App Reviewに再提出」の順にした

英文のメモ（12/5。これを出した）：

```text
1. SCREEN RECORDING
The attached screen recording was captured on an [iPhone model] running iOS [version], the latest version available for this device, with the submitted build 1.0 (1) installed from TestFlight. It starts on the Home Screen and goes through the features in section 3. There are no accounts, no user-generated content and no paid content.

2. PURPOSE AND AUDIENCE
BikeChance shows, like a chance of rain, the probability that you can rent a bike, or return one, when you arrive at a bike-share station ("port") in Japan. It covers HELLO CYCLING and docomo bike share. The current count does not tell you whether a bike or an empty dock will still be there when you arrive, so riders often walk to a port and find it empty or full. BikeChance updates predictions for every port every 5 minutes, from 5 minutes to 3 hours ahead. It is for riders of these services, such as commuters and visitors in Tokyo. It is not an official app of either operator and cannot reserve, rent or return bikes.

3. HOW TO USE
- On launch, a map around Tokyo Station shows ports colored by availability.
- At the top left, the clock button ("いまの空き") sets the arrival time: now, or 15 minutes to 3 hours later. After you choose a later time, a "借りる | 返す" (rent | return) switch appears next to it, and the colors change to the probability at that time.
- Tap a port to see its current count with the time it was observed, probabilities from 5 minutes to 3 hours ahead, the last 24 hours and the usual pattern by day and hour. The star at the top adds it to favorites.
- "ここから行程をチェック" checks a trip: tap "選ぶ" to search for a destination and pick a port near it, choose when to leave, then tap "この行程を調べる". It shows the chance to rent at the start and to return at the destination, with nearby ports and walking distances.
- At the top right, the star button lists favorites. "データについて" at the bottom shows the credits and how fresh the data is.
- The arrow button at the top right moves the map to your location. It asks for permission only when tapped and is optional. Reviewers outside Japan: please use the default Tokyo map, because your current location would move the map to an area without ports.
An internet connection is required. The interface is in Japanese.

4. EXTERNAL SERVICES
- ODPT (Public Transportation Open Data Center, Japan): station status (GBFS) for HELLO CYCLING and docomo bike share, under CC BY 4.0. This is the core data.
- Open-Meteo: hourly weather forecasts, used only on our server as an input to the model (not shown in the app). CC BY 4.0, under its free non-commercial terms; the app has no ads or subscriptions.
- Our backend API (bike-chance.vercel.app) on Vercel, with Supabase for the database and storage. Predictions come from our own machine-learning model; no third-party AI service is used.
- Apple MapKit: the map, destination search and cycling travel-time estimates.
No authentication service, payment processor, analytics or advertising SDK is used.

5. REGIONAL DIFFERENCES
The app is available only on the Japanese App Store, and its content covers ports in Japan only (mostly in Tokyo). It works the same way everywhere; outside Japan, the map shows no ports near your location.

6. REGULATED INDUSTRY AND THIRD-PARTY MATERIAL
The app is not in a regulated industry. The station data is open data published by ODPT under CC BY 4.0, which allows commercial use with attribution (https://creativecommons.org/licenses/by/4.0/). The app shows the required attribution and ODPT's required notice on the "データについて" screen and in the App Store description. The operators' names are used only to say which services the data covers. No operator logos are used, and the app is not affiliated with or endorsed by OpenStreet Corp. (HELLO CYCLING) or docomo bike share, Inc.
```

返信（12/5）：

```text
Hello,

Thank you for reviewing BikeChance.

We have added the requested information (items 1 to 6) to the Notes field in the App Review Information section, and attached a screen recording to this reply. The recording was captured on an [iPhone model] running iOS [version] with the submitted build 1.0 (1), and it starts by launching the app.

BikeChance has no accounts, user-generated content or paid content, so no demo account is needed.

Please let us know if you need anything else.

Best regards
```

### 4.6 スクリーンショット

**1.2 では、ポートの画面が写る 2 枚（2 と 5）だけを入れ替える**。行が 1 つ増え、事業者の名前が変わるため。ほかの 4 枚は 1.1 のまま使える（前の版から引き継がれる）。画像は 12/25 17:45 に、本番の実データで撮った（豊洲シビックセンター：いま 3 台、1 時間後は 75%、2 時間後は 35%。利用者の Mac の `~/Developer/BikeChance-screenshots/2026-12-25-store-1.2/` に、大型と中型の 2 つの寸法）。**入れ替えなくても審査には出せる**（画面の中身は同じで、行が増えるだけ）。

**1.1 の 6 枚**（12/22 19:06〜19:08 に撮った。**1 枚目だけは、地図の上の段を直した後（#275）の 12/23 15:57 に撮り直した**。iPhone 17 Pro Max・iOS 26.5 のシミュレータ、本番の実データ。縦・ライト・日本語、字幕なし）。**この順で入れる**（検索結果には最初の 3 枚まで出る）。12/23 に、この組で審査に出した（利用者）。

| 順 | 画面 | 中身 | 1.0 から |
|---|---|---|---|
| 1 | 地図 | 新宿・「借りる」・30 分後の到着で色分け。緑・黄・赤がそろう | 撮り直し |
| 2 | **ポートの画面** | 丸ビル：いま 3 台、1 時間後は 70%、棒が緑 → 黄 → 赤 | **新しい画面** |
| 3 | **行き先を選ぶ** | 東京タワーを検索した後。近いポートが距離つきで並ぶ | **新しい画面** |
| 4 | 行程チェック | 丸ビル → 東京タワーの近く。両方うまくいく可能性 95% | 撮り直し |
| 5 | ふだんの傾向 | 丸ビル：棒と、7 日 × 24 時間の色の表 | 直近 24 時間が無い |
| 6 | お気に入り | いつもの時刻つきの 4 件（HELLO CYCLING を 1 件含む） | 撮り直し |

- 画像は利用者の Mac の `~/Developer/BikeChance-screenshots/2026-12-22-store/`（リポジトリには入れない）。`0-overview.png` が一覧、`appstore-large-1320x2868/` と `appstore-medium-1206x2622/` が入れる組（アルファなし。中型は縦横比を保って縮めた）
- **両方の枠に同じ 6 枚を同じ順で入れる**（大型と中型。1.0 と同じ）。**版のページに出るのは中型の枠だけ**で、大型は「メディアマネージャーですべてのサイズを表示」の中にある。入れ替えないと、引き継がれた 1.0 の画像が残る（12/23）
- **2027 年 4 月から、iOS 27.1 以降の SDK で作るアプリは iPhone Duo のスクリーンショットも必須になる**（Apple の「スクリーンショットの仕様」。12/23 に確かめた）。1.1 では入れていない

**以下は 1.0 のときの記録**（11/25 に推奨の 5 枚に決めた。W12 プランの W12-03）。枠の決まりは 1.1 でも同じ（12/22 に Apple のヘルプで確かめた）。

- ~~6.9 インチ（1320 × 2868）だけを入れる~~ → **2026 年に枠が組み替わった**（11/27、Apple の「スクリーンショットの仕様」で確かめた）。「6.9 インチ」の枠は無い：
  - **「Dynamic Island搭載iPhone（中型ディスプレイ）」が必須**（1206 × 2622 か 1179 × 2556）
  - 1320 × 2868 は「Dynamic Island搭載iPhone（大型ディスプレイ）」に入れる。大型を出さないと「Face ID搭載iPhone（大型ディスプレイ）」が必須になるので、両方に入れる
  - **画像にアルファチャンネルや透過を含められない**。シミュレータの写しにはアルファがあるので、外した写しを入れる
  - 11/27 に作った写しは 2 組（`appstore-large-1320x2868/` と `appstore-medium-1206x2622/`）。アルファを外し、中型は縦横比を保って縮めた。どちらの枠にも同じ 5 枚を同じ順で入れた
- **「ヘッダと検索結果」のタブ**（2026-10 から。スクリーンショットとは別の、任意のクリエイティブアセット）：ヘッダは 21:9（3840 × 1646）・検索結果は 3:2。見えるのは iOS 27 以降だけで、検索結果のアセットが無ければスクリーンショットが出る。**1.0 では空のまま**（公開の後でも、承認されたアセットなら新しい版を出さずに足せる）
- アプリは iPhone だけ（`TARGETED_DEVICE_FAMILY = 1`）・縦だけなので、iPad の画像は要らない
- **11/24 18:28〜18:52 に撮り、11/25 に利用者が推奨の 5 枚に決めた**（iPhone 17 Pro Max・iOS 26.5 のシミュレータ、本番の実データ。縦・ライト・日本語、字幕なし）。App Store Connect の 6.9 インチの欄に、**この順で**入れる（検索結果には最初の 3 枚まで出る）：
  1. 地図（新宿・「借りる」・30 分後の到着で色分け）：`1-map-shinjuku-borrow.png`
  2. ポートの詳細（本の森ちゅうおう：65%「余裕を持って」、予測の点が緑 → 黄 → 赤、いまの台数）：`2-detail-honnomori-65.png`
  3. ふだんの傾向と直近 24 時間（丸ビル）：`3-trend-marunouchi.png`
  4. 行程チェック（新槇町ビル → 歌舞伎座タワー、両方うまくいく 99%）：`4-trip-shinmakicho-kabukiza.png`
  5. お気に入り（いつもの時刻つきの 4 件。HELLO CYCLING を 1 件含む）：`5-favorites.png`
- 画像は利用者の Mac の `~/Developer/BikeChance-screenshots/2026-11-24/`（リポジトリには入れない）。同じ所に別案 5 枚（名前に `alt`：東京駅の地図の借りる・返す、SH ビルの詳細、傾向を中ほどに置いた形、データについて）と一覧（`0-overview.png`）がある
- 地図を新宿にしたのは、東京駅のまわりは 30 分後の「借りる」がほぼ緑（158 ポートのうち緑 141・黄 6・赤 10）で、確率の色分けが伝わらないため（新宿は緑 69・黄 6・赤 31。W12 プラン §8 の 11/24）
- 撮り直すときも平日の朝か夕方に撮る（借りる・返すの確率に幅が出る時間）。**撮った時刻と観測の時刻が画面に出るので、古い値の画面を使わない**

### 4.7 このバージョンの最新情報（What's New。206 / 4,000 字。1.1 から必須）

```text
ポートの画面から、事業者の公式アプリへ進めるようにしました。

・「ここから行程をチェック」の下に「予約・利用は公式アプリで」を足しました。HELLO CYCLING はそのポートを、NOLL は App Store のページを開きます
・ドコモ・バイクシェアの名前を、いまのサービス名に合わせて「NOLL（ドコモ・バイクシェア）」にしました
・ふだんの傾向の表で、年末年始とお盆の日を「休」と書くようにしました
```

**1.1 で出した文**（記録）：

```text
ポートの画面と、行き先の選び方を新しくしました。

・ポートの画面：いちばん上にいまの台数、その下に「これから 3 時間」の見通しを、時刻ごとの数字つきの棒で表示します。棒を押すと、その時刻の可能性が大きく出ます
・借りる・返すを、ポートの画面でも切り替えられるようになりました
・行き先：検索の欄をいちばん上に置き、地図からもポートを選べるようにしました。場所を検索すると、近いポートを近い順に並べます
・ポートの画面を開いたままでも、予測が新しくなります
・地図：選んだ到着の時刻が、大きな文字でも読みやすくなりました
・直近 24 時間の台数のグラフは、画面から外しました
```

## 5. 申請の前にすること

### 5.1 1.2 を出す手順（利用者。12/27）

**前提**：ホームページの PR（サーバーが `official_app` を返す）が、その日の朝に本番へ入っていること。入っていないと、新しい行が出ず、実機で確かめられない。

1. **TestFlight に上げる**：`apps/ios/README.md` の「TestFlight に上げる」の「毎回」のとおり。**先にメインの作業場所を最新の main に進める**
2. **実機で確かめる**（5 分）
   - HELLO CYCLING のポートを開き、「予約・利用は公式アプリで」を押す → 公式アプリが入っていれば、アプリでそのポートが開く。入っていなければ、Web のそのポートのページが開く
   - NOLL のポートで同じ行を押す → App Store の NOLL のページが開く
   - ポートの名前の下が「NOLL（ドコモ・バイクシェア）」になっている
   - お気に入り・行程チェックが前と同じに動く
3. **App Store Connect で 1.2 の版を作る**：iOS の「＋」→ `1.2` → 作成。前の版の文と設定は引き継がれる。直すのは次の 4 つ
   - 「このバージョンの最新情報」：§4.7
   - 「説明」：§4.2
   - 「App Review に関する情報」のメモ：§4.5 の 1.2 の英文
   - スクリーンショットの 2 枚目と 5 枚目：§4.6（入れ替えなくても出せる）
4. **ビルドで 1.2 を選ぶ**。リリースは**手動**、段階的なリリースは**使わない**
5. **審査に出す**。プライバシーの回答・年齢区分・価格・キーワードは変えない（アプリが自分のサーバーに送るものは変わらない。リンクの先は事業者と Apple のページ）
6. 承認されたら、朝の点検の後に公開する。**1/5 までに審査が終わらなければ、応募の資料は 1.1 の画面で作る。公開するのは 1/8 まで**（1/9〜1/11 は変えない）

### 5.1a 1.1 のとき（12/23〜12/24。記録）

**→ 12/24 に済んだ**：12/23 の 19:58 にアーカイブして TestFlight に上げ、実機の 7 つを確かめ（20:32）、その夜に審査に出した。12/24 の朝に合格し、その日に公開した。

1. **TestFlight に上げる**（12/25〜12/26。4 つの PR がそろえば 12/23 からでもよい）：`apps/ios/README.md` の「TestFlight に上げる」の「毎回」のとおり。**先にメインの作業場所を最新の main に進める**
2. **実機で確かめる**：`docs/261222_PLAN_UI_UX.md` の §9.3 の表
3. **App Store Connect で 1.1 の版を作る**：アプリを選び、横の欄の iOS の「＋」→ 版の番号に `1.1` → 作成。**前の版の文と設定は、そのまま引き継がれる**（12/22 に Apple のヘルプで確かめた）。直すのは次の 4 つだけ
   - 「このバージョンの最新情報」：§4.7
   - 「説明」：§4.2
   - スクリーンショット：§4.6 の 1.1 の組（大型と中型の両方。前の画像を消してから、同じ順で入れる。大型は「メディアマネージャーですべてのサイズを表示」から）
   - 「App Review に関する情報」のメモ：§4.5 の 1.1 の英文
4. **ビルドで 1.1 を選ぶ**。リリースは**手動**、段階的なリリースは**使わない**（§4.4）
5. **審査に出す**（12/28 の予定を前倒しし、12/23 の夜に出した）。プライバシーの回答・年齢区分・価格・キーワードは変えない
6. 承認されたら、朝の点検の後に公開する（1/4 のモデルの昇格とは別の日。1/9〜1/11 は変えない）。1/5〜1/8 の予定だったが、12/24 の朝に合格したので、その日に公開した

### 5.2 1.0 のとき（W12。記録）

1. **`MARKETING_VERSION` を 0.1 → 1.0 にする iOS の PR**（W11-08。0.1 のビルドでは 1.0 の版に出せない）と、iOS の README の TestFlight の手順の直し。**→ 11/17 に済んだ（#213）**
2. **`/support` の冒頭と「ベータ版の不具合を知らせるには」を配信の形に直す Web の PR**（いま「TestFlight でベータ版を配っています」と書いてある。サポート URL は審査でも読まれる）。**→ W12 の PR U（11/24 の朝の枠）**
3. アーカイブは**メインの作業場所を最新の main に進めてから**（11/12 は古い作業場所からアーカイブして作り直した。W10 プラン §8 の 11/13）。アーカイブの後に、本体に新しい画面の文字列が在ることを確かめる
4. この文書の 1〜4 を App Store Connect に入れる（利用者、11/25）→ スクリーンショット（§4.6 の 5 枚）→ 審査に出す（11/26。W12 プランの W12-02）。**→ 11/27 の夜に審査に出した**（利用者）

## 6. 決めたこと・決めてほしいこと（利用者）

- **11/14 に決めた**：名前は `BikeChance – シェアサイクル予報`（説明つき）、版のリリースは**承認の後に手動で**（朝の点検で本番が健全なことを確かめてから出す）
- **11/21 に決めた**：著作権の名義は**本名**（`2026 ＜本名＞`。販売元に出る名前と同じ表記。名前はこの文書に書かない）
- **11/25 に決めた**：スクリーンショットは**推奨の 5 枚**（§4.6 の順で入れる）
- **11/27 に審査に出した**（利用者）。スクリーンショットは新しい枠に合わせた写しで入れた（§4.6）。「ヘッダと検索結果」は空
- **11/29 に審査から 2.1（情報が要る）が来た**：収録と英文のメモで返す（§4.5）。**再提出は利用者**（11/30 の時点でまだ）
- **12/5 に再提出した**（利用者）。メモは画面の表示に合わせて直した英文、収録は返信に添付（§4.5）
- **12/6 に審査に合格した**（版 1.0）。**12/7 23:48 に公開した**（利用者。手動のリリース。App Store に出るまで最大 24 時間）。URL は `https://apps.apple.com/app/bikechance/id6821381371`
- **12/22 に 1.1 の文を用意した**（D-58）。**スクリーンショットの組は利用者が決める**（§4.6）
- **12/23 の夜に 1.1 を審査に出した**（利用者）。スクリーンショットは §4.6 の 6 枚。**12/28 の予定を前倒しした**：実機の確認が 12/23 に済んだ。1.0 は審査に 9 日かかり（11/27 → 12/6。情報の追加を 1 回求められた）、12/28 に出すと、同じことが起きたときに公開の予定（1/5〜1/8）にぎりぎりになる。承認の後の公開待ちに期限は無い（30 日を超えると、お知らせのメールが来るだけ。Apple の App Store Connect ヘルプ）
- **12/24 の朝に審査に合格した**（版 1.1。差し戻しなし）。**12/24 12:13 ごろに公開した**（利用者。手動のリリース。App Store に出るまで最大 24 時間）。1/5〜1/8 の予定を前倒しした：公開はアプリだけの変更で、本番の API もモデルも変えない。早く出せば、直すものが見つかっても 1/8 までにもう 1 版出せる
- **12/24 に 1.2 の中身を決めた**（利用者。図を見て。開発プランの D-60）：「予約・利用は公式アプリで」の行と、サービスの名前の NOLL だけ。12/27 に審査に出す
- **12/27 に、説明の誤り 2 文を直すと決めた**（利用者。§4.2）。アプリの中・使い方・サポートの文は正しいので、アプリは直さない
- **1.2 の審査**：12/28 の昼の時点で、まだ出していない（アーカイブと提出は利用者）。
