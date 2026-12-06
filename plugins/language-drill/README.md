# 言語ドリル（個人用）

現在はタイ語を対象にした、SKILL 3本と補助スクリプトのプラグインです。
MCP本体はこのリポジトリの `src/`、SKILLの原本はこのディレクトリで管理します。
公開マーケットプレイスへは提出しません。既存のMCP・Tunnel接続を再利用できます。

| SKILL | 用途 |
|---|---|
| `practice` | 約10〜30秒のタイ語会話、聞き取り・穴埋め、解答へのフィードバック |
| `setup` | コード・依存・モデル、stdio/HTTP、Tunnel、ChatGPT登録の初期導入 |
| `manage-connection` | 状態確認、接続先・方式・キー変更、更新、停止・削除 |

## Macへ個人用コピーを登録する

Python 3.11以上が必要です。以下はリポジトリ内で実行します。
既に `.venv` がある場合は `.venv/bin/python` を使えます。

```sh
# 既定はプレビュー。まだ何も変更しません。
uv run --all-extras python plugins/language-drill/scripts/install_personal.py

# 個人コピーとmarketplaceエントリを保存
uv run --all-extras python plugins/language-drill/scripts/install_personal.py --apply
```

- コピー先: `~/.codex/plugins/language-drill/`
- 登録先: `~/.agents/plugins/marketplace.json`
- 既存marketplaceの名前・他プラグインは維持し、変更前のJSONを非公開バックアップに保存します。
- 同じ内容の再実行は変更しません。既存コピーが違う内容なら `--update` が必要です。
- 既存MCPの設定、キー、トンネル、稼働プロセスは変更しません。
- `--user-dir /path/to/test-user` を指定すると、そのディレクトリ下へ試験的に登録できます。

ChatGPTを完全終了・再起動して、プラグイン一覧で個人marketplace
（新規作成時は「個人用 言語ドリル」）を選び、言語ドリルをインストールします。
再起動だけでインストール・有効化が完了したとは扱いません。新しい会話でSKILLが見えるか確認してください。
既存marketplaceがある場合は、そのmarketplaceの名前のまま追加されます。

リポジトリ内だけで開発する場合は、同梱の `.agents/plugins/marketplace.json` も利用できます。
これは「Thai Dialogue 開発用」という別の一覧です。個人用との二重インストールは避けてください。

### 登録済みMCPと関連付ける

初回登録は `apps: {}` のため、接続済みMCPの権限を自動で獲得しません。
チャットでMCPを別途選択するか、登録済みカスタムMCPのアプリIDを個人コピーへ関連付けます。
ChatGPTで対象カスタムMCPを開き、URL等から**実際の** `plugin_asdk_app_...` IDを確認してください。
次はそのIDを入力する例です。省略記号をそのまま使わないでください。

```sh
printf '登録済みMCPのアプリID: '
IFS= read -r THAI_MCP_APP_ID
uv run --all-extras python plugins/language-drill/scripts/install_personal.py \
  --mcp-app-id "$THAI_MCP_APP_ID" --update
# プレビューを確認したら、同じコマンドに --apply を付けて保存
```

IDは個人コピーの `.app.json` にだけ書き、Git内の原本は変更しません。
`plugin_asdk_app_...` は `.app.json` の `asdk_app_...` 形式へ正規化します。
アプリIDは接続許可の代わりにはなりません。対象MCP自体のインストール・接続も必要です。

### 更新とロールバック

レビュー済みのブランチ/リリースにcheckoutした後で実行します。

```sh
uv run --all-extras python plugins/language-drill/scripts/install_personal.py --update
uv run --all-extras python plugins/language-drill/scripts/install_personal.py --apply --update
```

既存の個人用アプリIDは維持します。元コピーは `language-drill.backup-...` に保存します。
ChatGPTを再起動し、プラグインを更新/再インストールしてからSKILLを確認してください。
不調ならChatGPTを終了し、出力されたバックアップを元の場所へ戻し、marketplaceも必要に応じて
バックアップから戻してください。他のプラグインの後続変更を消さないよう差分を確認します。

## dotsで使う場合

**Macへの個人marketplace登録だけでは、クラウドのdotsへSKILLは配布されません。**
ローカルのChatGPT Work/Codexで使うか、利用可能なアカウントではプラグインのPersonal画面から
ワークスペースへの非公開共有を行ってください。公式にはワークスペース管理者の権限が必要です。
共有機能の有無・dots側でのSKILL表示・実ツール呼び出しは実環境で検証する必要があります。
このPRではユーザーのMacの設定やワークスペース公開を自動変更しません。

SKILLが使える環境での依頼例:

> 言語ドリルで、初級のカフェの会話を20秒くらいのWayu音声にして、聞き取り問題を出して。
> 台本と答えは私の解答後に見せて。

> Thai Dialogue MCPの状態を確認して。音声生成や設定変更はしないで。

> このMacの既存トンネルを再利用して、HTTP方式でセットアップして。

## 検証の範囲

自動テストは個人登録の設定保全・競合・再実行・アプリID維持、Tunnelコマンドの
パス引用・秘密参照・方式の区別を確認します。ローカルstdio/HTTPのMCPプローブは音声を生成しません。
Macネイティブ、実際のPlatform/Tunnel、ChatGPT/dotsのSKILL読み込み・音声表示、別ユーザー環境は
このテストだけでは検証できません。実施結果はPRの検証欄で区別します。
SKILLの自動選択・出題品質・対話の進行も、実クライアントでのレビュー対象です。

詳細: [セットアップ](references/setup.md)、[接続管理](references/operations.md)、
[出題例](references/drill.md)。

公式資料: [プラグイン形式・個人marketplace](https://developers.openai.com/plugins/build/plugins)、
[SKILL](https://developers.openai.com/plugins/build/skills)、
[Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。
