import BikeChanceCore
import SwiftUI

/// 「これから 3 時間」の欄（開発プランの D-58）。**判断は `ForecastOutlook` に置いてある。** ここは並べるだけ。
///
/// 上に大きな字の見通しを 1 つ、下に予測のある時刻ごとの棒。棒を押すと、大きな字がその時刻の話になる。
struct ForecastCard: View {
    let outlook: ForecastOutlook
    /// 押した棒の時刻。
    @Binding var picked: Date?
    let retry: () -> Void

    @Environment(\.dynamicTypeSize) private var typeSize

    /// この字の大きさから、棒の代わりに一覧で出す（棒の上の数字が隣と重なる）。
    private static let rowsFrom = DynamicTypeSize.xxLarge

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let headline = outlook.headline {
                ForecastHeadline(headline: headline)
            }
            if let note = outlook.changedNote {
                changedNote(note)
            }
            bars
        }
        .padding(.vertical, 6)
        .sensoryFeedback(.selection, trigger: picked)
    }

    /// いまの台数と食い違って見えるときの 1 行。
    private func changedNote(_ note: String) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 5) {
            Image(systemName: "arrow.trianglehead.2.clockwise").accessibilityHidden(true)
            Text(note).fixedSize(horizontal: false, vertical: true)
        }
        .font(.caption)
        .foregroundStyle(.orange)
    }

    @ViewBuilder
    private var bars: some View {
        switch outlook.bars {
        case .loading:
            // 棒と同じ高さを取っておく（届いたときに、下の欄が動かない）
            ProgressView().frame(maxWidth: .infinity, minHeight: ForecastBars.height)
        case .failed(let message):
            notice(message, symbol: "exclamationmark.triangle")
            Button("もう一度読み込む", action: retry).buttonStyle(.borderless)
        case .unavailable(let message):
            notice(message, symbol: "questionmark.circle")
        case .available(let timeline):
            if typeSize >= Self.rowsFrom {
                ForecastRows(points: timeline.points, selected: outlook.headline?.bar, tap: tap)
            } else {
                ForecastBars(
                    points: timeline.points, selected: outlook.headline?.bar,
                    markIndex: outlook.mapMarkIndex, tap: tap)
            }
        }
    }

    private func notice(_ text: String, symbol: String) -> some View {
        Label(text, systemImage: symbol)
            .font(.subheadline)
            .foregroundStyle(.secondary)
    }

    private func tap(_ bar: Date) {
        picked = outlook.picked(afterTapping: bar, previous: picked)
    }
}

/// 大きな字の見通し。**断定しない**（「借りられます」ではなく「借りられる可能性 80%」）。
struct ForecastHeadline: View {
    let headline: ForecastOutlook.Headline

    @Environment(\.dynamicTypeSize) private var typeSize

    /// 1 行に収めるために縮めてよい下限。アクセシビリティの大きな字では縮めずに折り返す。
    private static let minimumScale = 0.7

    private var display: ForecastDisplay { headline.display }

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            ViewThatFits(in: .horizontal) {
                HStack(spacing: 6) { arrival }
                VStack(alignment: .leading, spacing: 0) { arrival }
            }
            Text(display.headline)
                .font(.system(.title, design: .rounded).weight(.bold))
                .foregroundStyle(display.band.textColor)
                .lineLimit(typeSize.isAccessibilitySize ? nil : 1)
                .minimumScaleFactor(typeSize.isAccessibilitySize ? 1 : Self.minimumScale)
                // 縮めるのは幅が足りないときだけ（行の高さの見積もりが低いと、高さに合わせて縮んだ）
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) { reading }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(headline.accessibilityLabel)
    }

    /// いつの話か。**地図で選んだ時刻なら、そう言う**（下に同じ時刻の棒は無い）。
    @ViewBuilder
    private var arrival: some View {
        Text(display.arrival)
            .font(.subheadline.weight(.semibold))
            .monospacedDigit()
        if headline.isMapArrival {
            Text(ForecastOutlook.mapArrivalNote)
                .font(.caption)
                .foregroundStyle(.secondary)
        }
    }

    /// 帯の言い換えと、確度が低いときの印（新設ポート・鮮度不良・再配置直後。鵜呑みにさせない）。
    @ViewBuilder
    private var reading: some View {
        Text(display.band.label)
            .font(.subheadline)
            .foregroundStyle(.secondary)
        if display.isReference {
            Text("参考値")
                .font(.caption2.weight(.medium))
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(.quaternary, in: Capsule())
        }
    }
}
