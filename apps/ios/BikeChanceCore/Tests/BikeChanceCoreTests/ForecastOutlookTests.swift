import Foundation
import Testing

@testable import BikeChanceCore

/// ポートの画面の「これから 3 時間」（`ForecastOutlook.swift`、開発プランの D-58）。
///
/// **主題は「大きな字が何の話をしているかを、取り違えさせないこと」。** 地図で選んだ到着・押した棒・
/// いちばん近い棒のどれを言っているのか、どの観測に基づくのか、いまの台数と食い違って見えるのは
/// なぜか——画面はここで決めたとおりに並べるだけである。
///
/// フィクスチャは `station_detail.json`（2026-09-13、ドコモ 1。12:45:10 の応答。起点は 12:40、
/// 基の観測は 12:39:57。自転車 10・空き 0）。
@Suite("これから 3 時間")
struct ForecastOutlookTests {
    static let jst = ForecastTimelineTests.jst
    static let ja = ForecastTimelineTests.ja

    static func detail() throws -> StationDetailResponse { try ForecastTimelineTests.detail() }

    /// 曲線の起点（12:40）から `minutes` 分後。
    static func atCurve(_ minutes: Int) -> Date { ForecastTimelineTests.atCurve(minutes) }

    /// 地図の行。**台数と、地図で選んだ到着の予測はこちらが持つ。**
    static func row(
        bikes: Int? = 10,
        docks: Int? = 0,
        isRenting: Bool? = true,
        changedAt: Date? = nil,
        observedAt: Date? = nil,
        forecast: StationForecast? = nil
    ) throws -> StationCurrent {
        let base = try detail().station
        return StationCurrent(
            systemID: base.systemID, stationID: base.stationID, name: base.name,
            latitude: base.latitude, longitude: base.longitude, capacity: base.capacity,
            capacityEstimate: base.capacityEstimate, capacityDays: base.capacityDays,
            capacityUnbounded: base.capacityUnbounded, bikes: bikes, docks: docks,
            isInstalled: base.isInstalled, isRenting: isRenting, isReturning: base.isReturning,
            isPresent: base.isPresent, observedAt: observedAt ?? base.observedAt,
            lastChangedAt: changedAt ?? base.lastChangedAt, forecast: forecast)
    }

    /// 地図で選んだ到着の予測（サーバーが補間した 1 点）。
    static func mapForecast(
        bike: Double = 0.8, dock: Double = 0.4, confidence: Int = 3, basis: Date? = nil
    ) throws -> StationForecast {
        let curve = try #require(try detail().forecastCurve)
        return StationForecast(
            rentProbability: bike, returnProbability: dock, confidence: confidence,
            baseObservedAt: basis ?? curve.baseObservedAt, modelVersion: curve.modelVersion)
    }

    static func feed(stale: Bool = false) throws -> FeedStatus {
        let base = try #require(try detail().feed)
        return FeedStatus(
            systemID: base.systemID, displayName: base.displayName,
            dataUpdatedAt: base.dataUpdatedAt,
            expectedCadenceSeconds: base.expectedCadenceSeconds,
            staleAfterSeconds: base.staleAfterSeconds, isStale: stale,
            capacityIsDynamic: base.capacityIsDynamic)
    }

    static func outlook(
        _ station: StationCurrent? = nil,
        feedIsStale: Bool = false,
        arrival: Date? = nil,
        response: StationDetailModel.State? = nil,
        intent: RideIntent = .borrow,
        picked: Date? = nil,
        now: Date? = nil
    ) throws -> ForecastOutlook {
        let detail = try detail()
        return ForecastOutlook.make(
            station: try station ?? row(), feed: try feed(stale: feedIsStale), arrival: arrival,
            response: response ?? .loaded(detail), intent: intent, picked: picked,
            now: now ?? detail.generatedAt, locale: ja, timeZone: jst)
    }

    // MARK: - 大きな字が何を言うか

    @Test("見出しは予測の端（180 分）から組む")
    func theHeaderNamesTheHorizon() {
        #expect(ForecastOutlook.header == "これから 3 時間")
    }

    @Test("**到着を選んでいなければ、いちばん近い棒**（過ぎた棒ではない）")
    func startsWithTheNearestBar() throws {
        let outlook = try Self.outlook()
        let headline = try #require(outlook.headline)
        #expect(headline.bar == Self.atCurve(10))
        #expect(!headline.isMapArrival)
        #expect(headline.display.arrival == "12:50 到着")
        #expect(outlook.mapMarkIndex == nil)
    }

