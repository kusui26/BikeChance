import Foundation
import Testing

@testable import BikeChanceCore

/// 行き先を選ぶ画面（`DestinationModel.swift`、開発プランの D-58）。
///
/// **主題は「どのポートに決まるのかを、いつも画面から読めること」。** 検索と地図の 2 つの道から
/// 選べるので、取り直しや選び直しが重なったときに、選んだものが黙って入れ替わらないことを確かめる。
@MainActor
@Suite("行き先を選ぶ")
struct DestinationModelTests {
    nonisolated static let now = Date(timeIntervalSince1970: 1_788_930_200)
    /// 出発ポート（東京駅の丸の内あたり）。
    nonisolated static let home = Coordinate(latitude: 35.6800, longitude: 139.7650)
    /// 検索した場所。
    nonisolated static let tower = DestinationModel.Place(
        name: "東京タワー", coordinate: Coordinate(latitude: 35.6586, longitude: 139.7454))

    /// 検索した場所から北へ `meters` m のポート。
    nonisolated static func port(
        _ id: String, system: String = "docomo-cycle", north meters: Double = 0, docks: Int? = 5,
        from origin: Coordinate = tower.coordinate
    ) -> StationCurrent {
        StationCurrent(
            systemID: system, stationID: id, name: "ポート\(id)",
            latitude: origin.latitude + meters / Coordinate.metersPerDegree,
            longitude: origin.longitude, capacity: nil, capacityEstimate: 10, capacityDays: 7,
            capacityUnbounded: false, bikes: 3, docks: docks, isInstalled: true, isRenting: true,
            isReturning: true, isPresent: true, observedAt: now.addingTimeInterval(-60),
            lastChangedAt: now, forecast: nil)
    }

    nonisolated static let origin = port("home", from: home)

    nonisolated static func feed(_ system: String, _ name: String) -> FeedStatus {
        FeedStatus(
            systemID: system, displayName: name, dataUpdatedAt: now.addingTimeInterval(-60),
            expectedCadenceSeconds: 81, staleAfterSeconds: 303, isStale: false,
            capacityIsDynamic: true)
    }

    nonisolated static func response(_ stations: [StationCurrent]) -> StationsResponse {
        StationsResponse(
            apiVersion: "v1", generatedAt: now,
            bbox: BboxEnvelope(west: 139.73, south: 35.65, east: 139.76, north: 35.67),
            count: stations.count, isStale: false, forecastInMinutes: nil,
            feeds: [
                feed("hellocycling", "HELLO CYCLING"),
                feed("docomo-cycle", "ドコモ・バイクシェア"),
            ],
            stations: stations, attributionPreface: nil, attribution: [])
    }

    /// 検索した場所のまわりの答え。**叩いた URL も記録する。**
    final class Responder: @unchecked Sendable {
        var body: Data
        var status = 200
        var requested: [URL] = []
        /// 取りに行っている**最中**に呼ぶ（待つあいだに人が触った形を作る）。
        var whileInFlight: (@Sendable () async -> Void)?

        init(_ stations: [StationCurrent]) { body = Self.encode(stations) }

        func client() -> V1Client {
            V1Client(baseURL: URL(string: "https://example.test")!) { request in
                guard let url = request.url else { throw URLError(.badURL) }
                self.requested.append(url)
                await self.whileInFlight?()
                guard
                    let response = HTTPURLResponse(
                        url: url, statusCode: self.status, httpVersion: nil, headerFields: nil)
                else { throw URLError(.badServerResponse) }
                return (self.body, response)
            }
        }

        /// `/v1/stations` の形にする。**検査で使う欄だけ**を持つ。
        static func encode(_ stations: [StationCurrent]) -> Data {
            let stamp = { (date: Date) in date.formatted(.iso8601) }
            let rows = stations.map { station -> [String: Any] in
                [
                    "system_id": station.systemID, "station_id": station.stationID,
                    "name": station.name ?? NSNull(), "lat": station.latitude,
                    "lon": station.longitude, "bikes": station.bikes ?? NSNull(),
                    "docks": station.docks ?? NSNull(), "is_installed": true, "is_renting": true,
                    "is_returning": true, "is_present": true,
                    "observed_at": stamp(station.observedAt ?? now),
                    "last_changed_at": stamp(now),
                ]
            }
            let feeds = ["hellocycling", "docomo-cycle"].map { system -> [String: Any] in
                [
                    "system_id": system,
                    "display_name": system == "docomo-cycle" ? "ドコモ・バイクシェア" : "HELLO CYCLING",
                    "data_updated_at": stamp(now.addingTimeInterval(-60)),
                    "expected_cadence_s": 81, "stale_after_s": 303, "stale": false,
                    "capacity_is_dynamic": true,
                ]
            }
            let object: [String: Any] = [
                "api_version": "v1", "generated_at": stamp(now), "count": rows.count,
                "stale": false, "feeds": feeds, "stations": rows, "attribution": [],
                "bbox": ["west": 139.73, "south": 35.64, "east": 139.76, "north": 35.67],
            ]
            return (try? JSONSerialization.data(withJSONObject: object)) ?? Data()
        }
    }

