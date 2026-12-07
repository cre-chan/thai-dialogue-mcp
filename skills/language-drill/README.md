# 言語ドリル

タイ語の短い会話音声を聴き、問題に答えて練習できます。導入と接続の管理もAIに任せられます。

## SKILLを入れる

1. [言語ドリルSKILLのZIP](download/language-drill-skills.zip?raw=1)をダウンロードし、展開します。
2. `Install.applescript` をダブルクリックし、スクリプトエディタの実行（▶）を押します。
3. 展開した `language-drill-skills` フォルダを選び、「インストール／更新」を押します。
4. ChatGPT/CodexのSKILL一覧で `language-drill-setup` を選びます。表示されなければアプリを再起動します。

ターミナルへのコマンド入力や、音声モデルの事前インストールは不要です。
同名のSKILLは更新し、バックアップは作成しません。他のSKILLやMCPの設定は変更しません。

## AIにセットアップを任せる

このMacで実行するチャットを開き、AIへこのMacのファイル操作とコマンド実行に必要なアクセスを許可します。
dotsからMacを使うときは、プロフィールのComputersでこのMacへのアクセスを許可してください。
`language-drill-setup` を選択して、次のように依頼します。

> このMacでタイ語の会話音声を作れるようにセットアップしてください。無料・ローカル実行を優先します。

利用したい場所も伝えてください。

| 使い方 | AIに伝えること | MCPの起動 |
|---|---|---|
| このMacで実行するChatGPT/Codexから使う | 「このMacのチャットで使います」 | クライアントがstdioで起動。Tunnelは不要 |
| クラウドのチャットからこのMacの音声モデルを使う | 「クラウドからこのMacのMCPを呼びます」 | Tunnel Clientがstdioで起動 |

AIが既存の接続・モデルを確認し、不足するものを導入します。秘密のキーはAIが開いたローカルの
入力先へ自分で貼り付けて保存します。アカウントへのログインや画面での認証も本人が行います。
キーをチャットへ貼る必要はありません。Macに入れたSKILLはそのMacで使用します。

## 導入できたか確かめる

AIに次のように依頼してください。

> list_tts_providersを実行した後、Wayuで約20秒の会話音声を作ってください。

方式一覧が返ること、実測10〜30秒の音声が生成されること、画面で再生できることを順に確認します。
一覧だけ返った場合は音声生成は未確認です。音声ファイルだけできて再生できない場合は、表示の確認が残っています。

## 学習と接続管理

- `language-drill-practice`：「初級のカフェの聞き取り問題を出して。答えは解答後に見せて」
- `language-drill-manage-connection`：「接続状態だけ確認して」「接続を止めて」「キーを更新して」
- `language-drill-setup`：「このMacでセットアップして」

## 更新・削除

更新は新しいZIPを取得し、同じ `Install.applescript` を実行します。MCP設定やキーはそのままで、
3つのSKILLを置き換えます。旧SKILLのバックアップは作りません。

削除はFinderの「移動 → フォルダへ移動」で `~/.agents/skills/` を開き、次の3フォルダだけを
ゴミ箱へ移します。ChatGPT/CodexでSKILLを再読み込みしてください。

- `language-drill-practice`
- `language-drill-setup`
- `language-drill-manage-connection`

SKILLだけの削除ではMCP・トンネル・キー・モデル・生成音声は残ります。
すべて撤去したい場合は、削除前に `language-drill-manage-connection` へ「完全に撤去して」と依頼してください。
AIが共有の有無を確認し、キーの発行元での失効とローカルファイルの削除を分けて案内します。
