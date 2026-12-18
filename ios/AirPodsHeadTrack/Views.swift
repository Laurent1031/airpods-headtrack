import SwiftUI
import PhotosUI
import UserNotifications

struct RootView: View {
    @EnvironmentObject var tracker: HeadTrackManager
    @EnvironmentObject var bridge: UDPBridge

    var body: some View {
        TabView {
            OverviewView()
                .tabItem { Label("總覽", systemImage: "airpodspro") }
            PostureView()
                .tabItem { Label("肩頸", systemImage: "figure.stand") }
            SpatialPhotoView()
                .tabItem { Label("空間照片", systemImage: "photo.on.rectangle.angled") }
            BridgeView()
                .tabItem { Label("橋接", systemImage: "antenna.radiowaves.left.and.right") }
        }
        .onAppear {
            tracker.start()
            bridge.tracker = tracker
        }
    }
}

private func fmt(_ v: Double) -> String { String(format: "%+.1f°", v) }

struct StatusBanner: View {
    @EnvironmentObject var tracker: HeadTrackManager
    var body: some View {
        HStack(spacing: 8) {
            Circle()
                .fill(tracker.isConnected ? Color.green : Color.orange)
                .frame(width: 10, height: 10)
            Text(tracker.isConnected ? "AirPods 已連接，姿態讀取中"
                 : tracker.isAvailable ? "等待 AirPods 連接（戴上並連接本機後自動開始）"
                 : "此裝置不支援耳機姿態讀取")
                .font(.subheadline)
            Spacer()
        }
    }
}

struct OverviewView: View {
    @EnvironmentObject var tracker: HeadTrackManager

