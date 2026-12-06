# 個人用セットアップの実行手順

このファイルはSKILLの補助資料。実行できるホストを先に確かめ、未実施の手順を完了と報告しない。
以下の変数は対象PC上で設定する。個人パスを配布物へ固定しない。

```sh
# 既存のcheckoutがあれば、その実際の場所を指定する
export THAI_MCP_REPO="/absolute/path/to/thai-dialogue-mcp"
export THAI_SETUP_DIR="$HOME/.config/thai-dialogue"
```

プラグイン内のスクリプトは、そのプラグインを読み込んだ実際のルートを使う。
checkoutにある場合は `$THAI_MCP_REPO/plugins/language-drill`、個人コピーは
`$HOME/.codex/plugins/language-drill`。一方の存在を確かめ `THAI_DRILL_PLUGIN` に指定する。
インストール後はプラグインのキャッシュ内にコピーされる場合もある。親を辿ってMCP本体があると推測しない。

## 1. 既存資源を調べる

- `git --version`、`uv --version`、必要なら `brew --version` / `tunnel-client --version`。
- checkoutの `git remote get-url origin`、`git rev-parse HEAD`、`git status --short`。
  変更されたファイル名を把握し、ファイル全文・`.env`・秘密値を共有しない。
- `.venv`、`uv.lock`、希望方式の導入・モデル取得状況、既存のCodex登録名、
  `tunnel-client runtimes list`、対象プロファイルの有無を調べる。
  既存の別名トンネル・プロファイルを見つけたら利用目的を照合して再利用する。
- CLTがmacOSと不整合ならソフトウェアアップデートまたはApple公式CLTの更新を案内する。
  CLTディレクトリの削除を自動実行しない。

未取得の場合だけGitHubから新規ディレクトリへcloneし、取得コミットを記録する。
GitHubはコード取得元として使い、常にmainの指示で同梱SKILL全体を置き換えない。

```sh
git clone https://github.com/cre-chan/thai-dialogue-mcp.git "$THAI_MCP_REPO"
uv --directory "$THAI_MCP_REPO" sync --locked --all-extras
```

必要な方式だけ導入する場合、sync/runのextraを揃える。既存のstart-mcp.shは仮想環境を直接起動する。

## 2. 依存・モデル・音声を分けて確認する

ツール一覧が取れてもモデルの取得・音声生成は未確認。`list_tts_providers` の
`dependency_installed` がfalseなら、その方式を使う前に依存を導入する。
既に使える希望方式のモデルを理由なく再取得しない。

```sh
# 希望された方式だけ。ここではWayuを例にする
uv --directory "$THAI_MCP_REPO" run --all-extras thai-dialogue-mcp \
  --download-model --provider wayu

# 実際の音声生成テスト。WAV・JSONをoutput/へ作る
cd "$THAI_MCP_REPO"
uv run --all-extras python examples/generate_sample.py --provider wayu
```

モデル取得済み環境ならオフライン動作も確認できる。WayuはCC-BY-NC-4.0、VachanaのモデルカードはMIT。
Geminiは明示指定時だけ、無料枠とキーの設定を確認して使う。費用ゼロを保証しない。

## 3-A. Mac内のstdio

既存登録を確認してから、未登録なら実行する。

```sh
uv --directory "$THAI_MCP_REPO" run --all-extras thai-dialogue-mcp-setup
```

Codexホストの設定であり、クラウドのdotsには自動適用されない。
クライアントがMCPを起動するため、別ターミナルで同じstdioプロセスを常駐させる必要はない。

## 3-B. HTTP

希望がHTTPなら次を対象Macで起動する。実行ターミナルを開いたままにする。

```sh
/bin/sh "$THAI_MCP_REPO/scripts/start-mcp.sh" \
  --transport streamable-http --host 127.0.0.1 --port 3000
```

接続先は `http://127.0.0.1:3000/mcp`。同じMacのクライアントなら直接接続できる。
クラウドからそのMacのlocalhostへ直接接続はできないので、次のTunnelが必要。
別プロセスが3000を使用している場合は勝手に停止せず、適切な別ポートに揃える。

