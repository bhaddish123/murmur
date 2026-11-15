// The Murmur keyboard: a big mic button that types your cleaned-up dictation straight into the text box.
// Tap mic → talk → tap again. If no session is live, it opens the Murmur app once to start the mic
// (keyboards aren't allowed to record); swipe back and keep going. Same flow as Wispr Flow's keyboard.
import UIKit

final class KeyboardViewController: UIInputViewController {
    private let mic = UIButton(type: .system)
    private let status = UILabel()
    private var waiting = false

    override func viewDidLoad() {
        super.viewDidLoad()
        buildUI()
        Bridge.observe(Bridge.done) { [weak self] in self?.insertLatest() }
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        insertLatest()   // a dictation may have finished while you were in the app
        refresh()
    }

    // MARK: mic

    @objc private func micTapped() {
        guard hasFullAccess else {
            status.text = "Turn on Allow Full Access: Settings → General → Keyboard → Keyboards → Murmur"
            return
        }
        let recording = Bridge.shared?.bool(forKey: Bridge.Key.recording) ?? false
        if recording {
            Bridge.post(Bridge.stop)
            waiting = true
            status.text = "Working…"
        } else if Bridge.sessionAlive {
            Bridge.post(Bridge.start)
            status.text = "Listening… tap to finish"
        } else {
            status.text = "Starting the mic in Murmur… then swipe back"
            openApp(URL(string: "murmur://start")!)
        }
        refresh()
    }

    private func insertLatest() {
        guard let d = Bridge.shared else { return }
        let id = d.integer(forKey: Bridge.Key.resultID)
        let age = Date().timeIntervalSince1970 - d.double(forKey: Bridge.Key.resultTime)
        guard id > d.integer(forKey: Bridge.Key.lastInsertedID), age < 120,
              var text = d.string(forKey: Bridge.Key.resultText), !text.isEmpty else {
            if waiting { waiting = false; refresh() }
            return
        }
        // a space before it when the cursor sits right after a word
        if let before = textDocumentProxy.documentContextBeforeInput, let last = before.last,
           !last.isWhitespace, !"([{\"'/".contains(last) {
            text = " " + text
        }
        textDocumentProxy.insertText(text)
        d.set(id, forKey: Bridge.Key.lastInsertedID)
        waiting = false
        refresh()
    }

    private func refresh() {
        let recording = Bridge.shared?.bool(forKey: Bridge.Key.recording) ?? false
        let symbol = recording ? "stop.circle.fill" : "mic.circle.fill"
        mic.setImage(UIImage(systemName: symbol, withConfiguration: UIImage.SymbolConfiguration(pointSize: 56)), for: .normal)
        mic.tintColor = recording ? .systemRed : .systemBlue
        if !waiting {
            status.text = recording ? "Listening… tap to finish"
                : (Bridge.sessionAlive ? "Tap to dictate" : "Tap to dictate (opens Murmur once)")
        }
    }

    /// Keyboards can't call UIApplication.open, so walk the responder chain to the host application
    /// and call open(_:options:completionHandler:) on it. This is the approach dictation keyboards use.
    private func openApp(_ url: URL) {
        var responder: UIResponder? = self
        let selector = NSSelectorFromString("openURL:options:completionHandler:")
        while let r = responder {
            if let app = r as? NSObject, NSStringFromClass(type(of: app)).contains("UIApplication"),
               app.responds(to: selector) {
                typealias OpenURL = @convention(c) (NSObject, Selector, URL, [String: Any], ((Bool) -> Void)?) -> Void
                let imp = app.method(for: selector)
                unsafeBitCast(imp, to: OpenURL.self)(app, selector, url, [:], nil)
                return
            }
            responder = r.next
        }
        status.text = "Open the Murmur app once to start the mic, then come back"
    }

    // MARK: layout

    private func buildUI() {
        mic.addTarget(self, action: #selector(micTapped), for: .touchUpInside)
        status.font = .preferredFont(forTextStyle: .footnote)
        status.textColor = .secondaryLabel
        status.textAlignment = .center
        status.numberOfLines = 2

        let globe = key(systemImage: "globe")
        globe.addTarget(self, action: #selector(handleInputModeList(from:with:)), for: .allTouchEvents)
        globe.isHidden = !needsInputModeSwitchKey
        let space = key(title: "space") { [weak self] in self?.textDocumentProxy.insertText(" ") }
        let delete = key(systemImage: "delete.left") { [weak self] in self?.textDocumentProxy.deleteBackward() }
        let ret = key(systemImage: "return") { [weak self] in self?.textDocumentProxy.insertText("\n") }
        let row = UIStackView(arrangedSubviews: [globe, space, delete, ret])
        row.spacing = 6
        row.distribution = .fillProportionally
        space.widthAnchor.constraint(greaterThanOrEqualToConstant: 140).isActive = true

        let stack = UIStackView(arrangedSubviews: [status, mic, row])
        stack.axis = .vertical
        stack.spacing = 8
        stack.alignment = .fill
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: view.leadingAnchor, constant: 8),
            stack.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -8),
            stack.topAnchor.constraint(equalTo: view.topAnchor, constant: 8),
            stack.bottomAnchor.constraint(equalTo: view.bottomAnchor, constant: -8),
            view.heightAnchor.constraint(equalToConstant: 220),
        ])
        refresh()
    }

    private func key(title: String? = nil, systemImage: String? = nil, _ action: (() -> Void)? = nil) -> UIButton {
        var cfg = UIButton.Configuration.gray()
        cfg.title = title
        if let systemImage { cfg.image = UIImage(systemName: systemImage) }
        let b = UIButton(configuration: cfg)
        b.heightAnchor.constraint(equalToConstant: 44).isActive = true
        if let action { b.addAction(UIAction { _ in action() }, for: .touchUpInside) }
        return b
    }
}
