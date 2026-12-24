import BikeChanceCore
import SwiftUI

/// 公式アプリへ進む行（D-60）。**行程チェックのすぐ下に置く**——予報を見て決めた人が、次にすること。
///
/// 文と、出すかどうかは `OfficialAppRow` が決める。右の印は、このアプリの外が開くことを示す
/// （行程チェックの「>」と見分ける）。
struct OfficialAppLink: View {
    let row: OfficialAppRow

    @Environment(\.openURL) private var openURL

    var body: some View {
        Button {
            openURL(row.url)
        } label: {
            HStack {
                label
                Spacer()
                Image(systemName: "arrow.up.right")
                    .font(.footnote.weight(.semibold))
                    .foregroundStyle(.tertiary)
                    .accessibilityHidden(true)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityRemoveTraits(.isButton)
        .accessibilityAddTraits(.isLink)
    }

    private var label: some View {
        Label {
            VStack(alignment: .leading, spacing: 2) {
                Text(OfficialAppRow.title)
                Text(row.caption)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
        } icon: {
            Image(systemName: "arrow.up.forward.app.fill")
                .foregroundStyle(.tint)
        }
    }
}
