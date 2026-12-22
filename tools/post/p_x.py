"""本人X への投稿。鍵と署名は tools/x/ の今の仕組み（SUZUKI_X_*）をそのまま使う。"""
import os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "x"))
import post_suzuki_x as base  # noqa: E402


def post(it):
    text = it["text"]
    if it["kind"] == "text":
        tid = base.post(text)
    else:
        import media
        with tempfile.TemporaryDirectory() as d:
            path = media.download(it["media"], os.path.join(d, "video.mp4"))
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools/x/post_suzuki_x_video.py"), "--post", path, text],
                               capture_output=True, text=True, timeout=1200)  # 固まっても20分で止める
            print(r.stdout, r.stderr)
            if r.returncode != 0:
                raise RuntimeError("X への動画投稿に失敗: " + (r.stderr or r.stdout)[-400:])
            tid = r.stdout.strip().splitlines()[-1]
    out = {"id": tid, "url": f"https://x.com/hsuzukidrums/status/{tid}"}
    if it.get("reply"):  # リンクは本文に入れず返信に置く決まり
        out["reply_id"] = base.post(it["reply"], reply_to=tid)
    return out
