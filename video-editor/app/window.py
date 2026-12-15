"""動画編集アプリの窓。画面は裏で動くサーバー（server.py）が出し、この窓はそれを表示するだけ。
窓を閉じても、サーバーと作業（書き出し・中国語版づくり）は止まらない。"""
import os
import subprocess
import sys
import time
import traceback
import urllib.request

URL = "http://127.0.0.1:8765/"
HERE = os.path.dirname(os.path.abspath(__file__))


def server_up():
    try:
        urllib.request.urlopen(URL + "api/env", timeout=1)
        return True
    except Exception:
        return False


def ensure_server():
    """サーバーが止まっていたら、裏で起動し直す（窓とは別に動き続ける）"""
    if server_up():
        return
    env = dict(os.environ, VE_NO_BROWSER="1")
    subprocess.Popen([sys.executable, os.path.join(HERE, "server.py")], env=env, start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr)
    for _ in range(40):
        if server_up():
            return
        time.sleep(0.5)

if __name__ == "__main__":
    print(time.strftime("%H:%M:%S"), "窓を開きます", flush=True)
    try:
        ensure_server()
        import threading

        def keep():  # サーバーが止まっても、窓が開いている間は自動で起動し直す
            while True:
                time.sleep(5)
                try:
                    ensure_server()
                except Exception:
                    traceback.print_exc()
        threading.Thread(target=keep, daemon=True).start()
        import webview
        webview.create_window("動画編集", URL, width=1320, height=900, min_size=(900, 600), text_select=True)
        webview.start()
        print(time.strftime("%H:%M:%S"), "窓が閉じられました", flush=True)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
