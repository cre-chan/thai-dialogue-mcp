# AIが実行するセットアップ手順

ユーザーの希望と既存の許可を優先する。本人に渡すのはキー入力・ログイン・画面認証などの操作だけとし、
実行できるコマンドを一つずつユーザーに転記させない。対象Macで実行できない場合は、その事実と必要な
ローカルアクセスだけを案内し、クラウド側へのインストールをMacでの完了と報告しない。

## 実行場所と接続経路

- Mac内で実行するChatGPT/Codexから使う: ローカルstdio。Tunnelもそのキーも導入しない。
- クラウドのチャットからMacのMCPを呼ぶ: Tunnelを利用し、その内側のMCPもstdio。
- 既存接続が目的を満たすなら再利用する。使い方が不明な場合だけ、上のどちらかを確認する。

AIが対象Mac上で実際の保存先・方式・プロファイル名・providerを把握し、以後同じ値を使う。

```sh
export THAI_MCP_REPO="/absolute/path/to/thai-dialogue-mcp"
export THAI_SETUP_DIR="$HOME/.config/thai-dialogue"
export THAI_PROFILE="thai-dialogue"
export THAI_PROVIDER="wayu"
```

補助ツールの場所 `THAI_DRILL_SKILL` は、読み込んだSKILLの実際のルートを使う。
例は `$HOME/.agents/skills/language-drill-setup`。開発用のcheckoutをユーザーに要求しない。

## 1. 既存資源と依存

uv、Git、対象MCP、希望モデルの準備状況、登録済みサーバー名を確認する。Tunnelを使うときだけ
Tunnel Client・既存プロファイル・runtimeを確認する。秘密値を含む設定全文や環境変数一覧を表示しない。
モデルのキャッシュがあるだけでは推論成功としない。使える資源は再利用する。

MCPコードが未取得ならAIが公式リポジトリを取得し、必要な依存を入れる。
ユーザーがPRや特定の配布版を指定した場合はそのコードを使用する。
Pythonは3.11、依存はuv.lockに従う。`THAI_PROVIDER` は `wayu`、`vachana`、`gemini` のいずれか。
選んだ方式の依存だけを追加する。`--inexact` で既存の他方式の依存を残し、起動時は
`--no-sync` で準備済みの環境を使う。取得済みのリポジトリではcloneを省く。
CLTがmacOSと不整合ならAppleのソフトウェアアップデートか公式CLT更新を案内し、CLTを削除しない。

```sh
git clone https://github.com/cre-chan/thai-dialogue-mcp.git "$THAI_MCP_REPO"
uv --directory "$THAI_MCP_REPO" sync --locked --inexact --no-dev --extra "$THAI_PROVIDER"
```

WayuはCC-BY-NC-4.0、VachanaのモデルカードはMIT。Geminiは明示指定時だけ使用し、
課金状態を推測しない。Geminiにはローカルモデルがないため、次の取得・確認は両方省く。

Wayu・Vachanaでは、まず次のコマンドで既存キャッシュだけでモデルを準備できるか確認する。
ここでの `--offline` はMCPに渡す。成功すればオンライン取得を省く。

```sh
uv --directory "$THAI_MCP_REPO" run --no-sync thai-dialogue-mcp \
  --download-model --provider "$THAI_PROVIDER" --offline
```

モデルが不足していて取得が許可されている場合だけ、次のコマンドで準備する。
続いて上のオフライン確認を再実行し、成功してから登録する。認証エラーや429は自動再試行しない。

```sh
uv --directory "$THAI_MCP_REPO" run --no-sync thai-dialogue-mcp \
  --download-model --provider "$THAI_PROVIDER"
```

新規のローカル登録、Tunnelの子プロセス、診断はいずれもWayu・Vachanaでは
`--offline` を付けて起動する。Geminiはオンラインで起動する。既存登録を再利用する場合は、
実際の引数とキャッシュの場所を確認し、異なる設定を無断で上書きしない。

## 2-A. Mac内から直接利用する

未登録の場合、AIが `thai-dialogue-mcp-setup` を実行する。保存前に子プロセスで既定方式と
選択した方式の依存を確認する。既存登録と競合したら無条件に上書きしない。
設定の余分なコピーは残さず、対象項目だけを変更・検証する。

```sh
uv --directory "$THAI_MCP_REPO" run --no-sync thai-dialogue-mcp-setup --provider "$THAI_PROVIDER"
```

クライアントがstdioプロセスを起動する。ユーザーに別サーバーを常駐させる操作を求めない。
この経路を使う場合は次のTunnel手順を飛ばす。

## 2-B. クラウドからTunnel経由で利用する

