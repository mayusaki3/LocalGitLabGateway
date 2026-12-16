<!--
HLDocS:LLM-MANAGED
doc_id: doc-20261013-110000Z-LGG-API-TEST
lang: ja-JP
canonical_title: 初期APIテスト仕様
document_type: testspec
canonical_document: true
-->

[目次](../目次.md) > テスト仕様 > 初期APIテスト仕様

# 初期APIテスト仕様

## 1. 目的

本書は、LocalGitLabGateway の初期実装に対するテスト仕様を定義する。

対象は、Public Gateway Service、Private Bridge Agent、ChatGPT Operation Profile に関する初期 API とセキュリティ境界である。

## 2. テスト方針

- すべてのテストケースにテスト番号を付与する
- 実装前に期待動作を固定する
- 単体テストは対象モジュールのカバレッジ 100% を必須とする
- GitLab Personal Access Token が外部へ露出しないことを確認する
- request_id が Public Gateway Service から Private Bridge Agent まで維持されることを確認する
- 禁止操作が拒否されることを確認する

## 3. テスト対象

| 対象 | 内容 |
| --- | --- |
| Public Gateway Service | 公開API、認証、要求検証、監査ログ |
| Private Bridge Agent | 内部API、GitLab API変換、応答正規化 |
| Common | request_id、エラー応答、共通モデル |
| ChatGPT Operation Profile | 情報セット、禁止情報、allowlist |

## 4. Public Gateway Service 単体テスト

## 4.1 認証テスト

### UT-PG-AUTH-001 API Key あり
<!-- hldocs:sec_id=sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: API Key ありを検証する。
- 前提条件: 公開API用認証情報を設定し、他の認可条件が成立する。
- 入力／操作: GET /api/v1/projects に正しい公開API KeyをBearerで送り、下流成功応答をモック化する。
- 期待結果: HTTP 200。projectsとrequest_idを含む正常応答を返す。

### UT-PG-AUTH-002 API Key なし
<!-- hldocs:sec_id=sec_06d45ffd2bd835a9268fc9960d208c50 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: API Key なしを検証する。
- 前提条件: 公開API用認証情報を設定し、他の認可条件が成立する。
- 入力／操作: Authorizationを送らない。
- 期待結果: HTTP 401。内部API・GitLabに要求を転送しない。

### UT-PG-AUTH-003 不正 API Key
<!-- hldocs:sec_id=sec_2155ddb82c6bd1906ba1dc2b0dbc4782 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 不正 API Keyを検証する。
- 前提条件: 公開API用認証情報を設定し、他の認可条件が成立する。
- 入力／操作: 誤った公開API KeyをBearerで送る。
- 期待結果: HTTP 401。内部API・GitLabに要求を転送しない。

### UT-PG-AUTH-004 Authorization scheme 不正
<!-- hldocs:sec_id=sec_77f3ab04a8a56da1b211f81919e8d8b4 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: Authorization scheme 不正を検証する。
- 前提条件: 公開API用認証情報を設定し、他の認可条件が成立する。
- 入力／操作: Bearer以外のschemeを送る。
- 期待結果: HTTP 401。内部API・GitLabに要求を転送しない。


## 4.2 request_id テスト

### UT-PG-REQ-001 request_id 自動採番
<!-- hldocs:sec_id=sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->

- 概要: request_id 自動採番を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 公開APIを呼び出す。
- 期待結果: レスポンスに request_id を含む

### UT-PG-REQ-002 request_id 監査ログ出力
<!-- hldocs:sec_id=sec_f693a2fda373bc00273d47f6830452fa -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f693a2fda373bc00273d47f6830452fa -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->

- 概要: request_id 監査ログ出力を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 公開APIを呼び出して監査記録を確認する。
- 期待結果: 監査ログに request_id を含む

### UT-PG-REQ-003 Private Bridge Agent 転送
<!-- hldocs:sec_id=sec_7693dec469307625500ff1dbf4b56599 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: Private Bridge Agent 転送を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 公開APIから内部APIへ転送する。
- 期待結果: 内部要求に同一 request_id を含む


## 4.3 公開APIテスト

### UT-PG-API-001 Health API
<!-- hldocs:sec_id=sec_ca3f9a79913e2f06aae3903a94fad4c8 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ca3f9a79913e2f06aae3903a94fad4c8 -->

- 概要: Health APIを検証する。
- 前提条件: Public Gatewayプロセスが稼働している。
- 入力／操作: GET /health を呼び出す。
- 期待結果: HTTP 200。status=ok、request_idを返す。

### UT-PG-API-002 Project List API
<!-- hldocs:sec_id=sec_06e0b6204e144bc356c4ea26e9246d28 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06e0b6204e144bc356c4ea26e9246d28 -->

- 概要: Project List APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: GET /api/v1/projects を呼び出す。
- 期待結果: HTTP 200。request_idを含み、projects 配列を返す

### UT-PG-API-003 Branch List API
<!-- hldocs:sec_id=sec_7b8587f004d52dbc81ac716a9b22c3c1 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b8587f004d52dbc81ac716a9b22c3c1 -->

- 概要: Branch List APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: GET /api/v1/projects/{project_id}/repository/branches を呼び出す。
- 期待結果: HTTP 200。request_idを含み、branches 配列を返す

### UT-PG-API-004 File Get API
<!-- hldocs:sec_id=sec_4e9036beeeb2760701cdadae0f0a246a -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_4e9036beeeb2760701cdadae0f0a246a -->

- 概要: File Get APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: GET /api/v1/projects/{project_id}/repository/files/{file_path} を呼び出す。
- 期待結果: HTTP 200。request_id、file_path、ref、commit_sha、contentが一致し、branchフィールドを返さない。

### UT-PG-API-005 File Create API
<!-- hldocs:sec_id=sec_f620a3f29d77c5d7b10a590307bf6517 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f620a3f29d77c5d7b10a590307bf6517 -->

- 概要: File Create APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: POST /api/v1/projects/{project_id}/repository/files/{file_path}（branch、content、commit_message） を呼び出す。
- 期待結果: HTTP 200。request_idを含み、result=created を返す

### UT-PG-API-006 File Update API
<!-- hldocs:sec_id=sec_d61f4982626a262bbdb1f40e41f7459a -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_d61f4982626a262bbdb1f40e41f7459a -->

- 概要: File Update APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: PUT /api/v1/projects/{project_id}/repository/files/{file_path}（branch、content、commit_message） を呼び出す。
- 期待結果: HTTP 200。request_idを含み、result=updated を返す

### UT-PG-API-007 Merge Request Create API
<!-- hldocs:sec_id=sec_6d0c625873d58995d2f136ce4c62dabb -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6d0c625873d58995d2f136ce4c62dabb -->

- 概要: Merge Request Create APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: POST /api/v1/projects/{project_id}/merge-requests（source_branch、target_branch、title） を呼び出す。
- 期待結果: HTTP 200。request_idを含み、merge_request_id と url を返す

### UT-PG-API-008 Issue Create API
<!-- hldocs:sec_id=sec_10207ba68993cc01c9b4c8353ec28c62 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_10207ba68993cc01c9b4c8353ec28c62 -->

- 概要: Issue Create APIを検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: POST /api/v1/projects/{project_id}/issues（title、description） を呼び出す。
- 期待結果: HTTP 200。request_idを含み、issue_id と url を返す


## 4.4 禁止操作テスト

### UT-PG-DENY-001 branch delete 禁止
<!-- hldocs:sec_id=sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: branch delete 禁止を検証する。
- 前提条件: 有効な公開API認証で、禁止対象操作を模擬できる。実GitLabへ接続しない。
- 入力／操作: 禁止操作（branch delete）を要求する。
- 期待結果: 禁止操作を拒否しHTTP 403を返す。GitLabの禁止操作は実行されない。

### UT-PG-DENY-002 project delete 禁止
<!-- hldocs:sec_id=sec_b23273c0887812f0b501e143a647b29f -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: project delete 禁止を検証する。
- 前提条件: 有効な公開API認証で、禁止対象操作を模擬できる。実GitLabへ接続しない。
- 入力／操作: 禁止操作（project delete）を要求する。
- 期待結果: 禁止操作を拒否しHTTP 403を返す。GitLabの禁止操作は実行されない。

### UT-PG-DENY-003 force push 相当操作禁止
<!-- hldocs:sec_id=sec_1afd35fa632e55f25398702fd5cdc329 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: force push 相当操作禁止を検証する。
- 前提条件: 有効な公開API認証で、禁止対象操作を模擬できる。実GitLabへ接続しない。
- 入力／操作: 禁止操作（force push 相当操作）を要求する。
- 期待結果: 禁止操作を拒否しHTTP 403を返す。GitLabの禁止操作は実行されない。

### UT-PG-DENY-004 CI/CD variable read 禁止
<!-- hldocs:sec_id=sec_ba0f03bd4b3413272fa06ce77105f7f2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: CI/CD variable read 禁止を検証する。
- 前提条件: 有効な公開API認証で、禁止対象操作を模擬できる。実GitLabへ接続しない。
- 入力／操作: 禁止操作（CI/CD variable read）を要求する。
- 期待結果: 禁止操作を拒否しHTTP 403を返す。GitLabの禁止操作は実行されない。

### UT-PG-DENY-005 secret read 禁止
<!-- hldocs:sec_id=sec_ad8c00a645ef6f07ad16d47cfacb7d2f -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: secret read 禁止を検証する。
- 前提条件: 有効な公開API認証で、禁止対象操作を模擬できる。実GitLabへ接続しない。
- 入力／操作: 禁止操作（secret read）を要求する。
- 期待結果: 禁止操作を拒否しHTTP 403を返す。GitLabの禁止操作は実行されない。

