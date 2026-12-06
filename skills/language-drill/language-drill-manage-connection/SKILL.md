---
name: language-drill-manage-connection
description: Thai Dialogue MCPの接続先・HTTP/stdio・キー・モデル・コードの変更、状態検索・診断、起動・停止・切断・削除を扱う。新規導入はsetup、学習問題はpracticeを使う。
---

# 接続とライフサイクル管理

明示的なユーザー指示を優先し、既に指定された対象や許可を改めて聞かない。
[references/operations.md](../references/operations.md) の共通設定・コマンドと、
[references/setup.md](../references/setup.md) の方式別の起動方法を読む。

## 参照・検索・診断

1. 対象ホスト、リポジトリ、接続名、stdio/HTTP、Tunnelの有無を特定する。
   同名・複数接続があれば、対象が判別できるまで変更しない。
2. ローカル操作ができるなら、既存の名前・参照先・CLIのヘルプを確認する。
   `tunnel-client runtimes list` / `runtimes status <alias> --json`、対象プロファイルの
   `doctor --explain --json` を使う。生の出力を共有する前にキー・個人IDを除く。
   設定全文や環境変数一覧を要求せず、必要な項目だけ取得する。
3. `process_running` / `healthy` / `ready`、ローカルのプローブ、ChatGPTの実ツール呼び出し、
   音声生成、クライアントでの表示を区別する。音声生成やモデル取得は単なる状態確認に含めない。
4. localhostは実行元のPCを指す。クラウドからMacのlocalhostへ届かない問題を、
   APIキーやモデルの再インストールで直そうとしない。必要な実行環境・経路を案内する。

## 追加・更新

- コード更新前にブランチ・コミット・作業ツリーを確認し、対象リリースを記録する。
  編集があるcheckoutへ無条件にpull/resetしない。既存依存・モデルを再利用する。
- 接続先・通信方式・キー変更は、対象を限定し元設定を非公開バックアップへ保存する。
  共有のトンネル・プロファイルを使う別の接続がないか調べる。
- `configure_tunnel.py` は新しいプロファイル名を使って候補を作る。同名プロファイルを上書きしない。
  候補のdoctorを通した後、古いruntimeを停止し、新設定で起動する。同じトンネルのruntimeを並行起動しない。
  失敗したら新runtimeを停止し、旧設定での復旧を試み、復旧結果を報告する。
- HTTP/stdioを変更する場合は理由・起動管理の違いを説明する。HTTPはMCPとTunnelの2プロセス、
  stdioはクライアントがMCP子プロセスを管理する。ユーザーの指定を別方式へ勝手に置き換えない。
- キー変更は秘密値をユーザーがローカルに入力し、同じ参照先を更新するか新しいファイル参照へ変更する。
  キー値はコマンド引数・Git・報告へ含めない。再起動後に実ツールで検証する。
- stdioのCodex設定変更はChatGPTのMCP設定画面を優先できる。ファイルを編集する場合は
  対象の `[mcp_servers."thai-dialogue"]` のみ変更し、TOMLを検証、バックアップして保存する。
- 個人用SKILLの更新はcheckoutの `install_skills.py --apply --update` を使える。
  SKILLの再読み込み後に確認する。ローカルコピーの更新をdotsへの反映と同一視しない。

## 停止・切断・削除

ユーザーの「止める」を「全削除」に拡大しない。対象と共有への影響を特定したうえで、依頼された段階だけ行う。
削除範囲が曖昧なら具体的な対象を示して確認する。既に対象を明示して削除を依頼されている場合は再確認しない。

| 操作 | 範囲 |
|---|---|
| runtime停止 | `runtimes stop <alias>`。プロファイル・キー・OpenAI側トンネルは残る |
| ChatGPTから切断・無効化 | 対象のプラグイン/MCP登録。MCP本体やトンネルの削除とは別 |
| ローカル登録削除 | 対象の個人用SKILLディレクトリ、またはCodexの対象サーバー項目のみ |
| プロファイル/runtime登録削除 | 停止後、CLIの `runtimes rm --help` を確認して対象だけ削除 |
| OpenAI側トンネル削除 | 他の接続への影響を調べ、Platformの該当トンネルを削除。Read/Manageが必要 |
| キー失効・モデル/出力削除 | それぞれ別操作。明示的な依頼がある場合だけ対象を限定して行う |

アンインストールは [references/operations.md](../references/operations.md) の手順に従う。
広い `pkill`、ホームディレクトリの一括削除、CLTの自動削除は行わない。
終了時は変更・理由・接続確認・影響・残した資源・未確認事項をまとめる。
