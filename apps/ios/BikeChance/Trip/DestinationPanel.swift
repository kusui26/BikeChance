import BikeChanceCore
import SwiftUI

/// 行き先を選ぶ画面の下の欄（開発プランの D-58）。検索した場所に近いポートの一覧か、地図で選んだ
/// ポート。**判断は `DestinationModel` と `DestinationRow` に置いてある。**
struct DestinationPanel: View {
    let model: DestinationModel
    let now: Date
    /// 一覧の行が押された。
    let pick: (StationCurrent) -> Void
    /// 「このポートに返す」が押された。
    let decide: (StationCurrent) -> Void
    /// 失敗した検索を、もう一度。
    let retry: () -> Void
    let showCredits: () -> Void

    private static let cornerRadius: CGFloat = 24
    /// 一覧の高さの上限（pt）。**3 行と少し**——4 行目が覗くので、下へ続くと分かる。地図を広く残す。
    private static let listHeight: CGFloat = 178
    /// クレジットの小さな字を押しやすくするための、見えない余白（pt）。
    private static let creditTapPadding: CGFloat = 10

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            content
            if model.selected != nil || isSearching { decideButton }
            DestinationLegend(freshness: model.feed?.freshness(now: now))
            // **データを出す画面から、クレジットが見えるようにする**（この画面は地図の下の 1 行を隠す）
            Button(action: showCredits) {
                CreditLabel()
                    .padding(.vertical, Self.creditTapPadding)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .foregroundStyle(.secondary)
            .padding(.vertical, -Self.creditTapPadding)
        }
        .padding(16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background {
            UnevenRoundedRectangle(
                topLeadingRadius: Self.cornerRadius, topTrailingRadius: Self.cornerRadius
            )
            .fill(Color(.systemBackground))
            .shadow(color: .black.opacity(0.15), radius: 8, y: -2)
            .ignoresSafeArea(edges: .bottom)
        }
    }

    /// 場所か、まわりのポートを調べている。**欄の高さを、答えが出たときと同じにしておく**
    /// （届いたときに地図がずれない）。
    private var isSearching: Bool {
        switch model.search {
        case .locating, .loading: true
        case .none, .found, .failed: false
        }
    }

    private var decideButton: some View {
        Button {
            if let selected = model.selected { decide(selected) }
        } label: {
            Text("このポートに返す").font(.headline).frame(maxWidth: .infinity)
        }
        .buttonStyle(.borderedProminent)
        .controlSize(.large)
        .disabled(model.selected == nil)
    }

    @ViewBuilder
    private var content: some View {
        switch model.search {
        case .none:
            mapChoice
        case .locating(let name):
            header(name)
            loading
        case .loading(let place):
            header(place.name)
            loading
        case .found(let place, _):
            header(place.name)
            if model.listed.isEmpty {
                notice("この場所の近くに、\(model.systemName)のポートが見つかりませんでした。")
            } else {
                rows(from: place.coordinate)
            }
        case .failed(_, let message):
            Label(message, systemImage: "exclamationmark.triangle")
                .font(.subheadline)
                .foregroundStyle(.orange)
            Button("もう一度探す", action: retry)
            // 地図のほうも同じ理由で出せないなら、2 度言わない
            if model.selected != nil || model.mapNotice != message { mapChoice }
        }
    }

