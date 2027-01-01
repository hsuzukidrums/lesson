# 予約・アップ係（AIを使わない自動投稿）

鈴木さんのOKが出た投稿を、決めた時刻に1回だけ出す仕組みです。GitHub Actions が10分おきに動きます（`.github/workflows/post-queue.yml`）。
Claude は「OKが出た時に予約を1件置く」だけで、時刻に起きて投稿する必要がなくなります（利用枠の節約）。

## 対応しているSNS
| SNS | 種類（kind） | 使う鍵 |
|---|---|---|
| インスタ | reel（通常リール）/ trial（トライアル、手動切り替え）/ story / image | META_PAGE_TOKEN + Dropbox |
| Facebookページ | video / text / photo | META_PAGE_TOKEN + Dropbox |
| Threads | text / image / video（reply で返信も） | THREADS_TOKEN + Dropbox |
| 本人X | text / video / image（reply で返信も。text は `reply_to` に投稿の番号を書くと、前の投稿への返信になる） | SUZUKI_X_*（+ 動画は Dropbox） |

まだ対応していないもの: YouTube（公式の仕組みは審査前だと非公開でしか上がらない）、TikTok（審査前は自分だけ見える投稿になる）、ビリビリ（公式の投稿の仕組みがない）。Facebookの**個人ページへのシェア**も公式の仕組みでは不可。

## 予約の置き方（各スレッドのClaude向け）
1. 動画・画像は Dropbox に置く（いまの `/sns_queue/` でよい）。**ファイルは消さない・動かさない**（この係も読むだけ）。
2. 鈴木さんのOKを取る（**OK前に置かない**。`ok` にOKの日付やメッセージidを書く。空だと置けない）。
3. `python3 tools/post/add.py ...` で1件置く（例は add.py の先頭）。決まりに合わなければ置かずに理由を表示。
4. GitHub に保存（main に入れる）。保存した時点で点検が走り、時刻になったら出る。
5. 結果は `post-queue/done/` の同じファイルに `result`（投稿のリンク、または失敗の理由）が書き足される。

1件のJSON:
```json
{"platform": "instagram", "kind": "reel", "at": "2026-12-16T10:00",
 "caption": "[Live Archive] ...", "media": "/sns_queue/1216_xxx.mp4",
 "ok": "鈴木さんOK 2026-12-15 cmsg_..."}
```
- `at` は日本時間。10分おきに見るので、出るのは予定の0〜15分後くらい（GitHubの混み具合で遅れることがある）。
- 予定から6時間以上たったものは自動では出さず「見送り」にする（古い告知が急に出るのを防ぐ）。
- 失敗しても**自動で出し直さない**（二重投稿を防ぐ）。done/ に理由が残り、GitHubからメールが届く。

## 機械で確かめている決まり（`rules.py`）
- OKの記録があること
- インスタは英語だけ（日本語の文字が1つでもあれば出さない）
- Threads にリンクを載せない
- 本人Xは280文字以内、ライブ告知（`announce`）は朝8時台だけ（12/21から。前は昼12時台）
- @ でのタグ付けをしない
- 表記: 山田晃道（晃路×）、Koji×、池戸祐太、渡邊修二、Electric BeBoplicity Band (EBBB)
決まりが増えたら rules.py に足す。

## 鍵（一度だけ）
GitHub の Settings > Secrets and variables > Actions に登録。値はどこにも表示しない。
- `META_PAGE_TOKEN`: Facebookページのトークン（期限なしのもの）。Metaの開発者向けアプリ（開発モードのまま・無料）で作る
- `THREADS_TOKEN`: Threads のトークン（60日。係が週1回自動で更新し、Dropbox の `/post-bot/threads_token.json` に保存し直す）
- `DROPBOX_REFRESH_TOKEN`: Dropbox のアプリ hsuzuki-post-bot（無料、2026/12/15作成。読む・Threadsの鍵の保存だけ）
鍵がまだないSNSの予約は、出さずに置いたまま待つ。

## 試し方
- Actions の手動実行は、枝を選んでもプログラムは main になります。枝の試しはこれまでどおり push で。
- 点検だけ: Actions の「予約・アップ係」→ Run workflow → mode = check
- 出す予定の表示だけ: mode = dry-run
- 手元で: `python3 tools/post/run.py --check`

## Dropboxの容量（無料枠のまま使う）
投稿が済んだら、その動画・画像を Dropbox から自動で消します（鈴木さんの希望、2026/12/15）。
- 消すのは `/sns_queue/` と `/post-queue/` の中の、**投稿用に作った写しだけ**。大元の録画・ライブ素材はこの2つに置かない。
- 同じファイルを使う予約が他のSNSにまだ残っている間は消さない（全部出し終わってから消す）。
- 投稿に失敗したものは消さない。残したいものは予約に `"keep": true` を付ける。
- 消したものは Dropbox の「削除済みファイル」に30日残るので、その間は戻せる（容量には数えられない）。

## 二重投稿の防止（台帳）
- 出す前に Dropbox の `/post-bot/posted.json` に「出し始めた」と書き、台帳に同じ名前があれば出さない（記録の保存に失敗しても二度は出ない）。台帳が読めないときは出さずに次の回を待つ。60日より古い記録は自動で落とす。
- 失敗した予約・途中で止まった予約を出し直すときは、**別のファイル名で置き直す**（同じ名前だと台帳にあるので出ない）。途中で止まった記録が見つかったときは、ワークフローが赤くなるので、SNSで出たかを確かめる。

