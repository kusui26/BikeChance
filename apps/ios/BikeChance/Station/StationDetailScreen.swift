import BikeChanceCore
import SwiftUI

/// ポートの画面（W3 プラン §5.11。並びは開発プランの D-58）。地図のピンから push する。
///
/// **上から「いま → これから 3 時間 → ふだん」**。見出しだけで、3 つの違いが分かるようにする。
///
/// **判断は `BikeChanceCore` に置いてある**（`StationDetail`・`ForecastOutlook`・`TrendHeatmap`）。
/// ここは並べるだけで、「未観測は 0 と出さない」「鮮度切れの値を『現在値』として出さない」といった
/// 規則は、そちらでテストしている。
///
/// **確率が主、台数は従**（CLAUDE.md §2 の 7、D-06）。台数は上に置くが小さい無彩色で、
/// 大きい色つきの字は予測だけにする。**予測と現在値を混ぜない**：欄を分け、予測が出せなくても
/// 台数は出す。
struct StationDetailScreen: View {
    let station: StationCurrent
    let feed: FeedStatus?
    let attribution: Attribution?
    /// クレジットの前置き（W6-31）。**地図の応答の文言**を渡す。
    let attributionPreface: String?
    /// 借りる／返す。**地図の切り替えと同じ 1 つの状態**（D-58。次に開くポートでも選び直さない）。
    @Binding var intent: RideIntent
    /// **応答が指している到着時刻**（`StationsResponse.forecastArrival`）。nil なら到着を選んでいない。
    let arrival: Date?
    /// 地図の時計（30 秒ごと）。**詳細を開いているあいだも進む**（地図の `.task` はナビゲーションの
    /// 外側にある。所見 233）。「N 分前の観測」と、過ぎた予測の棒を落とすのに使う。
    let now: Date
    /// **アプリに 1 つだけ**（`BikeChanceApp` が持つ）。☆ の状態と一覧が同じものを見る。
    var favorites: FavoritesModel

    @Environment(\.v1Client) private var client
    @Environment(\.scenePhase) private var scenePhase
    /// 詳細の応答（到着時刻ごとの予測と、ふだんの傾向）。
    @State private var loader = StationDetailModel()
    /// 増やすと取り直す（「もう一度読み込む」）。
    @State private var attempt = 0
    /// 押した棒の時刻。nil なら、はじめに言う時刻のまま。
    @State private var picked: Date?

    /// 欄と欄のあいだ（pt）。**3 つの欄を 1 画面で見比べられる**よう、既定より詰める。
    private static let sectionSpacing: CGFloat = 14

    private var detail: StationDetail {
        StationDetail(
            station: station, feed: feed, attribution: attribution,
            attributionPreface: attributionPreface, now: now)
    }

    private var outlook: ForecastOutlook {
        ForecastOutlook.make(
            station: station, feed: feed, arrival: arrival, response: loader.state,
            intent: intent, picked: picked, now: now)
    }

    /// 変わったら取り直すもの。
    private struct RefreshTrigger: Equatable {
        let phase: ScenePhase
        let attempt: Int
        /// 棒に追いついてほしい観測の時刻。**地図に新しい予測が届いたとき・台数が変わって食い違った
        /// ときに変わる**ので、そこですぐ取り直す。
        let wantedBasis: Date?
    }

    private var refreshTrigger: RefreshTrigger {
        RefreshTrigger(phase: scenePhase, attempt: attempt, wantedBasis: outlook.wantedBasis)
    }

    var body: some View {
        List {
            nowSection
            intentSection
            outlookSection
            tripSection
            trendSection
            factsSection
            creditSection
        }
        .listStyle(.insetGrouped)
        .listSectionSpacing(Self.sectionSpacing)
        .navigationTitle(detail.name)
        .navigationSubtitle(detail.systemName)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar { ToolbarItem(placement: .primaryAction) { favoriteButton } }
        // **開いているあいだは 5 分ごとに取り直す**（`keepFresh`）。背面にいるあいだは取りに行かず、
        // 前面に戻ったらすぐ取り直す。画面が消えれば取り消す
        .task(id: refreshTrigger) {
            guard scenePhase == .active else { return }
            await loader.keepFresh(
                client: client, system: station.systemID, stationID: station.stationID,
                wanted: outlook.wantedBasis)
        }
    }

    /// ☆。**上限に達していたら押せなくする**（押せるのに何も起きない、を作らない）。
    private var favoriteButton: some View {
        let saved = favorites.contains(station)
        return Button {
            if saved {
                favorites.remove(station.id)
            } else {
                favorites.add(station)
            }
        } label: {
            Image(systemName: saved ? "star.fill" : "star")
        }
        .disabled(!saved && favorites.isFull)
        .accessibilityLabel(saved ? "お気に入りから外す" : "お気に入りに登録")
    }