    /// 地図で選んだポート。まだなら、押すように促すか、地図にポートが出ない理由を言う。
    @ViewBuilder
    private var mapChoice: some View {
        if let selected = model.selected {
            VStack(alignment: .leading, spacing: 2) {
                Text(selected.name ?? "（名称未取得）").font(.headline)
                // **実測値には観測時刻を添える**（W6-32、所見 196）
                Text(selected.currentLine(for: .returnBike, feed: model.feed, now: now))
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .accessibilityElement(children: .combine)
        } else if let message = model.mapNotice {
            notice(message)
        } else {
            Label(DestinationModel.tapHint, systemImage: "hand.tap")
                .font(.subheadline.weight(.medium))
        }
    }

    private func header(_ name: String) -> some View {
        HStack(alignment: .firstTextBaseline) {
            Text("\(name)に近いポート")
                .font(.subheadline.weight(.semibold))
                .lineLimit(1)
            Spacer(minLength: 4)
            Text("直線の距離").font(.caption2).foregroundStyle(.secondary).fixedSize()
        }
    }

    private var loading: some View {
        ProgressView().frame(maxWidth: .infinity, minHeight: Self.listHeight)
    }

    private func notice(_ message: String) -> some View {
        Text(message).font(.subheadline).foregroundStyle(.secondary)
    }

    /// 近い順の一覧。**入りきらなければ流せるようにする**（少なければ、余白を作らない）。
    private func rows(from place: Coordinate) -> some View {
        ViewThatFits(in: .vertical) {
            rowStack(from: place)
            ScrollViewReader { proxy in
                ScrollView { rowStack(from: place) }
                    // 字の大きさによっては行の境でちょうど切れる。まだ続くことを、棒で知らせる
                    .scrollIndicatorsFlash(onAppear: true)
                    .onChange(of: model.selected?.id) { _, id in
                        withAnimation { proxy.scrollTo(id) }
                    }
            }
        }
        .frame(maxHeight: Self.listHeight)
    }

    private func rowStack(from place: Coordinate) -> some View {
        VStack(spacing: 0) {
            ForEach(model.listed) { port in
                if port.id != model.listed.first?.id { Divider() }
                rowButton(port, from: place).id(port.id)
            }
        }
    }

    private func rowButton(_ port: StationCurrent, from place: Coordinate) -> some View {
        let row = DestinationRow(port: port, from: place, feed: model.feed, now: now)
        let isSelected = port.id == model.selected?.id
        return Button {
            pick(port)
        } label: {
            DestinationRowView(row: row, isSelected: isSelected)
        }
        .buttonStyle(.plain)
        .accessibilityLabel(row.accessibilityLabel)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

/// 一覧の 1 行。
private struct DestinationRowView: View {
    let row: DestinationRow
    let isSelected: Bool

    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        HStack(alignment: typeSize.isAccessibilitySize ? .top : .center, spacing: 10) {
            Image(systemName: isSelected ? "largecircle.fill.circle" : "circle")
                .foregroundStyle(isSelected ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
            VStack(alignment: .leading, spacing: 1) {
                Text(row.name)
                    .font(.subheadline.weight(isSelected ? .semibold : .regular))
                    .lineLimit(typeSize.isAccessibilitySize ? 2 : 1)
                HStack(spacing: 6) {
                    Text(row.count)
                    if let caution = row.caution { Text(caution) }
                }
                .font(.caption)
                .foregroundStyle(row.returnNow == .unavailable ? Color.orange : Color.secondary)
            }
            Spacer(minLength: 4)
            Text(row.distance)
                .font(.caption)
                .foregroundStyle(.secondary)
                .monospacedDigit()
        }
        .padding(.vertical, 7)
        .contentShape(Rectangle())
    }
}

/// ピンの色の説明と、台数を観測した時刻。
private struct DestinationLegend: View {
    let freshness: Freshness?

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                colors
                Spacer(minLength: 0)
                observed
            }
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 10) { colors }
                observed
            }
        }
        .font(.caption2)
        .foregroundStyle(.secondary)
    }

    /// 色の説明。**読み上げでは言わない**（ピンの色は読まれないので、説明だけが宙に浮く）。
    private var colors: some View {
        ForEach(ReturnNow.allCases) { state in
            HStack(spacing: 4) {
                Circle().fill(state.color).frame(width: 8, height: 8)
                Text(state.label).fixedSize()
            }
            .accessibilityHidden(true)
        }
    }

    @ViewBuilder
    private var observed: some View {
        if let freshness {
            Text(freshness.label)
                .foregroundStyle(freshness.isPresentable ? Color.secondary : Color.orange)
        }
    }
}
