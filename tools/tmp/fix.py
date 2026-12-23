import glob, json, sys
sys.path.insert(0, "tools/post")
import p_meta
tok = p_meta.page_token()
norm = lambda s: (s or "").strip().replace("\r\n", "\n")
bad = 0
for e in json.load(open("tools/tmp/new.json")):
    old = json.load(open(glob.glob(f"post-queue/done/*facebook_{e['yt']}.json")[0]))
    vid = old["result"]["id"]
    try:
        cur = p_meta._call("GET", f"{p_meta.GRAPH}/{vid}", {"fields": "description", "access_token": tok}).get("description")
        if norm(cur) == norm(e["new_text"]):
            print(e["yt"], "もう直っている"); continue
        if norm(cur) != norm(old["text"]):
            added = [l for l in e["new_text"].split("\n") if l.strip() and l not in (cur or "").split("\n")]
            extra = [l for l in (cur or "").split("\n") if l.strip() and l not in old["text"].split("\n")]
            if e["yt"] != "q-5Vi7dqC7g" or added or extra:
                print(e["yt"], "今の文が記録と違うので触らない 足りない", added, "記録にない", extra); bad += 1; continue
        p_meta._call("POST", f"{p_meta.GRAPH}/{vid}", {"description": e["new_text"], "access_token": tok})
        now = p_meta._call("GET", f"{p_meta.GRAPH}/{vid}", {"fields": "description", "access_token": tok}).get("description")
        ok = norm(now) == norm(e["new_text"])
        bad += not ok
        print(e["yt"], "直した" if ok else "直っていない")
    except Exception as x:
        bad += 1
        print(e["yt"], "失敗", type(x).__name__, getattr(x, "code", ""))
print("問題", bad)
