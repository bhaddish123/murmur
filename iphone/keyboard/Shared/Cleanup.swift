// Murmur's text cleanup, ported from cleanup.py for the iPhone keyboard.
// Pure Foundation (no UIKit), so it is compiled and tested on the Mac: iphone/keyboard/test_cleanup.sh.
// Keep in step with cleanup.py; the test cases there are mirrored in Tests/CleanupTests.swift.
import Foundation

public enum Cleanup {
    static let realRepeats: Set<String> = ["that", "had", "very", "so", "no", "bye", "yeah", "really", "ha", "blah", "knock", "tsk"]
    static let standalone: [String: String] = [
        "period": ".", "full stop": ".", "comma": ",", "question mark": "?",
        "exclamation point": "!", "exclamation mark": "!", "colon": ":", "semicolon": ";",
    ]
    static let ellipsis = "\u{2026}"

    // MARK: regex helpers

    static func re(_ pattern: String, _ opts: NSRegularExpression.Options = [.caseInsensitive]) -> NSRegularExpression {
        try! NSRegularExpression(pattern: pattern, options: opts)
    }

    static func sub(_ text: String, _ pattern: String, _ template: String,
                    _ opts: NSRegularExpression.Options = [.caseInsensitive]) -> String {
        let r = re(pattern, opts)
        return r.stringByReplacingMatches(in: text, range: NSRange(text.startIndex..., in: text), withTemplate: template)
    }

    /// Replace each match with a computed string (NSRegularExpression has no callback form).
    static func subEach(_ text: String, _ pattern: String, _ opts: NSRegularExpression.Options = [.caseInsensitive],
                        _ f: (NSTextCheckingResult, NSString) -> String) -> String {
        let ns = text as NSString
        var out = "", last = 0
        for m in re(pattern, opts).matches(in: text, range: NSRange(location: 0, length: ns.length)) {
            out += ns.substring(with: NSRange(location: last, length: m.range.location - last))
            out += f(m, ns)
            last = m.range.location + m.range.length
        }
        return out + ns.substring(from: last)
    }

    // MARK: steps (same order as clean_text in cleanup.py)

