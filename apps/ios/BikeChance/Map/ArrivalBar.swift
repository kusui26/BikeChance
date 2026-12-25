import BikeChanceCore
import SwiftUI

/// 到着時刻と「借りる／返す」の切替（開発プラン §9.2 のチップ、W4 の PR B）。
///
/// **時刻で書く。** 「約 30 分後」ではなく「14:35 到着」と出す。応答は CDN に最大 3 分
/// 留まりうるので、相対で書くと読んだときには別の時刻の話になっている（W4 §12 の 114）。
///
/// **借りる／返すは、到着を選んだときだけ出す。** 「いま」の地図は現在値の色で塗っており、
/// そこでは意図によって色が変わらない。効かない操作を置かない。
struct ArrivalBar: View {
    let arrival: ArrivalChoice
    @Binding var intent: RideIntent
    let now: Date
    let select: (ArrivalChoice) -> Void

    /// 「借りる／返す」の幅（pt）。この部品の字は設定で育たないので、下限は一定でよい。
    /// **狭めすぎると「借…」と切れる**（12/23 のシミュレータで、78 pt は切れ、92 pt は切れない）。
    private static let intentMinWidth: CGFloat = 92
    private static let intentMaxWidth: CGFloat = 160

    var body: some View {
        HStack(spacing: 8) {
            // **時刻の字を先に入れる**（余った幅を「借りる／返す」が使う）
            arrivalMenu.layoutPriority(1)
            if arrival.wantsForecast {
                intentPicker
            }
        }
        // 右隣のボタンとのあいだは、外側の段が空ける（ここでも空けると、段に入りきらない）
        .padding(.leading, 12)
        .animation(.default, value: arrival)
    }

    private var arrivalMenu: some View {
        Menu {
            // **選んでいるものに印を付ける。** 閉じているときはラベルしか見えない
            Picker("到着", selection: selection) {
                ForEach(ArrivalChoice.choices) { choice in
                    Text(choice.pickerLabel).tag(choice)
                }
            }
        } label: {
            Label(unbrokenLabel, systemImage: "clock")
                .font(.footnote.weight(.medium))
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(.regularMaterial, in: Capsule())
        }
        .accessibilityLabel("到着時刻。いまは \(arrival.label(now: now))")
    }

    /// 出す字。**「到着」の途中で折らせない**（U+2060）——大きな字で入りきらないとき、
    /// 「15:45 到／着」と割れた。読み上げには、印の無い字を渡す。
    private var unbrokenLabel: String {
        arrival.label(now: now).replacing("到着", with: "到\u{2060}着")
    }

    /// `Picker` に渡す口。**選び直しは `StationsModel` を通す**（取り直しが要るため）。
    private var selection: Binding<ArrivalChoice> {
        Binding(get: { arrival }, set: { select($0) })
    }

    private var intentPicker: some View {
        Picker("したいこと", selection: $intent) {
            ForEach(RideIntent.allCases) { intent in
                Text(intent.label).tag(intent)
            }
        }
        .pickerStyle(.segmented)
        .frame(minWidth: Self.intentMinWidth, maxWidth: Self.intentMaxWidth)
        .background(.regularMaterial, in: Capsule())
    }
}
