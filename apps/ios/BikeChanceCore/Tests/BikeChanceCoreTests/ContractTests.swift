import Foundation
import Testing

@testable import BikeChanceCore

/// **契約テスト**：`/v1` が実際に返した応答をそのままデコードする。
///
/// `Fixtures/` の JSON は 2026-09-08 以降に本番から取ったもの（ファイルごとの日付は
/// `apps/ios/README.md`）。サーバー側のスキーマを変えたら、ここが落ちて気づける
/// （CLAUDE.md §3 の「契約テスト」）。
@Suite("契約（/v1 の実応答）")
struct ContractTests {
    static func fixture(_ name: String) throws -> Data {
        let url = try #require(
            Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "Fixtures"),
            "フィクスチャが見つかりません: \(name).json"
        )
        return try Data(contentsOf: url)
    }

    static func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
        try V1Client.makeDecoder().decode(type, from: fixture(name))
    }

    @Test("/v1/stations をデコードできる")
    func decodesStations() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        #expect(response.apiVersion == "v1")
        #expect(response.count == response.stations.count)
        #expect(response.count > 0)
        #expect(response.feeds.count == 2)
        #expect(response.attribution.count == 2)
    }

    // MARK: - 粒度（`aggregation`。W6 の PR I）

    @Test("**セル応答**（本番、2026-09-27）は `aggregation: cell` で、`stations` を持たない")
    func cellResponseIsNotStations() throws {
        let data = try Self.fixture("stations_cells")
        let probe = try Self.decode(StationsAggregation.self, "stations_cells")
        #expect(probe.aggregation == "cell")
        #expect(!probe.isStations)
        // **粒度を先に読まずに `StationsResponse` として読むと失敗する**（W6 プランの所見 194）
        #expect(throws: DecodingError.self) {
            try V1Client.makeDecoder().decode(StationsResponse.self, from: data)
        }
    }

    @Test("いまのポート応答（本番、2026-09-27）は `aggregation: station` を持ち、そのまま読める")
    func currentStationResponseCarriesAggregation() throws {
        let probe = try Self.decode(StationsAggregation.self, "stations_aggregation")
        #expect(probe.aggregation == StationsAggregation.stationValue)
        #expect(probe.isStations)
        let response = try Self.decode(StationsResponse.self, "stations_aggregation")
        #expect(response.count == response.stations.count)
        #expect(response.count > 0)
    }

    @Test("**知らない粒度はポートとして読まない**（サーバーが粒度を足しても、失敗の帯を出さない）")
    func unknownAggregationIsNotStations() throws {
        // 手で組んだ本文（本番にはまだ無い値）。読むのは粒度の欄だけ
        let body = Data(#"{"aggregation":"region"}"#.utf8)
        let probe = try V1Client.makeDecoder().decode(StationsAggregation.self, from: body)
        #expect(!probe.isStations)
    }

    @Test(
        "`aggregation` の無い古い応答はポートとして読む（欄を足す前の本番の形）",
        arguments: [
            "stations", "stations_arrival", "stations_arrival_late", "stations_capacity",
            "stations_partial_forecast",
        ])
    func olderResponsesAreStations(name: String) throws {
        let probe = try Self.decode(StationsAggregation.self, name)
        #expect(probe.aggregation == nil)
        #expect(probe.isStations)
    }

    @Test("実効矩形が格子にそろっている（サーバーと同じ丸め）")
    func serverEchoesTheQuantizedBbox() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        // このフィクスチャは 139.7654,35.6743,139.7712,35.6821 で要求したもの
        let requested = Bbox(west: 139.7654, south: 35.6743, east: 139.7712, north: 35.6821)
        #expect(response.bbox.bbox == requested.quantized())
    }

    @Test("返ってきたポートは実効矩形の中にある")
    func stationsAreInsideTheBbox() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        let bbox = response.bbox.bbox
        for station in response.stations {
            #expect(bbox.contains(latitude: station.latitude, longitude: station.longitude))
        }
    }

    @Test("未観測は 0 ではなく nil として読める")
    func missingValuesAreNil() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        // 実データに未観測が無いこともあるので、型として nil を受けられることを確かめる
        let json = """
            {"system_id":"docomo-cycle","station_id":"x","name":null,"lat":35.0,"lon":139.0,
             "capacity":null,"bikes":null,"docks":null,"is_installed":null,"is_renting":null,
             "is_returning":null,"is_present":false,"observed_at":null,
             "last_changed_at":"2026-09-08T00:00:00.000Z"}
            """
        let station = try V1Client.makeDecoder().decode(
            StationCurrent.self, from: Data(json.utf8))
        #expect(station.bikes == nil)
        #expect(station.isRenting == nil)
        #expect(station.observedAt == nil)
        #expect(!response.stations.isEmpty)
    }

    @Test("**上限なしの印を読める。送られていなければ偽**（W7-05。PR C より前の応答）")
    func decodesTheUnboundedFlag() throws {
        // ドコモの 4161 の形（2026-10-20 の本番）。本番の応答のフィクスチャはデプロイの後に取る
        let fields = """
            "system_id":"docomo-cycle","station_id":"4161","name":null,"lat":35.0,"lon":139.0,
            "capacity":null,"capacity_est":0,"capacity_days":4,"bikes":0,"docks":32767,
            "is_installed":true,"is_renting":true,"is_returning":true,"is_present":true,
            "observed_at":"2026-10-20T00:00:00.000Z","last_changed_at":"2026-10-20T00:00:00.000Z"
            """
        let decoder = V1Client.makeDecoder()
        let flagged = try decoder.decode(
            StationCurrent.self, from: Data("{\(fields),\"capacity_unbounded\":true}".utf8))
        let older = try decoder.decode(StationCurrent.self, from: Data("{\(fields)}".utf8))
        #expect(flagged.isCapacityUnbounded)
        #expect(flagged.docks == 32767, "数は消さずに届く")
        #expect(older.capacityUnbounded == nil)
        #expect(!older.isCapacityUnbounded)
    }

    @Test("/v1/meta をデコードできる（クレジットと通知文つき）")
    func decodesMeta() throws {
        let meta = try Self.decode(MetaResponse.self, "meta")
        #expect(meta.apiVersion == "v1")
        #expect(meta.feeds.count == 2)
        #expect(meta.attribution.count == 2)
        #expect(meta.notice.contains("公共交通事業者への直接の問合せは行わないでください"))
        #expect(meta.disclaimer.contains("独自に予測"))
        // W4 の PR A から、いま配信している版が入る（それまでは常に nil だった）
        #expect(meta.modelVersion?.isEmpty == false)
    }

    @Test("鮮度の閾値が応答に入っている（端末で同じ判定ができる）")
    func feedsCarryTheStaleThreshold() throws {
        let meta = try Self.decode(MetaResponse.self, "meta")
        for feed in meta.feeds {
            #expect(feed.staleAfterSeconds > feed.expectedCadenceSeconds)
        }
    }

    @Test("クレジットを 1 行に組み立てられる")
    func buildsTheCreditLine() throws {
        let meta = try Self.decode(MetaResponse.self, "meta")
        let credit = try #require(meta.attribution.first).credit
        #expect(credit.contains("クリエイティブ・コモンズ"))
        #expect(credit.contains("creativecommons.org"))
    }

    // MARK: - クレジットの前置きと出典（W6 の PR J、W6-31。本番、2026-10-14）

    @Test("**いまの /v1/meta（本番、2026-10-14）は前置きと 3 つの出典を持つ**")
    func metaCarriesThePrefaceAndSources() throws {
        let meta = try Self.decode(MetaResponse.self, "meta_sources")
        #expect(meta.attributionPreface == "このアプリは、以下の著作物を改変して利用しています。")
        let expectedIDs = ["open-meteo", "cao-holidays", "soumu-local-government-codes"]
        #expect(meta.sources.map(\.id) == expectedIDs)
        // Open-Meteo は求める文言でリンクを張る（CC BY 4.0）
        let openMeteo = try #require(meta.sources.first)
        #expect(openMeteo.linkLabel == "Weather data by Open-Meteo.com")
        #expect(openMeteo.url.absoluteString == "https://open-meteo.com/")
        for source in meta.sources {
            #expect(source.url.scheme == "https")
            #expect(!source.text.isEmpty)
        }
    }

    @Test("**ポートの応答（本番、2026-10-14）にも前置きが載る**")
    func stationsCarryThePreface() throws {
        let response = try Self.decode(StationsResponse.self, "stations_preface")
        #expect(response.attributionPreface == "このアプリは、以下の著作物を改変して利用しています。")
        #expect(response.count == response.stations.count)
        #expect(response.count > 0)
    }

    // ── ポート詳細（W3 プラン §5.11）────────────────────────
    @Test("**実応答からポート詳細を組み立てられる**")
    func buildsTheDetailFromTheRealResponse() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        let feeds = response.feedIndex()
        let credits = response.attributionIndex()
        // 応答が作られた時刻を「いま」とみなす。実際の鮮度で判定するため
        let now = response.generatedAt

        for station in response.stations {
            let detail = StationDetail(
                station: station,
                feed: feeds[station.systemID],
                attribution: credits[station.systemID],
                now: now
            )
            // 名前が無いポートでも空欄にしない
            #expect(!detail.name.isEmpty)
            // **クレジットは全ポートで引ける**（表示義務。CC BY 4.0）
            #expect(detail.credit != nil)
            #expect(detail.facts.map(\.label) == ["容量", "設置", "座標", "ポート ID"])
            #expect(detail.availability.count == 2)
        }
    }

    @Test("実応答では大半のポートで台数が出る（鮮度も通る）")
    func realStationsShowTheirCounts() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        let feeds = response.feedIndex()
        let now = response.generatedAt
        let shown = response.stations.filter { station in
            let detail = StationDetail(
                station: station, feed: feeds[station.systemID], attribution: nil, now: now)
            return detail.availability[0].value != StationDetail.unknownValue
        }
        // 取得直後の応答なので、ほとんどのポートは「現在値」として出せるはず
        #expect(shown.count > response.stations.count / 2)
    }

    @Test("**動的な容量のポートには、実応答でも数を出さない**（W4 プラン §12 の 115）")
    func docomoStationsNeverShowACapacityNumber() throws {
        // このフィクスチャは 0035 より前に取ったもので、ドコモの capacity に数が入っている。
        // **サーバーが送ってきても画面には出さない**ことを、実データで固定する
        let response = try Self.decode(StationsResponse.self, "stations")
        let feeds = response.feedIndex()
        let dynamic = response.stations.filter { feeds[$0.systemID]?.capacityIsDynamic == true }
        #expect(!dynamic.isEmpty, "動的容量のポートがフィクスチャに無い")
        for station in dynamic {
            let detail = StationDetail(
                station: station, feed: feeds[station.systemID], attribution: nil,
                now: response.generatedAt)
            let capacity = try #require(detail.facts.first { $0.label == "容量" })
            #expect(capacity.value == StationDetail.unknownValue, "\(station.id) に容量の数が出ている")
            #expect(capacity.note == StationDetail.dynamicCapacityNote)
        }
    }

    @Test("**矛盾する数を画面に出さない**（容量より台数が多い行が実応答にある）")
    func theRealResponseNoLongerContradictsItself() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        let feeds = response.feedIndex()
        // 実応答には「capacity < bikes」の行が実在する（ドコモの 10.8%）。
        // **表示に回った時点で、その矛盾が残っていない**ことを見る
        let contradicting = response.stations.filter { station in
            guard let capacity = station.capacity, let bikes = station.bikes else { return false }
            return capacity < bikes
        }
        #expect(!contradicting.isEmpty, "矛盾する行がフィクスチャに無い（別の応答で測り直す）")
        for station in contradicting {
            let detail = StationDetail(
                station: station, feed: feeds[station.systemID], attribution: nil,
                now: response.generatedAt)
            let capacity = try #require(detail.facts.first { $0.label == "容量" })
            #expect(
                capacity.value == StationDetail.unknownValue,
                "\(station.id) は容量 \(station.capacity ?? -1)・台数 \(station.bikes ?? -1) で矛盾している")
        }
    }

    // ── 予測（W4 の PR A・PR B）────────────────────────────
    @Test("**到着を頼まなければ予測は入らない**（応答の形が W2 のまま）")
    func withoutAnArrivalThereIsNoForecast() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        #expect(response.forecastInMinutes == nil)
        #expect(response.forecastArrival == nil)
        #expect(response.stations.allSatisfy { $0.forecast == nil })
    }

    @Test("**`at` を送った応答から予測を読める**")
    func decodesTheForecast() throws {
        let response = try Self.decode(StationsResponse.self, "stations_arrival")
        let minutes = try #require(response.forecastInMinutes)
        #expect(minutes >= Arrival.minMinutes && minutes <= Arrival.maxMinutes)
        #expect(minutes % Arrival.stepMinutes == 0)
        // このフィクスチャは全ポートに予測が付いている（本番の実測で 99% 台）
        #expect(response.stations.allSatisfy { $0.forecast != nil })
        let forecast = try #require(response.stations.first?.forecast)
        #expect((0...1).contains(forecast.rentProbability))
        #expect((0...1).contains(forecast.returnProbability))
        #expect((0...3).contains(forecast.confidence))
        #expect(!forecast.modelVersion.isEmpty)
    }

    @Test("**確率が指す時刻は `generated_at ＋ forecast_in_min`**（§12 の 114）")
    func theForecastPointsAtAnAbsoluteTime() throws {
        let response = try Self.decode(StationsResponse.self, "stations_arrival")
        let arrival = try #require(response.forecastArrival)
        let minutes = try #require(response.forecastInMinutes)
        #expect(arrival == response.generatedAt.addingTimeInterval(TimeInterval(minutes * 60)))
        // 予測の基準になった観測は、応答よりも前
        for station in response.stations {
            guard let forecast = station.forecast else { continue }
            #expect(forecast.baseObservedAt <= response.generatedAt)
            #expect(arrival > forecast.baseObservedAt)
        }
    }

    @Test("**到着時刻を変えると確率が変わる**（本番の 2 応答で確かめる）")
    func theProbabilityDependsOnTheArrival() throws {
        let near = try Self.decode(StationsResponse.self, "stations_arrival")
        let far = try Self.decode(StationsResponse.self, "stations_arrival_late")
        #expect(near.forecastInMinutes != far.forecastInMinutes)
        let farByID = Dictionary(far.stations.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        let compared = near.stations.compactMap { station -> (Double, Double)? in
            guard let here = station.forecast?.rentProbability,
                let there = farByID[station.id]?.forecast?.rentProbability
            else { return nil }
            return (here, there)
        }
        #expect(compared.count > 10, "比べられるポートが少なすぎる")
        // **同じポート・同じ指標で、到着が違えば値も違う。** 同じなら補間か起点が壊れている
        #expect(compared.allSatisfy { $0.0 != $0.1 })
    }

    @Test("**実応答から予測の表示を作れる**（全ポートで出せる）")
    func buildsTheForecastDisplayFromTheRealResponse() throws {
        let response = try Self.decode(StationsResponse.self, "stations_arrival")
        let feeds = response.feedIndex()
        let arrival = try #require(response.forecastArrival)
        for station in response.stations {
            for intent in RideIntent.allCases {
                let state = ForecastState.make(
                    station: station, feed: feeds[station.systemID], intent: intent,
                    arrival: arrival)
                let display = try #require(state.display, "\(station.id) の予測が出せない")
                #expect(display.percent >= 0 && display.percent <= ForecastDisplay.maxPercent)
                #expect(display.headline.contains("可能性"))
                #expect(display.arrival.hasSuffix("到着"))
                #expect(display.basis.hasSuffix("時点の観測にもとづく予測"))
            }
        }
    }

    @Test("**予測の無いポートでも行は返り、台数は出る**（本番の実データ）")
    func stationsWithoutAForecastKeepTheirCounts() throws {
        // このフィクスチャの 2 件は貸出も返却も止まっているポート（W3 プラン §12 の 109）。
        // サーバーは行を返し、予測だけを null にする（W4-02）
        let response = try Self.decode(StationsResponse.self, "stations_partial_forecast")
        #expect(response.forecastInMinutes != nil)
        let missing = response.stations.filter { $0.forecast == nil }
        let present = response.stations.filter { $0.forecast != nil }
        #expect(!missing.isEmpty, "予測の無いポートがフィクスチャに無い")
        #expect(!present.isEmpty, "予測のあるポートがフィクスチャに無い")

        let feeds = response.feedIndex()
        let arrival = try #require(response.forecastArrival)
        for station in missing {
            let feed = feeds[station.systemID]
            // **「いまは予測できません」と出す。理由は言わない**
            let forecast = ForecastState.make(
                station: station, feed: feed, intent: .borrow, arrival: arrival)
            #expect(forecast == .unavailable(ForecastState.unavailableText))
            // **台数は出る**（現在値は別の情報）
            let detail = StationDetail(
                station: station, feed: feed, attribution: nil, now: response.generatedAt)
            #expect(detail.facts.first { $0.label == "座標" } != nil)
            #expect(detail.availability.count == 2)
        }
    }

    @Test("**予測を出しても台数の表示は変わらない**（混ぜていない）")
    func theForecastDoesNotDisturbTheCounts() throws {
        let plain = try Self.decode(StationsResponse.self, "stations")
        let withForecast = try Self.decode(StationsResponse.self, "stations_arrival")
        let feeds = withForecast.feedIndex()
        #expect(withForecast.forecastArrival != nil, "前提：到着を選んだ応答")
        let byID = Dictionary(plain.stations.map { ($0.id, $0) }, uniquingKeysWith: { a, _ in a })
        for station in withForecast.stations {
            guard let before = byID[station.id] else { continue }
            let detail = StationDetail(
                station: station, feed: feeds[station.systemID], attribution: nil,
                now: withForecast.generatedAt)
            let plainDetail = StationDetail(
                station: before, feed: feeds[before.systemID], attribution: nil,
                now: plain.generatedAt)
            // 台数は観測が進めば変わるので、**「出す／出さない」の判断が同じ**ことを見る
            #expect(
                (detail.availability[0].value == StationDetail.unknownValue)
                    == (plainDetail.availability[0].value == StationDetail.unknownValue))
        }
    }

    @Test("Problem Details をデコードできる")
    func decodesProblems() throws {
        let missing = try Self.decode(Problem.self, "problem_bbox_missing")
        #expect(missing.code == "bbox_missing")
        #expect(missing.status == 400)
        #expect(!missing.needsNarrowerBbox)

        let tooMany = try Self.decode(Problem.self, "problem_too_many")
        #expect(tooMany.code == "too_many_stations")
        #expect(tooMany.needsNarrowerBbox)
        // 「どれだけ狭めればよいか」が本文に入っている
        #expect(tooMany.detail.contains("6649"))
    }
    // ────────────────────────────────────────────────────────────
    // ポート詳細（W5 の PR F。2026-09-13 に本番から取った）
    // ────────────────────────────────────────────────────────────
    @Test("/v1/stations/{system}/{station_id} をデコードできる")
    func decodesStationDetail() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail")
        #expect(response.apiVersion == "v1")
        // **そのポートのシステムだけ。** 地図と違い 1 系統しか関係しない
        #expect(response.feeds.count == 1)
        #expect(response.attribution.count == 1)
        #expect(response.station.systemID == "docomo-cycle")
    }

    @Test("**`capacity_est` はドコモにも付く**（`capacity` は nil のまま。W5-14）")
    func capacityEstimateComesEvenWhenCapacityIsNil() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail")
        // ドコモの公開する `capacity` は動的値なのでビューが nil にしている（0035）
        #expect(response.station.capacity == nil)
        // **実測からの大きさは出る。** これが W4-09 の宿題の答え
        #expect(response.station.capacityEstimate == 35)
        #expect(response.station.capacityDays == 7)
    }

    @Test("**曲線は補間されていない生の 10 点**（W5-13）")
    func theCurveIsRaw() throws {
        let curve = try #require(
            Self.decode(StationDetailResponse.self, "station_detail").forecastCurve)
        #expect(curve.horizonsMinutes == [5, 10, 15, 20, 30, 45, 60, 90, 120, 180])
        #expect(curve.rentProbabilities.count == curve.horizonsMinutes.count)
        #expect(curve.returnProbabilities.count == curve.horizonsMinutes.count)
        #expect(curve.modelVersion.isEmpty == false)
    }

    @Test("**水平は `generatedAt` からの分数**（端末が受け取った時刻からではない）")
    func theCurveIsAnchoredAtGeneratedAt() throws {
        let curve = try #require(
            Self.decode(StationDetailResponse.self, "station_detail").forecastCurve)
        let first = try #require(curve.arrival(at: 0))
        #expect(first == curve.generatedAt.addingTimeInterval(5 * 60))
        #expect(curve.arrival(at: curve.horizonsMinutes.count) == nil)
    }

    @Test("**直近 24 時間（`recent`）には頼らない**（在っても無くても、同じに読める。D-58）")
    func doesNotDependOnTheRecentHours() throws {
        let raw = try Self.fixture("station_detail")
        var object = try #require(try JSONSerialization.jsonObject(with: raw) as? [String: Any])
        #expect((object["recent"] as? [Any])?.isEmpty == false, "前提：サーバーは返している")
        object["recent"] = nil
        let without = try V1Client.makeDecoder().decode(
            StationDetailResponse.self, from: try JSONSerialization.data(withJSONObject: object))
        #expect(without == (try Self.decode(StationDetailResponse.self, "station_detail")))
    }

    @Test("**予測の無いポートでも 200 でデコードできる**（欄ごと nil。契約 2）")
    func decodesAStationWithoutAForecast() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail_no_forecast")
        #expect(response.forecastCurve == nil)
        // 予測が無くても現在値は返る
        #expect(response.station.capacityEstimate != nil)
    }

    @Test("**地図の応答にも `capacity_est` が載る**（0045）")
    func stationsCarryTheCapacityEstimate() throws {
        let response = try Self.decode(StationsResponse.self, "stations_capacity")
        #expect(response.count > 0)
        #expect(response.stations.allSatisfy { $0.capacityEstimate != nil })
    }

    @Test("**古い応答も読める**（`capacity_est` が無い 2026-09-08 の実応答）")
    func oldResponsesStillDecode() throws {
        let response = try Self.decode(StationsResponse.self, "stations")
        #expect(response.stations.allSatisfy { $0.capacityEstimate == nil })
    }

    // MARK: - /v1/trip-check（2026-09-13 の実応答。W5 の PR G）

    @Test("/v1/trip-check をデコードできる")
    func decodesTripCheck() throws {
        let response = try Self.decode(TripCheckResponse.self, "trip_check")
        #expect(response.apiVersion == "v1")
        #expect(response.systemID == "docomo-cycle")
        #expect(response.trip != nil)
        #expect(response.alternatives.from.count == 5)
        #expect(response.alternatives.to.count == 5)
    }

    @Test("**到着 ＝ 出発 ＋ 乗車**（サーバーが足し算を返している）")
    func arrivalIsDeparturePlusRide() throws {
        for name in ["trip_check", "trip_check_no_trip"] {
            let response = try Self.decode(TripCheckResponse.self, name)
            #expect(response.arriveInMinutes == response.departInMinutes + response.rideMinutes)
            #expect(response.arriveInMinutes <= Arrival.maxMinutes, "水平の内側")
            #expect(response.departInMinutes >= Arrival.minMinutes)
        }
    }

    @Test("**`p_trip` が非 null ⟺ 両端の予測が非 null**（契約 10）")
    func theTripExistsExactlyWhenBothEndsDo() throws {
        let both = try Self.decode(TripCheckResponse.self, "trip_check")
        #expect(both.trip != nil)
        #expect(both.from.forecast != nil && both.to.forecast != nil)

        let missing = try Self.decode(TripCheckResponse.self, "trip_check_no_trip")
        #expect(missing.trip == nil)
        #expect(missing.to.forecast == nil, "到着側が欠けている")
        #expect(missing.from.forecast != nil, "出発側は在る（片側だけ欠けた形）")
    }

    @Test("**行程の `confidence` は両端の小さいほう**（鎖は弱い環の強さしかない。W4-24）")
    func theTripConfidenceIsTheWeakerEnd() throws {
        for name in ["trip_check", "trip_check_weekday"] {
            let response = try Self.decode(TripCheckResponse.self, name)
            let trip = try #require(response.trip)
            let from = try #require(response.from.forecast).confidence
            let to = try #require(response.to.forecast).confidence
            #expect(trip.confidence == min(from, to), "\(name)")
        }
    }

    @Test("**両端の `confidence` が違う実応答で、小さいほうが採られている**（2026-09-14）")
    func theWeakerEndWinsOnRealData() throws {
        // **日曜の応答（`trip_check`）では両端とも 2** で、min と max が見分けられない
        // （成果物に `sun_holiday` のセルが無かった。§12 の 149）。平日の応答を 1 本
        // 足して、**3 と 2 が混ざった組**で確かめる——max なら 3 になる
        let response = try Self.decode(TripCheckResponse.self, "trip_check_weekday")
        let from = try #require(response.from.forecast).confidence
        let to = try #require(response.to.forecast).confidence
        #expect(from == 3 && to == 2, "前提：両端の確度が違う")
        #expect(try #require(response.trip).confidence == 2)
    }

    @Test("**平日は `confidence = 3` が出る**（9/13 の昇格が効いた。W5 §1.2）")
    func weekdaysReachTheHighestConfidence() throws {
        let response = try Self.decode(TripCheckResponse.self, "trip_check_weekday")
        #expect(try #require(response.from.forecast).confidence == 3)
        // 9/13（日）に採った応答は両端とも 2 だった——**同じポートである**
        let sunday = try Self.decode(TripCheckResponse.self, "trip_check")
        #expect(sunday.from.stationID == response.from.stationID)
        #expect(try #require(sunday.from.forecast).confidence == 2)
    }

    @Test("**別系統の混入が直っている**（§12 の 158 の修正が本番に出た）")
    func theCrossSystemBugIsFixedInProduction() throws {
        // `trip_check.json`（09-13）は**直す前**で 5 件混ざっている。
        // `trip_check_weekday.json`（09-14）は**直した後**——0 件でなければならない
        let fixed = try Self.decode(TripCheckResponse.self, "trip_check_weekday")
        let intruders = (fixed.alternatives.from + fixed.alternatives.to)
            .filter { $0.station.systemID != fixed.systemID }
        #expect(intruders.isEmpty)
        #expect(fixed.alternatives.from.isEmpty == false, "候補そのものは出ている")
    }

    @Test("**代替候補はその端点の確率の高い順**（完了条件 3。並べ替えはサーバーの仕事）")
    func alternativesComeSortedByProbability() throws {
        let response = try Self.decode(TripCheckResponse.self, "trip_check")
        let borrowing = response.alternatives.from.compactMap {
            $0.station.forecast?.rentProbability
        }
        #expect(borrowing.count == response.alternatives.from.count, "候補は必ず予測を持つ")
        #expect(borrowing == borrowing.sorted(by: >))

        let returning = response.alternatives.to.compactMap {
            $0.station.forecast?.returnProbability
        }
        #expect(returning.count == response.alternatives.to.count)
        #expect(returning == returning.sorted(by: >))
    }

    @Test("**代替候補は 1 端点 5 件・400 m 以内**（W4-25）")
    func alternativesAreNearbyAndCapped() throws {
        let response = try Self.decode(TripCheckResponse.self, "trip_check")
        for side in [response.alternatives.from, response.alternatives.to] {
            #expect(side.count <= 5, "1 端点あたり 5 件まで")
            #expect(side.allSatisfy { $0.distanceMeters <= 400 })
        }
    }

    @Test("**この応答には別系統が混ざっている**（2026-09-13 の本番のバグ。§12 の 158）")
    func thisFixtureRecordsTheCrossSystemBug() throws {
        // **わざと直さずに残してある。** 虎ノ門の行程に、厚木（約 40 km）・新横浜・蘇我の
        // ポートが「80〜362 m 先」として入っていた——`station_id` の衝突で、近傍の索引が
        // 別系統の行に上書きされていた（原因はサーバー側で直した）。
        //
        // **壊れた実データを持っておくと、端末側の防御が本物で検査できる**
        // （`TripCheckTests` の「別事業者のポートは候補にしない」）。
        let response = try Self.decode(TripCheckResponse.self, "trip_check")
        let intruders = (response.alternatives.from + response.alternatives.to)
            .filter { $0.station.systemID != response.systemID }
        #expect(intruders.count == 5)
        #expect(intruders.allSatisfy { $0.station.systemID == "hellocycling" })
        // 距離だけが正しく、中身が別のポートに差し替わる形で壊れている
        #expect(intruders.allSatisfy { $0.distanceMeters <= 400 })
        #expect(intruders.contains { ($0.station.name ?? "").contains("厚木") })
    }

    @Test("**`feeds` は 2 系統ぶん来る**（行程は 1 系統でも、形は地図と同じ）")
    func tripCheckCarriesBothFeeds() throws {
        let response = try Self.decode(TripCheckResponse.self, "trip_check")
        #expect(response.feeds.count == 2)
        #expect(response.attribution.count == 2)
        #expect(response.feed?.systemID == response.systemID)
        #expect(response.credit?.systemID == response.systemID)
    }

    @Test("**範囲外は 400 で理由が返る**（完了条件 4）")
    func outOfRangeIsARefusalWithAReason() throws {
        let problem = try Self.decode(Problem.self, "problem_arrival_out_of_range")
        #expect(problem.status == 400)
        #expect(problem.code == "arrival_out_of_range")
        #expect(problem.detail.contains("180 分先まで"), "直し方が読める文面である")
        // **地図を拡大しても直らない。** 「拡大してください」の側に流さない
        #expect(!problem.needsNarrowerBbox)
    }

    // ────────────────────────────────────────────────────────────
    // 上限なし（W7-05、PR C。2026-10-22 のデプロイの後に本番から取った）
    // ────────────────────────────────────────────────────────────
    @Test("**一覧の実応答**：欄は全ポートに付き、印の立つポートだけが「上限なし」になる（ほかは数のまま）")
    func unboundedStationsInTheRealList() throws {
        let response = try Self.decode(StationsResponse.self, "stations_unbounded")
        let feeds = response.feedIndex()
        #expect(response.stations.allSatisfy { $0.capacityUnbounded != nil })
        // 横浜の HELLO の 20110・20111（宣言の容量 1000）。**判定はサーバーの 1 か所**なので、
        // ここでは数から計算し直さず、印の立ったポートを名指しで確かめる
        let unbounded = response.stations.filter(\.isCapacityUnbounded)
        #expect(unbounded.map(\.stationID).sorted() == ["20110", "20111"])
        for station in response.stations {
            let detail = StationDetail(
                station: station, feed: feeds[station.systemID], attribution: nil,
                now: response.generatedAt)
            let capacity = try #require(detail.facts.first { $0.label == "容量" })
            let returnable = detail.availability[1].value
            if station.isCapacityUnbounded {
                #expect(returnable == StationDetail.unboundedValue, "\(station.id)")
                #expect(capacity.value == StationDetail.unboundedValue, "\(station.id)")
                #expect(capacity.note == StationDetail.unboundedCapacityNote, "\(station.id)")
            } else {
                #expect(returnable != StationDetail.unboundedValue, "\(station.id)")
                #expect(capacity.value != StationDetail.unboundedValue, "\(station.id)")
            }
        }
    }

    @Test("**詳細の実応答（ドコモの 4161）**：空き枠 32767 は消えずに届き、画面は「上限なし」とその理由")
    func unboundedDetailInTheRealResponse() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail_unbounded")
        let station = response.station
        #expect(station.isCapacityUnbounded)
        #expect(station.docks == 32767, "数は消さずに届く")
        #expect(station.capacity == nil, "ドコモは動的な系統なので、容量は送られない")
        let detail = StationDetail(
            station: station, feed: response.feeds.first, attribution: nil,
            now: response.generatedAt)
        #expect(detail.availability[1].value == StationDetail.unboundedValue)
        let capacity = try #require(detail.facts.first { $0.label == "容量" })
        #expect(capacity.value == StationDetail.unboundedValue)
        // 動的な系統の注記（「上の 2 つの数の合計」）ではなく、上限なしの注記
        #expect(capacity.note == StationDetail.unboundedCapacityNote)
    }

    @Test("**行程の実応答**：到着の 20110 は「返せる 上限なし」、出発と代わりの候補は印どおり")
    func unboundedStationsInTheRealTrip() throws {
        let response = try Self.decode(TripCheckResponse.self, "trip_check_unbounded")
        #expect(response.to.isCapacityUnbounded)
        #expect(!response.from.isCapacityUnbounded)
        let alternatives = response.alternatives.from + response.alternatives.to
        #expect(alternatives.allSatisfy { $0.station.capacityUnbounded != nil })
        let flagged = alternatives.filter(\.station.isCapacityUnbounded).map(\.station.stationID)
        #expect(flagged == ["20111"])
        let plan = TripPlan(
            response: response, now: response.generatedAt, locale: Locale(identifier: "ja_JP"),
            timeZone: try #require(TimeZone(identifier: "Asia/Tokyo")))
        #expect(plan.to.count.value == StationDetail.unboundedValue)
        #expect(plan.from.count.value != StationDetail.unboundedValue)
    }

    // ────────────────────────────────────────────────────────────
    // ふだんの傾向（W9 の PR B・iOS-5。2026-11-12 のデプロイの後に本番から取った。ドコモの 7569）
    // ────────────────────────────────────────────────────────────
    @Test("**傾向の実応答**：今日（JST）から 7 日 × 24 時間、確率は 0〜1、曜日種別は 3 つ")
    func decodesTheTrendInTheRealResponse() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail_trend")
        let trend = try #require(response.trend)
        #expect(trend.profileDate == "2026-11-11", "前日までの観測で作った版")
        #expect(trend.days.map(\.date) == (12...18).map { "2026-11-\($0)" })
        #expect(trend.days.first?.date == TrendHeatmap.dateKey(response.generatedAt), "今日は JST")
        #expect(trend.days.allSatisfy { $0.bike.count == 24 && $0.dock.count == 24 })
        #expect(Set(trend.days.map(\.dowType)) == ["weekday", "sat", "sun_holiday"])
        let values = trend.days.flatMap { $0.bike + $0.dock }.compactMap { $0 }
        #expect(values.allSatisfy { (0...1).contains($0) })
        // 傾向を足しても、ほかの欄はそのまま届く
        #expect(response.forecastCurve != nil)
    }

    @Test("**同じ曜日種別の日は同じ値**（曜日 × 時間の表。来週の木曜も今日と同じ＝予測ではない）")
    func daysOfTheSameTypeCarryTheSameValues() throws {
        let trend = try #require(
            try Self.decode(StationDetailResponse.self, "station_detail_trend").trend)
        let byType = Dictionary(grouping: trend.days, by: \.dowType)
        #expect(byType["weekday"]?.count == 5)
        for (type, days) in byType {
            let first = days[0]
            #expect(days.allSatisfy { $0.bike == first.bike && $0.dock == first.dock }, "\(type)")
        }
    }

    @Test("**出せない時間は実応答でも null で届き、灰色になる**（土曜は丸ごと、日曜は 0〜4 時。0% にしない）")
    func realGapsStayGray() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail_trend")
        let trend = try #require(response.trend)
        #expect(trend.days[2].bike.allSatisfy { $0 == nil })
        #expect(trend.days[2].dock.allSatisfy { $0 == nil })
        let sundayGaps = trend.days[3].bike.enumerated().filter { $0.element == nil }.map(\.offset)
        #expect(sundayGaps == [0, 1, 2, 3, 4])
        let state = TrendHeatmapState.make(
            detail: response, intent: .borrow, now: response.generatedAt)
        let heatmap = try #require(state.heatmap, "土曜が丸ごと欠けても、ほかの日があれば欄は出す")
        #expect(heatmap.rows[2].cells.allSatisfy { $0.percent == nil && $0.band == nil })
        #expect(heatmap.rows[2].accessibilitySummary == "11月14日（土）、データを集めています 0〜23時台")
        #expect(heatmap.rows[3].cells.filter { $0.percent == nil }.map(\.hour) == Array(0..<5))
    }

    @Test("**実応答から欄を組み立てる**：今日は木曜、いまの時間（9 時台）を指し、注記は版の日付と「予測ではない」")
    func buildsTheHeatmapFromTheRealResponse() throws {
        let response = try Self.decode(StationDetailResponse.self, "station_detail_trend")
        // 取った時刻（2026-11-12 09:16 JST）に開いた形
        let state = TrendHeatmapState.make(
            detail: response, intent: .borrow, now: response.generatedAt)
        let heatmap = try #require(state.heatmap)
        let dates = ["今日", "明日", "11/14", "11/15", "11/16", "11/17", "11/18"]
        #expect(heatmap.rows.map(\.dateText) == dates)
        #expect(heatmap.rows.map(\.weekdayText) == ["木", "金", "土", "日", "月", "火", "水"])
        let current = try #require(heatmap.current)
        #expect(current == TrendHeatmap.CellID(date: "2026-11-12", hour: 9))
        #expect(heatmap.cell(current)?.text == "11月12日（木）9時台　借りられる 40%（別の手を）")
        #expect(heatmap.rows[0].cells.filter(\.isPast).map(\.hour) == Array(0..<9))
        #expect(heatmap.footnote.contains("11月11日までの 4 週の観測"))
        #expect(heatmap.footnote.contains("予測ではありません"))
        #expect(!heatmap.title.contains("予測"))
    }
}