    static func removeFillers(_ t: String) -> String {
        var text = sub(t, #"\b(?:mm+-hmm+|uh+-huh|um+|uh+|erm+|er|ah+|hmm+|mm+)\b[,.]?"#, "")
        // "the the" -> "the", but keep repeats people mean ("that that")
        text = subEach(text, #"\b(\w+)(\s+\1\b)+"#) { m, ns in
            let word = ns.substring(with: m.range(at: 1))
            return realRepeats.contains(word.lowercased()) ? ns.substring(with: m.range) : word
        }
        // restarted phrases keep the LAST attempt, with the first attempt's opening case
        return subEach(text, #"\b([\w']+(?:\s+[\w']+){1,3})(?:[,.]?\s+\1\b)+"#) { m, ns in
            let whole = ns.substring(with: m.range)
            let first = ns.substring(with: m.range(at: 1)).split(separator: " ").first.map(String.init) ?? ""
            // the last attempt = everything after the last separator before a repeat of the first word
            let sep = re(#"[,.]?\s+(?="# + NSRegularExpression.escapedPattern(for: first) + #"\b)"#)
            let wns = whole as NSString
            guard let cut = sep.matches(in: whole, range: NSRange(location: 0, length: wns.length)).last else { return whole }
            let last = wns.substring(from: cut.range.location + cut.range.length)
            guard !last.isEmpty else { return whole }
            return String(whole.prefix(1)) + last.dropFirst()
        }
    }

    static func applyScratch(_ t: String) -> String {
        var text = t
        let scratch = re(#"\bscratch that\b[,.!]?"#)
        while let m = scratch.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) {
            let ns = text as NSString
            var before = ns.substring(to: m.range.location)
            let after = ns.substring(from: m.range.location + m.range.length)
            while before.hasSuffix(" ") || before.hasSuffix(",") { before.removeLast() }
            func lastBreak(_ s: String) -> Int {
                var trimmed = s
                while let c = trimmed.last, ".!?".contains(c) { trimmed.removeLast() }
                return [".", "!", "?", "\n"].compactMap { trimmed.range(of: $0, options: .backwards) }
                    .map { trimmed.distance(from: trimmed.startIndex, to: $0.lowerBound) }.max() ?? -1
            }
            var cut = lastBreak(before)
            // "X. Actually, scratch that": the lead-in isn't what's being scratched; drop X too
            if cut >= 0, String(before.dropFirst(cut + 1)).split(separator: " ").count <= 2 {
                cut = lastBreak(String(before.prefix(cut + 1)))
            }
            before = cut >= 0 ? String(before.prefix(cut + 1)) : ""
            var rest = Substring(after)
            while let c = rest.first, c == " " || c == "," { rest.removeFirst() }
            text = (before + " " + rest).trimmingCharacters(in: .whitespaces)
        }
        return text
    }

    static func applyBreaksBulletsCaps(_ t: String) -> String {
        var text = sub(t, #"[,.]?\s*\bnew paragraph\b[,.]?\s*"#, "\n\n")
        text = sub(text, #"[,.]?\s*\bnew line\b[,.]?\s*"#, "\n")
        if re(#"\bbullet point\b"#).firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) != nil {
            text = sub(text, #"[,.;:]?\s*\bbullet point\b[,.:]?\s*"#, "\n- ")
            while text.hasPrefix("\n") { text.removeFirst() }
        }
        return subEach(text, #"\ball caps\b[,.:]?\s+(\S+)"#) { m, ns in ns.substring(with: m.range(at: 1)).uppercased() }
    }

    static func applyDictionary(_ t: String, _ replacements: [String: String]) -> String {
        var text = t
        for (heard, written) in replacements.sorted(by: { $0.key.count > $1.key.count }) {
            text = sub(text, #"\b"# + NSRegularExpression.escapedPattern(for: heard) + #"\b"#,
                       NSRegularExpression.escapedTemplate(for: written))
        }
        return text
    }

    static func tidy(_ t: String) -> String {
        var text = sub(t, #"\.{3,}|…"#, ellipsis, [])
        text = sub(text, #"[ \t]+"#, " ", [])
        text = sub(text, #" +([,.!?;:])"#, "$1", [])
        text = sub(text, #"([,.!?;:]){2,}"#, "$1", [])
        text = sub(text, #" *\n *"#, "\n", [])
        text = sub(text, #"^[,.\s]+"#, "", [])
        // capitalize start, each line / bullet, and after sentence ends (not after e.g. / p.m. / links)
        text = subEach(text, #"(^|[.!?]\s+|\n)((?:- )?)([a-z]\S*)"#, [.anchorsMatchLines]) { m, ns in
            let lead = ns.substring(with: m.range(at: 1)), bullet = ns.substring(with: m.range(at: 2))
            let word = ns.substring(with: m.range(at: 3))
            if word.contains("@") || word.contains("://") || word.hasPrefix("www.") { return ns.substring(with: m.range) }
            let before = ns.substring(to: m.range(at: 3).location)
            if lead.trimmingCharacters(in: .whitespaces) == ".",
               re(#"(?:\b(?:e\.g|i\.e|vs|approx|a\.m|p\.m|cf)\.)\s+$"#).firstMatch(in: before, range: NSRange(before.startIndex..., in: before)) != nil {
                return ns.substring(with: m.range)
            }
            return lead + bullet + word.prefix(1).uppercased() + word.dropFirst()
        }
        return text.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: ellipsis, with: "...")
    }

    static let aux = #"(?:is|are|was|were|am|do|does|did|can|could|will|would|should|shall|may|might|must|isn't|aren't|wasn't|weren't|don't|doesn't|didn't|can't|couldn't|won't|wouldn't|shouldn't)"#
    static let subject = #"(?:i|you|we|they|he|she|it|there|this|that|these|those|anyone|anybody|someone|somebody|everyone|everybody|anything|something|the|a|an|my|your|our|his|her|their|its)"#
    static let have = #"(?:have|has|had|haven't|hasn't)"#
    static let pronoun = #"(?:i|you|we|they|he|she|it|there|anyone|anybody|someone|somebody|everyone|everybody)"#
    static let wh = #"(?:who|what|where|when|why|how|which|whose|whom)"#

    static func isQuestion(_ sentence: String) -> Bool {
        var s = sentence.trimmingCharacters(in: .whitespaces)
        while let c = s.first, "-• ".contains(c) { s.removeFirst() }
        let q = re("^(?:\(wh)(?:'s|'re|'d)?\\s+(?:\(aux)|\(have))\\b|\(wh)'s\\b|\(aux)\\s+\(subject)\\b|\(have)\\s+\(pronoun)\\b)")
        let imperative = re(#"^(?:do|don't)\s+(?:it|this|that|the|a|an|my|your|our|his|her|their|its)\b"#)
        let r = NSRange(s.startIndex..., in: s)
        return q.firstMatch(in: s, range: r) != nil && imperative.firstMatch(in: s, range: r) == nil
    }

    static func fixQuestions(_ t: String) -> String {
        subEach(t, #"([^.!?\n]+?)([.!?]|$)(?=\s|$)"#, [.anchorsMatchLines]) { m, ns in
            let sentence = ns.substring(with: m.range(at: 1))
            let end = m.range(at: 2).length > 0 ? ns.substring(with: m.range(at: 2)) : ""
            return (end == "" || end == ".") && isQuestion(sentence) ? sentence + "?" : ns.substring(with: m.range)
        }
    }

    static func standalonePunctuation(_ t: String) -> String? {
        let norm = sub(t.lowercased(), "[^a-z ]", " ", []).split(separator: " ").joined(separator: " ")
        return standalone[norm]
    }

    /// The whole pipeline, as clean_text() in cleanup.py.
    public static func clean(_ raw: String, replacements: [String: String] = [:]) -> String {
        let text0 = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if let p = standalonePunctuation(text0) { return p }
        var text = removeFillers(text0)
        text = applyScratch(text)
        text = applyBreaksBulletsCaps(text)
        text = applyDictionary(text, replacements)
        text = fixQuestions(tidy(text))
        return sub(text, #"^(- [^.!?\n]+)\.$"#, "$1", [.anchorsMatchLines])
    }
}
