# Desktop Pet for Linux — Implementation Plan

A small pixel creature that sits on the desktop, plays a typing animation while
the user types, and reacts to Claude Code: a thinking face while Claude works,
a hop and a meow when Claude finishes, and an alert when Claude needs input.

The creature must be an **original design**. Do not copy the art, name or look
of any existing product (such as Comnyang). Only the behaviour is the inspiration.

## Target environment

- Pop!_OS 22.04, GNOME, **X11** session (`XDG_SESSION_TYPE=x11`)
- Python 3.10 (system), audio through PulseAudio/PipeWire (`paplay`)
- Claude Code CLI, hooks configured in `~/.claude/settings.json`
- Project folder: `~/desktop-pet/`

## Stack

- **Python 3 + PyQt6**: transparent, frameless, always-on-top window
- **pynput**: system-wide keystroke *timing* (on X11 it uses XRecord, no root needed)
- **Unix domain socket** at `$XDG_RUNTIME_DIR/desktop-pet.sock` for Claude events
- **paplay** for sound
- Use a venv: `python3 -m venv .venv && .venv/bin/pip install PyQt6 pynput`

## Architecture

```
Claude Code hooks ──> pet-notify (tiny script) ──> unix socket ──┐
                                                                  v
keyboard (pynput, timing only) ─────────────────────────> State machine ──> Animator (QTimer + sprite frames)
mouse (drag via Qt events) ──────────────────────────────────────┘                └──> Sound (paplay)
```

### State machine

States: `idle`, `sleeping` (idle > 5 min), `typing`, `overheated`
(sustained > ~8 keys/sec for 3 s), `thinking` (Claude working),
`needs_input` (Claude waiting for permission or an answer), `celebrate`
(one-shot hop on finish, then back to idle).

Priority (highest first): `celebrate` > `needs_input` > `typing`/`overheated` > `thinking` > `idle` > `sleeping`.
Typing while Claude thinks shows typing. When typing stops, the creature
falls back to thinking.

### Claude Code events → pet

| Hook event          | Message sent      | Pet reaction                          |
|---------------------|-------------------|---------------------------------------|
| `UserPromptSubmit`  | `working`         | enter `thinking`                      |
| `PreToolUse`        | `working`         | stay in / re-enter `thinking`         |
| `Notification`      | `needs_input`     | alert pose + short chirp sound        |
| `Stop`              | `done`            | `celebrate` hop + meow, then `idle`   |
| `SessionEnd`        | `session_end`     | forget that session                   |

Hooks get JSON on stdin with a `session_id`. Track the set of sessions that
are working, and stay in `thinking` while any session is still working.
Celebrate on each `done`.

## Phases

### Phase 1: Sound-only hook (do this first, ~15 min)
1. Get a meow sound, either CC0-licensed or recorded by the user, and save it
   as `assets/sounds/meow.wav`. Until one exists, fall back to
   `/usr/share/sounds/freedesktop/stereo/complete.oga`.
2. Add hooks to `~/.claude/settings.json`: `Stop` → `paplay meow.wav`,
   `Notification` → a different short sound. **Merge into the existing file.
   Do not overwrite other settings.**
- **Done when:** Claude finishing a reply plays the meow.

### Phase 2: The window and creature
1. `pet/app.py`: a QWidget with the flags `FramelessWindowHint |
   WindowStaysOnTopHint | Tool` and the attribute `WA_TranslucentBackground`.
   Size it to about 128×128 and place it at the bottom-right above the dock.
2. Make the window draggable with the left mouse button and remember its
   position in `~/.config/desktop-pet/config.json`.
3. Add a right-click menu with Mute, Size (1x/2x/3x) and Quit.
4. Placeholder art: draw an original pixel creature in code (QPainter on a
   32×32 grid scaled up with nearest-neighbour), *or* load PNG sprite sheets
   from `assets/sprites/<state>.png` (horizontal strip, 32×32 frames).
   Write the animator to read sprite sheets, so real art can be dropped in later.
5. Make at least 2–4 frames per state: idle (blink and breathe), typing
   (paws alternating), overheated (red tint and steam), thinking (looking up
   with "…"), needs_input ("!"), celebrate (hop), sleeping ("z").
- **Done when:** the creature sits on the desktop with a transparent
  background, animates idle, can be dragged, and stays above other windows.

### Phase 3: Typing reaction
1. Run a pynput `keyboard.Listener` in a background thread. **Record only the
   timestamps of key presses. Never store or log which keys were pressed.**
2. Send keypress ticks to the Qt thread through a Qt signal.
3. Enter `typing` on a keypress, return to the previous state 600 ms after the
   last key, and switch to `overheated` at a sustained high rate.
- **Done when:** typing in any app (terminal, browser) makes it type along.

### Phase 4: Claude Code integration
1. `pet/server.py`: a `QLocalServer` or socket thread on
   `$XDG_RUNTIME_DIR/desktop-pet.sock` that accepts one-line JSON:
   `{"event": "...", "session_id": "..."}`.
2. `bin/pet-notify <event>`: reads the hook JSON from stdin, extracts
   `session_id`, and sends the message to the socket. **It must exit 0 within
   about 100 ms even if the pet isn't running**: wrap everything in a try
   block and use a short socket timeout. It must never block or break
   Claude Code.
3. The pet plays the sounds. Replace the Phase 1 `paplay` hooks with
   `pet-notify` hooks. If the pet isn't running, `pet-notify` falls back to
   playing the sound itself.
4. Example hook config entry:
   ```json
   "Stop": [{ "hooks": [{ "type": "command", "command": "~/desktop-pet/bin/pet-notify done" }] }]
   ```
- **Done when:** sending a prompt shows thinking, finishing gives a hop and a
  meow, and a permission prompt shows the "!" alert. This must also work with
  two Claude sessions open at once.

### Phase 5: Polish and autostart
1. Add `~/.config/autostart/desktop-pet.desktop` so the pet starts at login.
2. Optional: eyes that follow the mouse, purring when the head is petted
   (mouse hover with movement), and peeking from the screen edge when a
   window is fullscreen.
3. Write a README covering install, how to swap in sprites, and how to
   change sounds.

## Constraints
- Privacy: never record key contents. Hooks send only the event name and session id.
- Robustness: hook failures must never affect Claude Code.
- Keep CPU usage near idle. Animate at around 8–12 fps and pause the timer while sleeping.
- No root and no `/dev/input` access. X11 makes them unnecessary.
- Wayland is out of scope. Note in the README that global key listening and
  always-on-top won't work there.
