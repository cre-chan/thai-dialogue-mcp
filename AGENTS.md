# 開発とレビュー

- 利用者向けREADMEには、SKILLの取得・選択・AIへの依頼・動作確認の操作を書く。
  開発の進捗、PRの検証報告、checkoutやレビュー済みコミットの選択を利用者に求めない。
- SKILLの名称は `language-drill-practice`、`language-drill-setup`、
  `language-drill-manage-connection` の全称を使う。
- 個人用SKILLの導入・診断・TunnelのMCP子プロセスはstdio専用。
  HTTP接続の入口やURL引数を補助ツールへ追加しない。
- 既定のプレビューでは書き込み・MCP依存の同期・モデル取得をしない。
  SKILLの入口には標準ライブラリだけで動くPythonか同梱のMac用GUI手順を使う。
- 更新・削除で永続的なバックアップを作らない。キーの値を複製しない。
  実行中の置換に用いる一時ファイルは成功・失敗ともに片付ける。
- 設定変更後は対象接続と同じprovider・起動引数で診断する。
  例外やCLI出力はそのまま表示せず、失敗段階・HTTPステータス・数値Retry-After・終了コード・
  既知の原因コードだけを取り出す。生のstdout/stderr、レスポンス本文、URL、キーを出さない。
- 既存の利用者の編集は維持する。検証は一時ディレクトリで行い、ユーザーのMacや実トンネルを
  変更したことにしない。MCP接続、実音声、クライアントの再生を別々に確認する。
- レビューコメントを修正する依頼がない間は、レビュー中のPRへ追加pushしない。
  依頼された修正は最新headを確認してまとめてpushし、指摘ごとに事実を返信する。
  ユーザーのレビュー下書きを送信・削除せず、PRを勝手にマージしない。

## 作業と検証

リポジトリの原本は `skills/language-drill/`。Macの保存先は `~/.agents/skills/`。
開発用にSKILLだけを試す場合:

```sh
python3 skills/language-drill/scripts/install_skills.py --skills-dir /tmp/language-drill-test
python3 skills/language-drill/scripts/install_skills.py --skills-dir /tmp/language-drill-test --apply
```

コードの取得・更新時はorigin、作業ツリー、使用コミットを確認する。変更中のcheckoutへreset/cleanしない。
レビュー済みコミットを選ぶ作業は開発側で行い、利用者の更新条件にしない。

```sh
python3 scripts/build_skill_bundle.py
uv run --all-extras pytest -q
uv run --all-extras ruff check .
git diff --check
```

配布ZIPは `skills/language-drill/download/language-drill-skills.zip`。
SKILL、参照資料、補助スクリプト、Install.applescriptを変更したら再生成し、
同じ入力から同じZIPができることと、展開後の参照がSKILL内で解決することをテストする。
音声の任意依存なしの環境では、基本依存・開発依存でSKILL関連を検証できる。
実モデルやGoogle SDKの未導入でスキップされたテストは、成功数に含めない。

MacのScript EditorでのGUI導入、ローカルアクセスの許可画面、実Tunnel、ChatGPT/dotsでの
SKILL選択・音声表示は別途実機で検証する。実施済みと未確認をPR本文に明記する。
