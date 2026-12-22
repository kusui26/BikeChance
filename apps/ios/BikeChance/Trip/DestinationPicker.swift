import BikeChanceCore
import MapKit
import SwiftUI

/// 行き先を選ぶ（開発プランの D-58）。**いちばん上に検索の欄、その下に地図。**
///
/// **判断は `DestinationModel` に置いてある。** ここは並べるだけで、「出発と同じ事業者のポートだけを
/// 出す」「いちばん近いポートを選んでおく」「選んだものを取り直しで変えない」といった規則は
/// `BikeChanceCore` 側でテストしている。
///
/// **ポートの名前だけで探させない。** 利用者が知っているのは「行き先」であってポート名ではない
/// （「C1-92.エステムプラザ愛宕虎ノ門レジデンス」を覚えている人はいない）。場所を検索するか、
/// 地図で場所を見て選ぶ。
///
/// **決めるのは下のボタンだけ。** ピンや行の押し間違いでは決まらない。
///
/// **iOS 26 の `.searchable` は使わない。** 検索の欄が画面の下の端に付き、上に置いた説明の行が
/// 入力の欄に見えた（12/22 の利用者の指摘）。
///
/// **位置情報は送らない。** 地図の範囲も、検索した場所のまわりも、`V1Client` が格子に丸めてから
/// 送る（CLAUDE.md §5）。検索の文字は Apple の地図のサービスにだけ送られる。
struct DestinationPicker: View {
    let now: Date
    /// 選ばれたポートを返して閉じる。
    let choose: (StationCurrent) -> Void

    @Environment(\.dismiss) private var dismiss
    @State private var model: DestinationModel
    /// 地図の範囲のポート（地図の画面と同じ取り方・同じ URL）。
    @State private var stations: StationsModel
    @State private var completer = PlaceCompleter()
    @State private var camera: MapCameraPosition
    /// いま見えている範囲。一覧で選んだピンが見えていなければ、地図を戻す。
    @State private var visible: Bbox?
    @State private var draft = SearchDraft()
    @State private var lookup: Task<Void, Never>?
    /// 直前の探し方。**失敗したときに、同じ場所をもう一度探す。**
    @State private var lastSearch: PlaceSearch?
    @State private var showsCredits = false
    @State private var panelHeight: CGFloat = 0
    @FocusState private var isTyping: Bool

    /// 頃合いなら取り直すための刻み（`MapScreen` と同じ考え方）。
    private static let tickSeconds = 30
    /// ポートを 1 つ選んだときの、下の欄の高さ（pt。標準の字）。
    private static let chosenPanelHeight: CGFloat = 176

    /// 地図の下に空ける高さ。**ピンを押して下の欄が伸びても変えない**——変えると、範囲を収めようとして
    /// 地図がずれ、押したピンが検索の欄に隠れた。
    private var mapBottomInset: CGFloat { max(Self.chosenPanelHeight, panelHeight) }

    init(
        origin: StationCurrent, client: V1Client, now: Date,
        choose: @escaping (StationCurrent) -> Void
    ) {
        self.now = now
        self.choose = choose
        _model = State(initialValue: DestinationModel(origin: origin, client: client))
        _stations = State(initialValue: StationsModel(client: client))
        _camera = State(
            initialValue: Self.camera(
                on: origin.coordinate, spanDegrees: DestinationModel.minimumSpanDegrees))
    }