### UT-PG-DENY-006 GitLab admin API 禁止
<!-- hldocs:sec_id=sec_0b62a32359f2868bf8f9675349159627 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: GitLab admin API 禁止を検証する。
- 前提条件: 有効な公開API認証で、禁止対象操作を模擬できる。実GitLabへ接続しない。
- 入力／操作: 禁止操作（GitLab admin API）を要求する。
- 期待結果: 禁止操作を拒否しHTTP 403を返す。GitLabの禁止操作は実行されない。


## 5. Private Bridge Agent 単体テスト

## 5.1 内部認証テスト

### UT-PB-AUTH-001 内部 API Key あり
<!-- hldocs:sec_id=sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 内部 API Key ありを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 正しい内部API Keyを設定する。
- 入力／操作: GET /internal/api/v1/projects に正しい内部API KeyをBearerで送り、GitLab成功応答をモック化する。
- 期待結果: HTTP 200。projectsとrequest_idを含む正常応答を返す。

### UT-PB-AUTH-002 内部 API Key なし
<!-- hldocs:sec_id=sec_f7014bdf7adca875943e96a8d624f7f9 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 内部 API Key なしを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 正しい内部API Keyを設定する。
- 入力／操作: Authorizationを送らない。
- 期待結果: HTTP 401。GitLabへの要求を実行しない。

### UT-PB-AUTH-003 不正内部 API Key
<!-- hldocs:sec_id=sec_957103babbd965b1419a49169e1907bd -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 不正内部 API Keyを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 正しい内部API Keyを設定する。
- 入力／操作: 異なる内部API KeyをBearerで送る。
- 期待結果: HTTP 401。GitLabへの要求を実行しない。


## 5.2 GitLab API Mapping テスト

### UT-PB-MAP-001 Project List mapping
<!-- hldocs:sec_id=sec_cd373fcd0c4cb3583620cc8acda081e2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_cd373fcd0c4cb3583620cc8acda081e2 -->

- 概要: Project List mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部Project一覧APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: `/api/v4/projects` へ変換する

### UT-PB-MAP-002 Branch List mapping
<!-- hldocs:sec_id=sec_58b4880b5ae54ddae83dec5ebfea14e8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_58b4880b5ae54ddae83dec5ebfea14e8 -->

- 概要: Branch List mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部Branch一覧APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: `/api/v4/projects/{project_id}/repository/branches` へ変換する

### UT-PB-MAP-003 File Get mapping
<!-- hldocs:sec_id=sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: File Get mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部File取得APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: GET /api/v4/projects/{project_id}/repository/files/{file_path}を使用し、refには解決済みcommit SHAを指定、file_pathはURL encodeされる。

### UT-PB-MAP-004 File Create mapping
<!-- hldocs:sec_id=sec_c0335e4d4441c4cecd5639c700977fa9 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_c0335e4d4441c4cecd5639c700977fa9 -->

- 概要: File Create mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部File作成APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: POST /api/v4/projects/{project_id}/repository/files/{file_path} に対応し、要求項目を維持する。

### UT-PB-MAP-005 File Update mapping
<!-- hldocs:sec_id=sec_4ec50ca99bb830bd80afd5f285027798 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_4ec50ca99bb830bd80afd5f285027798 -->

- 概要: File Update mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部File更新APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: PUT /api/v4/projects/{project_id}/repository/files/{file_path} に対応し、要求項目を維持する。

### UT-PB-MAP-006 Merge Request mapping
<!-- hldocs:sec_id=sec_feff4e26abde2f5bbfffba46e642ecd7 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_feff4e26abde2f5bbfffba46e642ecd7 -->

- 概要: Merge Request mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部Merge Request作成APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: POST /api/v4/projects/{project_id}/merge_requests に対応し、要求項目を維持する。

### UT-PB-MAP-007 Issue Create mapping
<!-- hldocs:sec_id=sec_497989f50699250fb3ea143615b9e693 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_497989f50699250fb3ea143615b9e693 -->

- 概要: Issue Create mappingを検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 対象プロジェクトと必要なref、branch、ファイルまたは作成用データを用意する。
- 入力／操作: 対応する内部Issue作成APIを呼び出し、GitLabに発行した要求を観測する。
- 期待結果: POST /api/v4/projects/{project_id}/issues に対応し、要求項目を維持する。


## 5.3 機密情報非露出テスト

### UT-PB-SEC-001 GitLab Token レスポンス非露出
<!-- hldocs:sec_id=sec_7aaa03d812b8c71983fd2640dc48ad75 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7aaa03d812b8c71983fd2640dc48ad75 -->

- 概要: GitLab Token レスポンス非露出を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 ダミーのGitLabトークン、ファイル内容および機密値を用意する。
- 入力／操作: GitLab応答にダミートークンが含まれる場合の内部応答を確認する。
- 期待結果: レスポンスに GitLab Token を含めない

### UT-PB-SEC-002 GitLab Token ログ非露出
<!-- hldocs:sec_id=sec_77bdaa61f23e243ba9aa8774d56baed8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_77bdaa61f23e243ba9aa8774d56baed8 -->

- 概要: GitLab Token ログ非露出を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 ダミーのGitLabトークン、ファイル内容および機密値を用意する。
- 入力／操作: 成功・失敗時の診断ログを確認する。
- 期待結果: ログに GitLab Token を含めない

### UT-PB-SEC-003 ファイル内容ログ非露出
<!-- hldocs:sec_id=sec_ee0805808c32d30b5d646db53746810a -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_77bdaa61f23e243ba9aa8774d56baed8 -->

- 概要: ファイル内容ログ非露出を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 ダミーのGitLabトークン、ファイル内容および機密値を用意する。
- 入力／操作: File更新後の診断ログを確認する。
- 期待結果: 更新対象ファイル内容をログに含めない

### UT-PB-SEC-004 GitLab 詳細エラー最小化
<!-- hldocs:sec_id=sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7aaa03d812b8c71983fd2640dc48ad75 -->

- 概要: GitLab 詳細エラー最小化を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 ダミーのGitLabトークン、ファイル内容および機密値を用意する。
- 入力／操作: 秘密情報や不要な詳細を含むGitLab異常応答を返す。
- 期待結果: 必要最小限のエラーのみ返す


## 6. Common 単体テスト

### UT-COM-REQ-001 request_id 生成
<!-- hldocs:sec_id=sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: request_id 生成を検証する。
- 前提条件: 新規公開要求を処理する。
- 入力／操作: 要求識別子を発行する。
- 期待結果: `req_` prefix の ID を生成する

### UT-COM-ERR-001 共通エラー形式
<!-- hldocs:sec_id=sec_6caff375acf7531801a45ad0c112bf6c -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6caff375acf7531801a45ad0c112bf6c -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_6caff375acf7531801a45ad0c112bf6c -->

- 概要: 共通エラー形式を検証する。
- 前提条件: 異常応答を生成する条件を用意する。
- 入力／操作: 共通エラー応答を生成する。
- 期待結果: request_id、error.code、error.messageを含むJSON応答を返す。

### UT-COM-LOG-001 構造化ログ
<!-- hldocs:sec_id=sec_579eaa1b4cda838e088bf303057e061c -->
<!-- hldocs:ref=doc-20260513-000003Z-LGG-REQ#sec_579eaa1b4cda838e088bf303057e061c -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f693a2fda373bc00273d47f6830452fa -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_77bdaa61f23e243ba9aa8774d56baed8 -->

- 概要: 構造化ログを検証する。
- 前提条件: 診断ログ出力を有効にする。
- 入力／操作: API要求を処理し診断ログを観測する。
- 期待結果: JSON 形式でログ出力する


## 7. 結合テスト

## 7.1 Public Gateway Service から Private Bridge Agent

### IT-PG-PB-001 独立したHealth API
<!-- hldocs:sec_id=sec_7af093fb83088e9e13d6e7a1616e88d4 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ca3f9a79913e2f06aae3903a94fad4c8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7af093fb83088e9e13d6e7a1616e88d4 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 独立したHealth APIを検証する。
- 前提条件: 両サービスが稼働しており、WSS未接続の状態も用意する。
- 入力／操作: 公開HealthおよびFW内の内部Healthを個別に取得する。
- 期待結果: 公開 /health はWSS未接続でも稼働状態を返す。内部 /internal/health はFW内で取得できる。公開HealthのみでGitLab操作可能と判定しない。

### IT-PG-PB-002 Project List 中継
<!-- hldocs:sec_id=sec_f9d1ba902a4b4b4b78b0f2fab43d26ed -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06e0b6204e144bc356c4ea26e9246d28 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_cd373fcd0c4cb3583620cc8acda081e2 -->

- 概要: Project List 中継を検証する。
- 前提条件: 公開・内部サービスを起動し、WSS中継を有効化する。接続許可済みのテスト環境を使用する。
- 入力／操作: Project一覧を公開API経由で取得する。
- 期待結果: projects 配列を返す

### IT-PG-PB-003 request_id 維持
<!-- hldocs:sec_id=sec_a4a5db3b770f4b4435f030d720673534 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: request_id 維持を検証する。
- 前提条件: 公開・内部サービスを起動し、WSS中継を有効化する。接続許可済みのテスト環境を使用する。
- 入力／操作: 要求・内部応答・公開応答のrequest_idを観測する。
- 期待結果: Public Gateway Service と Private Bridge Agent で同一 request_id を記録する

