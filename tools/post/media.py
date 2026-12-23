"""Dropbox から動画・画像を取り出す（投稿の時だけ。ファイルは消さない・動かさない）。
鍵: DROPBOX_APP_KEY / DROPBOX_REFRESH_TOKEN（アプリ hsuzuki-post-bot、PKCEで発行したのでシークレット不要。値は表示しない）。"""
import json, os, urllib.parse, urllib.request

_tok = None


def _token():
    global _tok
    if _tok:
        return _tok
    q = {"grant_type": "refresh_token", "refresh_token": os.environ["DROPBOX_REFRESH_TOKEN"],
         "client_id": os.environ.get("DROPBOX_APP_KEY") or "e5zib2kee4qtuj2"}
    if os.environ.get("DROPBOX_APP_SECRET"):
        q["client_secret"] = os.environ["DROPBOX_APP_SECRET"]
    data = urllib.parse.urlencode(q).encode()
    with urllib.request.urlopen("https://api.dropboxapi.com/oauth2/token", data, timeout=60) as r:
        _tok = json.load(r)["access_token"]
    return _tok


def _rpc(endpoint, args):
    req = urllib.request.Request("https://api.dropboxapi.com/2/" + endpoint, json.dumps(args).encode(),
                                 {"Authorization": "Bearer " + _token(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


PUBLIC = "https://hsuzukidrums.github.io/lesson/"  # media に書けるURLはここだけ


def temp_link(path):
    """4時間だけ使える直リンク（SNS側がこのURLから取りにくる）。公開のURLならそのまま使う。"""
    if path.startswith("https://"):
        if not path.startswith(PUBLIC):
            raise ValueError("公開のURLは https://hsuzukidrums.github.io/lesson/ のものだけ使える")
        return path
    return _rpc("files/get_temporary_link", {"path": path})["link"]


def exists(path):
    if path.startswith("https://"):  # 公開のURL（ホームページの画像など）
        if not path.startswith(PUBLIC):
            return False
        try:
            urllib.request.urlopen(urllib.request.Request(path, method="HEAD"), timeout=30); return True
        except Exception:  # noqa: BLE001
            return False
    # 「ない」は 409（not_found）だけ。401・429・500 などは「確かめられない」として例外にする
    try:
        _rpc("files/get_metadata", {"path": path}); return True
    except urllib.error.HTTPError as e:
        if e.code == 409 and "not_found" in e.read().decode("utf-8", "replace"):
            return False
        raise


# 投稿のために作った写しの置き場だけ。大元の録画・ライブ素材はここに置かない決まり
DELETABLE = ("/sns_queue/", "/post-queue/")


def delete_after_use(path):
    """使い終わった投稿用の写しを消す（Dropboxの「削除済み」に移るので30日は戻せる。容量は空く）。"""
    if not path.startswith(DELETABLE):
        return False
    _rpc("files/delete_v2", {"path": path})
    return True


def download(path, dest):
    req = urllib.request.Request("https://content.dropboxapi.com/2/files/download", b"",
                                 {"Authorization": "Bearer " + _token(),
                                  "Dropbox-API-Arg": json.dumps({"path": path}, ensure_ascii=True)})
    with urllib.request.urlopen(req, timeout=600) as r, open(dest, "wb") as f:
        while True:
            c = r.read(1 << 20)
            if not c:
                break
            f.write(c)
    return dest


def space_ratio():
    """Dropboxの使用の割合（0〜1）。"""
    req = urllib.request.Request("https://api.dropboxapi.com/2/users/get_space_usage", b"null",
                                 {"Authorization": "Bearer " + _token(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.load(r)
    return j["used"] / j["allocation"]["allocated"]


def read_json(path):
    """ない（409 not_found）ときだけ None。読めないときは例外（「ない」とみなさない）。"""
    try:
        req = urllib.request.Request("https://content.dropboxapi.com/2/files/download", b"",
                                     {"Authorization": "Bearer " + _token(), "Dropbox-API-Arg": json.dumps({"path": path})})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 409 and "not_found" in e.read().decode("utf-8", "replace"):
            return None
        raise


def read_ledger(path):
    """二重投稿防止の台帳を読む。ファイルがない（409）ときだけ空。ほかのエラーは例外にする（空とみなさない）。"""
    req = urllib.request.Request("https://content.dropboxapi.com/2/files/download", b"",
                                 {"Authorization": "Bearer " + _token(), "Dropbox-API-Arg": json.dumps({"path": path})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 409 and "not_found" in e.read().decode("utf-8", "replace"):
            return {}
        raise


def write_json(path, obj):
    req = urllib.request.Request("https://content.dropboxapi.com/2/files/upload", json.dumps(obj).encode(),
                                 {"Authorization": "Bearer " + _token(), "Content-Type": "application/octet-stream",
                                  "Dropbox-API-Arg": json.dumps({"path": path, "mode": "overwrite", "mute": True})})
    urllib.request.urlopen(req, timeout=60).read()


import urllib.error  # noqa: E402


def upload(path, data):
    req = urllib.request.Request("https://content.dropboxapi.com/2/files/upload", data,
                                 {"Authorization": "Bearer " + _token(), "Content-Type": "application/octet-stream",
                                  "Dropbox-API-Arg": json.dumps({"path": path, "mode": "overwrite", "mute": True})})
    urllib.request.urlopen(req, timeout=120).read()
