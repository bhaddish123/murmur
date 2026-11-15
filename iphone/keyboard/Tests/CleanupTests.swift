// Mirrors the cleanup.py regression cases. Runs on the Mac with plain swiftc: ../test_cleanup.sh
import Foundation

@main
struct CleanupTests {
    static func main() {
        let replace = ["app sec": "AppSec", "get hub": "GitHub", "insert my email": "me@example.com",
                       "cloud code": "Claude Code", "whisper flow": "Wispr Flow"]
        let cases: [(String, String)] = [
            // guide §7
            ("um so I was thinking uh we should push the the fix today", "So I was thinking we should push the fix today"),
            ("Send it to Everett. Actually, scratch that, send it to Andrew.", "Send it to Andrew."),
            ("Meet at five. Scratch that. Meet at six.", "Meet at six."),
            ("first point new line second point new paragraph third point", "First point\nSecond point\n\nThird point"),
            ("I work in app sec and push to get hub.", "I work in AppSec and push to GitHub."),
            ("Email me. insert my email", "Email me. me@example.com"),
            // phase 3 + real-use fixes
            ("period", "."), ("the period of time", "The period of time"),
            ("groceries bullet point milk bullet point eggs", "Groceries\n- Milk\n- Eggs"),
            ("this is all caps urgent ok", "This is URGENT ok"),
            ("I know that that is true", "I know that that is true"),
            ("use a list, e.g. apples", "Use a list, e.g. apples"),
            ("we need it by 5 p.m. tomorrow", "We need it by 5 p.m. tomorrow"),
            ("it's not It's not as accurate as whisper flow.", "It's not as accurate as Wispr Flow."),
            ("I should do that that daily um that Daily Report.", "I should do that that Daily Report."),
            ("I honestly don't feel like doing these steps, but... Um, if you think I have to",
             "I honestly don't feel like doing these steps, but... if you think I have to"),
            ("Okay, so I'm just like Mm-hmm. I'm trying to figure it out", "Okay, so I'm just like I'm trying to figure it out"),
            ("Where can I manually change this.", "Where can I manually change this?"),
            ("Do you have a minute.", "Do you have a minute?"),
            ("Have a good day.", "Have a good day."), ("Do it now.", "Do it now."),
            ("What I mean is we ship.", "What I mean is we ship."),
            ("worked with cloud code today", "Worked with Claude Code today"),
        ]
        var failed = 0
        for (raw, want) in cases {
            let got = Cleanup.clean(raw, replacements: replace)
            if got != want { failed += 1; print("FAIL: \(raw.debugDescription)\n  want: \(want.debugDescription)\n  got:  \(got.debugDescription)") }
        }
        print("\(cases.count - failed)/\(cases.count) passed")
        exit(failed == 0 ? 0 : 1)
    }
}