### IT-PG-PB-004 内部認証失敗
<!-- hldocs:sec_id=sec_3e0194c0832b73d5a4eb502207a1ebe3 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6caff375acf7531801a45ad0c112bf6c -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 内部認証失敗を検証する。
- 前提条件: 公開・内部サービスを起動し、WSS中継を有効化する。接続許可済みのテスト環境を使用する。
- 入力／操作: 誤った内部API Keyで中継を行う。
- 期待結果: 内部認証はHTTP 401で失敗しGitLabへ転送しない。公開側は成功扱いせず、安全な共通エラー形式に正規化する（公開側個別コードの確定は別途）。


## 7.2 Private Bridge Agent から Managed GitLab

### IT-PB-GL-001 GitLab 接続確認
<!-- hldocs:sec_id=sec_71bd15755b9a69279eb7bc2feec9aac8 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_71bd15755b9a69279eb7bc2feec9aac8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_71bd15755b9a69279eb7bc2feec9aac8 -->

- 概要: GitLab 接続確認を検証する。
- 前提条件: 隔離された実GitLabテストプロジェクトと有効な内部接続を用意する。
- 入力／操作: GitLabへの疎通を確認する。
- 期待結果: Managed GitLab API へ接続できる

### IT-PB-GL-002 Project List 実行
<!-- hldocs:sec_id=sec_7808c478e4e1ecfec865b753770ccf9d -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_cd373fcd0c4cb3583620cc8acda081e2 -->

- 概要: Project List 実行を検証する。
- 前提条件: 隔離された実GitLabテストプロジェクトと有効な内部接続を用意する。
- 入力／操作: 内部Project一覧を実行する。
- 期待結果: GitLab project 一覧を取得できる

### IT-PB-GL-003 File Get 実行
<!-- hldocs:sec_id=sec_56db190dad091e98ecfa37d093855471 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: File Get 実行を検証する。
- 前提条件: 隔離された実GitLabテストプロジェクトと有効な内部接続を用意する。
- 入力／操作: 内部File取得を実行する。
- 期待結果: 対象ファイルのcontent、file_path、refと実際の内容に対応するcommit_shaを返す。

### IT-PB-GL-004 GitLab 認証失敗
<!-- hldocs:sec_id=sec_be2a37dd83821ac4d4617f45f655a034 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: GitLab 認証失敗を検証する。
- 前提条件: 隔離された実GitLabテストプロジェクトと有効な内部接続を用意する。
- 入力／操作: 誤ったGitLab認証情報を用いて非破壊操作を要求する。
- 期待結果: 認証失敗を成功扱いせず、安全な共通エラー形式に正規化し、トークン・詳細機密情報を返さない。


## 8. ChatGPT Operation Profile テスト

### UT-PROFILE-001 必須項目存在
<!-- hldocs:sec_id=sec_bfa07f862b791f172f90218677608ddf -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_bfa07f862b791f172f90218677608ddf -->
<!-- hldocs:ref=doc-20260513-000003Z-LGG-REQ#sec_bfa07f862b791f172f90218677608ddf -->

- 概要: 必須項目存在を検証する。
- 前提条件: 生成済みOperation Profileを入力する。
- 入力／操作: 公開接続情報、認証情報、利用可能API・許可操作を確認する。
- 期待結果: base_url, api_key, allowed_operations を含む

### UT-PROFILE-002 GitLab Token 非含有
<!-- hldocs:sec_id=sec_82c3fd48fb58ccb0ccf13d561907ebff -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_82c3fd48fb58ccb0ccf13d561907ebff -->

- 概要: GitLab Token 非含有を検証する。
- 前提条件: 生成済みOperation Profileを入力する。
- 入力／操作: GitLab PATの有無を確認する。
- 期待結果: GitLab Personal Access Token を含まない

### UT-PROFILE-003 VPN秘密鍵非含有
<!-- hldocs:sec_id=sec_ef18ea54d69f24f3518128c800fa2f83 -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_ef18ea54d69f24f3518128c800fa2f83 -->

- 概要: VPN秘密鍵非含有を検証する。
- 前提条件: 生成済みOperation Profileを入力する。
- 入力／操作: VPN秘密鍵・WireGuard private keyの有無を確認する。
- 期待結果: WireGuard private key を含まない

### UT-PROFILE-004 禁止操作明示
<!-- hldocs:sec_id=sec_4d2a591372b2c543b72b8ef932f68f99 -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_4d2a591372b2c543b72b8ef932f68f99 -->

- 概要: 禁止操作明示を検証する。
- 前提条件: 生成済みOperation Profileを入力する。
- 入力／操作: 禁止操作の記載を確認する。
- 期待結果: forbidden operations を含む

### UT-PROFILE-005 allowlist 明示
<!-- hldocs:sec_id=sec_fce82acfd73fdf7fc2d34ff1ab4359f2 -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_bfa07f862b791f172f90218677608ddf -->

- 概要: allowlist 明示を検証する。
- 前提条件: 生成済みOperation Profileを入力する。
- 入力／操作: プロジェクト・ファイル制限の指定可否を確認する。
- 期待結果: allowed_projects, allowed_paths を定義できる


## 9. カバレッジ基準

単体テストでは、以下の対象についてカバレッジ 100% を必須とする。実装上の分岐など、仕様検証だけで不足するカバレッジは実装依存（IMPL）の番号付きケースを別途追加する。

- Public Gateway Service の認証処理
- Public Gateway Service の要求検証処理
- Private Bridge Agent の GitLab API mapping 処理
- 共通エラー応答処理
- request_id 生成処理
- 機密情報マスク処理

## 10. 決定事項

- 初期テストでは破壊的操作を実行しない
- 禁止操作はモックまたはルーティング不在により検証する
- GitLab API は単体テストではモック化する
- 実 GitLab 接続は結合テストでのみ実施する
- 実トークンをテストログへ出力しない

## 11. API 契約整合テスト（2026-10-13 確定方針）

本節は既存テスト番号を維持した追加テストである。実装に先立って期待動作を定義する。

### 11.1 公開・内部 API パス

#### UT-PG-PATH-001 公開 Project List パス
<!-- hldocs:sec_id=sec_e17aefea31f22599474da88c61eab86f -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->

- 概要: 公開 Project List パスを検証する。
- 前提条件: 公開APIの登録ルートを対象とし、必要に応じ認証済みのモック要求を用いる。
- 入力／操作: GET /api/v1/projectsを検査する。
- 期待結果: 指定メソッドと正規ルートが登録される。

#### UT-PG-PATH-002 公開 Branch List パス
<!-- hldocs:sec_id=sec_d3def17299d7dbcd1cf6ce03ea56958f -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->

- 概要: 公開 Branch List パスを検証する。
- 前提条件: 公開APIの登録ルートを対象とし、必要に応じ認証済みのモック要求を用いる。
- 入力／操作: GET /api/v1/projects/{project_id}/repository/branchesを検査する。
- 期待結果: 指定メソッドと正規ルートが登録される。

#### UT-PG-PATH-003 公開 File Get パス
<!-- hldocs:sec_id=sec_cf282336ad11feb25d17372488935af9 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->

- 概要: 公開 File Get パスを検証する。
- 前提条件: 公開APIの登録ルートを対象とし、必要に応じ認証済みのモック要求を用いる。
- 入力／操作: GET /api/v1/projects/{project_id}/repository/files/{file_path}を検査する。
- 期待結果: 指定メソッドと正規ルートが登録される。

#### UT-PG-PATH-004 公開 File Create/Update パス
<!-- hldocs:sec_id=sec_9921117a9f6d911049402fe81105d730 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->

- 概要: 公開 File Create/Update パスを検証する。
- 前提条件: 公開APIの登録ルートを対象とし、必要に応じ認証済みのモック要求を用いる。
- 入力／操作: POST/PUT /api/v1/projects/{project_id}/repository/files/{file_path}を検査する。
- 期待結果: 指定メソッドと正規ルートが登録される。

#### UT-PG-PATH-005 公開 MR/Issue 作成パス
<!-- hldocs:sec_id=sec_d3b95e54eaa976e1a475bfb70a053016 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->

- 概要: 公開 MR/Issue 作成パスを検証する。
- 前提条件: 公開APIの登録ルートを対象とし、必要に応じ認証済みのモック要求を用いる。
- 入力／操作: POST /api/v1/projects/{project_id}/merge-requestsおよび/issuesを検査する。
- 期待結果: 指定メソッドと正規ルートが登録される。

#### UT-PB-PATH-001 内部 API パス
<!-- hldocs:sec_id=sec_499b7d0bd29ae254fef82e2503d6154c -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_499b7d0bd29ae254fef82e2503d6154c -->

- 概要: 内部 API パスを検証する。
- 前提条件: 内部APIの登録ルートを対象とする。
- 入力／操作: GET /internal/health、GET /internal/api/v1/projects、およびproject_id配下のrepository/branches、repository/tree、repository/files（GET/POST/PUT）、merge-requests・issues（POST）を検査する。
- 期待結果: 内部API仕様の指定メソッドと正規ルートが登録される。


### 11.2 Bearer 認証

#### UT-PG-AUTH-005 公開 Bearer 認証成功
<!-- hldocs:sec_id=sec_d1d1450613af8243e761a7c77451bacc -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 公開 Bearer 認証成功を検証する。
- 前提条件: 公開API用認証情報を設定し、他の認可条件が成立する。
- 入力／操作: GET /api/v1/projects に正しい公開API KeyをBearerで送り、下流成功応答をモック化する。
- 期待結果: HTTP 200。projectsとrequest_idを含む正常応答を返す。

