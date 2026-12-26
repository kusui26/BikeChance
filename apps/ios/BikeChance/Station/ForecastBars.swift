import BikeChanceCore
import SwiftUI

/// 予測のある時刻ごとの棒（開発プランの D-58）。上に数字、下に時刻、色は地図と同じ 3 段。
///
/// **棒をつながない・線を引かない**（W7 プラン §10.3）。水平の境目では森と B3 が切り替わって
/// 段が立つので、線にすると段が「動き」に見える。
///
/// **棒の間隔は時刻に比例しない**（はじめの 4 本は 5 分おき、最後は 1 時間おき）。だから棒の下に
/// 必ず時刻を出す。**高さは 0〜100% に固定する**——自動にすると、5% の差が崖に見える。
///
/// **Swift Charts を使わない。** 棒の 1 本ずつを押せるボタンにすると、押す所も読み上げも素直になる。
struct ForecastBars: View {
    let points: [ForecastTimeline.Point]
    /// 大きな字が話している棒。
    let selected: Date?
    /// 地図で選んだ到着の点線を引く所（この添字の棒と、次の棒のあいだ）。
    let markIndex: Int?
    let tap: (Date) -> Void

    /// 棒の上の数字と下の時刻の字（pt）。字の大きさの設定に合わせて育つ。
    @ScaledMetric(relativeTo: .caption2) private var preferredTextSize: CGFloat = 11
    /// 幅が足りないときに縮めてよい下限（pt）。
    private static let minimumTextSize: CGFloat = 9
    /// 隣の時刻の字とのあいだ（pt。片側）。**触れ合うと 1 つの長い数字に見える。**
    private static let clockGap: CGFloat = 1

    /// 全体の高さ（pt）。読み込み中の場所取りにも使う。
    static let height: CGFloat = plotHeight + 20
    private static let plotHeight: CGFloat = 128
    /// 100% の棒の高さ（pt）。上に数字の分を空ける。
    private static let fullBarHeight: CGFloat = 104
    /// 0% でも、棒が在ると分かる高さ（%）。
    private static let minimumBarPercent = 2
    private static let barInset: CGFloat = 5.5
    private static let cornerRadius: CGFloat = 4

    var body: some View {
        // **幅に収まる、いちばん大きい字を選ぶ**（iPhone SE に 10 本並ぶと、そのままでは触れ合う）
        ViewThatFits(in: .horizontal) {
            ForEach(textSizes, id: \.self) { columns(textSize: $0) }
        }
        .animation(.snappy, value: points.map(\.display.percent))
    }

    private var textSizes: [CGFloat] {
        Array(stride(from: preferredTextSize, through: Self.minimumTextSize, by: -1))
    }

    private func columns(textSize: CGFloat) -> some View {
        HStack(alignment: .bottom, spacing: 0) {
            ForEach(Array(points.enumerated()), id: \.element.id) { index, point in
                Button {
                    tap(point.id)
                } label: {
                    column(point, textSize: textSize, isMarked: index == markIndex)
                }
                .buttonStyle(.plain)
                .accessibilityLabel(point.accessibilityLabel)
                .accessibilityAddTraits(point.id == selected ? .isSelected : [])
            }
        }
    }

    private func column(
        _ point: ForecastTimeline.Point, textSize: CGFloat, isMarked: Bool
    ) -> some View {
        VStack(spacing: 4) {
            plot(point, textSize: textSize)
                .overlay(alignment: .trailing) {
                    if isMarked { MapArrivalMark() }
                }
            clock(point, textSize: textSize)
        }
        .frame(maxWidth: .infinity)
        .contentShape(Rectangle())
    }

    /// 棒の下の時刻。**太い字の幅で場所を取っておく**——選んだ棒だけ字が太くなっても、
    /// 切れたり、ほかの棒と違う大きさになったりしない。
    private func clock(_ point: ForecastTimeline.Point, textSize: CGFloat) -> some View {
        let isSelected = point.id == selected
        return Text(point.clock)
            .fontWeight(.semibold)
            .hidden()
            .overlay {
                Text(point.clock)
                    .fontWeight(isSelected ? .semibold : .regular)
                    .foregroundStyle(isSelected ? .primary : .secondary)
                    .fixedSize()
            }
            .font(.system(size: textSize))
            .monospacedDigit()
            .lineLimit(1)
            .padding(.horizontal, Self.clockGap)
    }

    private func plot(_ point: ForecastTimeline.Point, textSize: CGFloat) -> some View {
        VStack(spacing: 2) {
            Text("\(point.display.percent)%")
                .font(.system(size: textSize, weight: .semibold, design: .rounded))
                .monospacedDigit()
                .fixedSize()
            RoundedRectangle(cornerRadius: Self.cornerRadius)
                .fill(point.display.band.color)
                .frame(height: Self.barHeight(point.display.percent))
                .padding(.horizontal, Self.barInset)
        }
        .frame(maxWidth: .infinity)
        .frame(height: Self.plotHeight, alignment: .bottom)
        .background(
            point.id == selected ? Color.pickedForecast : .clear,
            in: RoundedRectangle(cornerRadius: Self.cornerRadius + 2))
    }

    private static func barHeight(_ percent: Int) -> CGFloat {
        fullBarHeight * CGFloat(max(percent, minimumBarPercent)) / 100
    }
}

/// 地図で選んだ到着の印。**棒ではなく点線で示す**——そこに予測の棒は無い（サーバーが補間した 1 点）。
private struct MapArrivalMark: View {
    private static let width: CGFloat = 1.5
    /// 点線の上に空ける高さ（pt）。棒の上の数字と同じ高さから始めない。
    private static let topInset: CGFloat = 10

    var body: some View {
        VerticalLine()
            .stroke(
                Color.primary.opacity(0.55),
                style: StrokeStyle(lineWidth: Self.width, dash: [4, 3])
            )
            .frame(width: Self.width)
            .padding(.top, Self.topInset)
            // 棒の列の境目に、線の真ん中を合わせる
            .offset(x: Self.width / 2)
            .accessibilityHidden(true)
    }
}

/// **`nonisolated` にする**：SwiftUI は図形の形を画面のスレッドの外でも計算する。アプリの既定は MainActor。
private nonisolated struct VerticalLine: Shape {
    func path(in rect: CGRect) -> Path {
        Path { path in
            path.move(to: CGPoint(x: rect.midX, y: rect.minY))
            path.addLine(to: CGPoint(x: rect.midX, y: rect.maxY))
        }
    }
}

extension Color {
    /// 選んでいる時刻の下地（棒と一覧で同じ）。
    static let pickedForecast = Color.secondary.opacity(0.14)
}