    // MARK: - いま

    /// 借りられる／返せる台数。**実測値なので、観測時刻を必ず添える**（CLAUDE.md §2 の 7）。
    private var nowSection: some View {
        Section {
            NowCard(availability: detail.availability)
        } header: {
            NowHeader(freshness: detail.freshness)
        }
    }

    /// 借りる／返す。**この下の「これから」と「ふだん」が、選んだほうの話になる。**
    /// 切り替えに要る確率は、もう応答に両方入っている。
    private var intentSection: some View {
        Section {
            Picker("したいこと", selection: $intent) {
                ForEach(RideIntent.allCases) { intent in
                    Text(intent.label).tag(intent)
                }
            }
            .pickerStyle(.segmented)
            .listRowInsets(EdgeInsets())
            .listRowBackground(Color.clear)
        }
    }

    // MARK: - これから 3 時間

    /// 選んだ時刻の可能性と、時刻ごとの棒。**出せないときも欄は出す**——黙って消すと、
    /// 「予測が無い」のか「まだ取れていない」のかが分からない。
    private var outlookSection: some View {
        let outlook = self.outlook
        return Section {
            ForecastCard(outlook: outlook, picked: $picked) { attempt += 1 }
        } header: {
            Text(ForecastOutlook.header)
        } footer: {
            if let footnote = outlook.footnote { Text(footnote) }
        }
    }

    /// 次にすること：ここから行程を調べる（W5 の PR G）、公式アプリへ進む（D-60）。
    /// **見通しのすぐ下に置く**——可能性を見た人が次にすること。
    ///
    /// **出発ポートはこのポート。** 到着は次の画面で探す——利用者が知っているのは
    /// 「行き先」であってポート名ではない（`DestinationPicker`）。
    private var tripSection: some View {
        Section {
            NavigationLink {
                TripCheckScreen(origin: station, client: client)
            } label: {
                Label {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("ここから行程をチェック")
                        Text("行き先で返せる可能性も、あわせて調べます")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                } icon: {
                    Image(systemName: "arrow.triangle.turn.up.right.diamond.fill")
                        .foregroundStyle(.tint)
                }
            }
            if let row = officialAppRow { OfficialAppLink(row: row) }
        }
    }

    /// 公式アプリへ進む行（D-60）。詳細の応答が届くまでと、行き先が返らないときは出さない。
    private var officialAppRow: OfficialAppRow? {
        guard case .loaded(let response) = loader.state else { return nil }
        return OfficialAppRow(app: response.officialApp)
    }

    // MARK: - ふだんの傾向（iOS-5）

    /// ふだんの傾向（7 日 × 24 時間）。**予測ではない**ので、見出しを「ふだんの傾向」にし、注記に版の
    /// 日付と「予測ではありません」を必ず添える（W9-06、CLAUDE.md §2 の 7）。取れていなければ出さない
    /// （読み込み中と失敗は上の予測の欄が言う）。
    @ViewBuilder
    private var trendSection: some View {
        if case .loaded(let response) = loader.state {
            trendSection(TrendHeatmapState.make(detail: response, intent: intent, now: now))
        }
    }

    /// **出せないときも欄は出す**（何が出せないのかを言う。ほかの欄と同じ）。
    @ViewBuilder
    private func trendSection(_ state: TrendHeatmapState) -> some View {
        switch state {
        case .unavailable(let message):
            Section(TrendHeatmap.header(for: intent)) {
                Label(message, systemImage: "calendar.badge.clock")
                    .foregroundStyle(.secondary)
                    .font(.subheadline)
            }
        case .available(let heatmap):
            Section {
                TrendHeatmapView(heatmap: heatmap)
            } header: {
                Text(heatmap.title)
            } footer: {
                Text(heatmap.footnote)
            }
        }
    }

    // MARK: - ポートについて

    private var factsSection: some View {
        Section("このポートについて") {
            ForEach(detail.facts) { fact in
                VStack(alignment: .leading, spacing: 2) {
                    LabeledContent(fact.label) {
                        Text(fact.value).monospacedDigit()
                    }
                    if let note = fact.note {
                        Text(note)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
            }
        }
    }

    /// **表示は義務**（CC BY 4.0 と ODPT ガイドライン 3.1）。文言はサーバーから貰い、
    /// **前置きを一覧の前に置く**（開発プラン §3.7。W6-31）。
    @ViewBuilder
    private var creditSection: some View {
        if let credit = detail.credit {
            Section("データの出典") {
                VStack(alignment: .leading, spacing: 4) {
                    if let preface = detail.creditPreface {
                        Text(preface)
                            .font(.caption2)
                            .foregroundStyle(.secondary)
                    }
                    Text(credit).font(.caption)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }
}