#### UT-PG-AUTH-006 公開独自ヘッダー単独
<!-- hldocs:sec_id=sec_91c95391a3ca6053585d6613f62365ca -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 公開独自ヘッダー単独を検証する。
- 前提条件: 公開API用認証情報を設定し、他の認可条件が成立する。
- 入力／操作: X-API-Keyだけを送る。
- 期待結果: HTTP 401。内部API・GitLabに要求を転送しない。

#### UT-PB-AUTH-004 内部 Bearer 認証成功
<!-- hldocs:sec_id=sec_83c89060afe18435db64215b88610563 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 内部 Bearer 認証成功を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 正しい内部API Keyを設定する。
- 入力／操作: GET /internal/api/v1/projects に正しい内部API KeyをBearerで送り、GitLab成功応答をモック化する。
- 期待結果: HTTP 200。projectsとrequest_idを含む正常応答を返す。

#### UT-PB-AUTH-005 内部独自ヘッダー単独
<!-- hldocs:sec_id=sec_ff01f568c6e7ae7173b01d5c63985cf7 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 内部独自ヘッダー単独を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 正しい内部API Keyを設定する。
- 入力／操作: X-Internal-API-Keyだけを送る。
- 期待結果: HTTP 401。GitLabへの要求を実行しない。

#### UT-PB-AUTH-006 内部 Authorization scheme 不正
<!-- hldocs:sec_id=sec_59f01b9672e3f04ee451bdc49a161c97 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: 内部 Authorization scheme 不正を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 正しい内部API Keyを設定する。
- 入力／操作: Bearer以外のschemeを送る。
- 期待結果: HTTP 401。GitLabへの要求を実行しない。


### 11.3 正規化レスポンス

#### UT-PG-RESP-001 Project List 正規化
<!-- hldocs:sec_id=sec_0fca13384a21e4d6e68a31d1defcf4e8 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06e0b6204e144bc356c4ea26e9246d28 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->

- 概要: Project List 正規化を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: Project一覧を呼び出す。
- 期待結果: トップレベルに `request_id` と `projects` が存在する

#### UT-PG-RESP-002 内部ラッパー非露出
<!-- hldocs:sec_id=sec_cd855d56731e458cd08ce930a3a34d12 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06e0b6204e144bc356c4ea26e9246d28 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_cd855d56731e458cd08ce930a3a34d12 -->

- 概要: 内部ラッパー非露出を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 内部応答を中継する。
- 期待結果: 公開レスポンスに `private_bridge` フィールドが存在しない

#### UT-PG-RESP-003 エラー形式
<!-- hldocs:sec_id=sec_4ac16817287cbd27e13f70252d38fba2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6caff375acf7531801a45ad0c112bf6c -->

- 概要: エラー形式を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 入力不正または下流失敗を発生させる。
- 期待結果: 異常応答に `request_id` と `error.code` / `error.message` が存在する

#### UT-PB-RESP-001 内部 Project List 正規化
<!-- hldocs:sec_id=sec_571751ea562dfba1f869a480d2bf9ec4 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_cd373fcd0c4cb3583620cc8acda081e2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->

- 概要: 内部 Project List 正規化を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。
- 入力／操作: GitLab Project一覧を内部応答へ正規化する。
- 期待結果: トップレベルに `request_id` と `projects` が存在する


### 11.4 request_id の一貫性

#### UT-PG-REQ-004 正常応答の ID 一致
<!-- hldocs:sec_id=sec_1a1e7a3bf16cd99cf9950de03a2bc6bc -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: 正常応答の ID 一致を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 内部APIが成功する要求を実行する。
- 期待結果: Public 発行 ID が内部要求・内部応答・公開応答で一致する

#### UT-PG-REQ-005 エラー応答の ID 一致
<!-- hldocs:sec_id=sec_50525f2c1c916026821eaa8a56446f7c -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: エラー応答の ID 一致を検証する。
- 前提条件: 認証・接続許可・操作許可が成立し、対象操作の下流応答をモック化する。
- 入力／操作: 内部APIが失敗する要求を実行する。
- 期待結果: 内部処理失敗時も公開応答に同一 ID が含まれる

#### UT-PB-REQ-001 Private Bridge の ID 維持
<!-- hldocs:sec_id=sec_0729f053f318bdccb98d37a6cc141cbe -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: Private Bridge の ID 維持を検証する。
- 前提条件: FW内の内部APIで、GitLab応答をモック化する。 有効な内部要求IDを指定する。
- 入力／操作: 内部API要求を処理して正常・異常応答を観測する。
- 期待結果: 内部要求の ID を別IDに置き換えない

#### IT-PG-PB-005 監査ログの ID 一致
<!-- hldocs:sec_id=sec_a75b40f33d0a71a01f515275cef9f0c0 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f693a2fda373bc00273d47f6830452fa -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_77bdaa61f23e243ba9aa8774d56baed8 -->

- 概要: 監査ログの ID 一致を検証する。
- 前提条件: 公開・内部サービスを起動し、WSS中継を有効化する。接続許可済みのテスト環境を使用する。
- 入力／操作: 両サービスの監査・診断記録を照合する。
- 期待結果: Public監査記録・Private診断ログのrequest_idが一致する。


### 11.5 留保事項

- request_idのトンネル内形式と対応付けはWSS詳細設計に従う。内部APIへの直接アクセス時の個別ID扱いで未確定の事項は別途設計する。Branch/Fileの旧APIパスは互換維持しない。
- 上記ケースはテスト仕様であり、実行済み・合格を意味しない。
- カバレッジ100%の合格条件は本書のカバレッジ基準に従う。

## 12. オンデマンド Reverse WebSocket テスト

検証順序は (1) FW内の検証用 Public Gateway、(2) FW内から外部 Ubuntu Server 上の本番 Public Gateway、(3) ChatGPT から本番 Public Gateway とする。次段階への移行は前段階の必須項目合格後に限る。

### UT-TUN-001 初期停止状態
<!-- hldocs:sec_id=sec_f2992cb0034aef83c722c22881a31cee -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: 初期停止状態を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: 初期状態で管理者操作なしに待機する。
- 期待結果: ChatGPT 利用前はトンネル接続を開始しない

### UT-TUN-002 手動有効化
<!-- hldocs:sec_id=sec_9dc8725ca093dffb10e06c4c6de8d267 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: 手動有効化を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: FW内で有効化する。
- 期待結果: FW内で有効化したときだけ外部WSS接続を開始する

### UT-TUN-003 手動無効化
<!-- hldocs:sec_id=sec_133fadafe8486bb7ad39269eb16f0e44 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: 手動無効化を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: 接続中に無効化する。
- 期待結果: 利用終了時にトンネルを閉じ、再接続しない

### UT-TUN-004 有効中の異常切断
<!-- hldocs:sec_id=sec_539e1d09780a9173b00098291e9ced16 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: 有効中の異常切断を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: 有効化中にWSSを異常切断する。
- 期待結果: 有効状態に限って再接続を試行する

### UT-TUN-005 未接続時のAPI
<!-- hldocs:sec_id=sec_5d0500d0bb0c85750778fbdf979731e7 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 未接続時のAPIを検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: トンネル未接続でGitLab操作を要求する。
- 期待結果: HTTP 503、error.code=tunnel_unavailable、request_idを返す。GitLab操作を実行しない。

### UT-TUN-006 トンネル認証失敗
<!-- hldocs:sec_id=sec_8f835edd0b5897a61250e8593458bb99 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_8f835edd0b5897a61250e8593458bb99 -->

- 概要: トンネル認証失敗を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: 不正なトンネル資格情報で接続する。
- 期待結果: 不正なエージェント接続を拒否する

### UT-TUN-007 request_id維持
<!-- hldocs:sec_id=sec_d4cafa75711eb50761163f566bacfa44 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: request_id維持を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: WSS要求と応答を中継する。
- 期待結果: WSS経由の要求と応答で同じIDを維持する

### UT-TUN-008 要求タイムアウト
<!-- hldocs:sec_id=sec_76e05344d92abb9dedcc713c638626f4 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 要求タイムアウトを検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: 応答を期限内に返さず、期限終了後に遅延応答を送る。
- 期待結果: 初期要求期限30秒の超過でHTTP 504、error.code=tunnel_timeout、同一request_idを返す。保留要求を終了し、遅延応答を別要求に対応付けない。

### UT-TUN-009 無効化と要求の競合
<!-- hldocs:sec_id=sec_187f65a93ba2e455ffb590b06f15d3db -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: 無効化と要求の競合を検証する。
- 前提条件: WSSライフサイクル・トンネル相手をモックできる。
- 入力／操作: 無効化完了後に新規GitLab操作を要求する。
- 期待結果: 無効化後の新規GitLab操作を開始しない

### IT-TUN-001 FW内Gateway接続
<!-- hldocs:sec_id=sec_e8cd0d658c9a500ad8525c5746a93e65 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_e8cd0d658c9a500ad8525c5746a93e65 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: FW内Gateway接続を検証する。
- 前提条件: FW内の検証用GatewayとテストGitLabを準備する。
- 入力／操作: WSSを有効化し許可済み非破壊操作を公開APIで実行する。
- 期待結果: 検証用GatewayからPrivate Bridgeを経由して許可操作が成功する

### IT-TUN-002 FW内から本番Gateway
<!-- hldocs:sec_id=sec_9223eb565d121c8a5d4d4ac73be2f943 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_e8cd0d658c9a500ad8525c5746a93e65 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_9223eb565d121c8a5d4d4ac73be2f943 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_8f835edd0b5897a61250e8593458bb99 -->

