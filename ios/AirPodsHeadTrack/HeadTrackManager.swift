import Foundation
import CoreMotion
import Combine

/// AirPods 頭部姿態讀取（CMHeadphoneMotionManager，約 25 Hz）。
/// 角度慣例：pitch 正值＝抬頭、負值＝低頭；yaw 正值＝向左轉、負值＝向右轉；
/// roll 正值＝向右側傾。校準後相對角以校準當下姿勢為 0。
final class HeadTrackManager: ObservableObject {
    @Published var isAvailable = false
    @Published var isConnected = false
    @Published var pitch: Double = 0   // 度
    @Published var yaw: Double = 0
    @Published var roll: Double = 0
    @Published var quatW: Double = 1
    @Published var quatX: Double = 0
    @Published var quatY: Double = 0
    @Published var quatZ: Double = 0
    @Published var isCalibrated = false
    @Published var lastUpdate: Date?

    private let manager = CMHeadphoneMotionManager()
    private var basePitch: Double = 0
    private var baseYaw: Double = 0
    private var baseRoll: Double = 0
    private var hasSample = false

    /// 校準後相對角（未校準時等於原始角）
    var relPitch: Double { pitch - basePitch }
    var relYaw: Double { Self.wrap(yaw - baseYaw) }
    var relRoll: Double { roll - baseRoll }
    /// 前傾角：低頭為正
    var forwardTilt: Double { max(0, -relPitch) }
    /// 側傾角絕對值
    var sideTilt: Double { abs(relRoll) }

    init() {
        isAvailable = manager.isDeviceMotionAvailable
    }

    func start() {
        guard manager.isDeviceMotionAvailable, !manager.isDeviceMotionActive else { return }
        manager.startDeviceMotionUpdates(to: .main) { [weak self] motion, _ in
            guard let self, let motion else { return }
            let a = motion.attitude
            let deg = 180.0 / Double.pi
            self.pitch = a.pitch * deg
            self.yaw = a.yaw * deg
            self.roll = a.roll * deg
            let q = a.quaternion
            self.quatW = q.w; self.quatX = q.x; self.quatY = q.y; self.quatZ = q.z
            self.hasSample = true
            self.isConnected = true
            self.lastUpdate = Date()
        }
        // 連接狀態輪詢：斷開後 manager 不再回呼，用時間戳判斷
        Timer.scheduledTimer(withTimeInterval: 1.0, repeats: true) { [weak self] _ in
            guard let self else { return }
            if let t = self.lastUpdate, Date().timeIntervalSince(t) > 2.0 {
                self.isConnected = false
            }
        }
    }

    func calibrate() {
        guard hasSample else { return }
        basePitch = pitch; baseYaw = yaw; baseRoll = roll
        isCalibrated = true
    }

    func resetCalibration() {
        basePitch = 0; baseYaw = 0; baseRoll = 0
        isCalibrated = false
    }

    static func wrap(_ v: Double) -> Double {
        var x = v.truncatingRemainder(dividingBy: 360)
        if x > 180 { x -= 360 }
        if x < -180 { x += 360 }
        return x
    }
}

/// 前傾角 → 頸椎負荷估算（Hansraj 2014 經驗曲線插值，僅供參考，非醫學測量）
func neckLoadEstimate(forwardTiltDeg: Double) -> Double {
    let pts: [(Double, Double)] = [(0, 5.0), (15, 12.2), (30, 18.1), (45, 22.2), (60, 27.2)]
    let x = min(max(forwardTiltDeg, 0), 60)
    for i in 1..<pts.count where x <= pts[i].0 {
        let (x0, y0) = pts[i - 1]; let (x1, y1) = pts[i]
        return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    }
    return 27.2
}
