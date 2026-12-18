import SwiftUI

@main
struct AirPodsHeadTrackApp: App {
    @StateObject private var tracker = HeadTrackManager()
    @StateObject private var bridge = UDPBridge()

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(tracker)
                .environmentObject(bridge)
        }
    }
}
