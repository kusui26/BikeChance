import BikeChanceCore
import MapKit
import SwiftUI

/// 行き先を探す検索の欄（開発プランの D-58）。**画面のいちばん上に置く。**
struct PlaceSearchField: View {
    @Binding var text: String
    var isTyping: FocusState<Bool>.Binding
    let submit: () -> Void
    let clear: () -> Void

    private static let height: CGFloat = 50

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "magnifyingglass")
                .font(.body.weight(.semibold))
                .foregroundStyle(.tint)
                .accessibilityHidden(true)
            TextField("駅名・施設名・住所で検索", text: $text)
                .focused(isTyping)
                .submitLabel(.search)
                .autocorrectionDisabled()
                .onSubmit(submit)
                // 字が入ると薄い字の案内が消え、読み上げでは何の欄か分からなくなる
                .accessibilityLabel("行き先を検索")
            if !text.isEmpty {
                Button(action: clear) {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                }
                .accessibilityLabel("検索の文字を消す")
            }
        }
        .padding(.horizontal, 16)
        .frame(minHeight: Self.height)
        .background(Color(.systemBackground), in: Capsule())
        .overlay {
            Capsule().strokeBorder(.tint.opacity(isTyping.wrappedValue ? 1 : 0.35), lineWidth: 1.5)
        }
        // 枠や虫めがねを押しても、打ち始められるようにする
        .contentShape(Capsule())
        .onTapGesture { isTyping.wrappedValue = true }
        .shadow(color: .black.opacity(0.12), radius: 6, y: 2)
        .padding(.horizontal, 16)
        .padding(.bottom, 10)
    }
}

/// 打つたびに出る候補。
struct PlaceSuggestions: View {
    let completer: PlaceCompleter
    let choose: (MKLocalSearchCompletion) -> Void

    var body: some View {
        List {
            if completer.suggestions.isEmpty {
                emptyRow.listRowBackground(Color.clear)
            }
            ForEach(completer.suggestions, id: \.self) { suggestion in
                Button {
                    choose(suggestion)
                } label: {
                    row(suggestion)
                }
                .buttonStyle(.plain)
            }
        }
        .listStyle(.plain)
        .scrollDismissesKeyboard(.immediately)
        // キーボードは透けるので、その下まで地の色を敷く（地図の色が透けて見えた）
        .background { Color(.systemBackground).ignoresSafeArea() }
    }

    /// 候補が無いとき。**まだ探しているのか・無いのか・つながらないのかを分けて言う。**
    @ViewBuilder
    private var emptyRow: some View {
        switch completer.phase {
        case .idle, .searching:
            ProgressView().frame(maxWidth: .infinity)
        case .finished:
            Text("見つかりませんでした。").foregroundStyle(.secondary)
        case .failed:
            Text("検索できませんでした。通信の状態を確かめてください。").foregroundStyle(.secondary)
        }
    }

