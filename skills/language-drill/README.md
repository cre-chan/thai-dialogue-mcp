# 言語ドリル

タイ語の短い会話音声を聴き、問題に答えて練習できます。導入と接続の管理もAIに任せられます。

## SKILLを入れる

クラウド上のChatGPT単体では、SKILLをMacへインストールできません。
現時点のセットアップには、Macのファイル操作・コマンド実行のローカル権限を許可したCodexまたはdotsが必要です。

1. このMacへのローカルアクセスを許可したCodexまたはdotsのチャットを開きます。
2. [言語ドリルSKILLのZIP](https://github.com/cre-chan/thai-dialogue-mcp/releases/latest/download/language-drill-skills.zip)のリンク先URLと、次の依頼文を送ります。

> このURLからSKILLのZIPを取得してください。同じリリースの `language-drill-skills.zip.sha256` と照合し、一致したら3つのSKILLをこのMacの `~/.agents/skills/` に導入してください。他のSKILLは変更せず、バックアップは不要です。必要な権限が不足している場合は、対象操作の権限をリクエストしてください。その後、同梱の `language-drill-setup` と参照資料を読み、既存環境を再利用してWayuのセットアップ・接続確認・約20秒の音声生成まで進めてください。無料・ローカル実行を優先し、必要な本人操作だけ案内してください。

特定の版を使う場合は、[リリース一覧](https://github.com/cre-chan/thai-dialogue-mcp/releases)でその版の `language-drill-skills.zip` を選びます。
初回リリースまでは[移行前のZIP](https://raw.githubusercontent.com/cre-chan/thai-dialogue-mcp/0efb38fb6e848e63684c79a9a80792be7054d2bd/skills/language-drill/download/language-drill-skills.zip)を使えます。
旧版のURLを渡す場合は、次の一文も添えてください。

> 移行前のZIPにはチェックサムファイルがないため、SHA-256を `42a39ac29c38116abd7b881a7339cba53a3a9ca8dc6489f7cd24a636070a39ed` と照合し、新規導入ではZIPのURLと同じコミットのMCP本体を使ってください。

AIから対象操作の権限要求が出たら、内容を確認して承認してください。
Macで実行する機能がないチャットでは、権限要求だけでMacを操作できるようにはなりません。
SKILLやMCPの読み込みに再起動が必要な場合は、AIの案内に従ってください。

ターミナルへのコマンド入力や、音声モデルの事前インストールは不要です。
SKILLの配置はZIP内の3つだけを対象とし、MCPの設定は続くセットアップで扱います。

## AIにセットアップを任せる

上の依頼に続けて、AIが同梱の `language-drill-setup` と参照資料に従ってセットアップを進めます。
dotsからMacを使うときは、プロフィールのComputersでこのMacへのアクセスを許可してください。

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
一覧だけ返った場合は音声生成は未確認です。音声生成の成功だけでは再生は未確認です。
通常はMacにWAV・台本JSONを保存しません。カードまたは音声プレーヤーの再生ボタンで聞き取れるか確認します。
Dotで表示されない場合は、同じMCPを利用できる通常のChatGPTアプリでも確認できます。

## 学習と接続管理

- `language-drill-practice`：「初級のカフェの聞き取り問題を出して。答えは解答後に見せて」
- `language-drill-manage-connection`：「接続状態だけ確認して」「接続を止めて」「キーを更新して」
- `language-drill-setup`：「このMacでセットアップして」

## 更新・削除

更新は新しいZIPのURLをAIへ渡し「このURLのZIPを同じリリースのSHA-256と照合してから3つのSKILLを更新して。必要な権限はリクエストして。バックアップは不要」と依頼します。
MCP設定やキーは変更せず、対象の3つのSKILLだけを置き換えます。

削除はFinderの「移動 → フォルダへ移動」で `~/.agents/skills/` を開き、次の3フォルダだけを
ゴミ箱へ移します。ChatGPT/CodexでSKILLを再読み込みしてください。

- `language-drill-practice`
- `language-drill-setup`
- `language-drill-manage-connection`

SKILLだけの削除ではMCP・トンネル・キー・モデル・生成音声は残ります。
すべて撤去したい場合は、削除前に `language-drill-manage-connection` へ「完全に撤去して」と依頼してください。
AIが共有の有無を確認し、キーの発行元での失効とローカルファイルの削除を分けて案内します。
