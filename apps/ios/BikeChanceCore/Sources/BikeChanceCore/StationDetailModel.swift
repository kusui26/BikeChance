import Foundation
import Observation

/// ポート詳細の応答（`/v1/stations/{system}/{station_id}`）を取る（iOS-3）。
///
/// **地図の 1 行では足りないものだけ**をこの応答から出す——到着時刻ごとの予測と、ふだんの傾向。
/// 台数と鮮度は地図の行のまま（ピンと同じ値。地図が 60 秒ごとに新しくする）。
///
/// **開いたままなら、新しい予測が出る間隔で取り直す**（`keepFresh`）。それより速くは叩かない。
/// `StationsModel` と同じく、状態を 1 つの列挙で持つ。
@MainActor
@Observable
public final class StationDetailModel {
    public enum State: Equatable, Sendable {
        case loading
        case loaded(StationDetailResponse)
        /// 取れず、前に取れた応答も無い。**理由をそのまま出す**（サーバーの `detail`）。
        case failed(String)
    }

    public private(set) var state: State = .loading

    /// 理由が分からない失敗。
    public static let failedText = "通信に失敗しました。"

    /// 開いているあいだに取り直す間隔（秒）。**推論の周期（5 分）と同じ**——それより短くしても、
    /// 新しい予測はまだ無い（D-58）。
    public static let refreshInterval: TimeInterval = 300

    /// 取れた予測が、ほしい観測より古いときに取り直す間隔（秒）。**CDN の控え（60 秒）と同じ。**
    ///
    /// 新しい予測が出た直後は、CDN が 1 つ前の応答を最大 3 分返す。そこで 5 分待つと、
    /// 棒だけが古いまま残る。
    public static let catchUpInterval: TimeInterval = 60

    public init() {}

    /// 画面が開いているあいだ、取っては待つ。**画面の `.task` から呼ぶ**（画面が消えれば取り消される）。
    ///
    /// 取り直さないと、「数分で新しい予測に変わります」（`ForecastOutlook.changedText`）が
    /// 本当にならない。
    ///
    /// - Parameters:
    ///   - wanted: この時刻以降の観測に基づく予測がほしい、という目安
    ///     （`ForecastOutlook.wantedBasis`）。
    ///   - wait: 待ち方。**検査が時間を待たずに済むように**差し替え口にする。
    public func keepFresh(
        client: V1Client,
        system: String,
        stationID: String,
        wanted: Date? = nil,
        wait: (TimeInterval) async throws -> Void = { try await Task.sleep(for: .seconds($0)) }
    ) async {
        while !Task.isCancelled {
            await load(client: client, system: system, stationID: stationID)
            do {
                try await wait(nextRefresh(wanted: wanted))
            } catch {
                return  // 待っているあいだに画面が消えた
            }
        }
    }

    /// 次に取り直すまでの秒数。**ほしい観測より古い予測が返ったら、早めに取り直す。**
    private func nextRefresh(wanted: Date?) -> TimeInterval {
        guard let wanted, case .loaded(let response) = state,
            let basis = response.forecastCurve?.baseObservedAt, basis < wanted
        else { return StationDetailModel.refreshInterval }
        return StationDetailModel.catchUpInterval
    }

    /// 1 度取りに行く。
    ///
    /// **前に取れた応答は、取れるまで出したままにする。取れなくても消さない**——予測には
    /// 基づく観測の時刻が、傾向には版の日付が付いていて、古さは値が自分で言う。
    /// 失敗の後に呼んだとき（「もう一度」）だけ、読み込み中に戻す。
    ///
    /// **前より古い応答が返ったら、捨てる**（CDN は新しい応答の後に古い控えを返すことがある。
    /// 新しい予測が、取り直して古い予測に戻るのを避ける）。
    ///
    /// **取り消しは失敗として出さない**（画面が消えた・取り直しが始まった）。`URLSession` は
    /// 取り消しを `URLError.cancelled` で返すので、エラーの型ではなく `Task.isCancelled` で見る。
    public func load(client: V1Client, system: String, stationID: String) async {
        if case .failed = state { state = .loading }
        do {
            let response = try await client.stationDetail(system: system, stationID: stationID)
            guard !Task.isCancelled else { return }
            if case .loaded(let held) = state, response.generatedAt < held.generatedAt { return }
            state = .loaded(response)
        } catch {
            guard !Task.isCancelled, !(error is CancellationError) else { return }
            if case .loaded = state { return }
            state = .failed((error as? V1Error)?.message ?? StationDetailModel.failedText)
        }
    }
}