    static func model(_ responder: Responder = Responder([])) -> DestinationModel {
        DestinationModel(origin: origin, client: responder.client())
    }

    // MARK: - 地図から選ぶ

    @Test("**出すのは、出発と同じ事業者のポートだけ。出発ポートは選べない**")
    func showsOnlyChoosablePorts() {
        let model = Self.model()
        model.apply(
            .loaded(
                Self.response([
                    Self.origin, Self.port("1"), Self.port("2", system: "hellocycling"),
                ])))
        #expect(model.pins.map(\.stationID) == ["1"])
        model.select(id: Self.origin.id)
        model.select(id: "hellocycling/2")
        #expect(model.selected == nil)
        model.select(id: "docomo-cycle/1")
        #expect(model.selected?.stationID == "1")
    }

    @Test("**何も無い所を押すと、選んだポートを外す**（検索していないとき）")
    func tappingTheEmptyMapClears() {
        let model = Self.model()
        model.apply(.loaded(Self.response([Self.port("1")])))
        model.select(id: "docomo-cycle/1")
        model.select(id: nil)
        #expect(model.selected == nil)
    }

    @Test("**選んだポートは、地図から外れても選んだまま。** 台数だけ新しい応答で直す")
    func theSelectionSurvivesMovingTheMap() {
        let model = Self.model()
        model.apply(.loaded(Self.response([Self.port("1", docks: 5)])))
        model.select(id: "docomo-cycle/1")
        model.apply(.loaded(Self.response([Self.port("9", north: 3000)])))
        #expect(model.selected?.stationID == "1")
        #expect(model.pins.map(\.stationID) == ["9", "1"], "選んだピンは消さない")
        model.apply(.loaded(Self.response([Self.port("1", docks: 0)])))
        #expect(model.selected?.docks == 0)
        #expect(model.pins.count == 1, "地図の応答に戻ったら、2 つ重ねない")
    }

    @Test("**取り直しのあいだは前のピンを出したまま。** 広げすぎたときだけ消して、案内を出す")
    func keepsPinsWhileLoading() {
        let model = Self.model()
        model.apply(.loaded(Self.response([Self.port("1")])))
        model.apply(.loading)
        #expect(model.pins.count == 1)
        #expect(model.mapNotice == nil)
        model.apply(.failed("通信に失敗しました。"))
        #expect(model.pins.count == 1)
        #expect(model.mapNotice == .failed("通信に失敗しました。"), "理由はそのまま出す")
        model.apply(.needsZoom(StationsModel.zoomInMessage))
        #expect(model.pins.isEmpty)
        #expect(model.mapNotice == .zoomIn(StationsModel.zoomInMessage))
    }

    @Test("**ポートを選んだ後や一覧が出ているあいだも、地図の案内は出す**（ピンが消えた理由を言う）")
    func keepsTheNoticeWithASelection() async {
        let model = Self.model(Responder([Self.port("1", north: 100)]))
        await model.search(around: Self.tower)
        model.apply(.needsZoom(StationsModel.zoomInMessage))
        #expect(model.selected != nil)
        #expect(model.mapNotice == .zoomIn(StationsModel.zoomInMessage))
    }

    @Test("**下の欄と同じことは、地図の上で言わない**（同じ文を 2 つ並べない）")
    func doesNotRepeatTheSameNotice() async {
        // 近くに 1 つも無く、地図の範囲にも無い
        let nothing = Self.model(Responder([]))
        await nothing.search(around: Self.tower)
        nothing.apply(.loaded(Self.response([])))
        #expect(nothing.mapNotice == nil)
        nothing.apply(.needsZoom(StationsModel.zoomInMessage))
        #expect(nothing.mapNotice != nil, "広げすぎは別の話なので出す")
        // 検索も地図も、同じ理由で取れない
        let failing = Self.model()
        failing.locate(name: "渋谷駅")
        failing.locatingFailed(name: "渋谷駅", message: "通信に失敗しました。")
        failing.apply(.failed("通信に失敗しました。"))
        #expect(failing.mapNotice == nil)
        failing.apply(.failed("少し待ってください。"))
        #expect(failing.mapNotice == .failed("少し待ってください。"))
    }

