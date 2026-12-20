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

新規導入では、リリースZIP内の `references/mcp-commit.txt` に記録されたコミットを使う。
ユーザーが明示したPR・版は優先する。既存の接続や作業中のコードは自動で切り替えず、
版が違う場合はその旨を伝える。SKILLだけの更新ではMCP本体を変更しない。

初回のZIPに記録されたコミットは導入時の基準に限る。以後の本体の版は
[接続管理](operations.md) の配置記録を優先し、ZIPの版へ戻さない。
利用者が版の固定を指定した導入先には `git rev-parse --git-path thai-dialogue-pinned` が示す場所に
空の固定マーカーを置く。通常の初回導入でコミットを指定するだけなら固定扱いにしない。

次の例は、リリースZIPから未導入のMCPを新しい保存先に取得する場合に限る。
照合に失敗した場合は依存導入に進まない。旧版や開発用ZIPに記録がないときは、
配布元のコミットまたは利用者の指定版を確認して取得する。

```sh
(
  set -eu
  revision=$(cat "$THAI_DRILL_SKILL/references/mcp-commit.txt")
  test "${#revision}" -eq 40
  printf '%s\n' "$revision" | grep -Eq '^[0-9a-f]{40}$'
  git clone --no-checkout https://github.com/cre-chan/thai-dialogue-mcp.git "$THAI_MCP_REPO"
  git -C "$THAI_MCP_REPO" checkout --detach "$revision"
  test "$(git -C "$THAI_MCP_REPO" rev-parse HEAD)" = "$revision"
)
```

Pythonは3.11、依存はuv.lockに従う。利用するextraをsyncとrunで揃える。
CLTがmacOSと不整合ならAppleのソフトウェアアップデートか公式CLT更新を案内し、CLTを削除しない。

```sh
uv --directory "$THAI_MCP_REPO" sync --locked --all-extras
```

希望された方式だけモデルを準備し、音声の動作を確認する。WayuはCC-BY-NC-4.0、
VachanaのモデルカードはMIT。Geminiは明示指定時だけ使用し、課金状態を推測しない。

```sh
uv --directory "$THAI_MCP_REPO" run --all-extras thai-dialogue-mcp \
  --download-model --provider "$THAI_PROVIDER"
```

## 2-A. Mac内から直接利用する

未登録の場合、AIが `thai-dialogue-mcp-setup` を実行する。既存登録と競合したら無条件に上書きしない。
設定の余分なコピーは残さず、対象項目だけを変更・検証する。

```sh
uv --directory "$THAI_MCP_REPO" run --all-extras thai-dialogue-mcp-setup --provider "$THAI_PROVIDER"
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
  --project-dir "$THAI_MCP_REPO" --provider "$THAI_PROVIDER"
```

このプローブは同じproviderとstdio引数でMCPを起動する。モデルをロードせず、Google APIも呼ばない。
失敗時は段階・HTTPステータス・数値のRetry-After・既知の原因だけを報告し、秘密や生のログは共有しない。
429・認証エラーを自動再試行しない。接続の成功を音声生成成功と扱わない。

最後に、実際に利用するチャットで `list_tts_providers` を呼び、希望方式で10〜30秒の音声を生成する。
音声が画面で表示・再生できるかはユーザーにも確認する。結果は「接続済み」「音声生成済み」
「再生確認待ち」のように、実際に確認した状態を日本語で伝える。
