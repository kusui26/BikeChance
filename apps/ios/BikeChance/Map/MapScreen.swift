import BikeChanceCore
import MapKit
import SwiftUI

/// ホーム。現在地周辺のポートを地図に出す。
///
/// 値には必ず観測時刻を添え、フィードが滞っていれば「現在値」として出さない
/// （CLAUDE.md §2 の 7・8）。
///
/// **現在値の色と予測の色を混ぜない**（W4 の PR B）。到着時刻を選んでいなければ現在値の
/// 色（借りられる／返せる）で塗り、選べば**その時刻の確率の帯**で塗る。1 枚の地図に
/// 2 つの意味の色が同時に出ることはない。
///
/// 位置情報の許可が無くても使える。初回は東京駅を中心に置き、あとは地図の操作で完結する
/// （App Store 審査ガイドライン 5.1.2、開発プラン §9.2）。**許可は現在地のボタンを押したときに
/// だけ求める**（W7-06。システムの `MapUserLocationButton` は自分では許可を求めず、
/// 未決定のまま回り続けた。W6 プランの所見 224）。
struct MapScreen: View {
    @State var model: StationsModel
    /// **アプリに 1 つだけ**（`BikeChanceApp` が持つ）。詳細画面の ☆ と一覧が同じものを見る。
    var favorites: FavoritesModel
    /// 背面に回っているあいだは取りに行かない。
    @Environment(\.scenePhase) private var scenePhase
    @Environment(\.openURL) private var openURL
    @State private var location = LocationAuthorizer()
    @State private var showsLocationSettings = false
    @State private var showsLocationRestricted = false
    @State private var camera: MapCameraPosition = .region(MapScreen.initialRegion)
    @State private var visible: [StationCurrent] = []
    /// 地図に出す印（**近すぎるポートは 1 つにまとめる**。W8-11）。`visible` はその中のポート全部
    @State private var markers: [MarkerGroup] = []
    /// 地図で押された印。**すぐ空に戻す**（まとめた印なら一覧、1 つなら詳細へ渡す）
    @State private var tapped: MarkerGroup?
    /// 一覧を出しているまとめた印と、そこで選ばれたポート（一覧が閉じきってから詳細へ進む）
    @State private var choosing: MarkerGroup?
    @State private var chosen: StationCurrent?
    @State private var feeds: [String: FeedStatus] = [:]
    @State private var attributions: [String: Attribution] = [:]
    /// クレジットの前置き（W6-31）。**応答の文言を使う**（焼き付けない）。
    @State private var attributionPreface: String?
    @State private var selected: StationCurrent?
    @State private var showsCredits = false
    @State private var showsFavorites = false
    @State private var now = Date()
    /// **いま出している応答が指している到着時刻。** 端末の時計から計算し直さない
    /// （応答は CDN に留まりうる。W4 プラン §12 の 114）。
    @State private var forecastArrival: Date?

    /// 東京駅まわり。**約 0.02 度四方**で、件数の上限にも表示上限にも余裕がある。
    static let initialRegion = MKCoordinateRegion(
        center: CLLocationCoordinate2D(latitude: 35.681236, longitude: 139.767125),
        span: MKCoordinateSpan(latitudeDelta: 0.02, longitudeDelta: 0.02)
    )

    /// 地図に重ねる案内とボタンの字の上限（iOS-6、W10 プランの所見 240）。
    ///
    /// 上下の案内は `.safeAreaInset` で地図の安全域を狭め、地図は**最初の範囲をその安全域に
    /// 収めようとして引く**。AX5 では案内が画面のほとんどを覆い、残った細い帯に 0.02 度を
    /// 収めるために範囲が広がりすぎて、「地図を拡大すると…」になりポートが 1 つも出なかった。
    /// AX1 までは崩れない（XS・標準・XXXL・AX1 で撮って確かめた）ので、そこで止める。
    /// 止めたぶん育たないアイコンのボタンは、長押しの拡大表示で読めるようにする。
    static let overlayTypeSizeLimit = DynamicTypeSize.accessibility1

    /// 「N 分前の観測」を進め、頃合いなら取り直すための刻み。**Combine を持ち込まない**
    /// ために `Task.sleep` で回す（`.task` は画面が消えれば自動で止まる）。
    ///
    /// 取り直す間隔は `StationsModel.refreshInterval`（60 秒）で、刻みはその半分にする。
    /// 刻みと間隔を同じにすると、判定の境目で 1 周ぶん（最大 60 秒）遅れることがある。
    private static let tickSeconds = 30