    private func row(_ suggestion: MKLocalSearchCompletion) -> some View {
        HStack(spacing: 12) {
            Image(systemName: "mappin.circle.fill")
                .font(.title3)
                .foregroundStyle(.indigo)
                .accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text(suggestion.title)
                if !suggestion.subtitle.isEmpty {
                    Text(suggestion.subtitle)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .contentShape(Rectangle())
    }
}

/// `MKLocalSearchCompleter` の薄い包み。**打つたびに候補が入れ替わる。**
///
/// `MKLocalSearchCompleterDelegate` は `NSObject` を要求するので、`@Observable` の
/// 値型にはできない。**変わるのは候補と、探しているかどうかだけ**なので、そこだけを公開する。
@MainActor
@Observable
final class PlaceCompleter: NSObject, MKLocalSearchCompleterDelegate {
    enum Phase: Equatable {
        case idle
        case searching
        /// 答えが返った（候補が空なら、見つからなかった）。
        case finished
        case failed
    }

    private(set) var suggestions: [MKLocalSearchCompletion] = []
    private(set) var phase: Phase = .idle
    private let completer = MKLocalSearchCompleter()
    private var lastQuery = ""

    override init() {
        super.init()
        completer.delegate = self
        // **住所と目印だけ**。「クエリ」（＝『近くのカフェ』のような検索語）は、
        // 座標が 1 点に定まらないので目的地にならない
        completer.resultTypes = [.address, .pointOfInterest]
    }

    /// その文字の候補の先頭。**答えがまだなら nil**——「新」の候補が残っているうちに「新宿三丁目」で
    /// 検索のキーを押すと、前の候補の場所に決まってしまう。
    func best(for query: String) -> MKLocalSearchCompletion? {
        phase == .finished && query == lastQuery ? suggestions.first : nil
    }

    /// 打った文字で探し直す。**前の候補は、次が返るまで出したままにする**（打つたびに点滅させない）。
    ///
    /// **同じ文字なら探し直さない。** 末尾に空白を足しただけでも呼ばれ、同じ文字を渡しても
    /// 答えが返るとは限らない（探している印が回り続ける）。
    func update(query: String, around origin: Coordinate) {
        guard query != lastQuery else { return }
        lastQuery = query
        completer.region = .nearby(origin)
        completer.queryFragment = query
        phase = query.isEmpty ? .idle : .searching
        if query.isEmpty { suggestions = [] }
    }

    // **`MKLocalSearchCompleterDelegate` の呼び出しは主スレッドに来る**（MapKit が
    // そう注釈している）。`nonisolated` にして `Task { @MainActor }` で渡し直すと、
    // `MKLocalSearchCompletion` が `Sendable` でないぶん境界をまたげない
    func completerDidUpdateResults(_ completer: MKLocalSearchCompleter) {
        guard !lastQuery.isEmpty else { return }  // 消した後に届いた、前の文字の答え
        suggestions = completer.results
        phase = .finished
    }

    /// **「見つからない」は失敗ではない。** 残りは通信の失敗などで、理由は細かく言わない。
    func completer(_ completer: MKLocalSearchCompleter, didFailWithError error: Error) {
        guard !lastQuery.isEmpty else { return }
        suggestions = []
        phase = error.saysNothingWasFound ? .finished : .failed
    }
}

extension Error {
    /// 探したが、無かった。
    fileprivate var saysNothingWasFound: Bool {
        (self as? MKError)?.code == .placemarkNotFound
    }
}

/// 候補か、打った文字から、場所を 1 つに決める探し方。
@MainActor
struct PlaceSearch {
    /// 検索の欄に出す名前。
    let name: String
    private let request: MKLocalSearch.Request

    init(_ suggestion: MKLocalSearchCompletion) {
        name = suggestion.title
        request = MKLocalSearch.Request(completion: suggestion)
    }

    init(text: String, around origin: Coordinate) {
        name = text
        request = MKLocalSearch.Request()
        request.naturalLanguageQuery = text
        request.region = .nearby(origin)
        request.resultTypes = [.address, .pointOfInterest]
    }

    enum Answer {
        case found(Coordinate)
        case notFound
        /// 調べられなかった（つながらない・混んでいる）。**「無い」と混ぜない。**
        case failed
    }

    func answer() async -> Answer {
        do {
            let found = try await MKLocalSearch(request: request).start()
            guard let point = found.mapItems.first?.location.coordinate else { return .notFound }
            return .found(Coordinate(latitude: point.latitude, longitude: point.longitude))
        } catch {
            return error.saysNothingWasFound ? .notFound : .failed
        }
    }
}

extension MKCoordinateRegion {
    /// 出発ポートの周り。**探す範囲をここに寄せる**（遠くの同名の駅を上に出さない）。
    fileprivate static func nearby(_ center: Coordinate) -> MKCoordinateRegion {
        let spanDegrees = 0.5
        return MKCoordinateRegion(
            center: CLLocationCoordinate2D(center),
            span: MKCoordinateSpan(latitudeDelta: spanDegrees, longitudeDelta: spanDegrees))
    }
}
