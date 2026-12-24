[README](../../README.md) > validation > initial_integration > Repository結合検証手順

# Phase 1 Repository実環境結合検証手順

正本: [初期APIテスト仕様](../../docs/ja-JP/02_テスト仕様/01_初期APIテスト仕様.md) のREPO-IT-SPEC-001〜008。[従来結合検証手順](実環境結合検証手順.md) の共通実施条件・資格情報管理・記録方法を継承する。本書は実施手順であり、正本の契約を変更しない。

## 1. 前提・安全条件

- 管理者が許可したFW内の隔離実GitLab検証環境・専用テストプロジェクト・公開Gateway・Private Bridge・Workerを使用する。既存業務プロジェクト、本番Gatewayを変更試験・障害試験に使用しない。
- 検証はFW内のBridgeホスト等、GitLabの直接参照と公開HTTPS APIの両方を許可された端末から行う。GitLab参照に使用するPATは読み取り専用とし、公開側に送らない。Public Keyは公開Gatewayのみに送る。Private側内部認証は従来手順で確認する。
- GitLab/公開GatewayのHTTPS・WSS TLS検証を維持。HTTPプローブはリダイレクト・環境由来のHTTPプロキシを無効化する。WSS専用試験も検証先へ直接接続できる隔離構成とする。
- 既存の [2ホスト検証環境手順](../wss_smoke/2ホスト検証環境運用手順.md) に従いWorkerを手動起動・停止する。試験開始前にIT-PB-GL-001/002、IT-PG-PB-001/002、WSS疎通を確認する。製品コードや本番設定を変更して試験を通過させない。
- fixtureは専用の隔離プロジェクトで作成し、期待する対象以外を並行更新しない。実GitLabのバージョン、Gateway/Bridge/Workerコミット、各プローブ結果、request_id、経路確認の証跡を保存する。Windowsは共通バックアップルート `D:\WORKPLACE\M1SH\DEV\Backups\LocalGitLabGateway\<検証番号>\` を使用する。Tempは使用しない。秘密情報、レスポンス本文・ファイル本文は保存・公開しない。
- `PROBE PASS` は当該プローブの検査通過を表し、実環境の構成・WSS経路・ログ観測まで含む最終PASSではない。合格は各番号の全条件に基づく。前提未充足はBLOCKED、期待結果不一致はFAIL、未実施は未実施と記録する。設定/通信エラーが発生した場合は原因を切り分ける。

## 2. プローブの利用

`check_repository.py` は前工程の `check_readonly.py` の共通HTTP・認証・相関ID・エラー確認を再利用する。既定単体テスト収集外であり、明示した1番号だけを実行する。007以外はHTTP GETのみ。002のbranch更新と008のWorker切替は運用者が手動実施する。

環境変数は既存の `LGG_VERIFY_` 接頭辞を使う。実値をチャット、コマンド履歴、Gitへ記録しない。

| 接頭辞以降の設定 | 用途 |
| --- | --- |
| PUBLIC_URL / PUBLIC_KEY | 隔離公開GatewayのHTTPS URL・検証用公開キー |
| GITLAB_URL / GITLAB_PAT | 実GitLabのHTTPS URL・専用読み取りPAT |
| PROJECT_ID / PROJECT_PATH | 各番号で選ぶ隔離プロジェクトの数値ID・GitLab の path_with_namespace。両方を照合 |
| CA_FILE | 信頼済みCAのPEMバンドル。省略時は既定信頼ストア |
| FILE_REF | 基準ref。002は実branch、005は同名branch/tag |
| FILE_PATH | 試験用ファイルのリポジトリ相対パス。007は両経路で照合する既存の固有内容マーカーファイル |
| TREE_PATH | 002の複数ページを持つディレクトリ |
| WRITE_BRANCH / WRITE_TARGET / WRITE_RUN_ID | 007専用の事前作成済みsource/target branchと未使用のrun識別子 |
| WSS_URL / TUNNEL_TOKEN | 008の遅延peer専用。FW内でのみ設定。正規の検証用WSS URLとトンネル認証情報 |

実行例（リポジトリルート、仮想環境有効化後）:

```powershell
python validation/initial_integration/check_repository.py REPO-IT-SPEC-001 --confirm-authorized
```

終了コード0はプローブ合格、1は期待結果・安全前提の不一致、2は設定・通信・実行エラー。ログには検証番号、結果、request_id、ページングヘッダー有無等の必要な観測情報のみ残す。

## 3. 個別検証

### REPO-IT-SPEC-001 実GitLab通常Tree・非再帰
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_c5dabe2908272a513df5b12de174ac78 -->

rootにdocsディレクトリ、docs直下にファイルと内容を持つ下位ディレクトリを準備する。FILE_REFのコミットSHAをGitLabに直接解決させ、そのSHAについてroot/docsの直下を各2要素のページで取得する。公開Treeの全フィールド、id/name/path/type/mode、順序とhas_next/next_pageを直接結果と照合する。プローブは各ディレクトリ最大20ページの小規模fixture向け。WSS→Private→GitLabの実経路、非再帰、必要以上の下位ディレクトリ取得や全事前取得のないことは実呼出し記録でも確認する。

### REPO-IT-SPEC-002 実GitLabページ継続中のbranch更新
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_4a19e5f1b48d888b63a8294860a563a9 -->

専用の保護されていない検証branchに複数ページのTREE_PATHを用意し、FILE_REFへbranch名を設定する。最初のページはbranch名で公開APIを取得し、その前後のGitLab直接結果が実branchと一致することを確認する。プローブが一時停止したら、運用者は当該branchへ**第2ページの内容または順序が変わる**通常の新規コミットを行う（force-push・既存履歴の書き換えは禁止）。変更後に `CONTINUE` と入力する。実branchのSHAが変わり、GitLabで新旧第2ページが区別できることを確認し、初回レスポンスのcommit_sha・next_pageで同じpath/per_pageの第2ページを要求する。旧SHAの直下要素、その順序と応答SHAが一致すればプローブPASS。変更操作自体はプローブが実行しない。

### REPO-IT-SPEC-003 実GitLabページ境界・ヘッダー条件
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_190b517f957289bb3c0ae09348f1e226 -->

fixtureのrootに次の3ディレクトリを作成し、各直下の要素数を正確に設定する。

| path | 件数 | per_page | 第1/2/3ページ件数 |
| --- | ---: | ---: | --- |
| lgg-verify-less | 1 | 2 | 1 / 0 / 0 |
| lgg-verify-equal | 2 | 2 | 2 / 0 / 0 |
| lgg-verify-more | 3 | 2 | 2 / 1 / 0 |

実GitLabへの直接GETと公開APIを比較し、ページ境界・超過ページを検査する。x-next-page・x-total-pages・Linkの有無と空/非空を結果に残す。直接の次ページ内容を独立の判断根拠とし、確定可能なx-next-page/x-total-pagesとの一致も確認する（Link URLは追跡・出力しない）。GitLabの実バージョンおよび実際のヘッダー条件を記録し、GatewayからGitLabへのアクセス記録で追加判定取得が仕様どおり最大1回、追加取得が必要ない場合は行わないことを確認する。

自然に出現しないヘッダー欠落・追加取得失敗は、以下のモック結合テストで補完する。両実ASGIアプリ・WSS入口/relay・Workerのframe処理を使用し、GitLabだけを合成HTTP応答に置換する。short/full_final/full_next/probe_failedを区別し、実環境合格には読み替えない。

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests -p "test_repository_tree_integration_spec.py" -v
```

