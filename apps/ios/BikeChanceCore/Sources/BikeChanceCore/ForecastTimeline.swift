import Foundation

/// ポートの画面の「これから 3 時間」に並べる、予測のある時刻ごとの 1 つずつ（開発プランの D-58。
/// 版 1.0 の点のグラフ（iOS-3）から、数字つきの棒に変えた）。
///
/// **線でつながない。** 曲線は補間していない生の 10 点で（契約 16）、水平の境目では
/// 森と B3 が切り替わって段が立つ（W7 プラン §10.2 の 7。境目で 0.1 以上跳ぶ曲線が 6.4%）。
/// なめらかな線にすると、その段が「この時刻に自転車が減る」という動きに見える——
/// 到着時刻ごとに 1 本ずつ立て、**棒のない時刻は予測していない**と添える（`ForecastOutlook`）。
///
/// 守る規則は 5 つ。**判断はすべてここに置き、View は並べるだけにする**（`StationDetail` と同じ）。
///   * **丸め・帯・言い回しは地図と同じ**（`ForecastDisplay` を通す。5% 刻み・上限 99%）
///   * **フィードが滞っていれば出さない**（地図・お気に入りと同じ判断）
///   * **過ぎた到着時刻の点は出さない**（起点は 5 分の格子で、応答は CDN に最大 3 分留まる）
///   * **予測には、基づく観測の時刻を添える**（契約 43）
///   * **長さのそろわない曲線・時刻の順に並ばない曲線は読まない**（欠けた表から数を作らない）
public struct ForecastTimeline: Equatable, Sendable {
    /// 到着時刻 1 つぶん。画面では棒 1 本になる。
    public struct Point: Equatable, Sendable, Identifiable {
        /// この点が指す到着の**絶対時刻**（曲線の `generated_at` ＋ 水平）。
        public let arrival: Date
        /// 棒の下の時刻（「14:35」）。
        public let clock: String
        /// 地図と同じ見せ方。`percent` が棒の高さ、`band` が色になる。
        public let display: ForecastDisplay

        public var id: Date { arrival }

        /// 読み上げ用。**「参考値」は棒ごとに言わない**（10 回繰り返さない。大きな字で 1 度言う）。
        public var accessibilityLabel: String {
            "\(display.arrival)、\(display.headline)、\(display.band.label)"
        }
    }

    /// **時刻の順。過ぎた到着は入らない。** 1 つ以上ある。
    public let points: [Point]
    /// 予測が基づく観測の時刻。
    public let observedAt: Date
    /// 「13:00 時点の観測にもとづく予測」（契約 43）。
    public let basis: String
}

extension ForecastTimeline {
    /// 曲線から作る。**`cutoff` より後の点が 1 つも無ければ nil**（出せる予測が無い）。
    init?(
        curve: ForecastCurve,
        intent: RideIntent,
        cutoff: Date,
        locale: Locale,
        timeZone: TimeZone
    ) {
        let points = ForecastTimeline.points(
            of: curve, intent: intent, after: cutoff, locale: locale, timeZone: timeZone)
        guard !points.isEmpty else { return nil }
        self.points = points
        self.observedAt = curve.baseObservedAt
        self.basis = ForecastDisplay.basisText(
            curve.baseObservedAt, locale: locale, timeZone: timeZone)
    }

    /// 1 つの水平を 1 つの点にする。**`cutoff` 以前の到着は入れない**（過ぎた時刻の予測は出さない）。
    static func points(
        of curve: ForecastCurve,
        intent: RideIntent,
        after cutoff: Date,
        locale: Locale,
        timeZone: TimeZone
    ) -> [Point] {
        curve.horizonsMinutes.indices.compactMap { index in
            guard let arrival = curve.arrival(at: index), arrival > cutoff,
                let probability = curve.probability(for: intent, at: index)
            else { return nil }
            return Point(
                arrival: arrival,
                clock: Arrival.axisText(arrival, locale: locale, timeZone: timeZone),
                display: ForecastDisplay(
                    probability: probability, intent: intent, confidence: curve.confidence,
                    arrival: arrival, basis: curve.baseObservedAt,
                    locale: locale, timeZone: timeZone))
        }
    }

    /// その時刻に**いちばん近い点**。同じ近さなら手前（早く着くほうの見通しを言う）。
    public func nearestPoint(to arrival: Date) -> Point? {
        points.min { left, right in
            let leftGap = abs(left.arrival.timeIntervalSince(arrival))
            let rightGap = abs(right.arrival.timeIntervalSince(arrival))
            return (leftGap, left.arrival) < (rightGap, right.arrival)
        }
    }

    /// その時刻が**どの点の後ろに入るか**（この添字の点と、次の点のあいだ）。
    /// はじめの点より前・最後の点より後なら nil。
    public func gapIndex(for arrival: Date) -> Int? {
        guard let last = points.last, arrival < last.arrival else { return nil }
        return points.lastIndex { $0.arrival <= arrival }
    }
}

/// 到着時刻ごとの予測を出せるかどうか。**出せない理由は地図と同じ 2 つの文言に畳む**（W4-02）。
public enum ForecastTimelineState: Equatable, Sendable {
    case unavailable(String)
    case available(ForecastTimeline)

    public var timeline: ForecastTimeline? {
        if case .available(let timeline) = self { return timeline }
        return nil
    }
}

extension ForecastTimelineState {
    /// 詳細の応答から、到着時刻ごとの点を組み立てる。
    ///
    /// - Parameter now: 端末の「いま」。**過ぎた点を落とすためだけに使う**——点の時刻は応答が持つ
    ///   （端末の時計から数え直さない。W4 プラン §12 の 114）。**応答の時刻より前には
    ///   しない**：端末の時計が遅れていても、サーバーが応答を作った時刻はもう過ぎている。
    public static func make(
        detail: StationDetailResponse,
        intent: RideIntent,
        now: Date,
        locale: Locale = .current,
        timeZone: TimeZone = .current
    ) -> ForecastTimelineState {
        // **フィードが滞っていれば予測を隠す**（`ForecastState.make` と同じ判断）
        if detail.feed?.isStale == true { return .unavailable(ForecastState.staleFeedText) }
        guard let curve = detail.forecastCurve, curve.lengthsMatch, curve.horizonsIncrease,
            let timeline = ForecastTimeline(
                curve: curve, intent: intent, cutoff: max(now, detail.generatedAt),
                locale: locale, timeZone: timeZone)
        else { return .unavailable(ForecastState.unavailableText) }
        return .available(timeline)
    }
}