- 概要: FW内から本番Gatewayを検証する。
- 前提条件: FW内の検証が合格し外部本番Gatewayの検証環境が利用できる。
- 入力／操作: FW内クライアントから外部公開HTTPSを呼ぶ。
- 期待結果: FW内クライアントから本番HTTPS APIを呼び出し、WSS経由で応答を得る

### IT-TUN-003 外部ChatGPT接続
<!-- hldocs:sec_id=sec_82c1a95aa041b83930a5a121ed5d012a -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_e8cd0d658c9a500ad8525c5746a93e65 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_9223eb565d121c8a5d4d4ac73be2f943 -->

- 概要: 外部ChatGPT接続を検証する。
- 前提条件: FW内から本番Gatewayへの検証が合格済みである。
- 入力／操作: ChatGPTから許可された公開APIを呼ぶ。
- 期待結果: 内部検証合格後にChatGPTから同じ公開APIを呼び出せる

### IT-TUN-004 トンネル停止時の本番API
<!-- hldocs:sec_id=sec_0be4cac830f023c1c0d85305b14e7284 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ca3f9a79913e2f06aae3903a94fad4c8 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: トンネル停止時の本番APIを検証する。
- 前提条件: 本番と同じ構成のGatewayが稼働しWSSが無効である。
- 入力／操作: 公開HealthとGitLab取得操作を要求する。
- 期待結果: Healthは応答する。GitLab操作はHTTP 503、error.code=tunnel_unavailableで拒否される。

### IT-TUN-005 FW内着信ポート不要
<!-- hldocs:sec_id=sec_6b0694cfffbf93452e187d79f0388507 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_8f835edd0b5897a61250e8593458bb99 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_6b0694cfffbf93452e187d79f0388507 -->

- 概要: FW内着信ポート不要を検証する。
- 前提条件: FW内からの外向きWSS通信のみ許可し、外部からのFW内着信を許可しない。
- 入力／操作: FW内からWSS接続を確立する。
- 期待結果: 外部からFW内への新規着信許可なしでトンネルを確立できる


WSSの確定済み初期プロトコル、認証方式、ステータスコード、要求期限に従う。実環境テストの結果は未記録であり、合格を意味しない。


## 13. Phase 1 API拡張テスト

新規ケースは `<TARGET>-<LEVEL>-SPEC-<NNN>` をラベルとする。既存ケースのラベルは維持する。個別記載がない限り単体テストではGitLab、内部API、WSS相手をモック化し、実GitLab結合テストは隔離した検証用プロジェクトを用いる。詳細設計待ちのケースは契約上確定した基本要件の検証観点のみを保持し、未決事項を期待値として固定しない。実機未検証条件の合格はモック試験だけで宣言しない。

### 13.1 Private Bridge Repository Tree単体テスト

#### TREE-PB-UT-SPEC-001 省略時既定値
<!-- hldocs:sec_id=sec_05e0adbf9719f9f163a64b63c45dd954 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_05e0adbf9719f9f163a64b63c45dd954 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 省略時既定値を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: ref、path、page、per_pageをすべて省略する。
- 期待結果: 実際のデフォルトブランチのSHAを解決し、ルート、page=1、per_page=20で取得。応答のpathは空文字、page=1、per_page=20。

#### TREE-PB-UT-SPEC-002 空文字path
<!-- hldocs:sec_id=sec_964a1c575b6556c053ed1d6958e3e022 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_05e0adbf9719f9f163a64b63c45dd954 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 空文字pathを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: pathを空文字で明示する。
- 期待結果: ルートディレクトリ直下を取得し、pathは空文字。

#### TREE-PB-UT-SPEC-003 ディレクトリ指定・非再帰
<!-- hldocs:sec_id=sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: ディレクトリ指定・非再帰を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: docsを指定し、直下要素と深い階層を持つGitLabを模擬する。
- 期待結果: docs直下だけを取得。再帰要求・下位ディレクトリ追加取得を行わない。

#### TREE-PB-UT-SPEC-004 Branch ref解決
<!-- hldocs:sec_id=sec_710ab8e81f1f890e3796f1959fc6c837 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: Branch ref解決を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: branch名をref指定し、GitLabの解決結果をSHA Sとする。
- 期待結果: GitLabで解決し、Treeをref=Sで取得、commit_sha=Sを返す。

#### TREE-PB-UT-SPEC-005 Tag ref解決
<!-- hldocs:sec_id=sec_9b2efe0f17bc58a6a62d81015f5deda2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: Tag ref解決を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: tag名をref指定し、GitLabの解決結果をSHA Sとする。
- 期待結果: GitLabで解決し、Treeをref=Sで取得、commit_sha=Sを返す。

#### TREE-PB-UT-SPEC-006 Commit SHA ref指定
<!-- hldocs:sec_id=sec_3a2d6318a993dd9cf4017e8c1c3c9c93 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: Commit SHA ref指定を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 有効なcommit SHA Sをrefに指定する。
- 期待結果: 対象SでTreeを取得し、commit_sha=Sを返す。

#### TREE-PB-UT-SPEC-007 同名Branch・Tag
<!-- hldocs:sec_id=sec_a17cc17cf8ba8fb999630b87c4ff8459 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: 同名Branch・Tagを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 同名branch/tagが存在し、GitLabがSHA Tを選択するようモックする。
- 期待結果: GitLabの選択したTを使用。Gateway独自の優先順位や同名判定用追加API呼び出しはない。

#### TREE-PB-UT-SPEC-008 ref不在
<!-- hldocs:sec_id=sec_dfb3b18eee1f793b47688a91b7287ca0 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: ref不在を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: GitLabで存在しないrefの解決を試みる。
- 期待結果: HTTP 404。正常な空一覧に変換しない。

#### TREE-PB-UT-SPEC-009 指定コミット消失
<!-- hldocs:sec_id=sec_989eaf6151b45bf76ba614d5161c1fac -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: 指定コミット消失を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 存在したSHA Sで後続ページを要求し、GitLabが対象消失と応答する。
- 期待結果: HTTP 404。現在のデフォルトブランチ等へ切り替えない。

#### TREE-PB-UT-SPEC-010 ディレクトリ不在
<!-- hldocs:sec_id=sec_a3ca3d55f7e98279090a0ecad5b00832 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: ディレクトリ不在を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 存在するコミット内で存在しないディレクトリを指定する。
- 期待結果: HTTP 404。空一覧成功に変換しない。

#### TREE-PB-UT-SPEC-011 ファイルをpathに指定
<!-- hldocs:sec_id=sec_c2c02fc1d531f9aeb539dbdfb74dc118 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: ファイルをpathに指定を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 存在する通常ファイルをディレクトリpathとして指定する。
- 期待結果: HTTP 404。

#### TREE-PB-UT-SPEC-012 page下限
<!-- hldocs:sec_id=sec_f205f035c6594447b4c2be9d3aa78d67 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_05e0adbf9719f9f163a64b63c45dd954 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: page下限を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: page=0、負数をそれぞれ指定する。
- 期待結果: いずれもHTTP 400。Tree取得を実行しない。

#### TREE-PB-UT-SPEC-013 per_page範囲外
<!-- hldocs:sec_id=sec_349155962df1204f625f5c698bc69fd4 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_05e0adbf9719f9f163a64b63c45dd954 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: per_page範囲外を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: per_page=0、負数、101をそれぞれ指定する。
- 期待結果: いずれもHTTP 400。Tree取得を実行しない。

#### TREE-PB-UT-SPEC-014 整数不正
<!-- hldocs:sec_id=sec_f5188805d701e811e33b774015246e4b -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: 整数不正を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: pageまたはper_pageに非整数文字列・小数をそれぞれ指定する。
- 期待結果: いずれもHTTP 400。

#### TREE-PB-UT-SPEC-015 有効範囲境界
<!-- hldocs:sec_id=sec_d14a5356f1d70d825d547cf6a9392bab -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_05e0adbf9719f9f163a64b63c45dd954 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 有効範囲境界を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: page=1、per_page=1および100をそれぞれ指定する。
- 期待結果: 指定値がGitLab取得に反映され、正常応答の件数はper_page以下となる。

#### TREE-PB-UT-SPEC-016 返却順序・項目保持
<!-- hldocs:sec_id=sec_cffc0dead0e4b9adad5c17c8b29dcabd -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 返却順序・項目保持を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: GitLabが非ソート順で要素を返し、追加情報を含める。
- 期待結果: 順番はGitLabと一致。entriesの各要素はid,name,path,type,modeのみで値が一致。全件取得・独自ソートなし。

#### TREE-PB-UT-SPEC-017 未知種別・特殊要素
<!-- hldocs:sec_id=sec_e0a1741d90890009c2a665462eba561b -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 未知種別・特殊要素を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 通常ファイル、ディレクトリ、シンボリックリンク、サブモジュールおよび未知type/modeを含む応答を返す。
- 期待結果: 値をそのまま保持。リンク先・サブモジュール内部・内容・サイズの追加取得を行わない。

#### TREE-PB-UT-SPEC-018 明示的次ページあり
<!-- hldocs:sec_id=sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 明示的次ページありを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 信頼できるGitLabページング情報で次ページありを返す。
- 期待結果: has_next=true,next_page=page+1。判定用追加Tree取得なし。

