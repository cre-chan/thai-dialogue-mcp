# 共通設定と接続管理

## 設定の所在

| 資源 | 既定の場所/管理者 |
|---|---|
| SKILL原本 | GitHub checkoutの `plugins/language-drill/` |
| 個人用コピー | `~/.codex/plugins/language-drill/`（installerのuser-dirから相対） |
| 個人marketplace | `~/.agents/plugins/marketplace.json` |
| ローカルstdio登録 | `CODEX_HOME/config.toml`、未設定なら `~/.codex/config.toml` |
| Tunnelプロファイル | 例 `~/.config/thai-dialogue/profiles/`。既存CLIの実際のprofile_pathを優先 |
| runtimeキー参照 | 例 `file:~/.config/thai-dialogue/secrets/runtime.key`。実設定では絶対パスを使う |
| 生成物/モデル | MCP checkoutの `output/` / `.cache/`。環境変数で変更されている可能性あり |
| OpenAI側トンネル/関連付け | 利用するPlatform組織とChatGPTワークスペース |

APIキーはGit・スキル・引数に値を書かず、`file:` または環境変数参照で扱う。
キーの存在・サイズ・権限だけを確認し、本文をprint/catしない。
Gemini用キーとTunnel用キーは別物。キー値の保存/更新はユーザーがローカルで行う。
トンネルIDは認証情報ではないが個人設定として扱い、配布物へ固定しない。

## 読み取り専用で最初に確認すること

1. どのコンピューターか、ローカル/クラウド、どの接続・プロファイルか。
2. ローカル実行権限の有無、uv / Tunnel Clientの存在・バージョン。
3. 対象checkoutのコミット・変更、設定名・通信方式・キー参照の有無。
4. 対象CLIの `--help`。手順例のCLIバージョンと異なる場合は利用環境を優先。

```sh
tunnel-client runtimes list
tunnel-client runtimes status thai-dialogue --json
tunnel-client doctor --profile thai-dialogue --profile-dir "$THAI_SETUP_DIR/profiles" --explain --json
```

`runtimes status` はCLI管理runtime用。フォアグラウンドrunやHomebrewサービスを
管理しているときは、そのプロセスの管理UI・サービス状態も調べる。
`process_running=true` だけでは接続済みとしない。`healthy` と `ready`、実際のMCP呼び出しを照合する。
CLTのエラーはAppleの更新を案内し、削除コマンドで自動修復しない。

## 更新・方式変更

1. 既存の別接続が同じTunnelやキーを使っていないか確認し、元設定を非公開バックアップへ保存する。
2. `configure_tunnel.py` で別名プロファイルに候補を作る。HTTP/stdioを明示する。
3. 候補をdoctorで検証。稼働中の旧runtimeを特定して停止する。
4. 候補で起動しreadyと実ツールを確認。失敗時は候補を停止して旧設定へ戻す。
5. 旧設定/キーの削除は別の依頼として扱う。

APIキーを更新した場合はプロセスも再起動して検証する。Googleの有料利用へ自動変更しない。
HTTPの既定providerを変えるときはMCP側の起動引数を変更して再起動する。
コードを更新する場合は、ユーザーの編集を維持できる方法を選び、適用前後のコミットを報告する。

## 停止・削除

停止だけを頼まれた場合、CLI管理なら対象aliasの `runtimes stop`、フォアグラウンドならCtrl+C、
Homebrew管理なら該当サービスのstopを使う。広いプロセス名で一括killしない。
stdioは親クライアント停止で子プロセスも終了する。HTTPのMCPはTunnelと別に停止する。

個人用プラグインをアンインストールする場合:

1. ChatGPTのプラグイン画面で言語ドリルだけをアンインストールする。
2. 必要なら `~/.agents/plugins/marketplace.json` をバックアップし、`plugins[]` 内の
   名前 `language-drill` かつsourceが該当個人コピーを指すエントリだけを削除する。
   他のエントリとmarketplaceそのものは残し、JSONを検証して保存する。
3. 個人コピーのフォルダだけを削除する。アプリ関連付けが必要なら復元できるバックアップを残す。
4. これはMCPサーバー・トンネル・キー・モデル・生成WAVを削除しない。それらは別操作として対象を指定する。

OpenAI側トンネルを削除する場合は、Platformの該当組織・ID・共有への影響を照合する。
Read/Manage権限を使って該当トンネルだけを削除する。維持用のキーを管理者キーへ置き換えない。
キーの失効はそのキーを使う他のプロセスへも影響する。モデル・出力の削除と混同しない。

## 報告形式

| 確認項目 | 結果 |
|---|---|
| 変更した資源/理由 | 実際に実行した操作だけ |
| ローカルプローブ | 成功・失敗・未実施 |
| Tunnelのready | 成功・失敗・未実施/対象外 |
| ChatGPT/dotsの実ツール | 成功・失敗・未実施 |
| 方式ごとの実音声 | 実測秒数・エラー・未実施 |
| クライアントの音声表示 | 確認済み・未確認 |
| 残した資源/復旧方法 | プロファイル、停止状態、バックアップ、次の操作 |

公式: [Tunnel管理](https://platform.openai.com/settings/organization/tunnels)、
[CLI](https://github.com/openai/tunnel-client)、
[ChatGPT Plugins](https://chatgpt.com/plugins)。
