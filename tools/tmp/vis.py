import sys
sys.path.insert(0, "tools/post")
import run, visible
t = run.now()
print("RES", len(visible.recent(run.DONE, t, run.parse_at)), visible.check(run.DONE, t, run.parse_at), visible.readable(visible.PAGE + "/videos/1018255860973099/"))
