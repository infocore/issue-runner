# Issue Runner

## 1. 概要・特徴・利用場面別案内

| やりたいこと | 読む章 |
| --- | --- |
| 初めて導入する／更新する | [2. 前提条件](#2-動作環境前提条件) → [3. 取得・配置・更新](#3-インストール更新) |
| すぐ実行する／再開・通知する | [4. クイックスタート](#4-クイックスタート)、[5. 基本操作](#5-基本操作日常運用) |
| 並列・依存・結果分岐を組む | [6. サーバ運用](#6-サーバモード並列実行hooks)、[9.2. 実行要求](#92-実行要求) |
| Hooksを準備する／要求ごとに切り替える | [6.3. Hooks初期設定](#63-hooks初期設定) → [6.4. Hooks操作](#64-要求別hooks操作)。詳細・隔離試験は[9.9](#99-hooks設定プロファイル検証) |
| モデルと費用を比較する | [7. 費用最適化](#7-モデル選択トークン費用の最適化)、[9.6. 使用量JSON](#96-使用量json) |
| 結果・停止・UNKNOWNを確認する | [8. トラブル対応](#8-結果確認停止トラブル対応)、[9.3. 状態記録](#93-状態記録通知受領再起動) |
| 必要な仕様だけAIへ渡す | [9. リファレンス](#9-コマンドjson状態イベントリファレンス)。操作名から該当節だけ取得する |
| 保守・試験・問い合わせ・利用条件を確認する | [10. 開発・保守](#10-開発保守試験利用条件) |

Issue Runnerを使うと、GitHub Issueを作業指示と結果報告の共通窓口にできます。実行中にIssue本文を更新し、同じ作業ルートの別端末から `issue 123 --notify` を実行して追加指示を渡せます。たとえばChatGPTで仕様を整理してIssue本文に登録し、開発端末で `issue 123` を実行すると、Codex CLIがその指示を受け取ります。報告全文は同じIssueに戻り、利用者もGitHub連携AIも結果をレビューできます。SSH先のサーバで調査するときも、ブラウザと端末の間で長文の指示や回答を往復コピーする手間を省けます。

設計・指示作成・評価を担当するAIと、対象ディレクトリで調査・実装・試験を担当するCLIを選べます。Runnerはこの受け渡しを行う薄いラッパーです。手動実行に加え、[サーバモード](#6-サーバモード並列実行hooks)ではGitHubに明示された要求から実行・再開・追加通知を呼び出します。待機要求の変更・取消、依存結果に基づく後続制御、個別停止、確認済みの利用枠枯渇による起動保留にも対応します。サーバは明示条件を機械的に照合し、AIによる判断を行いません。認証・権限・課金・セッションは標準CLIとOSへ委譲します。GitHub連携AIは任意です。

| 利用場面 | 指示から報告まで |
| --- | --- |
| 仕様を実装する | ChatGPTで受入条件を整理し、Issue本文に記載。Codexの実装モードでコードを変更し試験する。 |
| 独立レビューする | Codexによる実装後、レビュー観点をIssue本文に登録。Claude Codeの新しい会話で変更を確認する。 |
| サーバ障害を調査する | SSH先の対象ディレクトリで調査モードを起動。GitHubに戻った調査結果をChatGPTで評価する。 |
| 指摘を修正する | レビュー指摘を同じIssueの本文にまとめ、実装に使ったCLIのセッションIDを指定して作業を続ける。 |
| モデルを使い分ける | 調査・実装・評価ごとに利用資格のあるモデルと推論レベルを選ぶ。各CLIの会話を再開するときは、そのCLIのIDを使う。 |

## 2. 動作環境・前提条件

対象はLinux、Python 3.11以上です。配置例にはbashまたはzsh、GNU coreutils（`mkdir`、`install`）を使います。実行にはGit、GitHub CLIと、使用する方のAI CLIを用意します。GitHubとAIサービスへのネットワーク接続、対象ディレクトリの読取り権限、実装時には必要な書込み権限も確認してください。

```sh
python3 --version
git --version
gh --version
```

### 2.1 GitHub CLI

github.comに認証済みのアカウントで対象Issue本文を取得でき、同じIssueにコメントできることが必要です。非公開リポジトリでは、そのリポジトリへのアクセスも確認します。次の例は認証情報やIssue本文を端末に出さずに確認します。番号とリポジトリは自分の対象に置き換えてください。

```sh
gh auth status --hostname github.com >/dev/null 2>&1 && echo 'GitHub 認証済み'
gh issue view 123 -R owner/repo --json body >/dev/null && echo 'Issue本文を取得可能'
```

未認証の場合は `gh auth login --hostname github.com --web` の案内に従います。既存の認証が有効ならそのまま使えます。[GitHub CLIマニュアル](https://cli.github.com/manual/) · [ログイン](https://cli.github.com/manual/gh_auth_login) · [認証状態](https://cli.github.com/manual/gh_auth_status)

### 2.2 AI CLI

契約、利用枠、モデルの利用資格と推論レベルは各サービスで確認します。対象ディレクトリで初回設定を完了し、既存の権限で非対話実行（Codexは `exec`、Claudeは `--print`）が可能な状態にします。利用する方だけを確認してください。

**Codex CLI**　初めてなら `codex` を起動し、契約に対応する公式の認証方式を選んで初期設定を完了します。既に設定済みなら次の確認で足ります。[Codex CLI](https://learn.chatgpt.com/docs/codex/cli) · [認証](https://learn.chatgpt.com/docs/auth)

```sh
codex --version
codex login status >/dev/null 2>&1 && echo 'Codex ログイン済み'
```

**Claude Code CLI**　初回は `claude` を起動し、利用者または組織が選んだ公式の認証方式と初期設定を確認します。アカウントログインを使う場合、未認証なら `claude auth login` で開始できます。[Claude Codeセットアップ](https://code.claude.com/docs/en/setup) · [認証](https://code.claude.com/docs/en/authentication)

```sh
claude --version
claude auth status >/dev/null 2>&1 && echo 'Claude ログイン済み'
```

### 2.3 GitHub連携AI

対象リポジトリを連携先に含め、Issue本文と報告コメントを読めることを確認します。AIにIssueの作成や本文の更新も依頼する場合は、その操作に対応する連携機能と書込み権限が必要です。読み取り専用の連携では、利用者が指示をIssue本文に登録します。

ChatGPTから並列・順次・結果分岐の要求を作成する場合は、[使用パターンと共通テンプレート](#924-並列結果分岐テンプレート)から選びます。JSON項目の定義は[実行要求](#92-実行要求)、コンソールの例は[終了画面の読み方](#94-コンソールイベント状態分類)を参照してください。

## 3. インストール・更新

配布対象は`issue`単体です。設定・認証・信頼は各標準CLIとOSが管理します。配置後は[クイックスタート](#4-クイックスタート)で通常実行を確認できます。任意のHooksは[6.3 初期設定](#63-hooks初期設定)から準備し、省略時は標準CLIの設定を継承します。

### 3.1 初回配布物の取得と照合

公開登録先は[infocore/issue-runner](https://github.com/infocore/issue-runner)です。登録済みの固定commitから取得するか、配布管理者から候補ファイルと期待SHA-256を受領します。**未コミット候補は公開commitからは取得できません。** この手順は初回の空の取得先専用で、既存の作業正本を上書きしません。commitと期待SHAは、承認済みの配布案内の値へ置き換えます。

```sh
ISSUE_RUNNER_COMMIT='登録済みcommitの完全SHAへ置換'
ISSUE_RUNNER_SHA256='配布案内のSHA-256へ置換'
mkdir -p -- "$HOME/.local/src/issue-runner" &&
  test ! -e "$HOME/.local/src/issue-runner/issue" &&
  test ! -L "$HOME/.local/src/issue-runner/issue" &&
  gh api --hostname github.com -H 'Accept: application/vnd.github.raw+json' \
    "repos/infocore/issue-runner/contents/issue?ref=$ISSUE_RUNNER_COMMIT" > "$HOME/.local/src/issue-runner/issue" &&
  printf '%s  %s\n' "$ISSUE_RUNNER_SHA256" "$HOME/.local/src/issue-runner/issue" | sha256sum --check -
```

不一致や通信失敗なら実行・配置しません。部分取得ファイルは配布管理者と照合してから取り直します。管理者から受領した未コミット候補も、取得後に同じ期待SHAを照合します。v0.2.22の候補同士でも内容が異なるため、**版番号だけで導入実体を認定しません**。公開状態と利用許諾は別です（[利用条件](#103-問い合わせ保守担当利用条件)）。

### 3.2 配置

照合済み正本から初回導入・更新を行います。正本は自分が所有する信頼済みの通常ファイル、配置先は自分が管理する実ディレクトリとします。既に配置済みの場合は、上書きしてよい通常ファイルであることを確認してください。関連するRunnerをすべて終了してから、配置操作を一つずつ実行します。

```sh
mkdir -p -- "$HOME/.local/bin" &&
  install -T -m 755 -- "$HOME/.local/src/issue-runner/issue" "$HOME/.local/bin/issue" &&
  "$HOME/.local/bin/issue" --version
```

`install` は既存の実行ファイルを直接上書きします。置換は非原子的で、コピー中の中断や最後の版確認の失敗時には、配置先が欠けたり、起動できない状態になったりします。エラー時は正本の場所・内容と配置先の権限・空き容量を確認し、信頼済み正本から上のコマンドを再実行してください。

端末で `command -v issue` が `$HOME/.local/bin/issue` を指すことを確認します。必要なら `export PATH="$HOME/.local/bin:$PATH"` を実行してシェルの起動ファイルにも設定し、`issue --version` で確認します。

同じ版番号の正本を再配置するときは、`sha256sum "$HOME/.local/src/issue-runner/issue" "$HOME/.local/bin/issue"` の両行が一致すれば、配置した内容も確認できます。

### 3.3 更新・切戻し

サーバの更新は、Ctrl+Cで受付を止め、全子Runnerと報告処理の終端・UNKNOWNを確認してから配置し、新しいサーバを起動します。要求と状態記録はschema_version 1で読み込みます。通知の受付とCLI受領は[状態記録](#93-状態記録通知受領再起動)で区別します。未着手の待機要求は全履歴の照合後に同じUUIDで復元します。開始準備済みの実行は再起動しません。稼働中の実体を上書きせず、実行中の子を新サーバへ引き継ぎません。

Hooks項目のない要求・STATEはそのまま読み取り、設定継承で動きます。切戻し先が対象の要求・状態記録・設定形式を解釈できることを確認してから復帰します。記録を削除・編集・再生成して互換性の不一致を回避しません。

更新後の確認範囲は[試験と実機受入](#101-試験と実機受入)を参照してください。合成試験を実モデル受入の代用にせず、既存設定・信頼の変更と有料推論は利用者の承認範囲で行います。

## 4. クイックスタート

導入済みなら、対象リポジトリの作業ツリーに移動し、次を実行します。`123` は実際のOPEN Issue番号に置き換えてください。実行には標準CLIの利用料金が発生する場合があります。

```sh
issue 123
```

1. RunnerがGitの `origin` で対象を確認し、Issue本文を取得します。サブディレクトリから起動した場合、そこがCLIの作業場所です。
2. 既定では通知受付を有効にしてCodexが新しい会話でレビューします。作業中のコマンド・結果は端末に表示されます。
3. 終了後、見出しのRunner終了コードと `Work result`（作業結果）、`GitHub report`（GitHub報告）を確認します。`posted and verified` のURLを開くと、読み戻し済みの全文があります。

実装を行う場合は[基本操作](#51-新規実行再開)で`--mode implement`を指定します。補修可能なPARTIALを最大1回継続させる場合は、初期設定・信頼確認後に[要求別Hooks](#64-要求別hooks操作)のreport-repairを使います。

Git管理外では `issue 'owner/repo#123'` または `issue 'https://github.com/owner/repo/issues/123'` を使います。`owner/repo` は対象の所有者名とリポジトリ名です。`#` 付き指定は一重引用符で囲んでください。Git管理下で明示したリポジトリがoriginの取得先と異なる場合は停止します。対象はgithub.comです。

## 5. 基本操作・日常運用

新規・明示再開・直近再開は以下、実行中の本文変更は通知を使います。サーバ要求は[6章](#6-サーバモード並列実行hooks)を参照します。

### 5.1 新規実行・再開

| 目的 | 起動例 |
| --- | --- |
| Codexで新しい調査を開始し、CLIの既定モデル・推論レベルを使う | `issue 123` |
| Codexで変更と試験を行う | `issue 123 --cli codex --mode implement` |
| Claude Codeで独立レビューする | `issue 123 --cli claude --mode review` |
| Claude Codeでモデルを選んで実装する | `issue 123 --cli claude --mode implement --model opus --effort high` |

表示方法や再開先を選ぶ例です。

```sh
issue 'owner/repo#123' --cli codex --mode implement --no-accept-updates -- --color never
issue 'owner/repo#123' --cli claude --mode review -- --name '仕様確認'
issue 'https://github.com/owner/repo/issues/123' --cli codex --last
issue 'owner/repo#123' --cli claude --mode implement --model opus --effort high --resume 11111111-1111-4111-8111-111111111111
```

最後のUUIDは例です。自身の会話のIDに置き換えてください。Runner経由なら投稿と読戻しはRunnerが担当します。標準CLIを直接起動した場合は、直接起動した側が当回の指示と権限に従って投稿を担当します。

### 5.2 実行中の本文更新通知

Linuxでは、通常の起動で追加通知受付が有効です。

```sh
issue 'owner/repo#123' --cli codex --mode implement
```

Claude Codeの場合は `--cli claude` を使います。GitHub上のIssue本文を追加・変更した後、初回と同じ実パスの作業ルートに移動した別端末から実行します。

```sh
issue 'owner/repo#123' --notify
```

CLI・モデル・セッションIDの再指定は不要です。通知側は取得前に現在のRunnerへ接続し、実行UUIDと取得開始順番号を確定します。その接続を保って正規のgh取得で対象・OPEN状態・非空本文を確認し、最新本文の原文全体を渡します。コメントからの指示取得は行いません。ChatGPT等で作成した追加指示は本文に反映してください。更新本文は現在の作業への追加・変更として扱うよう指示します。既実行の副作用の扱いを明記してください。CLIの起動時の対象、権限、モデル設定は通知で変更できません。

受付はOS利用者・作業ルートの実パス・repo・Issue番号で識別します。同じ組合せの受付は一つです。他の作業コピーへの通知には、その起動ルートへ移動する必要があります。通知受付を無効にした実行や異なるIssueの実行は排他しません。同じ本文のSHA-256は当回のメモリで重複配送を防ぎます。本文を戻した場合も当回受理済みなら再配送しません。永続ログ・台帳・ソケットファイルは作成しません。

通知側の`Update accepted`と終了コード0はRunner受付の成功を示し、CLI受領は未確認です。取得開始順が逆転した通知の拒否も終了コード3です。初回本文と同じ場合も`Identical body already accepted (not delivered again)`で終了します。親Runnerは後でCLIの受領を確認できたときに`CLI received the update`を表示します。[共通のコンソール例](#サーバの開始追加通知管理表示)で両方を確認できます。作業反映・完了は最終報告で確認してください。通知の受領未確認・明示拒否は終了コード3、宛先不在や取得失敗は起動前停止の2です。結果不明の通知は自動再送しません。

完了イベントを観測すると受付は自動で閉じます。`/finish` や端末入力は不要です。終了との競合では、Codexが受領を確定できない場合やClaudeの受領UUIDと応答対応が成立しない場合は未投稿で停止します。受付終了後の要求を別セッションに配送したり、完了済みCodexターンを再開したりすることはありません。Claudeは既に受理した入力が次のターンに回る場合があります。受領照合用の入力UUIDと状態は当回プロセスのメモリで扱い、Runner独自の台帳へ保存しません。サーバのGitHub通知要求では、受領結果の対応を確認できるよう入力UUIDをreceipt STATEにも記録します。セッションID・入力メッセージUUID・通知受付の実行UUIDは別の識別子です。標準CLI自身が会話履歴に記録するUUIDは標準CLIが管理します。

`--accept-updates` は明示的な有効化です。`--no-accept-updates` を指定すると、通知受付を使わずCodexの `exec` またはClaudeの `--print` で実行します。両方の同時指定は拒否します。`--last` も通知受付を使わず再開し、起動時に通知受付が使えないことを表示します。明示的な `--accept-updates --last` は拒否します。通知対応の再開には `--resume UUID` を使ってください。

Codexの `--color` を指定する場合は `--no-accept-updates` を併用してください。通知対応経路での指定は理由を示して拒否します。Claudeの `--name` は両経路で標準CLIへ渡します。

取得中に接続先のRunnerが終了しても、別の実行へ自動再接続しません。並行通知は取得開始順で管理し、後発の通知を受理済みなら遅れて届いた先発通知を終了コード3で拒否します。GitHubの編集revisionを取得する方式ではないため、異なる取得が実際にどの編集時点を読んだかまでは保証しません。`instruction_revision`は受領済み入力のSHA連鎖であり、GitHubの編集revisionとは別です。確実に適用したい最終本文を確認してから通知してください。

この機能はLinuxのAbstract UNIX Domain SocketとSO_PEERCREDを使います。両側でOS利用者を確認し、接続ごとの実行UUIDも照合します。子CLIには受付ソケットを継承させず、プロセス終了時にOSが回収します。Ctrl-C・SIGHUPは当回の子を停止します。強制終了やSSH切断時は標準CLIの保存済み会話から回収し、受領未確認の指示を推測で再送しないでください。

最終応答は当回入力・受領・CLI終端を照合して確定します。対応が不明な場合は投稿せず、古い応答や別実行の結果で補いません。イベント単位の条件は[CLIイベント・最終応答照合](#97-cliイベント最終応答照合)を参照してください。

通知対応には、選択した標準CLIがその端末から認証済みで実行できる環境が必要です。Claudeの `claude auth status` のログイン済み表示は、サービス側が現在の認証を受理する保証にはなりません。標準のtext入力でもHTTP 401になる場合は、利用者の通常端末で認証状態を確認してください。

親CLIのsandbox内から別の標準CLIを起動する場合は、その実行環境が非対話起動を許可していることを確認してください。Runnerが認証・権限・sandboxを変更して起動エラーを回避することはありません。環境により起動できない場合は、標準CLIを通常利用できる端末から実行します。

ツールを必要とする依頼は、標準CLIの許可範囲で実行可能であることが前提です。ClaudeのdontAskモードでは許可規則に合致しないBashが拒否されます。Runnerが許可を追加することはありません。

再開には、標準CLIが会話を保存でき、再開時にその保存先を参照できる環境が必要です。会話保存先が書込み不可の環境では、新規実行が成功しても保存・再開の成立を保証しません。合成試験の範囲と、認証・権限・利用可能モデル・保存先を含む実環境での受入は区別します。利用する標準CLIと端末環境で、起動・再開・追加通知・報告の一回投稿と完全読戻しを確認してください。
通知クライアントがPID確認等で要求送信前に切断しても、Runnerはその接続だけを閉じ、CLI実行・他の通知受付を継続します。不完全な入力をCLIへ配送せず、切断を理由に再送・再実行やHook上限のリセットを行いません。


### 5.3 サブエージェント

対象プロジェクトの指示や標準CLIの設定に従い、親CLIがサブエージェントを利用できます。Runnerに専用の起動指定は不要です。子の起動・権限・会話・作業管理は標準CLIが担当します。追加指示は当回の親CLIへ配送し、最終報告も親の応答だけを使います。

子の本文だけから親の報告を補いません。追加通知は親へ配送し、親子の使用量は[使用量JSON](#96-使用量json)で確認します。イベントの分離条件は[親子実行の分離](#親子実行の分離)を参照してください。

## 6. サーバモード・並列実行・Hooks

サーバはGitHubの明示要求を既存の子Runnerへ接続します。AIによる作業判断・自動モデル切替・自動再実行は行いません。

### 6.1 起動・監視・Idle終了

Issue Runner 0.2.22のサーバはLinux・単一ホスト・同じOS利用者・同じネットワーク名前空間を対象とします。既存の手動Runnerがすべて終端していることを確認し、作業ルートから起動します。サーバ運用中は新しい手動実行を起動しません。

```sh
issue --server --repo owner/repo --max-running 2 --poll-interval 60
```

作業場所の既定は現在ディレクトリです。必要なら`--work-root /absolute/worktree`を指定します。Git管理下ではoriginとrepoを照合し、Git管理外では指定repoを使います。OS利用者・repoごとの抽象UNIXソケットで二重サーバを拒否します。同じrepoを別作業コピーのサーバから同時管理することもできません。`--exclude-issue NUMBER`は繰り返し指定できます。除外番号には管理用Issue等を指定します。要求と状態記録の投稿者には、既存の`gh`認証ユーザーを自動で使用します。利用者とChatGPTのGitHub連携が同じユーザーとして投稿する単独利用が対象で、投稿者を指定する引数や許可リストの設定はありません。

監視間隔は既定60秒、最小30秒です。`--poll-interval 30`で30秒間隔を指定できます。起動時に全ページの要求・状態記録を照合し、開始準備も終端も記録されていない正規の未着手要求を、投稿時刻とコメントIDの順で復元します。起動前の要求も同じUUIDのまま対象になります。開始準備済み、終了・取消済み、置換元の要求は再実行しません。未編集、正規投稿者、対象repo／Issue、OPEN状態、除外指定、本文SHA、実行枠、相互排他の条件は維持します。起動表示の`restored N pending requests`で復元件数を確認できます。

省通信・自動終了を使う場合は、オプションを一つ追加します。

```sh
issue --server --repo owner/repo --max-running 2 --poll-interval 60 --idle-backoff-after 3600 --idle-timeout 86400
```

`--idle-timeout SECONDS`は連続Idleによる終了時間です。既定の0は自動終了しません。`--idle-backoff-after SECONDS`を指定すると、連続Idleが指定秒数に達した後、取得成功ごとに監視間隔を2倍にします。上限は通常間隔と300秒の大きい方です。上の例は1時間後から60→120→240→300秒と延長し、24時間で終了確認します。timeoutが0でも延長できます。新引数を省略した場合は従来どおり、timeoutが正ならその半分から延長し、timeoutが0なら延長しません。要求受付や実行再開で通常間隔へ戻し、処理が残る間はIdleとしません。延長中は要求の受付が監視間隔程度遅れます。

自動終了の条件は固定行のIdleと共通で、実行中・待機中・管理要求・通知結果待ち・未確認の終了STATEやUNKNOWNが残っている間は終了しません。TTYや固定表示がなくても同じ条件を使います。時間は受付開始後から単調時計で計り、通常コメント・既存の報告・処理残件のない取得成功だけではリセットしません。通信待機中はIdle時間を計り直し、監視間隔も通常値へ戻します。

指定時間が経過したら、次の定期監視時刻を待たずに既存の取得経路で全ページを確認します。新しい要求があれば継続し、取得・検証に失敗した場合は終了せず既存の待機処理を使います。確認に成功し、処理残件がなければ`Stopping: idle timeout reached (86400s)`のように一度だけ表示し、正常終了0で端末と二重起動防止ソケットを解放します。通信待ち等があるため、指定秒数ぴったりの終了は保証しません。Agentの中断、モデル呼出し、停止記録のGitHub投稿、ローカルへの永続保存は追加しません。

Idleタイムアウトが確定した時点のイベント行は、端末のスクロール領域を復元した後、`Final events:`として通常ログへ一度だけ残します。表示幅による古いイベント単位の省略、日付境界の表記、`Idle`を含め、既存の固定行と同じ整形を使います。非TTYでも表示し、イベントがなければ`Idle`だけを残します。表示内容をGitHubや独自ファイルへ保存しません。表示先の書込みに失敗しても終了判定は変更しません。

```text
🔗 ℹ️ [runner] Final events: 07:24 #168 Started -> 07:24 #240 Started -> 07:31 #168 Ended PASS -> 07:35 #240 Ended PARTIAL -> Idle
```

停止後はGitHubを監視せず、自動で起動しません。次にサーバを起動すると、停止中に投稿された要求も全履歴の未着手要求として照合します。取得反映遅延によって起動時の履歴にも現れなかった古い要求は、次回起動時の再照合が必要な場合があります。

全履歴の未着手要求が対象となるため、起動直前の要求だけに限定されません。開始前に拒否され、準備・終端の記録がない要求も復元対象です。不要な要求は、サーバを正常停止し、全子Runnerの終端を確認した状態で、新しいcancel要求コメントを登録してください。次回起動時に管理要求を起動処理より先に適用し、cancelled STATEの完全読戻し後に対象を待機列から除きます。稼働サーバの待機列にない要求へのcancelは拒否されるため、その拒否を取消成立とみなさないでください。本文が更新されてSHAが一致しない要求はCLIを起動せず停止します。起動前のnotifyも、対象が当回サーバ管理下で実行中の場合だけ配送し、旧実行への再接続や自動resumeは行いません。記録は追記専用を前提とし、削除・改変された履歴や取得反映遅延を含む厳密な一回性は保証しません。

### 6.2 並列・依存・管理操作

ChatGPTは作業内容・並列可否・結果の扱いを判断し、Runnerは要求に書かれた条件だけを照合します。「Aが終わったらB」のような本文中の説明を、Runnerが依存条件へ変換することはありません。次の表でパターンを選び、共通テンプレートの必要な要求だけを各Issueへ投稿します。

| やりたいこと | 投稿する要求 | 共通テンプレートからの変更 |
| --- | --- | --- |
| 独立した2件を並列にする | B・C | B・Cを`depends_on:[]`にする。A・Dは投稿しない |
| Aの結果確認後、B・Cを並列にする | A・B・C | 変更なし。Dは投稿しない |
| 独立したB・Cの両方を確認後、Dへ進む | B・C・D | B・Cを`depends_on:[]`にする。Dの2依存は残す |
| A → B・Cの並列 → Dの順にする | A・B・C・D | 変更なし |
| Aの結果ごとにBまたはCへ分岐する | A・B・C | [結果別分岐](#結果別分岐)の表でB・Cの許容結果を置き換える。Dは投稿しない |


具体的な要求は[共通テンプレート](#共通テンプレート)から組み立てます。SHAとUUIDを確認し、要求・投稿先・未編集条件を照合して登録します。start／resume、待機update／cancel、実行中notify／stop、利用枠releaseのJSONと成立条件は[実行要求リファレンス](#92-実行要求)に集約しています。

### 6.3 Hooks初期設定

Hooksは任意です。同一の非AI制御プログラムを各CLIの設定ディレクトリへ生成します。以下の「共通Hook」は制御仕様が共通という意味で、プロジェクト直下に共用ファイルを置く指定ではありません。配布・配置済みの**issue単体**から設定を生成します。README・試験・別配布のスクリプト・追加パッケージは実行時に不要です。初期化にはGitHub Issue・gh認証・モデル呼出しも必要ありません。通常のIssue実行やサーバ起動では設定を自動生成・更新しません。

#### プレビューと明示適用

対象プロジェクトのルートをカレントディレクトリにし、まず変更候補を確認します。既定は両CLI、プレビューだけでは書き込みません。

```sh
issue --init-hooks
```

対象root、CLI版、変更場所、既存／候補SHA-256、Stop定義を確認します。すべてのRunner・標準CLI・設定編集が終端している状態で適用します。

```sh
issue --init-hooks --apply
```

| 生成・統合する場所 | 内容 |
| --- | --- |
| .codex/hooks/stop_once.py | Codex用の非AI Stop制御本体とprofile |
| .claude/hooks/stop_once.py | Claude Code用。同じ制御プログラムを各CLIの設定ディレクトリへ生成 |
| .codex/hooks.json | CodexのStop参照 |
| .claude/settings.json | Claude CodeのStop参照 |

生成するcommandは配置先・ホーム・Python実体の絶対パスを含みません。実行時に信頼済みPATHの`python3`（3.11以上）を使用し、Runnerが確認した要求コンテキストのproject rootへ呼出先を拘束します。移行条件と移設手順は[可搬コマンドと移行](#可搬コマンドと移行)を参照してください。

既存JSONの権限・MCP・他のHooks・モデル等を保持し、必要なStop参照だけを統合します。不正・重複・曖昧な参照、symlink、所有者・権限不一致は拒否し、無断で修正しません。`--work-root`、片方だけの`--setup-cli`、任意の厳密照合`--setup-plan`は[詳細オプション](#初期設定の詳細オプション)を参照してください。

#### 設定後の確認と使い始め方

| 順序 | 操作 | 確認先 |
| --- | --- | --- |
| 1 | 生成した共通Hook・設定・所有者・権限を確認する | [CLI別の配置・設定・信頼](#cli別の配置設定信頼) |
| 2 | Codexは起動時のTrust確認、Claude Codeはworkspaceの信頼確認を行い、それぞれの対話CLIの`/hooks`で定義・設定の出所を確認する | 同節のCLI別手順。初期化は信頼を付与しない |
| 3 | 通常の補修には専用検査ファイル不要のreport-repairを選ぶ。機械検査が必要な場合だけ固定profileを準備する | [要求別Hooks](#64-要求別hooks操作)、[profileの準備](#プロファイルの準備) |
| 4 | 隔離先で有限継続を確認してから、承認された対象要求にだけ指定する | [生成Hookの隔離確認](#生成hookの隔離確認)、[実モデル受入](#101-試験と実機受入) |

設定・信頼・有効化・発火・作業完了は別です。管理者ポリシーが優先し、offは利用者が制御できる他のHooksにも影響します。必要な安全Hookを止める目的では使いません。

既存Hookが設定済みなら、通常実行・再開・サーバ起動のたびに初期化する必要はありません。配布本体と配置済みHookの内容が異なる場合は[更新・切戻し](#33-更新切戻し)で確認し、無断上書きしません。初期設定候補をAgentへ委任する場合は[指示例](#初期設定候補を委任する指示例)を使います。

### 6.4 要求別Hooks操作

`--hooks on`／`--hooks off`は、Codex・Claude Codeの利用者が制御できるHooksを**当回のプロセスだけ**で切り替えます。省略時は追加引数を渡さず、標準CLIの設定を継承します。新規実行、`--resume UUID`、`--last`に対応し、通知受付の有無には依存しません。重複指定、不正値、`--notify`との併用、サーバ起動引数への指定は拒否します。

hooks:false／--hooks offはStopだけでなく、利用者が制御できる他のHooksにも影響します。必要な安全Hookを無効化する目的では使いません。管理者ポリシーの必須Hooksは解除しません。

実装・補修で必要な場合だけonを明示します。通常の単発作業・独立審査では不要な継続を行いません。Runnerが作業種別を評価して自動的にonへ切り替えることもありません。

```sh
issue 'owner/repo#123' --cli codex --mode implement --hooks on
issue 'owner/repo#123' --cli claude --resume 11111111-1111-4111-8111-111111111111 --hooks off
```

ネイティブ引数への対応と指定可能な範囲は[Hooks要求](#922-hooks要求)を参照してください。

サーバを起動する際にHooksを一律設定するのではなく、**サーバ稼働中に投稿する個々のREQUEST**へ`hooks:true`／`hooks:false`を付けます。対応版の`issue --version`とhelpを確認してから要求を登録してください。Hooks項目を解釈できないRunnerへ投稿しても切替はできません。

| 対象の状態 | 操作 | 成立条件・制約 |
| --- | --- | --- |
| 新規作業 | 新UUIDでstart、`hooks`を指定 | 本文SHA、依存、排他等の通常条件を満たして起動。省略ならCLI設定継承 |
| 明示sessionを再開 | 新UUIDでresume、`session_id`と`hooks`を指定 | 同じCLIの確認済みsessionを明示。前回のHooks指定をRunnerが自動継承することはない |
| 未起動の待機要求 | updateでtrue／falseへ変更 | prepared前だけ。省略時は元指定を保持。新UUIDに置換しFIFO位置を維持 |
| 実行中 | notifyでは切替不可 | 必要なら[個別停止](#923-個別停止利用枠解除)または正常終端を待つ。CLI・子Agent・報告処理・残留とUNKNOWNを確認するまで再開しない |
| 正常終端後 | 新UUIDで明示sessionのresume | 終了STATE、報告と読戻しを確認し、使用するHooks指定を新しい要求へ記載。旧要求の再送ではない |

通常の補修には、専用検査ファイル不要のreport-repairをhook_policyで指定できます。機械検査が必要な場合は利用側の信頼済みprofileを選びます。自動補修の初期値は継続1回・無進展上限1を推奨します。未起動updateの継承・置換・解除は[要求仕様](#922-hooks要求)、実行中の変更は終端確認後の新UUID resumeを使います。notifyでは設定変更も上限リセットもできません。

```sh
issue 'owner/repo#123' --cli codex --mode implement --hooks on --hook-policy '{"profile":"report-repair","max_continuations":1,"max_elapsed_seconds":1800,"max_no_progress":1}'
issue 'owner/repo#124' --cli claude --mode implement --hooks off
```

CLIをclaudeに替えても同じポリシー書式です。report-repair以外のprofile登録と信頼は利用側で確認します。Runnerは識別子・型・範囲だけを検査し、試験選択・継続判断を行いません。未登録profileは共通Hookが継続を拒否します。正確なJSONとコンテキストは[Hooks要求](#922-hooks要求)、適用確認の限界は[HooksのSTATE](#hooksのstate)へ集約しています。

CLI設定継承へ戻す場合は、未起動ならcancelと新規要求、起動済みなら終端確認後の新UUID resumeでhooksを省略します。

## 7. モデル選択・トークン費用の最適化

モデル・effort・責務分割・審査・費用対効果の判断は利用者と指示作成側が行います。Hooksは非LLMの構造化報告解析と固定検査に限定します。

### 7.1 継続・時間・費用の境界

Hooksをonにするだけでは、完了、反復回数、実行時間、料金の上限は保証されません。作業指示で対象、短い検査、反復境界と停止理由を定めます。

| 条件 | 運用 |
| --- | --- |
| 初期導入 | report-repairはmax_continuations:1以下、機械検査も初期値1、max_no_progress:1を推奨。入力・JSON・終了・診断を隔離確認する |
| 複数回の継続 | 作業別の回数・時間・予算境界と進捗指標を定める。計数や進捗管理が必要なら対象プロジェクト内の隔離された責務とし、Runnerへ永続台帳を追加しない |
| 改善なし・同じ失敗の反復 | 継続を止め、同じログや全履歴を再投入しない。指示作成側が原因・モデル・補修範囲を再判断する |
| 外部条件待ち・承認／権限不足・UNKNOWN・重大異常 | 修正可能な失敗と区別し、自動継続しない。確認不能をPASSへ置換しない |
| 長時間試験・既存PASS | 検査の必要性を明示し、Stopごとの全件試験やPASS済み検査の無条件再実行を避ける |
| 上限・予算境界 | 未完了はPARTIAL／FAIL等の正しい報告とし、Hookが終了を許可したことだけをPASSとしない。Hook異常時も独立した監視・停止手段を維持する |
| 利用枠枯渇・CLI異常 | 既存の当回停止とUNKNOWN保護を維持。`--pause-on-usage-limit`は根拠のある後続起動だけを保留し、失敗要求を再実行しない |
| 実行中に止める必要がある | 管理下の現在UUIDへstopを追記し、準備読戻し・一回のSIGTERM・実終端・報告と残留を別々に確認する。停止受付だけで新しいresumeを始めない |

`--idle-timeout`は**サーバがIdleである時間**の制御です。実行中Agentの処理時間制限、Hookの実行timeout、課金上限ではありません。`timeout:15`もHook一回だけの秒数であり、Agent全体を15秒で止める指定ではありません。異常時は[stop・利用枠保留](#923-個別停止利用枠解除)と[UNKNOWNの照合](#93-状態記録通知受領再起動)を使います。

Codexの役割例は、利用資格のあるTerraを親Agentの実装・補修・検証へ、Lunaを正規ネイティブ子Agentによる読取専用の検索・索引・証拠抽出へ割り当てる形です。対象プロジェクトの許可と実効権限が成立する場合だけ使い、利用できないモデルをRunnerが代替したり、権限を拡大したりしません。HookはモデルやLunaを選ぶ機能ではなく、毎回別CLI・子Agent・有料APIを起動する機構にも使いません。

Claude Codeでも利用可能なモデルを作業難度に合わせて選び、定型判定は非LLMのコマンドHookへ寄せます。安価なモデルの長い反復が、短い上位モデルの補修より低費用とは限りません。指示作成側が親・子の使用量、再試行、手戻り、成果、必要な審査を比較します。子の観測が欠落したときは合計を推定しません。改善しない場合の上位モデルへの補修判断も指示作成側が行います。

自動補修の対象は、具体的な残作業を既存の権限・情報・承認内で完遂できるPARTIALです。report-repairはAgentの申告を条件とし、機械検査型はさらに信頼済み検査の不合格を条件とします。仕様不足・承認待ち・外部条件待ちは継続だけでは解消しません。正しいPARTIALをPASSへ置き換えて率を下げることを改善と扱いません。

Hooksなし／ありを同じ受入品質の成果当たりで比較します。親子・再開差分・キャッシュ・再試行・手戻りを区別し、継続回数の少なさ自体を成果にしません。測定できない削減率・料金を作らず、[既存usageを使う比較方法](#72-使用量から外部で比較する)とrate_limits・報告を利用します。

### 7.2 使用量から外部で比較する

このJSONと項目定義から利用量の範囲を判別できますが、金額をトークン数だけで確定することはできません。ChatGPT等で概算する場合は、対象モデルの最新の[OpenAI公式単価](https://developers.openai.com/api/docs/pricing)または[Anthropic公式単価](https://platform.claude.com/docs/en/about-claude/pricing)を別途確認し、適用した単価・計算対象・仮定を示します。API単価による換算額を、CLIのサブスクリプションで実際に追加請求された金額とは扱いません。料金表をRunnerやこの文書へ固定しません。

外部での概算は、重複しない課金区分ごとに`トークン数 × 対応する100万token単価 ÷ 1,000,000`を合計します。Codexのサブスクリプション等は[プラン・利用料金](https://learn.chatgpt.com/docs/pricing)も確認し、API換算と実請求を分けます。追加の料金表・AI呼出し・永続台帳は作りません。

| 取得元・項目 | 外部評価時の扱い |
| --- | --- |
| Codex `tokenUsage.total` | threadの累計。再開前の実行分を含み得るため、そのまま今回1回のRunner実行費用としない |
| Codex `tokenUsage.last` | CLIが保持する直近のモデル応答の使用量。複数のモデル応答を含むRunner実行全体やturn全体の合計とは扱わない |
| Codex `inputTokens`・`cachedInputTokens` | 入力総数と、そのうちのキャッシュ読込数。キャッシュ読込を入力総数に追加しない。通常入力とキャッシュ読込の単価を分ける場合の差分計算は外部で行う |
| Codex `cacheWriteInputTokens` | キャッシュ書込数。課金条件や保持時間を取得値だけで判断できない場合は仮定を明示する。項目の欠落をゼロにしない |
| Claude `modelUsage`のトークン数 | `inputTokens`・`cacheReadInputTokens`・`cacheCreationInputTokens`・`outputTokens`を各課金区分として確認する。キャッシュ書込合計に、その内訳である5分・1時間の書込数を重ねて加算しない |
| 推論・コンテキスト関連値 | 出力に含まれるCodexの`reasoningOutputTokens`やClaudeの`thinkingTokens`を出力へ再加算しない。`modelContextWindow`・`contextWindow`・`maxOutputTokens`は容量・上限であり、消費量として課金計算しない |
| Claude `costUSD`・`total_cost_usd` | CLIが返した概算額。確定請求額ではない。モデル別金額と全体金額を重ねて加算しない。`costBasis`・`canonicalModel`・`provider`が存在する場合は算定根拠の確認に使う |

今回のCodex実行分を外部で切り出すには、同じthreadの`baseline_data.tokenUsage.total`と`data.tokenUsage.total`が揃い、累計の範囲が比較可能であることを確認します。基準値がなければ今回分を推測せず、累計の参考換算と区別します。モデル切替、リセット、欠落等で比較できない場合も、今回分やモデル・effort別の正確な内訳は不明とします。

長い入力の料金区分、処理速度・service tier、キャッシュ保持時間、API提供元、ツール課金等はトークン数だけで決まらない場合があります。取得していない条件を補って単一の確定額を示さず、明示した仮定による概算または算出不能とします。`requested_*`・`configured_*`だけから、個々のAPI要求の課金モデルや実効effortを断定しません。

JSONの安全検査・容量制約は[使用量の保証範囲](#保証範囲)、最終応答と投稿の照合は[CLIイベント](#97-cliイベント最終応答照合)を参照してください。

ネイティブフィールドの定義は[Codex App Server](https://learn.chatgpt.com/docs/app-server)、[Claudeの使用量フィールド](https://code.claude.com/docs/en/agent-sdk/cost-tracking)、[Claudeのモデル別使用量](https://code.claude.com/docs/en/agent-sdk/typescript#modelusage)を参照してください。

## 8. 結果確認・停止・トラブル対応

終了時はRunner終了値、CLI終了状態、作業判定、GitHub投稿と完全読戻しを別々に確認します。画面例・短い固定イベント・Queue分類は[イベントリファレンス](#94-コンソールイベント状態分類)を参照してください。

| 状況 | 次の確認・操作 |
| --- | --- |
| CompletedだがPARTIAL／FAIL | 正常な報告の作業結果。成果と残件を確認し、必要なら新UUIDと明示sessionでresume |
| 実行中を一件だけ止める | 現在UUIDへのstop。受付・シグナル送信・実終端・残留は別確認 |
| サーバを止める | Ctrl+C一回で受付停止・正常終端待ち。追加中断は協調停止を要求。待機要求は起動しない |
| UNKNOWN／投稿結果不明 | 実終端・保存会話・要求／STATE・投稿先を照合。自動再送・再開・推測した解除をしない |
| 未起動の待機要求を変える | prepared前のupdate／cancel。実行中notifyでCLI設定を変更しない |
| Blocked／Idle | 残件の分類とUUIDを確認。Blockedは完了でもIdleでもない |

stop・releaseは[管理要求](#923-個別停止利用枠解除)、UNKNOWNの解除・再起動は[状態記録](#93-状態記録通知受領再起動)の条件に従います。

### 8.1 異常時の診断と報告本文

複数の問題があるときは、見出しに加えて`Work result`・`GitHub report`・`CLI execution`・`Reason`を確認します。たとえば、Codexのプロセス終了コードが0でも、実行中にエラーを通知すれば`CLI execution`にその事実を表示します。投稿が成立していれば`GitHub report`は`posted and verified`で、確認先は当回のCLIセッションです。

```text
━━━━━━━━━━━━━━━━━━━━
🔗 🏁 [owner/repo#123] Finished: Runner | ❌ Rejected (exit 3)
🔗 ℹ️ [owner/repo#123] Session: Codex / 11111111-1111-4111-8111-111111111111
🔗 ℹ️ [owner/repo#123] Work result: PASS
🔗 ❌ [owner/repo#123] GitHub report: rejected
🔗 ℹ️ [owner/repo#123] Runner version: 0.2.22
🔗 ❌ [owner/repo#123] Reason: Posting: gh exit 1 (nonzero) / GitHub rejected the report / stderr HTTP 403
🔗 ℹ️ [owner/repo#123] Check: GitHub diagnostic above and https://github.com/owner/repo/issues/123
🔗 ℹ️ [owner/repo#123] Time: 2026/12/04 09:15:42 JST (elapsed 12.3s)
🔗 ℹ️ [owner/repo#123] Report body (full, safety checked; rejected)
━━━━━━━━━━━━━━━━━━━━
〈実際の画面では、ここに投稿用のヘッダとAIの回答全文が入ります〉
━━━━━━━━━━━━━━━━━━━━
```

投稿済みの場合は本文を端末に重ねて表示しません。未送信・投稿拒否・投稿結果不明で、端末にも安全に表示できる投稿本文があれば、中央と末尾の罫線の間に全文を表示します。不可視文字・制御文字を含む本文は `Report body: hidden on terminal` と表示し、標準CLIの保存済み会話を確認する案内を出します。本文を作成できなかった場合や秘密・UTF-8検査で止まった場合は、要約に理由を表示します。資格情報を含む可能性のある診断は固定案内で伏せます。投稿結果不明時は `gh issue view 123 -R owner/repo --comments` でも確認できます。

報告本文の不可視文字・制御文字は送信拒否の理由にしません。`Report text warning`で位置などを案内し、本文は削除・置換・正規化・改行変換せず、UTF-8の原文をそのまま送ります。たとえば`U+200C, category Cf, count 1, first in report text at line 33, character 424 (1-based code points)`は、投稿用ヘッダを除いた最終回答の位置です。行・行内位置は1始まりで、LFで次の行に進みます。タブ、結合文字、絵文字も各コードポイントで数えるため、端末の表示幅やUTF-8バイト数とは異なります。警告だけで作業結果やRunner終了値は変えません。GitHub側の拒否・読戻し不一致は送信結果として別に扱います。

端末に直接表示しない文字について、件数と最初の位置を示します。原文にその文字がなくてもJSONエスケープの復号で現れれば、復号文字列全体での検出件数と、最初に検出した文字列内の位置を示します。構造化報告の文字列は、キーを含めた出現順の番号で識別します。該当行やキー名は表示しません。エスケープ表記自体はUTF-8で送れる文字列なので、そのまま投稿対象になります。秘密情報を検出した場合と、原文がUTF-8として送信できない場合は未送信で停止します。UTF-8として解釈できないバイト列にはUnicode位置を付けません。

秘密検査は資格情報と操作の権限状態を区別します。操作名を`_`または`-`で前置した`*_authorization`項目に、次の大文字の状態語が完全な値として入る場合は、資格情報の実値とは扱いません。

`UNKNOWN`、`UNCONFIRMED`、`PENDING`、`REQUIRED`、`NOT_REQUIRED`、`NOT_APPLICABLE`、`NOT_GRANTED`、`NOT_APPROVED`、`NOT_AUTHORIZED`、`DENIED`、`GRANTED`、`APPROVED`、`AUTHORIZED`。

```json
{"restart_authorization":"UNCONFIRMED","deployment_authorization":"NOT_GRANTED"}
```

妥当なJSONの復号キー・値と、文章・コマンド例の完全な代入値に同じ区別を適用します。状態語の一部だけの一致、不完全な引用、未知の値、不正JSONの資格情報メンバーには適用しません。パスワード・トークン・APIキー、単独の`Authorization`、および名前に`http`・`proxy`・`header`・`headers`の区切られた要素を含む認証項目は引き続き検査します。`*_authorization_sha256`も状態項目ではありません。秘密署名・秘密鍵・認証ヘッダ等は全文で独立して調べるため、状態語の前後や別項目にある秘密も非表示・未送信の対象です。

この区別は公開・表示のための文字列分類です。`GRANTED`等の記載から操作権限を付与したり、作業結果をPASSへ変更したりしません。原報告の書換え・自動再送・作業の再実行は行いません。

停止時は`Runner version`で実行した版を確認します。正本と導入実体は別なので、`command -v issue`・`issue --version`・`sha256sum "$HOME/.local/src/issue-runner/issue" "$HOME/.local/bin/issue"`も照合してください。セッション未確定のresumeでは`Requested resume`に要求先を表示しますが、当回の実セッションを確認できたという意味ではありません。

過去の判定不能・投稿結果不明の実行は、そのまま再実行・再送しません。標準CLIの保存済み会話で対象Issueの指示、実行時刻、当回turnの開始・正常完了または中断、最終応答原文を照合します。resumeした会話の過去turnと当回を区別し、実行済みの変更や副作用も確認してください。セッションID不明や当回turn未確定なら、最新の会話を推測で選びません。元の端末の終了表示、標準CLIでの会話確認、同じ作業ルートでの実行残留確認を先に行います。保存済み会話の確認だけを目的に作業指示を送る必要はありません。投稿結果不明なら対象Issueの既存コメントも確認し、読戻しを含む送信結果が分かるまで再送しません。

`CLI execution`が終了コード0、`Work result`がPARTIALでも、`Report validation`が安全検査で拒否ならGitHub報告は未送信です。原本は当回の作業ディレクトリで標準CLIの保存済み会話を開いて確認してください。対象を確定できた場合は`Original`に `codex resume <UUID>` または `claude --resume <UUID>` が出ます。会話を読むだけなら追加指示の入力や `issue` の再実行は不要です。

ghの失敗は`Issue fetch`・`Destination recheck`・`Posting`・`Readback`の段階と合わせて読みます。終了値が得られた場合はその値を表示し、非0終了、timeout、起動不能、応答の解析・照合失敗を区別します。stderrは完全な単一行を検査して最大400文字まで表示します。複数行、秘密・制御文字を含む値、期限時点の断片などは固定案内になります。取得で止まったら、同じ端末で `gh issue view 123 -R owner/repo --json number,body,state,url >/dev/null` を実行し、直後の `echo $?` で現在の読取可否を確認できます。現在の成功だけで過去の失敗原因は特定できません。

Agent最終報告の読戻しは、投稿時に取得した正規の受領URLと同じコメントIDへのGETに限り、一時的な通信失敗を初回込み最大3回まで試みます。再取得の前に順に1秒・2秒待ち、各gh実行の40秒タイムアウトは維持します。対象はHTTP 408・500・502・503・504、タイムアウト、接続リセット等の明確な通信障害です。Codex・Claude Code、通知受付の有無に共通で、失敗した報告のPOSTやAgent作業は繰り返しません。

認証・権限エラー、HTTP 404・429等の対象外応答、理由不明の非0終了、不正JSON、コメントID・投稿先・本文の不一致は再取得せず停止します。回復しても、同じID・投稿先・原文全体の一致を確認した場合だけ投稿成功とします。上限まで失敗した場合は`outcome unknown`を維持し、最後の失敗を`Reason: Readback:`に表示します。完全な受領URLを取得できない場合は、この再取得を行わず結果不明とし、推測したコメントや最新コメントを選びません。

この再取得は子RunnerのAgent報告に適用します。サーバのSTATE投稿・読戻しは既存の待機と同じ要求IDの記録照合で扱い、親サーバへ同期的な再試行待機を追加しません。サーバの実行終了記録が確定して`Idle`になっても、Agent報告の確認結果が不明なら、その報告の送信成功を意味しません。報告がGitHubに存在する場合も、作業の再実行・再投稿はせず、受領URLと当回の要求ID・原文を照合してください。

### 8.2 CLIエラーを確認する

実行中はRunnerの見出しと細い罫線の下に、CLIが返した理由を表示します。たとえば、再開直後に `🔗 ❌ [owner/repo#123] Codex error` と出たら、その下のメッセージで内容を確認できます。個々の操作の失敗後もCLIが作業を続けることがあるため、当回の成否は最後の罫線内で確認してください。

| CLI・場面 | 表示する内容 |
| --- | --- |
| Codexの項目エラー、エラーイベント、ターン失敗 | `item.completed` のエラー項目、`error`、`turn.failed` に付いたメッセージ。項目単独の通知でRunnerの終了コードは変わりません |
| Codexのコマンド・ツール・ファイル変更の失敗 | コマンドの終了コードと出力、ツールが返したエラー、ファイル変更の対象と失敗理由 |
| Claude CodeのAPI・ツールのエラー | エラーの分類と説明、失敗したツールのテキスト。API再試行では理由と取得できたHTTP状態、利用制限の警告・拒否では状態と制限種別 |
| Claude Codeの実行失敗 | 最終イベントのエラー一覧・起動失敗理由・終了種別。最終回答が届かなかった場合も、取得できた理由を端末で確認できます |
| Codexの警告・MCP起動失敗（通知対応経路） | 全体または当回の親threadに属する警告、設定警告、MCP起動失敗。MCP等のツール失敗理由も表示 |
| Claude Codeの重要な状態通知 | informationalの警告・継続停止案内、保存失敗、権限拒否、worker終了通知 |
| 標準エラー出力（両CLI） | `error:`、`warning:`、`warn:`、`fatal:`、`caused by:` の診断行、日時付きの `ERROR`・`WARN`、JSONのエラーメッセージ。CLI異常時は単独の説明行も対象です |

CLI実行が異常なら、終了要約の`CLI diagnostic`に直近のイベント診断を最大4件と、取得できた標準エラーの診断を表示します。正常時は短い終了要約を維持し、標準エラーの診断があれば罫線の前に表示します。イベントに説明がなければ`No details provided`と表示します。これらの診断をGitHub報告に追記することはありません。

Claudeの失敗resultでは、エラー理由に加えて `subtype=success, is_error=true` のようにイベントの種別とエラーフラグを表示します。`success` はsubtypeの値であり、`is_error=true` ならCLIの失敗として扱います。作業結果のPASSを意味しません。親APIの利用上限エラーを確認して失敗した場合は、`Usage limit reached`と`USAGE_LIMIT`で識別します。CLIプロセス終了値が0でも、この分類とRunner終了3を維持します。

利用上限の分類はCodexの`usageLimitExceeded`、Claudeの親`assistant.error: rate_limit`、または5時間・週間等の枠が明示された拒否通知／`credits_required`を根拠とします。Claudeの通知は、照合済みの親resultが失敗した場合にだけ終了分類へ反映します。回復して正常完了した場合は成功のままです。Codexは当回thread・turnの再試行しないエラーまたは失敗turnを分類し、`willRetry: true`は標準CLIに委譲します。HTTP 429だけの通知、`rateLimitExceeded`、`allowed_warning`、モデル混雑、ツール本文や子Agentからは親の利用上限を推測しません。分類情報を取得できない経路では`CLI_ERR`を使います。

リセット予定がCLIから通知されれば既存の`Usage:`表示とCLI診断で確認できます。Runnerによるリセット時刻の推定、期限待ちの自動resume、自動再実行、モデルや課金方式の切替はありません。利用上限でも、作業判定・原文投稿・読戻しは既存条件で別々に扱い、投稿結果不明や明示拒否を利用上限の表示で隠しません。GitHubの実行終了STATEでは`end_reason:usage_limit`で終了原因を識別し、取得できた`usage`・`rate_limits`も記録します。schema_versionは1です。`--pause-on-usage-limit`を指定した場合だけ、確認済み共有枠とリセット時刻に従って同じCLIの後続起動を保留します。

別由来のClaude失敗resultは `Finished: Claude Code internal turn | ❌ Failed` と表示し、当回入力に対応する失敗と区別します。警告・ツール失敗・内部turn失敗の表示だけでは、作業判定・Runner終了値・投稿可否を変更しません。CLIの当回完了と報告検査は独立して確認します。

`Claude Code session storage warning` は標準CLIの設定や保存会話が不完全な可能性を示します。保存済み原本が必ず残っているとは判断しないでください。`Claude Code worker shutdown notice` は再開時に過去の通知が含まれる可能性があり、現在のプロセス終了を意味するとは限りません。Runnerはその通知だけで停止せず、当回の終端とプロセス終了を別に確認します。

診断は同じイベントの表示対象をまとめて検査してから短縮します。診断の要約は最大400文字で、長いものは先頭と末尾を残します。Codexのコマンド出力とClaudeのツール結果は、途中経過で全文を読めます。資格情報の疑い、制御文字、作業結果の原文を含む場合は固定案内に置き換えます。標準エラーは最大16 KiBの全文を検査します。上限超過やUTF-8として読めない場合も断片を表示しません。Claude Codeの最終回答は報告本文として扱います。

受領UUIDや内部通知・自動継続の最終resultは、[Claude Codeの入力・内部結果](#claude-codeの入力内部結果)に従って照合します。内部結果に当回入力UUIDが付いているだけでは最終報告に採用しません。

Claudeが当回の失敗resultを返した場合は、通常経路と同じ診断処理でCLIのエラー理由を表示し、入力参照の照合エラーと区別します。受領UUIDや最終resultとの対応が成立しない場合は、`Reason` に固定項目の診断を添えます。受信UUID・セッションのUUID、セッション一致、replay・syntheticフラグ、親ツールの有無、originの分類、本文の形式、照合中の件数・受領済み件数、照合対象のUUID（最大2件）などです。識別子は妥当なUUID形式だけを表示し、本文、ツール引数、任意の項目名、不正なUUID値は表示しません。診断は既存の秘密・Unicode検査と最大400文字の制約を通します。CLI内部メッセージを含め、受信イベント全文を保存する独自ログは作成しません。

```text
🔗 ❌ [owner/repo#123] Reason: Native CLI execution: Unknown Claude Code receipt UUID (event=user; uuid=<UUID>; session=<UUID>; session_match=True; replay=true; synthetic=false; parent=none; origin=missing; content=text; pending=1; acked=1; expected=[<UUID>])
🔗 ⚠️ [owner/repo#123] CLI cleanup: Runner requested child termination after stopping this run
```

`CLI cleanup` は停止後の後片付けでRunnerが子CLIに終了シグナルを送った場合に表示します。プロセス終了コードと区別して読み、143などの値だけでCLI自身が最初に異常終了したとは判断しないでください。Grepの利用不可やファイルへのアクセス拒否などのツールエラーも、Runnerの受領照合エラーとは別の問題です。原本は `Session` に示した標準CLIの保存済み会話で確認します。`--resume` による新しい指示の送信や `issue` の再実行は、原本確認だけの操作とは区別してください。

Codexの追加通知対応経路では、JSON-RPCの応答IDと通知を区別します。自分が送った要求の整数IDだけを受領証拠とし、未知ID・boolean ID・未対応のサーバー要求を拒否します。Claudeのreplay用UUID分類をCodexへ流用しません。

Codexが当回のthread・turnについて `error` 通知を出しても、モデル混雑を除き、`willRetry: true` なら標準CLI自身の再試行を案内として表示して待ちます。Runnerは再試行・再送・再開を追加しません。親スレッド内のターン不一致、再試行を示さないエラー、failed・interruptedの完了は未投稿で停止します。最終回答の項目が届いていても、当回turnが正常完了していなければ報告には採用しません。RPC拒否・エラー通知・失敗turnの説明と、RPC ID・照合状態・再試行フラグは共通の安全な診断経路へ渡します。

モデル混雑は利用枠の残量とは別です。Codexの当回thread・turnのエラー分類`serverOverloaded`、Claudeの当回sessionの`system/api_retry`で`error: overloaded`またはHTTP 529を確認すると、そのRunnerだけを終了3で停止し、当回の子CLIを後片付けします。Codexの`--no-accept-updates`／`--last`経路はJSONエラーに分類コードがないため、標準の説明`Selected model is at capacity. Please try a different model.`がある場合に限ります。ツール本文や子Agentの説明から親の混雑を推測しません。通常の通信再試行、HTTP 503だけの通知、利用枠の警告はこの停止対象ではありません。利用枠通知だけでは実行を止めず、実際にCLIが失敗したときの終了分類に使います。ClaudeのHTTP 529と429の区別は[公式APIエラー仕様](https://platform.claude.com/docs/en/api/errors)に従います。

停止時は`Reason: Native CLI execution: Model capacity unavailable`、取得済みsession、CLI実終了値と後片付けの有無を表示します。CLI終了0を作業PASSに変換せず、当回の正常完了・最終報告が確定しなければ未投稿・作業判定不能です。他IssueのRunnerとサーバ受付は継続します。Runnerは別モデルへ切り替えず、作業を再実行せず、通知受付をCLIの割込みとみなしません。利用者が保存済み会話と実終端・実行済み副作用を確認した後、必要ならモデルと新しい要求IDを明示してstart／resumeを登録してください。

仕様は [Codex App Server](https://learn.chatgpt.com/docs/app-server) と [Claude Agent SDKのメッセージ仕様](https://code.claude.com/docs/en/agent-sdk/typescript#message-types) を参照してください。SDKをRunnerの依存関係として追加するものではありません。

## 9. コマンド・JSON・状態・イベントリファレンス

各節は独立して参照できます。JSONは常に1行、未指定・null・ゼロを区別します。操作手順は前半の該当章を使い、ここで必須項目・制約・証拠を確認してください。

| 確認する内容 | 参照先 |
| --- | --- |
| 起動引数・既定値・初期設定オプション | [9.1 コマンド](#91-コマンド) |
| start／resume／notify、update／cancel、stop／release、並列・結果分岐 | [9.2 実行要求](#92-実行要求) |
| hooks／hook_policyとretryableの条件 | [9.2.2 Hooks要求](#922-hooks要求) |
| prepared／finished、通知receipt、UNKNOWN、再起動 | [9.3 状態記録](#93-状態記録通知受領再起動) |
| コンソールと固定行の意味・パターン例 | [9.4 イベント表示](#94-コンソールイベント状態分類) |
| 利用枠とトークン使用量のJSON | [9.5 rate_limits](#95-利用枠json)、[9.6 usage](#96-使用量json) |
| CLI受領・内部結果・Hooks継続・最終応答 | [9.7 CLIイベント](#97-cliイベント最終応答照合) |
| 入出力・公開検査・責務分担 | [9.8 実行契約](#98-実行経路と公開検査の契約) |
| 共通Hook設定、固定profile、隔離試験、CLI別信頼確認 | [9.9 Hooks設定](#99-hooks設定プロファイル検証) |

### 9.1 コマンド

使用法の正本は `issue --help` です。

```text
usage: issue ISSUE [--cli {codex,claude}] [--mode {review,implement}]
             [--last | --resume SESSION_ID] [--model MODEL] [--effort LEVEL] [--hooks {on,off}]
             [--hook-policy JSON]
             [--accept-updates | --no-accept-updates | --notify] [-- DISPLAY_ARGS]
       issue --server --repo OWNER/REPO [--work-root PATH]
             [--max-running N] [--poll-interval SECONDS] [--exclude-issue NUMBER]
             [--idle-backoff-after SECONDS] [--idle-timeout SECONDS] [--publish-rate-limits | --no-publish-rate-limits]
             [--queue-policy {fifo,ready-fifo}] [--pause-on-usage-limit]
       issue --init-hooks [--work-root PATH] [--setup-cli {codex,claude,both}]
             [--apply [--setup-plan SHA256]]
       issue -h | --help | --version
```

| 引数 | 必須・既定 | 値と意味 |
| --- | --- | --- |
| `ISSUE` | 通常実行で必須 | 番号（1～8桁、先頭0不可）、`OWNER/REPO#番号`、またはGitHub IssueのHTTPS URL |
| `--cli` | 任意、`codex` | `codex` または `claude` |
| `--mode` | 任意、`review` | `review` は調査、`implement` は実装。権限の渡し方は下表 |
| `--accept-updates` | 任意、既定有効 | Linuxで実行中の本文更新通知を受付。明示有効化 |
| `--no-accept-updates` | 任意 | 通知受付を使わず、Codexの `exec` またはClaudeの `--print` で実行 |
| `--notify` | 任意 | 同じ作業ルートの受付へ最新Issue本文を通知。新規CLIは起動しない |
| `--last` | 任意、省略時は新規 | Codexの `exec resume --last`、Claudeの `--continue`。同一Issueに限定されない |
| `--resume SESSION_ID` | 任意、`--last` と排他 | 指定した標準CLIのUUIDを再開。開始イベントのIDも照合 |
| `--model MODEL` | 任意、標準CLI設定 | モデルIDまたは別名。有効な値や利用資格は選択したCLIが判断 |
| `--effort LEVEL` | 任意、標準CLI設定 | 選択したCLIとモデルがサポートする推論レベル |
| `--hooks {on,off}` | 任意、標準CLI設定を継承 | 当回のHooks指定。詳細・JSON・STATEは[Hooks切替](#64-要求別hooks操作)。サーバ共通指定とnotifyでは不可 |
| `--hook-policy JSON` | 任意、指定なし | --hooks onと併用する当回のprofileと有限上限。report-repairは最大1回。新規・明示resume・--lastで共通 |
| `--` と表示引数 | 任意、追加なし | Runner引数の末尾に置く。Codexは `--color auto\|always\|never`、Claudeは `--name NAME`。区切りは省略可 |
| `-h`, `--help`, `--version` | 任意、単独使用可 | 使用方法または版を表示して終了 |
| `--init-hooks` | 独立ローカル操作 | projectのHooks設定候補をプレビュー。Issue・server・実行引数とは併用不可 |
| `--setup-cli` | 初期化で任意、both | codex／claude／bothを選ぶ |
| `--apply` | 初期化で任意、既定プレビュー | 当回の基点を照合して明示適用 |
| `--setup-plan SHA256` | 初期化適用時に任意 | 以前のプレビューとの厳密照合。--applyが必要。不一致は拒否 |
| `--server` | 任意 | フォアグラウンドで構造化要求を監視。ISSUE、CLI・mode・resume等の実行指定と併用不可 |
| `--repo OWNER/REPO` | サーバで必須 | 監視repo。Git管理下ではoriginと一致必須 |
| `--work-root PATH` | サーバ／初期化で任意、現在ディレクトリ | サーバでは子Runnerの作業先、初期化では設定対象project root |
| `--max-running N` | サーバで任意、1 | 正の整数。2以上の並列実行に対応 |
| `--queue-policy` | サーバで任意、`fifo` | `fifo`または`ready-fifo`。依存未成立は両方式で起動対象外。ready-fifoは非競合要求の排他待ち追越しを許可 |
| `--pause-on-usage-limit` | サーバで任意、既定無効 | 確認済みの共有枠枯渇と期限に従い同CLIの新規実行を保留。利用枠公開が必要 |
| `--poll-interval SECONDS` | サーバで任意、60 | 通常の監視間隔。秒単位、30未満は拒否 |
| `--idle-timeout SECONDS` | サーバで任意、0 | 連続Idleによる終了時間。0は自動終了なし、負数は拒否 |
| `--idle-backoff-after SECONDS` | サーバで任意、省略 | 連続Idle後に監視間隔を延長する開始秒数。0以上、省略時はtimeoutの半分 |
| `--publish-rate-limits` | サーバで任意、既定有効 | 観測済みの共有利用枠を実行終了STATEへ記録することを明示指定 |
| `--no-publish-rate-limits` | サーバで任意 | 共有利用枠を実行終了STATEへ記録しない。有効化指定と同時指定不可。コンソール表示には影響しない |
| `--exclude-issue NUMBER` | サーバで任意、繰返し可 | 管理用Issue等の明示除外 |
| `--request-id UUID`, `--body-sha256 HEX` | サーバ子実行で対指定 | 要求対応ヘッダと転送本文SHA照合。通常の手動実行では不要 |

モデル・推論レベル・表示引数の値には、空白だけの値、先頭ハイフン、制御文字、200文字を超える値を使用できません。再開する会話は利用者が標準CLIで確認してください。異なるCLIや同時実行間の共有ファイルへの書込みは利用者が調整します。

| CLI | review | implement |
| --- | --- | --- |
| Codex | `--sandbox read-only` | `--sandbox workspace-write` |
| Claude | `--permission-mode plan --disallowed-tools ExitPlanMode` | `--permission-mode dontAsk` |

Codexは両モードで `--ask-for-approval never`、Claudeは `--permission-prompts none` を使用します。Claudeのplanは標準CLIの操作モードです。OSレベルの読取専用化を保証しません。実際の読み書きは標準CLIと実行環境の権限にも従います。

#### 初期設定の詳細オプション

| 必要な操作 | 指定例 |
| --- | --- |
| 別のproject rootを対象にする | issue --init-hooks --work-root /ABS/PROJECT |
| Codexだけ／Claudeだけ | issue --init-hooks --setup-cli codex ／ --setup-cli claude |
| 両CLIを明示する | issue --init-hooks --setup-cli both |
| 以前のプレビューへ厳密に拘束して適用 | issue --init-hooks --apply --setup-plan SHA256_FROM_PREVIEW |

work-rootの既定は現在ディレクトリ、setup-cliの既定はbothです。Git管理下ではGit rootを対象にします。初期化は選択したCLIの--versionだけを確認し、確認済み基準はCodex 0.178.0以上、Claude Code 2.1.346以上です。未導入・古い版・不明な版は拒否し、自動更新しません。版番号だけでモデル利用資格・信頼・実効状態を認定しません。

プレビューのsetup plan SHA-256は、対象root・CLI版と実体・設定原本・権限・候補内容等を拘束します。--setup-planは--applyとの併用時だけ受け付け、指定時は以前のプレビューとの完全一致が必要です。省略時は適用コマンド内で取得した最新の基点を使用します。どちらもOS排他・全対象の基点再照合・権限検査・既存設定保持・一ファイルずつの置換・読戻しを行い、適用中に基点が変われば停止します。SHA省略は、以前のプレビューと適用までの間に行われた変更を拒否する指定ではありません。

既存の同一Stop参照も検査します。初期化が扱うhandler属性はtype:command、command、任意のtimeout（JSONで正確に表現できる整数秒1～9007199254740991）、async:false、文字列statusMessageに限定します。省略したtimeoutはCLI既定を使います。args・shell・asyncRewake・if等の追加属性、不正timeout・非同期指定、対応外のrule属性・matcherは具体的な理由で拒否し、無断修正しません。他のHookの定義は保持します。設定ファイル全体の実効性を認定する機能ではありません。[Codexの設定仕様](https://learn.chatgpt.com/docs/hooks#config-shape)・[Claudeのhandler属性](https://code.claude.com/docs/en/hooks#hook-handler-fields)を確認してください。

同時初期化はrootディレクトリのOSロックで排他し、GitHub originを照合できる場合は既存サーバ所有ソケットでも競合を拒否します。任意の標準CLI・旧Runner・Git外の実行を完全には検出できないため、終端確認は利用者の前提条件です。プロセス名の一括終了や自動停止はしません。

設定は一ファイルずつ基点再照合・一時ステージ・置換・読戻しで適用し、既存の所有者・グループ・POSIX権限・拡張属性を保持します。複数ファイルの厳密な原子性や、OSロックに従わない同一利用者の同時編集は保証しません。中断時は完全なファイルだけが残り得るため、現状を照合し、新しいプレビューから残りを適用します。結果不明で旧planを無条件再利用しません。一時ステージは捕捉可能な失敗で削除し、SIGKILL等の残留は自動回収しません。

### 9.2 実行要求

要求は実行対象Issueのコメント全体を、`ISSUE_RUNNER_REQUEST:`・半角スペース・改行なしJSONの1行にします。JSONコードフェンスや前後の説明は付けません。start／resumeの組立てには[共通テンプレート](#924-並列結果分岐テンプレート)を使います。各JSON例は独立した指定例です。`owner/repo`・番号・UUID・SHAは自分の対象へ置換してください。実際の`request_id`は操作ごとに新しく発行し、`target_request_id`には現在有効な対象要求のUUIDを指定します。

要求コメントの末尾には、Claude Codeが生成する署名 `\n\n---\n_Generated by [Claude Code](https://claude.ai/code)_` を一つだけ付けられます。

`schema_version`は整数1、`request_id`は要求ごとの新しいUUIDです。`issue`はコメントの実投稿先と一致する小文字の`owner/repo#番号`、SHAは小文字16進64桁です。SHAはJSONの表現や報告契約を含まず、取得されたIssue本文そのもののUTF-8バイト列から計算します。例えば次の読取りで確認できます。コマンドは本文を端末へ表示しません。

```sh
gh issue view 123 -R owner/repo --json body |
  python3 -B -c 'import sys,json,hashlib; print(hashlib.sha256(json.load(sys.stdin)["body"].encode("utf-8")).hexdigest())'
```

`cli`は`codex`または`claude`、`mode`は`review`または`implement`です。任意の`model`・`effort`を指定でき、省略時は標準CLIの設定を使います。通常の手動指定と同じ権限・値検査が適用されます。

全操作の共通必須項目は`schema_version`・`request_id`・`issue`・`action`です。表にない操作固有項目は指定できません。

| action | 操作対象・用途 | 共通項目に加える必須項目 | 任意項目 |
| --- | --- | --- | --- |
| `start` | 新規セッションで実行 | `cli`・`mode`・`body_sha256` | `model`・`effort`・`exclusive_with`・`depends_on`・`hooks`・`priority` |
| `resume` | 明示した標準CLIセッションで実行 | startの必須項目と`session_id` | startと同じ。`--last`相当は使わない |
| `notify` | 実行中の対象へ本文全体を追加配送 | `target_request_id`・`body_sha256` | なし |
| `update` | 未起動の待機要求を新UUIDへ置換 | `target_request_id`・`body_sha256`・`exclusive_with` | `model`・`effort`・`depends_on`・`hooks`。元要求に依存がある場合は`depends_on`も必須 |
| `cancel` | 未起動の待機要求を取り消す | `target_request_id` | なし |
| `stop` | 当回サーバ管理下の実行中Runnerを協調停止 | `target_request_id` | なし |
| `release` | 指定実行を根拠とする利用枠保留を明示解除 | `target_request_id` | なし |

`notify`・`cancel`・`stop`・`release`は、CLI・model・effort・mode・session・依存・排他を変更しません。待機要求の変更は`update`、実行中の指示変更は`notify`、待機取消は`cancel`、実行中の停止は`stop`を選びます。

##### 排他と待機列

`start`・`resume`では任意の`exclusive_with`に、同じrepo内で同時実行を禁止するIssue番号の配列を指定できます。値は1～99999999の整数です。省略・空配列は追加の排他指定なしで、同じIssueの排他は常に適用されます。`notify`には指定できません。片側が相手を列挙していれば双方を排他するため、両方の要求へ書く必要はありません。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","issue":"owner/repo#123","action":"resume","cli":"codex","mode":"implement","session_id":"11111111-1111-4111-8111-111111111111","body_sha256":"<Issue本文のUTF-8バイト列のSHA-256>","exclusive_with":[124,125]}
```

この#123の要求を先に、次に#124・#125の要求を登録すると、既定のFIFOと`--max-running 2`では#123の終端確認・終了記録の読戻し後に#124・#125を2並列で開始できます。#124・#125同士を排他する必要はありません。既に走行中の実行は中断せず、その終端を待ちます。

排他はサーバ管理下の同一repo内に適用します。待機中の要求同士は排他を保持しません。未起動の待機要求は`update`で排他条件を置き換えられます。要求コメントの編集や`notify`で実行中の排他条件を変更しません。作業結果やRunner終了コードに関係なく、実行の終端と終了記録が確定すれば排他を解除します。明示した結果による後続制御には`depends_on`を使います。技術的・業務的な成果評価は利用者・ChatGPTが行います。

開始・再開の本文SHAは、子Runnerが実際に取得した本文をCLIへ転送する前に照合します。不一致ならCLIは起動しません。

待機の既定は`--queue-policy fifo`です。依存未成立の要求を除いた受付順で開始し、先頭が排他待ちの場合は後続の非競合要求も待ちます。`--queue-policy ready-fifo`では、先行する排他待ち要求と競合しない後続を開始できます。先行要求と競合する後続は追い越せません。両方式とも依存待ちの要求は実行枠・排他を占有せず、依存先や無関係な要求の開始を妨げません。同一Issue・片側指定の相互排他・UNKNOWN保護・最大実行数は維持します。`notify`・`update`・`cancel`・`stop`・`release`は実行枠・排他待ちから分離します。別Issue間のソース・DB・成果物の競合、モデル選択、並列可否、個別操作の承認は利用者・ChatGPT等が判断してください。

| 先行する待機要求の状態 | `fifo` | `ready-fifo` |
| --- | --- | --- |
| 依存未成立 | 依存先や無関係な実行可能要求を開始できる | 同左 |
| 依存成立済み・排他待ち | 後続の新規実行は待機 | 先行待機要求とも競合しない後続だけ開始できる |
| 同一Issue・実行中との相互排他・UNKNOWNとの競合 | 競合する実行を開始しない | 同左 |
| 実行枠が満杯 | 新規実行は待機。通知・管理要求は処理する | 同左 |

##### 優先度

`start`・`resume`の任意項目`priority`は`"high"`・`"medium"`・`"low"`で、省略は`medium`です。起動できる要求を優先度の高い順、同じ優先度では受付順に評価します。`fifo`と`ready-fifo`の両方に適用し、排他・依存・利用枠・UNKNOWN・実行枠の条件は変わりません。実行中のAgentは中断せず、高優先度用の空き枠も予約しません。依存先へ優先度は引き継がれず、低優先度が自動で上がることもありません。依存確認中の高優先度より先に、起動可能な低優先度が空き枠を使う場合があります。

`update`では指定できず、置換後の要求は元の優先度を引き継ぎます。優先度を変えるには、未起動の要求を`cancel`して新しいUUIDで登録します。旧UUIDに依存する要求は`depends_on`の更新が必要です。状態記録には優先度を含めません。

v0.2.20以前は`priority`を持つ要求を拒否します。導入前に投稿した要求は、導入後の起動で未着手として復元されます。v0.2.20へ戻す場合は次の制約があります。

- `priority`を持つ要求への`cancel`・`update`が成立した履歴があると、v0.2.20は状態記録の照合で起動を拒否します。この場合は戻さず、v0.2.21以降で修正します。
- 戻す前に`priority`付き要求を`cancel`・`update`しないでください。実行中の要求がなくUNKNOWNがないことを確認して停止します。
- 未着手の`priority`付き要求は旧版では起動しません。必要な作業は`priority`なしの新しいUUIDで再要求します。再びv0.2.21にすると旧要求も復元されるため、二重実行に注意してください。

##### 依存条件と実行指示版

`start`・`resume`の任意項目`depends_on`は、先に登録した正規の実行要求UUID、同じrepo内のIssue番号、期待する指示版、許容する報告結果を指定します。省略・空配列は追加依存なしです。

依存条件間はAND、各`results`内はORです。結果は`PASS`・`PARTIAL`・`FAIL`・`未受入`だけを許可し、`UNKNOWN`は指定できません。重複依存・自己依存・循環・未知UUID・Issue不一致・通知や管理要求への依存は拒否します。Issue番号から最新実行や過去のPASSを選びません。取消・置換済みUUIDを新UUIDへ転送しません。

| 導出状態 | 条件と操作 |
| --- | --- |
| 依存待ち | 未開始・実行中・終端や投稿の未確定・UNKNOWN。関係要求を起動しない |
| 開始可能 | 依存先の実終端・finished読戻し・未編集の一意な報告・指示版・許容結果をすべて確認 |
| `BLOCKED` | 指示版不一致、取消・置換・停止、必要証拠不足、記録の不一致。未起動ならupdate／cancel可能 |
| `SKIPPED` | 報告・指示版が一致し、確定結果だけが許容外。CLIを起動せず一回のskipped STATEと完全読戻しで終端 |

報告は開始準備・終了STATEと、指定コメントIDの投稿先・投稿者・未編集・要求UUID・本文全体SHA・ISSUE_REPORTを照合します。終了0や`resolved`だけでは成立させません。報告や関連記録の取得失敗・404は未確認として保留し、削除・取消・実終了を推測しません。編集・消失を検知した関係要求も起動しません。可変の待機・BLOCKED状態を監視ごとにGitHubへ投稿しません。

次の図は、要求形式と依存先の登録資格を検査済みで、依存が1件の場合です。複数の場合は全条件を照合し、未確定の依存がある間は結果不一致だけを理由にSKIPPEDへ進めません。依存成立後も、当回要求の枠・排他・利用枠保留・本文SHA等を別に確認します。

```mermaid
flowchart TD
    R["start / resume要求"] --> D{"依存の指定あり？"}
    D -->|なし| Q["実行枠・排他・UNKNOWN・利用枠保留を確認"]
    D -->|あり| E["先行要求の実終端・終了STATE・報告原文・指示版を照合"]
    E -->|未開始・実行中・照合未確定| W["依存待ち"]
    E -->|取消・置換・停止・証拠不足・不一致| B["BLOCKED"]
    E -->|証拠と指示版が一致| V{"報告の作業結果"}
    V -->|UNKNOWN| W
    V -->|許容結果| Q
    V -->|許容外の確定結果| S["skipped STATEを一回投稿・完全読戻し"]
    S --> T["SKIPPEDで終端・CLIは起動しない"]
    Q -->|起動条件が未成立| K["待機・保留・起動拒否<br/>表示された理由を確認"]
    Q -->|全起動条件を満たす| P["preparedを投稿・完全読戻し"]
    P --> H["子Runnerが実際の本文SHAを照合"]
    H -->|一致| C["標準CLIを起動"]
    H -->|不一致| N["CLI未起動で停止"]
```

初回`instruction_revision`は実際にCLIへ渡すIssue本文のSHA-256です。サーバ通知と手動`--notify`の双方で、実配送順にCLI受領が確定した本文だけを`SHA256(bytes.fromhex(旧指示版) + bytes.fromhex(通知本文SHA))`で連鎖します。小文字16進64桁です。同一本文の重複、古い通知、拒否・明示的な未配送では更新しません。受領待ち・配送不明・順序不明が残る場合は終了時の指示版を確定しません。ACKは理解・適用・作業成功の保証ではありません。本文編集や通常コメントだけでも更新しません。通知で依存条件・排他・モデル・権限は変わりません。

最終指示版が想定と変わっても後続要求を自動変更しません。待機要求をupdateして新しいUUIDと期待版を明示してください。既存の報告本文は書き換えません。

先行要求Aの結果を待つ要求Bがある場合の例です。取消や置換は、それを直接参照する要求に影響します。さらに下流の要求まで再帰的に取り消す機能ではありません。

| 先行要求Aで起きたこと | Aを明示UUIDで参照するBの扱い |
| --- | --- |
| 指示版・報告が一致し、結果が許容内 | 他の起動条件も満たせば開始可能 |
| 指示版・報告が一致し、確定結果だけが許容外 | SKIPPED。BのCLIは起動しない |
| notifyのCLI受領でAの最終指示版が変わった | Bの期待版と違えばBLOCKED。必要ならBをupdateする |
| 待機中のAをcancelした | BはBLOCKED。B自体は取消済みにならず、update／cancelできる |
| 待機中のAを新UUIDへupdateした | Bは置換元UUIDを参照したままBLOCKED。Bの依存先変更にも明示updateが必要 |
| 実行中のAへstopを送信済み、または停止結果が未確認 | Bを自動成立させない。Aの報告にPASSがあっても同じ |
| Aの終端・報告・受領結果が未確定 | 必要な証拠が揃うまでBを開始しない |

要求のJSON重複キー・不正型・未知項目・対象不一致を拒否します。GitHubの実投稿者IDを`gh`認証ユーザーのIDと照合し、Closed・PR・除外Issueを実行しません。通常コメント、Runner報告、本文更新だけでは起動しません。同じGitHub認証主体を使うAgentの意図的な偽装は独立して排除できません。

#### 9.2.1 待機要求の変更・取消

現在のサーバの待機列にある、未起動の`start`／`resume`だけを操作できます。起動時に復元された要求も対象です。全枠使用中やFIFO先頭の排他待ち中も処理します。同じ監視周期で取得した管理要求は投稿順に処理し、その後で実行を開始します。未取得の将来コメントまでは待ちません。開始準備を確定した要求、実行中・終了済み・置換済み・取消済み・UNKNOWNの要求は対象外です。

更新では、新しいUUIDを`request_id`にし、現在有効な要求IDを`target_request_id`へ指定します。コメントは対象と同じIssueへ新しく追記します。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","issue":"owner/repo#123","action":"update","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","body_sha256":"<更新後本文のUTF-8バイト列のSHA-256>","exclusive_with":[],"model":"利用可能なモデルID","effort":"high"}
```

`body_sha256`と`exclusive_with`は必須です。`exclusive_with:[]`は追加排他なしを意味し、同じIssueの排他は維持します。`model`・`effort`は任意ですが、**省略した項目は元の指定を引き継がず、標準CLIの既定設定へ戻します**。明示する値はstart／resumeと同じ検査を通し、`null`・空文字は使えません。`hooks`は省略時に元指定を保持し、Booleanを明示すると変更します（[Hooks切替](#64-要求別hooks操作)）。`depends_on`も指定した配列で完全置換します。元要求に依存がある場合は省略できず、解除には`"depends_on":[]`を明示します。依存のない要求のupdateでは省略できます。新UUIDについて依存グラフを再検査し、FIFO位置は維持します。repo・Issue・start／resume区分・CLI・mode・sessionは元要求から継承し、変更する項目として指定できません。

成立すると元IDは置換済みになり、updateの新IDが実行要求IDになります。FIFO位置は元のままで、枠・相互排他・UNKNOWNを再評価します。起動直前の本文SHA照合も行います。後続のupdate／cancel、実行後のnotify、報告ヘッダには新IDを使います。旧IDを新IDへ自動転送しません。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","issue":"owner/repo#123","action":"update","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","body_sha256":"<更新後本文のUTF-8バイト列のSHA-256>","exclusive_with":[],"model":"利用可能なモデルID","effort":"high","state":"updated"}
```

取消は、新しい管理UUIDと現在有効な対象IDだけを指定します。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"dddddddd-dddd-4ddd-8ddd-dddddddddddd","issue":"owner/repo#123","action":"cancel","target_request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc"}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"dddddddd-dddd-4ddd-8ddd-dddddddddddd","issue":"owner/repo#123","action":"cancel","target_request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","state":"cancelled"}
```

成立すると対象を待機列から除去し、対象IDと取消管理IDを再使用しません。再登録は新しいstart／resume要求でFIFO末尾へ入れます。実行中Agentの中断や排他解除には使いません。

要求形式を満たす変更・取消は次の順に処理します。図の「保留」からは同じ管理UUIDの記録照合だけを行い、投稿を繰り返しません。

```mermaid
flowchart TD
    C["新UUIDでupdate / cancelを追記"] --> V{"同じIssueの未起動待機要求で対象資格が一致？"}
    V -->|いいえ| R["rejected STATEを投稿・読戻し<br/>対象要求は変更しない"]
    V -->|はい| P["updated / cancelled STATEを一回投稿"]
    P --> F{"成立記録の完全読戻しを確認？"}
    F -->|未確認| H["対象の起動を保留<br/>同IDの記録を照合・再投稿なし"]
    H -->|照合成立| F
    F -->|確認済み| A{"管理操作"}
    A -->|update| U["元IDは置換済み<br/>新IDを元のFIFO位置へ"]
    A -->|cancel| X["対象IDと管理IDを終端<br/>対象を待機列から除去"]
    U --> D["元IDを参照する直接の後続はBLOCKED<br/>依存先を自動変更・自動取消しない"]
    X --> D
    U --> Q["残る待機要求を起動条件に従って再評価"]
    X --> Q
```

| 操作 | 対象ID | 新しい管理要求ID | 待機順・後続への影響 |
| --- | --- | --- | --- |
| `update`成立 | 置換済みになり起動しない | 新しい有効な実行要求IDになる | 元のFIFO位置を保持。元IDへの依存を自動転送しない |
| `cancel`成立 | 取消済みになり起動しない | 管理要求として終端 | 対象を除去し、後続を再評価。対象への直接依存はBLOCKED |
| 取消後に新しい`start`／`resume`を登録 | 取消済みIDは再使用しない | 新しい実行要求IDを発行する | FIFO末尾へ追加。依存・排他・本文SHA等を通常どおり検査 |
| 書込み結果不明 | 起動を保留 | 同IDの成立記録を照合する | 未確定の操作を成立済みと扱わず、対象を起動しない |

依存を解除して更新する例です。対象に依存がある場合は、`depends_on:[]`を明示し、本文SHAと排他条件も完全指定します。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"88888888-8888-4888-8888-888888888888","issue":"owner/repo#124","action":"update","target_request_id":"eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee","body_sha256":"<当回本文SHA-256>","exclusive_with":[],"depends_on":[]}
```

更新・取消は、一つの成立STATEを投稿して全文読戻しが完了した後にだけ待機列へ反映します。書込み結果不明時は対象を保留し、同じ管理UUIDについて対象Issueの全ページから、投稿者・投稿先・未編集・原文全体・一意性を照合します。記録が見つからなくても自動再投稿しません。未確定の後続管理要求も投稿順を維持し、その対象を起動しません。同じ対象の起動を保留し、実行中の処理・通知・表示は継続します。待機列の追越しはqueue-policyと依存・排他条件に従います。

対象外の操作は`state:"rejected"`に管理要求・対象ID・固定理由を記録します。`target_not_pending`は現在の未起動待機要求ではない、`target_issue_mismatch`はIssue不一致、`target_not_eligible`はClosed・PR・除外等です。不正JSON・未知項目・編集・投稿者不一致等は要求として受理せず、検査可能なコメントIDを通常ログへ表示します。拒否はサーバ全体を停止しません。

サーバ再起動時は、確定済みupdate/cancelを投稿順に適用し、置換後の有効IDを元のFIFO位置へ戻します。置換・取消済みIDや管理操作を再実行せず、成立STATEは投稿者・投稿先・未編集・原文全体・一意性を照合します。未確定の管理要求は通常の処理経路で、復元した対象の起動前に処理します。開始準備が残るUNKNOWNの排他は維持し、実行済みか不明な要求を再実行しません。結果不明時はSTATEと実プロセスを照合してください。既存要求やSTATEの編集・削除による復旧はしません。

#### 9.2.2 Hooks要求

schema_versionは1で、`hooks`はstart／resume／updateだけに指定できる任意の**JSON Boolean**です。文字列、0／1、null、配列、オブジェクトは拒否します。notify／cancel／stop／releaseには指定できません。

| CLI | `--hooks on`の起動引数 | `--hooks off`の起動引数 | 対象経路 |
| --- | --- | --- | --- |
| Codex | `--enable hooks` | `--disable hooks` | App Server stdio、exec、新規・明示resume・exec resume --last |
| Claude Code | `--settings '{"disableAllHooks":false}'` | `--settings '{"disableAllHooks":true}'` | --printのtext／stream-json入力、新規・resume・continue |

ClaudeのJSONは固定オブジェクトです。任意の設定文字列やシェル式は受け付けません。共有config・settings・資格情報・信頼DBを書き換えないため、同じサーバでon／off要求を並行実行できます。非対応CLIによる引数拒否は既存のCLI異常として扱い、指定を外した再実行や別経路への切替は行いません。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","action":"start","cli":"codex","mode":"implement","body_sha256":"<本文のUTF-8バイト列のSHA-256>","hooks":true}
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","issue":"owner/repo#124","action":"resume","cli":"claude","mode":"implement","session_id":"11111111-1111-4111-8111-111111111111","body_sha256":"<本文のUTF-8バイト列のSHA-256>","hooks":false}
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","issue":"owner/repo#123","action":"update","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","body_sha256":"<更新後本文のUTF-8バイト列のSHA-256>","exclusive_with":[],"hooks":false}
```

| 要求の指定 | start／resume | update |
| --- | --- | --- |
| `hooks:true` | on | onへ変更 |
| `hooks:false` | off | offへ変更 |
| 項目なし | CLI設定継承 | 元要求の指定を維持。元も未指定なら未指定を維持 |

updateの`hooks`省略は、`model`／`effort`省略時の既定値復帰とは異なります。明示指定からCLI設定継承へ戻す場合は、未起動要求をcancelして新UUIDでstart／resumeを登録してください。更新の対象資格、FIFO位置、依存条件、本文SHA照合、排他、一回性は[待機要求の変更・取消](#921-待機要求の変更取消)と同じです。

##### hook_policyと当回コンテキスト

| 項目 | 必須・型・範囲 |
| --- | --- |
| profile | ASCII英字で始まる英数字・`_`・`-`の1～64文字。パス・コマンド・シェル式不可 |
| max_continuations | JSON整数0～10、report-repairは0～1。0は自動継続禁止 |
| max_elapsed_seconds | JSON整数1～86400。起動からStop判定時の継続を許す秒数 |
| max_no_progress | JSON整数1～10。前回から改善のない連続判定の上限 |

4項目すべて必須、未知項目・重複キー・Booleanの整数代用は拒否します。hook_policyはstart/resume/updateだけが受け付け、start/resumeはhooks:trueが必要です。updateの実効hooksがtrueでないobjectも拒否します。null解除はupdateだけです。新しい有効UUIDへの置換とFIFO・依存・排他・起動時SHA照合は維持します。hooks自体を未指定へ戻す場合はcancelと新規要求を使います。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"11111111-1111-4111-8111-111111111111","issue":"owner/repo#123","action":"start","cli":"codex","mode":"implement","body_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","hooks":true,"hook_policy":{"profile":"report-repair","max_continuations":1,"max_elapsed_seconds":1800,"max_no_progress":1}}
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"22222222-2222-4222-8222-222222222222","issue":"owner/repo#123","action":"update","target_request_id":"11111111-1111-4111-8111-111111111111","body_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","exclusive_with":[],"hook_policy":null}
```

updateでprofile／上限を変えるときはnullを完全なobjectへ置き換えます。依存付きの元要求には既存どおりdepends_onの完全配列も必要です。cancel、stop、release、notifyにhooks／hook_policyを付けません。実行中に変更する新規resumeは別UUIDとsession_idを明示し、ポリシーを省略で引き継ぎません。

Runnerはpolicy指定時だけ、当回CLIの環境変数ISSUE_RUNNER_HOOK_CONTEXTへ次のcompact JSONを渡します。起動元の同名変数は破棄し、policyのない要求へ継承しません。CLIがHookへ環境を引き継ぐ経路の共通契約であり、CLI固有の受領応答ではありません。

```json
{"schema_version":1,"issue":"owner/repo#123","request_id":"11111111-1111-4111-8111-111111111111","body_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","cli":"codex","mode":"implement","workspace_root":"/ABS/PROJECT","hook_policy":{"profile":"report-repair","max_continuations":1,"max_elapsed_seconds":1800,"max_no_progress":1},"state_path":"/tmp/issue-runner-EXAMPLE/hook-state.json","started_at":1797800000.0,"started_monotonic_ns":1000000000}
```

modeはRunnerのreview／implement、issueはrepoを含む対象、request_idはサーバ有効UUIDまたは手動当回UUID、body_sha256は実際に渡す初回本文のSHA、workspace_rootは実行対象の正規化済み絶対rootです。Hook本体のrootとイベントcwdの両方を拘束し、別rootの検査結果を使いません。started_atは起動時Unix秒、started_monotonic_nsは同じホストの単調時計です。すべて当回起動時に固定し、通知で更新しません。秘密・全文・会話履歴は渡しません。

state_pathは当回専用TemporaryDirectory（700）のスロット（600、要求fingerprintとゼロ計数を持つ初回object）です。Hookが回数・進展・判定中の一時状態を所有し、Runnerは初回状態の作成だけを担当し、以降の状態から作業評価・反復制御を行いません。通常終端・捕捉可能な例外では削除され、SIGKILL／OS停止時の回収は保証しません。独自永続管理ファイル・共有カウンタ・履歴DBにはしません。共通Hookは既存ファイルの所有者・権限・ロックを検査し、欠落・空・破損・途中中断では継続を拒否します。同一OS利用者による意図的な改変への独立保証ではなく、環境や出力を本人認定・独立審査・作業完了証明に転用しません。

max_elapsed_secondsはStop時の継続可否だけを制御し、実行中Agentを強制終了しません。stop_hook_active、Hook timeout、CLI固有の継続制限も要求全体の絶対上限ではありません。共通Hookの計数は当回要求だけで、他のHook・CLI自身の継続回数とは別です。全体の停止は既存stopと実終端確認を使います。標準CLIから適用を直接確認できない場合はSTATEの未確認値を維持します。

##### report-repair

Stopのlast_assistant_messageを、コードブロック外の一意な最終行ISSUE_REPORTとして解析します。例：

```text
ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL","retryable":true}
```

retryableは任意のJSON Booleanです。trueは、現行責務・権限・情報・承認内で完遂可能、具体的な補修対象と次の実施内容が明確、追加判断・承認・外部条件が不要、同じ失敗の無意味な反復ではない場合にだけAgentが指定します。Runner／Hookは申告の業務的な正しさをAIで評価しません。

共通Hookの継続条件は、正規の当回workspace・状態・Stop入力、有効で一意なPARTIAL報告、retryable:true、実装mode、指定profile、回数・時間・無進展の停止条件未到達のANDです。report-repairは上限1で、PASS・FAIL・UNKNOWN・未受入、retryable:false／欠落、不正報告・検査不能では継続しません。機械検査型も補修可能なPARTIAL／retryable:trueを必要とし、固定検査が不合格な場合だけ継続します。読み取り専用のreviewには補修継続を適用しません。

補修可能性の申告指示は、hook_policyを明示したimplement実行の初回入力・通知へだけ付加します。Hooks未指定時やreviewの既存入力契約は維持します。

report-repairはAgent申告による限定再試行です。独立した機械検査、作業成功、正式受入の証拠ではありません。Hook診断から報告を生成・変更せず、continue:false後にAgentが新しいPARTIALを生成する保証もありません。

#### 9.2.3 個別停止・利用枠解除

`stop`は当回サーバが管理する同一Issueの実行中Runnerだけを対象にします。新しい管理UUIDと、現在有効な実行UUIDを指定し、本文SHA・モデル・実行引数・依存条件は含めません。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"ffffffff-ffff-4fff-8fff-ffffffffffff","issue":"owner/repo#123","action":"stop","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"ffffffff-ffff-4fff-8fff-ffffffffffff","issue":"owner/repo#123","state":"prepared","action":"stop","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"ffffffff-ffff-4fff-8fff-ffffffffffff","issue":"owner/repo#123","state":"finished","stop":"signal_sent"}
```

preparedの完全読戻し後にだけ、保持している対象子Runner実体へ一度SIGTERMを送ります。標準CLIの停止と後片付けは既存Runnerの経路を使い、無関係なPIDへ送りません。受付・送信・対象実終端は別段階です。`stop`結果は`signal_sent`・`not_sent`・`unknown`で、送信直前に自然終了していれば`not_sent`です。対象外・既に停止中等は`rejected`で固定理由を残します。未起動なら`cancel`を使用し、UNKNOWNや終了済み要求へstopしません。

送信後も実終端と対象実行のfinished読戻しまで排他を保持します。停止結果不明時のシグナル再送、過去stopの再実行はしません。送信済み又は未確認の停止を受けた実行は、報告にPASSがあっても自動依存成立に使いません。報告原文や作業結果を書き換えず、副作用を取り消したとも扱いません。他のRunner・通知・管理・監視は継続します。

```sh
issue --server --repo owner/repo --max-running 2 --poll-interval 60 --queue-policy ready-fifo --pause-on-usage-limit
```

`--pause-on-usage-limit`は既定無効です。有効時は、親CLIの正規USAGE_LIMIT終端と、同じCLIが報告した共有枠の使用率100%以上・残量0・有効なリセット時刻を根拠に、同じCLIの新規start／resumeを保留します。Codexは共有`bucket:codex`のprimary／secondary、Claude Codeは`five_hour`／`seven_day`を対象にし、モデル固有の枠を共有枠へ推定拡大しません。共有範囲・枯渇・期限を特定できなければ診断だけを出します。複数の有効な共有制限がある場合はすべての制限を扱います。

別CLI・既存実行・通知・管理要求・監視は止めません。リセット時刻到達後は起動条件を再評価するだけで、回復を認定せず、失敗したUUIDを再実行しません。警告・混雑・通常リトライ・子Agentだけのエラーでは保留を生成しません。定期的な利用枠照会・追加AI呼出し・モデル切替・購入はありません。復元にはGitHubの終了原因と`rate_limits`を使うため、`--no-publish-rate-limits`との併用は引数エラーです。

手動で回復を確認した場合は、現在有効な保留の根拠となる実行UUIDを対象にreleaseします。同じIssueへ新しい管理UUIDで追記します。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"99999999-9999-4999-8999-999999999999","issue":"owner/repo#123","action":"release","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"99999999-9999-4999-8999-999999999999","issue":"owner/repo#123","action":"release","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","state":"released"}
```

一つのreleased STATEを完全読戻し後、その対象実行を根拠とする保留だけを解除します。他の枯渇条件・依存・排他・UNKNOWNは解除しません。未成立・期限切れ・別Issue・解除済みは拒否します。結果不明なら保留を維持して同ID照会だけを行い、再投稿・再実行しません。

通常ログの`Queue:`は、実行中件数／上限、`ready`（起動可能・枠待ち）、`dependency`（依存確認待ち）、`exclusive`（排他・FIFO待ち）、`blocked`、`usage`（利用枠保留）、`unconfirmed`（終端・管理・通知の確認待ち）を、待機列と要求の分類が揃った時点で、集計値が変化した場合だけ表示します。要求の起動可否を判定している間の一時的な待機列の増減は出力せず、未分類要求をBLOCKEDとして表示しません。集計を確定できるまでQueue行の更新を待ち、その間もCLI出力・通知受領・固定イベント行の表示は継続します。待機の理由は対象Issue・要求UUID・必要な依存先と固定理由で識別します。開始・終了・SKIPPED・停止・解除は既存固定イベント行にも表示します。依存待ち・BLOCKED・利用枠保留・未確定処理が残る間はIdleやIdleタイムアウトへ進みません。表示失敗は実行結果を変えません。

起動時は全履歴の要求・prepared・finished・通知・変更・取消・skipped・停止・解除を照合し、未起動要求だけを復元します。互換性のあるschema_version 1の既存記録は読み込みますが、依存成立に必要な証拠がない終了記録からPASSを補いません。新項目を解釈できない版への切戻しは、その記録が存在するrepoでサーバ起動に失敗する可能性があります。記録の削除・編集・再作成・再実行で回避せず、読取互換のある実体を使用してください。GitHub権限で記録が削除された場合、独自永続記録を持たないRunnerは完全復元と一回性を保証できません。404だけで削除・取消・実終端を判定せず、利用者が保存会話・OS実体・GitHub記録を照合してください。

#### 9.2.4 並列・結果分岐テンプレート

##### 共通テンプレート

この例は同じrepoの別Issueを使い、サーバの`--max-running 2`を前提にします。既定の実行枠は1で、そのままでは並列になりません。空き枠があれば同じ監視周期で複数の要求を開始できますが、厳密な同時刻の開始は保証しません。実行枠やqueue-policyは利用者がサーバ起動時に指定する設定で、要求JSONから変更できません。稼働中のサーバがある場合、例のために二重起動しないでください。

本節の並列はIssueごとのRunnerの並列です。CLI内部の[サブエージェント](#53-サブエージェント)の数を`max-running`で制限するものではありません。依存待ちは両queue-policyで実行枠を占有しないため、以下の例はいずれでも使えます。図は通常の対象照合・起動条件を満たす場合の順序を示します。

`<H_A>`～`<H_D>`は、それぞれのIssue本文を完全読戻しして計算したSHA-256へ置き換えます。この例では実行中のnotifyを行わないため、先行の期待`instruction_revision`もその先行本文のSHAと同じです。本文SHAは自身の配送本文、依存の指示版は先行実行の入力列を識別します。`request_id`は新規生成し、例のUUIDを再使用しません。依存先UUID・target_request_id・セッションID・SHAは確認した値を使い、推測しません。

| 記号 | 対象と役割 | 本文SHA |
| --- | --- | --- |
| A | #123で先行作業 | `<H_A>` |
| B | #124でClaude Codeによるレビュー | `<H_B>` |
| C | #125でCodexによるレビュー | `<H_C>` |
| D | #126でB・Cの結果を受けた後続作業 | `<H_D>` |

```mermaid
flowchart LR
    A["A #123 先行作業"] -->|PASS・期待指示版一致| B["B #124 レビュー"]
    A -->|PASS・期待指示版一致| C["C #125 レビュー"]
    B -->|PASS・期待指示版一致| D["D #126 後続作業"]
    C -->|PASS・期待指示版一致| D
```

次の4行は**それぞれ別のIssueへ投稿する別コメント**です。複数Issueの要求を一つのJSONや配列へまとめません。依存先を先に正規登録し、その要求コメントを読み戻してから後続を登録します。この例の登録順はA、B、C、Dです。待機要求は実行枠を使わないので、実行枠2でも4件を事前登録できます。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","action":"start","cli":"codex","mode":"implement","body_sha256":"<H_A>"}
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee","issue":"owner/repo#124","action":"start","cli":"claude","mode":"review","body_sha256":"<H_B>","depends_on":[{"issue":123,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","instruction_revision":"<H_A>","results":["PASS"]}]}
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"77777777-7777-4777-8777-777777777777","issue":"owner/repo#125","action":"start","cli":"codex","mode":"review","body_sha256":"<H_C>","depends_on":[{"issue":123,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","instruction_revision":"<H_A>","results":["PASS"]}]}
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"66666666-6666-4666-8666-666666666666","issue":"owner/repo#126","action":"start","cli":"codex","mode":"implement","body_sha256":"<H_D>","depends_on":[{"issue":124,"request_id":"eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee","instruction_revision":"<H_B>","results":["PASS"]},{"issue":125,"request_id":"77777777-7777-4777-8777-777777777777","instruction_revision":"<H_C>","results":["PASS"]}]}
```

各Issue本文に、その担当作業・完了条件・許可範囲を記載します。B・Cが同じ作業ルートを使っても、Runnerは作業コピーの分離やファイル競合判断をしません。並列にできない組合せには[相互排他](#排他と待機列)を指定します。B・Cを並列にしたい場合、互いを`exclusive_with`へ列挙しません。相互排他だけではPASS待ちにならず、結果確認が必要なら`depends_on`を使います。

モデル・effortは各要求に明示するか、標準CLIの設定へ委譲します。Runnerが利用可能なモデルや作業に適したモデルを選ぶことはありません。継続作業では該当要求を`action:resume`へ変更し、対象CLIの確認済み`session_id`を追加します。実行要求UUIDと標準CLIのセッションUUIDは別です。

##### 結果別分岐

A・B・Cの共通テンプレートを使い、B・CのAへの依存の`results`だけを次のように置き換えます。分岐先の作業内容・CLI・model・effortも要求作成時に決めます。

| 分岐先 | Aの結果の許容集合 | 意図 |
| --- | --- | --- |
| B | `["PASS"]` | AがPASSなら進める |
| C | `["PARTIAL","FAIL","未受入"]` | Aの確定結果がこのいずれかなら進める |

```mermaid
flowchart TD
    A["Aを実行"] --> E{"正常終端・報告・期待指示版を確認？"}
    E -->|未確定・不成立| H["待機またはBLOCKED<br/>自動分岐しない"]
    E -->|確認済み| R{"ISSUE_REPORT.result"}
    R -->|PASS| B["Bが起動候補<br/>CはSKIPPED"]
    R -->|PARTIAL・FAIL・未受入| C["Cが起動候補<br/>BはSKIPPED"]
    R -->|UNKNOWN| W["B・Cとも依存待ち"]
```

RunnerはB・Cの条件を独立に判定します。許容集合が重なれば両方が起動候補になり、一方だけを優先選択する動作ではありません。1本だけ選びたい場合は集合を重ねません。ここでの`FAIL`は、正常な報告に記された作業結果です。CLI異常、利用上限、投稿失敗を`FAIL`へ読み替えて別CLIを自動実行することはありません。

##### 組み合わせるときの制限と確認手順

| 組み立て方 | 扱い |
| --- | --- |
| `depends_on`にBとCを列挙 | AND。両方の証拠・指示版・許容結果が必要 |
| 一つの依存の`results`に複数値を列挙 | その依存の結果についてOR |
| 「BまたはCのどちらかが完了したらD」 | 要求間のOR合流は非対応。必要な分岐を確認して、後続要求を明示登録する |
| 排他的な結果分岐の後に、B・C両方へ依存するDを置く | 一方がSKIPPEDになるためDは自動開始しない。待機要求が残ればIdleにもならない |
| 同じIssueの2要求を同時実行 | 同一Issue排他により同時には実行しない |

要求コメントの投稿・完全読戻しで確認できるのはGitHubへの登録です。待機中のstart／resumeに専用のaccepted／queued STATEはないため、preparedがないことだけで「未受付」や「待機中」を断定しません。必要なら利用者にUUID付きのコンソール表示を確認してもらいます。

投稿後は各実行要求UUIDでSTATEを追います。`prepared`だけでCLI開始成功や作業PASSを宣言せず、開始された可能性がある要求を再発行しません。終了判定には、[終了STATEの照合情報](#93-状態記録通知受領再起動)が指す報告全文を読み、当回の作業結果とDoneを確認します。`runner_exit:0`だけでは後続条件や作業成功を判断しません。

通知や変更で指示版・要求UUIDを変える場合は、[後続への影響表](#依存条件と実行指示版)に従い、必要な待機要求を明示update／cancelします。型・形式・未編集条件等で拒否された要求を、同じUUIDの編集や再投稿で修正しません。結果不明時は同じ記録を照合し、自動再送しません。サーバの稼働設定や実終端をGitHubだけから確定できない場合は、その点を不足情報として利用者に確認します。

各パターンで現れる開始・終了・待機・通知の共通メッセージは[コンソール例](#サーバの開始追加通知管理表示)、実行順の見え方は[固定イベント行のパターン例](#パターン別の固定イベント行)にまとめています。

### 9.3 状態記録・通知受領・再起動

起動時の全履歴取得は、最終ページ番号が分かる2ページ目以降を、最大4件の同時通信で先行取得します。起動後の監視と個別Issueの照合は1件ずつ取得します。一つでも失敗した場合は未送信の取得を止め、部分結果を使わず起動しません。履歴内の不正な要求は、件数・Issue番号・拒否理由を1行にまとめて表示します。起動前24時間以内に投稿された分は、同じ行の末尾の`last 24h`に、Issue番号とコメントIDを新しい順に5件まで示し、残りは件数だけを示します。起動後に届いた不正な要求は1件ずつ表示します。拒否理由は、不足した必須項目名（`missing exclusive_with`など）、`edited after posting`（投稿後の編集）、`duplicate request_id`（要求IDの重複）、`unknown dependency or Issue mismatch`（依存先が未登録又はIssue不一致）、`cyclic dependency`（依存の循環）です。それ以外の形式不正には理由を付けません。`update`で作った新しい要求IDに依存する要求は、その`updated`記録が投稿された後に登録してください。先に登録すると依存先が未登録として拒否されます。起動時の全履歴取得後は、初回取得の最早HTTP Dateから1秒重ねた時刻を、新着取得の下限に固定します。ページ取得中や同秒の新着も照合し、取得済みコメントIDと要求IDで重複を除外します。この時刻は実行を許可する投稿時刻の境界ではありません。応答時刻や新しいコメントの時刻へ取得下限を進めないため、起動後に投稿された要求が遅れてAPIに現れても、以降の監視で取得対象に残ります。取得ページ途中の失敗では索引を確定しません。起動後のコメントが増えるとページ数とAPI呼出し量も増えます。監視間隔とrate limit時の待機はそのまま適用します。取得対象の`since`は、[GitHubのコメントAPI](https://docs.github.com/en/rest/issues/comments#list-issue-comments-for-a-repository)の最終更新時刻による絞込みです。


GitHubには`ISSUE_RUNNER_STATE: {...}`の1行コメントで開始準備と終了を記録します。指定した`exclusive_with`と`depends_on`は開始準備記録にも保存します。開始準備の全文読戻し後だけ実行・配送し、結果不明の書込みを無条件に再投稿しません。報告ヘッダの`Runner request`で要求へ対応付け、Agent最終報告原文は変更しません。実行終了STATEの項目は下表と[HooksのSTATE](#hooksのstate)、[使用量](#96-使用量json)、[利用枠](#95-利用枠json)で定義します。CLI・session・モデルは使用量の観測情報にも含まれ得ますが、報告全文や同じ作業結果をSTATEへ複製しません。通知は受付・受領を段階別に記録します。終了コード0でも作業PASSとは限りません。3から未投稿・作業失敗を推測せず、報告とコンソールを確認します。

実行終了STATEには、確認できた場合だけ`report_comment_id`（報告コメントID）、`report_sha256`（ヘッダを含む投稿本文全体のUTF-8 SHA-256）、`instruction_revision`（当回の実効指示版）、固定値`end_reason`を含めます。作業結果はSTATEへ複製せず、照合済み報告のISSUE_REPORTから取得します。`usage`・`rate_limits`とAgentの原文は同じ取得・検査経路を使います。preparedには指定された`depends_on`も保存します。

| end_reason | 意味 |
| --- | --- |
| `completed` | CLIと構造化報告・投稿・全文読戻しが正常完了。作業PASSとは別 |
| `not_started` | CLI起動前に停止 |
| `cli_error` | CLI異常、応答欠落、途中中断等 |
| `usage_limit` | 親CLIの正規イベントで利用枠枯渇を確認 |
| `report_error` | 報告の公開検査・投稿・読戻しが正常完了していない |
| `invalid_report` | ISSUE_REPORTの判定が不正 |
| `stopped` | 明示停止された実行 |
| `unknown` | 投稿等の結果が未確定 |

終了記録の例です。山括弧の値は実際に確認した小文字16進64桁へ置換します。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","state":"finished","runner_exit":0,"end_reason":"completed","report_comment_id":1234567890,"report_sha256":"<投稿本文全体SHA-256>","instruction_revision":"<確定した指示版SHA-256>"}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee","issue":"owner/repo#124","state":"skipped","reason":"dependency_result"}
```

任意の終了メタデータを含まない終了記録も読み込めます。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","state":"finished","runner_exit":0}
```

実終了を回収した子の終了STATEは、未確認の間メモリに保持します。GitHubの通信・rate limit待機によってまだ初回送信していない記録は、待機解除後に一度送信します。複数の子が同時に終わった場合も未送信の記録を破棄しません。送信または読戻しが不明な場合は、同じ要求ID・投稿先・投稿者・未編集・原文全体・一意性を既存コメントの全ページで照合し、自動再投稿しません。存在しない記録を成功とみなさず、不一致・重複した終了記録ではUNKNOWNを解除しません。確定するとIdle・排他の状態を再評価します。

診断には`request`、実際の`runner_exit`、失敗段階`phase=post`（投稿）・`readback`（読戻し）・`reconcile`（既存記録照合）を表示します。未送信は`state record pending (not sent)`、送信後の未確定は`state record UNKNOWN`として区別します。Agentの報告投稿・作業結果とは別の管理記録であり、終了STATEの失敗だけから報告未投稿や作業失敗を推測しません。未確定記録が残る間はIdleを表示しません。

開始準備があり終了確認のないstart／resumeはUNKNOWNです。同じ要求IDは再実行せず、そのIssueや排他で関係するIssueの新しいIDの要求も起動しません。UNKNOWNにより拒否された要求は、そのサーバ内で自動再試行しません。次回起動時もUNKNOWNが残れば起動できません。拒否理由には未確定の元Issueと要求IDを表示します。通知の結果不明も再送しません。利用者が元のコンソール・標準CLI保存済み会話・OS上の実行残留・GitHub報告を照合し、子Runnerと関連CLIが実際に終端したことを確認した場合だけ、UNKNOWNとなった元実行のIssueへ、次の確認記録を新しいコメントで追記します。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","state":"resolved"}
```

これは`gh`認証ユーザーによる実終端確認であり、元作業のPASS・報告送信成功・未実行を宣言するものではありません。元要求IDは再使用できません。続行するなら、実行済み副作用も確認して新しいIDのstart／resumeを登録します。自動UNKNOWN解消や過去実行への再接続はありません。要求・状態記録は運用上追記専用とし、削除・書換えによる完全復元は保証しません。GitHubへの記録とOS起動の厳密な原子性も保証しません。

Ctrl+Cの初回は新規受付・起動を止め、待機要求を破棄し、実行中のRunnerと報告処理の正常終端を待ち、未送信の終了STATEはGitHubの待機解除後に初回送信します。送信結果不明の記録の確定を無期限には待たず、停止時に要求ID・終了値・段階を警告します。子を独立セッションで起動するため、親へのCtrl+CはCLIへ直接伝播しません。もう一度中断すると、管理中の子RunnerへSIGTERMを送り、その既存のCLI後片付けを待ちます。終了STATEの未送信待機も打ち切り、未確認記録を警告します。強制終了やホスト停止時は残留・報告成否を確認し、必要ならUNKNOWNとして扱ってください。GitHub経由で対象一件だけを停止する場合は`stop`を使います。

サーバと管理下の実行が終端し、不明状態を照合した後は通常の手動コマンドへ戻れます。待機要求がサーバ停止後に起動することはありません。GitHub通信失敗・rate limitでは受付処理を待機し、取得GETは再開できますが、Agent実行・不明な投稿・通知は自動再試行しません。`Retry-After`・利用枠リセット予定を考慮します。[GitHubのページング](https://docs.github.com/en/rest/using-the-rest-api/using-pagination-in-the-rest-api)では、repo名形式と数値repo ID形式の次ページリンクに対応し、数値IDは対象repoの実IDと照合します。ページ途中の失敗では要求索引を進めません。

独自の永続設定・ログ・DB・キュー・session保存・ソケットファイルは作成しません。OS排他と実行状態はメモリで扱い、永続記録はGitHub、CLI履歴は標準CLIへ委譲します。秘密の検査は、項目名と値の並びや既知の鍵の形式を対象にします。名前を伴わない値、独自形式、CLI自身の履歴やモデルへ渡る内容は伏せられません。秘密を含み得るコマンドの実行は、作業指示やCLI側の権限・Hookで防いでください。一時ファイルを使うのは次の場合だけです。`--no-accept-updates`・`--last`の指示入力とCodexの最終応答ファイル、`hook_policy`指定時の`hook-state.json`、`--init-hooks --apply`の置換用ファイルです。サーバはLLMを使いませんが、起動されたCLIには契約に応じた利用枠・料金が発生します。サーバ経路は合成GitHubと隔離プロセスで検証し、実GitHubの要求投稿から実モデル起動までの受入は別途必要です。

サーバの通知は、要求ID・対象実行要求ID・本文SHAを開始準備へ記録し、Runner受付とCLI受領を別々に確認します。

通知の例です。先にIssue本文を更新してSHAを計算し、新しい要求IDを使います。

```text
ISSUE_RUNNER_REQUEST: {"schema_version":1,"request_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","issue":"owner/repo#123","action":"notify","body_sha256":"<更新後本文のUTF-8バイト列のSHA-256>","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"}
```

通知は管理中の対象要求・生存する子Runner・OS資格情報・通知実行UUIDを照合し、取得本文SHAも配送前に確認します。別実行へ再接続しません。全実行枠が使用中でも通知を処理できます。Runner受付はCLI受領・作業反映・完了の保証ではありません。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","issue":"owner/repo#123","state":"finished","notification":"received"}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","issue":"owner/repo#123","state":"receipt","target_request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","body_sha256":"<更新後本文のUTF-8バイト列のSHA-256>","notification":"ack","message_id":"11111111-1111-4111-8111-111111111111"}
```

`finished/notification:received`は通知コマンドのRunner受付結果で、CLI受領は未確認です。続く`receipt/notification:ack`だけが、当回のCodexのturn／steer応答、またはClaude Codeの受領イベントを照合済みであることを示します。`message_id`は標準CLIへ送った入力の内部UUIDです。子Runnerの匿名パイプから、管理する子実体・対象要求・通知要求・本文SHA・入力UUIDを照合して記録します。ログ文字列、Runner終了0、最終報告の存在からackを推測しません。

次の図は、開始準備の完全読戻しと通知の正常受領が成立する経路です。受付とCLI配送は独立して進み、CLI受領がGitHubの受付記録より先に届く場合もあります。サーバは照合情報を保持し、受付記録の確認後に受領結果を追記します。

```mermaid
sequenceDiagram
    participant U as 指示者
    participant G as GitHub
    participant S as サーバ
    participant R as 子Runner
    participant C as Codex / Claude Code
    U->>G: Issue本文を更新し、notify要求を新UUIDで追記
    Note over U,G: 本文SHAとtarget_request_idを明示
    S->>G: 要求を照合し、preparedを投稿・完全読戻し
    S->>R: 対象実行を固定して既存notify経路を呼ぶ
    Note over S,R: 実際の配送本文SHA・実行UUID・子実体を照合
    par Runner受付
        R-->>S: received（CLI受領は未確認）
        S->>G: finished / receivedを一回投稿・完全読戻し
    and 標準CLIへの配送と受領
        R->>C: 更新後のIssue本文全体を配送
        C-->>R: 当回入力に対応する正規受領応答
        R->>R: 配送順に受領が揃った入力の指示版を更新
        R-->>S: 匿名パイプで受領識別情報を通知
    end
    S->>G: receipt / ackを一回投稿・完全読戻し
    Note over U,C: ackは指示の理解・作業反映・完了を保証しない
```

| 確認する段階 | 正本・証拠 | 後続制御上の意味 |
| --- | --- | --- |
| Issue本文の変更 | GitHubのIssue本文 | これだけでは配送も指示版更新もしない |
| Runner受付 | `finished`の`notification:received` | CLI受領は未確認。作業成功に置き換えない |
| CLI受領 | 照合済みの正規応答と`receipt`の`notification:ack` | 確定した配送順で指示版を更新。後続要求の期待版は書き換えない |
| 作業への反映 | Agentの最終報告・Doneに対する利用者／ChatGPTの確認 | Runnerが意味的に自動認定しない |
| 依存先としての終了確認 | 実終端・終了STATE・報告原文・指示版・有効なISSUE_REPORT | ack単独では依存成立にしない |

| notification | 意味 |
| --- | --- |
| `received` | Runner受付。CLI受領を待つ中間結果 |
| `ack` | 標準CLIの正規受領応答を確認。理解・適用・作業完了の保証ではない |
| `rejected` | RunnerまたはCLIによる明示拒否。段階はfinished／receiptで区別 |
| `not_delivered` | 対象が実行中でない、本文SHA不一致等で送信前に停止 |
| `duplicate` | 同じ本文を既に受付済み。今回の本文は再配送していない |
| `stale` | より新しい取得順の通知が先に受付済みのため拒否 |
| `unknown` | 配送またはCLI受領の証拠が不足。自動再送しない |

`received`または配送不明の`finished/unknown`の後には、`receipt`で`ack`・CLIの`rejected`・`unknown`のいずれか一回だけを確定します。受領待ちはメモリで追跡し、他Issueの監視・起動・終了処理・ログ排出を止めません。対象Runnerの終了と表示パイプの全回収後も証拠がなければ`unknown`とし、先に確認したackは、その後CLIが異常終了しても維持します。通知受領だけを理由にAgentの作業結果を変更しません。

結果記録も一度投稿して全文を読み戻します。応答喪失・不一致では同じ要求ID・同じ段階の既存記録を全ページ照会し、無条件再投稿しません。サーバ強制終了やGitHub障害で最終STATEが残らなければ、GitHubからは受領未確認のままです。自動復旧・再配送はせず、対象のコンソールと標準CLI保存会話を照合してください。Agentの指示反映は最終報告・Doneを利用者またはChatGPTが確認します。

結果は`gh issue view 123 -R owner/repo --comments`またはGitHub上で、通知要求IDに対応するprepared・finished・receiptを確認します。手動`issue 123 --notify`の操作と終了値は同じです。手動通知にも固定行の受付・受領を表示しますが、GitHubの通知要求がないため専用のreceipt STATEは作成しません。

#### HooksのSTATE

明示指定した要求は、prepared・updated・finishedへBooleanの`hooks`を保持します。updatedには省略によって継承した値も記録し、その新UUIDで起動・終了を照合します。実行前拒否のrejectedにも、要求で明示した値を保持します。Agentの報告原文、ISSUE_REPORT、Runner報告ヘッダは変更しません。

| 終了STATEの任意項目 | 型 | 意味 |
| --- | --- | --- |
| `hooks` | Boolean | 当回要求のon／off。未指定ならHooks関連3項目とも省略 |
| `hooks_override_applied` | Boolean | 起動時指定の適用を直接確認できた場合だけ記録。CLI未起動ならfalse。通常の初期化応答や引数構築だけでは適用を確認できないため省略 |
| `hooks_effective` | Booleanまたはnull | 利用者が制御できるHooksの確認済み実効状態。不明ならnull。現在利用するCLIイベントは実効状態を提供しないためnull |

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","issue":"owner/repo#123","state":"finished","runner_exit":0,"hooks":false,"hooks_effective":null}
```

例はHooks項目に絞っています。実際の終了STATEには既存のusage・報告照合情報等も条件に応じて含まれます。on指定はHookの**定義済み・信頼済み・発火済み・作業完了**を証明しません。管理者ポリシーが優先し、offでも管理者が必須とするHooksの停止は保証しません。管理者による強制無効化、プロジェクト信頼、個別Hookの信頼確認を迂回せず、信頼を付与する操作や`/hooks`画面の操作は利用者に委ねます。仕様は[Codex Hooks](https://learn.chatgpt.com/docs/hooks)、[Claude Code Hooks](https://code.claude.com/docs/en/hooks)、[Claude Code設定](https://code.claude.com/docs/en/settings)に従います。

hook_policy指定時はprepared、updated、finishedへ実効objectを記録し、要求と履歴の一致を検査します。解除はupdatedのhook_policy:nullに限ります。

| finished項目 | 意味 |
| --- | --- |
| hook_policy | 要求された実効設定。Hookが実際に使った証拠ではない |
| hook_policy_applied | CLI未起動が確認できる場合だけfalse、起動後・不明時はnull。trueは受け付けない |
| hook_policy_stop_reason | 直接確認できる正規証拠がないためnull |

現行経路ではHookプログラムによる受領・適用・停止理由を直接証明する共通CLIイベントを採用していません。したがって起動後はapplied:null／stop_reason:nullです。未起動のfalseはend_reason:not_startedまたはhooks_override_applied:false等の未起動証拠と照合し、子のstarted／launchedとの矛盾を拒否します。終了イベント・投稿前検査・履歴復元で同じ条件を使います。起動引数・環境設定・初期化成功からtrueや停止理由を推定せず、Agent報告・作業結果も改変しません。必要な実適用は利用者が隔離試験や正規CLIで確認します。

**機械検査と作業報告の契約**：AgentのISSUE_REPORT:PASS、Hookの有限継続停止、検査合格、Hookの適用確認は別の判定です。

| 観測内容 | 扱い |
| --- | --- |
| AgentのPASS報告 | 報告した作業結果。Hook検査の合格・適用を保証しない |
| Hookのcondition_met | その時点の固定入力に対する検査成立。永続的な受入証拠やAgentのPASSには変換しない |
| 上限到達・検査未達・Hook未適用 | 機械検査の合格として扱わない。診断から報告を生成・変更しない |
| applied:null／stop_reason:null | 適用・停止理由は未確認。合格へ補完しない |

depends_onのresults:["PASS"]は検査済み報告と指示版を条件にする機能で、Hook検査の合格条件を追加する機能ではありません。機械検査の合格が必須の後続は、利用側で対象入力に対する正規の検査証拠を確認してから要求を登録するか、既存update／cancelで保留・調整します。AgentのPASSやCLI正常終了だけで未達検査を合格扱いして自動起動する運用はしません。Runnerは一時Hook状態を終了後の証拠として採用せず、追加LLM・永続台帳・独自反復制御を追加しません。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"11111111-1111-4111-8111-111111111111","issue":"owner/repo#123","state":"finished","runner_exit":0,"hooks":true,"hooks_effective":null,"hook_policy":{"profile":"report-repair","max_continuations":1,"max_elapsed_seconds":1800,"max_no_progress":1},"hook_policy_applied":null,"hook_policy_stop_reason":null}
```

### 9.4 コンソールイベント・状態分類

通常ログはコンソールだけへ出します。子Runnerの英語・アイコン・Issue表示を維持し、識別のない本文行にはIssueを補います。コンソール文字列から成功を判定しません。正常な定期監視ごとの表示はありません。

対応するTTYでは、最下段に開始・終了・通知・待機変更・取消イベントを固定します。VS Code端末（xterm.js系、`TERM_PROGRAM=vscode`・`TERM=xterm`または`xterm-256color`）、tmux、GNU Screenと、そのバックエンドを使うbyobuが対象です。tmux／screen内は`TMUX`・`STY`または`TERM_PROGRAM=tmux`と、`screen`・`tmux`系の`TERM`を組み合わせて検出します。byobuの設定変数だけでは有効にしません。64桁・4行未満、非TTY、リダイレクト、未知の端末では通常ログへ戻します。端末名だけがxtermである場合は対応を推測しません。

```text
01:00 #123 Started -> 01:05 #123 Notify ACCEPTED -> 01:05 #123 Notify ACK -> 01:20 #123 Ended PARTIAL -> Idle
```

固定行には時刻・Issue番号・イベント・判定の順で表示し、要求UUIDは表示しません。時刻は通常`HH:MM`、直前のイベントと日付が変わる最初のイベントだけ`MM/DD HH:MM`とします。最初のイベントは`HH:MM`です。日付は発生時のローカル日付を保持し、再描画やリサイズでは変えません。要求UUIDは内部照合・追加通知の宛先・GitHubの要求／状態記録と報告ヘッダに保持します。同じIssueの連続実行を厳密に区別する場合は、GitHubの要求IDを確認してください。開始は子Runnerが標準CLIプロセスを実際に起動した時点、終了は子Runnerの終了・出力回収時に表示します。時刻は既存の終了表示と同じローカルタイムゾーンです。子から匿名パイプで固定項目だけを受け、通常ログを解析しません。表示通知の欠落・不整合は固定行をUNKNOWNにするだけで、実行・投稿の判定を変更しません。CLI受領の記録は、同じパイプの識別情報を照合できた正規受領イベントだけを証拠とします。

| 終了イベントの例 | 意味 |
| --- | --- |
| `Ended PASS` / `Ended PARTIAL` / `Ended FAIL` / `Ended UNKNOWN` | 報告済みの作業判定。Runner終了0をPASSへ置換しない |
| `Ended PASS:REPORT_ERR` | 作業判定はPASSだが、報告投稿・読戻しは正常完了していない |
| `Ended UNKNOWN:CLI_ERR` | 標準CLIの正常完了を確認できない |
| `Ended UNKNOWN:USAGE_LIMIT` | 親CLIの正規エラーで利用上限を確認し、実行が失敗した |
| `Ended UNKNOWN:INVALID_REPORT` | 投稿原文は保持し、構造化した作業判定は不成立 |
| `Ended NOT_STARTED` | CLI起動前に停止 |
| `Notify ACCEPTED` / `Notify ACK` | Runner受付／CLI受領。作業反映・完了は未確認 |
| `Notify DUPLICATE` / `Notify STALE` / `Notify REJECTED` / `Notify NOT_DELIVERED` / `Notify UNKNOWN` | 通知の再配送なし／古い通知の拒否／明示拒否／未配送／結果不明 |
| `Updated` / `Cancelled` | GitHubの成立STATEを完全読戻しし、待機要求を変更／取消 |
| `Control REJECTED` / `Control UNKNOWN` | 管理要求の拒否／STATE書込み未確定で対象保留 |
| `Skipped` | 許容外の依存結果を確認し、CLIを起動せず終端記録を読戻し済み |
| `Stop SIGNAL_SENT` / `Stop NOT_SENT` / `Stop UNKNOWN` | 停止シグナル送信／自然終了等で未送信／送信結果不明。対象の実終端は別途確認 |
| `Ended STOPPED` | 明示停止を受けた管理下Runnerの実終端を確認。副作用の取消や作業PASSを意味しない |
| `Released` | 指定実行を根拠とする利用枠保留の明示解除を完全読戻し済み |

受付済みの実行・待機・通知・管理要求の処理がなくなり、開始準備後の終端未確認記録も残っていないときは、固定行の末尾に`Idle`を表示します。たとえば#108が終了しても#72が実行中なら表示しません。最後のRunnerの終了・出力回収と終了STATEの完全読戻し、通知結果等の必要な記録処理が完了してから表示します。新しい要求を受け付けると消え、状態が変わらない間は繰り返し再描画しません。これはサーバが把握する処理残件がないという意味で、PARTIAL等の業務上の課題解消や、まだ取得していないGitHub要求の不存在を保証しません。履歴イベントには追加せず、狭い画面でも古いイベントから落として現在状態を残します。

実行中・起動可能な要求がなく、分類済みの待機start／resumeだけが残る場合は、末尾に`Blocked`を表示します。依存待ち・排他待ち・BLOCKED・利用枠保留をまとめた表示で、個別要求のBLOCKED判定とは区別します。内訳と理由は通常ログの`Queue:`とUUID付きの`Waiting:`で確認します。実行中・起動判定中・未分類要求・通知や管理要求の処理中・終了記録等の確認中・サーバ停止中は`Blocked`を表示しません。待機要求が起動可能になれば消え、全残件がなくなれば`Idle`へ変わります。`Blocked`ではIdleタイムアウトは進まず、自動取消・再実行・排他解除・GitHubへの状態追加は行いません。

固定行はASCIIだけで構成し、古いイベントから単位ごと表示対象外にします。右端に折り返さない長さを使い、表示用メモリは最大64イベントです。通常ログの日本語・絵文字・ANSI装飾は通常領域でそのまま表示します。イベント・現在状態・端末サイズの変化時に固定行を更新し、API待機中もサーバの一出力経路で子ログを排出します。停止シグナルのハンドラからは表示せず、停止受付の通知も通常の出力処理で行います。

端末の幅・高さが変わると、通常ログの末尾より後ろにある旧固定行を消し、最下段を確保してスクロール領域とイベント行を更新します。ログの途中出力がある場合は、改行まで領域変更と固定行更新を待ちます。64桁・4行未満では通常ログへ戻り、必要な大きさに戻ると固定表示を再開します。通常ログやスクロールバック全体を消去する処理は行いません。幅に入らないイベントは単位ごと表示対象外になるため、狭い画面では最新の一件だけ、または空欄になる場合があります。固定行に残らないイベントはGitHubの要求・終了記録と通常の終了報告で確認します。

上段固定はスクロール領域の上端を下げ、通常ログがスクロールバックへ入らない場合があるため使用しません。下段固定はDECSTBMで上端を画面先頭に保ち、代替画面や履歴消去を使いません。[xterm.jsのスクロール処理](https://github.com/xtermjs/xterm.js/blob/master/src/common/services/BufferService.ts)と[GNU Screenのスクロール処理](https://sources.debian.org/src/screen/5.0.1-3/ansi.c/)で履歴への扱いを確認しています。tmux・screen・byobu内の履歴は、それぞれのコピー／スクロールバック機能で確認してください。外側の端末の履歴とは区別します。

tmuxとbyobu（tmuxバックエンド）では固定表示・リサイズに対応します。接続クライアントでのスクロールバック保持とCtrl+C時の復元は個別の受入対象です。GNU Screenとbyobuのscreenバックエンドは実機未受入です。端末表示の確認は、実GitHubの要求から実行・投稿するサーバ全体の受入とは区別します。

正常終了、Ctrl+C、捕捉可能な異常ではスクロール領域・カーソル・装飾を通常状態へ戻します。端末制御の失敗時は固定表示を止め、Runnerの結果には反映しません。SIGKILLや接続消失後の復元は保証しません。必要なら端末の標準リセット機能を使ってください。固定行は実行・承認・評価の正本ではなく、ベル・再通知・評価管理・永続通知履歴はありません。tmux・screen・byobuのステータスバーや設定は変更せず、pane／window内の最下段を使います。これらを製品の必須依存として追加することもありません。


Issue Runner 0.2.22の案内は `🔗`（Runner共通）・種別絵文字・`[owner/repo#番号]`・英語メッセージの順に表示します。Codex・Claude Codeから届いた本文やエラーの説明は翻訳せず、細い罫線内で表示します。Runnerの表示とCLI由来の内容を区別できます。対象確定前のエラーは `[unresolved]`、Issueを指定しないhelp・バージョン表示は `[runner]` です。

```text
━━━━━━━━━━━━━━━━━━━━
🔗 🏁 [owner/repo#123] Finished: Runner | ✅ Completed (exit 0)
🔗 ℹ️ [owner/repo#123] Session: Codex / 11111111-1111-4111-8111-111111111111
🔗 ℹ️ [owner/repo#123] Work result: PASS
🔗 ✅ [owner/repo#123] GitHub report: posted and verified https://github.com/owner/repo/issues/123#issuecomment-123456
🔗 ℹ️ [owner/repo#123] Tokens: unavailable (not reported by native CLI)
🔗 ℹ️ [owner/repo#123] Time: 2026/12/04 09:15:42 JST (elapsed 8m 37.8s)
━━━━━━━━━━━━━━━━━━━━
```

各行の `[owner/repo#番号]` は、当回に照合した対象です。独立した `Issue:` 行は設けません。`Session` は今回起動したCLIとその会話IDで、未起動は `not started`、起動後にIDを確認できなかった場合は `ID unconfirmed` です。

`Time` は端末のタイムゾーンでの終了時刻、`elapsed` は起動からの経過時間です。時間・分・秒は `h`・`m`・`s` で表し、中断・起動前停止でも同じ行に表示します。モデル・推論レベルなどの公開可能な詳細は投稿済みコメントのヘッダで確認できます。Runnerが付加する投稿ヘッダは英語で、AIの最終報告原文は変更しません。

Runnerが生成する日時は、サーバ起動時の`monitoring updates since`、終了時刻、利用枠のリセット時刻、固定イベント時刻を含め、OSまたは`TZ`環境変数のローカルタイムゾーンに従います。通常の日時表示は`YYYY/MM/DD HH:MM:SS TZ`（例：`2026/12/15 11:35:29 JST`）です。固定イベント行は`HH:MM`、日付境界だけ`MM/DD HH:MM`の短縮表示です。GitHub APIで照合・送受信する日時はUTCのまま扱い、標準CLIやAgentの原文に含まれる日時は書き換えません。

#### サーバの開始・追加・通知・管理表示

通常ログの共通例を以下へまとめます。日時・repo・Issue・UUID・SHAは例で、山括弧は実際の値に置き換わります。Runner終了時の全文要約は直上の例を使い、各パターンでは繰り返しません。

サーバ開始時は次のように表示します。この行だけではqueue-policy等の全設定を判定できないため、ChatGPTへ稼働条件を渡す場合は起動コマンドも伝えます。

```text
🔗 🚀 [runner] Started: server for owner/repo; slots 2; interval 60s; restored 0 pending requests; monitoring updates since 2026/12/19 09:00:00 JST
```

Ctrl+Cを1回押したときの停止受付と、管理下のRunner・報告処理を待った後の終了表示です。この間には各Runnerの終了要約が入る場合があります。Idleタイムアウト時の停止理由と最終行は[サーバの自動終了](#6-サーバモード並列実行hooks)を参照してください。

```text
🔗 ⏹️ [runner] Stopping: new requests disabled; waiting for running Runners and reports
🔗 🏁 [runner] Finished: server | ✅ Stopped; check UNKNOWN records before manual operation
```

| 場面 | コンソールの特徴行 | 読み方 |
| --- | --- | --- |
| 新規要求を追加したが、全枠使用中 | `🔗 ℹ️ [runner] Queue: running 2/2; ready 1; dependency 0; exclusive 0; blocked 0; usage 0; unconfirmed 0` | 起動条件を満たす枠待ち1件。追加だけの専用Added／Accepted行はない |
| Runnerを起動 | `🔗 🚀 [owner/repo#123] Started: Runner (Codex / implement)` | 実行開始の表示。作業成功を意味しない |
| CLIの開始を観測 | `🔗 🚀 [owner/repo#123] Started: Codex turn` | Claudeでは`Started: Claude Code session`。どちらも後続は当回の終了判定で確認 |
| Aを待つB | `🔗 ℹ️ [owner/repo#124] Waiting: WAITING; request=<Bの要求UUID>; reason=dependency_pending; dependencies=#123/<Aの要求UUID>` | Aが未開始・実行中等の依存待ち |
| 指示版不一致でBを保留 | `🔗 ℹ️ [owner/repo#124] Waiting: BLOCKED; request=<Bの要求UUID>; reason=instruction_revision_mismatch; dependencies=#123/<Aの要求UUID>` | Bの期待版とAの実効版が違う。自動でBを書き換えない |
| 結果不一致でCを起動しない | `🔗 ℹ️ [owner/repo#125] Skipped: dependency result; request=<Cの要求UUID>` | skipped STATEを完全読戻し済み。CLIは起動していない |
| 待機要求をupdate | `🔗 ℹ️ [owner/repo#124] Updated: request <新しい要求UUID>; target <置換元UUID>` | 新IDが有効。元IDは起動しない |
| 待機要求をcancel | `🔗 ℹ️ [owner/repo#124] Cancelled: request <取消管理UUID>; target <取消対象UUID>` | 対象を待機列から除去済み。実行中Agentの停止ではない |
| 起動済み等でupdate／cancelを拒否 | `🔗 ⚠️ [owner/repo#124] Control REJECTED: request <管理UUID>; target <対象UUID>; target_not_pending` | 操作不成立。対象を変更・停止したとは扱わない |
| 個別stopの送信結果 | `🔗 ℹ️ [owner/repo#123] Stop: signal_sent; target=<対象実行UUID>; actual termination is confirmed separately` | シグナル送信と実終端は別。Endedまで確認する |
| 利用枠保留 | `🔗 ℹ️ [owner/repo#125] Waiting: USAGE; request=<要求UUID>; reason=usage_reset_pending` | 依存のない要求の例。同じCLIの起動を保留中 |
| 利用枠保留のrelease | `🔗 ℹ️ [owner/repo#123] Released: usage hold; request=<解除管理UUID>; target=<保留根拠の実行UUID>` | 対象根拠の保留だけ解除。他の起動条件は残る |

新規要求の追加と、実行中への追加指示notifyは別の操作です。notifyの共通例は次のとおりです。手動では最初の2行は通知側端末、最後の行は実行中Runner側に出ます。サーバnotifyではサーバ端末へ集約されます。

```text
🔗 📥 [owner/repo#123] Update accepted (CLI receipt unconfirmed)
🔗 ℹ️ [owner/repo#123] Body SHA-256: <通知本文SHA-256>
🔗 📨 [owner/repo#123] CLI received the update (work completion unconfirmed)
```

最後の行が出なければ、受付だけを根拠にCLI受領を宣言しません。GitHubから確認する際は[通知STATEの意味](#93-状態記録通知受領再起動)に従います。Queueは集計の変化を示すもので、個別要求の確定状態はUUID付きの理由とSTATEで照合します。

#### パターン別の固定イベント行

以下は[使用パターン](#924-並列結果分岐テンプレート)に対応する、特徴部分だけの表示例です。実際には直前のイベントも残り、表示幅を超えると古いイベントから省略されます。時刻・並列の終了順・別要求間の表示順は例です。`Started`と`Ended`の間の経過ログは通常ログ領域へ出ます。

| パターン | 固定行の特徴部分 |
| --- | --- |
| B・Cの独立2並列 | `09:01 #124 Started -> 09:01 #125 Started -> 09:03 #124 Ended PASS -> 09:04 #125 Ended PARTIAL -> Idle` |
| Aの後にB・Cを並列 | `09:05 #123 Ended PASS -> 09:05 #124 Started -> 09:05 #125 Started` |
| B・Cの両方を確認してDへ合流 | `09:08 #124 Ended PASS -> 09:09 #125 Ended PASS -> 09:09 #126 Started` |
| 結果別分岐でAがPASS | `09:05 #123 Ended PASS -> 09:05 #124 Started -> 09:05 #125 Skipped` |
| 結果別分岐でAがPARTIAL | `09:05 #123 Ended PARTIAL -> 09:05 #124 Skipped -> 09:05 #125 Started` |
| 実行中へのnotify | `09:02 #123 Notify ACCEPTED -> 09:02 #123 Notify ACK` |
| 待機要求のupdate／cancel | `09:02 #124 Updated -> 09:03 #125 Cancelled` |
| 実行は終わり、起動できない待機要求が残る | `19:07 #168 Ended FAIL -> 19:07 #263 Skipped -> Blocked` |

分岐の非選択側は`Skipped`と表示され、`Started`は出ません。末尾の`Idle`・`Blocked`は現在状態で、履歴イベントではありません。表示条件と終了・通知・管理イベントの詳細は[固定行のイベント一覧](#93-状態記録通知受領再起動)を使います。

開始は `🚀 Started: <処理名>`、終了は `🏁 Finished: <処理名> | <状態絵文字> <結果>` に統一します。終了の種別は常に🏁で、成功・失敗・結果不明などはその後半に表示します。

```text
🔗 🚀 [owner/repo#123] Started: Codex command
🔗 🏁 [owner/repo#123] Finished: Codex command | ✅ Completed (exit 0)
🔗 🚀 [owner/repo#123] Started: Codex command
🔗 🏁 [owner/repo#123] Finished: Codex command | ❌ Failed (exit 9)
```

| 表記 | 意味 |
| --- | --- |
| `🚀 Started: ...` | 起動・ターン開始・ツール要求など、観測した開始。Claude Codeの `... request` は実行要求を表す |
| `🏁 Finished: ... \| ✅ Completed` | 該当処理の正常完了 |
| `🏁 Finished: ... \| ❌ Failed` | 該当処理の失敗 |
| `🏁 Finished: ... \| ❌ Rejected` | 明示拒否 |
| `🏁 Finished: ... \| ⚠️ Unknown` | 終了値や結果が未確認 |
| `🏁 Finished: Runner \| ⏹️ Interrupted` | Runner中断 |
| `🏁 Finished: Runner \| ❌ Not started` | 起動前停止 |
| `🏁 Finished: Runner \| ❌ Usage limit reached` | 利用上限による失敗。終了コードは3、`Failure type: Usage limit reached (USAGE_LIMIT)`も表示 |
| `ℹ️ ...` | 案内・識別情報・CLI出力の見出し |
| `📥 Update accepted ...` | Runnerが追加通知を受理。CLI受領は未確認 |
| `📨 CLI received the update ...` | CLIが追加指示を受領。作業反映・完了は未確認 |
| `⚠️ ...` / `❌ ...` | 警告・エラー診断。`Output hidden for safety` は安全上の非表示 |

開始・終了は対応するCLIイベント等で確認できる場合だけ表示し、欠けたイベントを補いません。終了値が不明なコマンドや成功・失敗を確認できないツール結果を `Completed` と表示しません。Claude Codeのツール結果に明示的な `is_error` がない場合も `Unknown` とします。CLIのターン完了、ツール結果、Runner全体の終了は別の処理です。途中の失敗通知後もCLIが作業を続けることがあります。

Runner全体の終了コードは最後の太い罫線内の `Finished: Runner`、依頼した作業の結果は `Work result` で確認します。

| 終了コード | `Finished: Runner` の結果 | 意味 |
| --- | --- | --- |
| 0 | `✅ Completed` | CLIの正常完了、有効な作業結果、GitHub投稿の本文一致を確認。作業結果がFAIL・PARTIALの場合も含む |
| 2 | `❌ Not started` | 引数、作業場所、CLIの有無、Issueの取得などで停止。作業は未実行 |
| 3 | `❌ Failed` | CLI実行、応答確認、報告検査、安全検査、投稿先照合などで停止。`Reason`・`CLI execution`・`Report validation` で詳細を確認 |
| 3 | `❌ Rejected` | GitHubの明示拒否 |
| 3 | `⚠️ Unknown` | GitHubへの送信結果・全文一致が未確認 |
| 130 | `⏹️ Interrupted` | 操作やシグナルによる中断。セッションと対象Issueで状態を確認 |

`Work result` はAIの申告で、PASS・FAIL・PARTIAL・UNKNOWN (agent report)・NOT ACCEPTED（報告値は「未受入」）の5種類です。CLI起動前の停止は `not run`、当回応答や有効な結果欄を確認できない場合は `undetermined` です。Runnerの正常終了を作業PASSと読み替えないでください。結果欄が不正でも、安全な本文は投稿できます。

サーバ自身の終了0は受付停止後に子Runnerを回収して停止したことを表します。個々の子の成功・作業PASSを意味しません。サーバの致命的な起動・処理エラーは終了3、引数解析の拒否は終了2です。子の結果は各Runner表示・既存報告・最小の終了記録で確認してください。

| `GitHub report` | 意味と確認先 |
| --- | --- |
| `posted and verified` | コメントのID・対象Issue・全文一致を確認。併記URLで読める |
| `not sent` | 送信前に停止。`Reason` 等で段階を確認 |
| `rejected` | GitHubの明示拒否。対象Issue・アクセス権・投稿内容を確認 |
| `outcome unknown` | 送信を試みたが受領や全文一致を確認できていない。再送前に受領URLや対象Issueを確認。自動再送はしない |

### 9.5 利用枠JSON

標準CLIから利用枠通知が届くと、報告された残量とリセット予定を表示します。Codexは通知対応経路の`account/rateLimits/updated`、Claudeは両経路の`rate_limit_event`を使います。Codexの使用率と枠の長さ、Claudeの`utilization`・`resetsAt`・取得できた`unifiedWindows`を読み、5時間枠は`5h`、週間枠は`7d`として表示します。枠の長さが確認できないCodex通知は`primary`・`secondary`で区別します。モデル別など別の枠が報告されれば、その区別も表示します。

```text
🔗 ⚠️ [owner/repo#123] Usage: Codex / 5h / 10% remaining / resets 2026/12/05 20:30:00 JST (in 30m 0.0s)
🔗 ℹ️ [owner/repo#123] Usage: Claude Code / 7d / 70% remaining / resets 2026/12/08 12:00:00 JST (in 64h 0m 0.0s)
```

`Usage`行は枠ごとの初回と残量20%・10%・0%の閾値に達したときに表示し、同じリセット期間の同じ警告は繰り返しません。CLI自身の利用制限エラー・警告は別に表示します。リセット予定は端末のタイムゾーンで表示します。リセットまでの時間は、今後作業できる残り時間ではありません。予定時刻を過ぎても、利用可能になったとは推測しません。

値がない場合は`remaining unavailable`・`reset time unavailable`と表示するか、両方なければ表示しません。使用率が常に得られることや、5時間枠・週間枠の両方が毎回通知されることは保証しません。CLIから更新がない間、別端末の利用による残量変化も取得しません。Codexの`--no-accept-updates`と`--last`のexec経路では利用枠を取得せず、終了STATEの`rate_limits`も省略します。

サーバは既定で、子Runnerが受信した最新の利用枠を実行終了の`ISSUE_RUNNER_STATE`へ任意項目`rate_limits`として記録します。`--publish-rate-limits`は明示的な有効化指定です。記録を無効にする場合は`--no-publish-rate-limits`を指定します。両オプションの同時指定は拒否します。指定の有無でコンソール表示は変わりません。**アカウント等の共有契約に関する残量情報なので、公開リポジトリ等へ記録してよいか確認し、不要な場合は明示的に無効化してください。**

```sh
issue --server --repo owner/repo --max-running 2
```

利用枠情報をGitHubへ記録しない場合も、既存のコンソール表示は維持します。

```sh
issue --server --repo owner/repo --max-running 2 --no-publish-rate-limits
```

`rate_limits`は当回実行の消費量ではなく、当回に観測した共有枠・モデル別枠の最新値です。表示の閾値に達していない更新も保持し、同じ`bucket`・`window`の値を受信順に置き換えます。通知されなかった別の枠は、その枠を最後に観測した`observed_at`のまま保持します。別々の通知の数値を一つの観測へ合成せず、欠落した使用率・長さ・リセット予定を前の通知から補いません。実行間の状態継承や全通知の履歴保存はありません。

Codexは`rateLimits.limitId`を`bucket`とし、`primary`・`secondary`を独立して記録します。報告された別bucketも分離します。`limitId`が取得できない通知をコンソールで表示できても、記録用のbucketは推定しません。Claudeは`bucket`を`claude`とし、`rateLimitType`または`unifiedWindows`に実際に存在した`five_hour`・`seven_day`・`seven_day_opus`・`seven_day_sonnet`・`seven_day_overage_included`だけを記録します。共有枠とモデル別枠を合算せず、報告のないモデル別枠を作りません。`unifiedWindows`内に同じ枠がある場合は、その枠全体を優先し、外側の数値で穴埋めしません。`unifiedWindows`は[公開実測](https://github.com/anthropics/claude-code/issues/91857)のある任意情報で、常に存在する公開仕様とはみなしません。Claudeの記録は照合済み親sessionからの通知に限ります。

`rate_limits`の外枠は`cli`（`codex`または`claude`）と、空でない`windows`配列です。配列は`bucket`・`window`の順に整列し、同じ組の重複はありません。各要素は以下の8項目を持ちます。

| 項目 | 型と意味 |
| --- | --- |
| `bucket` | 文字列。Codexが報告した`limitId`、またはClaudeの`claude` |
| `window` | 文字列。Codexは`primary`・`secondary`、Claudeは上記の取得元識別子 |
| `window_minutes` | 正の整数または`null`。Codexの`windowDurationMins`。Claudeは識別子の意味に従い5時間枠が300、週間枠が10080 |
| `used_percent` | 非負の有限数または`null`。Codexの`usedPercent`、Claudeの比率`utilization`を100倍した百分率。100超も保持 |
| `remaining_percent` | 非負の有限数または`null`。`max(0, 100 - used_percent)`。使用率不明なら推定せず`null` |
| `resets_at` | 正の有限数または`null`。取得したリセット予定のUnix秒。過去時刻も保持し、枠の回復は推定しない |
| `observed_at` | 正の有限数または`null`。その通知を受信したOS時刻のUnix秒。同じ通知の各枠では同じ値 |
| `source` | Codexは`account/rateLimits/updated`、Claudeは`rate_limit_event` |

欠落・不正型・非有限数・表現不能な日時は`null`とします。記録可能な枠を取得できなかった実行は`rate_limits`全体を省略します。枠の識別子は既存の公開可能メタデータ検査を通し、メールアドレスを含む識別子も記録しません。CLIイベント原文、アカウントID、認証情報、決済情報などを転載しません。保持は実行中のメモリ内だけで、内部イベントの既存容量制限を超える場合は利用枠情報を先に省略して`usage`を優先します。

以下は構造説明用の例です。STATEは識別子・半角スペース・改行なしJSONの1行で投稿します。Codex・Claudeで同じ`rate_limits`構造を使い、既存の`usage`の内容は変更しません。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","state":"finished","runner_exit":0,"usage":{"cli":"codex","records":[]},"rate_limits":{"cli":"codex","windows":[{"bucket":"codex","window":"primary","window_minutes":300,"used_percent":30,"remaining_percent":70,"resets_at":1797500000,"observed_at":1797490000,"source":"account/rateLimits/updated"},{"bucket":"codex","window":"secondary","window_minutes":10080,"used_percent":50,"remaining_percent":50,"resets_at":1798000000,"observed_at":1797489000,"source":"account/rateLimits/updated"}]}}
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","issue":"owner/repo#124","state":"finished","runner_exit":0,"usage":{"cli":"claude","records":[]},"rate_limits":{"cli":"claude","windows":[{"bucket":"claude","window":"five_hour","window_minutes":300,"used_percent":24,"remaining_percent":76,"resets_at":1797500000,"observed_at":1797490000,"source":"rate_limit_event"},{"bucket":"claude","window":"seven_day_opus","window_minutes":10080,"used_percent":60,"remaining_percent":40,"resets_at":1798000000,"observed_at":1797490000,"source":"rate_limit_event"}]}}
```

付加先はstart/resumeによる実行の`state:finished`だけです。prepared・notify・receipt・update・cancel等のSTATE、Agentの最終報告原文、`ISSUE_REPORT`、報告ヘッダには追加しません。利用枠が不正・未取得でも、照合済みの正常な終了情報を破棄せず、作業判定・Runner終了値・投稿可否を変えません。利用枠による後続起動の保留は、`--pause-on-usage-limit`を明示した場合だけ、確認済みの共有枠と終了原因を使います。終了STATEの投稿・全文読戻し・結果不明時の同ID照合は既存経路を使い、数値や観測時刻まで完全一致を要求します。投稿結果不明時は再投稿せず、同一記録を照合します。

`rate_limits`が欠落・未対応・不正でも、照合済みの実行終端を未実行へ戻しません。付加情報を利用できないことと、終了記録自体の未確定は区別します。公開したSTATEを読める実体を使用し、配置はサーバと全子Runnerの終端後に行います。記録の編集・削除・再投稿・再実行で読取条件を変える運用は行いません。

Runnerによる定期的な利用枠取得、`account/rateLimits/read`の追加呼出し、専用CLI起動、追加AI推論、外部API連携、認証情報の直接読取り、常駐監視やローカル永続保存は行いません。確認したい時点の利用枠には標準CLIの対話画面も利用できます。

### 9.6 使用量JSON

Codex・Claude Codeから届いた利用量フィールドを、計算せずに出力します。Runnerはトークン数の合算、親子合算、モデル別集計、resume前後の差分計算、キャッシュ区分の換算、料金計算を行いません。フィールド名・値・欠落・明示的な`null`を、CLIイベントの正規JSONデコード後の状態で保持します。JSONの空白、エスケープ表記、キーの順序を含む通信原文のバイト列を保存する機能ではありません。

終了画面の`Tokens:`は人向けのサマリ、サーバ実行の終了`ISSUE_RUNNER_STATE.usage`はネイティブJSONです。手動実行のコンソールもサマリを使います。表示の整形はGitHubに登録するJSONのフィールド・値を変更しません。報告ヘッダやAgentの`ISSUE_REPORT`へ使用量を追加せず、Agentの最終報告原文・一回投稿・完全読戻しの契約を維持します。利用枠の残量を示す`Usage:`とは別です。

#### コンソールのサマリ

取得した総数・入力・キャッシュ読込／書込・出力・推論トークン数を桁区切りで表示します。総数`total`もCLIが返した場合だけ表示します。Codexはthreadごと、Claude CodeはCLIが返したモデルごとに分け、合計の作成や料金計算は行いません。`cached`・`reasoning`・`thinking`等の内数を他の表示値へ加算しません。例は表示形式を示す合成値です。

```text
🔗 ℹ️ [owner/repo#123] Tokens: Codex / thread cumulative / configured example-model / input 1,234,567 / cached 1,000,000 / output 9,000
🔗 ℹ️ [owner/repo#123] Tokens: Codex / subagent cumulative / requested child-model / input 50,000 / output 1,000
🔗 ℹ️ [owner/repo#123] Tokens: Claude Code / CLI cumulative / example-model / input 1,000 / cache read 2,000,000 / cache write 50,000 / output 20,000
```

Codexの`thread cumulative`・`subagent cumulative`は各threadの累計、通知受付なしの`CLI reported`は標準execの報告値です。`configured`は観測した設定モデル、未取得時の`requested`は要求モデルを示します。Claudeの`CLI cumulative`は子Agentを含むCLI累計で、再開前の利用量を含む場合があります。モデル別情報がなければ、取得した親Agentのturn使用量を`main-agent turn`で表示します。いずれも今回1回だけの費用を表しません。

取得できない数値は`unavailable`、存在しない任意区分は省略します。CLIが明示した0は0として表示します。`last`・`baseline_data`・モデルやeffortの識別情報・追加のネイティブフィールド等は、サーバの終了STATEで確認します。コンソール用に使用量の差分や親子合計を算出せず、JSON全文も表示しません。

#### 両CLI共通の外枠

`usage`の全項目は次の2項目で、どちらも必須です。内側の利用量はCLI固有の形式を保ちます。

| 項目 | JSON型・値 | 意味 |
| --- | --- | --- |
| `cli` | `"codex"`、`"claude"`、または`null` | 取得元。CLI種別自体が不明な場合だけ`null` |
| `records` | 配列 | 当該実行で選択できた最新の利用量レコード。取得できなければ`[]` |

`records`の各要素は以下の形式です。未定義の外枠項目は使用しません。

| 項目 | 必須 | JSON型・意味 |
| --- | --- | --- |
| `event` | 必須 | 文字列。Codexは`thread/tokenUsage/updated`、`turn.completed`、`turn.failed`。Claude Codeは`result` |
| `data` | 必須 | オブジェクト。下表のCLIイベントから利用量に関係するフィールドを複写した値 |
| `model` | 任意・Codexのみ | CLIのthreadメタデータ、取得できなければ協調ツール応答の`model`値。通知された値をそのまま付記。未取得なら項目自体を省略 |
| `parent_thread_id` | 任意・Codexのみ | 文字列のUUID。正規の協調ツール応答で照合した親thread ID。親子関係を確認できた子・孫のレコードにだけ付記 |
| `requested_model` | 任意・両CLI | 要求モデル。親は明示された起動引数、Codexの子は対応する`collabAgentToolCall.model`。親の要求を子へ転記しない |
| `requested_effort` | 任意・両CLI | 要求effort。親は明示された起動引数、Codexの子は対応する`collabAgentToolCall.reasoningEffort` |
| `configured_model` | 任意・両CLI | 観測した初期設定モデル。Codexは照合済み`thread/start`・`thread/resume`応答の`model`、欠落時は応答の`thread.model`または`thread/started`の`thread.model`。子はその子の`thread/started`だけ。Claudeは照合済み`system/init.model` |
| `configured_effort` | 任意・Codexのみ | 観測した初期設定effort。設定モデルと同じ取得元の`reasoningEffort`。Claudeの実効effortは推定しない |
| `baseline_data` | 任意・Codex通知対応のみ | 親thread再開時の復元`thread/tokenUsage/updated.params`全体。採用条件は後述。`data`と同じネイティブ構造を保持 |
| `claude_code_version` | 任意・Claude Codeのみ | 照合済み`system/init.claude_code_version`をそのまま保持。`result`由来ではない |
| `input_format` | 任意・Claude Codeのみ | Runnerが実際に指定した`--input-format`の値。通知対応は`"stream-json"`、通知受付なしは`"text"`。`result`由来ではない |

`requested_model`・`requested_effort`と`configured_model`・`configured_effort`は別の観測で、値は文字列またはCLIが明示した`null`です。明示しなかった要求値、通知されなかった設定値は省略します。子の要求値を設定値に読み替えず、親の設定値も子へ補いません。初期設定値は個々のAPI要求で実際に使われた値を保証しません。Codexはthread応答を設定値の優先元とし、`thread/started`の同じ設定項目は初回観測を保持します。

`model`は設定値・要求値を付記する項目として残します。その使用量が特定の課金モデルだけで発生したことを保証しません。モデル切替時もRunnerが値を推測したり、数値を分配したりしません。Claude Codeのモデル名は`data.modelUsage`のネイティブなキーで確認します。

#### dataへ転記するフィールド

| CLI・経路 | `event` | `data`の内容 |
| --- | --- | --- |
| Codex・通知対応 | `thread/tokenUsage/updated` | 当該通知の`params`全体。`threadId`、`turnId`、`tokenUsage`を含み、追加のネイティブフィールドも保持 |
| Codex・通知受付なし | `turn.completed`または`turn.failed` | 終了イベントに存在する`usage`、`thread_id`、`turn_id`だけ。存在しない項目は作らない |
| Claude Code・両経路 | `result` | 対象実行の結果に存在する`session_id`、`usage`、`modelUsage`、`total_cost_usd`、`subtype`、`duration_ms`、`duration_api_ms`、`num_turns`。報告本文や生ログは含めない |

Claude Codeの`subtype`はネイティブな終了分類、`duration_ms`は実行時間、`duration_api_ms`はAPI処理時間（いずれもミリ秒）、`num_turns`はCLIが返すturn数です。Runnerの終了値や計測時間へ変換せず保持します。`claude_code_version`と`input_format`はレコード直下にあり、`data`内のネイティブresult値とは区別します。

Codexの`tokenUsage`には、CLIが返した`total`、`last`、コンテキスト関連値等をそのまま残します。入力からキャッシュ読取を引かず、推論を出力へ加算せず、作成キャッシュ数の省略もゼロに補いません。同じthreadの複数通知は加算せず、最後に受信した通知へ置き換えます。

当回の親thread・turnに一致する利用量を選択し、再開時に届く以前のturnの再送値を当回応答として採用しません。子・孫は当回の正規`collabAgentToolCall`から親子関係を確認できたthreadだけを選びます。子の利用量がspawn応答より先に届いた場合も、由来の確認後にだけ記録します。親と子が同じモデルでも、異なるthreadのレコードを合算しません。

#### Codex再開時の基準値

`baseline_data`は今回が`thread/resume`であり、復元通知の`threadId`が再開対象と一致し、`turnId`が再開応答の既存turnに一意に対応した場合だけ保持します。再開応答の前後から今回の新規turn確定前までに受信した通知が対象です。複数の既存turnの候補や同じturnの異なる値がある場合は推測せず省略します。新規turnの通知を基準値へ代用せず、遅れて届いた過去turnの通知も基準値へ昇格させません。復元値を確認できなくても正常に実行します。起動順序は変えず、通知待ちや追加RPCは行いません。

`data`は今回のturnで観測した最新値、`baseline_data`は確認できた復元値です。Runnerは引き算しません。子の再開前基準値は推定しません。異なるモデルで過去に発生した使用量を含み得るため、親の累計全体を今回指定したモデルだけに帰属させないでください。

```json
{"cli":"codex","records":[{"event":"thread/tokenUsage/updated","model":"configured-model","requested_model":"requested-model","requested_effort":"high","configured_model":"configured-model","configured_effort":"medium","baseline_data":{"threadId":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","turnId":"previous-turn","tokenUsage":{"total":{"inputTokens":100,"outputTokens":20}}},"data":{"threadId":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","turnId":"current-turn","tokenUsage":{"total":{"inputTokens":160,"outputTokens":30},"last":{"inputTokens":60}}}}]}
```

Claude Codeは対象入力に対応する最新`result`のフィールドをそのまま転記します。`usage`はそのturnの親Agentループだけで、子Agent分を含みません。`modelUsage`と`total_cost_usd`は子Agentを含む呼出しの累計で、`usage`とは集計範囲が異なります。`modelUsage`にCLIが含めた親子合計を再計算せず、子メッセージのusageや複数resultを追加しません。`usage`と`modelUsage`も足し合わせません。CLIが`costUSD`や`total_cost_usd`を返した場合はその値を残しますが、Runnerは金額を計算・補正しません。

Claude Codeの再開後の`total_cost_usd`には、復元されたセッション費用が含まれ得るため、今回だけの費用とは断定できません。CLI版と入力形式も合わせて外部で評価してください。子Agent個体別の費用・モデル・実効effortを取得できる保証はなく、Runnerは追加追跡や履歴解析で補いません。

フィールドの存在と型はCLIの観測値です。`null`、空オブジェクト、追加フィールド、数値型はそのまま残し、未取得値を数値`0`や`null`に補完しません。最終結果がゼロを返した場合も、Runnerが以前の数値に戻す処理はありません。値の妥当性や費用はRunnerから自動認定しません。

#### Codexの例：親子が同じモデルでも別レコード

説明用のID・数値です。親の100と子の50を足した値は作成しません。

```json
{"cli":"codex","records":[{"event":"thread/tokenUsage/updated","model":"example-model","requested_model":"example-model","requested_effort":"high","configured_model":"example-model","configured_effort":"medium","data":{"threadId":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","turnId":"parent-turn","tokenUsage":{"total":{"inputTokens":100,"cachedInputTokens":60,"outputTokens":20,"reasoningOutputTokens":5},"last":{"inputTokens":30}}}},{"event":"thread/tokenUsage/updated","model":"example-model","requested_model":"example-model","requested_effort":"low","configured_model":"example-model","configured_effort":"low","parent_thread_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","data":{"threadId":"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb","turnId":"child-turn","tokenUsage":{"total":{"inputTokens":50,"cachedInputTokens":10,"outputTokens":8},"last":{"inputTokens":50}}}}]}
```

通知受付なしのCodexでは次のようになります。使用量が入力総数なのか当該実行分なのかを独自に変換しません。

```json
{"cli":"codex","records":[{"event":"turn.completed","data":{"usage":{"input_tokens":100,"cached_input_tokens":60,"output_tokens":20}}}]}
```

#### Claude Codeの例：ネイティブのモデル別情報を保持

`modelUsage`と`usage`は別の観測フィールドで、重複し得ます。下記から新しい合計は算出しません。

```json
{"cli":"claude","records":[{"event":"result","requested_model":"example-model","requested_effort":"high","configured_model":"example-model","claude_code_version":"2.1.346","input_format":"stream-json","data":{"session_id":"cccccccc-cccc-4ccc-8ccc-cccccccccccc","subtype":"success","duration_ms":3000,"duration_api_ms":2500,"num_turns":2,"usage":{"input_tokens":30,"output_tokens":10},"modelUsage":{"example-model":{"inputTokens":100,"cacheReadInputTokens":60,"cacheCreationInputTokens":10,"outputTokens":20,"costUSD":0.0123}},"total_cost_usd":0.0123}}]}
```

#### サーバの終了STATE

`ISSUE_RUNNER_STATE:`・半角スペース・改行なしJSONという形式で記録します。`schema_version`は整数`1`、`request_id`は実行要求UUID、`issue`は対象Issue、`runner_exit`はRunnerの終了値です。Agentの作業判定と利用量の有無は別です。

```text
ISSUE_RUNNER_STATE: {"schema_version":1,"request_id":"aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa","issue":"owner/repo#123","state":"finished","runner_exit":0,"usage":{"cli":"codex","records":[{"event":"turn.completed","data":{"usage":{"input_tokens":100,"cached_input_tokens":60,"output_tokens":20}}}]}}
```

取得できなかった場合は、次のように空配列で表します。使用量ゼロ・子Agent不在・全利用量取得済みを意味しません。

```json
{"cli":"codex","records":[]}
```

#### 保証範囲

累積値には以前の実行分が含まれる場合があります。`total`と`last`、同じthreadの複数回の値、Claudeの`usage`と`modelUsage`を独立した使用量として重ねて加算しないでください。取得できなかった子threadや、CLIが返さないモデル別・課金区分別の情報をRunnerは推測しません。通知受付なしのCodexでは、標準exec出力から子threadの利用量を取得できない場合があります。

使用量のための追加推論、履歴ファイル解析、子Agentの再開、料金表、定期取得、独自の保存ファイル・DBは不要です。親子関係と最新観測は当回のメモリだけで保持します。使用量の公開前には既存の秘密・制御文字検査とJSON表現可能性の検査を行います。安全に出せないメタデータは本文を引用せず非表示にし、数値を削除・補正して通過させません。使用量だけの不成立を理由にAgent作業や報告投稿を失敗へ変えません。

正規CLIの最終応答の選択、Agent報告原文、一回投稿、全文読戻し、結果不明時の再送禁止は維持します。終了使用量は既存の匿名パイプで管理中の子・要求・CLIへ対応付け、同じ終了STATEに記録します。通常ログの文字列解析は使いません。使用量の形式が解釈できなくても、確認済み終端を未実行へ戻しません。

メタデータの親子関係・観測threadはそれぞれ最大256件、内部終了イベントは最大64KiBです。超過時は数値を切り詰めず、記録可能な範囲または`records:[]`とします。Agentの報告原文の容量制約ではありません。

### 9.7 CLIイベント・最終応答照合

反復は標準CLIとHooksが制御し、Runnerは当回の入力・受領・最終応答・実終端を照合します。CLIの終端、Agent報告、作業結果、Hook適用は別判定です。

```mermaid
flowchart LR
    R["一つのRunner要求"] --> C["標準CLIの実行"]
    C --> H{"CLIのStop Hook判定"}
    H -->|継続| C
    H -->|正常終端| F["確定最終応答の照合"]
    F --> P["既存の検査・一回投稿・完全読戻し"]
```

#### 通知対応経路の終端照合

CodexはApp Server stdio、Claudeはstream-json入力で追加指示を受け取ります。Codexは当回turnのitem/completedとturn/completedの項目をID・本文・phase・deliveryで照合します。deliveryがasyncの通知は最終報告から除外し、通常配送の一意のfinal_answerを採用します。phaseがない場合は通常配送の候補が一つのときだけ扱い、既知のcommentaryやpartial_answerは最終報告にしません。同じIDの一致する記録は一項目として扱い、同じIDの不一致や異なる通常最終項目は拒否します。完了イベント後に届いた候補もEOF時に再照合し、矛盾があれば投稿しません。本文の類似性や長さ・出現順では選びません。Claudeはメッセージごとのinit再通知を同じセッションIDと照合して継続し、異なるIDは拒否します。replay UUIDとresultの入力UUID対応を要求します。初回だけで追加がない場合は一意の初回入力とresultを照合します。全受理入力の完了を確定し、入力EOF・子終了を回収してから最終原文を検査・一回投稿・完全読戻しへ渡します。

通知受付なしのCodex execは標準CLIの最終メッセージファイルを正本にします。agent_messageが最終応答と確認できない途中イベントである場合、その本文との不一致だけでは有効な最終ファイルを拒否しません。Hooks未指定時も同じです。当回session・正常終端・ファイル実体と公開検査は維持し、App Server経路の継続境界・最終応答の矛盾照合とは区別します。Claudeのtext入力は同じsessionの当回resultを使い、Hook判定を観測した場合は対応する正規の助手本文との一致も確認します。Hook診断・子Agent本文から最終報告を補いません。

#### CodexのStop継続

Codexの同一turn内で、当回thread／turnに一致する同期Stop Hookの開始・完了、各Stop判定のblocked記録とhookPromptを照合した場合だけ、継続前の応答を最終候補から除きます。同じHookのrun IDは再利用されるため、各判定と固有のhookPrompt項目IDを対応付けます。開始・完了の欠落、hookPromptの先行、未解決のblocked、継続後応答の欠落、矛盾する順序は拒否します。同じ判定の全開始・完了を確認でき、その中にstoppedがある場合は、CLIの停止優先に従って継続を要求しません。異なる判定のstoppedで別のblockedを解除せず、正常なcompleted／failedだけから継続を作りません。証拠のない複数候補は拒否します。

live streamとcompletion summaryは項目IDを共有する一つの前後関係として照合します。両列の順序と確認済みStop境界を統合し、矛盾・循環を拒否します。順序を確定できる片側省略のhookPromptも照合して継続前の応答を候補から除外し、すべての継続より後と確認できる新しい最終応答を必要とします。summaryに古いPASSを再掲しても採用しません。同一項目の同一内容の重複は新しい応答として数えません。後続の通常応答でphaseが欠落・partial_answerであっても、古いfinal_answerより後にある未確定応答を無視して古いPASSを採用しません。

Stop判定の専用UUIDは公開イベントにないため、開始が逐次か並列かだけで判定を分割しません。同期Hookの開始→完了と、hookPrompt／Agent応答の項目境界を照合します。continue:falseのstoppedはCLIの停止制御であって、PARTIAL等の生成、報告の完全性や作業成功の証拠ではありません。Hook理由をAgent本文に採用せず、明示的な最終応答がなければ未投稿です。原文を回収できてもISSUE_REPORT欠落・不正なら作業判定は不正／判定不能で、PASSを補いません。

#### Claude Codeの入力・内部結果

Claudeの追加通知対応経路では、`isReplay` だけをRunner入力の受領証拠とは扱いません。同じセッション・親ツールなし・userメッセージの形式が成立し、CLIが `isSynthetic: true` と明示した合成replay、またはoriginのkindがtask-notification・peer・channel・coordinator・auto-continuation・unclassifiedの内部通知は、入力の受領として数えず処理を続けます。originで内部通知と確認できればisSyntheticの欠落やfalseは拒否理由にしませんが、明示された値の型が不正なら拒否します。内部由来の通知はUUIDがRunner入力と一致しても受領証拠にせず、受領・完了状態を変更せず、本文も表示・報告に採用しません。それ以外はRunnerが送った入力UUIDと一致する場合だけ受領を更新します。未知の通常replay・不正形式・セッション不一致は未投稿で停止します。

内部通知を受けても未確認入力を受領済みにはせず、最終resultに未知の入力UUIDが含まれた場合も拒否します。初回応答で参照項目自体がなく、originが未指定またはhumanの場合だけ、一意な受領済み初回入力との対応を使います。参照項目が明示されている場合は、その参照を初回入力へ置き換えません。複数入力の `user_message_uuids` と単一入力の `user_message_uuid` が両方ある場合は、単一参照が一覧に含まれることも確認します。

Claudeのresultは、task-notification・peer・channel・coordinator・unclassified等の内部結果を、入力UUIDが付いていても当回の最終報告に採用しません。auto-continuationは由来だけでは拒否せず、同じsession、正規assistant／resultの一致する入力UUID群、同一の単一text本文、正のnum_turns、terminal_reasonがcompleted／hook_stopped／stop_hook_preventedであることを揃えて照合します。通知対応経路では既存の当回入力と受領ACKも必要です。text入力経路では、継続前の通常助手応答で確認した当回入力UUID群との一致も必要です。auto-continuationの助手応答とresultだけから入力の由来を補いません。

対応するStopのhook_responseでblockを確認すると、継続前の助手本文を最終候補から外します。未解決のblockが残る間は、origin未指定・human・auto-continuationのいずれの最終resultも採用せず、未投稿で停止します。当回sessionに属する新しい正規の助手応答を確認してから、その本文と一致するresultを照合します。古い応答の重複、内部由来の助手通知、ツール呼出し、エラーだけではblockを解除しません。内部のtask-notification等は最終resultに読み替えず、利用枠等の正規の失敗診断も維持します。同じStop判定でcontinue:falseがあれば停止優先を維持します。正常なHook停止でも、当回Agent応答の証拠が揃えばその原文を扱い、Hook診断から新しいPARTIALを生成しません。この候補管理をpolicy実適用・作業成功の証明には使いません。証拠が欠ければ推測で採用せず、CLI終端まで確定結果がなければ未投稿になります。未知・不正型のoriginは照合不能として拒否します。通常の人間入力に対する既存の初回照合は維持します。

Hookが入力を拒否・停止したnum_turns:0のresultは、successや有効なISSUE_REPORTを含んでもAgentの最終報告として採用しません。通常の最終resultと、CLI・Hookによる制御応答を区別します。

#### 親子実行の分離

Codexの通知対応経路では、親IDを起動・再開のRPC応答で確定し、RPCの応答は要求IDで照合します。`turn/started`・`turn/completed`・`item/started`・`item/completed`・`error`は、必須のthreadIdが当回の親IDと一致する場合だけ処理し、親の当回turnとの一致も確認します。別threadの通知は、子・孫の開始情報や親子情報が届く順序によらず、親の受領・完了・最終応答に使わず読み飛ばします。親子threadの対応は使用量の観測に必要な範囲だけメモリに保持し、子の起動・停止・作業進行は管理しません。`thread/started`、MCP・設定・アカウント・状態・進捗などの通知は、親ID確定の前後やRPC待ち件数にかかわらず補助情報として分離します。補助情報から親IDを推測することもありません。threadId欠落・不正形式、親のturn不一致、不正なRPC応答IDは拒否し、親の正常完了や最終応答を確認できない場合も未投稿で停止します。

Claudeでは、`parent_tool_use_id`が付いたassistant・userメッセージとtool_progressを子の途中経過として扱います。子の入力・replay・回答・進捗通知は親の受領や完了には使いません。子のツール要求・結果・エラーは共通の安全検査を通して表示します。子の本文を転送する設定はRunnerから追加せず、届いた子の通常テキストは報告候補や進捗本文に採用しません。親のセッション・resultの入力参照は別に照合します。子の回答しか得られなかった場合も、親の報告を推測で補いません。

notifyの受領と指示版、停止、利用枠到達、異常終了、UNKNOWN、一回投稿と完全読戻しの契約は維持します。実CLIで確認する範囲は[実機受入](#101-試験と実機受入)、更新・切戻しは[更新手順](#33-更新切戻し)を参照してください。

### 9.8 実行経路と公開検査の契約

```mermaid
flowchart LR
    U[利用者] <-->|仕様・評価| A[ChatGPT等のGitHub連携AI]
    A <-->|本文の登録・報告確認| I[GitHub Issue]
    U -->|対象ディレクトリで起動| R[Issue Runner]
    R <-->|本文取得・投稿・読戻し| G[GitHub CLI]
    G <--> I
    R <-->|選択時| C[Codex CLI]
    R <-->|選択時| H[Claude Code CLI]
    C <--> W[対象ローカル作業環境]
    H <--> W
    R -->|進捗と終了表示| U
```


ルート直下の [issue](issue) が実行・配布の正本、このREADMEが唯一の説明文書、[test_issue.py](test_issue.py) が合成回帰試験です。公開helpは実行ファイルが生成します。サーバは同じ配布物を子として起動します。独自の永続管理ファイルは作成しません。

- 入力は対象を照合済みのOPEN Issue本文（空白だけは不可、UTF-8）です。両CLIとも、標準入力は本文の元のバイト列と共通の報告生成契約です。手動実行では追加コメントを取得しません。サーバは構造化コメントの許可済み引数だけを解析し、指示本文は同じ取得経路を使います。GitHubとの通信はgh、AIとの通信は選択した標準CLIが行います。
- 端末表示の識別・罫線・固定行・フォールバックは[コンソールイベント](#94-コンソールイベント状態分類)へ集約します。表示だけからCLI受領・作業成功・投稿成功を判定しません。
- 端末制御はServerConsoleへ集約します。子の匿名イベントパイプは固定の識別情報・終端・受領・報告照合・指示版・usage・rate_limits・要求Hooks設定を運び、CLIへ継承しません。表示失敗と実行判定を分離します。
- 途中経過は秘密署名・制御文字に配慮して中継します。開始セッションと一意な終端から応答の所属を確認し、通知受付を使わないCodex exec経路は新規・resumeとも標準のoutput-last-messageファイルを使い、通知対応経路はApp Serverの当回turn完了項目と通知を照合します。Claudeは同じセッションの終端応答を使います。Runnerは子を待機し、処理可能な中断では自身の子と一時物を片付けます。強制終了やOS停止後の回収は保証されません。
- 作業結果を返すには、コードブロック外の最終行に `ISSUE_REPORT: {"schema_version":1,"result":"PASS"}` を一度置きます。結果はPASS、FAIL、PARTIAL、UNKNOWN、未受入。追加項目は任意です。retryableは任意のJSON Booleanで、補修継続の条件は[report-repair](#report-repair)に従います。省略・falseは補修継続を要求せず、Hooks未指定時もRunnerが再実行することはありません。形式不正や欠落は判定不能となり、送信条件を満たした原文はそのまま投稿されます。
- 報告にはUTF-8で送信可能な日本語・Markdownを使います。不可視文字や制御文字は警告対象で、本文の送信拒否条件にはしません。端末表示・引数・識別情報の文字検査は別に維持します。不要な不可視文字やANSIエスケープを挿入せず、説明には `U+200C` などの表記を使います。秘密値を引用せず、提出前に本文と作業判定を確認します。CLIイベントの正規のJSONデコードで取得した原文を、削除・置換・正規化・改行変換・再生成せず投稿します。
- 送信前に原文とJSON文字列の復号表現を検査します。制御文字を除いた検査用表現も既存の秘密検査へ渡し、既知の資格情報が不可視文字で分断された場合も検査します。検査用JSON文字列は再エスケープして文脈を保ち、投稿原文とは分離します。秘密署名の全文検査と資格情報の代入検査を共通経路で行い、[権限状態の文字列](#81-異常時の診断と報告本文)は項目名・完全な値・文脈で区別します。既知の資格情報署名、秘密鍵、パスワード付きURL、資格情報の実値代入などが対象です。妥当なJSONでは未設定の値 `null` と文字列の値を区別します。資格情報欄の空でない文字列は、文字列の `"null"` やシェル変数参照に似た表記も実値として検査します。シェル代入の変数参照はその文脈で扱います。長いファイル名やハッシュだけでは拒否しません。同一イベントの表示断片はまとめて検査します。署名のない未知の秘密や、独立したイベント間に分かれた断片には検出の保証がありません。公開してよい内容だけを報告してください。
- JSONの開始候補は本文中の引用符の位置にかかわらず探し、標準デコーダで一つの値を読みます。成功した範囲内の入れ子や文字列を別の候補として再走査しません。曖昧な長い候補の再試行が検査予算を超えた場合やデコーダの深さ制限に達した場合は、保守的に非表示・未送信とします。Codex・Claudeの単一表示、複数断片、診断、モデル等の表示値、最終送信は同じ秘密判定を通ります。
- ヘッダと原文を連結し、所属・対象・秘密の検査を経て、OPEN状態を再確認します。同じIssueに一度送信して受領コメントのID・URL・本文を読み戻します。容量は標準CLI・OS・GitHub・ghの制約に従います。投稿が拒否された場合は投稿状態と表示可能な理由を示し、本文が端末表示にも安全な場合だけ全文を表示します。
- 認証、権限、課金、設定、セッション、履歴、ログは標準CLI・OS・利用者に委ねます。Runnerは独自の永続管理ファイルを持ちません。サーバの要求・最小状態はGitHub、当回の受付・排他・実行枠はメモリと抽象ソケットで扱います。サーバの受付・待機列・並列枠・明示された依存条件とIssue間排他・個別停止・利用枠保留は機械的な管理だけを行い、作業内容や成果を判断しません。

### 9.9 Hooks設定・プロファイル検証

初回の操作順は[Hooks初期設定](#63-hooks初期設定)、要求ごとの切替は[要求別Hooks](#64-要求別hooks操作)、JSON定義は[Hooks要求](#922-hooks要求)を使います。この節は、固定profileの準備、生成物の検査、非課金の隔離試験、CLI別の信頼確認をまとめた詳細です。配布するHook本体はissueに内包し、ここへ重複転載しません。

#### Hooks本体の更新・切戻し

Runnerの更新だけで既存Hookを置換しません。プレビューは配布本体のcontroller版・SHAと配置済みSHAを照合します。制御本体の互換性を確認できない場合は拒否し、元ファイルと利用者の変更を保持します。同じv0.2.22でもSHAが異なり得るため、版だけで一致と扱いません。更新は全実行終端後、設定・スクリプトの原本とSHAを利用者管理の安全な場所へ退避し、候補内容をレビューして行います。

```sh
HOOK_BACKUP="$(mktemp -d "${TMPDIR:-/tmp}/issue-hook-originals.XXXXXX")"
cd /ABS/PROJECT
for file in .codex/hooks/stop_once.py .codex/hooks.json .claude/hooks/stop_once.py .claude/settings.json; do
  if test -f "$file" && test ! -L "$file"; then
    mkdir -p -- "$HOOK_BACKUP/$(dirname "$file")"
    cp -p -- "$file" "$HOOK_BACKUP/$file"
    sha256sum -- "$file"
  fi
done
printf '%s\n' "$HOOK_BACKUP"
```

制御本体が衝突した場合は、控えを確認して配置済みの該当CLIのhooks/stop_once.pyを退避したうえで、上の初期化を再プレビュー・明示適用すると配布本体から再生成できます。必要なPROFILES／TRUSTED_TESTS／checkの変更は控えからレビューして移し、他の変更を機械的に復元しません。初期化は独自バックアップ台帳を作らないため、原本控えは利用者が管理します。

完全切戻しは全実行終端後、控えのSHAと対象を照合してから元の各ファイル・権限を復元します。新規作成されたファイルを消す場合は、未変更で他の参照がないことを確認します。控えがなければ、標準/hooksでこのStopだけを止め、追加した定義だけを確認して除去し、他の設定を消しません。必要な安全Hookをまとめて無効化する方法や、GitHub履歴の編集は使いません。

#### 可搬コマンドと移行

初期設定は両CLIとも`python3 -I -B -c`による固定launcherをcommandへ登録します。呼出先のrootは、Runnerが当回に確定した`ISSUE_RUNNER_HOOK_CONTEXT.workspace_root`だけを基準にし、カレントディレクトリから親の設定や別のrootを探索しません。末尾のCLI識別子と正規の実行情報で次を照合します。launcherと生成・統合・検査処理はissue単体に内包します。設定へプロジェクトの絶対パス、HOME、Python実体の場所を埋め込みません。実行時のPATHで信頼済みPython 3.11以上を利用できることが前提です。初期設定時にもその実体と版を確認します。

| CLI | 呼出先 | CLI固有の照合 |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/hooks#config-shape) | 要求コンテキストのroot配下の.codex/hooks/stop_once.py | CLI識別子codex、Hookコマンドの実行cwdと正規入力のcwd、rootの.codex/hooks.jsonにある一意なlauncher参照 |
| [Claude Code](https://code.claude.com/docs/en/hooks#reference-scripts-by-path) | 要求コンテキストのroot配下の.claude/hooks/stop_once.py | CLI識別子claude、実行cwdと正規入力のcwd、rootの.claude/settings.jsonにある一意なlauncher参照。CLAUDE_PROJECT_DIRが提供される場合もroot配下と照合し、Gitルートとは決めつけない |

初期設定したproject rootを作業ルートとしてRunnerを起動します。両CLIとも、コマンド実行cwd・正規Hook入力のcwdが当回の確定root配下にあることを照合し、通常のサブディレクトリは許可します。別checkout・worktree・入れ子のGit境界へ移動していれば呼出先を切り替えません。CLIと正規化済みworkspace_root、当該rootの設定出所を、スクリプトの実行前に確認します。Git管理下かどうかをrootの代用にしないため、Git管理外も同じ契約です。自動で別プロジェクトの設定を信頼したり、要求元rootを変更したりしません。

設定・各CLIのhooksディレクトリ・Hook本体は、実ディレクトリ、通常ファイル、所有者、書込権限、symlink、重複参照を検査します。読み取ったHook本体のバイト列を実行し、検査後にパスから開き直しません。Pythonのisolated modeは起動時のカレントディレクトリやPYTHONPATHからのモジュール誤読込を防ぎます。検査後は承認済みHookと同じCLIのhooksディレクトリをモジュール探索先に加えるため、利用側は呼出先・依存コードもレビューします。これらの検査は標準CLIの信頼付与や管理者ポリシーを代替しません。

要求コンテキストがあるのにroot・設定出所・本体の安全性を確認できない場合は、スクリプトを実行せず固定の診断で継続を停止します。コンテキストのない通常実行は{}で終了し、project探索・スクリプト実行・補修継続を行いません。Hooks定義の有効化だけでprofileを推測することはありません。有限継続、要求UUID、状態スロット、原文報告、適用未確認のnullは既存の契約に従います。

| 現在の設定 | 初期設定の処理 |
| --- | --- |
| 未作成 | 選択したCLIの可搬commandを生成する |
| 当該CLIの可搬commandと一致 | 内容・属性を検査し、重複追加せず既存バイト列を保持する |
| 現在のproject rootのscripts/stop_once.pyを指す正規の`Python -B 絶対パス`形式 | 移行元の保持・SHAと`migrate`の変更候補を表示し、--applyで可搬commandとCLI別の本体へ移行する。共通配置の原本は変更・削除せず、timeout等の有効な属性・他の設定も保持する |
| 別rootへの絶対参照、独自wrapper・追加引数・由来不明・重複・不正属性 | 無断修正せず拒否する。別プロジェクトを読み込んで移行元を推定しない |

移行は全Runner・標準CLIを終端してから、`issue --init-hooks`の対象・before／after SHA・migrate表示を確認し、`issue --init-hooks --apply`で行います。--setup-cliによる片方だけの移行も可能です。--setup-planは任意で、指定の有無にかかわらず基点・排他・権限・読戻しを検査します。command変更後は標準CLIで定義と信頼を再確認します。

可搬化後はプロジェクト一式を移設しても、これら二つの共有設定のcommand書換えは不要です。移設先のPython・CLI・プロジェクト信頼は確認してください。移設前に可搬化する方法を推奨します。既に移設済みで絶対参照が異なるrootを指す場合は、正規生成か他プロジェクト参照かを独立して判別できないため拒否します。利用者が原本・参照先を確認して当該定義だけを整合させ、再プレビューします。未知の設定を自動削除しません。

初期設定に使うRunnerは、この可搬command形式の識別に対応していることを確認します。形式を識別できない初期化処理で定義を追加しません。切戻しは全実行終端後、[更新・切戻し](#33-更新切戻し)に従って退避原本の設定・本体・SHAを照合し、対応する組合せへ戻します。

初期化の互換性検査を通過した既存本体から、カスタムprofile・承認SHA・検査関数を保持して各CLIの配置先へ引き継ぎます。生成元の原本は残し、新しい配置先に既存の異なる本体があれば無断で置換せず拒否します。生成済みのroot解決とcontroller識別子だけは現行の既知形式へ整え、有限継続の契約は変更しません。移行先で同じ検査を行えるよう、独自checkが__file__や共通配置内のローカルモジュールへ依存する場合は自動移行を拒否します。その他の依存・相対パスも利用側でレビューし、初期化が任意の補助ファイルを移動することはありません。互換性を確認できない本体差異は[更新・切戻し](#33-更新切戻し)でレビューします。

#### プロファイルの準備

汎用のreport-repairは、Agentの構造化終了報告だけを非AIで解析するため、Issueごとの検査スクリプトは不要です。機械検査を使う場合だけ、所有者がPROFILESの固定入力、TRUSTED_TESTSの承認済み試験SHA-256、check関数を確認します。GitHub要求はprofile識別子と上限だけを選び、任意のパス・コマンドを渡せません。有限制御本体を変更せず、この三箇所の利用者変更は再初期化でも保持します。

| profile | 入力・役割 | 準備 |
| --- | --- | --- |
| report-repair | Stop入力のlast_assistant_messageにあるPARTIAL／retryable:trueを条件に最大1回継続 | 共通Hookだけ。専用試験ファイル不要 |
| syntax-check | candidate.pyの構文検査 | 固定入力を確認。コードは実行しない |
| focused-tests | candidate.pyのスナップショットとtest_candidate.pyの単一試験 | 試験内容をレビューし、TRUSTED_TESTSへ完全SHA-256を登録 |
| documentation-check | README.mdの固定見出し検査 | 対象・進展指標をレビュー |

三つの機械検査は小さな例です。実プロジェクトでは受入条件に対応する固定検査へ変更し、隔離試験を行います。検査関数は非負整数の失敗数を返し、AI・別CLI・子Agent・有料APIを呼びません。追加profileは検査結果をキャッシュしません。構文・文書検査を変更する場合は、列挙した入力だけで結果が決まる純粋性を維持します。

ポリシーなしの通常実行では、この共通Hookは{}を返すだけで、検査・状態作成・継続・停止を追加しません。ポリシーを渡した場合は下の有限制御を使います。正常・失敗・無進展・上限等の検証方法は[生成Hookの隔離確認](#生成hookの隔離確認)、操作は[要求別Hooks](#64-要求別hooks操作)、JSONは[Hooks要求](#922-hooks要求)へ集約します。

#### 生成Hookの隔離確認

共通Hookの全文はissue本体だけで管理します。生成したファイルを読み、以下の入力例と隔離試験で確認します。プログラムや設定JSONの手作成は不要です。**掲載例は既存実環境への適用・信頼付与の承認ではありません。** 初めに隔離rootを作り、既存プロジェクトや利用者の設定へ書き込みません。

```sh
ISSUE_RUNNER_BIN="$(command -v issue)"
ISSUE_HOOK_ROOT="$(mktemp -d "${TMPDIR:-/tmp}/issue-hooks-check.XXXXXX")"
(
  cd "$ISSUE_HOOK_ROOT" &&
  "$ISSUE_RUNNER_BIN" --init-hooks &&
  "$ISSUE_RUNNER_BIN" --init-hooks --apply
)
printf '%s\n' "$ISSUE_HOOK_ROOT"
```

初期設定の対応下限はCodex CLI 0.178.0、Claude Code 2.1.346です。利用する実体の版・機能を次のhelp・機能表示と各[公式Hooks仕様](https://learn.chatgpt.com/docs/hooks)／[Claude仕様](https://code.claude.com/docs/en/hooks)を照合します。これらはHook発火やモデル利用資格の証明ではありません。

```sh
codex --version
codex features list
codex --help
claude --version
claude --help
```

#### 要求専用の有限継続を試す非AI Hook

共通Pythonのprofile・固定入力は上の表に従います。実プロジェクトへ機械検査を登録する場合は、対象・依存・進展指標・試験コードの副作用をレビューし、要求値からパスやコマンドを作らない検査にします。未確認のコードや、AI・別CLI・子Agent・有料APIを呼ぶ検査は登録しません。

要求全体の継続上限を適用するには、継続を要求するStop判定をこの共通Hookへ集約します。既存・managedの別Hookが独立して継続を要求する構成では、この例だけで全体の上限を保証できません。初期設定時に確認し、統合できない場合はポリシーの実適用を未受入として扱い、管理者設定を迂回しません。

この共通Hookはhook_policyを指定したRunner要求用です。policy省略時にRunnerは追加環境を渡さず、既存のCLI設定・Hook動作を変更しません。コンテキストのない通常実行は入力を捨てて{}を返すだけです。不正なコンテキストが明示された場合は継続を拒否します。

Runnerが当回だけ渡すコンテキストと私有一時ファイルを使い、通知やstop_hook_activeの変化で回数をリセットしません。機械検査型では前回の失敗数より減った場合だけ改善とし、構文・文書の純粋な検査は同じ入力の結果を再利用します。focused-testsの外部依存の不変性は証明できないため結果をキャッシュしません。権限・承認・外部条件待ち・UNKNOWNを継続可とする検査は登録せず、区別できない検査を機械検査型profileに使用しません。report-repairは検査点数による成果評価ではなく、[構造化報告の申告条件](#report-repair)に従います。

生成した制御本体とprofileを確認します。利用者が変更する場所はPROFILES・TRUSTED_TESTS・checkだけです。両CLIで同じprofileを使う場合は、両方の本体へ同じ変更を反映して検証します。

```sh
cat "$ISSUE_HOOK_ROOT/.codex/hooks/stop_once.py"
cmp -- "$ISSUE_HOOK_ROOT/.codex/hooks/stop_once.py" "$ISSUE_HOOK_ROOT/.claude/hooks/stop_once.py"
```

以下はRunnerもCLIも起動しない隔離試験です。環境は試験用に生成するだけで、実行資格や作業完了の証明にはなりません。本番ではRunnerが起動時に要求へ拘束した初回objectを一度だけ作成します。以下はその状態を隔離先で明示的に模擬します。初期化後のnull・欠落・破損を再初期化として扱いません。

```sh
cat > "$ISSUE_HOOK_ROOT/check_hook.py" <<'PY'
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid

root = Path(__file__).resolve().parent
policy = dict(profile="report-repair", max_continuations=1, max_elapsed_seconds=1800, max_no_progress=1)
case = os.environ.get("HOOK_CASE", "limit")
cli = os.environ.get("HOOK_CLI", "codex")
retry = 'ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL","retryable":true}'
messages = {"limit": [retry, retry], "repair": [retry, 'ISSUE_REPORT: {"schema_version":1,"result":"PASS"}'],
            "not-retryable": ['ISSUE_REPORT: {"schema_version":1,"result":"PARTIAL"}']}[case]
with tempfile.TemporaryDirectory(prefix="hook-example-") as directory:
    slot = Path(directory) / "state.json"
    context = dict(schema_version=1, issue="owner/repo#123", request_id=str(uuid.uuid4()),
                   body_sha256="a" * 64, cli=cli, mode="implement", workspace_root=str(root), hook_policy=policy,
                   state_path=str(slot), started_at=time.time(), started_monotonic_ns=time.monotonic_ns())
    fingerprint = hashlib.sha256(json.dumps(context, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    slot.write_text(json.dumps(dict(context=fingerprint, continuations=0, no_progress=0,
                                   score=None, digest=None, outcome="initial")))
    slot.chmod(0o600)
    env = dict(os.environ, ISSUE_RUNNER_HOOK_CONTEXT=json.dumps(context))
    for message in messages:
        event = dict(hook_event_name="Stop", stop_hook_active=False, cwd=str(root), last_assistant_message=message)
        result = subprocess.run([sys.executable, "-B", str(root / (".codex/hooks/stop_once.py" if cli == "codex" else ".claude/hooks/stop_once.py"))], input=json.dumps(event).encode(),
                                env=env, capture_output=True, check=True, timeout=5)
        print(result.stdout.decode().strip())
    print("Temporary Hook outcome:", json.loads(slot.read_text())["outcome"])
PY
python3 -B "$ISSUE_HOOK_ROOT/check_hook.py"
```

既定はdecision:block → continue:false、最後にcontinuation_limitです。HOOK_CASE=repairで実行するとblock → {}でreport_final、HOOK_CASE=not-retryableでは{}で追加推論を求めません。HOOK_CLI=claudeで同じdriverを実行するとClaude側の本体を検査します。回数0なら継続せず、報告不正・未知profile・状態喪失・破損・検査不能でも継続しません。停止済みの要求は入力やnotifyで解除せず、新UUIDのstart／resumeでのみ初回状態を作ります。一時outcomeは隔離試験用で、恒久監査やGitHubの受入証拠ではありません。

focused-tests用の下記全文を`$ISSUE_HOOK_ROOT/test_candidate.py`へ保存します。正常時のcandidate.pyをvalue = 1、失敗時をvalue = 2としてpolicyのprofileを変更します。documentation-checkではREADME.mdへ# Candidate、## Usage、## Checksを各行に置くと成立し、欠落数の減少だけを改善とみなします。

```python
import unittest


class CandidateTests(unittest.TestCase):
    def test_focused(self):
        namespace = {}
        exec(compile(CANDIDATE_SOURCE, "candidate.py", "exec"), namespace)
        self.assertEqual(namespace["value"], 1)
```

試験ファイルの内容と副作用をレビューし、次で完全SHA-256を確認して、生成HookのTRUSTED_TESTSへtest_candidate.pyの固定値として登録します。これは利用側が承認した試験コードだけを実行するための指定で、要求からhashや実行コードを渡す機能ではありません。

```sh
sha256sum "$ISSUE_HOOK_ROOT/test_candidate.py"
```

focused-testsは承認hashと一致する読取り済み試験バイト列を実行し、CANDIDATE_SOURCEへ同時に取得したcandidate.pyのバイト列を渡します。試験は対象をパスから開き直さず、このスナップショットを使います。検査の前後で固定入力の実体・内容を再照合し、差替え・symlink・承認hash不一致は継続拒否とします。試験のimport先や依存関係も利用側で確認し、未確認コードを取り込む試験を登録しません。通常のreport-repairには、この試験準備は不要です。

成功は検査対象の成立だけです。stopReasonはHook診断であり、continue:false後にAgentがPARTIAL等を生成する保証はありません。stdin／stdout／exit値は[CLIイベント仕様](#97-cliイベント最終応答照合)、要求別コンテキストは[Hooks要求](#922-hooks要求)を参照します。

実行対象は両CLIが正規入力で渡すcwdを実パスへ解決して確認します。要求コンテキストのworkspace_rootとスクリプトのROOTの一致を必要とし、その配下の通常サブディレクトリだけを許可します。別プロジェクトのHookとcwdが一致していても、要求元rootが違えば拒否します。profile入力も正規化後に対象root内の通常ファイルだけを読み、root内外を問わずsymlinkと特殊ファイルを拒否します。欠落・相対パス・対象外・root外へのsymlink・配下の別Git checkout／worktreeは拒否します。別worktreeを使う場合は、その信頼済みrootに設定候補を用意して別途確認し、元rootの検査結果を流用しません。[Codex共通入力](https://learn.chatgpt.com/docs/hooks#common-input-fields)・[Claude共通入力](https://code.claude.com/docs/en/hooks#common-input-fields)に従い、イベントのcwdを任意コマンドや検査対象のパスとして実行しません。このWorkspace照合は同梱共通Hookの仕様です。既存独自Hookはその実装に従い、Runnerが通常起動時に設定を再生成したり、独自Hookの検査結果を保証したりしません。

| 一時状態のoutcome | 次のStop・notifyでの扱い |
| --- | --- |
| report_final／not_retryable／read_only | この要求では補修継続を終了。再発火・notifyで解除しない。{}は共通Hookから継続を要求しないという意味で、他のHookやCLIの継続まで停止する保証ではない |
| condition_met | 検査対象は成立。CLI実行中の通知による入力変化は再検査できるが、回数・開始時刻は保持し、作業PASSを認定しない |
| continue | 当回の継続要求を一回計数済み。次のStopでも同じ上限を使う |
| no_progress／continuation_limit／elapsed_limit | 要求全体で停止済み。入力変化・通知・stop_hook_activeで解除しない |
| unavailable／workspace_mismatch | 確認不能・対象不一致で停止済み。同じ要求では再検査・再継続しない |
| checking／不整合・消失・破損 | 検査中断等として継続を拒否。null・消失状態を初回状態へ自動再作成しない |

時間期限は検査前と継続判断前に確認し、既に超過していればファイルも試験も読みません。回数・無進展の上限到達後や検査不能後は、対象が正常になっても停止状態を維持します。Hookのtimeoutと同様、Agent全体の実行時間・課金の絶対上限にはなりません。

プロファイルの対象・依存ファイル・設定・試験データ等は利用側で確認します。未列挙依存の変化を無視するキャッシュは使いません。この例のsyntax-checkとdocumentation-checkは読み込んだバイト列だけの検査、focused-testsは短い関連試験一件です。全件・長時間試験や外部条件依存の試験を登録せず、必要な依存入力を特定できないプロファイルは自動継続に使いません。

#### CLI別の配置・設定・信頼

| CLI | プロジェクトの設定 | その他の正規設定場所 | 実行前の確認 |
| --- | --- | --- | --- |
| Codex | `.codex/hooks.json` | `$CODEX_HOME/hooks.json`（既定`~/.codex/hooks.json`）、システム・管理者設定。config.tomlのinline Hooksも利用可能 | 信頼済みproject層であることと、`/hooks`で当該Hook定義を個別に確認・信頼することが必要 |
| Claude Code | `.claude/settings.json` | `.claude/settings.local.json`、`~/.claude/settings.json`、managed設定 | 設定と呼出先を人が確認。`/hooks`は設定内容の確認用で、Codexの個別信頼付与とは異なる |

配置先はCodexが`/ABS/PROJECT/.codex/hooks/stop_once.py`、Claude Codeが`/ABS/PROJECT/.claude/hooks/stop_once.py`です。必要なディレクトリは初期設定が作成し、プロジェクト直下のscriptsフォルダは要求しません。`/ABS/PROJECT`は実際の絶対パスへ置き換えます。所有者・親ディレクトリ・内容・読取権限を確認し、他者が書き換えられる場所のスクリプトを実行しません。Python経由なので実行ビットは必須ではありません。実行権限の追加等が必要なら利用者が承認後に行います。

```sh
ls -ld /ABS/PROJECT/.codex/hooks /ABS/PROJECT/.codex/hooks/stop_once.py
ls -ld /ABS/PROJECT/.claude/hooks /ABS/PROJECT/.claude/hooks/stop_once.py
cat /ABS/PROJECT/.codex/hooks/stop_once.py
cat /ABS/PROJECT/.claude/hooks/stop_once.py
```

両CLIのStop設定は同じJSON構造ですが、commandはCLI別の可搬launcherです。下記は構造説明用で、commandは実際のプレビューに表示された値を使います。初期化が既存設定へ統合するため、手作業で同じ定義を重複登録しません。

```json
{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"<プレビューのCLI別command>","timeout":15}]}]}}
```

**Codex**：設定・内容の確認後、対象プロジェクトで対話CLIを開きます。次のパスは実在する対象へ置き換え、モデルへの作業指示はまだ送信しません。

```sh
cd /ABS/PROJECT
codex --enable hooks
```

初回起動時にTrust（信頼）の選択を求める確認プロンプトが表示されたら、画面に示された対象プロジェクト・Hookの出所と内容を確認し、利用者自身がTrustを選択します。`--init-hooks --apply`や起動コマンドの実行だけでは、この信頼確認は完了しません。既に信頼済みの場合は、確認が省略されることがあります。

起動後のCodexの入力欄で`/hooks`を実行し、対象の出所・command・信頼状態を確認します。新規・変更された個別Hook定義が未信頼なら、その定義も確認して信頼します。定義・commandを変更したら現在のhashに対して再確認します。呼出先ファイルだけを変更した場合も内容を再レビューし、自動的な信頼失効を前提にしません。プロジェクト信頼と個別Hook信頼は別です。管理者必須Hooksをユーザー操作で無効化せず、信頼確認を迂回する起動引数は使いません。[Codexの設定場所・信頼・Stop仕様](https://learn.chatgpt.com/docs/hooks)を参照してください。

**Claude Code**：同じStop形式を、既存の`.claude/settings.json`へ統合します。Runnerの要求コンテキストにあるrootと共有設定の出所を照合し、root配下の通常サブディレクトリでも同じスクリプトへ解決します。


`CLAUDE_PROJECT_DIR`はセッション開始ディレクトリを示すため、Git rootとの一致を仮定しません。別worktreeやroot外への移動は共通Hookのcwd照合で拒否し、必要なら対象側で設定候補を別途確認します。

Claude側も対象rootで対話CLIを開きます。モデルへの作業指示はまだ送信しません。

```sh
cd /ABS/PROJECT
claude --settings '{"disableAllHooks":false}'
```

初回の対話起動でworkspace（作業フォルダ）の信頼確認が表示されたら、対象rootと設定・スクリプトを確認し、利用者自身が画面の案内に従って受諾します。既に信頼済みのフォルダでは省略されることがあります。`--init-hooks --apply`や`--settings`の指定だけでは、この確認を行ったことになりません。

起動後のClaude Codeの入力欄で`/hooks`を実行し、Stopの定義、実行コマンド、`.claude/settings.json`等の設定出所を確認します。Claudeの`/hooks`は読み取り専用の確認画面で、個別Hookの信頼を付与する操作ではありません。確認後にClaude Codeを終了してから、Runnerの要求別Hooks設定を試します。[ClaudeのHooksメニュー](https://code.claude.com/docs/en/hooks#the-hooks-menu)を参照してください。

Runnerが利用する`--print`（`-p`）では信頼確認ダイアログが出ず、設定ファイルのHooksについてフォルダが信頼済みとして扱われます。**未確認のリポジトリを非対話で起動しないでください。** project subagentのfrontmatterには別の信頼条件があり、`-p`による起動をその受諾とみなしません。HooksはOS利用者の権限でコマンドを実行するため、Agentの操作モードだけを安全性の根拠にしません。[Claudeのworkspace trust](https://code.claude.com/docs/en/hooks#workspace-trust)を参照してください。

Claudeの優先順位はmanaged → 起動時`--settings` → project local → project → userです。`disableAllHooks`はこの優先順位に従い、利用者側のoffでmanagedの必須Hooksは停止できません。管理者による強制無効化やmanaged限定設定も回避しません。[設定優先順位](https://code.claude.com/docs/en/settings#settings-precedence)と[無効化の範囲](https://code.claude.com/docs/en/hooks#disable-or-remove-hooks)を確認してください。

初期設定候補の作成は、利用側プロジェクトの**別Issue**としてAgentへ委任できます。設定案・スクリプト・非課金の隔離試験・適用手順を成果物に指定し、共有設定への適用、権限変更、利用者による信頼付与は別操作としてください。作成担当の要求は`hooks:false`で利用者が制御できるHooksの自己起動を避け、利用可能なモデルを明示します。レビュー済み候補を利用者が適用してから、対象作業の要求だけを`hooks:true`で登録します。認証・信頼・sandboxを迂回させません。

#### 初期設定候補を委任する指示例

次を利用側の別Issue本文として使い、作成担当には`hooks:false`を指定します。設定候補は--init-hooksで生成し、対象実環境への適用と信頼付与は別承認とします。

```text
対象プロジェクトのHooks初期設定候補を作成する。
適用AGENTS、既存設定原本、所有者・権限、正規CLI版と公式仕様を読取確認する。
配布されたissue単体の--init-hooksでプレビューし、設定対象・版・SHAと変更点を確認する。
原本を変更せず、隔離rootへ同コマンドの明示適用で候補を生成する。
Codex .codex/hooks.json、Claude .claude/settings.jsonの既存Hookを保持し、
同一定義の重複・キー重複・project root誤認を防ぐ統合差分を示す。
要求専用ISSUE_RUNNER_HOOK_CONTEXTと信頼済みprofileを扱う。
通常の補修にはreport-repairを選び、Issueごとの専用検査スクリプトを増設しない。
機械検査が必要な場合はsyntax-check、focused-tests、documentation-checkの固定入力・承認SHA・進展指標を示す。
正常・失敗・無進展・回数／時間上限・通知後の上限維持・状態消失を非課金で試験する。
LLM・別CLI・子Agent・有料APIをHookから呼ばない。
設定適用、権限変更、Codexの個別信頼付与、Claudeの信頼確認は利用者の別承認とし、
既存設定・資格情報・信頼DB・sandboxを変更／迂回しない。
候補、hash、試験結果、適用・復帰手順、未受入の実モデル試験を報告する。
```

## 10. 開発・保守・試験・利用条件

配布するのは`issue`一点です。変更対象は本体・このREADME・test_issue.pyで、新規依存や独自永続管理基盤は追加しません。

### 10.1 試験と実機受入

この3ファイルがあるディレクトリから、次のコマンドで全試験を実行します。試験は標準unittestを使い、一時ディレクトリでgh・Codex・Claudeと配置先を合成します。

```sh
python3 -B -m unittest -v test_issue
```

引数や表示を変えた場合は、パーサーのhelp、コードの説明、READMEのusage・例、該当試験を同期してください。配置手順はREADMEの各ブロックを直接試験します。

版番号は新しい改訂候補の `issue` 本体を修正したときに更新し、同じ未コミット候補の補修では維持します。README・試験だけの変更や不要資産の整理では現行版を維持します。版を上げるだけの本体編集は行いません。配布物は `issue` 一点です。Hook本体・設定テンプレート・生成・統合・検査は本体へ内包し、初期化時に利用側projectへ必要ファイルだけを生成します。別配布の補助スクリプト・テンプレート・追加パッケージ・独自管理台帳は必要としません。

実モデル受入と費用比較は、利用者が承認した隔離対象・既存の信頼・利用枠内で別に実施します。合成試験の成功を実モデル受入へ置き換えません。

| 受入ケース | 確認する証拠 |
| --- | --- |
| 各CLIで補修可能なPARTIAL→PASS | last_assistant_message、正規Hook block、継続後の最終応答、一回投稿・全文読戻し |
| 正当なPARTIAL・承認／外部条件待ち | retryable省略／false、共通Hookから追加推論を要求しないこと |
| 上限・状態破損・複数Hook | 追加blockなし、停止優先、古い最終応答を採用しないこと |
| resume・notify・並列 | 当回識別と上限を保持し、別要求へ設定・本文・結果を誤帰属しないこと |
| Hooksなし／report-repairありの比較 | 同じ受入品質までの親子別・再開差分・キャッシュ別使用量、再指示数、時間、手戻り |

最初は各CLIの一つの短い課題で、補修可能な失敗を一回だけ残す条件と、追加判断が必要な条件を分けます。合成GitHubを使い、実GitHubへの試験投稿や実環境への設定適用を受入の前提にしません。モデル利用資格やLuna等の子Agent機能を推測せず、必要な実推論・信頼操作は別承認とします。実測前に削減率・料金を作りません。

### 10.2 文書・版の整合

READMEのコード・JSON・手順は試験から抽出して確認します。章を移したら内部リンク、help、対応する試験の参照先を更新し、文字数・UTF-8バイト数・行数も比較します。

### 10.3 問い合わせ・保守担当・利用条件

問い合わせ入口は[登録リポジトリのIssues](https://github.com/infocore/issue-runner/issues)です。再現条件、実体SHA-256、Runner／CLI版、要求UUIDと検査済み診断を提示し、秘密・資格情報・顧客データは添付しません。リポジトリにはLICENSEファイルや明示のライセンス条項がなく、保守担当者・サポート期限・SLAも明記されていません。公開閲覧可能であることから利用・改変・再配布条件を推定せず、配布管理者へ確認します。
