# Issue Runner

## 1. 概要

Issue Runnerを使うと、GitHub Issueを作業指示と結果報告の共通窓口にできます。たとえばChatGPTで仕様を整理してIssue本文に登録し、開発端末で `issue 123` を実行すると、Codex CLIがその指示を受け取ります。報告全文は同じIssueに戻り、利用者もGitHub連携AIも結果をレビューできます。SSH先のサーバで調査するときも、ブラウザと端末の間で長文の指示や回答を往復コピーする手間を省けます。

設計・指示作成・評価を担当するAIと、対象ディレクトリで調査・実装・試験を担当するCLIを選べます。Runnerはこの受け渡しを行う薄いラッパーです。ローカル作業は利用者が端末で起動し、認証・モデル・課金・権限・セッションと会話履歴は標準CLIが扱います。ChatGPTからの自動起動、Runner独自のAIエージェントや開発管理機能はありません。GitHub連携AIを使わず、利用者自身がIssueを作成・更新しても同じ手順で動きます。

| 利用場面 | 指示から報告まで |
| --- | --- |
| 仕様を実装する | ChatGPTで受入条件を整理し、Issue本文に記載。Codexの実装モードでコードを変更し試験する。 |
| 独立レビューする | Codexによる実装後、レビュー観点をIssue本文に登録。Claude Codeの新しい会話で変更を確認する。 |
| サーバ障害を調査する | SSH先の対象ディレクトリで調査モードを起動。GitHubに戻った調査結果をChatGPTで評価する。 |
| 指摘を修正する | レビュー指摘を同じIssueの本文にまとめ、実装に使ったCLIのセッションIDを指定して作業を続ける。 |
| モデルを使い分ける | 調査・実装・評価ごとに利用資格のあるモデルと推論レベルを選ぶ。各CLIの会話を再開するときは、そのCLIのIDを使う。 |