#### TREE-PB-UT-SPEC-019 明示的次ページなし
<!-- hldocs:sec_id=sec_f23ce533cb7413239e51a632047c306e -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 明示的次ページなしを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 件数がper_pageと等しくても信頼できるページング情報が次ページなしを示す。
- 期待結果: has_next=false,next_page=null。判定用追加Tree取得なし。

#### TREE-PB-UT-SPEC-020 ページ情報不確定・短いページ
<!-- hldocs:sec_id=sec_4f1c0784812be33170a2005a98f5dfcd -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->

- 概要: ページ情報不確定・短いページを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 次ページを判定できる情報がなく、0件以上per_page未満の件数を返す。
- 期待結果: has_next=false,next_page=null。判定用追加Tree取得なし。

#### TREE-PB-UT-SPEC-021 ページ情報不確定・次ページ空
<!-- hldocs:sec_id=sec_0d1cf22caf25438ec97d5333c52bffb2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: ページ情報不確定・次ページ空を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 情報がなく現在ページがper_page件、追加取得結果は空とする。
- 期待結果: 追加取得は同一SHA、path、per_page、page+1で1回のみ。has_next=false,next_page=null。現在ページのentriesのみ返す。

#### TREE-PB-UT-SPEC-022 ページ情報不確定・次ページあり
<!-- hldocs:sec_id=sec_652286d30923d2f62d789ef3ab128516 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: ページ情報不確定・次ページありを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 情報がなく現在ページがper_page件、追加取得結果に要素がある。
- 期待結果: 同条件のpage+1を1回だけ取得。has_next=true,next_page=page+1。追加取得要素を現在のentriesに含めない。

#### TREE-PB-UT-SPEC-023 ページ情報不確定・追加取得失敗
<!-- hldocs:sec_id=sec_07724cdec1efdb2f4b1ce9fbe15e59e8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_6caff375acf7531801a45ad0c112bf6c -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: ページ情報不確定・追加取得失敗を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 現在ページはper_page件、判定用追加取得が通信エラー・GitLabエラーで失敗する各条件を用意する。
- 期待結果: 共通エラー応答となり、has_next=falseの成功応答を返さない。判定用追加取得は最大1回。

#### TREE-PB-UT-SPEC-024 最終ページ超過
<!-- hldocs:sec_id=sec_98169717b2bcd794672a7c0ac6e509c6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: 最終ページ超過を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 存在するディレクトリの最終ページ以降の有効なpageを指定する。
- 期待結果: HTTP 200、entries=[]、has_next=false,next_page=null。

#### TREE-PB-UT-SPEC-025 空リポジトリ・ルート
<!-- hldocs:sec_id=sec_68505ab684f188957f2a0039acdcdf01 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: 空リポジトリ・ルートを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: コミットなし、ref省略、path省略または空文字で要求する。
- 期待結果: HTTP 200、commit_sha=null、entries=[]、has_next=false,next_page=null。

#### TREE-PB-UT-SPEC-026 空リポジトリ・明示ref
<!-- hldocs:sec_id=sec_4b4fcd052361eedb5e921f9ba681babd -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: 空リポジトリ・明示refを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: コミットなしのリポジトリに、存在しないrefを明示してルートを要求する。
- 期待結果: HTTP 404。

#### TREE-PB-UT-SPEC-027 空リポジトリ・非ルート
<!-- hldocs:sec_id=sec_8603360180959a61facfeb7a4a0f2053 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: 空リポジトリ・非ルートを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: コミットなし、ref省略、存在しないディレクトリを明示する。
- 期待結果: HTTP 404。

#### TREE-PB-UT-SPEC-028 空リポジトリ・入力不正
<!-- hldocs:sec_id=sec_0db382e595b7eb5b10be8284487c30e2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 概要: 空リポジトリ・入力不正を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: コミットなし、ref省略、ルート指定でpage=0またはper_page=101を指定する。
- 期待結果: HTTP 400。空リポジトリ特例を入力不正に適用しない。

#### TREE-PB-UT-SPEC-029 ページ間SHA固定・再取得
<!-- hldocs:sec_id=sec_6a5426e58f065afad212213dbe29ca03 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->

- 概要: ページ間SHA固定・再取得を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 初回ref=branchがSに解決された後、branch先端をTに変更し、返却SHA Sと同一path・per_pageでpage+1を要求する。先の判定用追加取得とは別に、今回のGitLab呼び出しとそのパラメータを観測する。
- 期待結果: 後続ページもSで取得し、commit_sha=S。先の判定取得要素をキャッシュせず、今回要求に対するGitLab取得を行う。

#### TREE-PB-UT-SPEC-030 正規化フィールド
<!-- hldocs:sec_id=sec_49178ec38d0c97599e525324a4dd097c -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 正規化フィールドを検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 有効プロジェクト・コミットで任意path/page/per_pageのTree応答を取得する。
- 期待結果: request_id,project_id,commit_sha,path,page,per_page,has_next,next_page,entriesをトップレベルに保持し、値と整数・真偽値・null・配列の型が契約と一致する。


### 13.2 Public Gateway Repository Tree単体テスト

#### TREE-PG-UT-SPEC-001 正規Route
<!-- hldocs:sec_id=sec_94a3427eaa6ec73155bbbf5f3dd39906 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_94a3427eaa6ec73155bbbf5f3dd39906 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_499b7d0bd29ae254fef82e2503d6154c -->

- 概要: 正規Routeを検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: GET /api/v1/projects/{project_id}/repository/treeをref・path・page・per_pageの有効な明示値で呼び出す。
- 期待結果: 同じproject_id、queryを対応する内部Treeへ中継する。

#### TREE-PG-UT-SPEC-002 正常応答中継
<!-- hldocs:sec_id=sec_b7a586ed054da993d6caadf08b517339 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b7a586ed054da993d6caadf08b517339 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->

- 概要: 正常応答中継を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 内部Treeが次ページあり・なしの正常応答を返す各条件を用意する。
- 期待結果: 全9項目、entriesの5項目、順序、値、request_idを保持し、内部ラッパー・秘密情報を含めない。

#### TREE-PG-UT-SPEC-003 省略・空path・境界入力
<!-- hldocs:sec_id=sec_ecedc283eed71bfec3be4f47d470abd2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_94a3427eaa6ec73155bbbf5f3dd39906 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b7a586ed054da993d6caadf08b517339 -->

- 概要: 省略・空path・境界入力を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: ref等省略、path空文字、per_page=1/100の各有効要求を送る。
- 期待結果: 公開側は正規契約で受理し、既定値と指定値に対応する結果を返す。

#### TREE-PG-UT-SPEC-004 入力不正
<!-- hldocs:sec_id=sec_b5034ad5d98dfe1396c79574d3ebbc09 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_94a3427eaa6ec73155bbbf5f3dd39906 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b5034ad5d98dfe1396c79574d3ebbc09 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6caff375acf7531801a45ad0c112bf6c -->

- 概要: 入力不正を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: page=0、負数、非整数、per_page=0、101、非整数をそれぞれ指定する。
- 期待結果: HTTP 400、共通エラー応答。GitLabに不正な取得要求を送らない。

#### TREE-PG-UT-SPEC-005 対象不在・追加判定失敗
<!-- hldocs:sec_id=sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b5034ad5d98dfe1396c79574d3ebbc09 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6caff375acf7531801a45ad0c112bf6c -->

- 概要: 対象不在・追加判定失敗を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 内部からref/path/コミット消失に対する404、判定用追加取得失敗のエラーをそれぞれ返す。
- 期待結果: 404は404。追加取得失敗は成功に変換しない。異常時も同一request_idと共通エラーを返す。

#### TREE-PG-UT-SPEC-006 空応答の区別
<!-- hldocs:sec_id=sec_a16838c27473a6bf74e8e4939af4dc10 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b7a586ed054da993d6caadf08b517339 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b5034ad5d98dfe1396c79574d3ebbc09 -->

- 概要: 空応答の区別を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 最終ページ超過（commit_sha=S）とコミットなし（commit_sha=null）の内部成功応答を返す。
- 期待結果: 両方HTTP 200、entries=[]、has_next=false,next_page=null。commit_shaの差を維持する。

#### TREE-PG-UT-SPEC-007 次ページクライアント指定
<!-- hldocs:sec_id=sec_de270a9c3b205cc10d552bec74bce76e -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_de270a9c3b205cc10d552bec74bce76e -->

- 概要: 次ページクライアント指定を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 返却SHA Sをrefにして同一path/per_pageの次pageを要求する。
- 期待結果: ref=S、page、path、per_pageを内部へ維持して中継し、Gateway独自のページセッションやキャッシュを要求しない。


### 13.3 File・Branch取得契約

#### FILE-PB-UT-SPEC-001 ref省略
<!-- hldocs:sec_id=sec_4d91cec3c04dee24146afac2fe7cc045 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: ref省略を検証する。
- 前提条件: 認証・接続許可済みの内部File API。GitLab応答をモック化する。
- 入力／操作: 実際のデフォルトブランチがdevelop（main以外）のプロジェクトでref省略する。
- 期待結果: developを解決しそのSHAでFileを取得。ref=develop、commit_shaは内容のコミット、branchフィールドなし。

#### FILE-PB-UT-SPEC-002 branch/tag/SHA
<!-- hldocs:sec_id=sec_8738119c663a84a5a461076af14272b7 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: branch/tag/SHAを検証する。
- 前提条件: 認証・接続許可済みの内部File API。GitLab応答をモック化する。
- 入力／操作: branch名、tag名、有効SHAをそれぞれref指定する。
- 期待結果: GitLabが解決したSHAをFile取得に指定。応答refは要求に使用した参照、commit_shaは取得内容に対応するSHA。

