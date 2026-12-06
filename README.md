# Thai Dialogue MCP — Wayu / Vachana / Gemini

dots / ChatGPTが作ったタイ語のA/B台本を、**参照音声なし**で音声化するMCPです。
音声合成を3方式から選べます。台本生成用の追加LLMは不要です。

| `provider` | 実行先 | 声 | 利用条件 |
|---|---|---|---|
| `wayu`（既定） | ローカルCPU | 男女・年齢別12種類 | 重みはCC-BY-NC-4.0 |
| `vachana` | ローカルCPU / ONNX | 女性2種類・男性2種類 | モデルカードはMIT表記 |
| `gemini` | Gemini Developer API | Fola / Charonなどのプリセット | Free-tierプロジェクトのAPIキーが必要 |

> 現在、接続確認済みのクライアントはChatGPTのみです。dotsやその他のクライアントでの動作は未確認です。

## Quick Start

個人用の[言語ドリルプラグイン](plugins/language-drill/README.md)を追加しました。
学習、初期セットアップ、接続管理の3つのSKILLと、個人登録・Tunnel設定作成・接続確認の補助スクリプトを含みます。
対象PCで実行できるAIなら、既存の接続・モデルを確認しながら導入を進められます。

```sh
# リポジトリ内で実行。まず変更内容だけを表示
uv run --all-extras python plugins/language-drill/scripts/install_personal.py
# 個人用コピーとmarketplaceエントリを保存
uv run --all-extras python plugins/language-drill/scripts/install_personal.py --apply
```

保存後はChatGPTを再起動し、プラグイン一覧の個人marketplaceからインストールしてください。
**Macへの個人登録は、クラウドのdotsへのSKILL配布・MCP接続を自動で行いません。**
登録済みMCPとの関連付け、更新・非公開共有と検証範囲はプラグインのREADMEを参照してください。
手動で導入する場合は以下の手順を使えます。公開マーケットプレイスへの提出は行いません。

## 事前準備

この手順はmacOSのターミナルで行います。HomebrewとGitを準備してください。

