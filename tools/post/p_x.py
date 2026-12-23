"""本人X への投稿。鍵と署名は tools/x/ の今の仕組み（SUZUKI_X_*）をそのまま使う。"""
import os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "tools", "x"))
import post_suzuki_x as base  # noqa: E402
from errors import NotSent, Rejected  # noqa: E402


def post(it):
    text = it["text"]
    if it["kind"] == "text":
        try:
            tid = base.post(text)
        except SystemExit as e:
            m = str(e)
            if m.startswith("長すぎ") or "鍵が未設定" in m:
                raise NotSent(m) from None
            if re.match(r"X API error 4\d\d", m):
                raise Rejected(m) from None
            raise RuntimeError(m) from None
    else:
        try:
            import media
            d = tempfile.TemporaryDirectory()
            path = media.download(it["media"], os.path.join(d.name, "video.mp4"))
        except Exception as e:  # noqa: BLE001
            raise NotSent(f"動画を取れない: {type(e).__name__}") from e
        with d:
            r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools/x/post_suzuki_x_video.py"), "--post", path, text],
                               capture_output=True, text=True, timeout=1200)  # 固まっても20分で止める
            print(r.stdout, r.stderr)
            if r.returncode != 0:
                msg = "X への動画投稿に失敗: " + (r.stderr or r.stdout)[-400:]
                if re.search(r"^REJECTED$", r.stderr, re.M):
                    raise Rejected(msg)
                if re.search(r"^NOTSENT$", r.stderr, re.M):
                    raise NotSent(msg)
                raise RuntimeError(msg)
            tid = r.stdout.strip().splitlines()[-1]
    out = {"id": tid, "url": f"https://x.com/hsuzukidrums/status/{tid}"}
    if it.get("reply"):  # リンクは本文に入れず返信に置く決まり
        try:
            out["reply_id"] = base.post(it["reply"], reply_to=tid)
        except (Exception, SystemExit) as e:  # 本体は出ている
            out["reply_error"] = str(e)[:200]
    return out
