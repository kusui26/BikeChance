import Foundation

/// いま返せるか（行き先の地図のピンの色と、その説明。開発プランの D-58）。
///
/// **予測ではなく実測。** 着く時刻は選んだポートまでの所要で決まるので、選ぶ前の地図には確率を
/// 塗らない（1 つの時刻で塗ると、遠いポートの色が別の時刻の話になる）。確率は次の画面で出す。
public enum ReturnNow: Equatable, Sendable, CaseIterable, Identifiable {
    case available
    case unavailable
    /// 未観測・鮮度切れ・返却できるか分からない。**「返せない」と混ぜない。**
    case unknown

    public var id: Self { self }

    /// 色の説明。
    public var label: String {
        switch self {
        case .available: "いま返せる"
        case .unavailable: "返せない"
        case .unknown: "不明"
        }
    }
}

extension StationCurrent {
    /// いま返せるか。**鮮度が切れていれば「不明」**（古い値を現在値として塗らない）。
    public func returnNow(feed: FeedStatus?, now: Date) -> ReturnNow {
        guard freshness(feed: feed, now: now).isPresentable, let canReturnNow else {
            return .unknown
        }
        return canReturnNow ? .available : .unavailable
    }
}

/// 検索した場所に近いポートの 1 行。**判断はここに置き、View は並べるだけにする。**
public struct DestinationRow: Equatable, Sendable, Identifiable {
    public let id: String
    public let name: String
    /// 「いま 返せる 3」。**観測の時刻は、一覧の下にまとめて出す**（どの行も同じフィード）。
    public let count: String
    /// 返却が止まっている理由（「返却停止中」）。
    public let caution: String?
    /// 「約 210 m」。**直線の距離**で、歩く道のりではない。
    public let distance: String
    public let returnNow: ReturnNow

    /// 読み上げ用。**名前 → いま返せる数 → 距離。**
    public var accessibilityLabel: String {
        let spoken = count.replacing(StationDetail.unknownValue, with: "不明")
        return [name, spoken, caution, "直線で\(distance)"].compactMap { $0 }
            .joined(separator: "、")
    }
}

extension DestinationRow {
    public init(port: StationCurrent, from place: Coordinate, feed: FeedStatus?, now: Date) {
        let freshness = port.freshness(feed: feed, now: now)
        self.id = port.id
        self.name = port.name ?? "（名称未取得）"
        self.count = "いま 返せる \(port.countText(for: .returnBike, freshness: freshness))"
        self.caution = port.stopNote(for: .returnBike)
        self.distance = DestinationRow.distanceText(
            meters: place.distanceMeters(to: port.coordinate))
        self.returnNow = port.returnNow(feed: feed, now: now)
    }

    /// 直線の距離。**10 m 刻み**（検索した場所の位置そのものが、建物 1 つぶんは粗い）。
    /// 1 km から先は 0.1 km 刻み。
    static func distanceText(meters: Double) -> String {
        let rounded = Int((meters / metersStep).rounded()) * Int(metersStep)
        guard rounded >= metersPerKilometer else { return "約 \(rounded) m" }
        return String(format: "約 %.1f km", meters / Double(metersPerKilometer))
    }

    private static let metersStep = 10.0
    private static let metersPerKilometer = 1000
}

extension FeedStatus {
    /// フィード全体の鮮度。**ポートごとの鮮度と同じ言い方**で出す（行き先の一覧の下にまとめて添える）。
    public func freshness(now: Date) -> Freshness {
        guard let dataUpdatedAt else { return .unknown }
        let age = max(0, now.timeIntervalSince(dataUpdatedAt))
        let isOld = isStale || age > TimeInterval(staleAfterSeconds)
        return isOld ? .stale(age: age) : .fresh(age: age)
    }
}
