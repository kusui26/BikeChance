import BikeChanceCore
import SwiftUI

/// 予測のある時刻ごとの一覧（開発プランの D-58）。**字が大きいときに、棒の代わりに出す**——
/// 中身は `ForecastBars` と同じで、押したときの動きも同じ。
struct ForecastRows: View {
    let points: [ForecastTimeline.Point]
    /// 大きな字が話している時刻。
    let selected: Date?
    let tap: (Date) -> Void

    /// 欄の幅を決めるための、いちばん長い字。**どの行も同じ幅を取り、棒の頭と右端をそろえる。**
    private static let widestClock = "00:00"
    private static let widestPercent = "\(ForecastDisplay.maxPercent)%"

    private static let barHeight: CGFloat = 12
    private static let rowPadding: CGFloat = 4

    var body: some View {
        VStack(spacing: 0) {
            ForEach(points) { point in
                Button {
                    tap(point.id)
                } label: {
                    row(point)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(point.accessibilityLabel)
                .accessibilityAddTraits(point.id == selected ? .isSelected : [])
            }
        }
        .padding(.horizontal, -Self.rowPadding)
    }

    private func row(_ point: ForecastTimeline.Point) -> some View {
        HStack(spacing: 10) {
            Text(Self.widestClock).fontWeight(.semibold).hidden()
                .overlay(alignment: .leading) {
                    Text(point.clock).fontWeight(point.id == selected ? .semibold : .regular)
                }
                .font(.subheadline)
            bar(point)
            Text(Self.widestPercent).hidden()
                .overlay(alignment: .trailing) { Text("\(point.display.percent)%") }
                .font(.system(.subheadline, design: .rounded).weight(.semibold))
        }
        .monospacedDigit()
        .lineLimit(1)
        .padding(Self.rowPadding)
        .background(
            point.id == selected ? Color.pickedForecast : .clear,
            in: RoundedRectangle(cornerRadius: 8)
        )
        .contentShape(Rectangle())
    }

    private func bar(_ point: ForecastTimeline.Point) -> some View {
        Capsule()
            .fill(Color.secondary.opacity(0.12))
            .overlay(alignment: .leading) {
                GeometryReader { proxy in
                    Capsule()
                        .fill(point.display.band.color)
                        .frame(width: Self.barWidth(point.display.percent, full: proxy.size.width))
                }
            }
            .frame(height: Self.barHeight)
    }

    /// 0% でも丸が 1 つ残る幅。
    private static func barWidth(_ percent: Int, full: CGFloat) -> CGFloat {
        max(barHeight, full * CGFloat(percent) / 100)
    }
}