**目次**　[1. 概要](#1-概要) · [2. 動作の仕組み](#2-動作の仕組み) · [3. 利用前の準備](#3-利用前の準備) · [4. インストール](#4-インストール) · [5. 基本的な使い方](#5-基本的な使い方) · [6. コマンドリファレンス](#6-コマンドリファレンス) · [7. 実行結果の確認とトラブル対応](#7-実行結果の確認とトラブル対応) · [8. 開発・保守](#8-開発保守)

初めて導入する人は[利用前の準備](#3-利用前の準備)から、導入済みの人は[基本的な使い方](#5-基本的な使い方)から、試験や変更を行う人は[開発・保守](#8-開発保守)から読めます。

## 2. 動作の仕組み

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

1. 利用者がGitHub連携AIと仕様や作業方針を整理し、AIまたは利用者が作業指示をIssue本文に登録します。
2. 利用者が対象ディレクトリで `issue` を起動します。Runnerは `gh` で対象を照合し、OPEN Issueの本文を取得します。コメントに追加指示を書いた場合は、実行前に必要な内容を本文へ反映してください。
3. Runnerは本文を選択されたCLIの標準入力に渡します。そのCLIが権限内で作業し、Runnerはコマンド・結果などの進捗を端末に表示します。
4. Runnerは最終応答が当回の会話に属することと、送信条件を満たすことを確認します。送信可能なら同じIssueへ全文を一回投稿し、受領コメントを読み戻して照合します。
5. 利用者またはGitHub連携AIが報告を読み、継続する場合はIssue本文を更新します。次回も利用者がコマンドを起動します。

## 3. 利用前の準備

対象はLinux、Python 3.11以上です。配置例にはbashまたはzsh、GNU coreutils（`mkdir`、`install`）を使います。実行にはGit、GitHub CLIと、使用する方のAI CLIを用意します。GitHubとAIサービスへのネットワーク接続、対象ディレクトリの読取り権限、実装時には必要な書込み権限も確認してください。

```sh
python3 --version
git --version
gh --version
```

### 3.1 GitHub CLI

github.comに認証済みのアカウントで対象Issue本文を取得でき、同じIssueにコメントできることが必要です。非公開リポジトリでは、そのリポジトリへのアクセスも確認します。次の例は認証情報やIssue本文を端末に出さずに確認します。番号とリポジトリは自分の対象に置き換えてください。

```sh
gh auth status --hostname github.com >/dev/null 2>&1 && echo 'GitHub 認証済み'
gh issue view 123 -R owner/repo --json body >/dev/null && echo 'Issue本文を取得可能'
```

未認証の場合は `gh auth login --hostname github.com --web` の案内に従います。既存の認証が有効ならそのまま使えます。[GitHub CLIマニュアル](https://cli.github.com/manual/) · [ログイン](https://cli.github.com/manual/gh_auth_login) · [認証状態](https://cli.github.com/manual/gh_auth_status)

### 3.2 作業に使うAI CLI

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

### 3.3 GitHub連携AIを使う場合

対象リポジトリを連携先に含め、Issue本文と報告コメントを読めることを確認します。AIにIssueの作成や本文の更新も依頼する場合は、その操作に対応する連携機能と書込み権限が必要です。読み取り専用の連携では、利用者が指示をIssue本文に登録します。

## 4. インストール

初回導入と更新には同じコマンドを使います。配布するのは `issue` 一点です。正本は自分が所有する信頼済みの通常ファイル、配置先は自分が管理する実ディレクトリとします。既に配置済みの場合は、上書きしてよい通常ファイルであることを確認してください。関連するRunnerをすべて終了してから、配置操作を一つずつ実行します。

```sh
mkdir -p -- "$HOME/.local/bin" &&
  install -T -m 755 -- "$HOME/.local/src/issue-runner/issue" "$HOME/.local/bin/issue" &&
  "$HOME/.local/bin/issue" --version
```

`install` は既存の実行ファイルを直接上書きします。置換は非原子的で、コピー中の中断や最後の版確認の失敗時には、配置先が欠けたり、起動できない状態になったりします。エラー時は正本の場所・内容と配置先の権限・空き容量を確認し、信頼済み正本から上のコマンドを再実行してください。

端末で `command -v issue` が `$HOME/.local/bin/issue` を指すことを確認します。必要なら `export PATH="$HOME/.local/bin:$PATH"` を実行してシェルの起動ファイルにも設定し、`issue --version` で確認します。

同じ版番号の正本を再配置するときは、`sha256sum "$HOME/.local/src/issue-runner/issue" "$HOME/.local/bin/issue"` の両行が一致すれば、配置した内容も確認できます。

## 5. 基本的な使い方

導入済みなら、対象リポジトリの作業ツリーに移動し、次を実行します。`123` は実際のOPEN Issue番号に置き換えてください。実行には標準CLIの利用料金が発生する場合があります。

```sh
issue 123
```

1. RunnerがGitの `origin` で対象を確認し、Issue本文を取得します。サブディレクトリから起動した場合、そこがCLIの作業場所です。
2. 既定ではCodexが新しい会話でレビューします。作業中のコマンド・結果は端末に表示されます。
3. 終了後、端末の「CLI終了」「作業結果」「GitHub投稿」を確認します。「報告コメント」のURLを開くと、読み戻し済みの全文があります。

Git管理外では `issue 'owner/repo#123'` または `issue 'https://github.com/owner/repo/issues/123'` を使います。`owner/repo` は対象の所有者名とリポジトリ名です。`#` 付き指定は一重引用符で囲んでください。Git管理下で明示したリポジトリがoriginの取得先と異なる場合は停止します。対象はgithub.comです。

| 目的 | 起動例 |
| --- | --- |
| Codexで新しい調査を開始し、CLIの既定モデル・推論レベルを使う | `issue 123` |
| Codexで変更と試験を行う | `issue 123 --cli codex --mode implement` |
| Claude Codeで独立レビューする | `issue 123 --cli claude --mode review` |
| Claude Codeでモデルを選んで実装する | `issue 123 --cli claude --mode implement --model opus --effort high` |

表示方法や再開先を選ぶ例です。

```sh
issue 'owner/repo#123' --cli codex --mode implement -- --color never
issue 'owner/repo#123' --cli claude --mode review -- --name '仕様確認'
issue 'https://github.com/owner/repo/issues/123' --cli codex --last
issue 'owner/repo#123' --cli claude --mode implement --model opus --effort high --resume 11111111-1111-4111-8111-111111111111
```

最後のUUIDは例です。自身の会話のIDに置き換えてください。Runner経由なら投稿と読戻しはRunnerが担当します。標準CLIを直接起動した場合は、直接起動した側が当回の指示と権限に従って投稿を担当します。

## 6. コマンドリファレンス

使用法の正本は `issue --help` です。

```text
usage: issue ISSUE [--cli {codex,claude}] [--mode {review,implement}]
             [--last | --resume SESSION_ID] [--model MODEL] [--effort LEVEL]
             [-- 表示引数]
       issue -h | --help | --version
```

| 引数 | 必須・既定 | 値と意味 |
| --- | --- | --- |
| `ISSUE` | 通常実行で必須 | 番号（1～8桁、先頭0不可）、`OWNER/REPO#番号`、またはGitHub IssueのHTTPS URL |
| `--cli` | 任意、`codex` | `codex` または `claude` |
| `--mode` | 任意、`review` | `review` は調査、`implement` は実装。権限の渡し方は下表 |
| `--last` | 任意、省略時は新規 | Codexの `exec resume --last`、Claudeの `--continue`。同一Issueに限定されない |
| `--resume SESSION_ID` | 任意、`--last` と排他 | 指定した標準CLIのUUIDを再開。開始イベントのIDも照合 |
| `--model MODEL` | 任意、標準CLI設定 | モデルIDまたは別名。有効な値や利用資格は選択したCLIが判断 |
| `--effort LEVEL` | 任意、標準CLI設定 | 選択したCLIとモデルがサポートする推論レベル |
| `--` と表示引数 | 任意、追加なし | Runner引数の末尾に置く。Codexは `--color auto\|always\|never`、Claudeは `--name NAME`。区切りは省略可 |
| `-h`, `--help`, `--version` | 任意、単独使用可 | 使用方法または版を表示して終了 |

モデル・推論レベル・表示引数の値には、空白だけの値、先頭ハイフン、制御文字、200文字を超える値を使用できません。再開する会話は利用者が標準CLIで確認してください。異なるCLIや同時実行間の共有ファイルへの書込みは利用者が調整します。

| CLI | review | implement |
| --- | --- | --- |
| Codex | `--sandbox read-only` | `--sandbox workspace-write` |
| Claude | `--permission-mode plan --disallowed-tools ExitPlanMode` | `--permission-mode dontAsk` |

Codexは両モードで `--ask-for-approval never`、Claudeは `--permission-prompts none` を使用します。Claudeのplanは標準CLIの操作モードです。OSレベルの読取専用化を保証しません。実際の読み書きは標準CLIと実行環境の権限にも従います。

## 7. 実行結果の確認とトラブル対応

端末表示の例です。モデル・推論レベルは指定して公開可能な場合、標準セッションID・観測モデルは取得できた場合に表示します。

```text
━━━━━━━━━━━━━━━━━━━━
Issue Runner 正常終了
Runner ： 0.1.35
Issue ： https://github.com/owner/repo/issues/123
CLI ： Codex
標準CLIセッション ： 11111111-1111-4111-8111-111111111111
CLI終了 ： 0 / PASS
作業結果 ： PASS
GitHub投稿 ： SUCCESS
報告コメント ： https://github.com/owner/repo/issues/123#issuecomment-123456
実行時間 ： 12.3秒
終了時刻 ： 2026-11-30 09:15:42 JST
━━━━━━━━━━━━━━━━━━━━
```

「CLI終了」は子の終了値とイベントの判定、「作業結果」は最終行の報告、「GitHub投稿」は送信と読戻しの結果です。シェルの `$?` はRunnerの終了値です。

「実行時間」はRunner起動からの経過秒数です。「終了時刻」は終了結果を端末に表示した時点の日時です。実行環境のタイムゾーンに従い、日本時間では `JST`、協定世界時では `UTC` のようにタイムゾーン名を添えます。起動前の拒否や中断時にも表示します。

| Runner終了値 | 意味と確認先 |
| --- | --- |
| 0 | CLI正常、投稿照合済み、作業結果の形式は有効。作業結果がFAILやPARTIALでも0になり得る |
| 2 | 起動前の拒否。引数・対象Issue・作業場所など、表示された段階を確認 |
| 3 | 起動後の要確認。CLIの失敗、作業結果の形式不備、投稿の失敗などを個別に確認 |
| 130 | 中断。標準CLIの当回の会話と対象Issueを確認 |

`NOT_POSTED` は未送信、`REJECTED` はGitHubによる明示拒否です。「投稿結果不明」は対象Issueまたは受領URLで既存コメントを確認します。結果不明時の自動再送はありません。資格情報を検出した進捗や診断は固定の日本語案内に置き換えます。同じ出力の中で値の境界が不明な場合は、その出力全体を伏せます。原本は当回の標準CLI会話で確認できます。

レビューで重大な指摘が見つかると、`CLI終了 ： 0 / PASS`、`作業結果 ： 要修正`、`GitHub投稿 ： SUCCESS` が同時に表示されます。これはレビュー報告の結果がFAILで、その全文を投稿・照合できた場合です。報告コメントの指摘を確認して、次の修正指示に反映します。結果不明時は受領URLまたは `gh issue view 123 -R owner/repo --comments` で既存コメントを確認し、表示されたセッションIDに対応する標準CLIの会話と照合してください。

ghの失敗は「Issue取得」「投稿先の再照合」「投稿」「投稿の読戻し」の段階と合わせて読みます。終了値が得られた場合はその値を表示し、非0終了、timeout、起動不能、応答の解析・照合失敗を区別します。stderrは完全な単一行を検査して最大400文字まで表示します。複数行、秘密・制御文字を含む値、期限時点の断片などは固定案内になります。取得で止まったら、同じ端末で `gh issue view 123 -R owner/repo --json number,body,state,url >/dev/null` を実行し、直後の `echo $?` で現在の読取可否を確認できます。現在の成功だけで過去の失敗原因は特定できません。

## 8. 開発・保守

ルート直下の [issue](issue) が実行・配布の正本、このREADMEが唯一の説明文書、[test_issue.py](test_issue.py) が合成回帰試験です。公開helpは実行ファイルが生成します。開発・配布・実行のための専用の管理ファイルや監督処理は追加しません。

- 入力は対象を照合済みのOPEN Issue本文（空白だけは不可、UTF-8）です。本文をそのまま標準入力に渡し、追加コメントの取得や指示の解析はしません。GitHubとの通信はgh、AIとの通信は選択した標準CLIが行います。
- 途中経過は秘密署名・制御文字に配慮して中継します。開始セッションと一意な終端から応答の所属を確認し、Codexは当回の最終応答ファイル、Claudeは同じセッションの終端応答を使います。Runnerは子を待機し、処理可能な中断では自身の子と一時物を片付けます。強制終了やOS停止後の回収は保証されません。
- 作業結果を返すには、コードブロック外の最終行に `ISSUE_REPORT: {"schema_version":1,"result":"PASS"}` を一度置きます。結果はPASS、FAIL、PARTIAL、UNKNOWN、未受入。追加項目は任意です。形式不正や欠落は評価不能となり、送信条件を満たした原文はそのまま投稿されます。
- 送信前に原文とJSON文字列の復号表現を検査します。既知の資格情報署名、秘密鍵、パスワード付きURL、資格情報の実値代入などが対象です。妥当なJSONでは未設定の値 `null` と文字列の値を区別します。資格情報欄の空でない文字列は、文字列の `"null"` やシェル変数参照に似た表記も実値として検査します。シェル代入の変数参照はその文脈で扱います。検査用の解釈は投稿原文を変更しません。長いファイル名やハッシュだけでは拒否しません。同一イベントの表示断片はまとめて検査します。署名のない未知の秘密や、独立したイベント間に分かれた断片には検出の保証がありません。公開してよい内容だけを報告してください。
- JSONの開始候補は本文中の引用符の位置にかかわらず探し、標準デコーダで一つの値を読みます。成功した範囲内の入れ子や文字列を別の候補として再走査しません。曖昧な長い候補の再試行が検査予算を超えた場合やデコーダの深さ制限に達した場合は、保守的に非表示・未送信とします。Codex・Claudeの単一表示、複数断片、診断、モデル等の表示値、最終送信は同じ秘密判定を通ります。
- ヘッダと原文を連結し、所属・対象・秘密の検査を経て、OPEN状態を再確認します。同じIssueに一度送信して受領コメントのID・URL・本文を読み戻します。容量は標準CLI・OS・GitHub・ghの制約に従います。投稿が拒否された場合は、投稿状態と表示可能な理由に加えて秘密検査済みの全文を表示します。
- 認証、権限、課金、設定、セッション、履歴、ログは標準CLI・OS・利用者に委ねます。Runnerは独自の永続管理や通常実行の排他を行いません。責務追加には明示承認が必要です。

この3ファイルがあるディレクトリから、次のコマンドで全試験を実行します。試験は標準unittestを使い、一時ディレクトリでgh・Codex・Claudeと配置先を合成します。

```sh
python3 -B -m unittest -v test_issue
```

引数や表示を変えた場合は、パーサーのhelp、コードの説明、READMEのusage・例、該当試験を同期してください。配置手順はREADMEの各ブロックを直接試験します。

版番号は `issue` 本体を修正したときに更新します。README・試験だけの変更や不要資産の整理では現行版を維持します。版を上げるだけの本体編集は行いません。配布物は `issue` 一点とし、版別候補・配布目録・補助スクリプト・独自ログ・エビデンス管理機構は作成しません。監査や進行中の作業に必要な旧資産は、用途が終わった時点で整理します。
