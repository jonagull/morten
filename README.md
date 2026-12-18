# Morten

A pixel Jack Russell Terrier that lives on your desktop and keeps an eye on your
Claude Code agents.

- He types along with you: two big keys, one paw down, one paw up, swapping on every keypress.
  Type very fast and he overheats (red **!!**, steam).
- Bouncing dots while Claude is working, a hop and a soft chime when it's done,
  a red **!** when it needs you.
- His eyes follow your mouse.
- Click him (or press **Ctrl+Alt+M**) for the agents panel:
  - every agent, grouped: Needs you / Done (unread, blue dot) / Running / Recent
  - open one to see the chat as Claude Code shows it, live
  - reply by typing (with optional Vim keys) or by voice (local Whisper, live text)
  - attach screenshots (press `s`, drag an area)
  - rename agents, start new ones
  - CPU / GPU / RAM / power / heat for this PC and connected machines
  - token usage for the last 24 hours

## Requirements

- Linux with X11 (tested on Pop!_OS 22.04 / GNOME). Wayland and macOS are not supported yet.
- Python 3.10+, `parec` / `paplay` (PulseAudio or PipeWire), Node.js (only to regenerate sprites).
- [Claude Code](https://claude.com/claude-code).
- Optional: [Herdr](#herdr) for the agents panel, replies, rename and new agents.

## Install

```sh
git clone <this repo> ~/code/morten
cd ~/code/morten
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
bin/morten            # starts him in the background; log: /tmp/morten-$USER.log
```

If Qt complains about `xcb-cursor0`, install `libxcb-cursor0`.

### Connect Claude Code

Add hooks to `~/.claude/settings.json` (merge with what you have):

```json
{
  "hooks": {
    "UserPromptSubmit": [{ "hooks": [{ "type": "command", "command": "~/code/morten/bin/pet-notify working", "timeout": 5 }] }],
    "PreToolUse":       [{ "hooks": [{ "type": "command", "command": "~/code/morten/bin/pet-notify working", "timeout": 5 }] }],
    "PostToolUse":      [{ "hooks": [{ "type": "command", "command": "~/code/morten/bin/pet-notify working", "timeout": 5 }] }],
    "Notification":     [{ "hooks": [{ "type": "command", "command": "~/code/morten/bin/pet-notify needs_input", "timeout": 5 }] }],
    "Stop":             [{ "hooks": [{ "type": "command", "command": "~/code/morten/bin/pet-notify done", "timeout": 5 }] }],
    "SessionEnd":       [{ "hooks": [{ "type": "command", "command": "~/code/morten/bin/pet-notify session_end", "timeout": 5 }] }]
  }
}
```

The hook always exits 0 within ~20 ms, so it can never slow down or block Claude Code.

## Shortcuts

Global (set on first start, change them in Settings):

| Key | |
|---|---|
| Ctrl+Alt+M | open / close the panel |
| Ctrl+Alt+R | voice reply to the top agent |

Plan limits (5-hour / weekly bars) come from Claude Code's status line: add
`"statusLine": {"type": "command", "command": "~/code/morten/bin/pet-status"}` to `~/.claude/settings.json`.
It prints nothing, so your status line stays empty.

In the panel press `?` for all keys (`j`/`k`, Enter, `/` search, `n` new agent, `R` rename,
Space record, `s` screenshot, `,` settings …).

## Herdr

The agents panel reads and talks to agents through Herdr's `hc` CLI
(`hc ls`, `hc read`, `hc send`, `hc put`). Without Herdr, Morten still reacts to Claude Code
(working / done / needs you, sounds, the finish toast, usage cards, this PC's stats), but the
agents list, replies, rename and new agents need it.

## Privacy

- Keyboard: only the *time* of each key press is used, never which key.
- Voice is transcribed locally (faster-whisper `base.en`); no audio leaves your machine.
- Hooks send Morten (over a local socket) only the event name, session id, transcript path,
  Herdr terminal id and, for permission prompts, the prompt text.

## Layout

```
bin/       morten (launcher), pet-notify (Claude hook), pet-sound
pet/       app.py (the dog), inbox.py (panel), vim.py, snip.py, toast.py,
           machines.py, usage.py, keys.py (GNOME shortcuts)
design/    morten.js: the sprite, drawn in code
tools/     make_sprites.js, make_sounds.py, previews
assets/    generated sprites and sounds
```

## License

MIT
