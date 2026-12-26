import BikeChanceCore
import SwiftUI

/// いまの台数（開発プランの D-58）。**いちばん上に、小さく。** 大きな字は予測に残す（D-06）。
///
/// **色は付けない。** 色は確率の帯のためのもので、台数に塗ると「予測」に見える。
struct NowCard: View {
    let availability: [Availability]

    @Environment(\.dynamicTypeSize) private var typeSize
    /// 絵の欄の幅。**字と一緒に広げて、2 つの数の頭をそろえる。**
    @ScaledMetric(relativeTo: .body) private var symbolWidth: CGFloat = 30

    /// アクセシビリティの大きな字では縦に並べる（横のままだと「借り／られる」と折り返す）。
    private var layout: AnyLayout {
        typeSize.isAccessibilitySize
            ? AnyLayout(VStackLayout(alignment: .leading, spacing: 12))
            : AnyLayout(HStackLayout(alignment: .top, spacing: 16))
    }

    var body: some View {
        layout {
            ForEach(availability) { item in
                counter(item).frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .padding(.vertical, 2)
    }

    private func counter(_ item: Availability) -> some View {
        HStack(spacing: 8) {
            Image(systemName: item.intent.symbolName)
                .font(.body.weight(.medium))
                .foregroundStyle(.secondary)
                .frame(width: symbolWidth)
            VStack(alignment: .leading, spacing: 0) {
                Text(item.title).font(.caption).foregroundStyle(.secondary)
                number(item)
                // 停止中は数を出さない。代わりに理由を出す（`StationDetail` の規則）
                if let caution = item.caution {
                    Text(caution).font(.caption2).foregroundStyle(.orange)
                }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(item.accessibilityLabel)
    }

    private func number(_ item: Availability) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 2) {
            Text(item.value)
                .font(.system(.title2, design: .rounded).weight(.semibold))
                .monospacedDigit()
            if let unit = item.unit {
                Text(unit).font(.subheadline)
            }
        }
    }
}

/// 「いま」の見出し。**実測値なので、観測の時刻を必ず添える**（CLAUDE.md §2 の 7）。
struct NowHeader: View {
    let freshness: Freshness

    var body: some View {
        // 1 行に収まらなければ（大きな字・更新が滞っているとき）、時刻を下の行に置く
        ViewThatFits(in: .horizontal) {
            HStack {
                title
                Spacer()
                observed
            }
            VStack(alignment: .leading, spacing: 2) {
                title
                observed
            }
        }
    }

    private var title: some View { Text("いま") }

    private var observed: some View {
        Label(
            freshness.label,
            systemImage: freshness.isPresentable ? "clock" : "clock.badge.exclamationmark"
        )
        .font(.caption)
        .foregroundStyle(freshness.isPresentable ? Color.secondary : Color.orange)
    }
}

extension RideIntent {
    /// 台数の欄に添える絵。
    var symbolName: String {
        switch self {
        case .borrow: "bicycle"
        case .returnBike: "parkingsign"
        }
    }
}
