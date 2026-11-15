// The Murmur companion app: one-time setup instructions, and the dictation session the keyboard uses.
// The keyboard opens murmur://start when no session is live; this starts the mic and the first
// dictation, and you swipe back to the app you were typing in (top-left "◀" link).
import SwiftUI

@main
struct MurmurApp: App {
    @StateObject private var session = DictationSession.shared

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(session)
                .onOpenURL { url in
                    if url.host == "start" { session.startSession(thenRecord: true) }
                }
        }
    }
}

struct ContentView: View {
    @EnvironmentObject var session: DictationSession

    var body: some View {
        NavigationStack {
            List {
                Section {
                    if session.recording {
                        Label("Listening… go back to your app and tap the mic to finish", systemImage: "waveform")
                            .foregroundStyle(.red)
                    } else if session.active {
                        Label("Ready. Swipe back to your app; the keyboard's mic works for 5 minutes",
                              systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                    } else {
                        Label("Not listening", systemImage: "mic.slash")
                    }
                    Button(session.active ? "End session" : "Start session") {
                        session.active ? session.endSession() : session.startSession()
                    }
                    if let p = session.problem { Text(p).foregroundStyle(.orange) }
                }
                if !session.lastText.isEmpty {
                    Section("Last dictation") { Text(session.lastText).textSelection(.enabled) }
                }
                Section("One-time setup") {
                    Text("1. Settings → General → Keyboard → Keyboards → Add New Keyboard → Murmur")
                    Text("2. Tap Murmur in that list → turn on Allow Full Access (needed to receive your dictation from this app)")
                    Text("3. In any text box, hold 🌐 and pick Murmur. Tap the mic, talk, tap again.")
                }
                Section("Privacy") {
                    Text("Speech is recognised on this iPhone. The mic stays open only during a session (orange dot) and closes after 5 idle minutes. Nothing is stored except your last dictation.")
                        .font(.footnote).foregroundStyle(.secondary)
                }
            }
            .navigationTitle("Murmur")
        }
    }
}
