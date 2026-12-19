# Morten

A pixel Jack Russell Terrier that lives on your desktop and keeps an eye on your
Claude Code agents.

- He types along with you: two big keys, one paw down, one paw up, swapping on every keypress.
  Type very fast and he overheats (red **!!**, steam).
- Bouncing dots while Claude is working, a hop and a soft chime when it's done,
  a red **!** when it needs you.
- His eyes follow your mouse.
- Scroll anywhere and he rolls a little mouse wheel, looking up or down (scroll hard and he gets dizzy).
- Rub the cursor back and forth over him to pet him (hearts). Drag him and his legs dangle.
- A failed tool call or turn gets a sad face and a red X.
- Click him (or press **Ctrl+Alt+M**) for the agents panel:
  - every agent, grouped: Needs you / Done (unread, blue dot) / Running / Recent
  - running agents show the prompt they're working on, what they're doing right now, and for how long;
    hover a row for the full prompt (search finds prompts too), and stop one with ■ or `x`
  - open one to see the chat as Claude Code shows it, live
  - reply by typing (Enter sends, Shift+Enter for a new line; optional Vim keys) or by voice (local Whisper, live text)
  - arrow up in the reply box walks back through your earlier prompts to that agent, like in Claude Code
  - type `/` for Claude Code's commands and every skill the agent can use (yours, the project's, plugins')
  - attach screenshots (press `s`, drag an area)
  - rename agents, start new ones
  - CPU / GPU / RAM / power / heat for this PC and connected machines
  - token usage for the last 24 hours

## Requirements

- **macOS** (Apple Silicon or Intel) or **Linux with X11** (tested on Pop!_OS 22.04 / GNOME). Wayland is not supported.
- Python 3.9+.
- Linux only: `parec` / `paplay` (PulseAudio or PipeWire) and `libxcb-cursor0`.
- [Claude Code](https://claude.com/claude-code).
- Optional: [Herdr](#do-i-need-herdr) for the agents panel, replies, rename and new agents.

## Install

```sh
git clone https://github.com/jonagull/morten.git ~/code/morten
cd ~/code/morten
./install.sh
```

That's it: he appears in the bottom-right corner. The installer:

1. makes a Python environment in `.venv` and installs the packages,
2. adds Morten's hooks (and a silent status line, if you don't have one) to `~/.claude/settings.json`,
   merging with what's there and writing a backup first,
3. adds the `morten` command (a link in `~/.local/bin`, or Homebrew's `bin` on a Mac),
4. sets him to start at login and starts him now.

Claude Code sessions that were already open pick up the hooks after a restart.

On macOS, allow these for your terminal in System Settings → Privacy & Security, then run `morten restart`:

- **Input Monitoring:** typing along, and the global shortcuts
- **Microphone:** voice replies
- **Screen Recording:** the screenshot tool

## Commands

| Command | |
|---|---|
| `morten` | start him |
| `morten stop` | stop him |
| `morten restart` | restart him |
| `morten status` | is he running, which version |
| `morten update` | get the latest version from GitHub, update packages and hooks, restart |
| `morten logs` | show the end of his log |
| `morten setup` | re-add the Claude Code hooks and start-at-login |
| `morten uninstall` | remove the hooks, start-at-login and the `morten` command (the folder stays) |

Log: `~/.morten/morten.log` (macOS) or `/tmp/morten-$USER.log` (Linux).

The hook always exits 0 within ~20 ms, so it can never slow down or block Claude Code.

## Shortcuts

Global (set on first start, change them in Settings):

| Key | |
|---|---|
| Ctrl+Alt+M (Mac: Ctrl+Option+M) | open / close the panel |
| Ctrl+Alt+R (Mac: Ctrl+Option+R) | voice reply to the top agent |

Plan limits (5-hour / weekly bars) come from Claude Code's status line. `install.sh` sets
`bin/pet-status` as your status line if you don't have one; it prints nothing, so your status line stays empty.

In the panel press `?` for all keys (`j`/`k`, Enter, `/` search, `n` new agent, `R` rename,
Space record, `s` screenshot, `,` settings …).

## Do I need Herdr?

No. Morten works with plain Claude Code in any terminal. Herdr adds the agents panel.

| | Claude Code only | With Herdr |
|---|---|---|
| The dog, typing along, scroll / pet / drag | ✓ | ✓ |
| Working dots, done hop + chime, needs-you **!**, failure face | ✓ | ✓ |
| Finish toast, usage cards, plan limits, this PC's stats | ✓ | ✓ |
| Agents list, live chat view, replies (typed or voice), screenshots | | ✓ |
| Rename agents, start new ones, other machines' stats | | ✓ |

The panel reads and talks to agents through Herdr's `hc` CLI (`hc ls`, `hc read`, `hc send`, `hc put`).

## Privacy

- Keyboard: only the *time* of each key press is used, never which key.
- Mouse wheel: only the scroll direction is used, never where or what you scroll. On macOS the key is also
  compared against Morten's two shortcuts, then dropped; it is never stored or logged.
- Voice is transcribed locally (faster-whisper `base.en`); no audio leaves your machine.
- Hooks send Morten (over a local socket) only the event name, session id, transcript path,
  Herdr terminal id and, for permission prompts, the prompt text.

## Layout

```
bin/       morten (the CLI), morten-setup (hooks + autostart), pet-notify (Claude hook),
           pet-status (plan limits), pet-sound
pet/       app.py (the dog), inbox.py (panel), vim.py, snip.py, toast.py,
           machines.py, usage.py, keys.py (shortcuts), plat.py (macOS / Linux differences)
design/    morten.js: the sprite, drawn in code
tools/     make_sprites.js, make_sounds.py, previews
assets/    generated sprites and sounds
```

## License

MIT
