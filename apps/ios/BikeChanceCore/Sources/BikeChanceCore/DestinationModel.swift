import Foundation
import Observation

/// 行き先を選ぶ画面の状態（開発プランの D-58。`docs/261222_PLAN_UI_UX.md` の §3.6・§3.8）。
/// 上に検索の欄、下に地図。**どちらからでも、返すポートを 1 つ選ぶ。**
///
/// 守る規則は 5 つ。
///   * **出すのは、出発と同じ事業者のポートだけ**。行程は 1 つの系統の中で完結する（W4-21）——
///     別の事業者のポートを選べてしまうと、選んだあとで断られる
///   * **出発ポートは選べない**（選んでも 400 になる）
///   * **場所を検索したら、いちばん近いポートを選んでおく。人が選んだものは上書きしない**
///   * **近いポートの一覧は、検索した場所のまわりで決める。** 地図を動かしても変わらない
///     （地図の範囲から作ると、別の場所のポートが「近いポート」として並ぶ）
///   * **選んだポートは、地図から外れても選んだまま。** 台数だけを新しい応答で直す
///
/// 地図の範囲のポートを取るのは `StationsModel`（地図の画面と同じ）。ここはその結果を受け取り
/// （`apply`）、検索した場所のまわりだけを自分で取りに行く。
@MainActor
@Observable
public final class DestinationModel {
    /// 検索で決めた場所。
    public struct Place: Equatable, Sendable {
        public let name: String
        public let coordinate: Coordinate

        public init(name: String, coordinate: Coordinate) {
            self.name = name
            self.coordinate = coordinate
        }
    }

    /// 検索のどこにいるか。**画面の状態を 1 つの列挙で持つ**（`StationsModel` と同じ）。
    public enum Search: Equatable, Sendable {
        /// 検索していない。地図のピンから選ぶ。
        case none
        /// 選んだ候補の場所を調べている（まだ名前しか分からない）。
        case locating(name: String)
        /// 場所が決まり、まわりのポートを取っている。
        case loading(Place)
        /// 近いポート。**近い順。空なら、近くに無い。**
        case found(Place, nearby: [StationCurrent])
        case failed(name: String, message: String)
    }

    /// 地図に、ポートが出ていない・古いままの理由。
    public enum MapNotice: Equatable, Sendable {
        /// 広げすぎ。**失敗ではなく操作の案内。**
        case zoomIn(String)
        /// この範囲に、同じ事業者のポートが無い。
        case noPorts(String)
        case failed(String)

        public var text: String {
            switch self {
            case .zoomIn(let text), .noPorts(let text), .failed(let text): text
            }
        }
    }

    /// 地図が映す所。
    public struct Focus: Equatable, Sendable {
        public let center: Coordinate
        /// 1 辺の広さ（度）。
        public let spanDegrees: Double

        public init(center: Coordinate, spanDegrees: Double) {
            self.center = center
            self.spanDegrees = spanDegrees
        }
    }

    public let origin: StationCurrent
    public private(set) var search: Search = .none
    public private(set) var selected: StationCurrent?
    private var notice: MapNotice?
    /// 出発と同じ事業者のフィード。**鮮度の閾値と、事業者の名前**をここから読む。
    public private(set) var feed: FeedStatus?
    /// 地図の範囲のポート。
    private var ports: [StationCurrent] = []

    private let client: V1Client

    /// 検索した場所のまわりを探す矩形の 1 辺（度）。**約 2.2 km 四方。**
    ///
    /// 代わりのポートを探す半径（400 m）より十分広く取る——目的地のすぐそばにポートが無いことは
    /// 珍しくない。広げすぎると件数の上限（1,000 件）に当たる。
    public static let searchSpanDegrees = 0.02
    /// 一覧に並べる数。**5 つ**——多いと選べず、少ないと「近くに無い」に見える。
    public static let nearbyLimit = 5
    /// 地図をいちばん寄せたときの 1 辺（度）。約 1.3 km。**まわりの道が分かる広さは残す。**
    public static let minimumSpanDegrees = 0.012