既存Tree単体仕様テストのページング検査も引き続き実施する。

### REPO-IT-SPEC-004 実GitLab空リポジトリ
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_1eba0878019db8669eec88aa6850ee60 -->

README初期化をせずコミットなしの専用プロジェクトを用意。PROJECT_ID/PROJECT_PATHをそのプロジェクトに設定する。GitLab直接結果のempty_repo=true、default_branch=nullを確認して、ref省略のroot Treeが200・commit_sha=null・entries=[]・has_next=false・next_page=null、Branch一覧が200空であること、明示的不在ref・非root・File取得が404共通エラー形式であることを検査する。

### REPO-IT-SPEC-005 同名Branch・Tagの実機挙動
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_22e48113ca6410d735c1442f070b0db2 -->

異なるコミットSHAの同名branch/tagを専用fixtureとして作る。両コミットでFILE_PATHのUTF-8内容を異ならせ、FILE_REFにはその同名refを設定する。直接のbranch/tag応答で両SHAが異なることを確認する。GitLab commit APIの同名ref解決を正解とし、公開TreeとFileの返却SHA・内容がそのSHAから直接取得した結果と一致することを検査する。Gatewayが独自優先順位を判定するための余計なAPI呼出しを行わないことはGateway側の実呼出し記録および既存単体テストでも確認する。

### REPO-IT-SPEC-006 実GitLab不在path・ref
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_b940a7596b8163fe0e8e7ba7a434048f -->

FILE_REFは実在コミットに解決でき、FILE_PATHはそのSHAで取得できる通常のUTF-8ファイルとする。rootに `lgg-verify-nonexistent` というnameが存在せず、同名refも存在しないことを直接GitLabで確認する。その後、該当の不在ディレクトリ・ファイルをディレクトリ指定・不存在refの公開Tree要求に対しすべて404共通エラーを検査する。GitLabのバージョンによる404/空一覧の差をGateway側の成功に読み替えない。

