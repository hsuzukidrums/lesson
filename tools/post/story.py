#!/usr/bin/env python3
"""インスタのストーリー（毎日19:07）の投稿を作る。過去のリールをそのまま動画で出す（12/20から）。
予定は tools/post/story_plan.json（日付→元リールの media_id）。予定のない日は作らない。

元のリールの動画は、Dropbox /sns_queue/story/ に置いたファイル（media）で出す。reel_id の形は、インスタの配信用URLが受け付けられなかったので使わない。音も映像も元のまま、文字なし。
鈴木さんの指示でインスタ担当から引き継ぎ（12/17）。毎朝の告知係の実行で、その日の分を items に置く。
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
JST = dt.timezone(dt.timedelta(hours=9))


def missed(now, d, why):
    """18:30を過ぎても作れないときは、1日1回だけ知らせる。"""
    print(f"{d}：{why}。作らない")
    if now.time() < dt.time(18, 30) or "--dry-run" in sys.argv:
        return
    try:  # わざと休む日は知らせない
        if str(d) in json.loads((ROOT / "post-queue" / "skip_days.json").read_text()):
            return
    except (OSError, ValueError):
        pass
    mark = f"ストーリー {d}："
    ap = ROOT / "post-queue" / "alerts.md"
    if not ap.exists() or mark not in ap.read_text(encoding="utf-8"):
        with open(ap, "a", encoding="utf-8") as f:
            f.write(f"- {now:%m/%d %H:%M} {mark}今日のストーリーを作れていません（{why}）\n")


def main():
    flags = ROOT / "post-queue" / "fb_sync.json"
    if not (flags.exists() and json.loads(flags.read_text()).get("story")):
        print("ストーリーは作らない（post-queue/fb_sync.json の story が true でない）"); return
    now = dt.datetime.now(JST)
    d = now.date()
    if now.time() > dt.time(19, 37):
        print("今日の19:07を30分過ぎたので作らない"); return
    plan = json.loads((ROOT / "tools" / "post" / "story_plan.json").read_text()).get(str(d))
    if not plan:  # 予定がない日は知らせない（ストーリーの再利用は12/27で終わり。2026-12-25 鈴木さん）
        print(f"{d}：予定がない。作らない"); return
    if not plan.get("ok"):
        missed(now, d, "鈴木さんのOKの記録がない"); return
    if plan.get("media") and not plan.get("checked"):  # 置いた元ファイルが、OKのリールと同じ編集か確かめた記録（checked）が要る
        missed(now, d, "元ファイルを確かめた記録がない"); return
    p = ROOT / "post-queue" / "items" / f"{d}_1907_instagram_story.json"
    if p.exists() or (ROOT / "post-queue" / "done" / p.name).exists():
        print(f"{p.name} はもうある"); return
    try:  # git の手元が古くても二重に作らない：Dropbox の台帳に名前があれば作らない
        sys.path.insert(0, str(ROOT / "tools" / "post"))
        import media
        if p.name in media.read_ledger("/post-bot/posted.json"):
            print(f"{p.name} は台帳にある（出し済み）。作らない"); return
    except Exception as e:  # noqa: BLE001  台帳が読めないときは作らない（次の回に任せる）
        missed(now, d, f"出した記録を読めない（{type(e).__name__}）"); return
    if "--dry-run" in sys.argv:
        print(f"（表示だけ）{p.name}（{plan['title']}）"); return
    p.write_text(json.dumps({"platform": "instagram", "kind": "story", "at": f"{d}T19:07",
                             **({"media": plan["media"]} if plan.get("media") else {"reel_id": plan["reel_id"]}),
                             "memo": plan["title"], **({} if plan.get("media") else {"keep": True}), "ok": plan["ok"]}, ensure_ascii=False, indent=1) + "\n")
    print(f"作成 {p.name}（{plan['title']}）")


if __name__ == "__main__":
    main()
