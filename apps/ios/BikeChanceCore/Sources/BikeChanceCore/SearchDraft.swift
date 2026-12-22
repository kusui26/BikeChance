import Foundation

/// 検索の欄の、打ちかけの文字と、候補の一覧を出すかどうか（行き先を選ぶ画面。開発プランの D-58）。
///
/// **行き先を決めたら、欄を押し直すまでは、文字が変わっても候補を開かない。** 日本語の変換中に
/// 候補を選ぶと、そのあとで「変換の確定」が届いて欄の文字が変わる。文字が変わったことだけを見て
/// 開くと、選んだ直後に候補の一覧がまた地図を覆う（12/22 のシミュレータ。欄から手が離れたかどうかを
/// 見るだけでは足りなかった——確定のほうが先に届くことがある）。
public struct SearchDraft: Equatable, Sendable {
    /// 欄の文字（入力の欄が直に書き換える）。
    public var text = ""
    /// 候補の一覧を出しているか。
    public private(set) var showsSuggestions = false
    /// 決めた行き先の名前。欄を押し直すまで持つ。
    private var settled: String?

    public init() {}

    /// 探すのに使う文字。**空白だけなら空**（候補が返らず、探している印が回り続ける）。
    public var query: String { text.trimmingCharacters(in: .whitespacesAndNewlines) }

    /// 欄が押された。ここからは、打った文字で候補を開く。
    public mutating func beginEditing() {
        settled = nil
    }

    /// 欄の文字が変わった。**行き先を決めた後なら、決めた名前に戻す。**
    public mutating func textChanged() {
        if let settled {
            text = settled
        } else {
            showsSuggestions = !query.isEmpty
        }
    }

    /// 行き先が決まった。**名前を欄に出し、候補を閉じる。**
    public mutating func settle(on name: String) {
        settled = name
        text = name
        showsSuggestions = false
    }

    /// 消して、打ち直す。
    public mutating func clear() {
        self = SearchDraft()
    }
}
