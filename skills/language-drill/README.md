# 言語ドリル

タイ語の短い会話音声を聴き、問題に答えて練習できます。導入と接続の管理もAIに任せられます。

## SKILLを入れる

手元のパソコンにMCPとWayuを導入し、そのパソコンで音声を生成します。
ローカルのサーバーに導入する場合も手順は同じです。この手順では、どちらにもSecure MCP Tunnel経由で接続します。

1. 導入先でファイル操作とコマンド実行を許可したCodexまたはdotsのチャットを開きます。
2. [最新版のZIP](https://github.com/cre-chan/thai-dialogue-mcp/releases/latest/download/language-drill-skills.zip)のリンク先URLと、次の依頼文を送ります。
   特定の版を使う場合は、[リリース一覧](https://github.com/cre-chan/thai-dialogue-mcp/releases)からその版の `language-drill-skills.zip` のURLを選びます。

> このURLからZIPを取得し、同じリリースの `language-drill-skills.zip.sha256` と照合してください。ZIPのSHA-256が一致した場合だけ展開してください。
> 3つのSKILLを導入先の `~/.agents/skills/` に入れてください。他のSKILLは変更せず、バックアップは不要です。
> 同梱の `language-drill-setup` と参照資料を読み、既存環境を再利用してください。Wayuをローカルで実行し、ChatGPTからSecure MCP Tunnel経由で接続してください。
> 実際のチャットで `list_tts_providers` を呼び、約20秒の音声を生成してください。無料の方法を優先し、不足する権限は対象操作ごとにリクエストしてください。必要な本人操作だけ案内し、秘密情報は表示しないでください。

dotsではプロフィールのComputersで導入先へのアクセスを許可します。
権限の要求は対象操作を確認して承認し、再起動が必要な場合はAIの案内に従ってください。

ターミナルへのコマンド入力や、音声モデルの事前インストールは不要です。
SKILLの配置はZIP内の3つだけを対象とし、MCPの設定は続くセットアップで扱います。

## AIにセットアップを任せる

上の依頼に続けて、AIが同梱の `language-drill-setup` と参照資料に従ってセットアップを進めます。
AIが既存の接続・モデルを確認し、不足するものを導入します。秘密のキーはAIが開いたローカルの
入力先へ自分で貼り付けて保存します。アカウントへのログインや画面での認証も本人が行います。
キーをチャットへ貼る必要はありません。

## 導入できたか確かめる

方式一覧が返ること、実測10〜30秒の音声が生成されること、画面で再生できることを順に確認します。
一覧だけ返った場合は音声生成は未確認です。音声生成の成功だけでは再生は未確認です。
通常はWAV・台本JSONをファイルに保存しません。カードまたは音声プレーヤーの再生ボタンで聞き取れるか確認します。
Dotで表示されない場合は、同じMCPを利用できる通常のChatGPTアプリでも確認できます。

## 学習と接続管理

- `language-drill-practice`：「初級のカフェの聞き取り問題を出して。答えは解答後に見せて」
- `language-drill-manage-connection`：「接続状態だけ確認して」「接続を止めて」「キーを更新して」
- `language-drill-setup`：「このパソコンにWayuを導入し、Secure MCP Tunnel経由で接続して」

## 更新・削除

更新は新しいZIPのURLをAIへ渡し「このURLのZIPを同じリリースのSHA-256と照合してから3つのSKILLを更新して。必要な権限はリクエストして。バックアップは不要」と依頼します。
MCP設定やキーは変更せず、対象の3つのSKILLだけを置き換えます。

導入先の `~/.agents/skills/` を開き、次の3フォルダだけを削除します。
ChatGPT/CodexでSKILLを再読み込みしてください。

- `language-drill-practice`
- `language-drill-setup`
- `language-drill-manage-connection`

SKILLだけの削除ではMCP・トンネル・キー・モデル・生成音声は残ります。
すべて撤去したい場合は、削除前に `language-drill-manage-connection` へ「完全に撤去して」と依頼してください。
AIが共有の有無を確認し、キーの発行元での失効とローカルファイルの削除を分けて案内します。

## 動作確認環境

導入と音声再生を実機で確認したのはMac（macOS）のみです。Windows・Linuxでの動作は未確認です。