#### FILE-PB-UT-SPEC-003 同名Branch・Tag
<!-- hldocs:sec_id=sec_94157fa6ff535ff1957950169981ff84 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: 同名Branch・Tagを検証する。
- 前提条件: 認証・接続許可済みの内部File API。GitLab応答をモック化する。
- 入力／操作: 同名branch/tagを指定しGitLabの解決結果をSとする。
- 期待結果: Sで取得し独自の優先順位や同名判定用追加API呼び出しを設けない。

#### FILE-PB-UT-SPEC-004 参照解決後の更新
<!-- hldocs:sec_id=sec_30faf0e0d555280754629338847de1b0 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: 参照解決後の更新を検証する。
- 前提条件: 認証・接続許可済みの内部File API。GitLab応答をモック化する。
- 入力／操作: ref解決でSを取得した後にbranch先端をTへ変更する。
- 期待結果: File取得はSに固定され、commit_sha=S、Sの内容を返す。

#### FILE-PB-UT-SPEC-005 ref/ファイル不在・空リポジトリ
<!-- hldocs:sec_id=sec_8ca67129f047d32caeaffa190d1014df -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_f7014bdf7adca875943e96a8d624f7f9 -->

- 概要: ref/ファイル不在・空リポジトリを検証する。
- 前提条件: 認証・接続許可済みの内部File API。GitLab応答をモック化する。
- 入力／操作: 存在しないref、存在するコミット内の不存在ファイル、コミットなしの各状態でFileを取得する。
- 期待結果: 各HTTP 404、共通エラー応答。

#### FILE-PB-UT-SPEC-006 サブディレクトリ・非ASCIIファイルパス
<!-- hldocs:sec_id=sec_7b8005c9ddacaced4a019433055af27a -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7b8005c9ddacaced4a019433055af27a -->

- 概要: サブディレクトリ・非ASCIIファイルパスを検証する。
- 前提条件: 認証・接続許可済みの内部File API。GitLab応答をモック化する。
- 入力／操作: フォルダ/日本語.mdをFile取得パスに指定する。
- 期待結果: GitLab APIにはfile_pathが適切にURL encodeされ、対応ファイルの内容が返る。

#### FILE-PG-UT-SPEC-001 File取得応答中継
<!-- hldocs:sec_id=sec_b9317928a911eb185c1852cf2f3213b9 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_4e9036beeeb2760701cdadae0f0a246a -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: File取得応答中継を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 内部からref省略時と明示時の正常応答、404応答をそれぞれ模擬する。
- 期待結果: 正常時request_id,file_path,ref,commit_sha,contentを維持しbranchを返さない。対象なしはHTTP 404。

#### BRANCH-PB-UT-SPEC-001 空Branch一覧
<!-- hldocs:sec_id=sec_0aedf2c9fcac78a0d6b158573762a7e8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_58b4880b5ae54ddae83dec5ebfea14e8 -->

- 概要: 空Branch一覧を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: コミットなしのプロジェクトからBranch一覧を取得する。
- 期待結果: HTTP 200、branches=[]。

#### BRANCH-PG-UT-SPEC-001 空Branch一覧中継
<!-- hldocs:sec_id=sec_14bb125de18caa529c002efad1558d10 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b8587f004d52dbc81ac716a9b22c3c1 -->

- 概要: 空Branch一覧中継を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 内部がbranches=[]の成功応答を返す。
- 期待結果: HTTP 200、branches=[]。


### 13.4 旧パス・認証分離・禁止操作

#### ROUTE-UT-SPEC-001 旧公開パス廃止
<!-- hldocs:sec_id=sec_b39978de47227b320463a5d4243b0872 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_e17aefea31f22599474da88c61eab86f -->

- 概要: 旧公開パス廃止を検証する。
- 前提条件: 認証・接続許可済みの公開API。WSS中継先の内部応答をモック化する。
- 入力／操作: 旧 /api/v1/projects/{project_id}/branches、/files（GET/POST/PUT）および旧/v1/gitlab/...の対象ルートを検査する。
- 期待結果: 旧パスを互換APIとして提供せず、対象GitLab操作を転送しない。

#### ROUTE-UT-SPEC-002 旧内部パス廃止
<!-- hldocs:sec_id=sec_f63ee1cbad397e1bd90a70f02e1596ae -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_499b7d0bd29ae254fef82e2503d6154c -->

- 概要: 旧内部パス廃止を検証する。
- 前提条件: 認証・接続許可済みの内部Tree API。対象プロジェクトとGitLab応答をモック化する。
- 入力／操作: 旧 /internal/api/v1/projects/{project_id}/branches、/files（GET/POST/PUT）および旧/internal/gitlab/...の対象ルートを検査する。
- 期待結果: 旧パスを互換APIとして提供せず、対象GitLab操作を実行しない。

#### ACCESS-UT-SPEC-001 認証資格情報の分離
<!-- hldocs:sec_id=sec_dcbffda495eb3c0dc2c958013279a8cc -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_ed7dded193bc5eb10e007197e179efd2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_065fd354a0f67166b498cc92e6d17126 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_8f835edd0b5897a61250e8593458bb99 -->

- 概要: 認証資格情報の分離を検証する。
- 前提条件: 公開・内部・WSSの異なるダミー資格情報を設定する。
- 入力／操作: 各入口に他の用途の資格情報を送り、対応する資格情報の成功も検査する。
- 期待結果: 用途の異なる資格情報では認証失敗し中継しない。正しい資格情報のみが当該入口の認証を通過する。

#### ACCESS-UT-SPEC-004 追加禁止操作
<!-- hldocs:sec_id=sec_796a43285d5f8b38903e814ed76fab79 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5baee229ebee0d7b3352be4608ee8240 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 追加禁止操作を検証する。
- 前提条件: 公開APIの認証と接続許可が成立。実GitLabへは接続しない。
- 入力／操作: protected branch update、runner operationを個別に要求する。
- 期待結果: HTTP 403、GitLab禁止操作を実行しない。


### 13.5 診断ログ・WSS・Profile

#### AUDIT-UT-SPEC-002 診断ログ本文非保存
<!-- hldocs:sec_id=sec_c2319974f27b401e751a9664931327d2 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f693a2fda373bc00273d47f6830452fa -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_77bdaa61f23e243ba9aa8774d56baed8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->

- 概要: 診断ログ本文非保存を検証する。
- 前提条件: 公開と内部サービスのJSON診断ログを有効にし、ダミー本文・秘密値を用意する。
- 入力／操作: 正常・異常要求で両サービスのログと公開応答を確認する。
- 期待結果: 診断ログ形式はJSONで要求・応答本文と認証情報を含まない。Privateの診断ログには取得可能な対象コミットSHAを記録し、Public監査記録とPrivate診断ログのrequest_idが一致する。公開応答に認証情報を露出しない。

#### TUNNEL-UT-SPEC-001 WSSトンネルプロトコル
<!-- hldocs:sec_id=sec_38707b57e19e5e693cea73e990679aa4 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_8f835edd0b5897a61250e8593458bb99 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->

- 概要: WSSトンネルプロトコルを検証する。
- 前提条件: WSS詳細設計の初期プロトコルを用いるモック接続相手を準備する。
- 入力／操作: 受入口のパス、専用Bearer、サブプロトコル lgg-tunnel.v1、UTF-8 JSON要求・応答を検証し、誤ったサブプロトコル、未知type、形式不正を個別に送信する。
- 期待結果: 正規プロトコルのみ受理、不正接続・メッセージは拒否しGitLabへ不正要求を転送しない。

#### TUNNEL-UT-SPEC-002 排他接続・ID対応
<!-- hldocs:sec_id=sec_5e5df4d48087eb4cb8ec5b8ca267a3d5 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_7693dec469307625500ff1dbf4b56599 -->

- 概要: 排他接続・ID対応を検証する。
- 前提条件: 接続上限の初期値1で正規トンネルを確立し、保留要求を用意する。
- 入力／操作: 第2接続、重複ID・未知ID・応答bodyのID不一致を個別に試す。
- 期待結果: 第2接続と不正な要求応答対応を拒否し、他の要求へ誤った応答を返さない。

#### TUNNEL-UT-SPEC-003 書き込み自動再送禁止
<!-- hldocs:sec_id=sec_9fbc5bfed27b3ca80dcabc2c87982c6c -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->

- 概要: 書き込み自動再送禁止を検証する。
- 前提条件: 許可済み書き込み要求がWSS中継中。GitLabはモック。
- 入力／操作: 応答待機中の切断またはタイムアウト後に再接続する。
- 期待結果: 書き込み要求を自動再送しない。保留要求を終了し、成否を成功と断定しない。

#### PROFILE-UT-SPEC-001 Tree利用と次ページ指定
<!-- hldocs:sec_id=sec_765bd9d0165c1a9ad86f551115cdd86f -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_765bd9d0165c1a9ad86f551115cdd86f -->
<!-- hldocs:ref=doc-20260513-000008Z-LGG-CGPT-PROFILE#sec_de270a9c3b205cc10d552bec74bce76e -->

- 概要: Tree利用と次ページ指定を検証する。
- 前提条件: 改訂済みOperation Profile及び対応仕様を用意する。
- 入力／操作: 利用可能APIにTreeがあるか、後続ページ指定のルールを確認する。
- 期待結果: Repository Treeが利用可能API一覧にあり、同一commit_sha/path/per_pageによるページング方針が仕様に存在する。


### 13.6 詳細設計待ちの保留ケース

