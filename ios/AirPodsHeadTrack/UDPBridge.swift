import Foundation
import Network
import Combine

/// 局域網 UDP 橋接：把姿態 JSON 傳給 Windows 伴侶程式。
/// 協議：UDP 埠 47800，每封包一筆 JSON（UTF-8，無換行）：
/// {"v":1,"ts":<unix秒>,"pitch":度,"yaw":度,"roll":度,
///  "relPitch":度,"relYaw":度,"relRoll":度,"quat":[w,x,y,z],"calibrated":bool}
final class UDPBridge: ObservableObject {
    static let port: UInt16 = 47800

    @Published var isSending = false
    @Published var targetHost: String = "255.255.255.255"
    @Published var sentCount = 0
    @Published var lastError: String?

    private var connection: NWConnection?
    private var timer: Timer?
    weak var tracker: HeadTrackManager?

    func start() {
        stop()
        let host = NWEndpoint.Host(targetHost.trimmingCharacters(in: .whitespaces))
        let port = NWEndpoint.Port(rawValue: Self.port)!
        let params = NWParameters.udp
        params.allowLocalEndpointReuse = true
        let conn = NWConnection(host: host, port: port, using: params)
        conn.stateUpdateHandler = { [weak self] state in
            DispatchQueue.main.async {
                switch state {
                case .ready: self?.isSending = true; self?.lastError = nil
                case .failed(let e): self?.isSending = false; self?.lastError = e.localizedDescription
                case .cancelled: self?.isSending = false
                default: break
                }
            }
        }
        conn.start(queue: .global(qos: .utility))
        connection = conn
        isSending = true
        timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 25.0, repeats: true) { [weak self] _ in
            self?.sendOnce()
        }
    }

    func stop() {
        timer?.invalidate(); timer = nil
        connection?.cancel(); connection = nil
        isSending = false
    }

    private func sendOnce() {
        guard let conn = connection, let t = tracker, t.isConnected else { return }
        let obj: [String: Any] = [
            "v": 1,
            "ts": Date().timeIntervalSince1970,
            "pitch": t.pitch, "yaw": t.yaw, "roll": t.roll,
            "relPitch": t.relPitch, "relYaw": t.relYaw, "relRoll": t.relRoll,
            "quat": [t.quatW, t.quatX, t.quatY, t.quatZ],
            "calibrated": t.isCalibrated,
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: obj) else { return }
        conn.send(content: data, completion: .contentProcessed { [weak self] error in
            DispatchQueue.main.async {
                if let error { self?.lastError = error.localizedDescription }
                else { self?.sentCount += 1 }
            }
        })
    }
}