    @Test("**地図で到着を選んでいれば、その時刻**（ピンと同じ値。棒は無いので、点線の所を言う）")
    func startsWithTheArrivalChosenOnTheMap() throws {
        let station = try Self.row(forecast: try Self.mapForecast(bike: 0.8))
        let outlook = try Self.outlook(station, arrival: Self.atCurve(50))
        let headline = try #require(outlook.headline)
        #expect(headline.isMapArrival)
        #expect(headline.bar == nil)
        #expect(headline.display.headline == "借りられる可能性 80%")
        #expect(headline.display.arrival == "13:30 到着")
        #expect(outlook.mapMarkIndex == 4, "13:25（45 分）と 13:40（60 分）の棒のあいだ")
    }

    @Test("**地図で選んだ到着が棒の範囲の外なら、点線は引かない**（大きな字は出す）")
    func noMarkOutsideTheBars() throws {
        let station = try Self.row(forecast: try Self.mapForecast())
        let outlook = try Self.outlook(station, arrival: Self.atCurve(185))
        #expect(outlook.headline?.isMapArrival == true)
        #expect(outlook.mapMarkIndex == nil)
    }

    @Test("**地図の行に予測が無ければ、いちばん近い棒**（到着を選んでいても）")
    func fallsBackToTheNearestBar() throws {
        let outlook = try Self.outlook(try Self.row(forecast: nil), arrival: Self.atCurve(50))
        #expect(outlook.headline?.bar == Self.atCurve(10))
        #expect(outlook.mapMarkIndex == nil, "大きな字が棒の話のときは、点線を引かない")
    }

    @Test("借りると返すで別の数を言う（地図で選んだ到着も、棒も）")
    func followsTheIntent() throws {
        let station = try Self.row(forecast: try Self.mapForecast(bike: 0.8, dock: 0.4))
        let map = try Self.outlook(station, arrival: Self.atCurve(50), intent: .returnBike)
        #expect(map.headline?.display.headline == "返せる可能性 40%")
        let bar = try Self.outlook(intent: .returnBike)
        #expect(bar.headline?.display.headline == "返せる可能性 0%")
    }

    // MARK: - 棒を押す

    @Test("**押した棒の話になる**（地図で選んだ到着より先）")
    func thePickedBarComesFirst() throws {
        let station = try Self.row(forecast: try Self.mapForecast())
        let outlook = try Self.outlook(
            station, arrival: Self.atCurve(50), picked: Self.atCurve(120))
        #expect(outlook.headline?.bar == Self.atCurve(120))
        #expect(outlook.mapMarkIndex == nil)
    }

    @Test("**同じ棒をもう一度押すと、はじめの時刻に戻る**")
    func tappingTheSameBarReturns() throws {
        let station = try Self.row(forecast: try Self.mapForecast())
        let bar = Self.atCurve(120)
        let before = try Self.outlook(station, arrival: Self.atCurve(50))
        let picked = before.picked(afterTapping: bar, previous: nil)
        #expect(picked == bar)
        let after = try Self.outlook(station, arrival: Self.atCurve(50), picked: picked)
        #expect(after.picked(afterTapping: bar, previous: picked) == nil)
        #expect(after.picked(afterTapping: Self.atCurve(60), previous: picked) == Self.atCurve(60))
    }