未導入の場合だけ `brew install openai/tools/tunnel-client` を実行する。
既存トンネル・対象Platform組織とChatGPTワークスペースの関連付けを確認する。
作成・変更・削除のRead/Manage権限と、維持用キーのRead/Use権限を区別する。

### キーの選択と入力

既存キーがある場合は「再利用」「更新」「接続専用の別キー」のどれを望むか、既に与えられた指示から判断する。
不明なら共有への影響を示して選んでもらう。再利用ならファイルを変更しない。
更新なら発行元で新しいキーを用意して別の入力先へ保存する。既存キーのバックアップは作らない。
新接続の確認後、旧キーが他に使われていなければ発行元で失効させ、古い入力ファイルを削除する。
共用キーは残し、その理由を報告する。

入力先を決めたらAIが新規ファイルを用意し、テキストエディットで開く。
`prepare_key_file.py` は既存の非空ファイルを上書きせず、ディレクトリ700・ファイル600を確認する。
キー本文は読み取らず、存在・サイズ・所有者・権限だけを使う。

```sh
export THAI_KEY_FILE="$THAI_SETUP_DIR/secrets/runtime.key"
"$THAI_MCP_REPO/.venv/bin/python" "$THAI_DRILL_SKILL/scripts/prepare_key_file.py" \
  --path "$THAI_KEY_FILE" --open
```

ユーザーには「開いたファイルへキーの値だけを貼り付け、標準テキストで保存してください」と伝える。
保存後はAIが `--check` で内容を表示せず権限と非空を再確認する。

```sh
"$THAI_MCP_REPO/.venv/bin/python" "$THAI_DRILL_SKILL/scripts/prepare_key_file.py" \
  --path "$THAI_KEY_FILE" --check
```

### プロファイルと起動

実際のトンネルIDを `THAI_TUNNEL_ID` に設定し、キー値ではなくファイル参照を渡す。
同名プロファイルがあれば再利用するか別名を `THAI_PROFILE` に設定する。
作成・診断・起動・停止・状態確認で選択した名前を変えない。

```sh
"$THAI_MCP_REPO/.venv/bin/python" "$THAI_DRILL_SKILL/scripts/configure_tunnel.py" \
  --project-dir "$THAI_MCP_REPO" --provider "$THAI_PROVIDER" \
  --tunnel-id "$THAI_TUNNEL_ID" --key-file "$THAI_KEY_FILE" \
  --profile-dir "$THAI_SETUP_DIR/profiles" --name "$THAI_PROFILE"
```

AIがプレビューを確認し、同じコマンドに `--apply` を付けて作成する。CLIの引数は実バージョンのヘルプで照合する。
診断・フォアグラウンド起動の例:

```sh
tunnel-client doctor --profile "$THAI_PROFILE" --profile-dir "$THAI_SETUP_DIR/profiles" --explain
tunnel-client run --profile "$THAI_PROFILE" --profile-dir "$THAI_SETUP_DIR/profiles"
```

常駐管理を選んだ場合も、同じ `THAI_PROFILE` をruntimeのaliasとしてstatus/stopまで使う。
既存runtimeがある場合はその実際のaliasを維持する。複数runtimeを同じトンネルで並行起動しない。
AIが構造化結果を解析するときだけ `--json` を付ける。ユーザー向けのコマンドや説明は通常表示と日本語を使う。

ChatGPTのPluginsでカスタムMCPを追加し、接続Tunnelと実際のIDを選ぶ。既存登録があれば再利用する。
本人が必要な認証・同意を終えた後、AIが実ツールの呼び出しを確認する。

## 3. 設定した子プロセスと同じ構成で診断する

```sh
"$THAI_MCP_REPO/.venv/bin/python" "$THAI_DRILL_SKILL/scripts/check_mcp.py" \
  --project-dir "$THAI_MCP_REPO" --provider "$THAI_PROVIDER" --json
```

このプローブは同じproviderとstdio引数でMCPを起動する。モデルをロードせず、Google APIも呼ばない。
対象方式の `dependency_installed` も確認する。未導入なら手順1でその方式だけを準備する。
失敗時は段階・HTTPステータス・数値のRetry-After・既知の原因だけを報告し、秘密や生のログは共有しない。
429・認証エラーを自動再試行しない。接続の成功を音声生成成功と扱わない。

最後に、実際に利用するチャットで `list_tts_providers` を呼び、希望方式で10〜30秒の音声を生成する。
音声が画面で表示・再生できるかはユーザーにも確認する。結果は「接続済み」「音声生成済み」
「再生確認待ち」のように、実際に確認した状態を日本語で伝える。