    @Test("**この範囲に無いときは、事業者の名前で言う**（内部の名前を出さない）")
    func namesTheOperator() {
        let model = Self.model()
        #expect(model.systemName == "同じ事業者", "まだ 1 度も取れていない")
        model.apply(.loaded(Self.response([Self.port("2", system: "hellocycling")])))
        #expect(model.systemName == "ドコモ・バイクシェア")
        #expect(model.mapNotice?.text == "この範囲には、ドコモ・バイクシェアのポートがありません。")
    }

    // MARK: - 場所を検索する

    @Test("**近い順に 5 つ並べ、いちばん近いものを選んでおく**")
    func preselectsTheNearest() async {
        let ports = [900.0, 100, 700, 300, 500, 200].enumerated().map { index, meters in
            Self.port("\(index)", north: meters)
        }
        let responder = Responder(ports)
        let model = Self.model(responder)
        await model.search(around: Self.tower)
        #expect(model.nearby.map(\.stationID) == ["1", "5", "3", "4", "2"])
        #expect(model.selected?.stationID == "1")
        #expect(model.place == Self.tower)
        // 出発と同じ系統だけを、格子に丸めた矩形で頼む
        let query = responder.requested.first?.query() ?? ""
        #expect(query.contains("system=docomo-cycle"))
        #expect(query.contains("bbox=139.73,35.64,139.76,35.67"))
    }

    @Test("**出発ポートがいちばん近くても、選んでおくのは次に近いポート**")
    func skipsTheOriginWhenPreselecting() async {
        let near = DestinationModel.Place(name: "出発のすぐそば", coordinate: Self.home)
        let next = Self.port("next", north: 200, from: Self.home)
        let model = Self.model(Responder([Self.origin, next]))
        await model.search(around: near)
        #expect(model.nearby.map(\.stationID) == ["next"])
        #expect(model.selected?.stationID == "next")
    }

    @Test("**地図を動かしても、近いポートの一覧と選択は変わらない**。台数だけ直す")
    func theListStaysWithThePlace() async {
        let model = Self.model(
            Responder([Self.port("1", north: 100), Self.port("2", north: 200)]))
        await model.search(around: Self.tower)
        model.apply(.loaded(Self.response([Self.port("far", north: 5000)])))
        #expect(model.nearby.map(\.stationID) == ["1", "2"])
        #expect(model.selected?.stationID == "1")
        model.apply(.loaded(Self.response([Self.port("2", north: 200, docks: 0)])))
        #expect(model.nearby.map(\.docks) == [5, 0])
    }

    @Test("**選び直した後の取り直しで、いちばん近いポートに戻さない**")
    func refreshingKeepsTheChoice() async {
        let ports = [Self.port("1", north: 100), Self.port("2", north: 200)]
        let model = Self.model(Responder(ports))
        await model.search(around: Self.tower)
        model.select(id: "docomo-cycle/2")
        model.apply(.loaded(Self.response(ports)))
        #expect(model.selected?.stationID == "2")
    }

    @Test("**地図で一覧に無いポートを選んだら、一覧の先頭に足す**（どれに決まるかを読めるように）")
    func listsAPortChosenOnTheMap() async {
        let model = Self.model(Responder([Self.port("1", north: 100)]))
        await model.search(around: Self.tower)
        #expect(model.listed.map(\.stationID) == ["1"])
        model.apply(.loaded(Self.response([Self.port("far", north: 900)])))
        model.select(id: "docomo-cycle/far")
        #expect(model.listed.map(\.stationID) == ["far", "1"])
        model.select(id: "docomo-cycle/1")
        #expect(model.listed.map(\.stationID) == ["1"])
    }

    @Test("**一覧が出ているあいだは、何も無い所を押しても選んだまま**")
    func tappingTheMapKeepsTheListChoice() async {
        let model = Self.model(Responder([Self.port("1", north: 100)]))
        await model.search(around: Self.tower)
        model.select(id: nil)
        #expect(model.selected?.stationID == "1")
    }

    @Test("**待つあいだに人がピンを押していたら、それを残す**")
    func keepsAChoiceMadeWhileLoading() async {
        let responder = Responder([Self.port("1", north: 100)])
        let model = Self.model(responder)
        model.apply(.loaded(Self.response([Self.port("9", north: 900)])))
        responder.whileInFlight = { await MainActor.run { model.select(id: "docomo-cycle/9") } }
        await model.search(around: Self.tower)
        #expect(model.selected?.stationID == "9")
        #expect(model.nearby.map(\.stationID) == ["1"])
    }

