# Thai Dialogue MCP — dots向けローカル音声合成

dots / ChatGPTがタイ語の会話台本を作り、このMCPがローカルCPUで音声にします。
追加のOpenAI APIキー、従量課金の音声API、別のLLMは不要です。
**ローカルなのは音声合成です。dots / ChatGPTの実行や利用料金は別です。**

```text
利用者「カフェのタイ語会話を20秒くらいで」
  → dotsがタイ語のA/B台本を作る
  → synthesize_thai_dialogue(turns, target_seconds=20)
  → ローカルMMSで合成・実際の秒数を検査
  → WAV音声 + タイ語台本 + 日本語訳 + 発話時刻
```

## 制約

- [Meta MMS Thai](https://huggingface.co/facebook/mms-tts-tha)を使用。モデルのライセンスは
  **CC-BY-NC-4.0（非商用・要帰属表示）**。商用利用する場合は別モデルを選んでください。
- **声は1種類**です。A/Bの台詞を順番に読みます。男女などの異なる声にはなりません。
- 成功時の実測長は**10〜30秒**。指定秒数ぴったりは保証しません。
  範囲外では音声を切らず、dotsに長さと台本の修正比率を返します。
- 初回はモデルのダウンロードに通信が必要です。以降の音声合成はオフライン可能。
- 自然さ・声調・発音の品質はネイティブ話者の確認を推奨します。

## セットアップ

Python 3.11以上と[uv](https://docs.astral.sh/uv/)が必要です。
このプロジェクトのディレクトリで実行します。

```sh
uv sync --locked
uv run thai-dialogue-mcp --download-model
uv run python examples/generate_sample.py
```

LinuxではCPU版PyTorchを使います。GPUは不要です。モデル本体は約145 MB、
Python依存関係も別途ダウンロードされます。出力は`output/`内のWAVとJSONです。
モデルと依存関係を準備した後にオフライン実行する場合:

```sh
THAI_MCP_OFFLINE=1 HF_HUB_OFFLINE=1 uv run --offline thai-dialogue-mcp
```

## dots / ChatGPTとの接続

### ローカルstdio接続を設定できるクライアント

以下は汎用MCP設定の例です。`/absolute/path/thai-dialogue-mcp`を実際の場所に置き換えます。
**ChatGPTの画面へこのJSONを貼る設定手順ではありません。**

```json
{
  "mcpServers": {
    "thai-dialogue": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/thai-dialogue-mcp", "run", "--locked", "thai-dialogue-mcp"],
      "env": {
        "THAI_MCP_OUTPUT_DIR": "/absolute/path/thai-dialogue-mcp/output",
        "THAI_MCP_OFFLINE": "1"
      }
    }
  }
}
```

### ChatGPTのカスタムMCP接続

先にモデルをダウンロードし、Streamable HTTPサーバーを起動します。

```sh
uv run thai-dialogue-mcp --transport streamable-http --host 127.0.0.1 --port 3000
```

ローカルMCPのアドレスは `http://127.0.0.1:3000/mcp` です。
[公式のカスタムMCP接続手順](https://developers.openai.com/api/docs/guides/custom-mcp-server)に従い、
利用環境で対応している**Secure MCP Tunnel**から接続します。
リモートChatGPTに単にlocalhostのURLを登録しても、このPCには届きません。
Tunnelが利用できない場合は、認証付きHTTPSのリモート接続が別途必要です。
この試作にはOAuthサーバーは含みません。公開インターネットへのデプロイは行っていません。

MCPレスポンスは標準の`AudioContent`（base64 WAV）を含みます。
ChatGPT / dotsの実際の音声再生・ファイル表示はクライアントの対応に依存し、未確認です。
`audio_path`は**サーバー側のパス**です。リモート利用者向けのダウンロードURLではありません。
音声表示非対応のクライアントには、接続先での添付ファイル連携かプレイヤーUIを追加してください。

## dotsへの指示例

> タイ語会話の音声を作るときは、まず自然なA/Bの会話台本をタイ文字で作ってください。
> 日本語訳を各発話のtranslation_jaに入れ、synthesize_thai_dialogueを呼び出してください。
> 数字はタイ語の読み方で書いてください。まず4〜8発話で約20秒を目指してください。
> duration_out_of_rangeの場合はsuggested_text_ratioを目安に台本を短く／長くして再試行してください。
> 再試行は2回までとし、失敗時は失敗と伝えてください。
> 成功したら音声、実測秒数、タイ語台本と日本語訳を提示してください。
> 音声はAI生成で、両話者が同じ声であることを明記してください。

台本JSONの例: [`examples/cafe.json`](examples/cafe.json)。

## API

`synthesize_thai_dialogue(turns, target_seconds=20, pause_ms=250)`

- `turns`: 2〜12発話。`speaker`: `A`または`B`を交互に、`text`: タイ文字、
  `translation_ja`: 任意の日本語訳。1発話300文字、合計1200文字まで。
- `target_seconds`: 10〜30の目標値。実測長の許容範囲は常に10〜30秒。
- `pause_ms`: 発話間の無音100〜600ミリ秒。
- 成功: 音声、秒数、ローカルファイルパス、発話開始／終了時刻。
- 範囲外: `isError=true`と`duration_out_of_range`、実測秒数、台本修正比率。

出力は自動削除しません。不要になった`output/`内の音声・台本は手動で削除してください。
`THAI_MCP_OUTPUT_DIR`で保存先、`THAI_MCP_OFFLINE=1`でモデルのネットワーク取得禁止を設定できます。
モデルは特定リビジョン、依存関係は`uv.lock`で固定します。

## 検証

```sh
uv run pytest
uv run ruff check .
uv run python examples/generate_sample.py
```

pytestは実際のMCPプロトコルで、音声データ・秒数・入力検証・範囲外エラーを検証します。
最後のコマンドはstdioで実モデルを呼び、タイ語のサンプル音声を生成します。

この作業環境では、pytest 9件とruffチェック、Streamable HTTPの初期化・ツール検出・
入力検証を確認済みです。実モデルをstdio MCP経由で呼び、モデル取得後のオフライン状態で
カフェの会話音声（20.578秒・16 kHz・モノラルWAV）を生成しました。
ChatGPT / dotsへの実際の登録と、そこでの音声表示は未検証です。