    var body: some View {
        NavigationStack {
            map
                // 地図は全面に出す。詳細画面のほうは自分でバーを持つ
                .toolbar(.hidden, for: .navigationBar)
                .navigationDestination(item: $selected) { station in
                    // 選んだあとに再取得が走ることがあるので、**表示は最新の行から引き直す**
                    let latest = visible.first { $0.id == station.id } ?? station
                    StationDetailScreen(
                        station: latest,
                        feed: feeds[latest.systemID],
                        attribution: attributions[latest.systemID],
                        attributionPreface: attributionPreface,
                        intent: $model.intent,
                        arrival: forecastArrival,
                        now: now,
                        favorites: favorites
                    )
                }
        }
        // **2 つの `.task` は地図ではなく、ナビゲーションの外側に付ける**（W7 プランの所見 233）。
        // 地図に付けると、ポートの詳細を開いて地図が覆われるたびに取り消され、戻るたびに始め直す。
        // そのせいで、詳細を開いているあいだは時計も取り直しも止まり（詳細は地図の時計と
        // 最新の行を借りている。鮮度を超えた台数を現在値として出し続けた）、戻るたびに
        // 最初の範囲（東京駅）で取り直していた
        //
        // 最初の 1 回。カメラの位置は以降 `onMapCameraChange` が持つ
        .task { model.viewportChanged(to: Bbox(region: MapScreen.initialRegion)) }
        // **`id:` を付けて、場面が変わるたびに作り直す。**
        // `.task` に閉じ込めた `@Environment` は**開始時の値のまま固まる**ので、
        // ループの中で `scenePhase` を見ても永遠に起動時の値になる（§12 の 108）。
        .task(id: scenePhase) {
            guard scenePhase == .active else { return }
            while !Task.isCancelled {
                now = Date()
                // **時刻を進めるだけでは値は新しくならない**（§12 の 107）。
                // 地図を動かさない利用者には、データが古くなっていく様子だけが見えて、
                // やがて全部が灰色になったまま戻らなかった。
                // 前面に戻った直後にも 1 度試すよう、眠る前に呼ぶ
                model.refreshIfDue()
                try? await Task.sleep(for: .seconds(Self.tickSeconds))
            }
        }
    }

    private var map: some View {
        Map(position: $camera, selection: $tapped) {
            // **許されているときだけ出す**（出せないときに印だけを出さない）
            if location.authorization.showsUserLocation {
                UserAnnotation()
            }
            ForEach(markers) { group in
                marker(for: group).tag(group)
            }
        }
        // 現在地のボタンは自前（`locationButton`）。システムのものは許可を求めない（所見 224）
        .mapControls {
            MapCompass()
        }
        // 動かしている最中ではなく、止まったときだけ問い合わせる（開発プラン §9.1）
        .onMapCameraChange(frequency: .onEnd) { context in
            model.viewportChanged(to: Bbox(region: context.region))
        }
        // **上下の案内の字は AX1 で止める**（`overlayTypeSizeLimit`。地図の安全域を残す）
        .safeAreaInset(edge: .top) {
            VStack(spacing: 8) {
                StatusBanner(state: model.state, now: now)
                HStack(spacing: 8) {
                    ArrivalBar(
                        arrival: model.arrival, intent: $model.intent, now: now,
                        select: { model.select(arrival: $0) })
                    Spacer(minLength: 0)
                    locationButton
                    favoritesButton
                }
                // 「借りる／返す」が出るのに合わせて、右のボタンも一緒に動かす
                .animation(.default, value: model.arrival)
            }
            .dynamicTypeSize(...Self.overlayTypeSizeLimit)
        }
        .safeAreaInset(edge: .bottom) {
            CreditFooter(showsCredits: $showsCredits)
                .dynamicTypeSize(...Self.overlayTypeSizeLimit)
        }
        .sheet(isPresented: $showsCredits) { CreditsScreen() }
        .sheet(isPresented: $showsFavorites) { FavoritesScreen(model: favorites) }
        .onChange(of: tapped) { _, group in open(group) }
        .sheet(item: $choosing, onDismiss: showChosen) { group in
            MarkerChooser(
                choices: MarkerChoice.list(
                    group, feeds: feeds, intent: model.intent, arrival: forecastArrival, now: now),
                tint: tint(for:),
                choose: { station in
                    chosen = station
                    choosing = nil
                }
            )
        }
        .onChange(of: model.state) { _, state in apply(state) }
        // **現在地が届いてから動かす**（押して許したあとも、もう 1 度押させない）
        .onChange(of: location.target) { _, target in
            if let target { center(on: target) }
        }
        .alert("位置情報がオフになっています", isPresented: $showsLocationSettings) {
            Button("設定を開く") { openSettings() }
            Button("閉じる", role: .cancel) {}
        } message: {
            // 選ぶ項目の名前は iOS 26 の設定の表記（「このアプリの使用中のみ許可」）に合わせる
            Text(
                "現在地へ動かすには、「設定を開く」から「位置情報」を「このアプリの使用中のみ許可」にしてください。位置情報が無くても、地図を動かしたり目的地を探したりして使えます。"
            )
        }
        .alert("この端末では位置情報を使えません", isPresented: $showsLocationRestricted) {
            Button("閉じる", role: .cancel) {}
        } message: {
            Text("位置情報の利用が制限されています。地図を動かしたり目的地を探したりして使えます。")
        }
    }

