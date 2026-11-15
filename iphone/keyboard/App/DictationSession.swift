// The Murmur app's recorder, in the same pattern Wispr Flow uses on iPhone: keyboards may not use the
// microphone, so the app keeps a short "session" with the mic open in the background (the orange dot
// shows), and the keyboard asks it to start and stop. Speech is recognised on-device, cleaned with
// Murmur's rules, and handed back through the App Group.
import AVFoundation
import Foundation
import Speech

final class DictationSession: ObservableObject {
    static let shared = DictationSession()

    @Published var active = false
    @Published var recording = false
    @Published var lastText = ""
    @Published var problem: String?

    /// How long the mic stays available after the last dictation (privacy: then it closes).
    let idleTimeout: TimeInterval = 5 * 60

    private let engine = AVAudioEngine()
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "en-US"))
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var heartbeat: Timer?
    private var lastUse = Date()
    private lazy var replacements: [String: String] = {
        guard let url = Bundle.main.url(forResource: "dictionary", withExtension: "json"),
              let data = try? Data(contentsOf: url),
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return obj["replace"] as? [String: String] ?? [:]
    }()

    init() {
        Bridge.observe(Bridge.start) { [weak self] in self?.beginRecording() }
        Bridge.observe(Bridge.stop) { [weak self] in self?.endRecording() }
    }

    // MARK: session

    func startSession(thenRecord: Bool = false) {
        requestPermissions { [weak self] ok in
            guard let self else { return }
            guard ok else { self.problem = "Allow Microphone and Speech Recognition for Murmur in Settings."; return }
            if !self.active {
                do { try self.startEngine() } catch { self.problem = "Couldn't start the microphone: \(error.localizedDescription)"; return }
            }
            self.active = true
            self.lastUse = Date()
            if thenRecord { self.beginRecording() }
        }
    }

    func endSession() {
        endRecording()
        heartbeat?.invalidate()
        engine.inputNode.removeTap(onBus: 0)
        engine.stop()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
        Bridge.shared?.set(0, forKey: Bridge.Key.heartbeat)
        active = false
    }

    private func startEngine() throws {
        let audio = AVAudioSession.sharedInstance()
        try audio.setCategory(.playAndRecord, mode: .measurement, options: [.mixWithOthers, .defaultToSpeaker, .allowBluetooth])
        try audio.setActive(true)
        let input = engine.inputNode
        input.installTap(onBus: 0, bufferSize: 1024, format: input.outputFormat(forBus: 0)) { [weak self] buffer, _ in
            self?.request?.append(buffer)  // only while a dictation is running; otherwise dropped, never stored
        }
        engine.prepare()
        try engine.start()
        heartbeat = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.beat() }
        beat()
    }

    private func beat() {
        if Date().timeIntervalSince(lastUse) > idleTimeout && !recording { endSession(); return }
        Bridge.shared?.set(Date().timeIntervalSince1970, forKey: Bridge.Key.heartbeat)
    }

    // MARK: one dictation

    func beginRecording() {
        guard active, !recording, let recognizer, recognizer.isAvailable else { return }
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = false
        if recognizer.supportsOnDeviceRecognition { req.requiresOnDeviceRecognition = true }
        req.addsPunctuation = true
        request = req
        recording = true
        lastUse = Date()
        Bridge.shared?.set(true, forKey: Bridge.Key.recording)
        task = recognizer.recognitionTask(with: req) { [weak self] result, error in
            guard let self else { return }
            if let result, result.isFinal {
                self.finish(result.bestTranscription.formattedString)
            } else if error != nil {
                self.finish("")
            }
        }
    }

    func endRecording() {
        guard recording else { return }
        request?.endAudio()
    }

    private func finish(_ raw: String) {
        DispatchQueue.main.async {
            self.task = nil
            self.request = nil
            self.recording = false
            self.lastUse = Date()
            let text = raw.isEmpty ? "" : Cleanup.clean(raw, replacements: self.replacements)
            self.lastText = text
            let d = Bridge.shared
            d?.set(false, forKey: Bridge.Key.recording)
            if !text.isEmpty {
                d?.set(text, forKey: Bridge.Key.resultText)
                d?.set((d?.integer(forKey: Bridge.Key.resultID) ?? 0) + 1, forKey: Bridge.Key.resultID)
                d?.set(Date().timeIntervalSince1970, forKey: Bridge.Key.resultTime)
            }
            Bridge.post(Bridge.done)
        }
    }

    private func requestPermissions(_ done: @escaping (Bool) -> Void) {
        SFSpeechRecognizer.requestAuthorization { status in
            AVAudioApplication.requestRecordPermission { mic in
                DispatchQueue.main.async { done(status == .authorized && mic) }
            }
        }
    }
}
