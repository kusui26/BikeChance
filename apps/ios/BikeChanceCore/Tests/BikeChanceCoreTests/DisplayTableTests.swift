import Foundation
import Testing

@testable import BikeChanceCore

/// **表示の表**（リポジトリの `fixtures/display/`。開発プランの D-61）。
///
/// 同じ応答から、iPhone（Swift）と Web（TypeScript）が**同じ数と言葉**を出すことを、同じ表で確かめる。
/// 丸めの式の書き方が違うだけで段まで変わる（0.575 は `×100÷5` なら 55%、`×20` なら 60%）ので、
/// 片方だけを直したときに、どちらかの試験が落ちるようにしておく。
///
/// * `cases.json` … 場面（`/v1` の実応答の名前と、そこからの変更・いまの時刻・選び方）
/// * `expected.json`・`percent.json` … **この Swift が書き出した答え**。言葉や決まりを変えたら、
///   `RECORD_DISPLAY_TABLE=1 swift test --filter DisplayTableTests` で書き直し、Web の試験も通す
@Suite("表示の表（Web と共通）")
struct DisplayTableTests {
    @Test("確率の 1,001 通りで、% と段が表と同じ")
    func percents() throws {
        try DisplayTable.compare(["runs": DisplayTable.percentRuns()], with: "percent.json")
    }

    @Test("ポート・行程・ふだんの傾向の、すべての場面が表と同じ")
    func cases() throws {
        let table = try DisplayTable.cases()
        try DisplayTable.compare(
            [
                "ports": try table.items("ports").map(DisplayTable.port),
                "trips": try table.items("trips").map(DisplayTable.trip),
                "trends": try table.items("trends").map(DisplayTable.trend),
            ], with: "expected.json")
    }
}

/// 表の読み書きと、場面から答えを作る所。
private enum DisplayTable {
    typealias Object = [String: Any]

    static let locale = Locale(identifier: "ja_JP")
    static let timeZone = TrendHeatmap.timeZone