### REPO-IT-SPEC-007 既存変更系の契約回帰
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_fa5cda749eafe0866e5d6adf90ad80c3 -->

**実行時には実GitLabへの変更が発生する。通常の読み取り検証とは分離し、管理者から対象プロジェクト・操作ごとの許可を得た場合にだけ実行する。**

検証専用のprivateプロジェクトを新たに準備し、プロジェクトpathの末尾を `lgg-verify-` で始める。これは誤操作防止の検証fixture制約であって製品側の命名規則ではない。source/targetには `lgg-verify/` で始まる別々の非保護・非デフォルトbranchを事前作成し、source側に当該project固有のマーカーファイルを用意する。両branchへの既存open MRがないこと、書込み許可済みであることを確認。WRITE_RUN_IDは未使用の8〜48文字の英小文字・数字・ハイフンとする。

```powershell
# <検証用プロジェクトID> は実際の隔離fixture IDに置換する。
python validation/initial_integration/check_repository.py REPO-IT-SPEC-007 --confirm-authorized --confirm-write --confirm-project <検証用プロジェクトID>
```

プローブは明示ID一致、GitLab project namespace/visibility/命名条件、両branch条件、固有マーカーの公開/直接照合、未使用ファイル名と既存MR/Issueの確認を済ませてから、以下を1回ずつ行う。

1. File Create（POST）: 未存在の `lgg-verify-<run>.txt` のみ作成。200/result=created、GitLab新SHAの実ファイル内容を確認。
2. File Update（PUT）: 同じ試験専用ファイルのみ更新。200/result=updated、GitLab新SHAの実ファイル内容を確認。
3. Merge Request Create（POST）: 専用source/targetと固有titleで作成のみ。200、merge_request_id/url、実GitLab側のtitle・branch・ID・web_urlを照合。
4. Issue Create（POST）: 固有title/descriptionで作成。200、issue_id/url、実GitLab側のtitle・description・ID・web_urlを照合。

現行正本がGitLab idとiidのどちらかを限定していないため、同一の独立確認オブジェクトのidまたはiid及び厳密なweb_url一致を検査する。返却URLを辿らない。他の操作・MR merge・削除・force-push・再試行・自動後片付けは行わない。

成功・失敗・通信途絶いずれの場合も、作成済みの変更が残る可能性がある。途中失敗時はGitLab側で実際の結果を確認し、同run IDの再実行は禁止する。新しいfixtureまたはrunを用意して個別再検証する。専用fixtureの後片付けは管理者の別操作とし、検証コードは削除しない。実WSS経路と内部要求の相関を確認して最終判定する。

### REPO-IT-SPEC-008 実WSS全経路のエラー
<!-- hldocs:ref=doc-20261013-110000Z-LGG-API-TEST#sec_92f0cc3778944c85c8fa6de99bbdcb05 -->

専用検証環境で他クライアントからの要求を停止し、正常WorkerによるTree/Fileの成功と直接GitLab内容一致を確認する。最初の一時停止でWorkerを手動停止し、Public GatewayとPrivateを稼働させたままWSS切断を観測して `CONTINUE` と入力。Healthの200、Tree/Fileそれぞれの503 tunnel_unavailable・同一request_idを確認する。

期限超過は別の試行で、通常Workerを停止したままFW内の別端末/シェルで次を明示起動する。TUNNEL_TOKEN・WSS_URLは隔離環境専用、通常Workerと同じ検証用トークン・URLを使う。PROJECT_ID、CA_FILEも一致させる。

```powershell
python validation/initial_integration/timeout_peer.py --confirm-authorized
```

これは専用の実WSS相手であり、GitLabへの転送や応答送付・再接続は一切行わない。READYを確認してプローブ側の2回目の一時停止に `CONTINUE` と入力する。1件の対象Tree GETフレームを受領したpeerはheld_request_idだけを表示し、35秒間応答を返さず閉じる（READYから受領までの待機は最大60秒）。Public側の504 tunnel_timeout、30秒の初期期限に相当する待ち時間（検査下限29秒）、本文/ヘッダーのID一致を確認し、timeout_request_idとheld_request_idを突合する。正常経路は実Worker/実GitLab、期限超過経路は**実WSS、応答保留の模擬相手**と区別して記録する。通常Workerを同時稼働させない。終了後peerが閉じたことを確認して、必要に応じ通常Workerを手動再開し、正常Tree/Fileを再確認する。

## 4. 現在の状態

2026-12-25 JST: 8番号のプローブと実施手順を整備。REPO-IT-SPEC-003の補完モック結合テストも整備。実GitLab・実WSSへの通信やWrite試験の実行は未実施。模擬応答によるプローブ自体の動作確認は、本仕様の実環境合格とは別に管理する。

---

[README](../../README.md) > validation > initial_integration > Repository結合検証手順
