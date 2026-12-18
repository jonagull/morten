"""Render the agents panel (overview + a detail page) to PNGs, with sample data."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pet"))
from PyQt6.QtWidgets import QApplication
app = QApplication(sys.argv)
import inbox
inbox.herdr_where = lambda t: {"t12": "games / 1", "t13": "chat / 1"}.get(t, "")
inbox.last_reply = lambda p: p
inbox.summarize = lambda t: 'Jump bug fixed: player lands on moving platforms, 14/14 tests pass.\n- Decide whether to also fix the double-jump timing.'
import time
NOW = time.time() * 1000
inbox.herdr_agents = lambda: [
    {"terminal": "t12", "where": "games / 1", "status": "done", "turn": 7, "since": NOW - 60000, "title": "Fix moving-platform jump"},
    {"terminal": "t13", "where": "chat / 1", "status": "idle", "turn": 4, "since": NOW - 30000, "title": "Slack bot replies"},
    {"terminal": "t11", "where": "games / 2", "status": "working", "turn": 10, "since": NOW - 90000, "title": "Level editor export"},
    {"terminal": "t14", "where": "desktop creature / 1", "status": "working", "turn": 9, "since": NOW - 5000, "title": "Morten desktop pet"},
    {"terminal": "t16", "where": "discdawg / 1", "status": "done", "turn": 2, "since": NOW - 25 * 60000, "title": "Disc golf score sync"},
    {"terminal": "t17", "where": "survey / 1", "status": "done", "turn": 2, "since": NOW - 3 * 3600000, "title": "Survey export"},
    {"terminal": "t18", "where": "Billy / 1", "status": "done", "turn": 2, "since": NOW - 26 * 3600000, "title": "Invoice import"}]
p = inbox.InboxPanel()
p.add("alert", {"session_id": "b", "terminal": "t13", "message": "Claude needs your permission to use Bash"})
p.add("done", {"session_id": "a", "terminal": "t12", "transcript_path":
    "Fixed the jump bug: the player now lands on moving platforms. I traced it to the collision step running before the platform moved, so the player was always one frame behind and slid off.\n\n**What changed**\n- `player.ts:42` uses the platform's velocity\n- Added a test for landing on a moving platform\n\nTests pass (14/14).\n\nShould I also fix the double-jump timing?"})
p.agents = inbox.herdr_agents()
p.show(); p.stack.setCurrentIndex(0); p.render_overview(); app.processEvents()
p.grab().save(sys.argv[1])
import time as _t; _t.sleep(0.3); app.processEvents()
p.open_detail(p.items[0], "done")
p.reply.setPlainText("Yes, fix the double jump too. And while you're at it, check that wall jumps still work after the platform change, then run the whole test suite and tell me what failed if anything.")
app.processEvents(); p.grow_reply(); app.processEvents()
p.grab().save(sys.argv[2])
if len(sys.argv) > 3:   # recording look
    p.reply.clear(); p.recording = True; p.set_mic_look(True); p.sync_send()
    p.say("Listening… Send when done, or ■ to edit first.")
    app.processEvents(); p.grab().save(sys.argv[3])
if len(sys.argv) > 5:   # help page + conversation view (real transcript)
    import glob, os
    p.end_rec("") if p.recording else None
    p.show_help(); app.processEvents(); p.grab().save(sys.argv[4])
    p.on_escape()
    f = max(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), key=os.path.getmtime)
    p.current["transcript"] = f
    p.convo_btn.show(); p.set_view("convo"); app.processEvents(); p.grab().save(sys.argv[5])
    p.show_overview(); app.processEvents(); p.select(2); app.processEvents(); p.grab().save(sys.argv[1])
