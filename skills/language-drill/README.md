# 言語ドリル（個人用SKILL）

タイ語の学習とMCPの導入・運用を支える、3つのSKILLです。
MCP本体はこのリポジトリの `src/`、SKILLの原本と補助ファイルはこのディレクトリで管理します。

| SKILL | 用途 |
|---|---|
| `language-drill-practice` | 約10〜30秒のタイ語会話、聞き取り・穴埋め、解答へのフィードバック |
| `language-drill-setup` | コード・依存・モデル、stdio/HTTP、Tunnel、ChatGPT登録の初期導入 |
| `language-drill-manage-connection` | 状態確認、接続先・方式・キー変更、更新、停止・削除 |

## Macへ導入する

Python 3.11以上が必要です。以下はリポジトリ内で実行します。
既に `.venv` がある場合は `.venv/bin/python` を使えます。

```sh
# 既定はプレビュー。まだ何も変更しません。
uv run --all-extras python skills/language-drill/scripts/install_skills.py

# ~/.agents/skills/ に3つのSKILLを保存
uv run --all-extras python skills/language-drill/scripts/install_skills.py --apply
```

それぞれのSKILLの中に、必要な参照資料と補助スクリプトもコピーします。
導入後の相対リンクは、そのSKILL内だけで解決できます。
他のSKILL、MCP設定、キー、トンネル、稼働プロセスは変更しません。
同じ内容の再実行は変更せず、違う内容が既にある場合は `--update` が必要です。
`--skills-dir /path/to/test-skills` で別の保存先も指定できます。

保存後はそのMacのChatGPT/CodexでSKILLの一覧を確認してください。Codexでは `/skills` や `$` で
指定できます。反映されない場合はアプリを再起動します。
このインストールは、MCPへの接続や権限を自動で設定するものではありません。

## 更新と削除

レビュー済みのコードへcheckoutした後、次を実行します。

```sh
uv run --all-extras python skills/language-drill/scripts/install_skills.py --update
uv run --all-extras python skills/language-drill/scripts/install_skills.py --apply --update
```

旧コピーはSKILLの検出先の外、既定では `~/.agents/skill-backups/` に保存します。
復元する場合は対象SKILLだけをそのバックアップへ戻してください。
削除も対象の `~/.agents/skills/language-drill-*` の3ディレクトリに限定し、
他のSKILLやMCP・トンネル・モデル・生成物をまとめて削除しないでください。

## 利用例

> language-drill-practiceで、初級のカフェの会話を20秒くらいのWayu音声にして、聞き取り問題を出して。
> 台本と答えは私の解答後に見せて。

> language-drill-manage-connectionで、Thai Dialogue MCPの状態を確認して。音声生成や設定変更はしないで。

> language-drill-setupで、このMacの既存トンネルを再利用して、HTTP方式でセットアップして。

既存MCPを使う場合は、そのチャットで対象のThai Dialogue MCPを選択してください。
**MacへのSKILL導入だけでは、クラウドのdotsへSKILLは反映されません。**
SKILLを導入したホストのChatGPT/Codexで利用し、クラウド側での読み込みは別途確認します。
同じチャットにMCPが接続されていても、Macのコマンド実行権限を得たことにはなりません。

## 検証の範囲

自動テストは他のSKILLの保全、同梱資源の参照、再実行、競合、更新バックアップ、
Tunnelコマンドのパス引用・秘密参照・方式の区別を確認します。
ローカルstdio/HTTPのMCPプローブは音声を生成しません。
Macネイティブ、実際のPlatform/Tunnel、ChatGPT/dotsのSKILL読み込み・音声表示、
SKILLの自動選択・出題品質・対話の進行は実クライアントでの確認が必要です。
実施結果はPRの検証欄で区別します。

詳細: [セットアップ](references/setup.md)、[接続管理](references/operations.md)、
[出題例](references/drill.md)。

公式資料: [個人用SKILLの保存先](https://learn.chatgpt.com/docs/build-skills)、
[Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。
