import Testing

@testable import BikeChanceCore

/// 検索の欄（`SearchDraft.swift`、開発プランの D-58）。
///
/// **主題は「選んだ直後に、候補の一覧で地図を覆い直さないこと」。**
@Suite("検索の欄")
struct SearchDraftTests {
    /// 欄の文字を変える（入力の欄がすること）。
    static func type(_ text: String, in draft: inout SearchDraft) {
        draft.text = text
        draft.textChanged()
    }

    @Test("打つと候補を出し、消すと閉じる")
    func opensWhileTyping() {
        var draft = SearchDraft()
        draft.beginEditing()
        Self.type("東京", in: &draft)
        #expect(draft.showsSuggestions)
        Self.type("", in: &draft)
        #expect(!draft.showsSuggestions)
    }

    @Test("**空白だけでは出さない**（候補が返らず、探している印が回り続ける）")
    func ignoresBlankText() {
        var draft = SearchDraft()
        Self.type(" 　", in: &draft)
        #expect(!draft.showsSuggestions)
        Self.type(" 東京 ", in: &draft)
        #expect(draft.query == "東京")
    }

    @Test("**決めたら閉じる。遅れて届いた変換の確定では開き直さず、決めた名前に戻す**")
    func staysClosedAfterSettling() {
        var draft = SearchDraft()
        Self.type("とうきょうたわ", in: &draft)
        draft.settle(on: "東京タワー")
        #expect(draft.text == "東京タワー")
        #expect(!draft.showsSuggestions)
        // 変換中だった文字が、選んだ後に確定する
        Self.type("とうきょうたわ", in: &draft)
        #expect(draft.text == "東京タワー")
        #expect(!draft.showsSuggestions)
    }

    @Test("**欄を押し直して打てば、また候補を出す**。押しただけなら、名前はそのまま")
    func opensAgainWhenEdited() {
        var draft = SearchDraft()
        draft.settle(on: "東京タワー")
        draft.beginEditing()
        #expect(draft.text == "東京タワー")
        #expect(!draft.showsSuggestions)
        Self.type("東京タワ", in: &draft)
        #expect(draft.text == "東京タワ")
        #expect(draft.showsSuggestions)
    }

    @Test("消すと、文字も候補も決めた名前も無くなる")
    func clears() {
        var draft = SearchDraft()
        draft.settle(on: "東京タワー")
        draft.clear()
        #expect(draft == SearchDraft())
        Self.type("渋谷", in: &draft)
        #expect(draft.showsSuggestions, "消したあとは、押し直さなくても打てる")
    }
}
