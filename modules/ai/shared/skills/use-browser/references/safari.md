# Safari through `--safari`

Drives the Safari the user already has open, with their profile and sign-ins, through Apple Events. It has its own commands, because `agent-browser` cannot drive Safari; `open`, `eval` and `read` also work as names for `navigate`, `evaluate` and `text`.

## Contents

- Setup
- Commands
- Troubleshooting: setup errors, page dialogs, parse errors, tabs, clicks, screenshots

## Setup

macOS only, with nothing to install. Once per Mac, the user turns on Safari Settings > Advanced > "Show features for web developers", then Develop > "Allow JavaScript from Apple Events". The first call also raises the macOS Automation prompt for the app running the shell. When a step is missing, the script names it. The user changes these settings, never you.

## Commands

Short for `python3 {baseDir}/scripts/use-browser.py --safari ...`:

```bash
use-browser.py --safari tabs [--full]
use-browser.py --safari navigate URL [--tab T] [--timeout 20]
use-browser.py --safari evaluate 'JS' [--tab T] [--timeout 30]
use-browser.py --safari text [--selector CSS] [--redact] [--tab T]
use-browser.py --safari source [--tab T]
use-browser.py --safari click [CSS|XPATH] [--text 'Visible text'] [--nth N] [--tab T]
use-browser.py --safari fill CSS 'value' [--tab T]
use-browser.py --safari wait [--selector CSS [--gone] | --text 'words'] [--timeout 20] [--tab T]
use-browser.py --safari copy --from T --to T (--selector CSS | --js 'JS') --field CSS [--expect-prefix PREFIX]
use-browser.py --safari screenshot [--tab T] [--output PATH]
use-browser.py --safari close --tab T
```

**Targeting.** `--tab` takes the `window:tab` id that `tabs` and `navigate` print (`15100:3`), or a case-insensitive URL or title substring that matches exactly one tab across all windows. Without `--tab`, a command acts on the front window's current tab, which is the page the user is looking at. Once you have an id, pass it: it stays valid until a tab to its left closes.

- `tabs` lists every window's tabs, front window first, `*` marking each window's current tab. URLs drop their query and fragment unless `--full`, because callback URLs carry tokens.
- `navigate` opens the URL in a new tab of the front window, or loads it in place with `--tab`. It waits for the new page to load and prints `id  title  url`.
- `evaluate` wraps a bare expression as `() => (expr)`. For statements, pass a function: `'() => { const n = 2; return n * 2 }'`. It awaits promises, so `fetch` works with the user's session. Results must be JSON-serializable, and strings print raw.
- `text` prints `innerText` of the page or of `--selector`. Add `--redact` on pages that display keys.
- `source` saves the rendered DOM to a file and prints its path.
- `click` takes a CSS selector, an XPath (starting with `/`), `--text`, or a selector plus `--text`. Text matching searches clickable elements, exact match first, then substring. When several elements match, it refuses and lists them; rerun with `--nth`. It dispatches pointer and mouse events before `click()`, so menus that open on `pointerdown` respond.
- `fill` sets the value through the native setter and fires `input` and `change`, so React and Vue state sees it. It refuses a selector that matches several elements or something that is not a field.
- `wait` polls until the selector appears (or, with `--gone`, disappears), the text shows up, or with neither flag, the page finishes loading. Use it instead of `sleep`.
- `copy` reads a value in one tab and writes it into a field in another within a single `osascript` run. It prints only the length. To confirm it is the right kind of key, pass `--expect-prefix` (for example `--expect-prefix sk_`): a value that does not start with it is refused before anything is filled. Move every secret this way, such as a freshly generated API key, so it never enters the transcript.
- `screenshot` brings the tab's window to the front for about a second, because macOS cannot capture a background or Stage Manager window. It captures the visible viewport, not the full page, and gives focus back to the previous app. Open the saved PNG to look at it.
- `close` closes one tab and requires `--tab`.

Long text goes to `~/.cache/safari-cm/` with a preview and the path; screenshots and page sources are saved there too. Errors go to stderr with exit status 1.

## Troubleshooting

### "Safari refuses scripts from Apple Events"

The Develop menu option is off. The user opens Safari Settings > Advanced, ticks "Show features for web developers", then enables Develop > "Allow JavaScript from Apple Events". Menu names follow Safari's language: in Portuguese they are Ajustes > Avançado > "Mostrar recursos para desenvolvedores web" and Desenvolvedor > "Permitir JavaScript de Eventos da Apple". Safari's own error text is localized too, so the script checks the `AllowJavaScriptFromAppleEvents` preference instead of matching the message.

### "macOS blocked Apple Events to Safari" (-1743)

The app running the shell (the terminal, editor or agent host) lacks Automation access to Safari. The user allows it under System Settings > Privacy & Security > Automation. If the prompt was dismissed and the app is not listed, `tccutil reset AppleEvents <bundle id of that app>` makes macOS ask again on the next call.

Every call failing with a connection or permission error that names neither setting usually means the shell runs inside a harness sandbox that blocks Apple Events. Run the command outside the sandbox.

### "Safari did not answer within 30s"

`do JavaScript` waits while the page shows a modal: an `alert`, a `confirm`, a print dialog or a sign-in sheet. Ask the user to look at Safari and dismiss it. Nothing reaches the page until they do.

### "no result: the code did not parse..."

Safari returns nothing for a script with a syntax error, so the wrapper cannot show the parser's message. Check the quoting first: wrap the JS in single quotes for the shell and use double quotes inside it. For more than one statement, pass a function, `'() => { ...; return value }'`, because a bare expression is wrapped in parentheses.

### Tab errors

- `N tabs match "x"`: the substring hit several tabs. Pass one of the listed `window:tab` ids.
- `no tab matches` / `no Safari window has id`: the tab moved or closed. Run `tabs` again.
- `Safari has no browser windows open` or `Safari is not running`: ask the user to open Safari. The script never launches it, so it cannot start a session the user did not expect.

### Clicks and forms

- A click that reports success but changes nothing usually hit a wrapper, not the control. Target the inner element with a narrower selector, or check what `--text` matched in the printed description.
- A control that reacts only to trusted (real) input events cannot be driven this way. Ask the user to click it.
- `fill` on a rich editor that ignores `textContent` changes needs the editor's own API through `evaluate`.

### Screenshots

- `screencapture failed`: the app running the shell needs Screen Recording permission (System Settings > Privacy & Security > Screen & System Audio Recording), and the window must not be minimized.
- Only the viewport is captured. For content below the fold, scroll with `evaluate 'window.scrollTo(0, 1200)'` and capture again.
- The capture makes the target tab current in its window, so the user sees that tab afterwards.
