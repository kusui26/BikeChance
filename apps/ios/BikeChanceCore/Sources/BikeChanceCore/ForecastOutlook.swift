import Foundation

/// ポートの画面の「これから 3 時間」の欄（開発プランの D-58。`docs/261222_PLAN_UI_UX.md` の
/// §3.3・§3.8）。
///
/// 上に大きな字の見通しを 1 つ（`Headline`）、下に予測のある時刻ごとの棒（`ForecastTimeline`）を出す。
///
/// 守る規則は 5 つ。**判断はすべてここに置き、View は並べるだけにする**（`StationDetail` と同じ）。
///   * **はじめに言うのは、地図で選んだ到着時刻**（ピンと同じ値）。選んでいなければ、いちばん近い棒
///   * **押した棒は時刻で追う**：予測は 5 分ごとに新しくなり、棒の時刻も 5 分ずつ進む
///   * **予測には、基づく観測の時刻を添える**（契約 43）。大きな字と棒で違えば、両方を言う
///   * **いまの台数と食い違って見えるとき、そう言うのは台数が後から変わったときだけ**
///   * **棒が出せなくても、地図で選んだ到着の見通しは出す**
public struct ForecastOutlook: Equatable, Sendable {
    /// 予測のある時刻ごとの棒が、いま出せるか。
    public enum Bars: Equatable, Sendable {
        case loading
        /// 取れなかった。**理由をそのまま出す**（もう一度読み込める）。
        case failed(String)
        /// 取れたが、出せる棒が無い。
        case unavailable(String)
        case available(ForecastTimeline)

        public var timeline: ForecastTimeline? {
            if case .available(let timeline) = self { return timeline }
            return nil
        }
    }

    /// 大きな字で出す 1 つの見通し。
    public struct Headline: Equatable, Sendable {
        public let display: ForecastDisplay
        /// 話している棒。**nil なら地図で選んだ到着**（サーバーが補間した 1 点で、棒は無い）。
        public let bar: Date?

        public var isMapArrival: Bool { bar == nil }

        /// 読み上げ用の 1 文。
        public var accessibilityLabel: String {
            let source = isMapArrival ? "\(ForecastOutlook.mapArrivalNote)、" : ""
            return source + display.accessibilityLabel
        }
    }

    public let bars: Bars
    /// 出せる見通しが 1 つも無ければ nil。
    public let headline: Headline?
    /// 地図で選んだ到着の印（点線）を引く所。**この添字の棒と、次の棒のあいだ。**
    public let mapMarkIndex: Int?
    /// いまの台数と食い違って見えるときの 1 行。
    public let changedNote: String?
    /// 欄の下に添える、予測が基づく観測の時刻。
    public let footnote: String?
    /// 棒の予測が、この時刻以降の観測に基づいていてほしい。**届くまで早めに取り直す**
    /// （`StationDetailModel.keepFresh`）。
    public let wantedBasis: Date?
}

extension ForecastOutlook {
    /// 欄の見出し。**予測の端（180 分）から組む。**
    public static let header = "これから \(Arrival.maxMinutes / 60) 時間"
    /// 大きな字が、棒ではなく地図で選んだ到着の話をしているときに添える。
    public static let mapArrivalNote = "地図で選んだ時刻"
    /// 棒のあいだの時刻を、予測したように見せない（W7 プラン §10.3）。
    public static let gapNote = "棒のない時刻は予測していません。"
    /// 台数が 0 と 1 以上のあいだで変わり、予測と食い違って見えるとき。
    public static let changedText = "この予測のあとに台数が変わりました。数分で新しい予測に変わります。"
    /// 地図で選んだ到着の見通しは出せているのに、棒が 1 本も無いとき。
    public static let otherTimesUnavailableText = "ほかの時刻の予測は、いまは出せません。"
}

// MARK: - 組み立て

extension ForecastOutlook {
    /// - Parameters:
    ///   - station: 地図の行（60 秒ごとに新しくなる）。いまの台数と、地図で選んだ到着の予測を持つ。
    ///   - arrival: 応答が指している到着時刻（`StationsResponse.forecastArrival`）。nil なら
    ///     到着を選んでいない。
    ///   - response: 詳細の応答の状態。棒はここから作る。
    ///   - picked: 押した棒の時刻。nil ならまだ押していない。
    public static func make(
        station: StationCurrent,
        feed: FeedStatus?,
        arrival: Date?,
        response: StationDetailModel.State,
        intent: RideIntent,
        picked: Date?,
        now: Date,
        locale: Locale = .current,
        timeZone: TimeZone = .current
    ) -> ForecastOutlook {
        let map = ForecastState.make(
            station: station, feed: feed, intent: intent, arrival: arrival, locale: locale,
            timeZone: timeZone)
        let bars = bars(
            response, feed: feed, intent: intent, now: now, locale: locale, timeZone: timeZone)
        let headline = headline(timeline: bars.timeline, map: map.display, picked: picked)
        let count = station.presentableCount(
            for: intent, freshness: station.freshness(feed: feed, now: now))
        let changedNote = changedNote(
            count: count, lastChangedAt: station.lastChangedAt, timeline: bars.timeline)
        return ForecastOutlook(
            bars: bars.explained(besides: headline),
            headline: headline,
            mapMarkIndex: headline?.isMapArrival == true
                ? arrival.flatMap { bars.timeline?.gapIndex(for: $0) } : nil,
            changedNote: changedNote,
            footnote: footnote(headline: headline, timeline: bars.timeline),
            wantedBasis: wantedBasis(station: station, countHasChanged: changedNote != nil)
        )
    }

