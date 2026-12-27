import Foundation

/// 事業者の公式アプリへの行き先（`/v1` の詳細の `official_app`。開発プランの D-60）。
///
/// **行き先と名前はサーバーが決める。** 事業者がページや名前を変えたときに、アプリを出し直さずに
/// 直せる（ドコモ・バイクシェアは 2026-11-24 にサービスの名前を NOLL に変えた）。
///
/// **この欄の形が違っても、応答ごと捨てない。** 無くても困らない行のために、ポートの画面を
/// 出せなくしない——読めない値は nil にして、行を出すかは `OfficialAppRow` が決める。
public struct OfficialApp: Decodable, Equatable, Sendable {
    /// 押すと開くもの。
    public enum Target: String, Equatable, Sendable {
        /// このポートのページ。**公式アプリが入っていれば、アプリのこのポートが開く。**
        case port
        /// App Store のページ。
        case store
    }

    /// 知らない種類のときは nil（**行は出し、開く先の名前だけを言う**）。
    public let target: Target?
    /// 利用者が知っているサービスの名前。
    public let serviceName: String?
    public let url: URL?

    public init(target: Target?, serviceName: String?, url: URL?) {
        self.target = target
        self.serviceName = serviceName
        self.url = url
    }

    public init(from decoder: any Decoder) {
        let values = try? decoder.container(keyedBy: CodingKeys.self)
        let name = try? values?.decode(String.self, forKey: .target)
        target = name.flatMap(Target.init(rawValue:))
        serviceName = try? values?.decode(String.self, forKey: .serviceName)
        url = try? values?.decode(URL.self, forKey: .url)
    }

    private enum CodingKeys: String, CodingKey {
        case target
        case serviceName = "service_name"
        case url
    }
}

/// 公式アプリへ進む行に出す文（D-60）。
///
/// **このアプリでは予約も貸し出しもできない**ので、予報を見た人が次に行く所を 1 行で示す。
/// 空きがあるとは言わない（確率はすぐ上に出ている）。
public struct OfficialAppRow: Equatable, Sendable {
    public static let title = "予約・利用は公式アプリで"

    public let caption: String
    public let url: URL

    /// **https でない行き先は出さない。** サーバーの応答でも、別のアプリを直接起こす形は受けない。
    /// 名前の無い行き先も出さない（どこへ行くのかを言えない）。
    public init?(app: OfficialApp?) {
        guard let app, let url = app.url, url.scheme == "https", let name = app.serviceName,
            !name.isEmpty
        else { return nil }
        self.caption = Self.caption(target: app.target, name: name)
        self.url = url
    }

    private static func caption(target: OfficialApp.Target?, name: String) -> String {
        switch target {
        case .port?: "\(name) で、このポートを開きます"
        case .store?: "App Store で \(name) を開きます"
        case nil: "\(name) を開きます"
        }
    }
}
