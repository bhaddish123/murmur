# Murmur on iPhone (Phase 5, v1): an Apple Shortcut

Free, no app to install, never expires. Press the Action Button (or double-tap the back of the
phone), talk, and the cleaned-up text is on your clipboard ready to paste anywhere.

It uses Apple's own dictation (on-device on recent iPhones for English) and then the same
clean-up rules as Murmur on the Mac, written as Shortcuts "Replace Text" steps.

## Build it (about 10 minutes, once)

Open **Shortcuts** → **+** (new shortcut) → name it **Murmur**. Add these actions in order.
For every **Replace Text** action: tap the arrow to expand it, turn **Regular Expression** on and
**Case Sensitive** off.

| # | Action | Settings |
|---|---|---|
| 1 | **Dictate Text** | Language: English · Stop Listening: *After Pause* (or *On Tap* if you pause a lot) |
| 2 | **Replace Text** | Find `[^.!?]*[.!?]?\s*(actually,?\s*)?scratch that[,.!]?\s*` · Replace with *(leave empty)* |
| 3 | **Replace Text** | Find `\b(um+|uh+|erm+|ah+|hmm+)\b[,.]?\s*` · Replace with *(empty)* |
| 4 | **Replace Text** | Find `\b(\w+)(\s+\1\b)+` · Replace with `$1`  (removes "the the" stutters) |
| 5 | **Replace Text** | Find `[,.]?\s*\bnew paragraph\b[,.]?\s*` · Replace with two line breaks (press Return twice in the field) |
| 6 | **Replace Text** | Find `[,.]?\s*\bnew line\b[,.]?\s*` · Replace with one line break |
| 7 | **Replace Text** | Find `[,.]?\s*\bbullet point\b[,.:]?\s*` · Replace with a line break followed by `- ` |
| 8 | **Replace Text** ×N | One per entry in your `dictionary.json` → `replace`, e.g. Find `\bapp sec\b` · Replace `AppSec`; Find `\bcloud code\b` · Replace `Claude Code`; Find `\bwhisper flow\b` · Replace `Wispr Flow` |
| 9 | **Copy to Clipboard** | — |
| 10 | **Show Notification** *(optional)* | Text: *Copied* |

Each Replace Text action takes the previous action's result as its input. That's the default,
so you only need to fill in Find/Replace.

## Put it on a button

- **Action Button** (iPhone 15 Pro and later): Settings → Action Button → swipe to **Shortcut** → *Murmur*.
- **Back Tap** (iPhone 8 or newer on iOS 14+): Settings → Accessibility → Touch → Back Tap → Double Tap → *Murmur*.
- Optional: add it to Control Center or the Lock Screen from the Shortcuts widget gallery.

## On your iPhone 16 Pro Max

- **Start it with the Action Button:** Settings → Action Button → **Shortcut** → *Murmur*. Press and hold to dictate.
- **Dictation runs on-device** for English on this phone, so like the Mac version your speech stays on the phone.
- **Optional AI cleanup (iOS 26, Apple Intelligence on):** if your Shortcuts app has the **Use Model** action,
  add it after step 8 with the model set to **On-Device** and this request:
  *"Clean up this dictated text. Remove filler words, false starts and self-corrections, keeping only what the
  speaker meant. Fix punctuation. Don't add, answer or explain anything. Reply with the text only."*
  Pass it the previous action's text. This is the restart/self-correction cleanup the Mac can't do fast
  enough locally. Try it on a few dictations: it's slower than the rules, and as with any AI model, check
  that it doesn't change your meaning.
- Older iPhones without an Action Button: add the Shortcut to the Home Screen or to Siri from its settings.

## Test it

Say: *"Send it to Everett. Actually, scratch that, send it to Andrew. New line, um, thanks to the the team."*
and paste into Notes. You should get:

```
send it to Andrew
thanks to the team.
```

Apple's dictation capitalizes and punctuates on its own, but the Shortcut only removes and
rewrites. So the word after "scratch that" can stay lowercase, and the period before "new line" is
dropped. Those are the main gaps compared to the Mac, which re-capitalizes after every rule.

## Notes

- **Privacy:** English dictation runs on-device on recent iPhones, including yours. The optional Use Model step
  stays on-device only when its model is set to On-Device (not Private Cloud Compute or ChatGPT).
- **Not possible with a Shortcut:** typing directly into the current app. iOS only lets a custom
  keyboard insert text. That's the optional v2 below.

## v2: the Murmur keyboard (types straight into the text box, like Wispr Flow)

A Shortcut can only copy: iOS lets nothing but a keyboard type into another app. So v2 is a keyboard,
in `iphone/keyboard/`, built the way Wispr Flow's is:

- **Murmur keyboard:** a big mic button. Tap, talk, tap again, and the cleaned text is typed where your cursor is.
- **Murmur app:** keyboards may not use the microphone, so the first tap opens the app to start a mic
  "session" (orange dot), and you swipe back. For the next 5 minutes the keyboard's mic just works.
- **Same cleanup as the Mac:** the rules are ported to Swift (`Shared/Cleanup.swift`) and checked
  against the same test sentences on the Mac (`./test_cleanup.sh`, no Xcode needed). Your dictionary
  is copied in at build time. Speech recognition runs on-device.

**Status: written, not yet built.** The rules and app-to-keyboard plumbing compile and pass their tests on
the Mac. The app and keyboard screens need Xcode's iPhone SDK to compile, so expect a fix or two on the
first build.

To build and install (needs you at the Mac, about 30 minutes the first time):

1. Free ~30 GB of disk (Docker's memory use is the big one), then install **Xcode** from the App Store.
2. Open Xcode once → Settings → Accounts → add your Apple ID.
3. iPhone: connect by cable, trust the Mac, turn on Settings → Privacy & Security → **Developer Mode**.
4. `cd ~/Downloads/Murmur/iphone/keyboard && ./build.sh`. It opens Xcode: pick your team for both
   targets and press Run. (Or `MURMUR_TEAM=<your team ID> ./build.sh` to build and install without the UI.)
5. On the iPhone: open Murmur once and follow its one-time setup (add the keyboard, Allow Full Access).

With a free Apple ID the app stops working after 7 days. Run `./build.sh` again to renew it. A paid
developer account ($99/year) lasts a year.
