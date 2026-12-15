"""動画編集アプリの窓。画面は裏で動くサーバー（server.py）が出し、この窓はそれを表示するだけ。
窓を閉じても、サーバーと作業（書き出し・中国語版づくり）は止まらない。"""
import sys
import time
import traceback

URL = "http://127.0.0.1:8765/"

if __name__ == "__main__":
    print(time.strftime("%H:%M:%S"), "窓を開きます", flush=True)
    try:
        import webview
        webview.create_window("動画編集", URL, width=1320, height=900, min_size=(900, 600), text_select=True)
        webview.start()
        print(time.strftime("%H:%M:%S"), "窓が閉じられました", flush=True)
    except Exception:
        traceback.print_exc()
        sys.exit(1)