## FB・Threads 1日3本（fb_sync.py）
- 予定表は Dropbox `/post-bot/fb_plan.json`（9:00/12:00/19:00。12/18に切り替え。gitには置かない）。新しい枠は、Dropbox `/sns_queue/fb_plan_add/<日付>_<HHMM>_<yt>.json`（1枠1ファイル：date,time,yt,title,text,ok）を置くと取り込む。ok は「鈴木さんが何にOKしたか」の記録（メッセージidなど）が必須で、無いファイルは取り込まない。取り込んだら `/sns_queue/fb_plan_add_done/` に移す。予定表が読めない・空のときは何も作らず赤くして止まる。
- 10分おきに、動画が `/sns_queue/fb/<yt>.mp4|.mov` に届いた分のFacebook投稿と、静止画 `/sns_queue/threads_<yt>.jpg` を使うThreads投稿を items に作る。静止画がなければ動画の40%の所から作る。
- 前にFacebookで予約済み（fb_video あり）・Threadsで出し済み（threads あり）の分は作らない。
- 個人ページへのシェア用に `post-queue/fb_share.json`（reel_url と shared）を作る。シェアは拡張機能がする。
- 作るかどうかは `post-queue/fb_sync.json` の facebook / threads で切り替える。Claudeの定期実行から外した日に true にする（両方で作ると二重になる）。Threads は鍵（THREADS_TOKEN）が入ってから true にする。
- 時刻が過ぎた枠は作らない。見るのは48時間以内の枠だけ。静止画づくりは1回2本まで、失敗した枠はその日はもう試さない。
- 出た分の印（fb_video / threads）は、反映後はこの仕組みだけが予定表に付ける。
- 切り替えは12/18に済み。git の post-queue/fb_threads.json は削除した（もう使わない）。
- `/sns_queue/fb/<yt>` に置くのは、YouTubeショートで鈴木さんのOKが出た版と同じ編集の写しだけ（置く側の動画編集スレッドが守る。この仕組みは区別できない）。

## インスタのストーリー（story.py）
- 毎日19:07、https://hsuzukidrums.github.io/lesson/story/d1〜d4.jpg を4日でくり返す（12/11=d1）。リンクスタンプはAPIで付けられないので画像だけ。
- 毎朝の告知係と10分おきの予約係の回で、その日の分がなければ置く（19:37を過ぎたら置かない）。
- 切り替え：インスタ担当が自分の19:07の定期実行を止めた日に、post-queue/fb_sync.json の story を true にする（両方で出すと二重）。
- 画像を差し替えるときは、先に鈴木さんのOKを取る（差し替えると確認なしで出るため）。インスタは英語だけ。
- media に書けるURLは https://hsuzukidrums.github.io/lesson/ のものだけ（rules.py と media.py で止める）。

## ThreadsをWindsorから公式のしくみへ移す手順（切り替え前の準備）

1. `THREADS_TOKEN` を入れる → `post-queue` を mode=threads-check で手で1回（投稿しない）。
2. その日の最後の枠（19:00）が出たあと、Claudeの定期実行が先に出した枠の印を Dropbox `/sns_queue/fb_plan_add/` に置く：`{"date","time","yt","threads_done":"<投稿id>"}`。次の定期実行のあと（dry-run は印を取り込まないので、置いた直後は「出る」と表示される）に dry-run して、その枠がThreadsで出ないことを確かめる。
3. `post-queue/fb_sync.json` の threads を true にし、同時に定期実行の文面からThreadsの投稿を外す（個人ページのシェアは残す）。次の9:00より前に。

## 本人Xの告知のOKを動画編集アプリで受ける（tools/announce/appok.py）
- 12時以降、明日の下書きを Dropbox `/post-bot/ok/x_announce.json` に置く（state: wait＝OK待ち／queued＝予約済み／none＝告知なし／ng＝点検に合わない）。
- アプリはOKで `/post-bot/ok/x_announce_ok.json` に `{"day","sha","ok_at"}` を書く（本文を直したときは `text` も）。sha が画面の下書きと同じときだけ予約に入る。
- 押せるのは当日8:50まで。8:17を過ぎたOKは、10分後（早くても8:47、遅くても8:59）に出る。
- 使ったOKは `post-queue/x_ok_used.json` に残す。予約を消して取り消したら、同じOKでは入り直さない（もう一度押せば入る）。

## 予約の表（table.py）
- 見張り（watch.py）が6時間ごとに `post-queue/yoyaku_hyo.md` を作り直す。日付×出す先の30日分。
- 3日先までのYouTubeの枠に、FB・Threads か TikTok が入っていない（FB・Threadsは同じ動画の番号かまで見る）、またはOK済みなのに予約前のままなら `alerts.md` に知らせる。一覧が読めないときは「入っていない」と言わず「確かめられません」と書く。
- OK済みで予約前の分は `post-queue/ok_pending.json` に `{"col": "ig22", "date": "2027-01-07"}` の形で足すと「前」と出る。