    /// 棒に追いついてほしい観測の時刻。**地図の行の予測**（大きな字と棒をそろえる）と、食い違いを
    /// 言っているときは**台数が変わった時刻**（その後の観測に基づく予測が要る）の、新しいほう。
    private static func wantedBasis(station: StationCurrent, countHasChanged: Bool) -> Date? {
        [station.forecast?.baseObservedAt, countHasChanged ? station.lastChangedAt : nil]
            .compactMap { $0 }.max()
    }

    /// 棒を押した後に、選んでおく時刻。**同じ棒をもう一度押したら、はじめの時刻に戻す。**
    public func picked(afterTapping bar: Date, previous: Date?) -> Date? {
        previous != nil && headline?.bar == bar ? nil : bar
    }

    /// 棒の状態。**地図の行のほうが新しいので、そちらのフィードが滞っていれば棒も隠す。**
    private static func bars(
        _ response: StationDetailModel.State,
        feed: FeedStatus?,
        intent: RideIntent,
        now: Date,
        locale: Locale,
        timeZone: TimeZone
    ) -> Bars {
        if feed?.isStale == true { return .unavailable(ForecastState.staleFeedText) }
        switch response {
        case .loading: return .loading
        case .failed(let message): return .failed(message)
        case .loaded(let detail):
            let state = ForecastTimelineState.make(
                detail: detail, intent: intent, now: now, locale: locale, timeZone: timeZone)
            switch state {
            case .unavailable(let message): return .unavailable(message)
            case .available(let timeline): return .available(timeline)
            }
        }
    }

    /// 大きな字で言う 1 つ。**押した棒 → 地図で選んだ到着 → いちばん近い棒**の順に選ぶ。
    private static func headline(
        timeline: ForecastTimeline?, map: ForecastDisplay?, picked: Date?
    ) -> Headline? {
        if let picked, let point = timeline?.nearestPoint(to: picked) {
            return Headline(display: point.display, bar: point.id)
        }
        if let map { return Headline(display: map, bar: nil) }
        return timeline?.points.first.map { Headline(display: $0.display, bar: $0.id) }
    }

    /// いまの台数と、いちばん近い棒が食い違って見えるか。
    ///
    /// * **0 台なのに、借りられそう**（「余裕を持って」以上）
    /// * **台数があるのに、借りられない見込みのほうが高い**（50% 未満）。1 台で 55% は「着く頃には
    ///   無いかもしれない」という自然な予測なので、食い違いに数えない
    ///
    /// **予測の基の観測より後に台数が変わったときだけ言う。** 変わっていないのに 0 台と 75% が
    /// 並ぶのは「いまは無いが、着く頃には戻る」という予測そのもので、言うことは無い
    /// （12/22 に測った。`docs/261222_PLAN_UI_UX.md` の付録 A）。変わったかどうかは
    /// `last_changed_at` で見る。**自転車と空きのどちらが変わっても動く**ので、見ていないほうだけが
    /// 変わったときにも出ることがある（どちらの台数だったかは、応答からは分からない）。
    private static func changedNote(
        count: Int?, lastChangedAt: Date, timeline: ForecastTimeline?
    ) -> String? {
        guard let count, let timeline, let nearest = timeline.points.first,
            lastChangedAt > timeline.observedAt
        else { return nil }
        let contradicts =
            count == 0 ? nearest.display.band != .low : nearest.display.percent < evenPercent
        return contradicts ? changedText : nil
    }

    /// 五分五分（%）。
    private static let evenPercent = 50

    /// 予測が基づく観測の時刻。**大きな字（地図の行）と棒（詳細の応答）は別に届く**ので、
    /// 基の観測が違うことがある。違えば両方を言う。
    private static func footnote(headline: Headline?, timeline: ForecastTimeline?) -> String? {
        guard let timeline else { return headline.map { "\($0.display.basis)です。" } }
        guard let headline, headline.isMapArrival, headline.display.basis != timeline.basis else {
            return "\(timeline.basis)です。\(gapNote)"
        }
        return "上の可能性は \(headline.display.basis)、棒は \(timeline.basis)です。\(gapNote)"
    }
}

extension ForecastOutlook.Bars {
    /// 見通しを 1 つ出しているのに「いまは予測できません」と並べない。**ほかの時刻の話だと言う。**
    fileprivate func explained(besides headline: ForecastOutlook.Headline?) -> Self {
        guard headline != nil, case .unavailable = self else { return self }
        return .unavailable(ForecastOutlook.otherTimesUnavailableText)
    }
}
