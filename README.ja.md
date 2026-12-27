<div align="center">
  <img src="docs/assets/logo.svg" alt="LeanPilot" width="620">
  <p><strong>Lean 4 の形式証明のための、自作ターミナル AI エージェント。</strong><br>
  既存のコーディングエージェント枠組みや拡張パックは使わず、ゼロから自作。<strong>実行時のサードパーティ依存はゼロ</strong>（Python 標準ライブラリのみ）。</p>
  <p>
    <a href="README.md">English</a> ·
    <a href="README.zh-CN.md">简体中文</a> ·
    <a href="README.ja.md">日本語</a> ·
    <a href="README.ko.md">한국어</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/version-v0.8.0-2f81f7?style=flat-square" alt="version">
    <img src="https://img.shields.io/badge/python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="python">
    <img src="https://img.shields.io/badge/runtime%20dependencies-0-3fb950?style=flat-square" alt="dependencies">
    <img src="https://img.shields.io/badge/tools-16-8957e5?style=flat-square" alt="tools">
    <img src="https://img.shields.io/badge/tests-129%20passed-3fb950?style=flat-square" alt="tests">
    <img src="https://img.shields.io/badge/license-MIT-f0b429?style=flat-square" alt="license">
  </p>
</div>

---

**LeanPilot** は、通常のコーディングと同じ感覚で Lean 4 の形式証明に取り組むターミナル AI エージェントです。自然言語で目標を伝えると、ファイルを読み、ローカルや Web から資料を検索し、証明ゴールを確認し、tactic を安全に試し、証明を編集し、`lake build` を実行して、最後に独立した検証ゲートを通します。OpenAI 互換 API と Anthropic API の両方に対応（主に DeepSeek で実測）、Linux / macOS / Windows PowerShell で動作します。実行時ロジックはすべて Python 標準ライブラリ内に閉じています——**16 ツール、依存 0**。

## 主な特徴

- **完全自作**：エージェントループ、LLM クライアント、ターミナル UI、Lean LSP クライアント、論文パーサーまですべて自前実装。
- **証明を理解するツール群**：ゴール取得、tactic の単歩試行、定理検索、依存関係付きブループリント、公理チェック付き検証ゲート。
- **研究支援**：arXiv / Semantic Scholar 検索、LaTeX ソースから定理文を抽出し、Mathlib の候補宣言と照合。
- **コスト管理**：各ターンで token 使用量を表示。同一ツール呼び出しの 3 回連続をブロックし、長い履歴は自動圧縮。
- **快適な操作**：角丸バナー、思考中スピナー、✓ / ✗ の結果アイコン、Enter で確認許可、Tab 補完、履歴保存、`--setup` ウィザード。

## 実際の画面

以下のスクリーンショットはすべて**実際のターミナルセッション**を pty で録画し、[`scripts/ansi_to_svg.py`](scripts/ansi_to_svg.py) で SVG にしたものです。デモは小さな `showcase` Lean プロジェクト、モデルは DeepSeek `deepseek-flash`。

### 1. 初期設定 — `leanpilot --setup`

5 つの質問に答えるだけ。`~/.leanpilot/config.json` を権限 `600` で書き込みます。API キーは入力中も表示されません。

<img src="docs/screenshots/01-setup.svg" alt="leanpilot 設定ウィザード" width="777">

### 2. 起動 — バナー、`/help`、`/status`

バナーにはモデル・プロバイダ・マスク済みキー・作業ディレクトリ・ツール数が並びます。`/status` は累計 token とブループリントの進捗を表示します。

<img src="docs/screenshots/02-startup.svg" alt="leanpilot 起動バナー、/help、/status" width="912">

### 3. 自然言語で指示 — 確認、試行、編集、チェック

> 「Basic.lean の Showcase.mul_one の sorry を完全な証明にせよ。lean_goal でゴールを見て、lean_step で試し、edit、lean_check、最後にブループリントを更新して lean_verify を実行せよ。」

エージェントはブループリントを確認し、ファイルを読み、ゴール `⊢ n * 1 = n` を取得。`lean_step` で `induction n with | zero => rfl | succ k ih => rw [Nat.succ_mul, ih]` を試行（残りゴールなし、警告なし）、`edit` で書き戻し、`lean_check` でコンパイル成功。

<img src="docs/screenshots/03-proof-flow.svg" alt="leanpilot 証明フロー：blueprint、read、lean_goal、lean_step、edit、lean_check" width="984">

### 4. 独立検証ゲート — 単一定理とプロジェクト全体