    @Test("**別の場所を探し始めたら、前の答えは捨てる**")
    func ignoresTheAnswerOfAnOlderSearch() async {
        let responder = Responder([Self.port("1", north: 100)])
        let model = Self.model(responder)
        responder.whileInFlight = { await MainActor.run { model.locate(name: "渋谷駅") } }
        await model.search(around: Self.tower)
        #expect(model.search == .locating(name: "渋谷駅"))
        #expect(model.selected == nil)
    }

    // MARK: - うまくいかないとき

    @Test("**場所が分からなければ、そう言う**。もう別の場所を探していれば黙っている")
    func saysThePlaceWasNotFound() {
        let model = Self.model()
        let message = DestinationModel.placeNotFoundText
        model.locate(name: "どこか")
        #expect(model.search == .locating(name: "どこか"), "分かる前から、名前は出しておく")
        model.locatingFailed(name: "どこか", message: message)
        #expect(model.search == .failed(name: "どこか", message: message))
        model.locate(name: "渋谷駅")
        model.locatingFailed(name: "どこか", message: message)
        #expect(model.search == .locating(name: "渋谷駅"))
    }

    @Test("**ポートが取れなければ、サーバーの理由をそのまま出す**")
    func showsTheServersReason() async {
        let responder = Responder([])
        responder.status = 503
        responder.body = Data(
            #"{"type":"/problems/x","title":"x","status":503,"detail":"少し待ってください。","code":"x"}"#
                .utf8)
        let model = Self.model(responder)
        await model.search(around: Self.tower)
        #expect(model.search == .failed(name: "東京タワー", message: "少し待ってください。"))
        #expect(model.place == nil)
    }

    @Test("**近くに 1 つも無ければ、一覧は空**（選んでおくものも無い）")
    func findsNothingNearby() async {
        let model = Self.model(Responder([]))
        await model.search(around: Self.tower)
        #expect(model.search == .found(Self.tower, nearby: []))
        #expect(model.selected == nil)
        #expect(model.listed.isEmpty)
    }

    @Test("検索をやめると、地図から選ぶところに戻る")
    func clearingReturnsToTheMap() async {
        let model = Self.model(Responder([Self.port("1", north: 100)]))
        await model.search(around: Self.tower)
        model.clearSearch()
        #expect(model.search == .none)
        #expect(model.selected == nil)
        #expect(model.place == nil)
    }

    // MARK: - 地図の寄せ方

    /// 検索した場所から約 1.1 km（0.01 度）先のポート。
    static let far = port("far", north: 0.01 * Coordinate.metersPerDegree)

    @Test("**一覧のポートが全部入る広さにする。** 近すぎても、寄りすぎない")
    func fitsTheListedPorts() async throws {
        let near = Self.model(Responder([Self.port("1", north: 100)]))
        #expect(near.placeFocus == nil, "場所が決まっていない")
        await near.search(around: Self.tower)
        #expect(near.placeFocus?.spanDegrees == DestinationModel.minimumSpanDegrees)
        #expect(near.focusAfterSearch == nil, "もう全部見えているので、引かない")
        // 0.01 度先まで入れるには、両側で 0.02 度と余白が要る
        let wide = Self.model(Responder([Self.far]))
        await wide.search(around: Self.tower)
        let focus = try #require(wide.focusAfterSearch)
        #expect(focus.center == Self.tower.coordinate)
        #expect(abs(focus.spanDegrees - 0.024) < 1e-9)
    }

    @Test("**待つあいだに人が別のピンを選んでいたら、地図を動かさない**")
    func leavesTheMapWhenThePersonHasChosen() async {
        let responder = Responder([Self.far])
        let model = Self.model(responder)
        model.apply(.loaded(Self.response([Self.port("9", north: 5000)])))
        responder.whileInFlight = { await MainActor.run { model.select(id: "docomo-cycle/9") } }
        await model.search(around: Self.tower)
        #expect(model.selected?.stationID == "9")
        #expect(model.focusAfterSearch == nil)
    }

    @Test("**見えていないポートを映す所**：一覧のポートは場所のまわり、地図で選んだ離れたポートはそのポート")
    func focusesOnTheRightPlace() async throws {
        let model = Self.model(Responder([Self.port("1", north: 100)]))
        await model.search(around: Self.tower)
        let listed = try #require(model.nearby.first)
        #expect(model.focus(on: listed) == model.placeFocus)
        let away = Self.port("away", north: 5000)
        model.apply(.loaded(Self.response([away])))
        model.select(id: away.id)
        #expect(model.focus(on: away).center == away.coordinate)
        #expect(model.focus(on: away).spanDegrees == DestinationModel.minimumSpanDegrees)
    }
}