#### ACCESS-UT-SPEC-002 未知・未許可の組合せ
<!-- hldocs:sec_id=sec_70187943d6fe74ec072ee3bdaa5db10f -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_70187943d6fe74ec072ee3bdaa5db10f -->
<!-- hldocs:ref=doc-20260513-000003Z-LGG-REQ#sec_70187943d6fe74ec072ee3bdaa5db10f -->

- 概要: 未知・未許可の組合せを検証する。
- 前提条件: 公開APIの認証自体は成功するが、接続主体とGitLab接続先の組合せが未知または未許可。
- 入力／操作: 当該組合せでGitLabの許可対象操作を要求する。
- 期待結果: 接続が拒否され下流のGitLab操作を実行しない。
- 状態: 関連詳細設計確定後に実施する保留ケース。

#### ACCESS-UT-SPEC-003 許可・遮断・解除
<!-- hldocs:sec_id=sec_815de0fe4e4bd96a5021f5064ca05e61 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_70187943d6fe74ec072ee3bdaa5db10f -->

- 概要: 許可・遮断・解除を検証する。
- 前提条件: 管理者による組合せ登録・許可操作が利用可能で、他の認証・操作条件を満たす。
- 入力／操作: 許可済みで要求し、遮断後に再要求、解除後に再要求し、履歴を確認する。
- 期待結果: 許可状態で接続でき、遮断中は拒否、解除後は許可状態に戻り、遮断前後を含む履歴を保持する。
- 状態: 関連詳細設計確定後に実施する保留ケース。

#### AUDIT-UT-SPEC-001 監査メタデータと再起動後永続性
<!-- hldocs:sec_id=sec_de1d4a97a5d3ba42845438fac4245616 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f693a2fda373bc00273d47f6830452fa -->
<!-- hldocs:ref=doc-20260513-000003Z-LGG-REQ#sec_579eaa1b4cda838e088bf303057e061c -->

- 概要: 監査メタデータと再起動後永続性を検証する。
- 前提条件: 監査機能を利用でき、秘密値を含まない操作パラメータとダミーの機密本文を持つ成功・失敗要求を用意する。
- 入力／操作: 要求を実行し、監査記録をSQLiteで確認し、再起動後に読み出す。
- 期待結果: 仕様にあるrequest_id等のメタデータ、応答ハッシュ・バイト数、取得可能なcommit SHAを保持し、再起動後も記録が取得できる。要求・応答本文・秘密情報を保存しない。
- 状態: 関連詳細設計確定後に実施する保留ケース。

#### AUDIT-IT-SPEC-001 ハッシュチェーンと外部チェックポイント権限
<!-- hldocs:sec_id=sec_0ff99ef5939429511a382a961e144f8d -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f693a2fda373bc00273d47f6830452fa -->

- 概要: ハッシュチェーンと外部チェックポイント権限を検証する。
- 前提条件: 監査v1の詳細設計と外部チェックポイント管理領域が確定している。
- 入力／操作: 複数監査レコードを記録し連結を確認する。Gatewayの権限で過去の外部チェックポイントの変更・削除を試みる。
- 期待結果: レコードがハッシュチェーンで関連付けられ、Gatewayの権限では外部領域の過去チェックポイントを変更・削除できない。
- 状態: 関連詳細設計確定後に実施する保留ケース。

#### LIMIT-UT-SPEC-001 ファイルサイズ制限
<!-- hldocs:sec_id=sec_5064e79e1206abde125104a73544eaaf -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_5064e79e1206abde125104a73544eaaf -->

- 概要: ファイルサイズ制限を検証する。
- 前提条件: 初期のファイルサイズ上限1 MiBを設定する。
- 入力／操作: 上限以内および上限超過のファイル処理を行う。
- 期待結果: 上限超過の処理を拒否する。適用対象・計測単位・個別エラー契約は既存仕様の詳細確定後にテストを具体化する。
- 状態: 関連詳細設計確定後に実施する保留ケース。


### 13.7 実GitLab結合検証

#### REPO-IT-SPEC-001 実GitLab通常Tree・非再帰
<!-- hldocs:sec_id=sec_c5dabe2908272a513df5b12de174ac78 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b7a586ed054da993d6caadf08b517339 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_964a1c575b6556c053ed1d6958e3e022 -->

- 概要: 実GitLab通常Tree・非再帰を検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: ルートとdocsのTreeを実GitLabへ直接取得した結果と公開API応答を照合する。
- 期待結果: 同一SHAについて直下要素、id,name,path,type,mode、返却順序、ページング情報が契約と一致する。

#### REPO-IT-SPEC-002 実GitLabページ継続中のbranch更新
<!-- hldocs:sec_id=sec_4a19e5f1b48d888b63a8294860a563a9 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

- 概要: 実GitLabページ継続中のbranch更新を検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: 複数ページのfixtureを準備し、初回取得後にテストbranchへ新規コミットを行う。返却SHA固定で同じpath/per_pageの次ページを取得する。
- 期待結果: 更新前SHAの一覧が維持され、同一SHAでGitLabが返す順序と一致する。

#### REPO-IT-SPEC-003 実GitLabページ境界・ヘッダー条件
<!-- hldocs:sec_id=sec_190b517f957289bb3c0ae09348f1e226 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_901bbe7373087409a0b88d59224465f6 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b5034ad5d98dfe1396c79574d3ebbc09 -->

- 概要: 実GitLabページ境界・ヘッダー条件を検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: 件数がper_page未満・同数・超過、最終ページ超過のfixtureを実際のGitLabバージョンで取得し、ヘッダー有無を記録する。
- 期待結果: 実際に得られるページ情報または規定のfallbackでhas_next、next_pageが一致する。自然に発生しない情報欠落はモック結合で補完し、その旨を区別する。

#### REPO-IT-SPEC-004 実GitLab空リポジトリ
<!-- hldocs:sec_id=sec_1eba0878019db8669eec88aa6850ee60 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b5034ad5d98dfe1396c79574d3ebbc09 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_58b4880b5ae54ddae83dec5ebfea14e8 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

- 概要: 実GitLab空リポジトリを検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: コミットなしのテストプロジェクトでTreeルートref省略、明示的不在ref、非ルート、Branch一覧、File取得を実行する。
- 期待結果: ルートTree 200かつcommit_sha=null・空一覧、存在しないref/pathとFile取得は404、Branch一覧は200空。

#### REPO-IT-SPEC-005 同名Branch・Tagの実機挙動
<!-- hldocs:sec_id=sec_22e48113ca6410d735c1442f070b0db2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_4e9036beeeb2760701cdadae0f0a246a -->

- 概要: 同名Branch・Tagの実機挙動を検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: 異なるSHAの同名branch/tagをテスト用に準備し、GitLab直接のref解決・TreeとFile、Gatewayの結果を照合する。
- 期待結果: Gatewayが独自優先順位を追加せず、実際のGitLab解決結果と返却commit_sha、内容が一致する。

#### REPO-IT-SPEC-006 実GitLab不在path・ref
<!-- hldocs:sec_id=sec_b940a7596b8163fe0e8e7ba7a434048f -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_dfb3b18eee1f793b47688a91b7287ca0 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_b5034ad5d98dfe1396c79574d3ebbc09 -->

- 概要: 実GitLab不在path・refを検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: 既知のコミットで不存在ディレクトリ、fileをディレクトリ指定、不存在refをそれぞれ要求する。
- 期待結果: 実GitLabがどのように返す場合でも、意味上存在しない対象はGatewayでHTTP 404となる。

#### REPO-IT-SPEC-007 既存変更系の契約回帰
<!-- hldocs:sec_id=sec_fa5cda749eafe0866e5d6adf90ad80c3 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_f620a3f29d77c5d7b10a590307bf6517 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_d61f4982626a262bbdb1f40e41f7459a -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6d0c625873d58995d2f136ce4c62dabb -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_10207ba68993cc01c9b4c8353ec28c62 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_c0335e4d4441c4cecd5639c700977fa9 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_4ec50ca99bb830bd80afd5f285027798 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_feff4e26abde2f5bbfffba46e642ecd7 -->
<!-- hldocs:ref=doc-20260513-000007Z-LGG-PB-API#sec_497989f50699250fb3ea143615b9e693 -->

- 概要: 既存変更系の契約回帰を検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: 検証用ブランチ・プロジェクトにFile作成、更新、MR作成、Issue作成を公開APIで実行する。
- 期待結果: それぞれ仕様の正規パスと要求項目で成功し、result/ID/urlを既存契約どおりに返し、GitLab側の作成・更新結果が一致する。

#### REPO-IT-SPEC-008 実WSS全経路のエラー
<!-- hldocs:sec_id=sec_92f0cc3778944c85c8fa6de99bbdcb05 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_06d45ffd2bd835a9268fc9960d208c50 -->
<!-- hldocs:ref=doc-20260513-000004Z-LGG-COMM#sec_751172f700b271cd135592ef0802d370 -->
<!-- hldocs:ref=doc-20260513-000006Z-LGG-PG-API#sec_6ad88c458938e86a0179a96743b68423 -->

- 概要: 実WSS全経路のエラーを検証する。
- 前提条件: 隔離された実GitLab検証用プロジェクトを用意し、WSS経由で公開・内部APIを利用できる。
- 入力／操作: 正規WSS経由でTree/File成功後にトンネルを停止し、別の試行では期限超過を安全に模擬する。
- 期待結果: 未接続503/tunnel_unavailable、期限超過504/tunnel_timeout、同一request_id。未接続時の公開Healthは稼働を返す。


---

[目次](../目次.md) > テスト仕様 > 初期APIテスト仕様
