# AIが実行する接続管理

## 対象と状態を確認する

SKILLの保存先は `~/.agents/skills/language-drill-*`、MCPのローカルstdio設定は
`CODEX_HOME/config.toml` または `~/.codex/config.toml`。Tunnelのプロファイルとキーの保存先は実際の設定を調べる。
余分なバックアップやキーの複製を作らない。設定全文・キー本文・環境変数一覧は表示しない。

対象Macで実行するローカルstdioと、クラウドからのTunnel経由stdioを区別する。
Mac内から直接使える目的にTunnelを必須にしない。キーとプロファイルの共用を確認してから変更する。
接続済みMCPの利用権限と、対象PCのコマンド実行権限は別。

利用するprovider、`THAI_PROFILE`、実際のruntime aliasを保持する。ユーザー向けの例:

```sh
tunnel-client runtimes list
tunnel-client runtimes status "$THAI_PROFILE"
tunnel-client doctor --profile "$THAI_PROFILE" --profile-dir "$THAI_SETUP_DIR/profiles" --explain
```

AIが結果を解析するときだけ `--json` を付ける。ユーザーにはJSONを読ませず、
「停止済み」「接続準備が未完了」「ChatGPTからの呼び出しは未確認」のように説明する。
フォアグラウンドやHomebrewサービスの場合は、その起動管理方法に応じて状態を調べる。
process_runningだけで完了とせず、healthy/ready、実ツール、音声、クライアントの再生を分けて確認する。

## 更新・接続変更

SKILLはGitHub Releasesの `language-drill-skills.zip` から更新する。
取得する版を一度だけ確定し、同じタグの `language-drill-skills.zip.sha256` と
ZIPのSHA-256を展開前に照合する。取得失敗・不一致なら既存環境を変更しない。
対象の3つのSKILLだけを更新し、旧版のバックアップは残さない。
MCPのコード開発・checkout・テスト手順はリポジトリのAGENTS.mdに従う開発作業であり、利用者の更新条件にしない。

接続先・provider・キーを変える場合は、新しい候補設定を作って検証する。
同名プロファイルを上書きせず、選択した名前を作成から診断・起動まで一貫して使う。
切り替える際は旧runtimeを停止し、同じトンネルで並行起動しない。
既存設定は実際の切り替えが成功するまでその場所に置き、別のバックアップへコピーしない。
失敗時は候補を停止して元の設定で再開する。成功後、共用でない不要な旧設定を片付ける。

### キーの扱い

既存接続の再利用だけでキー更新まで許可されたと判断しない。
ユーザーの指示が不明なら次の選択を、共有への影響とともに確認する。

- 既存キーを再利用: 本文も保存先も変更しない。
- キーを更新: 新しいキーを別の入力先へ用意し、新接続を検証後に旧キーを発行元で失効させる。
- 専用キーを別保存: 共用キーを変更せず、その接続だけに新しい参照を設定する。

キーの入力先はprepare_key_file.pyで用意し、本人がローカルで入力する。
キーの値をバックアップしない。検証前に旧キーを失効させない。検証後は共用でない旧キーを失効・削除し、
共用で残すキーとその理由も報告する。プロファイルだけを戻しても、上書きしたキーは復元できない。

## 停止・削除

「止める」は対象のruntimeだけを停止する。設定やキーは残す。
CLI管理なら特定のaliasにruntimes stop、フォアグラウンドはそのプロセスへCtrl+C、
Homebrewなら該当サービスのstopを使う。広いプロセス名で一括killしない。
stdioは親クライアント停止で子MCPも終了する。

SKILLだけの削除は、対象のlanguage-drill-で始まる3ディレクトリだけを削除する。
他のSKILL、MCP、トンネル、キー、モデル、生成物は残す。バックアップを作らない。

「完全撤去」の場合は、AIが次を区別して一覧にし、共有資源への影響を確認して実施する。

1. 対象runtimeとMCPを停止する。
2. 対象のChatGPT/MCP登録、ローカルプロファイルとSKILLを削除する。
3. 共用でないOpenAI側トンネルを削除する。Read/Manageと維持用のRead/Useは分ける。
4. Tunnelの実行キーとGeminiキーについて、専用か共用か、他の接続で使用中か確認する。
   不要な専用キーは発行元の管理画面で失効させる。本人の画面操作が必要ならその画面を案内する。
5. 失効と共有への影響を確認した後、不要なローカルのキーファイルを削除する。
   ローカルファイルの削除だけではキーは失効しない。
6. 依頼に含まれるモデル・生成音声・MCPのコードを対象に限定して削除する。

発行元での失効とローカルファイル削除を別々に報告する。確認できなければ「キー失効は未確認」と明記する。
共用で残した資源も理由を示す。OpenAIのキーはPlatformのAPI keys、GeminiはGoogle AI StudioのAPI keysで扱う。

## 完了の報告

操作と理由を日本語で短く伝え、状態を「接続済み」「停止済み」「登録削除済み」「失効済み」
「未確認」と具体的に示す。CLIを実行しただけでその先の認証や再生も成功したと報告しない。
接続、実音声、画面での再生、キー失効、残した資源をそれぞれ区別する。

公式: [Tunnel管理](https://platform.openai.com/settings/organization/tunnels)、
[OpenAIのAPIキー](https://platform.openai.com/settings/organization/api-keys)、
[GeminiのAPIキー](https://aistudio.google.com/api-keys)、
[ChatGPT Plugins](https://chatgpt.com/plugins)。

## 再生カードのバージョンを確認する

MCP本体を更新した後、ChatGPTに新しく表示された再生カードが、稼働中のMCPが提供するカードと
同じかを調べる。過去の会話に残っているカードは使わない。

1. 同じ接続で `list_tts_providers` を呼び、`player_uri` の `player-` に続く先頭12文字を読む。
   例えば `…/player-abc123def456…html` なら、比べる文字列は `abc123def456`。
2. 新しい音声練習で表示されたカードの「受信診断」を開き、見出しの12文字と比べる。
   AIから画面が見えない場合は、この識別子だけをユーザーに尋ねる。
3. 一致すれば、表示中のカードと稼働中のMCPが示すバージョンは同じと判断する。
   音声を実際に再生できたかは別に記録する。

### 識別子が一致しない場合

- まず接続先と、更新後のMCPが起動したかを調べる。インストール先を読める場合は、
  `player.html` 全体のSHA-256と、`player_uri` の `player-` に続く64文字を比べる。
  `player_uri` がない場合やファイルと一致しない場合は、強制再起動や設定変更をしない。
- ツール定義を読める場合は、`synthesize_thai_dialogue` の `_meta.ui.resourceUri` と
  `_meta["openai/outputTemplate"]` がともに `player_uri` と一致するかを調べる。
- 更新後のMCPが稼働していて、新しく表示したカードが以前のバージョン（例：v1.5）のままか、
  ツール定義が古い場合に限り、ChatGPTの「ツールを更新」を案内する。
  更新前後の識別子と再生結果をそれぞれ記録する。接続の再登録や許可の変更は行わない。

カードが表示されない場合や音声が届かない場合は、その症状だけでキャッシュが原因と判断しない。