    var body: some View {
        NavigationStack {
            Form {
                Section { StatusBanner() }
                Section("即時姿態（校準後相對角）") {
                    LabeledContent("俯仰 pitch", value: fmt(tracker.relPitch))
                    LabeledContent("水平 yaw", value: fmt(tracker.relYaw))
                    LabeledContent("側傾 roll", value: fmt(tracker.relRoll))
                }
                Section("原始姿態") {
                    LabeledContent("pitch", value: fmt(tracker.pitch))
                    LabeledContent("yaw", value: fmt(tracker.yaw))
                    LabeledContent("roll", value: fmt(tracker.roll))
                    LabeledContent("四元數 w/x/y/z",
                                   value: [tracker.quatW, tracker.quatX, tracker.quatY, tracker.quatZ]
                                       .map { String(format: "%.3f", $0) }.joined(separator: " / "))
                }
                Section("校準") {
                    Button("以目前姿勢定為正前方") { tracker.calibrate() }
                        .disabled(!tracker.isConnected)
                    if tracker.isCalibrated {
                        Button("清除校準", role: .destructive) { tracker.resetCalibration() }
                    }
                    Text("水平角會隨時間緩慢漂移，覺得不準時重新校準即可。")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Section("限制") {
                    Text("姿態讀取約 25 Hz。切到後台或鎖屏後系統會暫停讀取，回到前台自動恢復；肩頸監測與橋接傳送都需要本應用保持前台。")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("AirPods 頭部追蹤")
        }
    }
}

struct PostureView: View {
    @EnvironmentObject var tracker: HeadTrackManager
    @AppStorage("sedentaryMinutes") private var sedentaryMinutes = 45
    @State private var sessionStart = Date()
    @State private var goodSeconds = 0
    @State private var totalSeconds = 0
    @State private var sedentaryAlert = false
    private let tick = Timer.publish(every: 1, on: .main, in: .common).autoconnect()

    private var load: Double { neckLoadEstimate(forwardTiltDeg: tracker.forwardTilt) }
    private var goodRate: Double { totalSeconds > 0 ? Double(goodSeconds) / Double(totalSeconds) * 100 : 100 }
    private var seatedSeconds: Int { Int(Date().timeIntervalSince(sessionStart)) }
    private var postureOK: Bool { tracker.forwardTilt <= 15 && tracker.sideTilt <= 10 }
    private var verdict: String {
        if !tracker.isConnected { return "等待 AirPods 連接" }
        if tracker.forwardTilt > 30 { return "前傾過多，抬頭休息一下" }
        if tracker.forwardTilt > 15 { return "輕微前傾" }
        if tracker.sideTilt > 10 { return "側傾偏多" }
        return "姿勢端正"
    }

    var body: some View {
        NavigationStack {
            Form {
                Section { StatusBanner() }
                Section("目前姿勢") {
                    LabeledContent("判定", value: verdict)
                    LabeledContent("頭部前傾", value: String(format: "%.1f°", tracker.forwardTilt))
                    LabeledContent("側傾", value: fmt(tracker.relRoll))
                    LabeledContent("頸椎負荷（估算）", value: String(format: "%.1f kg", load))
                    Text("負荷由前傾角度經經驗曲線換算，僅供參考，不是醫學測量。")
                        .font(.footnote).foregroundStyle(.secondary)
                }
                Section("本次監測") {
                    LabeledContent("端正率", value: String(format: "%.0f%%", goodRate))
                    LabeledContent("已久坐", value: "\(seatedSeconds / 60) 分 \(seatedSeconds % 60) 秒")
                    Stepper("久坐提醒：\(sedentaryMinutes) 分鐘", value: $sedentaryMinutes, in: 15...90, step: 5)
                    Button("重新計時（已起身活動）") {
                        sessionStart = Date(); goodSeconds = 0; totalSeconds = 0
                    }
                }
                Section("校準") {
                    Button("坐直看前方後點此校準") { tracker.calibrate() }
                        .disabled(!tracker.isConnected)
                }
            }
            .navigationTitle("肩頸姿勢")
            .alert("久坐提醒", isPresented: $sedentaryAlert) {
                Button("知道了") { sessionStart = Date() }
            } message: {
                Text("已連續坐了 \(sedentaryMinutes) 分鐘，起身活動一下。")
            }
            .onReceive(tick) { _ in
                guard tracker.isConnected else { return }
                totalSeconds += 1
                if postureOK { goodSeconds += 1 }
                if seatedSeconds >= sedentaryMinutes * 60 && !sedentaryAlert {
                    sedentaryAlert = true
                    notifySedentary()
                }
            }
        }
    }

    private func notifySedentary() {
        let center = UNUserNotificationCenter.current()
        center.requestAuthorization(options: [.alert, .sound]) { granted, _ in
            guard granted else { return }
            let content = UNMutableNotificationContent()
            content.title = "久坐提醒"
            content.body = "已連續坐了 \(sedentaryMinutes) 分鐘，起身活動一下。"
            content.sound = .default
            center.add(UNNotificationRequest(identifier: UUID().uuidString, content: content, trigger: nil))
        }
    }
}

struct SpatialPhotoView: View {
    @EnvironmentObject var tracker: HeadTrackManager
    @State private var pickerItem: PhotosPickerItem?
    @State private var customImage: UIImage?

    var body: some View {
        NavigationStack {
            GeometryReader { geo in
                let img = customImage ?? UIImage(named: "Panorama")
                ZStack {
                    Color.black
                    if let img {
                        let scale = geo.size.height / img.size.height * 1.6
                        let w = img.size.width * scale
                        let maxX = max(0, (w - geo.size.width) / 2)
                        let xOff = min(max(-tracker.relYaw / 60.0, -1), 1) * maxX
                        let yOff = min(max(tracker.relPitch / 40.0, -1), 1) * geo.size.height * 0.12
                        Image(uiImage: img)
                            .resizable()
                            .frame(width: w, height: img.size.height * scale)
                            .offset(x: xOff, y: yOff)
                            .animation(.easeOut(duration: 0.12), value: tracker.relYaw)
                    }
                    VStack {
                        Spacer()
                        Text(tracker.isConnected ? "轉頭移動視野" : "連接 AirPods 後轉頭移動視野")
                            .font(.footnote).padding(.horizontal, 12).padding(.vertical, 6)
                            .background(.ultraThinMaterial, in: Capsule())
                            .padding(.bottom, 16)
                    }
                }
                .clipped()
            }
            .ignoresSafeArea(edges: .bottom)
            .navigationTitle("空間照片")
            .toolbar {
                PhotosPicker(selection: $pickerItem, matching: .images) {
                    Label("選照片", systemImage: "photo")
                }
                if customImage != nil {
                    Button("用內置全景") { customImage = nil; pickerItem = nil }
                }
                Button("校準") { tracker.calibrate() }.disabled(!tracker.isConnected)
            }
            .onChange(of: pickerItem) { _, item in
                Task {
                    if let data = try? await item?.loadTransferable(type: Data.self),
                       let ui = UIImage(data: data) {
                        customImage = ui
                    }
                }
            }
        }
    }
}

struct BridgeView: View {
    @EnvironmentObject var tracker: HeadTrackManager
    @EnvironmentObject var bridge: UDPBridge

    var body: some View {
        NavigationStack {
            Form {
                Section { StatusBanner() }
                Section("Windows 伴侶程式") {
                    TextField("電腦 IP（留廣播 255.255.255.255 亦可）", text: $bridge.targetHost)
                        .keyboardType(.decimalPad)
                        .autocorrectionDisabled()
                        .disabled(bridge.isSending)
                    LabeledContent("UDP 埠", value: "\(UDPBridge.port)")
                    if bridge.isSending {
                        Button("停止傳送", role: .destructive) { bridge.stop() }
                        LabeledContent("已傳送封包", value: "\(bridge.sentCount)")
                    } else {
                        Button("開始傳送姿態") { bridge.tracker = tracker; bridge.start() }
                    }
                    if let e = bridge.lastError {
                        Text(e).font(.footnote).foregroundStyle(.red)
                    }
                }
                Section("說明") {
                    Text("先在 Windows 上啟動伴侶程式（headtrack_windows.py），手機與電腦連同一 Wi-Fi。填電腦的局域網 IP 最穩；廣播在部分路由器下會被擋。傳送內容為校準後角度與四元數 JSON，約 25 Hz。本應用切到後台後傳送暫停。")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("橋接")
        }
    }
}
