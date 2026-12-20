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

## PRレビューの開始と送信（Submit）

1. **開始前に確認する。** 対象PRとレビュー範囲を示し、「このPRのレビューを開始してよいですか？」と聞く。
   ユーザーの回答を待ち、明確な承認を得てからレビューを開始する。
2. **行コメントは下書きにする。** 操作前に下書き保存と即時公開を区別し、保存後に未送信であることを確認する。
   下書きとして保存できない場合は、GitHubに投稿せず、チャットでコメント案を提示する。
   レビュー開始の承認や「コメントを付けて」という依頼を、Submitの承認とみなさない。
3. **Submit前に改めて確認する。** 対象PRと送信予定の下書きの件数・内容を示し、
   「この内容でレビューをSubmitしてよいですか？」と聞く。ユーザーの回答を待ち、明確な承認を得るまでSubmitしない。
4. **送信対象を照合する。** Submit直前に承認された内容・件数と一致することを確認し、変更があれば再度承認を得る。
   ユーザーの既存の下書きは編集・削除せず、一緒に送信される場合はSubmitしない。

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

## SKILLのリリース

- 通常のビルドは開発用。配布版を再現するには、対象のクリーンな作業ツリーで
  `python3 scripts/build_skill_bundle.py --revision "$(git rev-parse HEAD)"` を実行する。
- PRではビルドと検証だけを行う。リリース担当者が公開対象のコミットに
  `v<メジャー>.<マイナー>.<パッチ>` 形式のタグを付けてpushすると、GitHub Actionsが
  検証済みのZIPと `.zip.sha256` をGitHub Releasesに添付する。リリースは手動で先に作成しない。
- 初回の公開後、最新版とタグ固定の両方でZIPを取得し、同じタグのチェックサムを
  `shasum -a 256 -c language-drill-skills.zip.sha256` で確認する。
  `references/mcp-commit.txt` とタグのコミットの一致を確認する。