    var body: some View {
        NavigationStack {
            map
                .safeAreaPadding(.bottom, mapBottomInset)
                .overlay(alignment: .bottom) {
                    panel
                        .onGeometryChange(for: CGFloat.self, of: \.size.height) {
                            panelHeight = $0
                        }
                        // 読み上げは、検索の欄 → 下の欄 → 数十のピンの順
                        .accessibilitySortPriority(1)
                }
                // **キーボードが出ても、地図と下の欄を動かさない**（下の欄はキーボードに隠れる）
                .ignoresSafeArea(.keyboard)
                .overlay { if isTyping && !draft.showsSuggestions { typingShade } }
                .overlay {
                    if draft.showsSuggestions {
                        PlaceSuggestions(completer: completer) { find(PlaceSearch($0)) }
                    }
                }
                .safeAreaInset(edge: .top, spacing: 0) { searchField }
                .navigationTitle("どこへ行きますか")
                .navigationBarTitleDisplayMode(.inline)
                .toolbar {
                    ToolbarItem(placement: .cancellationAction) {
                        Button("閉じる") { dismiss() }
                    }
                }
        }
        .sheet(isPresented: $showsCredits) { CreditsScreen() }
        .onChange(of: isTyping) { if isTyping { draft.beginEditing() } }
        .onChange(of: draft.text) { textChanged() }
        .onChange(of: stations.state) { _, state in model.apply(state) }
        .task {
            while !Task.isCancelled {
                stations.refreshIfDue()
                try? await Task.sleep(for: .seconds(Self.tickSeconds))
            }
        }
        .onDisappear { lookup?.cancel() }
    }

    // **上下の欄の字は AX1 で止める**（`MapScreen.overlayTypeSizeLimit`。地図を残す）
    private var searchField: some View {
        PlaceSearchField(
            text: $draft.text, isTyping: $isTyping, submit: submit, clear: clearSearch
        )
        .dynamicTypeSize(...MapScreen.overlayTypeSizeLimit)
        .accessibilitySortPriority(2)
    }

    private var panel: some View {
        DestinationPanel(
            model: model, now: now, pick: pick,
            decide: { port in
                choose(port)
                dismiss()
            },
            retry: { if let lastSearch { find(lastSearch) } },
            showCredits: { showsCredits = true }
        )
        .dynamicTypeSize(...MapScreen.overlayTypeSizeLimit)
    }

    /// 打ち始める前に、地図を 1 段暗くする。**押すと入力をやめる**（そのままピンを押し間違えない）。
    private var typingShade: some View {
        Color.black.opacity(0.12)
            .ignoresSafeArea()
            .onTapGesture { isTyping = false }
            .accessibilityElement()
            .accessibilityLabel("検索をやめる")
            .accessibilityAddTraits(.isButton)
    }

    // MARK: - 地図

    private var map: some View {
        Map(position: $camera, selection: selection) {
            originMark
            if let place = model.place {
                Marker(
                    place.name, systemImage: "star.fill",
                    coordinate: CLLocationCoordinate2D(place.coordinate)
                )
                .tint(.indigo)
            }
            ForEach(model.pins) { port in
                Marker(
                    port.name ?? "（名称未取得）", systemImage: RideIntent.returnBike.symbolName,
                    coordinate: CLLocationCoordinate2D(port.coordinate)
                )
                .tint(port.returnNow(feed: model.feed, now: now).color)
                .tag(port.id)
            }
        }
        .mapControls { MapCompass() }
        // 動かしている最中ではなく、止まったときだけ問い合わせる（開発プラン §9.1）
        .onMapCameraChange(frequency: .onEnd) { context in
            let area = Bbox(region: context.region)
            visible = area
            stations.viewportChanged(to: area)
        }
    }

    /// 出発ポート。**選べないので、ピンとは別の形にする。**
    private var originMark: some MapContent {
        Annotation(
            model.origin.name ?? "出発",
            coordinate: CLLocationCoordinate2D(model.origin.coordinate), anchor: .bottom
        ) {
            OriginMark().accessibilityLabel("出発のポート")
        }
        .annotationTitles(.hidden)
    }

    private var selection: Binding<String?> {
        Binding(
            get: { model.selected?.id },
            set: { id in
                model.select(id: id)
                if id != nil { revealSelected() }
            })
    }

    /// 一覧の行が押された。**ピンが見えていなければ、検索した場所のまわりに地図を戻す。**
    private func pick(_ port: StationCurrent) {
        model.select(id: port.id)
        let isVisible = visible?.contains(latitude: port.latitude, longitude: port.longitude)
        if isVisible == false { focusOnPlace() } else { revealSelected() }
    }

