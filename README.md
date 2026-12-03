# packet-agent

Cisco Packet Tracer の演習課題を自動化するツールです（Windows 専用）。ネットワークの構築、各機器の設定、ping による確認、スクリーンショットの撮影までを行い、Word / PDF のレポートにまとめます。

## 流れ

0. `start_pt.py`：Packet Tracer を起動し、スクリプトモジュール（`pt_scripts/loader.js`）入りの `.pkt` を開く
1. `extract_config.py`：課題文からネットワーク設定を取り出す（ローカル LLM を ollama 経由で使用。取り出した値は Python 側で検証・修正する）
2. `build_network.py` / `build_spec.py`：機器を配置・接続し、DHCP やルーター（RIP など）を設定する
3. `shoot_all.py`：課題の各項目のスクリーンショットを撮り、内容を検査する（PASS / FAIL）
4. `make_report.py`：Word を作り、PDF に変換する
5. `save_pkt.py`：実習課題用に、ワークスペースを `.pkt` として保存する

`run_assignment.py` を使うと、0〜4 をまとめて実行できます。

新しい演習課題は `exercises.py` の `EX` に1項目足します（ネットワーク・撮影項目・題を1つの表で書く。書き方はファイルの先頭）。`run_assignment.py` がそこから構築方法を選びます。

実習課題の `.pkt` は `save_pkt.py out\pt_X-Y_<学籍番号>.pkt` → `pt_session.py close` → `pt_session.py check out\pt_X-Y_<学籍番号>.pkt`（開き直して、スクリプト許可の質問が出ないことを確かめる）。

機器名に4桁の番号だけを入れる課題では、実行前に環境変数 `PA_NAME_ID`（例 `0000`）を設定します（ファイル名は学籍番号のまま）。

```
python run_assignment.py <学籍番号> --ex 3-4
```

## 準備

- Windows、Cisco Packet Tracer 9.0、Microsoft Word（PDF 変換に使用）
- `python -m venv .venv` → `.venv\Scripts\Activate.ps1` → `pip install -r requirements.txt`
- `pt_scripts/loader.js` の `LOADER_DIR` を、このリポジトリの `out` フォルダのパスに書き換える
- 空のワークスペースに Script Module として `loader.js` を追加し、`packet_agent_ouhuku.pkt` という名前でリポジトリ直下に保存する（このファイルはリポジトリに含めていません）

## 注意

- 課題文・配布資料・開発ログは含めていません。コード中の `--ex` の各プロファイル（ネットワーク構成や撮影項目）は、特定の授業の課題に合わせて作ったものです。
- 自動で作った提出物は、提出前に必ず自分の目で確認してください。課題での自動化ツールの利用が許されているかどうかは、授業のルールに従ってください。