    public init(origin: StationCurrent, client: V1Client) {
        self.origin = origin
        self.client = client
    }
}

// MARK: - 画面が読むもの

extension DestinationModel {
    /// 何もしていないときの案内。
    public static let tapHint = "地図のポートを押すと、到着ポートに選べます"
    /// 候補の場所が分からなかったとき。
    public static let placeNotFoundText = "場所を特定できませんでした。"
    /// 場所を調べられなかったとき（つながらない）。**「見つからない」と混ぜない。**
    public static let lookupFailedText = "場所を検索できませんでした。通信の状態を確かめてください。"
    /// 理由の分からない失敗。
    public static let failedText = "ポートを取得できませんでした。"

    /// 事業者の名前。**まだ 1 度も取れていなければ「同じ事業者」**（内部の名前を出さない）。
    public var systemName: String { feed?.displayName ?? "同じ事業者" }

    /// 検索で決まった場所（地図に印を出す）。
    public var place: Place? {
        switch search {
        case .loading(let place), .found(let place, _): place
        case .none, .locating, .failed: nil
        }
    }

    /// 検索した場所に近いポート（近い順）。
    public var nearby: [StationCurrent] {
        if case .found(_, let nearby) = search { return nearby }
        return []
    }

    /// 一覧に並べるポート。**地図で別のポートを選んだら、先頭に足す**——一覧のどれにも印が無いのに
    /// 決めるボタンだけが押せる、を作らない（どのポートに決まるのかが分からない）。
    public var listed: [StationCurrent] {
        guard let selected, !nearby.contains(where: { $0.id == selected.id }) else { return nearby }
        return [selected] + nearby
    }

    /// 地図に出すポート。**一覧のポートと選んだポートは、地図の応答に無くても必ず出す**
    /// （表示の上限や、範囲の境で落ちることがある）。出発ポートは別の印で出すので入れない。
    public var pins: [StationCurrent] {
        let known = Set(ports.map(\.id))
        return ports + listed.filter { !known.contains($0.id) }
    }

    /// 地図の上に出す案内。**下の欄が同じことを言っていれば出さない**（同じ文を 2 つ並べない）。
    public var mapNotice: MapNotice? {
        if case .failed(_, let message) = search, notice == .failed(message) { return nil }
        if case .found(_, let nearby) = search, nearby.isEmpty, case .noPorts = notice {
            return nil
        }
        return notice
    }
}

// MARK: - 地図が映す所

extension DestinationModel {
    /// 検索した場所を真ん中に、一覧のポートが全部入る広さ。
    public var placeFocus: Focus? {
        guard let center = place?.coordinate else { return nil }
        let reach = nearby.map {
            max(abs($0.latitude - center.latitude), abs($0.longitude - center.longitude))
        }.max()
        return Focus(
            center: center,
            spanDegrees: max(Self.minimumSpanDegrees, (reach ?? 0) * 2 * Self.focusMargin))
    }

    /// 検索の答えが出たあとに、地図を引く所。**近いポートが遠いときだけ。**
    /// 待つあいだに人が別のピンを選んでいたら、動かさない（選んだピンが画面から消える）。
    public var focusAfterSearch: Focus? {
        guard let focus = placeFocus, focus.spanDegrees > Self.minimumSpanDegrees,
            selected?.id == nearby.first?.id
        else { return nil }
        return focus
    }

    /// そのポートが見えていないときに映す所。一覧のポートなら検索した場所のまわり、
    /// **地図で選んだ離れたポートなら、そのポート**（検索した場所に戻しても見えない）。
    public func focus(on port: StationCurrent) -> Focus {
        if let placeFocus, nearby.contains(where: { $0.id == port.id }) { return placeFocus }
        return Focus(center: port.coordinate, spanDegrees: Self.minimumSpanDegrees)
    }

