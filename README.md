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

## Getting started

Takes about 5 minutes. You need [Claude Code](https://claude.com/claude-code) installed.
[Herdr](#do-i-need-herdr) is optional.

### macOS (Apple Silicon or Intel)

1. Install the tools, if you don't have them:
   ```sh
   xcode-select --install          # git
   brew install python@3.12        # Python (https://brew.sh for Homebrew)
   ```
2. Download and install Morten:
   ```sh
   git clone https://github.com/jonagull/morten.git ~/code/morten
   cd ~/code/morten
   ./install.sh
   ```
3. Open **System Settings → Privacy & Security** and turn these on for your terminal app
   (Terminal, iTerm, Ghostty…, or Herdr if you run it from there):
   - **Input Monitoring:** typing along, and the global shortcuts
   - **Microphone:** voice replies
   - **Screen Recording:** the screenshot tool
4. Restart him so the permissions take effect:
   ```sh
   morten restart
   ```

Shortcuts on a Mac: **Ctrl+Option+M** opens the panel, **Ctrl+Option+R** starts a voice reply.

### Linux (X11)

Tested on Pop!_OS 22.04 / GNOME. Wayland is not supported.

1. Install the tools:
   ```sh
   sudo apt install git python3-venv libxcb-cursor0 pulseaudio-utils
   ```
2. Download and install Morten:
   ```sh
   git clone https://github.com/jonagull/morten.git ~/code/morten
   cd ~/code/morten
   ./install.sh
   ```

Shortcuts: **Ctrl+Alt+M** opens the panel, **Ctrl+Alt+R** starts a voice reply.

### Windows 10 / 11

1. Install the tools, if you don't have them:
   ```powershell
   winget install Git.Git Python.Python.3.12
   ```
2. Download and install Morten (in a new terminal, so `git` and Python are on your PATH):
   ```powershell
   git clone https://github.com/jonagull/morten.git $HOME\code\morten
   cd $HOME\code\morten
   powershell -ExecutionPolicy Bypass -File .\install.ps1
   ```

Shortcuts: **Ctrl+Alt+M** opens the panel, **Ctrl+Alt+R** starts a voice reply. On keyboards where
AltGr is Ctrl+Alt (Norwegian, German, …), AltGr+M opens it too; pick another key in Settings if that bites.

Claude Code runs hooks through Git Bash on Windows, so the hooks call the `.venv` Python directly.
The hook reaches Morten over a named pipe instead of a socket, and each call takes ~200 ms (Python starts slower on Windows).

### What the installer does

1. makes a Python environment in `.venv` and installs the packages (Python 3.9+, it picks 3.12/3.13 when it can),
2. adds Morten's hooks (and a silent status line, if you don't have one) to `~/.claude/settings.json`,
   merging with what's there and writing a backup first,
3. adds the `morten` command (a link in `~/.local/bin`, or Homebrew's `bin` on a Mac; `morten.cmd` in `~\.local\bin` on Windows),
4. sets him to start at login (a shortcut in the Startup folder on Windows) and starts him now. He appears in the bottom-right corner.

Claude Code sessions that were already open pick up the hooks after you restart them.

### Updating

```sh
morten update
```

It pulls the latest version from GitHub, updates the packages and hooks, restarts him and lists what changed.

### Troubleshooting

| Problem | Fix |
|---|---|
| `morten: command not found` | The installer printed a line to add `~/.local/bin` to your PATH. Add it to `~/.zshrc` (Mac) or `~/.bashrc`, then open a new terminal. Or run `~/code/morten/bin/morten`. |
| He doesn't react to Claude | Restart your Claude Code sessions (hooks load at startup). Run `/hooks` in Claude to check they're there, or `morten setup` to add them again. |
| No typing / shortcuts / screenshots on a Mac | The permissions in step 3 aren't on for the app you started him from. Turn them on, then `morten restart`. |
| `morten update` says it couldn't update | Your copy has local changes. To match GitHub exactly: `cd ~/code/morten && git fetch && git reset --hard origin/main && ./install.sh` |
| Anything else | `morten logs` shows what went wrong. |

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

Log: `~/.morten/morten.log` (macOS and Windows) or `/tmp/morten-$USER.log` (Linux).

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
Without Herdr, opening an agent shows its conversation from the transcript instead of the live chat.

### Claude desktop app

Sessions in the Claude desktop app (the Code tab) run the same hooks, so Morten reacts to them too. The panel shows
them under their session title, and **Open in Claude** (or `o`) jumps to that session in the app
(`claude://code/continue?session=…`, looked up in `~/.claude/sessions/`). Reply there; the panel can only send replies
through Herdr. When a session is in both, Settings → *Open sessions in* picks Claude or Herdr.

## Privacy

- Keyboard: only the *time* of each key press is used, never which key.
- Mouse wheel: only the scroll direction is used, never where or what you scroll. On macOS the key is also
  compared against Morten's two shortcuts, then dropped; it is never stored or logged.
- Voice is transcribed locally (faster-whisper `base.en`); no audio leaves your machine.
- Hooks send Morten (over a local socket, or a named pipe on Windows) only the event name, session id, transcript path,
  Herdr terminal id and, for permission prompts, the prompt text.

## Layout

```
install.ps1, bin/morten.ps1: the Windows installer and CLI
bin/       morten (the CLI), morten-setup (hooks + autostart), pet-notify (Claude hook),
           pet-status (plan limits), pet-sound
pet/       app.py (the dog), inbox.py (panel), vim.py, snip.py, toast.py,
           machines.py, usage.py, keys.py (shortcuts), plat.py (macOS / Linux / Windows differences)
design/    morten.js: the sprite, drawn in code
tools/     make_sprites.js, make_sounds.py, previews
assets/    generated sprites and sounds
```

## License

MIT
