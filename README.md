# BikeChance – シェアサイクル予報

**シェアサイクルに、降水確率を。** ポートに着いたとき、自転車を借りられるか、返せるか。その確率を前もって知らせる iPhone アプリです。ブラウザでも使えます。

[App Store](https://apps.apple.com/jp/app/id6821381371)（無料・登録なし・iOS 26 以上）｜[ブラウザで使う](https://bike-chance.vercel.app/map)（[English](https://bike-chance.vercel.app/en/map)）｜[ホームページ](https://bike-chance.vercel.app)｜[使い方](https://bike-chance.vercel.app/guide)｜[サポート](https://bike-chance.vercel.app/support)

<p>
  <img src="apps/web/public/app/map.webp" width="220" alt="地図の画面。ポートが確率の色で並ぶ">
  <img src="apps/web/public/app/port.webp" width="220" alt="ポートの画面。これから 3 時間の確率が棒で並ぶ">
  <img src="apps/web/public/app/trip.webp" width="220" alt="行程チェックの画面。借りる・返すの確率が並ぶ">
</p>

## できること

- **着く時刻を選ぶと、地図の色が変わる**：15 分後から 3 時間後まで。その時刻に借りられる・返せる確率で、ポートを色分けする
- **これから 3 時間を、ひと目で**：ポートごとに、時刻ごとの確率を棒で並べる。曜日と時間ごとの「ふだんの傾向」も出す
- **行き先で返せるかまで、まとめて**：出発で借りられる確率と、到着で返せる確率を並べ、近くの代わりのポートも出す

対応しているのは HELLO CYCLING と NOLL（ドコモ・バイクシェア）の、全国 約 2 万 2 千のポートです。**各事業者の公式アプリではありません。** 予約や、借りる・返す手続きは、各事業者のアプリをお使いください。

## しくみ

```mermaid
flowchart LR
  A["公共交通オープンデータ<br>センター（GBFS）"] -- 毎分 --> B["集めて、ためる"]
  W["天気予報（気象庁 MSM ほか）<br>祝日・市区町村"] --> B
  B --> C["学習<br>（LightGBM と基準の予測）"]
  C --> D["5 分ごとに、全ポートの<br>3 時間先までを予測"]
  B --> D
  D --> E["公開 API（/v1）"]
  E --> F["iPhone アプリ<br>Web アプリ"]
  D -- 毎日 --> G["配った予報を、<br>実際の台数と照らす"]
  B --> G
  G --> C
```

- 公開されているのは「いま」の台数だけで、過去は残らない。2026 年 9 月から毎分ため、予報の材料にしている
- **確率で出し、断定しない。** 表示は 5% 刻みで 99% まで。実測には観測した時刻を、予報には基になった観測の時刻を添える
- 配った予報は、毎日すべて、実際の台数と照らし合わせている。モデルごとの成績は [`docs/model_cards/`](docs/model_cards) にある

## リポジトリ

| 場所 | 中身 |
|---|---|
| [`apps/ios`](apps/ios) | iPhone アプリ（SwiftUI）。判断は `BikeChanceCore` に置き、シミュレータなしで試験する |
| [`apps/web`](apps/web) | 公開 API（`/v1`）、毎分の収集、Web アプリとホームページ（Next.js、MapLibre） |
| [`apps/ml`](apps/ml) | 特徴量・学習・推論・評価（Python、LightGBM、FastAPI） |
| [`packages`](packages) | 共有の型と定数、収集の純粋な関数（TypeScript） |
| [`supabase`](supabase) | データベースの移行と試験（Postgres） |
| [`docs`](docs) | 設計と決定の記録（[開発プラン](docs/260904_dev_plan.md)・[データ辞書](docs/data_dictionary.md)） |

```bash
pnpm install && pnpm test          # TypeScript（Node 22 以上）
cd apps/ml && uv sync && uv run pytest   # Python 3.12
cd apps/ios/BikeChanceCore && swift test # Swift（Xcode 27）
```

本番は Vercel（API・収集・推論）と Supabase（データベース・保管）で動いています。

## データの出典

このアプリは、以下の著作物を改変して利用しています。

- OpenStreet株式会社 / 公共交通オープンデータ協議会、OpenStreet（ハローサイクリング） バイクシェア関連情報、[クリエイティブ・コモンズ・ライセンス 表示4.0国際](https://creativecommons.org/licenses/by/4.0/deed.ja)
- 株式会社ドコモ・バイクシェア / 公共交通オープンデータ協議会、ドコモ・バイクシェア バイクシェア関連情報、[クリエイティブ・コモンズ・ライセンス 表示4.0国際](https://creativecommons.org/licenses/by/4.0/deed.ja)

天気予報は [Weather data by Open-Meteo.com](https://open-meteo.com/)（CC BY 4.0。予測の材料に加工して利用）、祝日は[内閣府「国民の祝日について」](https://www8.cao.go.jp/chosei/shukujitsu/gaiyou.html)、市区町村は[総務省「全国地方公共団体コード」](https://www.soumu.go.jp/denshijiti/code.html)を加工して作成しています。Web アプリの地図は、[国土地理院の最適化ベクトルタイル](https://maps.gsi.go.jp/development/ichiran.html)を加工したものと、[OpenFreeMap](https://openfreemap.org/)（© [OpenMapTiles](https://www.openmaptiles.org/)、データは [OpenStreetMap](https://www.openstreetmap.org/copyright)）です。

表示される台数・確率は、公共交通オープンデータセンターで提供されるデータを基に独自に予測したものであり、各事業者が提供・保証するものではありません。

## ライセンス

コードのライセンスは、まだ決めていません。

---

**In English**: BikeChance shows, like a chance of rain, the probability that you can rent or return a shared bike at the moment you arrive at a station. It covers about 22,000 stations of HELLO CYCLING and NOLL (docomo bike share) across Japan, using open data from the Public Transportation Open Data Center. Forecasts for the next 3 hours are renewed every 5 minutes and checked every day against what actually happened. Use it in your browser [in English](https://bike-chance.vercel.app/en/map), or get the free iPhone app on the [App Store](https://apps.apple.com/jp/app/id6821381371) (Japanese only).