    /// 選んだピンが欄の陰に入るなら、地図を少しだけ寄せる（縮尺は変えない）。
    private func revealSelected() {
        guard let visible, let port = model.selected,
            let center = visible.centerToReveal(port.coordinate)
        else { return }
        withAnimation {
            camera = .region(
                MKCoordinateRegion(
                    center: CLLocationCoordinate2D(center),
                    span: MKCoordinateSpan(
                        latitudeDelta: visible.latSpan, longitudeDelta: visible.lonSpan)))
        }
    }

    private func focusOnPlace() {
        guard let place = model.place else { return }
        withAnimation {
            camera = Self.camera(on: place.coordinate, spanDegrees: model.focusSpanDegrees)
        }
    }

    private static func camera(on center: Coordinate, spanDegrees: Double) -> MapCameraPosition {
        .region(
            MKCoordinateRegion(
                center: CLLocationCoordinate2D(center),
                span: MKCoordinateSpan(latitudeDelta: spanDegrees, longitudeDelta: spanDegrees)))
    }

    // MARK: - 検索

    /// 欄の文字が変わった。**全部消したら、検索もやめる**（空の欄の下に、前の場所の一覧を残さない）。
    private func textChanged() {
        draft.textChanged()
        completer.update(query: draft.query, around: model.origin.coordinate)
        if draft.query.isEmpty { model.clearSearch() }
    }

    /// 検索のキー。**候補があれば先頭を、無ければ打った文字で探す。**
    private func submit() {
        guard draft.showsSuggestions else { return }
        if let first = completer.suggestions.first {
            find(PlaceSearch(first))
        } else {
            find(PlaceSearch(text: draft.query, around: model.origin.coordinate))
        }
    }

    /// 場所を調べ、地図をそこへ動かし、近いポートを並べる。**名前は先に欄へ入れる**ので、
    /// 押した瞬間に候補の一覧が閉じる。
    private func find(_ search: PlaceSearch) {
        lookup?.cancel()
        lastSearch = search
        isTyping = false
        draft.settle(on: search.name)
        model.locate(name: search.name)
        lookup = Task {
            let coordinate = await search.coordinate()
            guard !Task.isCancelled else { return }
            guard let coordinate else {
                model.placeWasNotFound(name: search.name)
                return
            }
            withAnimation {
                camera = Self.camera(
                    on: coordinate, spanDegrees: DestinationModel.minimumSpanDegrees)
            }
            await model.search(around: .init(name: search.name, coordinate: coordinate))
            // 近いポートが遠ければ、全部入るまで引く
            if model.focusSpanDegrees > DestinationModel.minimumSpanDegrees { focusOnPlace() }
        }
    }

    private func clearSearch() {
        lookup?.cancel()
        draft.clear()
        model.clearSearch()
        isTyping = true
    }
}

/// 出発ポートの印（黒い札）。**明るい地図でも暗い地図でも沈まない**よう、字と地を入れ替える。
private struct OriginMark: View {
    var body: some View {
        VStack(spacing: 0) {
            Label("出発", systemImage: RideIntent.borrow.symbolName)
                .font(.caption.weight(.bold))
                .foregroundStyle(Color(.systemBackground))
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(Color.primary.opacity(0.85), in: Capsule())
            Image(systemName: "triangle.fill")
                .font(.system(size: 7))
                .rotationEffect(.degrees(180))
                .foregroundStyle(Color.primary.opacity(0.85))
                .offset(y: -1)
        }
        // まわりのピンは字の大きさで育たない。札だけが育つと、近くのピンを覆う
        .dynamicTypeSize(...DynamicTypeSize.xxxLarge)
    }
}

extension ReturnNow {
    /// ピンと説明の色。**確率の帯の色とは別の話**（この画面には確率を出さない）。
    var color: Color {
        switch self {
        case .available: .green
        case .unavailable: .red
        case .unknown: .gray
        }
    }
}

extension CLLocationCoordinate2D {
    init(_ point: Coordinate) {
        self.init(latitude: point.latitude, longitude: point.longitude)
    }
}
