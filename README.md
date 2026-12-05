# Thai Dialogue MCP — Wayu / Vachana / Gemini

dots / ChatGPTが作ったタイ語のA/B台本を、**参照音声なし**で音声化するMCPです。
音声合成を3方式から選べます。台本生成用の追加LLMは不要です。

| `provider` | 実行先 | 声 | 利用条件 |
|---|---|---|---|
| `wayu`（既定） | ローカルCPU | 男女・年齢別12種類 | 重みはCC-BY-NC-4.0 |
| `vachana` | ローカルCPU / ONNX | 女性2種類・男性2種類 | モデルカードはMIT表記 |
| `gemini` | Gemini Developer API | Fola / Charonなどのプリセット | Free-tierプロジェクトのAPIキーが必要 |

**Geminiのモデル名:** ご提示のサンプルと同じ `gemini-3.8-flash-tts` を使います。
[Googleの言語対応表](https://aistudio.google.com/docs/speech-generation#languages)では
タイ語はFlash TTSに対応し、`gemini-3.8-flash-lite-tts`は対象外です。
Flash-Liteを設定した場合は、黙って切り替えずエラーを返します。

## インストールと起動

[uv](https://docs.astral.sh/uv/)が必要です。Wayuの依存ライブラリの互換性に合わせて
**Python 3.11 / NumPy 1.x**を固定しています。uvは必要なPythonを取得できます。
以下はこのリポジトリのディレクトリで実行します。

```sh
# 3方式をインストール
uv sync --locked --all-extras

# 初回のモデル取得。Vachanaは4音声を準備します。
uv run --all-extras thai-dialogue-mcp --download-model --provider wayu
uv run --all-extras thai-dialogue-mcp --download-model --provider vachana

# stdio MCP起動。既定はWayuです。
uv run --all-extras thai-dialogue-mcp

# 既定をVachanaに変更
uv run --all-extras thai-dialogue-mcp --provider vachana
```

`--provider`は、このプロジェクトのプログラムへ渡す引数です。
`uv run --provider wayu`ではなく、間に実行するプログラム名を入れてください。

```sh
# Wayuのサンプル音声を生成して試す
uv run --all-extras python examples/generate_sample.py --provider wayu

# Wayuを既定にしてMCPサーバーを起動する
uv run --all-extras thai-dialogue-mcp --provider wayu
```

MCPサーバーはクライアントからの呼び出しを待つため、起動だけでは音声を生成しません。
単体で音声を試す場合はサンプル生成コマンドを使ってください。

必要な方式だけ入れることもできます。例: `uv sync --locked --extra vachana`。
その場合、起動時にも`uv run --extra vachana thai-dialogue-mcp`のように同じextraを指定します。
複数方式を使うときは必要なextraをまとめて指定するか、`--all-extras`を使ってください。
uv sync/runは指定しなかった方式の依存を削除することがあります。

LinuxのWayuにはCPU版PyTorchを使用します。VachanaとGeminiだけならPyTorchは不要です。
**Intel Mac（x86_64）ではPyTorch 2.2.2を自動選択**します。新しいPyTorchにはIntel Mac用の
wheelがないため、Apple Silicon・Linux等とは依存を分けています。
lockfile生成時にもIntel Mac向けのwheelがあることを確認する設定を入れています。
Intel Macで古いlockfileのPyTorchインストールに失敗した場合は、このPRのブランチで更新してください。

```sh
git pull --ff-only
uv sync --locked --all-extras
uv run --all-extras python examples/generate_sample.py --provider wayu
```

依存関係・Wayu推論コード・ローカルモデルはlockfileとコミットで固定しています。
モデル等は`.cache/`、生成結果は`output/`に保存します。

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

## dots / ChatGPTとの接続

### MacのChatGPTデスクトップアプリに自動設定する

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
クラウドから直接呼び出したい場合は、後述のTunnel/リモート接続が別途必要です。

まずdotsに「このMacでthai-dialogueのlist_tts_providersを呼んで」と頼み、
3方式が表示されたら「Wayuで20秒くらいのタイ語会話を音声にして」と依頼してください。
モデル準備はインストールと起動の節、Geminiのキー設定は無料枠の節を参照してください。
セットアップはキーの値を設定ファイルに保存せず、起動環境の`GEMINI_API_KEY`を転送する設定のみ追加します。
MacのGUI起動環境にキーがない場合は、ChatGPTのMCP設定で環境変数を設定してください。

### 手動設定・その他のクライアント

以下はローカルstdioクライアント向けの汎用MCP設定例です。パスを置き換えてください。
ChatGPTの画面にこのJSONを貼る設定手順ではありません。

```json
{
  "mcpServers": {
    "thai-dialogue": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/thai-dialogue-mcp", "run", "--locked", "--all-extras", "thai-dialogue-mcp"],
      "env": {
        "THAI_MCP_PROVIDER": "wayu",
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
[公式手順](https://developers.openai.com/api/docs/guides/custom-mcp-server)に従い、
対応環境ではSecure MCP Tunnelから接続します。リモートChatGPTにlocalhostを登録するだけでは
このPCに届きません。Tunnel非対応の場合は認証付きHTTPS接続が別途必要です。
この実装にはOAuthサーバーは含みません。

応答には標準の`AudioContent`（base64 WAV）を含みます。
ChatGPT / dotsでの再生・添付表示はクライアントの対応に依存します。
`audio_path`は**サーバー側のパス**で、リモート利用者向けダウンロードURLではありません。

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
Geminiへの呼び出しはオフラインモードでは拒否します。

```sh
THAI_MCP_OFFLINE=1 uv run --offline --all-extras thai-dialogue-mcp
```

| 変数 | 既定値・用途 |
|---|---|
| `THAI_MCP_PROVIDER` | `wayu`。`--provider`が優先 |
| `THAI_MCP_OUTPUT_DIR` | `output`。WAV・JSON・Gemini利用カウンター |
| `THAI_MCP_CACHE_DIR` | 出力先の親の`.cache`。既存の`HF_HOME`等を優先 |
| `THAI_MCP_OFFLINE` | `1`でキャッシュのみ・Gemini禁止 |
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