/// 一覧の 1 行と、ピンの色（`DestinationRow.swift`）。
@Suite("行き先の 1 行")
struct DestinationRowTests {
    static let now = DestinationModelTests.now
    static let place = DestinationModelTests.tower.coordinate
    static let feed = DestinationModelTests.feed("docomo-cycle", "ドコモ・バイクシェア")

    func row(_ port: StationCurrent) -> DestinationRow {
        DestinationRow(port: port, from: Self.place, feed: Self.feed, now: Self.now)
    }

    @Test("名前・いま返せる数・直線の距離を出す")
    func showsTheEssentials() {
        let row = row(DestinationModelTests.port("1", north: 213, docks: 3))
        #expect(row.name == "ポート1")
        #expect(row.count == "いま 返せる 3")
        #expect(row.distance == "約 210 m")
        #expect(row.returnNow == .available)
        #expect(row.accessibilityLabel == "ポート1、いま 返せる 3、直線で約 210 m")
    }

    @Test("**未観測は「返せない」と混ぜない**。読み上げは「不明」と言う")
    func unknownIsNotUnavailable() {
        let unknown = row(DestinationModelTests.port("1", docks: nil))
        #expect(unknown.returnNow == .unknown)
        #expect(unknown.count == "いま 返せる —")
        #expect(unknown.accessibilityLabel.contains("いま 返せる 不明"))
        #expect(row(DestinationModelTests.port("1", docks: 0)).returnNow == .unavailable)
    }

    @Test("**鮮度が切れたら、色も数も「不明」**（古い値を現在値として塗らない）")
    func staleIsUnknown() {
        let later = Self.now.addingTimeInterval(600)
        let port = DestinationModelTests.port("1", docks: 3)
        #expect(port.returnNow(feed: Self.feed, now: later) == .unknown)
        let row = DestinationRow(port: port, from: Self.place, feed: Self.feed, now: later)
        #expect(row.count == "いま 返せる —")
    }

    @Test(
        "**距離は 10 m 刻み、1 km から先は 0.1 km 刻み**",
        arguments: [
            (3.0, "約 0 m"), (94, "約 90 m"), (96, "約 100 m"), (994, "約 990 m"),
            (996, "約 1.0 km"), (1240, "約 1.2 km"), (5160, "約 5.2 km"),
        ])
    func roundsDistances(meters: Double, text: String) {
        #expect(DestinationRow.distanceText(meters: meters) == text)
    }

    @Test("直線の距離は、経度の縮みを補正する")
    func measuresStraightDistance() {
        let origin = Coordinate(latitude: 35, longitude: 139)
        let north = origin.distanceMeters(to: Coordinate(latitude: 35.01, longitude: 139))
        let east = origin.distanceMeters(to: Coordinate(latitude: 35, longitude: 139.01))
        #expect(abs(north - 1113.2) < 0.1)
        #expect(abs(east / north - cos(35 * Double.pi / 180)) < 0.0001)
        #expect(origin.distanceMeters(to: origin) == 0)
    }

    @Test("色の説明は 3 つ（どれも別の言葉）")
    func labelsEveryColor() {
        #expect(ReturnNow.allCases.map(\.label) == ["いま返せる", "返せない", "不明"])
    }

    @Test("**フィード全体の鮮度**：閾値を超えるか、サーバーが滞っていると言えば「更新が滞っています」")
    func feedFreshness() {
        #expect(Self.feed.freshness(now: Self.now).label == "1 分前の観測")
        #expect(!Self.feed.freshness(now: Self.now.addingTimeInterval(600)).isPresentable)
        let stale = FeedStatus(
            systemID: "docomo-cycle", displayName: "ドコモ・バイクシェア", dataUpdatedAt: Self.now,
            expectedCadenceSeconds: 81, staleAfterSeconds: 303, isStale: true,
            capacityIsDynamic: true)
        #expect(stale.freshness(now: Self.now).label.contains("滞って"))
        let never = FeedStatus(
            systemID: "docomo-cycle", displayName: "ドコモ・バイクシェア", dataUpdatedAt: nil,
            expectedCadenceSeconds: 81, staleAfterSeconds: 303, isStale: true,
            capacityIsDynamic: true)
        #expect(never.freshness(now: Self.now) == .unknown)
    }
}
