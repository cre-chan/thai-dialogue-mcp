# 開発とレビュー

- 利用者向けREADMEには、SKILLの取得・選択・AIへの依頼・動作確認の操作を書く。
  開発の進捗、PRの検証報告、checkoutやレビュー済みコミットの選択を利用者に求めない。
- SKILLの名称は `language-drill-practice`、`language-drill-setup`、
  `language-drill-manage-connection` の全称を使う。
- 個人用SKILLの導入・診断・TunnelのMCP子プロセスはstdio専用。
  HTTP接続の入口やURL引数を補助ツールへ追加しない。
- 既定のプレビューでは書き込み・MCP依存の同期・モデル取得をしない。
  SKILLはZIPで配布し、専用インストーラを追加しない。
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
開発用にSKILLだけを試す場合は、配布ZIPを一時ディレクトリへ展開する。

コードの取得・更新時はorigin、作業ツリー、使用コミットを確認する。変更中のcheckoutへreset/cleanしない。
レビュー済みコミットを選ぶ作業は開発側で行い、利用者の更新条件にしない。

```sh
python3 scripts/build_skill_bundle.py
uv run --all-extras pytest -q
uv run --all-extras ruff check .
git diff --check
```

配布原本は `skills/language-drill/`。ZIPとSHA-256は `dist/` に生成し、Gitに追加しない。
SKILL、参照資料、補助スクリプトを変更したら、同じ入力から同じZIPができることと、
展開後の参照がSKILL内で解決することをテストする。
`python3 -m unittest discover -s tests -p test_skill_bundle.py` は標準ライブラリだけで動く。
音声の任意依存なしの環境では、基本依存・開発依存でSKILL関連を検証できる。
実モデルやGoogle SDKの未導入でスキップされたテストは、成功数に含めない。

Macのローカルアクセスの許可画面、実Tunnel、ChatGPT/dotsでの
SKILL選択・音声表示は別途実機で検証する。実施済みと未確認をPR本文に明記する。

## 互換性の記録

- 新しいリリースの準備時と追加検証後に、mainの `compatibility.json` をPRで更新する。
  キーはSKILLを配布したタグ。対象の本体タグを、確認した結果に従い `compatible` または
  `incompatible` の一方だけに記載する。未検証の組み合わせは両方から省く。過去のSKILLも対象にする。
- タグの一致だけで互換としない。ZIP内の手順と必要なMCPツール名・引数・返却値を照合し、
  導入・接続・学習の確認範囲をPRに記録する。実機での音声再生の可否とは区別する。
- 公式タグは移動しない。ZIPの `references/mcp-commit.txt` はSKILLの識別用であり、
  現在稼働中のMCP本体のバージョンではない。互換性一覧をZIPに複製しない。

## SKILLのリリース

- 通常のビルドは開発用。配布版を再現するには、対象のクリーンな作業ツリーで
  `python3 scripts/build_skill_bundle.py --revision "$(git rev-parse HEAD)"` を実行する。
- PRではビルドと検証だけを行う。リリース担当者が公開対象のコミットに
  `v<メジャー>.<マイナー>.<パッチ>` 形式のタグを付けてpushすると、GitHub Actionsが
  検証済みのZIPと `.zip.sha256` をGitHub Releasesに添付する。リリースは手動で先に作成しない。
- 初回の公開後、最新版とタグ固定の両方でZIPを取得し、同じタグのチェックサムを
  `shasum -a 256 -c language-drill-skills.zip.sha256` で確認する。
  `references/mcp-commit.txt` とタグのコミットの一致を確認する。
