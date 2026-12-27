import Foundation
import Testing

@testable import BikeChanceCore

/// 公式アプリへ進む行（D-60）。**開く先を言い、空きがあるとは言わない。**
@Suite("公式アプリへの行")
struct OfficialAppTests {
    private func row(_ json: String) throws -> OfficialAppRow? {
        OfficialAppRow(app: try JSONDecoder().decode(OfficialApp.self, from: Data(json.utf8)))
    }

    /// 本番の詳細の応答に、`official_app` だけを足したもの。
    private func detail(officialApp: Any) throws -> StationDetailResponse {
        let raw = try ContractTests.fixture("station_detail_trend")
        var body = try #require(JSONSerialization.jsonObject(with: raw) as? [String: Any])
        body["official_app"] = officialApp
        return try V1Client.decoded(
            StationDetailResponse.self, from: JSONSerialization.data(withJSONObject: body))
    }

    @Test("ポートのページが開くときは、このポートと言う")
    func portTarget() throws {
        let row = try #require(
            try row(
                #"{"target":"port","service_name":"HELLO CYCLING","url":"https://www.hellocycling.jp/app/port/detail/10139?referrer=odpt"}"#
            ))
        #expect(row.caption == "HELLO CYCLING で、このポートを開きます")
        #expect(
            row.url.absoluteString
                == "https://www.hellocycling.jp/app/port/detail/10139?referrer=odpt")
    }

    @Test("ストアのページが開くときは、App Store と言う")
    func storeTarget() throws {
        let row = try row(
            #"{"target":"store","service_name":"NOLL","url":"https://apps.apple.com/jp/app/id1475196715"}"#
        )
        #expect(row?.caption == "App Store で NOLL を開きます")
    }

    @Test("知らない種類でも行は出す")
    func unknownTarget() throws {
        let row = try row(
            #"{"target":"reserve","service_name":"NOLL","url":"https://docomo-cycle.jp/"}"#)
        #expect(row?.caption == "NOLL を開きます")
    }

    @Test(
        "行き先が https でない・名前が無い・読めないときは出さない",
        arguments: [
            #"{"target":"port","service_name":"HELLO CYCLING","url":"hellocycling://start"}"#,
            #"{"target":"port","service_name":"HELLO CYCLING","url":"http://www.hellocycling.jp/"}"#,
            #"{"target":"port","service_name":"","url":"https://www.hellocycling.jp/"}"#,
            #"{"target":"port","url":"https://www.hellocycling.jp/"}"#,
            #"{"target":"port","service_name":"HELLO CYCLING","url":""}"#,
            #"{}"#,
        ])
    func hidden(json: String) throws {
        #expect(try row(json) == nil)
    }

    // MARK: - 詳細の応答の中で

    @Test("詳細の応答から行を作る")
    func inDetail() throws {
        let response = try detail(officialApp: [
            "target": "store", "service_name": "NOLL",
            "url": "https://apps.apple.com/jp/app/id1475196715",
        ])
        #expect(OfficialAppRow(app: response.officialApp)?.caption == "App Store で NOLL を開きます")
    }

    @Test("この欄を返さないサーバー（1.2 より前）の応答も読め、行は出さない")
    func olderServer() throws {
        let response = try ContractTests.decode(StationDetailResponse.self, "station_detail_trend")
        #expect(response.officialApp == nil)
        #expect(OfficialAppRow(app: response.officialApp) == nil)
    }

    @Test("**この欄の形が違っても、ポートの画面のほかの欄は読める**", arguments: ["not an object", ""])
    func malformedDoesNotBreakTheResponse(value: String) throws {
        let response = try detail(officialApp: value)
        #expect(OfficialAppRow(app: response.officialApp) == nil)
        #expect(response.forecastCurve != nil)
        #expect(response.trend != nil)
    }
}