    @Test("**予測が新しくなって棒の時刻がずれたら、いちばん近い棒に移る**（5 分ずつ進む）")
    func thePickFollowsTheTimeAcrossARefresh() throws {
        // 次の周期の曲線：起点が 5 分進む（棒は 10・15・20・25・35・50・65・95・125・185 分）
        let next = try ForecastTimelineTests.curveChanged { curve in
            curve["generated_at"] = "2026-09-13T03:45:00.000Z"
            curve["base_observed_at"] = "2026-09-13T03:44:06.000Z"
        }
        let outlook = try Self.outlook(response: .loaded(next), picked: Self.atCurve(60))
        #expect(outlook.headline?.bar == Self.atCurve(65))
        #expect(outlook.headline?.display.arrival == "13:45 到着", "移った先の時刻を、そのまま言う")
        #expect(
            outlook.picked(afterTapping: Self.atCurve(65), previous: Self.atCurve(60)) == nil,
            "移った先の棒を押しても、はじめの時刻に戻る")
    }

    @Test("**押した棒の時刻が過ぎたら、残っているはじめの棒**")
    func aPassedPickMovesToTheFirstBar() throws {
        let outlook = try Self.outlook(picked: Self.atCurve(10), now: Self.atCurve(12))
        #expect(outlook.headline?.bar == Self.atCurve(15))
    }

    // MARK: - 棒が出せないとき

    @Test("**取れるまでと、取れなかったときも、地図で選んだ到着の見通しは出す**")
    func keepsTheMapArrivalWithoutBars() throws {
        let station = try Self.row(forecast: try Self.mapForecast())
        for state in [StationDetailModel.State.loading, .failed("通信に失敗しました。")] {
            let outlook = try Self.outlook(station, arrival: Self.atCurve(50), response: state)
            #expect(outlook.headline?.display.percent == 80)
            #expect(outlook.mapMarkIndex == nil)
            #expect(outlook.footnote == "12:39 時点の観測にもとづく予測です。")
        }
        let failed = try Self.outlook(station, response: .failed("通信に失敗しました。"))
        #expect(failed.bars == .failed("通信に失敗しました。"), "理由はそのまま出す")
        #expect(failed.headline == nil, "到着を選んでいなければ、言えることが無い")
        #expect(failed.footnote == nil)
    }

    @Test("**棒が 1 本も無いときの言い方**：見通しを出しているなら「ほかの時刻の」と言う")
    func explainsMissingBars() throws {
        let missing = StationDetailModel.State.loaded(
            try ForecastTimelineTests.detail("station_detail_no_forecast"))
        #expect(
            try Self.outlook(response: missing).bars
                == .unavailable(ForecastState.unavailableText))
        let station = try Self.row(forecast: try Self.mapForecast())
        let withMap = try Self.outlook(station, arrival: Self.atCurve(50), response: missing)
        #expect(withMap.bars == .unavailable(ForecastOutlook.otherTimesUnavailableText))
        #expect(withMap.headline?.display.percent == 80)
    }

    @Test("**地図の行のフィードが滞っていれば、取れている棒も隠す**（地図のほうが新しい）")
    func hidesEverythingWhenTheFeedIsStale() throws {
        let station = try Self.row(forecast: try Self.mapForecast())
        let outlook = try Self.outlook(
            station, feedIsStale: true, arrival: Self.atCurve(50), picked: Self.atCurve(60))
        #expect(outlook.bars == .unavailable(ForecastState.staleFeedText))
        #expect(outlook.headline == nil)
        #expect(outlook.changedNote == nil)
        #expect(outlook.footnote == nil)
    }

    @Test("**台数が出せなくても予測は出す**（現在値とは別の情報）")
    func theForecastSurvivesUnknownCounts() throws {
        let outlook = try Self.outlook(try Self.row(bikes: nil, docks: nil))
        #expect(outlook.headline?.display.percent == ForecastDisplay.maxPercent)
        #expect(outlook.changedNote == nil)
    }

    // MARK: - いまの台数との食い違い

    /// 曲線の借りられる確率を全部 `probability` にした応答。
    static func flat(_ probability: Double) throws -> StationDetailModel.State {
        .loaded(
            try ForecastTimelineTests.curveChanged { curve in
                let count = try #require(curve["horizons_min"] as? [Int]).count
                curve["p_bike"] = Array(repeating: probability, count: count)
            })
    }

    /// 食い違いの 1 行が出るか。基の観測は 12:39:57（起点の 3 秒前）。
    static func warns(
        bikes: Int?, probability: Double, changedMinutes: Int = 3, isRenting: Bool? = true
    ) throws -> Bool {
        let station = try row(
            bikes: bikes, isRenting: isRenting, changedAt: atCurve(changedMinutes))
        let note = try outlook(station, response: try flat(probability)).changedNote
        #expect(note == nil || note == ForecastOutlook.changedText)
        return note != nil
    }

    @Test("**0 台なのに借りられそう・台数があるのに望み薄、のどちらでも言う**")
    func warnsWhenTheCountContradictsTheForecast() throws {
        #expect(try Self.warns(bikes: 0, probability: 0.9))
        #expect(try Self.warns(bikes: 0, probability: 0.6), "60% は「余裕を持って」")
        #expect(try !Self.warns(bikes: 0, probability: 0.55), "0 台で低い。食い違っていない")
        #expect(try Self.warns(bikes: 1, probability: 0.05), "0 台のときに作った予測に見える")
        #expect(try Self.warns(bikes: 1, probability: 0.45))
        #expect(try !Self.warns(bikes: 1, probability: 0.5), "1 台で五分五分は、自然な予測")
        #expect(try !Self.warns(bikes: 1, probability: 0.9))
    }

    @Test("**台数が後から変わっていなければ言わない**（「戻ってきそう」という予測そのもの）")
    func staysQuietWhenTheCountHasNotChanged() throws {
        #expect(try !Self.warns(bikes: 0, probability: 0.9, changedMinutes: -10))
        #expect(try !Self.warns(bikes: 2, probability: 0.3, changedMinutes: -10))
    }

    @Test("**台数を出していなければ言わない**（未観測・貸出停止・鮮度切れ）")
    func staysQuietWithoutAPresentableCount() throws {
        #expect(try !Self.warns(bikes: nil, probability: 0.9))
        #expect(try !Self.warns(bikes: 0, probability: 0.9, isRenting: false))
        let old = try Self.row(bikes: 0, changedAt: Self.atCurve(1), observedAt: Self.atCurve(-10))
        #expect(try Self.outlook(old, response: try Self.flat(0.9)).changedNote == nil)
    }

    // MARK: - 棒に追いついてほしい観測

    @Test("**地図の行の予測と、食い違って見える台数の変化に、棒を追いつかせる**")
    func asksForAForecastThatCatchesUp() throws {
        #expect(try Self.outlook().wantedBasis == nil, "食い違っていなければ、急がない")
        // 地図で到着を選んでいれば、その予測の観測まで
        let map = try Self.row(forecast: try Self.mapForecast(basis: Self.atCurve(4)))
        #expect(try Self.outlook(map, arrival: Self.atCurve(50)).wantedBasis == Self.atCurve(4))
        // 台数が後から変わって食い違っていれば、変わった時刻まで
        let changed = try Self.row(bikes: 0, changedAt: Self.atCurve(3))
        let outlook = try Self.outlook(changed, response: try Self.flat(0.9))
        #expect(outlook.changedNote != nil)
        #expect(outlook.wantedBasis == Self.atCurve(3))
        // 両方あれば、新しいほう
        let both = try Self.row(
            bikes: 0, changedAt: Self.atCurve(5),
            forecast: try Self.mapForecast(basis: Self.atCurve(4)))
        #expect(
            try Self.outlook(both, arrival: Self.atCurve(50), response: try Self.flat(0.9))
                .wantedBasis == Self.atCurve(5))
    }

    // MARK: - 予測の時刻

    @Test("**予測には、基づく観測の時刻と、棒のない時刻のことを添える**（契約 43）")
    func theFootnoteCarriesTheBasis() throws {
        #expect(
            try Self.outlook().footnote == "12:39 時点の観測にもとづく予測です。棒のない時刻は予測していません。")
        // 地図の行の予測が同じ観測に基づくなら、1 度だけ言う
        let same = try Self.row(forecast: try Self.mapForecast())
        #expect(
            try Self.outlook(same, arrival: Self.atCurve(50)).footnote
                == "12:39 時点の観測にもとづく予測です。棒のない時刻は予測していません。")
    }

    @Test("**大きな字と棒で基の観測が違えば、両方の時刻を言う**（別に届く 2 つの応答）")
    func theFootnoteNamesBothBases() throws {
        let newer = try Self.row(forecast: try Self.mapForecast(basis: Self.atCurve(4)))
        let outlook = try Self.outlook(newer, arrival: Self.atCurve(50))
        #expect(
            outlook.footnote
                == "上の可能性は 12:44 時点の観測にもとづく予測、棒は 12:39 時点の観測にもとづく予測です。棒のない時刻は予測していません。")
        let picked = try Self.outlook(newer, arrival: Self.atCurve(50), picked: Self.atCurve(60))
        #expect(
            picked.footnote == "12:39 時点の観測にもとづく予測です。棒のない時刻は予測していません。",
            "棒の話をしているあいだは、棒の時刻だけ")
    }

    // MARK: - 読み上げ

    @Test("**読み上げは、地図で選んだ時刻かどうかから言う**。確度が低ければ「参考値」も")
    func speaksWhatTheHeadlineIsAbout() throws {
        let station = try Self.row(forecast: try Self.mapForecast(bike: 0.8, confidence: 1))
        let map = try Self.outlook(station, arrival: Self.atCurve(50)).headline
        #expect(
            map?.accessibilityLabel == "地図で選んだ時刻、13:30 到着、借りられる可能性 80%、余裕を持って、参考値")
        let bar = try Self.outlook().headline
        #expect(bar?.accessibilityLabel == "12:50 到着、借りられる可能性 99%、ほぼ大丈夫")
    }
}