| ソフトウェア | 確認コマンド | 導入方法 |
|---|---|---|
| Homebrew | `brew --version` | [Homebrew公式のインストール手順](https://brew.sh/) |
| Git | `git --version` | [Apple Command Line Toolsのインストール手順](https://developer.apple.com/documentation/xcode/installing-the-command-line-tools/) |

確認コマンドでバージョンが表示されれば準備完了です。uvとTunnel Clientは、手動設定の中でインストールします。

## 手動設定

事前準備は[事前準備](#事前準備)を参照してください。

クラウドで動くChatGPT / dotsからローカルのMac上にあるMCPサーバーを呼び出すため、
この手順ではSecure MCP Tunnelで接続します。Secure MCP TunnelはOpenAI側の接続サービス、
Tunnel Client（`tunnel-client`）はMacで動かす接続用プログラムです。

```text
ChatGPT / dots → Secure MCP Tunnel（OpenAI側）→ Tunnel Client（Mac側）→ MCPサーバー
```

以下は同じターミナルで実行してください。コードと設定の保存先を指定します。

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

#### 3. Pythonと依存ライブラリを準備する

```sh
uv sync --locked --all-extras
```

uvがPython 3.11と仮想環境`.venv`を準備し、3方式の依存ライブラリをインストールします。
MCPの起動には、リポジトリに同梱された[scripts/start-mcp.sh](scripts/start-mcp.sh)を使用します。
このスクリプトは自分の置かれた場所からリポジトリの保存先を求めるため、パスの再設定は不要です。

#### 4. 単体で音声生成を確認する（任意）

```sh
uv run --all-extras python examples/generate_sample.py --provider wayu
```

Vachanaを試す場合は`--provider vachana`に変更します。結果はリポジトリ内の`output/`に保存されます。
そのMacで対象モデルを使って初めて音声生成するときは、モデルのダウンロードに時間がかかります。
音声生成前にモデルを取得しておきたい場合は、[音声モデルの事前取得](#音声モデルの事前取得任意)を実行してください。

### APIキーの設定

[OpenAI PlatformのAPIキー管理画面](https://platform.openai.com/settings/organization/api-keys)で、
トンネルに使用するPlatform組織を選び、接続用キーを作成します。

| 項目 | 設定値 |
|---|---|
| 名前 | `thai-dialogue-tunnel`など用途が分かる名前 |
| Permissions | `Restricted` |
| Tunnels | `Read`と`Use` |
| その他の権限 | すべて`None` |
| 月間ハードリミット | `1 USD`（月間利用上限額の設定が表示される場合） |
| 有効期限 | 利用予定の最終日 |

作成直後に表示されるAPIキーを、次の手順で保存します。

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
**APIキーの値だけ**を標準テキスト形式で保存します。引用符や`API_KEY=`は付けません。

### Client Tunnelの設定

#### 1. Tunnel Clientをインストールする

[OpenAI公式のHomebrew tap](https://github.com/openai/tunnel-client#install-with-homebrew)を使います。
以下のCLIオプションはTunnel Client 0.0.22で確認しています。

```sh
brew install openai/tools/tunnel-client
tunnel-client --version
```

#### 2. OpenAI Platformでトンネルを用意する

[トンネル管理画面](https://platform.openai.com/settings/organization/tunnels)で、APIキーと同じPlatform組織を選びます。
「Create tunnel」からトンネルを作成するか、接続に使う既存トンネルを選んでください。

一覧のID欄にある「Copy tunnel ID」で自分のトンネルIDをコピーします。
以下のコマンドを実行し、入力待ちになったらコピーしたIDを貼り付けてReturnを押してください。

```sh
printf 'コピーしたトンネルIDを貼り付けてReturn: '
IFS= read -r THAI_TUNNEL_ID
export THAI_TUNNEL_ID
```

#### 3. 接続プロファイルを作成し、診断する

```sh
tunnel-client init \
  --profile thai-dialogue \
  --profile-dir "$THAI_SETUP_DIR/profiles" \
  --tunnel-id "$THAI_TUNNEL_ID" \
  --control-plane-api-key-ref "file:$THAI_SETUP_DIR/secrets/runtime.key" \
  --mcp-command "/bin/sh '$THAI_MCP_REPO/scripts/start-mcp.sh'" \
  --health-listen-addr 127.0.0.1:0

tunnel-client doctor \
  --profile thai-dialogue \
  --profile-dir "$THAI_SETUP_DIR/profiles" \
  --explain --json
```

設定ファイルは`$THAI_SETUP_DIR/profiles/thai-dialogue.yaml`に保存されます。
`doctor`の結果が`ok`になったら次へ進みます。人が診断結果を読む場合は、`--json`を省略できます。

#### 4. トンネルを起動する

```sh
tunnel-client runtimes connect \
  --alias thai-dialogue \
  --profile thai-dialogue \
  --profile-dir "$THAI_SETUP_DIR/profiles" \
  --tunnel-id "$THAI_TUNNEL_ID" \
  --runtime-api-key "file:$THAI_SETUP_DIR/secrets/runtime.key" \
  --mcp-command "/bin/sh '$THAI_MCP_REPO/scripts/start-mcp.sh'" \
  --json

tunnel-client runtimes status thai-dialogue --json
```

`process_running`、`healthy`、`ready`がすべて`true`であることを確認します。
人が結果を読む場合は、どちらのコマンドも`--json`を省略できます。
`ui_url`には、このMac内でTunnel Clientの状態を確認する管理画面のURLが表示されます。

#### 5. ChatGPTにカスタムMCPを登録する

[ChatGPTのプラグイン画面](https://chatgpt.com/plugins)で「追加」→「カスタム MCP サーバーを追加」を選びます。

| 項目 | 設定値 |
|---|---|
| 名前 | `Thai Dialogue MCP` |
| 説明 | タイ語の会話台本を音声にします |
| 接続タイプ | トンネル |
| トンネルID | 手順2でコピーした自分のトンネルID |
| 認証 | 認証なし |

確認欄を選んで「プラグインとして作成」を押し、作成後に「Thai Dialogue MCPに接続」を実行します。

## 接続確認と利用

### 1. 読み取り専用ツールで接続を確認する

ChatGPTの「プラグイン」で登録した「Thai Dialogue MCP」を開き、
「チャットで試す」から次のように依頼します。カスタムMCPは、この画面ではプラグインとして登録されます。

> Thai Dialogue MCPのlist_tts_providersを実際に1回実行し、既定方式と利用可能な方式を教えてください。
> 音声生成や外部API呼び出しはしないでください。

実際にツールが実行され、既定方式`wayu`、方式一覧`wayu` / `vachana` / `gemini`が返ることを確認します。

### 2. 音声生成を依頼する

> Thai Dialogue MCPを使い、Wayuで20秒くらいのタイ語会話を音声にしてください。日本語訳も付けてください。

音声生成が成功し、実測秒数・台本・訳が返ることを確認してください。

## 起動・停止と日常の運用

Tunnel Clientのプロセスが稼働し、トンネル接続の準備ができているかを確認するコマンドです。
新しいターミナルからも実行できます。

```sh
tunnel-client runtimes status thai-dialogue --json
```

人が結果を読む場合は`--json`を省略できます。停止する場合は、次を実行します。

```sh
tunnel-client runtimes stop thai-dialogue
```

再開する場合は、[手動設定](#手動設定)冒頭の`THAI_MCP_REPO` / `THAI_SETUP_DIR`を設定し、
[トンネルIDの入力](#2-openai-platformでトンネルを用意する)を行ってから、
[トンネル起動](#4-トンネルを起動する)の`runtimes connect`を実行します。

## misc

### 音声モデルの事前取得（任意）

そのMacで対象モデルを使って初めて音声生成する前に、モデルを取得しておきたい場合に実行します。

```sh
cd "$THAI_MCP_REPO"
uv run --all-extras thai-dialogue-mcp --download-model --provider wayu
uv run --all-extras thai-dialogue-mcp --download-model --provider vachana
```

Vachanaは4音声を準備します。モデルは`.cache/`、生成結果は`output/`に保存されます。

### 依存の選択・互換性

必要な方式だけ入れる場合は`uv sync --locked --extra vachana`のように指定できます。
起動時も`uv run --extra vachana thai-dialogue-mcp --provider vachana`のように同じextraを指定します。
複数方式を使う場合は`--all-extras`を使ってください。

LinuxのWayuにはCPU版PyTorchを使用します。Intel Mac（x86_64）ではPyTorch 2.2.2、
ほかの対応環境では新しいPyTorchを選択します。

## Gemini APIキーの設定（Gemini利用時のみ）

1. [Google AI StudioのAPIキー画面](https://aistudio.google.com/api-keys)を開きます。
2. Free tierのプロジェクトを選び、Gemini APIキーを作成します。
3. ローカルの保存ファイルを準備します。

```sh
(
  umask 077
  mkdir -p "$THAI_SETUP_DIR/secrets"
  touch "$THAI_SETUP_DIR/secrets/gemini.key"
)
chmod 700 "$THAI_SETUP_DIR/secrets"
chmod 600 "$THAI_SETUP_DIR/secrets/gemini.key"
```

ローカルのテキストエディターで`$HOME/.config/thai-dialogue/secrets/gemini.key`を開き、
キーの値だけを標準テキスト形式で保存します。ターミナルから使う場合は、次を実行します。

```sh
export GEMINI_API_KEY="$(cat "$THAI_SETUP_DIR/secrets/gemini.key")"
cd "$THAI_MCP_REPO"
uv run --all-extras python examples/generate_sample.py --provider gemini
```

Tunnel Client経由で使う場合は、[scripts/start-mcp.sh](scripts/start-mcp.sh)の`exec`行より前に、次の1行を追加します。

```sh
export GEMINI_API_KEY="$(cat "$HOME/.config/thai-dialogue/secrets/gemini.key")"
```

Tunnel Clientを停止・再開してから、`list_tts_providers`でGeminiの`api_key_configured`が`true`になったことを確認します。
音声生成を依頼するときに`provider`として`gemini`を指定してください。
[Google公式のAPIキー設定手順](https://aistudio.google.com/docs/api-key)

## Q&A / トラブルシューティング

### カスタムMCPを追加できない

会社・学校のワークスペースでは、管理者の設定でカスタムMCPの追加が制限される場合があります。
利用中のアカウント・ワークスペースの設定を確認してください。
[ChatGPTのカスタムMCP・権限の公式説明](https://help.openai.com/en/articles/12584461-connecting-custom-mcp-servers-in-chatgpt)

### トンネルを作成できない / 403になる / 一覧に表示されない

トンネル作成者にはPlatform組織のTunnels Read + Manage、利用するキーの発行者にはRead + Useが必要です。
トンネルID、APIキーの組織、有効期限を確認してください。
組織のChatGPTで利用する場合は、対象ワークスペースへの関連付けも確認します。
[Secure MCP Tunnelの公式手順](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)

### APIキーの全文を再表示できない

OpenAI Platformでキーの全文を確認できるのは作成時のみです。保存しなかった場合は新しいキーを作成してください。
キーの値はチャット、コマンド本文、スクリーンショット、共有文書、Gitリポジトリへ貼り付けないでください。
コード・設定ファイルには、キーの値ではなく環境変数やキーファイルへの参照を使います。
[OpenAI公式のAPIキーの説明](https://help.openai.com/ja-jp/articles/4936850-where-do-i-find-my-openai-api-key)

### キーファイルを読めない / 同名プロファイルがある

キーファイルの保存先、空ファイルでないこと、所有者の読取権限を確認してください。
同名プロファイルがある場合は上書きせず、既存の設定で`doctor --explain`を実行します。

### `healthy` / `ready`が`false`になる

`doctor --explain`と`runtimes status`を実行し、`ui_url`の管理画面で状態とログを確認してください。
`doctor`の成功だけでは、ChatGPTからの呼び出し成功までは確認できません。
新しいターミナルでは、手動設定冒頭の変数とトンネルIDを設定し直してください。

### 最初の音声生成がタイムアウトする

モデル取得が必要な場合は、[音声モデルの事前取得](#音声モデルの事前取得任意)とローカルのサンプル生成を済ませてから再試行します。
接続確認の`list_tts_providers`はモデルをロードせず、Google APIも呼びません。
方式一覧に表示されても、依存が未導入の方式やAPIキー未設定のGeminiは音声生成に使えません。

### 音声ファイルのパスを開けない / 音声が表示されない

`audio_path`はMCPサーバーが動くMac側のファイルパスであり、ダウンロードURLではありません。
応答は標準の`AudioContent`（base64 WAV）を含みますが、再生・添付表示はクライアントの対応に依存します。

### APIキーの利用上限を0ドルにできない

設定画面が0ドルを受け付けない場合は、受け付ける正の金額を指定します。
金額上限とAPI権限は別の設定であり、Tunnelsのみの権限設定は請求額が必ず0になる保証ではありません。
ハードリミットの反映には時間がかかり、設定額を超える場合があります。
[キー権限・利用上限の公式説明](https://help.openai.com/en/articles/9186755-managing-projects-in-the-api-platform)

### Macを再起動した / キーが期限切れになった

この手順はMacログイン時の自動起動を設定しません。利用中はMacとTunnel Clientを稼働させてください。
期限切れのキーは更新し、保存ファイルを差し替えてTunnel Clientを停止・再開します。
再開後は`ready`とChatGPTからの呼び出しを確認してください。

### Geminiのキーを設定したのに反映されない

`.env.example`は設定例です。`.env`ファイルは自動では読み込まれません。
MCPプロセスの起動時に`GEMINI_API_KEY`を環境変数として渡し、既に起動中なら停止・再開してください。
問い合わせやログ共有の前には、APIキー、個人のトンネルID、組織ID、個人のファイルパスを除いてください。

### Geminiは無料で使えるか / 割当エラーが出る

- [Googleの公式料金表](https://aistudio.google.com/docs/pricing#gemini-3.8-flash-tts)と、利用プロジェクトの割当を確認してください。
- 無料・有料の区分はGoogleのプロジェクト側で決まり、MCPは課金状態を判定できません。
  有料プロジェクトのキーでは課金される場合があります。
- Geminiを選ぶとタイ語本文がGoogleへ送信されます。日本語訳は送信しません。
  Free tierでのデータ利用はGoogleの料金表・規約も確認してください。
- 1発話につき1リクエストです。6発話の会話なら6リクエストを使用します。
- 429では`quota_exceeded`を返します。自動再試行や、別方式・別モデルへの切り替えは行いません。
- MCP側の日次上限は既定で50リクエスト（UTC日付）です。会話全体の発話数を実行前に予約し、失敗分も消費扱いにします。
  使用量は`output/.gemini-usage.sqlite3`に保存され、再起動後も維持されます。
  この上限はGoogleの無料枠や他アプリの利用量を検証するものではありません。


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