    /// 端のピンが欄の陰に入らないように足す余白。
    private static let focusMargin = 1.2
}

// MARK: - 選ぶ

extension DestinationModel {
    /// ピンか、一覧の行が押された。
    ///
    /// - Parameter id: nil なら、地図の何も無い所。**一覧が出ているあいだは選んだままにする**
    ///   （地図を触っただけで、決めるボタンが押せなくなるのを避ける）。
    public func select(id: String?) {
        guard let id else {
            if nearby.isEmpty { selected = nil }
            return
        }
        guard id != origin.id, let port = pins.first(where: { $0.id == id }) else { return }
        selected = port
    }

    /// 検索をやめて、地図から選ぶところに戻る。
    public func clearSearch() {
        search = .none
        selected = nil
    }
}

// MARK: - 検索

extension DestinationModel {
    /// 候補が選ばれた。**場所が分かるまで、名前だけを先に出す**（押したのに何も起きない間を作らない）。
    public func locate(name: String) {
        search = .locating(name: name)
        selected = nil
    }

    /// 選ばれた候補の場所が分からなかったか、調べられなかった。
    public func locatingFailed(name: String, message: String) {
        guard search == .locating(name: name) else { return }
        search = .failed(name: name, message: message)
    }

    /// 決まった場所のまわりのポートを取り、近い順に並べる。
    ///
    /// **細かい位置は送らない**：矩形は `V1Client` が格子に丸める（CLAUDE.md §5）。
    public func search(around place: Place) async {
        search = .loading(place)
        do {
            let response = try await client.stations(
                in: place.coordinate.square(spanDegrees: Self.searchSpanDegrees),
                system: origin.systemID)
            guard search == .loading(place) else { return }  // もう別の場所を探している
            update(feedOf: response)
            let nearby = MarkerSelection.closest(
                choosable(response), to: place.coordinate, limit: Self.nearbyLimit)
            search = .found(place, nearby: nearby)
            // **いちばん近いものを選んでおく。** 待つあいだに人がピンを押していれば、そちらを残す
            selected = selected ?? nearby.first
        } catch {
            guard !Task.isCancelled, search == .loading(place) else { return }
            search = .failed(
                name: place.name, message: (error as? V1Error)?.message ?? Self.failedText)
        }
    }
}

// MARK: - 地図の範囲のポート

extension DestinationModel {
    /// 地図の範囲の応答を受け取る。
    public func apply(_ state: StationsModel.State) {
        switch state {
        case .idle, .loading: break  // 前のピンを出したままにする
        case .loaded(let response): show(response)
        case .needsZoom(let message):
            ports = []
            notice = .zoomIn(message)
        case .failed(let message): notice = .failed(message)
        }
    }

    private func show(_ response: StationsResponse) {
        let center = response.bbox.bbox.center
        ports = MarkerSelection.nearest(
            choosable(response), toLatitude: center.latitude, longitude: center.longitude)
        update(feedOf: response)
        notice = ports.isEmpty ? .noPorts("この範囲には、\(systemName)のポートがありません。") : nil
        refreshRows(from: response)
    }

    /// 一覧と選んだポートの台数を、新しい応答で直す。**顔ぶれと選択は変えない。**
    private func refreshRows(from response: StationsResponse) {
        let latest = Dictionary(
            response.stations.map { ($0.id, $0) }, uniquingKeysWith: { first, _ in first })
        if case .found(let place, let nearby) = search {
            search = .found(place, nearby: nearby.map { latest[$0.id] ?? $0 })
        }
        selected = selected.map { latest[$0.id] ?? $0 }
    }

    /// 返すポートに選べるもの：**出発と同じ事業者で、出発ポートではない**。
    private func choosable(_ response: StationsResponse) -> [StationCurrent] {
        response.stations.filter { $0.systemID == origin.systemID && $0.id != origin.id }
    }

    private func update(feedOf response: StationsResponse) {
        feed = response.feeds.first { $0.systemID == origin.systemID } ?? feed
    }
}