    /// `apps/ios/BikeChanceCore/Tests/BikeChanceCoreTests/` から 5 つ上がリポジトリの根。
    static var directory: URL {
        (0..<6).reduce(URL(filePath: #filePath)) { url, _ in url.deletingLastPathComponent() }
            .appending(path: "fixtures/display")
    }

    static func cases() throws -> Object {
        try object(Data(contentsOf: directory.appending(path: "cases.json")))
    }

    static func object(_ data: Data) throws -> Object {
        try #require(JSONSerialization.jsonObject(with: data) as? Object)
    }

    /// 書き出すときは書き、そうでなければ比べる。**並べ替えた JSON の字で比べる**
    /// （食い違った所が、試験の出力にそのまま出る）。
    static func compare(_ value: Object, with name: String) throws {
        let url = directory.appending(path: name)
        let options: JSONSerialization.WritingOptions = [
            .prettyPrinted, .sortedKeys, .withoutEscapingSlashes,
        ]
        let actual = try JSONSerialization.data(withJSONObject: value, options: options)
        if ProcessInfo.processInfo.environment["RECORD_DISPLAY_TABLE"] == "1" {
            try (actual + Data("\n".utf8)).write(to: url)
        }
        let expected = try JSONSerialization.data(
            withJSONObject: object(Data(contentsOf: url)), options: options)
        #expect(
            String(decoding: actual, as: UTF8.self) == String(decoding: expected, as: UTF8.self))
    }

    /// 0.000〜1.000 を、同じ % が続くまとまりにする（`from`・`to` は 1/1000 の単位）。
    /// **境目がそのまま読める形**にしてある。
    static func percentRuns() -> [Object] {
        let all = (0...1000).map { ($0, ForecastDisplay.percent(of: Double($0) / 1000)) }
        return Dictionary(grouping: all, by: \.1).values
            .map { run in (from: run.map(\.0).min()!, to: run.map(\.0).max()!, percent: run[0].1) }
            .sorted { $0.from < $1.from }
            .map { run in
                [
                    "from": run.from, "to": run.to, "percent": run.percent,
                    "band": ProbabilityBand.of(percent: run.percent).label,
                ]
            }
    }

    // MARK: - 場面から答えを作る

    static func port(_ item: Object) throws -> Object {
        let response = try decoded(StationDetailResponse.self, item)
        let (now, intent) = (try date(item, "now"), try intent(item))
        let arrival = try optionalDate(item, "arrival")
        let detail = StationDetail(
            station: response.station, feed: response.feed, attribution: nil, now: now)
        let outlook = ForecastOutlook.make(
            station: response.station, feed: response.feed, arrival: arrival,
            response: .loaded(response), intent: intent, picked: try optionalDate(item, "picked"),
            now: now, locale: locale, timeZone: timeZone)
        return [
            "case": try text(item, "name"),
            "name": detail.name,
            "system_name": detail.systemName,
            "freshness": detail.freshness.label,
            "counts": detail.availability.map(count),
            "capacity": detail.facts[0].value,
            "headline": orNull(outlook.headline.map(headline)),
            "bars": bars(outlook.bars),
            "map_mark_index": orNull(outlook.mapMarkIndex),
            "changed_note": orNull(outlook.changedNote),
            "footnote": orNull(outlook.footnote),
        ]
    }

    static func trip(_ item: Object) throws -> Object {
        let plan = TripPlan(
            response: try decoded(TripCheckResponse.self, item), now: try date(item, "now"),
            locale: locale, timeZone: timeZone)
        return [
            "case": try text(item, "name"),
            "from": endpoint(plan.from),
            "to": endpoint(plan.to),
            "ride": ["label": plan.ride.label, "note": orNull(plan.ride.note)],
            "outcome": outcome(plan.outcome),
            "basis": orNull(plan.basis),
        ]
    }

    static func trend(_ item: Object) throws -> Object {
        let state = TrendHeatmapState.make(
            detail: try decoded(StationDetailResponse.self, item), intent: try intent(item),
            now: try date(item, "now"))
        guard let heatmap = state.heatmap else {
            return ["case": try text(item, "name"), "unavailable": TrendHeatmap.unavailableText]
        }
        return [
            "case": try text(item, "name"),
            "title": heatmap.title,
            "footnote": heatmap.footnote,
            "current": orNull(
                heatmap.current.map { ["date": $0.date, "hour": $0.hour] as Object }),
            "rows": heatmap.rows.map(row),
        ]
    }

    // MARK: - 部品

    /// JSON に書ける形にする（無い値は null）。
    private static func orNull(_ value: Any?) -> Any { value ?? NSNull() }

    private static func count(_ availability: Availability) -> Object {
        [
            "title": availability.title, "value": availability.value,
            "unit": orNull(availability.unit),
            "caution": orNull(availability.caution),
        ]
    }

    private static func display(_ display: ForecastDisplay) -> Object {
        [
            "arrival": display.arrival, "headline": display.headline, "percent": display.percent,
            "band": display.band.label, "basis": display.basis,
            "is_reference": display.isReference,
        ]
    }

    private static func headline(_ headline: ForecastOutlook.Headline) -> Object {
        display(headline.display).merging(["is_map_arrival": headline.isMapArrival]) { $1 }
    }

    private static func bars(_ bars: ForecastOutlook.Bars) -> Object {
        switch bars {
        case .loading: ["kind": "loading"]
        case .failed(let message): ["kind": "failed", "message": message]
        case .unavailable(let message): ["kind": "unavailable", "message": message]
        case .available(let timeline):
            [
                "kind": "available",
                "points": timeline.points.map {
                    [
                        "clock": $0.clock, "percent": $0.display.percent,
                        "band": $0.display.band.label,
                    ]
                },
            ]
        }
    }

    private static func forecast(_ state: ForecastState) -> Object {
        switch state {
        case .available(let value): display(value)
        case .unavailable(let message): ["message": message]
        case .notRequested: ["message": NSNull()]
        }
    }

    private static func endpoint(_ endpoint: TripEndpoint) -> Object {
        [
            "name": endpoint.name, "clock": endpoint.clock,
            "forecast": forecast(endpoint.forecast), "count": count(endpoint.count),
            "freshness": endpoint.freshness.label,
            "alternatives": endpoint.alternatives.map {
                ["name": $0.name, "distance": $0.distance, "forecast": forecast($0.forecast)]
            },
        ]
    }

    private static func outcome(_ state: TripOutcomeState) -> Object {
        switch state {
        case .unavailable(let message): ["message": message]
        case .available(let value):
            [
                "window": value.window, "headline": value.headline, "percent": value.percent,
                "band": value.band.label, "notice": value.notice,
                "is_reference": value.isReference,
            ]
        }
    }

    private static func row(_ row: TrendHeatmap.Row) -> Object {
        let kind =
            switch row.kind {
            case .weekday: "weekday"
            case .saturday: "saturday"
            case .sundayOrHoliday: "sunday_or_holiday"
            }
        return [
            "date": row.date, "date_text": row.dateText, "weekday_text": row.weekdayText,
            "kind": kind, "percents": row.cells.map { orNull($0.percent) },
            "past": row.cells.filter(\.isPast).count, "summary": row.accessibilitySummary,
            "first_cell": row.cells.first?.text ?? "",
        ]
    }

    // MARK: - 場面を読む

    static func decoded<T: Decodable>(_ type: T.Type, _ item: Object) throws -> T {
        let raw = try object(ContractTests.fixture(text(item, "response")))
        let patches = try #require(item["patches"] as? [Object])
        let body = try patches.reduce(raw as Any) { node, patch in
            let path = try #require(patch["path"] as? [Any])
            return try replaced(node, at: path[...], with: patch["value"] ?? NSNull())
        }
        return try V1Client.decoded(type, from: JSONSerialization.data(withJSONObject: body))
    }

    /// 道をたどって 1 か所だけを置き換える（道は、名前か番号の並び）。
    private static func replaced(_ node: Any, at path: ArraySlice<Any>, with value: Any) throws
        -> Any
    {
        guard let key = path.first else { return value }
        if let name = key as? String {
            var object = try #require(node as? Object)
            object[name] = try replaced(object[name] ?? NSNull(), at: path.dropFirst(), with: value)
            return object
        }
        var list = try #require(node as? [Any])
        let index = try #require(key as? Int)
        list[index] = try replaced(list[index], at: path.dropFirst(), with: value)
        return list
    }

    static func text(_ item: Object, _ key: String) throws -> String {
        try #require(item[key] as? String)
    }

    static func date(_ item: Object, _ key: String) throws -> Date {
        try Date(
            text(item, key), strategy: Date.ISO8601FormatStyle(includingFractionalSeconds: true))
    }

    static func optionalDate(_ item: Object, _ key: String) throws -> Date? {
        item[key] is String ? try date(item, key) : nil
    }

    static func intent(_ item: Object) throws -> RideIntent {
        try text(item, "intent") == "return" ? .returnBike : .borrow
    }
}

extension [String: Any] {
    fileprivate func items(_ key: String) throws -> [[String: Any]] {
        try #require(self[key] as? [[String: Any]])
    }
}