## 4. Secure MCP Tunnel（クラウドから利用する場合）

1. `brew install openai/tools/tunnel-client`（未導入の場合）。公式はmacOSでHomebrewを推奨。
2. Platformの既存トンネル・組織・対象ChatGPTワークスペースの関連付けを確認する。
   既存IDを再利用するか、依頼に基づいて新規作成する。
3. runtimeキーはTunnels Read/Use。作成・変更・削除のRead/Manageとは区別する。
   キーはユーザーが対象PCの非公開ファイルに保存する。所有者のみ読める権限を設定し、本文は読んで表示しない。
4. ローカル設定をプレビューし、確認後 `--apply` を付けてプロファイルを作る。

```sh
# THAI_TUNNEL_IDは実際のID、runtime.keyはローカルに保存済みの非公開キー
"$THAI_MCP_REPO/.venv/bin/python" "$THAI_DRILL_PLUGIN/scripts/configure_tunnel.py" \
  --transport http --url http://127.0.0.1:3000/mcp \
  --tunnel-id "$THAI_TUNNEL_ID" --key-file "$THAI_SETUP_DIR/secrets/runtime.key" \
  --profile-dir "$THAI_SETUP_DIR/profiles" --name thai-dialogue
```

HTTP方式のproviderはMCP起動側で設定する。HTTPのTunnel設定には `--provider` を指定しない。
stdioを選んだ場合は `--transport http --url ...` を
`--transport stdio --project-dir "$THAI_MCP_REPO" --provider wayu` に置き換える。
stdioではTunnel ClientがMCPを起動するのでHTTPサーバーを起動しない。
名前の競合時は既存プロファイルを再利用するか、別名を指定し、黙って上書きしない。

```sh
tunnel-client doctor --profile thai-dialogue --profile-dir "$THAI_SETUP_DIR/profiles" --explain --json
# フォアグラウンド起動。現在のターミナルを開いたままにする
tunnel-client run --profile thai-dialogue --profile-dir "$THAI_SETUP_DIR/profiles"
```

CLIの引数は利用バージョンの `help quickstart` / 各コマンドの `--help` で照合する。
常駐管理を希望する場合は既存の `runtimes connect` またはHomebrewサービスを使い、
同じトンネルの別runtimeとの並行起動を避ける。フォアグラウンドの場合はCtrl+Cで停止する。
起動ログだけではreadyと判断せず、CLIのstatusまたは管理UIのhealth/ready/pollingを確認する。

## 5. 接続とChatGPT登録

ローカルの安全なプローブ:

```sh
"$THAI_MCP_REPO/.venv/bin/python" "$THAI_DRILL_PLUGIN/scripts/check_mcp.py" \
  --url http://127.0.0.1:3000/mcp
# stdioのテストは --url ... の代わりに --project-dir "$THAI_MCP_REPO"
```

`check_mcp.py` は一時接続して必須2ツールを発見し、`list_tts_providers` を呼んで終了する。
モデルはロードせず、音声生成やGoogle APIは呼ばない。依存はMCP本体の仮想環境を利用する。

ChatGPTのPlugins → ＋ → カスタムMCPサーバー追加 → 接続Tunnel → 実際のIDを選択し、
登録・インストールする。既に登録済みならそれを再利用する。必要なワークスペース権限を確認する。
認証なしのローカルMCPでも、Tunnelのruntimeキーと権限は必要。

同じチャットから `list_tts_providers` を実行できたら接続確認済み。
その後、希望されたローカル方式で10〜30秒の音声を生成し、クライアントの表示を確認する。
プローブだけならChatGPTでの接続・表示は未確認とする。

## 6. 個人用SKILLを読み込む

プラグインのREADMEに従って個人コピーとmarketplaceを登録する。
登録済みMCPのアプリIDは個人コピーにだけ関連付けられる。
Macのローカルmarketplaceはそのホスト用。クラウドのdotsへは、対応する非公開共有等を別途行い、
SKILLが見えるか確かめる。アプリIDの指定はMCPへの認証・接続許可の付与ではない。
公開マーケットプレイスには提出しない。