    /// 現在地のボタン（W7-06）。**押したときにだけ許可を求める**。何をするかは
    /// `LocationButtonAction.onTap` が許可の状態から 1 つに決める——どの状態で押しても、
    /// 何かが起きる（回り続けない。所見 224）。現在地を待つあいだは矢印が脈打ち、
    /// 届くか取れなければ止まる。
    private var locationButton: some View {
        Button(action: locationTapped) {
            Image(
                systemName: location.authorization.showsUserLocation ? "location.fill" : "location"
            )
            .symbolEffect(.pulse, isActive: location.isLocating)
            .font(.footnote.weight(.medium))
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(.regularMaterial, in: Capsule())
        }
        .accessibilityLabel("現在地へ移動")
        // 字の上限で育たないアイコンなので、長押しで大きく見せる（`overlayTypeSizeLimit`）
        .accessibilityShowsLargeContentViewer {
            Label("現在地へ移動", systemImage: "location")
        }
    }

    /// 許可を求めること・現在地を取りに行くことは `LocationAuthorizer` が行う。ここは案内だけ。
    private func locationTapped() {
        switch location.tap() {
        case .requestPermission, .centerOnUser: break
        case .explainSettings: showsLocationSettings = true
        case .explainRestricted: showsLocationRestricted = true
        }
    }

    /// 届いた現在地へ地図を動かす（いつもの縮尺で）。止まったら `onMapCameraChange` が
    /// その範囲のポートを取りに行く。
    ///
    /// **`.userLocation(fallback:)` は使わない。** 地図が現在地をまだ知らないうちに置くと
    /// 代わりの位置に留まり、あとで分かっても動かない（10/17 のシミュレータ）。
    private func center(on target: CenterTarget) {
        let coordinate = CLLocationCoordinate2D(
            latitude: target.latitude, longitude: target.longitude)
        withAnimation {
            camera = .region(MKCoordinateRegion(center: coordinate, span: Self.initialRegion.span))
        }
    }

    private func openSettings() {
        guard let url = URL(string: UIApplication.openSettingsURLString) else { return }
        openURL(url)
    }

    /// お気に入りへの導線（開発プラン §9.2）。**件数を出す**——0 件でも開けるようにして、
    /// 「まだ登録していない」ことが分かる画面へ連れていく（完了条件 4）。
    private var favoritesButton: some View {
        Button {
            showsFavorites = true
        } label: {
            favoritesLabel
                .font(.footnote.weight(.medium))
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(.regularMaterial, in: Capsule())
        }
        .padding(.trailing, 12)
        .accessibilityLabel("お気に入り \(favorites.favorites.count) 件")
        .accessibilityShowsLargeContentViewer {
            Label("お気に入り \(favorites.favorites.count) 件", systemImage: "star.fill")
        }
    }

    /// 星と、その横の文字（`Favorites.buttonText`）。**文字が無いときは星だけ。**
    @ViewBuilder
    private var favoritesLabel: some View {
        if let text = Favorites.buttonText(
            count: favorites.favorites.count, arrival: model.arrival)
        {
            Label(text, systemImage: "star.fill").labelStyle(.titleAndIcon)
        } else {
            Image(systemName: "star.fill")
        }
    }

