# Thai Dialogue MCP — Wayu / Vachana / Gemini

dots / ChatGPTが作ったタイ語のA/B台本を、**参照音声なし**で音声化するMCPです。
音声合成を3方式から選べます。台本生成用の追加LLMは不要です。

| `provider` | 実行先 | 声 | 利用条件 |
|---|---|---|---|
| `wayu`（既定） | ローカルCPU | 男女・年齢別12種類 | 重みはCC-BY-NC-4.0 |
| `vachana` | ローカルCPU / ONNX | 女性2種類・男性2種類 | モデルカードはMIT表記 |
| `gemini` | Gemini Developer API | Fola / Charonなどのプリセット | Free-tierプロジェクトのAPIキーが必要 |

**Geminiのモデル名:** `gemini-3.8-flash-tts` を使います。
[Googleの言語対応表](https://aistudio.google.com/docs/speech-generation#languages)では
タイ語はFlash TTSに対応し、`gemini-3.8-flash-lite-tts`は対象外です。
Flash-Liteを設定した場合は、黙って切り替えずエラーを返します。

## Quick Start

専用SKILLをインストールし、AIの案内に従って、MCPサーバー・Tunnel Client・APIキーの設定から
接続確認まで進める方法を予定しています。**この一括セットアップ用SKILLは未実装です。**
現在は以下の手動設定を利用してください。既存の`thai-dialogue-mcp-setup`コマンドは
ローカルSTDIO登録用であり、TunnelやAPIキーの設定は行いません。

## 手動設定

ここでは、Mac上のMCPを**Secure MCP Tunnel経由でChatGPT / dotsから使う構成**を説明します。
macOS、[Homebrew](https://brew.sh/)、Gitが必要です。`brew --version`と`git --version`で確認してください。
未導入の場合はHomebrewの公式手順と、macOSのCommand Line Toolsの案内に従って準備します。
ChatGPT側では、カスタムMCPを追加できるアカウント・ワークスペース権限が必要です。

```text
ChatGPT / dots → OpenAIのトンネル → MacのTunnel Client → stdio MCP → 音声生成
```

手順は設定対象別に分かれています。**実行順は、MCPサーバー → Client Tunnelの手順1〜2 →
APIキー → Client Tunnelの手順3〜5 → 接続確認**です。設定中は同じターミナルを使用します。
以下は標準の保存先です。キーとTunnel設定はGitリポジトリの外に置きます。

```sh
export THAI_MCP_REPO="$HOME/mcp/thai-dialogue-mcp"
export THAI_SETUP_DIR="$HOME/.config/thai-dialogue"
```

### MCPサーバーの設定

#### 1. 実行環境を準備する

[uv](https://docs.astral.sh/uv/getting-started/installation/)でPython環境を管理します。

```sh
brew install uv
uv --version
```

#### 2. コードを取得する

```sh
mkdir -p "$(dirname "$THAI_MCP_REPO")"
git clone https://github.com/cre-chan/thai-dialogue-mcp.git "$THAI_MCP_REPO"
cd "$THAI_MCP_REPO"
```

既に取得済みの場合は再度cloneせず、そのディレクトリを使います。
最新版へ更新する場合は、自分の変更を確認したうえで`git pull --ff-only`を実行してください。

#### 3. Pythonと依存ライブラリを準備する

```sh
cd "$THAI_MCP_REPO"
uv sync --locked --all-extras
```

Python 3.11 / NumPy 1.xを使用し、uvが必要なPythonと`.venv`を準備します。
`--all-extras`で3方式の依存をまとめてインストールします。Geminiの依存を入れるだけではAPIを呼びません。

#### 4. 単体で音声生成を確認する（任意）

```sh
cd "$THAI_MCP_REPO"
uv run --all-extras python examples/generate_sample.py --provider wayu
```

Vachanaを試す場合は`--provider vachana`に変更します。結果はリポジトリ内の`output/`に保存されます。
初回はモデル取得に時間がかかります。[miscのモデル事前取得](#モデルの事前取得任意)も利用できます。
モデルのダウンロードにはネットワーク接続が必要です。

#### 5. MCP起動用スクリプトを作成する

```sh
mkdir -p "$THAI_SETUP_DIR"
cat > "$THAI_SETUP_DIR/start-mcp.sh" <<'SH'
#!/bin/sh
set -eu
THAI_MCP_REPO="$HOME/mcp/thai-dialogue-mcp"
export THAI_MCP_OUTPUT_DIR="$THAI_MCP_REPO/output"
export THAI_MCP_CACHE_DIR="$THAI_MCP_REPO/.cache"
cd "$THAI_MCP_REPO"
exec "$THAI_MCP_REPO/.venv/bin/thai-dialogue-mcp" --provider wayu
SH
```

コードの保存先を変更した場合は、スクリプト内の`THAI_MCP_REPO`も同じ場所に変更してください。
Tunnel Clientがこのスクリプトを`/bin/sh`で実行し、stdio MCPを起動します。
サーバーの手動起動やHTTPポートの公開は不要です。既定方式を変える場合は末尾の`--provider`を変更します。
MCP起動だけでは音声は生成されず、クライアントからの呼び出しを待ちます。

### Client Tunnelの設定

#### 1. Tunnel Clientをインストールする

[OpenAI公式のHomebrew tap](https://github.com/openai/tunnel-client#install-with-homebrew)を使います。
以下のCLIオプションはTunnel Client 0.0.22で確認しています。

```sh
brew install openai/tools/tunnel-client
tunnel-client --version
tunnel-client help quickstart
```

#### 2. OpenAI Platformでトンネルを用意する

[トンネル管理画面](https://platform.openai.com/settings/organization/tunnels)にログインし、
トンネルを作成するか、用途の合う既存トンネルを選びます。作成者にはTunnelsのRead + Manage権限が必要です。
対象のPlatform組織を選び、組織のChatGPTで使う場合は対象ワークスペースへの関連付けも確認します。

表示されたIDをコピーし、次のプレースホルダーを自分のトンネルIDへ置き換えます。

```sh
export THAI_TUNNEL_ID='tunnel_REPLACE_ME'
```

組織・ワークスペースの関連付けと利用権限の詳細は
[Secure MCP Tunnel公式手順](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)を参照してください。

**ここで[APIキーの設定](#apiキーの設定)を完了してから、手順3へ進んでください。**

#### 3. 接続プロファイルを作成し、診断する

保存したキーファイルを参照するプロファイルを作成します。キーの値はコマンドに書き込みません。

```sh
tunnel-client init \
  --sample sample_mcp_stdio_local \
  --profile thai-dialogue \
  --profile-dir "$THAI_SETUP_DIR/profiles" \
  --tunnel-id "$THAI_TUNNEL_ID" \
  --control-plane-api-key-ref "file:$THAI_SETUP_DIR/secrets/runtime.key" \
  --mcp-command "/bin/sh '$THAI_SETUP_DIR/start-mcp.sh'" \
  --health-listen-addr 127.0.0.1:0

tunnel-client doctor \
  --profile thai-dialogue \
  --profile-dir "$THAI_SETUP_DIR/profiles" \
  --explain --json
```

プロファイルは`$THAI_SETUP_DIR/profiles/thai-dialogue.yaml`に保存されます。
`doctor`の結果が`ok`になったら次へ進みます。同名プロファイルが既にある場合は上書きせず内容を確認し、
既存のものを診断してください。`doctor`の成功後も、次の起動・状態確認が必要です。

#### 4. トンネルを起動する

```sh
tunnel-client runtimes connect \
  --alias thai-dialogue \
  --profile thai-dialogue \
  --profile-dir "$THAI_SETUP_DIR/profiles" \
  --tunnel-id "$THAI_TUNNEL_ID" \
  --runtime-api-key "file:$THAI_SETUP_DIR/secrets/runtime.key" \
  --mcp-command "/bin/sh '$THAI_SETUP_DIR/start-mcp.sh'" \
  --json

tunnel-client runtimes status thai-dialogue --json
```

`process_running`、`healthy`、`ready`がすべて`true`であることを確認します。
`ui_url`には、このMac内で状態を確認する管理画面のURLが表示されます。

#### 5. ChatGPTにカスタムMCPを登録する

トンネルを起動したまま、[ChatGPTのプラグイン画面](https://chatgpt.com/plugins)で
「追加」→「カスタム MCP サーバーを追加」を選びます。

| 項目 | 設定値 |
|---|---|
| 名前 | `Thai Dialogue MCP` |
| 説明 | タイ語の会話台本を音声にします |
| 接続タイプ | トンネル |
| トンネルID | 手順2で取得した自分のトンネルID |
| 認証 | 認証なし |

注意事項を確認して「プラグインとして作成」を選び、作成後に「Thai Dialogue MCPに接続」を実行します。
「認証なし」はMCPサーバー側の設定です。Tunnel ClientからOpenAIへの認証にはAPIキーを使用します。
画面名や利用可否はアカウント・ワークスペースによって異なります。

### APIキーの設定

#### 1. 接続専用キーを作成する

[OpenAI PlatformのAPIキー管理画面](https://platform.openai.com/settings/organization/api-keys)で、
トンネルと同じPlatform組織の接続用キーを作成します。管理用のAdmin APIキーは不要です。

| 項目 | 設定値 |
|---|---|
| 名前 | 用途が分かる名前（例：`thai-dialogue-tunnel`） |
| Permissions | `Restricted` |
| Tunnels | `Read`と`Use` |
| その他の権限 | すべて`None` |
| 有効期限 | 必要な利用期間に合わせて設定 |

キーを発行する利用者にも、対象組織でTunnelsのRead + Use権限が必要です。
このキーはトンネル接続用です。Wayu・Vachanaの音声生成にOpenAIのモデルAPI権限は必要ありません。
Geminiを使う場合の`GEMINI_API_KEY`は別のキーです。[Geminiの無料枠](#geminiの無料枠)を参照してください。

月間ハードリミットが利用できる場合は、必要に応じて設定します。画面が0ドルを受け付けない場合は、
受け付ける正の金額を指定してください。金額上限とAPI権限は別の設定であり、
権限制限を「請求額が必ず0になる保証」として扱わないでください。反映には時間がかかる場合があります。
[キー権限・利用上限の公式説明](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)

#### 2. キーをMac内に保存する

キーは作成時に一度だけ表示されます。共有せず、ローカルのファイルへ保存します。
まず、空の保存ファイルを用意します。既存ファイルの内容は消しません。

```sh
(
  umask 077
  mkdir -p "$THAI_SETUP_DIR/secrets"
  touch "$THAI_SETUP_DIR/secrets/runtime.key"
)
chmod 700 "$THAI_SETUP_DIR/secrets"
chmod 600 "$THAI_SETUP_DIR/secrets/runtime.key"
```

ローカルのテキストエディターで`$HOME/.config/thai-dialogue/secrets/runtime.key`を開き、
**APIキーの値だけ**を標準テキスト形式で保存します。引用符や`API_KEY=`などは付けません。
保存済みの有効なキーがある場合はそのファイルを再利用できます。
キーをチャット、コマンド本文、スクリーンショット、共有文書、Gitリポジトリへ貼り付けないでください。

保存できたら[接続プロファイルの作成と診断](#3-接続プロファイルを作成し診断する)へ戻ります。

## 接続確認と利用

### 1. 読み取り専用ツールで接続を確認する

登録したプラグインの「チャットで試す」から、次のように依頼します。

> Thai Dialogue MCPのlist_tts_providersを実際に1回実行し、既定方式と利用可能な方式を教えてください。
> 音声生成や外部API呼び出しはしないでください。

実際のツール実行と、既定方式`wayu`、方式一覧`wayu` / `vachana` / `gemini`を確認します。
一覧に表示されても、依存が未導入の方式や、APIキー未設定のGeminiは音声生成に使えません。
この読み取り確認ではモデルをロードせず、Google APIも呼びません。

### 2. ChatGPT / dotsに音声生成を依頼する

> Thai Dialogue MCPを使い、Wayuで20秒くらいのタイ語会話を音声にしてください。日本語訳も付けてください。

初回のモデル取得は時間がかかるため、リモートからの音声生成前に[miscの事前取得](#モデルの事前取得任意)を
行うとタイムアウトを避けやすくなります。音声生成が成功し、実測秒数・台本・訳が返ることを確認してください。
応答は標準の`AudioContent`（base64 WAV）を含みますが、再生・添付表示はクライアントの対応に依存します。
`audio_path`は**Mac側のファイルパス**であり、リモート利用者向けのダウンロードURLではありません。

### 接続できない場合

| 状態 | 確認する項目 |
|---|---|
| キーファイルを読めない | 保存先、空ファイルでないこと、所有者の読取権限 |
| トンネルにアクセスできない / 403 | トンネルID、同じ組織のキー、Tunnels Read + Use、有効期限 |
| ChatGPTにトンネルが表示されない | 対象ChatGPTワークスペースへの関連付け、カスタムMCPの利用権限 |
| `healthy` / `ready`が`false` | `doctor --explain`、`runtimes status`、`ui_url`の状態とログ |
| 初回生成がタイムアウトする | モデルの事前取得とローカルのサンプル生成 |

問い合わせやログ共有の前には、APIキー、個人のトンネルID、組織ID、個人のファイルパスを除いてください。

## 起動・停止と日常の運用

状態確認と停止は、新しいターミナルからも実行できます。

```sh
tunnel-client runtimes status thai-dialogue --json
tunnel-client runtimes stop thai-dialogue
```

再開する場合は、[手動設定](#手動設定)冒頭の`THAI_MCP_REPO` / `THAI_SETUP_DIR`と自分の
`THAI_TUNNEL_ID`を設定し直し、[トンネル起動](#4-トンネルを起動する)の`runtimes connect`を実行します。
プロファイル、キー、コードの再作成は不要です。この手順はMacログイン時の自動起動を設定しません。
利用中はMacとTunnel Clientを稼働させ、キーの期限が切れる前に更新してください。
キーファイルを差し替えた場合は、トンネルを停止・再開し、`ready`とChatGPTからの呼び出しを確認します。

## misc

### モデルの事前取得（任意）

必須の接続手順とは別に、初回生成を短くするためモデルを先に取得できます。
接続設定だけを確認する場合、`list_tts_providers`の実行にモデル取得は不要です。

```sh
cd "$THAI_MCP_REPO"
uv run --all-extras thai-dialogue-mcp --download-model --provider wayu
uv run --all-extras thai-dialogue-mcp --download-model --provider vachana
```

Vachanaは4音声を準備します。モデルは`.cache/`、生成結果は`output/`に保存されます。

### 依存の選択・互換性

必要な方式だけ入れる場合は`uv sync --locked --extra vachana`のように指定できます。
起動時も`uv run --extra vachana thai-dialogue-mcp --provider vachana`のように同じextraを指定します。
複数方式を使う場合は`--all-extras`を使ってください。uv sync/runは指定しなかった方式の依存を削除することがあります。
`--provider`はプログラム側の引数です。`uv run --provider wayu`ではなく、
`uv run --all-extras thai-dialogue-mcp --provider wayu`と指定します。

LinuxのWayuにはCPU版PyTorchを使用します。Intel Mac（x86_64）ではPyTorch 2.2.2、
ほかの対応環境では新しいPyTorchを選択します。Wayuの推論コードと依存はコミット・lockfileで固定しています。
Intel Macで古い依存設定によるインストールエラーが出た場合は、コードを更新して`uv sync --locked --all-extras`を実行してください。

### ローカルSTDIOの登録（Tunnelを使わない場合）

このリポジトリ内で次のコマンドを実行してください。

```sh
uv run --all-extras thai-dialogue-mcp-setup
```

このコマンドは、現在のリポジトリとuvの絶対パスを使って
`~/.codex/config.toml`へ`thai-dialogue`というローカルSTDIO MCPを追加します。
`CODEX_HOME`が設定されている場合はそのディレクトリの設定ファイルを使います。
既存設定は残し、元ファイルのバックアップを同じディレクトリへ作ります。
同じ設定での再実行は変更せず、別内容の`thai-dialogue`が登録済みなら上書きせず停止します。
保存前にMCPを一時起動し、2つのツールを取得できるか検証します。音声生成やGoogle API呼び出しはしません。

追加内容を保存前に確認したい場合:

```sh
uv run --all-extras thai-dialogue-mcp-setup --dry-run
```

保存後は[デスクトップアプリの公式MCP手順](https://learn.chatgpt.com/docs/extend/mcp)に従い、
**設定 → MCP servers → thai-dialogue → Restart**を選び、`/mcp`で接続を確認してください。
stdio方式ではアプリがMCPプロセスを起動するため、ターミナルでのサーバーの手動起動は不要です。
音声生成用のツールタイムアウトは300秒に設定します。

dotsでこのMacを使うには、[dotsのプロフィール → Computers](https://learn.chatgpt.com/docs/dots/computers-and-apps)で
Macが接続されていることも確認してください。ローカルMCPはMac側のタスクで使います。
クラウドで動くタスクへローカルの設定が自動適用されるわけではありません。
クラウドから直接呼び出したい場合は、[手動設定](#手動設定)のTunnel接続が別途必要です。

まずdotsに「このMacでthai-dialogueのlist_tts_providersを呼んで」と頼み、
3方式が表示されたら「Wayuで20秒くらいのタイ語会話を音声にして」と依頼してください。
モデル準備は[miscのモデル事前取得](#モデルの事前取得任意)、Geminiのキー設定は[Geminiの無料枠](#geminiの無料枠)を参照してください。
セットアップはキーの値を設定ファイルに保存せず、起動環境の`GEMINI_API_KEY`を転送する設定のみ追加します。
MacのGUI起動環境にキーがない場合は、ChatGPTのMCP設定で環境変数を設定してください。

### その他のstdioクライアント・HTTP接続

以下はローカルstdioクライアント向けの汎用MCP設定例です。パスを置き換えてください。
ChatGPTの画面にこのJSONを貼る設定手順ではありません。

```json
{
  "mcpServers": {
    "thai-dialogue": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/thai-dialogue-mcp", "run", "--locked", "--all-extras", "thai-dialogue-mcp", "--provider", "wayu"],
      "env": {
        "THAI_MCP_OUTPUT_DIR": "/absolute/path/thai-dialogue-mcp/output"
      }
    }
  }
}
```

Geminiを使う場合はランチャーから`GEMINI_API_KEY`を環境変数で渡してください。
APIキーをリポジトリにコミットしないでください。

Streamable HTTPも起動できます:

```sh
uv run --all-extras thai-dialogue-mcp --transport streamable-http --host 127.0.0.1 --port 3000
```

URLは `http://127.0.0.1:3000/mcp`。
[公式手順](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)に従い、
対応環境ではSecure MCP Tunnelから接続します。リモートChatGPTにlocalhostを登録するだけでは
このPCに届きません。Tunnel非対応の場合は認証付きHTTPS接続が別途必要です。
この実装にはOAuthサーバーは含みません。

## Geminiの無料枠

[Google AI Studio](https://aistudio.google.com/api-keys)で**Free tierのプロジェクト**からキーを用意し、
起動環境の`GEMINI_API_KEY`へ設定してください。`.env.example`は設定例です。
`.env`ファイルは自動では読み込みません。

```sh
# GEMINI_API_KEYはシェルやMCPランチャーの環境変数に設定しておきます。
uv run --extra gemini thai-dialogue-mcp --provider gemini
```

- [公式料金表](https://aistudio.google.com/docs/pricing#gemini-3.8-flash-tts)には
  Flash TTSの入力・音声出力のFree tierが掲載されています。割当はプロジェクトごとに確認してください。
- **無料・有料の区分はGoogleのプロジェクト側で決まり、MCPは課金状態を判定できません。**
  有料プロジェクトのキーで実行すると課金され得ます。無料利用にはFree tierのキーが必要です。
- Gemini Developer APIのみ使用し、Vertex AIには切り替えません。
- **1発話につき1リクエスト**です。6発話の会話なら6リクエストです。
  話者ごとの声の指定と実測タイムスタンプのため、発話別に合成します。
- SDKの自動再試行を無効にし、429では`quota_exceeded`を返します。
  自動の再試行、方式変更、別の有料モデルへのフォールバックは行いません。
- 追加のローカル上限は既定で**1日50リクエスト（UTC日付）**。
  会話全体の発話数を実行前に予約し、失敗分も消費扱いにします。
  `output/.gemini-usage.sqlite3`に保存するため再起動後も維持します。
  この上限はGoogleの無料枠や他アプリの利用量を検証するものではありません。
- Geminiを選ぶとタイ語本文がGoogleへ送信されます。日本語訳は送信しません。
  Free tierでのデータ利用についてはGoogleの料金表・規約も確認してください。

## ツールと声の選択

`list_tts_providers()`で3方式・既定の方式・声・依存とキーの設定状態を確認できます。
モデルのロードや外部API呼び出しを行わず、キーの値も返しません。

`synthesize_thai_dialogue(turns, target_seconds=20, pause_ms=250, provider=null, voice_a=null, voice_b=null)`

| 引数 | 内容 |
|---|---|
| `provider` | `wayu` / `vachana` / `gemini`。省略時はサーバー既定値 |
| `voice_a`, `voice_b` | 話者ごとのプリセット音声。省略時は下表の声 |
| `turns` | A/B交互の2〜12発話。`text`はタイ文字、`translation_ja`は任意 |
| `target_seconds` | 10〜30秒の目標値。指定値ぴったりは保証しない |
| `pause_ms` | 発話間の無音100〜600ミリ秒 |

| 方式 | Aの既定音声 | Bの既定音声 | その他の例 |
|---|---|---|---|
| Wayu | `f_young_clear` | `m_young_clear` | `f_mid_warm`, `m_elderly_deep`など12種類 |
| Vachana | `th_f_1` | `th_m_1` | `th_f_2`, `th_m_2` |
| Gemini | `Fola` | `Charon` | `Kore`, `Puck`, `Aoede`など。最新の利用可否はAPIで検証 |

発話は各300文字、合計1200文字まで。数字はタイ語の読み方で書いてください。
成功時は**実測10〜30秒**のWAV・方式・モデル・声・発話時刻を返します。
範囲外では音声を切ったり無音で埋めたりせず、`duration_out_of_range`と
`suggested_text_ratio`を返します。dotsが台本を修正して再試行できます。
完全な会話例は[`examples/cafe.json`](examples/cafe.json)です。

```json
{
  "provider": "vachana",
  "voice_a": "th_f_2",
  "voice_b": "th_m_2",
  "target_seconds": 20,
  "turns": [
    {"speaker": "A", "text": "สวัสดีค่ะ วันนี้อยากดื่มอะไรคะ"},
    {"speaker": "B", "text": "ขอกาแฟเย็นหนึ่งแก้วครับ"}
  ]
}
```

上の短い例は10秒未満になり得ます。

## dotsへの指示例

> list_tts_providersで方式と声を確認してください。指定された方式を使い、省略時は既定値を
> 使ってください。別方式、特にGeminiへ勝手に切り替えないでください。
> 4〜8発話で約20秒の自然なタイ語会話と日本語訳を作り、synthesize_thai_dialogueを呼びます。
> duration_out_of_rangeなら比率を参考に台本を直し、再試行は2回までとしてください。
> 割当・認証エラーでは再試行や方式変更をせず、エラーを伝えてください。
> 成功したら音声・実測秒数・台本・訳を提示し、AI生成音声と明記してください。

## オフラインと環境変数

ローカルモデルと依存の準備後は、次のように実行できます。
`uv run`側の`--offline`は依存関係の取得を止め、`thai-dialogue-mcp`側の
`--offline`はキャッシュ済みのモデルだけを使い、Geminiへの呼び出しを拒否します。

```sh
uv run --offline --all-extras thai-dialogue-mcp --offline
```

| 変数 | 既定値・用途 |
|---|---|
| `THAI_MCP_OUTPUT_DIR` | `output`。WAV・JSON・Gemini利用カウンター |
| `THAI_MCP_CACHE_DIR` | 出力先の親の`.cache`。既存の`HF_HOME`等を優先 |
| `GEMINI_API_KEY` | Gemini用Free-tierプロジェクトのキー |
| `GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts`。タイ語用としてこのモデルのみ許可 |
| `GEMINI_MAX_REQUESTS_PER_DAY` | `50`。Google枠とは別のローカル上限 |

生成ファイルは自動削除しません。不要なWAV・JSONは手動で削除してください。

## 検証

```sh
uv run --all-extras pytest
uv run --all-extras ruff check .
uv run --all-extras python examples/generate_sample.py --provider wayu
uv run --all-extras python examples/generate_sample.py --provider vachana
# GeminiはGEMINI_API_KEYが必要
uv run --all-extras python examples/generate_sample.py --provider gemini
```

テストは方式選択・話者の声・実測秒数・MCP応答に加え、Geminiの複数チャンク/パート結合、
PCM/WAV判別、日次上限の永続化、429で再試行しない動作を検証します。
この作業環境では32件のテストとruff、HTTP MCPでの3方式の検出・既定方式・入力検証が通っています。
デスクトップ用セットアップは、一時設定先でのMCP接続・再実行・dry-runと、
Codexによる設定の読み取りを確認済みです。利用者のMacへの保存・アプリでの接続は別途必要です。
実際のstdio MCP経由で、Wayuは13.80秒、Vachanaは15.17秒の男女2声の会話を生成しました。
どちらもモデル取得後にオフラインモードで確認しています。
Intel Mac向けは`uv sync --locked --all-extras --python-platform x86_64-apple-darwin --dry-run`で
PyTorch 2.2.2 / ONNX Runtime 1.23.2のインストール計画を確認しました。
macOS 15のApple Silicon向けもdry-runで確認済みです。Linux上ではPyTorch 2.2.2でも
Wayuの13.80秒の音声生成を確認しています。Mac実機での実行は未検証です。
Googleの実音声と無料枠の検証には利用者のプロジェクトのAPIキーが必要です。
ChatGPT / dotsへの登録とそこでの音声表示は別途確認してください。

モデル情報: [Wayu](https://huggingface.co/wayu-ai/wayu-paxa-tts-edge) /
[Vachana](https://huggingface.co/VIZINTZOR/VachanaTTS) /
[Gemini](https://aistudio.google.com/docs/speech-generation)。
