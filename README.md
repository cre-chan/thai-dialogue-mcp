# Thai Dialogue MCP — Wayu / Vachana / Gemini

タイ語の短い会話を音声にして、聞き取りや穴埋めの練習をするためのMCPと個人用SKILLです。
会話台本はChatGPT/dotsが作り、参照音声なしで10〜30秒の音声を生成します。

| 方式 | 実行先 | 声 | 利用条件 |
|---|---|---|---|
| Wayu | MacのCPU | 男女・年齢別12種類 | モデルはCC-BY-NC-4.0 |
| Vachana | MacのCPU / ONNX | 女性2種類・男性2種類 | モデルカードはMIT表記 |
| Gemini | GoogleのAPI | プリセット音声 | 自分のAPIキーと利用枠が必要 |

## AIにセットアップを任せる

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
dotsからMacを使う場合は、プロフィールのComputersでこのMacへのアクセスを許可します。
SKILLやMCPの読み込みに再起動が必要な場合は、AIの案内に従ってください。

AIが既存のコード・モデル・接続を確認し、不足するものを導入して接続をテストします。
ターミナルへのコマンド入力は必要ありません。キーの入力・ログイン・画面での認証は本人が行います。
キーが必要な場合、AIが用意して開いたローカルの入力先に値だけを貼り付け、保存してください。
チャットへキーを送る必要はありません。

### どこから利用するか

| 利用したい場所 | AIへ伝えること | 接続 |
|---|---|---|
| このMacで実行するChatGPT/Codex | 「このMacのチャットで使います」 | ローカルstdio。Tunnelは不要 |
| クラウドのチャットからMacのMCPを呼ぶ | 「クラウドからこのMacのMCPを呼びます」 | Tunnel経由stdio |

Mac内ではクライアント、Tunnel経由ではTunnel ClientがMCPを子プロセスとして起動します。
Macで入れたSKILLはそのMacのAIで使います。MCPへの接続だけでMacの操作権限が付与されるわけではありません。

## 導入後に確認する

> list_tts_providersを実行し、Wayuで約20秒の会話音声を作ってください。

方式一覧が返ること、実測10〜30秒の音声が生成されること、画面で再生できることを確認します。
一覧だけ返った場合は接続確認までです。音声が生成されたら、再生ボタンを押して実際に聞こえるか確認します。
モデルの初回取得には時間がかかる場合があります。

## 学習を始める

`language-drill-practice` を選び、次のように依頼します。

> 初級のカフェでの注文を、約20秒のWayu音声で聞き取り問題にしてください。答えは解答後に見せてください。

音声を聴いて解答すると、日本語でフィードバックし、タイ語の該当箇所と訳を示します。
会話と訳だけが欲しい場合は、そのように依頼してください。

## 更新・停止・削除

SKILLの更新は、新しいZIPのURLをAIへ渡し「このURLのZIPを同じリリースのSHA-256と照合してから3つのSKILLを更新して。必要な権限はリクエストして」と依頼します。
同名の3つのSKILLを更新し、バックアップは作りません。MCP設定やキーは変更しません。

接続の状態確認・停止・キー更新・完全撤去は `language-drill-manage-connection` に依頼します。
SKILLだけを削除する場合は、Finderの「移動 → フォルダへ移動」で `~/.agents/skills/` を開き、
導入した `language-drill-practice`、`language-drill-setup`、`language-drill-manage-connection` の
3フォルダだけをゴミ箱へ移します。他のSKILL・MCP・トンネル・キー・モデル・音声は残ります。

完全撤去では、不要な専用キーの発行元での失効と、ローカルのキーファイル削除を分けて確認します。
共用のキーやトンネルは、他の接続への影響を確認して扱います。

## 音声とGeminiの扱い

通常の練習では、MCPは音声と台本をMacに保存しません。対応するチャットでは会話内の再生カードで
再生・一時停止・聞き直しができます。カードがなくても音声プレーヤーが表示される場合は、そちらを使えます。
聞き取り問題では、解答後に台本と訳を表示します。

Dotで再生ボタンが出ない場合は、同じMCPを利用できる通常のChatGPTアプリでもお試しください。
クライアントによって表示できる形式が異なります。どちらも表示されない場合は、テキストでの練習を依頼できます。
音声を保存したい場合だけ「WAVと台本のJSONをMacに保存して」と伝えます（`save_files: true`）。
保存先はMCPを実行しているMacです。

Geminiは明示的に選んだ場合だけ使います。タイ語本文をGoogleへ送信し、1発話で1リクエストを使います。
利用モデルは `gemini-3.8-flash-tts`。Flash-Lite TTSへは切り替えません。
無料・有料の区分と割当はGoogle側で確認してください。MCPは課金状態を判定できません。
429では自動再試行や別方式への切り替えをしません。

[詳しいSKILLの使い方](skills/language-drill/README.md) ·
[Google AI Studioのキー](https://aistudio.google.com/api-keys) ·
[開発・検証の手順](AGENTS.md)