    /// 1 つの印。**まとめた印は灰色に数**（どれか 1 つの色にしない。W8-11）、1 つなら今までどおり。
    @MapContentBuilder
    private func marker(for group: MarkerGroup) -> some MapContent {
        let anchor = group.anchor
        let coordinate = CLLocationCoordinate2D(
            latitude: anchor.latitude, longitude: anchor.longitude)
        let title = anchor.name ?? anchor.stationID
        if group.isGroup {
            Marker(title, monogram: Text("\(group.members.count)"), coordinate: coordinate)
                .tint(.gray)
        } else {
            Marker(title, systemImage: "bicycle", coordinate: coordinate)
                .tint(tint(for: anchor))
        }
    }

    /// 押された印を開く。**1 つなら詳細、まとめた印なら系統の一覧**。押した跡は残さない
    /// （戻ったときに同じ印をもう 1 度押せるように）。
    private func open(_ group: MarkerGroup?) {
        guard let group else { return }
        tapped = nil
        if group.isGroup {
            choosing = group
        } else {
            selected = group.anchor
        }
    }

    /// 一覧が閉じきってから詳細へ進む（閉じる途中で積むと、遷移が落ちることがある）。
    private func showChosen() {
        guard let station = chosen else { return }
        chosen = nil
        selected = station
    }

    /// 応答から画面の状態を作る。**近すぎるポートを 1 つの印にまとめ、表示上限を超えたら
    /// 中心に近い印から残す**（上限は印の数で数える。W8-11）。
    private func apply(_ state: StationsModel.State) {
        guard case .loaded(let response) = state else {
            if case .needsZoom = state {
                visible = []
                markers = []
            }
            return
        }
        feeds = response.feedIndex()
        attributions = response.attributionIndex()
        attributionPreface = response.attributionPreface
        // **応答が指している到着時刻を持つ。** 選択中の到着ではない（取り直しの最中は
        // まだ前の応答が出ており、ピンの色はそちらの時刻の話をしている）
        forecastArrival = response.forecastArrival
        let center = response.bbox.bbox
        markers = MarkerSelection.nearestGroups(
            MarkerGrouping.group(response.stations),
            toLatitude: (center.north + center.south) / 2,
            longitude: (center.east + center.west) / 2
        )
        visible = markers.flatMap(\.members)
    }

    /// マーカーの色。**到着を選んでいれば確率の帯、選んでいなければ現在値。**
    ///
    /// 分からないもの（未観測・鮮度切れ・予測が出せない）はどちらの場合も灰色にして、
    /// 「現在値」としても「予測」としても読ませない。
    private func tint(for station: StationCurrent) -> Color {
        guard let arrival = forecastArrival else { return currentTint(for: station) }
        let state = ForecastState.make(
            station: station, feed: feeds[station.systemID], intent: model.intent,
            arrival: arrival)
        return state.band?.color ?? .gray
    }

    /// 現在値の色。借りられる／返せるだけを区別する。
    private func currentTint(for station: StationCurrent) -> Color {
        guard station.freshness(feed: feeds[station.systemID], now: now).isPresentable else {
            return .gray
        }
        switch (station.canRentNow, station.canReturnNow) {
        case (true?, true?): return .green
        case (true?, _): return .blue
        case (_, true?): return .orange
        default: return .red
        }
    }
}

extension ProbabilityBand {
    /// 地図のピンの色（開発プラン §9.3 の表）。**判断は `BikeChanceCore` にあり、ここは色だけ。**
    var color: Color {
        switch self {
        case .high: .green
        case .medium: .yellow
        case .low: .red
        }
    }

    /// 文字に使う色。**中を橙にする**のは、黄色の文字が白地の上で読めないため。
    /// ピンは色面なので黄でよく、文字は線なので同じ色では細くて消える。
    var textColor: Color {
        switch self {
        case .high: .green
        case .medium: .orange
        case .low: .red
        }
    }
}

extension Bbox {
    /// MapKit の表示領域から矩形を作る。
    init(region: MKCoordinateRegion) {
        self.init(
            west: region.center.longitude - region.span.longitudeDelta / 2,
            south: region.center.latitude - region.span.latitudeDelta / 2,
            east: region.center.longitude + region.span.longitudeDelta / 2,
            north: region.center.latitude + region.span.latitudeDelta / 2
        )
    }
}
