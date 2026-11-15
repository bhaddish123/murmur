// How the Murmur app and the Murmur keyboard talk: a shared App Group (results, state) plus Darwin
// notifications (start / stop / done), which reach the other process even while it's in the background.
import Foundation

public enum Bridge {
    /// Set per Apple account by build.sh (MURMUR_APP_GROUP build setting → each target's Info.plist).
    public static let appGroup = (Bundle.main.object(forInfoDictionaryKey: "MurmurAppGroup") as? String)
        ?? "group.local.murmur.keyboard"

    public static let start = "local.murmur.keyboard.start"
    public static let stop = "local.murmur.keyboard.stop"
    public static let done = "local.murmur.keyboard.done"

    public enum Key {
        public static let resultText = "resultText"
        public static let resultID = "resultID"
        public static let resultTime = "resultTime"
        public static let heartbeat = "sessionHeartbeat"   // app writes every few seconds while a session is live
        public static let recording = "recording"
        public static let lastInsertedID = "lastInsertedID"
    }

    public static var shared: UserDefaults? { UserDefaults(suiteName: appGroup) }

    /// A dictation session is live if the app wrote a heartbeat in the last 10 s.
    public static var sessionAlive: Bool {
        guard let t = shared?.double(forKey: Key.heartbeat), t > 0 else { return false }
        return Date().timeIntervalSince1970 - t < 10
    }

    public static func post(_ name: String) {
        CFNotificationCenterPostNotification(CFNotificationCenterGetDarwinNotifyCenter(),
                                             CFNotificationName(name as CFString), nil, nil, true)
    }

    private static var handlers: [String: () -> Void] = [:]

    /// One handler per name; it runs on the main queue.
    public static func observe(_ name: String, _ handler: @escaping () -> Void) {
        let first = handlers[name] == nil
        handlers[name] = handler
        guard first else { return }
        CFNotificationCenterAddObserver(CFNotificationCenterGetDarwinNotifyCenter(), nil, { _, _, cfName, _, _ in
            guard let n = cfName?.rawValue as String? else { return }
            DispatchQueue.main.async { Bridge.handlers[n]?() }
        }, name as CFString, nil, .deliverImmediately)
    }
}