`lean_verify` は 4 点を検査します：`sorry` なし、自作 `axiom` なし、`#print axioms` が `propext` / `Classical.choice` / `Quot.sound` のみ、定理文がブループリントと逐語一致。単一定理の通過後にノードを `proved` に更新し、ブループリントだけを渡して `lean_verify` を呼ぶと、proved ノードをファイル単位で再検証して集計します。

<img src="docs/screenshots/04-verify.svg" alt="leanpilot lean_verify 単一定理とプロジェクト検証" width="984">

## クイックスタート

**必要環境：** Python ≥ 3.10。Lean ツールには Lean 4 が必要です（[elan](https://github.com/leanprover/elan) で導入し、`lean` / `lake` を `PATH` か `~/.elan/bin` に）。

```bash
git clone https://github.com/lizhengyang-byte/leanpilot.git
cd leanpilot
pip install .
```

インストールせずに実行する場合：

```bash
python3 -m leanpilot --version
```

設定して起動：

```bash
leanpilot --setup        # 対話式設定 → ~/.leanpilot/config.json
cd /path/to/lean-project
leanpilot                # 対話モード
```

単発実行：

```bash
leanpilot -p "Proofs.lean を読み、Demo.mul_one の sorry を埋めて検証せよ"
```

## 設定

優先順位：コマンドライン引数 > 環境変数 > `~/.leanpilot/config.json`。

| 環境変数 | 用途 |
|---|---|
| `LEANPILOT_PROVIDER` | `openai`（OpenAI 互換、既定）または `anthropic` |
| `LEANPILOT_API_KEY` | 共通 API キー |
| `LEANPILOT_BASE_URL` | API ベース URL |
| `LEANPILOT_MODEL` | モデル名 |
| `ANTHROPIC_API_KEY` / `DEEPSEEK_API_KEY` / `OPENAI_API_KEY` | ベンダーごとに自動検出 |
| `TAVILY_API_KEY` / `BRAVE_SEARCH_API_KEY` | 任意。Web 検索の品質を向上（なくてもキー不要のフォールバックで動作） |
| `LEANPILOT_MATHLIB_PATH` | ローカル `lean_search` 用の追加 Mathlib ルート |
| `LEANPILOT_ARXIV_API_URL` / `LEANPILOT_S2_URL` / `LEANPILOT_ARXIV_EPRINT_URL` | 論文 API のエンドポイント上書き |
| `LEANPILOT_LEANSEARCH_URL` / `LEANPILOT_LOOGLE_URL` | 定理検索のエンドポイント上書き |
| `SEMANTIC_SCHOLAR_API_KEY` | 任意。Semantic Scholar のレート制限を緩和 |
| `NO_COLOR` | 配色とアニメーションを無効化 |

`~/.leanpilot/config.json` の例（`--setup` が生成、権限 `600`）：

```json
{
  "provider": "openai",
  "api_key": "sk-...",
  "base_url": "https://api.deepseek.com/v1",
  "model": "deepseek-chat",
  "max_steps": 30,
  "timeout": 300
}
```

PowerShell / bash：

```powershell
$env:DEEPSEEK_API_KEY = "sk-..."
$env:LEANPILOT_MODEL   = "deepseek-chat"
```

```bash
export DEEPSEEK_API_KEY="sk-..."
```

`--setup` には DeepSeek / OpenAI / Anthropic のプリセットがあります。キーは出力やリポジトリに残りません（バナーは `sk-***2e13` のようにマスク表示）。

## 使い方

| フラグ | 説明 |
|---|---|
| `-p, --print TASK` | 単発実行して終了（確認プロンプトなし） |
| `-y, --yes` | 対話モードでツール確認を省略 |
| `--setup` | 対話式設定ウィザード |
| `--model` / `--base-url` / `--api-key` / `--provider` | 設定の一時上書き |
| `--max-steps N` | 1 タスクあたりの最大モデル呼び出し回数（既定 30） |
| `--max-tokens N` | 1 返信の最大 token 数 |
| `--version` | バージョン表示 |

セッション内コマンド：`/clear`（履歴と使用量をリセット）、`/status`（モデル・使用量・ブループリント進捗）、`/help`、`/exit`（または `Ctrl-D`）。`/` の後に `Tab` で補完、矢印キーで履歴（`~/.leanpilot/history`）。長いタスクは行末の `\` で次行に続けられます。変更系ツールの確認は `Enter` または `y` で許可、`n` で拒否、`a` でセッション中すべて許可。

Windows では `bash` ツールが自動的に `powershell -Command` に切り替わります。

## 内蔵 16 ツール

| ツール | 内容 | 要点 |
|---|---|---|
| `read` | テキストファイル読み込み | 行番号付き、`offset` / `limit` ページング、ディレクトリ一覧 |
| `write` | 新規作成・全体上書き | 親ディレクトリ自動作成 |
| `edit` | 完全一致の文字列置換 | `old_string` は一意一致が必要、`replace_all=true` で全置換 |
| `bash` | シェルコマンド実行 | 出力と終了コードを統合。既定タイムアウト 120 秒（上限 600 秒）、長い出力は先頭と末尾を保持 |
| `web_search` | Web 検索 | タイトル / URL / 要約、既定 5 件。Tavily → Brave → DuckDuckGo → Bing の順にフォールバック |
| `web_fetch` | Web ページ本文取得 | スクリプト・スタイルを除去し本文テキストを抽出（既定 2 万文字） |
| `lean_build` | `lake build [targets]` | エラー / 警告の構造化、`defaultTargets` 未設定の偽成功を検出。既定 600 秒（上限 1800 秒） |
| `lean_check` | 単一 Lean ファイル検査 | `lake env lean <file>` または `lean <file>`。エラーと警告の一覧 |
| `lean_diagnostics` | LSP のリアルタイム診断 | エラー / 警告 / 情報、1 始まりの行・列 |
| `lean_goal` | 指定位置の証明ゴール | 1 始まりの行・列。`case … ⊢ …` を返し、ゴールなしも明示 |
| `lean_step` | tactic 1 行の試行 | `mode=insert`（既定、インデント継承、`by` の後は +2）または `mode=replace`（`sorry` / `skip` を置換）。残りゴールと新規診断を返し、ファイルは書き換えない |
| `lean_search` | 定理検索 | `source=auto`（ローカル → オンライン）/ `local` / `leansearch` / `loogle`。定理名・型・モジュール・ドキュメント・ローカル位置。フォールバック理由を報告 |
| `paper_search` | 論文検索 | `source=auto`（arXiv → Semantic Scholar）/ `arxiv` / `s2`。タイトル・著者・年・リンク・要約 |
| `paper_theorems` | 論文の定理一覧 | arXiv id / URL / ローカル `.tex`。theorem / lemma / definition 環境を解析（タイトル・label・行番号・文）。`match_mathlib=true` で先頭 6 件に Mathlib 候補を提示、`save_tex` で結合ソース保存。LaTeX ソースのみ対応、PDF のみはエラー |
| `blueprint` | 永続化された証明ブループリント | `action=init / add / update / status / next / show / graph`。ノードは `id`・`statement`・`lean_name`・`file`・`deps`・`status`（`pending` / `proved` / `failed` / `blocked`）・`notes`。既定ファイル `leanpilot_blueprint.json`。`next` は依存がすべて proved のノードのみ返し、循環・未知依存・重複 id を拒否 |
| `lean_verify` | 独立検証ゲート | ① `sorry` なし（`names` 指定時は `sorryAx` 非依存）；② 自作 `axiom` なし；③ `#print axioms` が `propext` / `Classical.choice` / `Quot.sound` のみ；④ 文をブループリントと逐語比較（空白のみ折り畳み）；⑤ `blueprint` のみ指定時は proved ノードをファイル単位で検証し集計（プロジェクト検証）。失敗理由を列挙 |

**Lean ツールの補足。** LSP セッションはプロジェクトルート単位で再利用し、ファイルハッシュで再同期を判断。タイムアウト時はプロセスを閉じ、次回呼び出しで再起動。Mathlib のような大型プロジェクトは依存キャッシュを先に `lean_build` や `lake exe cache get` で準備してください。`lean_build` / `lean_check` はタイムアウト時に子プロセスも終了します。

**検索の補足。** ローカル `lean_search` はカレントディレクトリ（および `LEANPILOT_MATHLIB_PATH` か `.lake/packages/mathlib/Mathlib`）の `.lean` 宣言を 6 秒予算で走査し、`.lake` / `.git` を除外。LeanSearch は `POST https://leansearch.net/search`、Loogle は `GET https://loogle.lean-lang.org/json?query=...`。サービス異常時は段階的にフォールバックし理由を報告します。

**ブループリントと検証の補足。** ブループリントは通常の JSON で、閲覧・diff・バージョン管理が可能。再開の唯一の根拠です。流れは「計画（`init` / `add`）→ 証明（`next`）→ 修正（`lean_check` / `lean_diagnostics`）→ 検収（`lean_verify` 通過後に `update status=proved`）」。`lean_verify` は一時コピー（`__leanpilot_verify_<file>.lean`、`#print axioms` 追記）を作成し検査後に削除、ソースファイルは変更しません。`namespace` を追跡して完全修飾名を組み立てます。

## 設計とアーキテクチャ

- **エージェントループ**：モデル呼び出し → ツール実行 → 結果のフィードバックを、最終回答または `--max-steps` まで反復。毎リクエスト前に `thinking` イベントを発し、CLI がスピナーを表示。
- **コンテキスト保護**：ツール結果のハード切り詰め、履歴増加時の古い長文ツール出力の自動圧縮、3 回連続の同一ツール呼び出しブロック。
- **耐障害性**：429 / 500 / 502 / 503 / 504 / 529 を最大 3 回再試行、`Retry-After` を最大 10 秒尊重。
- **ターミナル UI**：truecolor / 256 色、`NO_COLOR` と `TERM=dumb` でプレーンテキストへ、非 UTF-8 端末では ASCII アイコンへフォールバック。readline 補完とセッションを跨ぐ履歴。

```
leanpilot/
├── leanpilot/
│   ├── cli.py         CLI：対話ループ、単発モード、設定ウィザード、複数行継続
│   ├── config.py      設定読み込み、ベンダープリセットと自動検出
│   ├── llm.py         OpenAI 互換 / Anthropic クライアント、メッセージ変換、再試行
│   ├── agent.py       エージェントループ、履歴圧縮、ループガード
│   ├── prompt.py      システムプロンプト
│   ├── ui.py          配色、アイコン、バナー、スピナー、確認プロンプト
│   ├── lean_lsp.py    Lean 4 LSP 最小クライアント（標準ライブラリのみ）
│   └── tools/
│       ├── __init__.py    ツール登録と確認ゲート
│       ├── fs.py          read / write / edit
│       ├── bash.py        bash / PowerShell
│       ├── web.py         web_search / web_fetch
│       ├── lean.py        lean_build / lean_check / lean_diagnostics / lean_goal / lean_step
│       ├── lean_search.py lean_search（local / LeanSearch / Loogle）
│       ├── papers.py      paper_search / paper_theorems
│       ├── blueprint.py   blueprint
│       └── verify.py      lean_verify
├── tests/            129 テスト（オンライン 4 件は既定でスキップ）
├── scripts/          ansi_to_svg.py — 実際の pty 録画を README 用 SVG に変換
├── docs/             ROADMAP.md、screenshots/、assets/
├── CHANGELOG.md
└── pyproject.toml
```

## テスト

```bash
python -m unittest discover -s tests -v
```

129 テスト：各ツールの単体テスト、ローカルの偽 OpenAI 互換サーバーを立てて子プロセスで「モデル → ツール呼び出し → 結果 → 最終回答」を通す CLI エンドツーエンドテスト（実キー不要）、実際の Lean 統合テスト（`lean` / `lake` が必要）、そして既定でスキップされるオンライン 4 件（`LEANPILOT_ONLINE_TESTS=1` で有効化）。

## ロードマップ

- **v0.1** コア：6 ツール、2 種類の API、対話 / 単発モード、token 使用量表示。
- **v0.2** Lean 層：ビルド、単一ファイル検査、LSP 診断、ゴール取得、単歩試行。
- **v0.3** 定理検索：ローカル + LeanSearch + Loogle、劣化時の理由報告。
- **v0.4** 論文：arXiv / Semantic Scholar 検索、LaTeX 定理抽出、Mathlib 候補照合。
- **v0.5** 長期的な進行管理：JSON ブループリントと依存関係スケジューリング、独立検証ゲート。
- **v0.6** 堅牢性：一時エラー再試行、ループガード、プロジェクト検証、`/status`。
- **v0.7** ターミナル体験：UI 刷新、スピナー、Enter 許可、Tab 補完と履歴。
- **v0.8** 使い勝手の磨き込み：`--setup` ウィザード、複数行継続、対処可能なエラーヒント、英語中心の多言語 README と実画面スクリーンショット。

詳細は [docs/ROADMAP.md](docs/ROADMAP.md) と [CHANGELOG.md](CHANGELOG.md)（いずれも中国語）をご覧ください。

## バージョン管理

セマンティックバージョニング（`MAJOR.MINOR.PATCH`）。`0.x` の間はマイナー更新で機能追加を表します。各リリースはローカルでタグ付け（`v0.1.0` … `v0.8.0`）し、[CHANGELOG.md](CHANGELOG.md) に記録。コミットには `feat` / `fix` / `docs` / `test` / `chore` / `refactor` の規約接頭辞を使用します。

## ライセンス

[MIT](LICENSE)

## 謝辞

LeanPilot は Lean 4 と Mathlib コミュニティの上に立ち、LeanSearch、Loogle、arXiv、Semantic Scholar と連携しています。独立したツールであり、これらのプロジェクトと提携関係はありません。
