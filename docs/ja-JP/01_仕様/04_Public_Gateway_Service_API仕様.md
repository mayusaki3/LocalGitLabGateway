<!--
HLDocS:LLM-MANAGED
doc_id: doc-20260513-000006Z-LGG-PG-API
lang: ja-JP
canonical_title: Public Gateway Service API仕様
document_type: spec
canonical_document: true
-->

[目次](../目次.md) > 仕様 > Public Gateway Service API仕様

# Public Gateway Service API仕様

本書は、ChatGPT から利用される Public Gateway Service の公開 API を定義する仕様書である。

## 1. 目的

本書は、ChatGPT から利用される Public Gateway Service の公開 API を定義する。

Public Gateway Service は、ChatGPT からの要求を受け付け、Private Bridge Agent へ安全に転送する。

## 2. 基本方針

- ChatGPT は Public Gateway Service のみへ接続する
- ChatGPT は Private Bridge Agent へ直接接続しない
- GitLab操作は、FW内から接続を開始し、管理者が利用時にのみ有効化する認証済みReverse WebSocket（WSS）により内部APIへ中継する
- GitLab Personal Access Token は公開しない
- API は GitLab REST API v4 を抽象化する
- request_id により全操作を追跡可能とする
- JSON API とする

## 3. エンドポイント一覧
<!-- hldocs:sec_id=sec_e17aefea31f22599474da88c61eab86f -->

| Method | Path | 役割 |
| --- | --- | --- |
| GET | `/health` | ヘルスチェック |
| GET | `/api/v1/projects` | Project 一覧取得 |
| GET | `/api/v1/projects/{project_id}/repository/branches` | Branch 一覧取得 |
| GET | `/api/v1/projects/{project_id}/repository/tree` | Repository Tree 取得 |
| GET | `/api/v1/projects/{project_id}/repository/files/{file_path}` | File 取得 |
| POST | `/api/v1/projects/{project_id}/repository/files/{file_path}` | File 作成 |
| PUT | `/api/v1/projects/{project_id}/repository/files/{file_path}` | File 更新 |
| POST | `/api/v1/projects/{project_id}/merge-requests` | Merge Request 作成 |
| POST | `/api/v1/projects/{project_id}/issues` | Issue 作成 |

Branch・File・Repository Treeのパスはrepository配下に統一する。旧パスを互換APIとして提供しない。

## 4. 共通仕様

### 4.1 Content-Type

```text
application/json
```

### 4.2 認証
<!-- hldocs:sec_id=sec_ed7dded193bc5eb10e007197e179efd2 -->

HTTP Header に公開API用 API Key を指定する。内部API用API KeyおよびWSSトンネル専用資格情報とは分離する。

```text
Authorization: Bearer <API_KEY>
```

### 4.3 request_id
<!-- hldocs:sec_id=sec_6ad88c458938e86a0179a96743b68423 -->

Public Gateway Service は要求ごとに `request_id` を発行し、内部APIへ同一IDを伝播する。正常・異常を問わず全レスポンスに同一の `request_id` を含める。

```json
{
  "request_id": "req_xxxxxxxx"
}
```

### 4.4 エラー応答
<!-- hldocs:sec_id=sec_6caff375acf7531801a45ad0c112bf6c -->

```json
{
  "request_id": "req_xxxxxxxx",
  "error": {
    "code": "INVALID_REQUEST",
    "message": "invalid parameter"
  }
}
```

## 5. Health API
<!-- hldocs:sec_id=sec_ca3f9a79913e2f06aae3903a94fad4c8 -->

### 5.1 Request

```http
GET /health
```

### 5.2 Response

```json
{
  "status": "ok",
  "request_id": "req_xxxxxxxx"
}
```

## 6. Project List API
<!-- hldocs:sec_id=sec_06e0b6204e144bc356c4ea26e9246d28 -->

### 6.1 Request

```http
GET /api/v1/projects
```

### 6.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "projects": [
    {
      "id": 1,
      "name": "sample-project",
      "path": "sample-project"
    }
  ]
}
```

## 7. Branch List API
<!-- hldocs:sec_id=sec_7b8587f004d52dbc81ac716a9b22c3c1 -->

### 7.1 Request

```http
GET /api/v1/projects/{project_id}/repository/branches
```

### 7.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "branches": [
    {
      "name": "main"
    }
  ]
}
```

コミットが存在しないリポジトリのBranch一覧はHTTP 200、branches=[]とする。

## 8. File Get API
<!-- hldocs:sec_id=sec_4e9036beeeb2760701cdadae0f0a246a -->

### 8.1 Request

```http
GET /api/v1/projects/{project_id}/repository/files/{file_path}?ref=main
```

refは任意とする。省略時は対象GitLabプロジェクトの実際のデフォルトブランチを使用し、main等の固定値を使用しない。branch名、tag名、commit SHAを指定できる。存在しないref、対象ファイル、またはコミットのないリポジトリのFile取得はHTTP 404とする。同名branch・tagの解決はGitLabに委ね、Gateway独自の優先順位・同名判定用追加API呼び出しを設けない。

### 8.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "file_path": "README.md",
  "ref": "main",
  "commit_sha": "0123456789abcdef0123456789abcdef01234567",
  "content": "file content"
}
```

refは取得に使用した参照を返す。省略時は実際に使用したデフォルトブランチ名を返す。commit_shaは実際に取得した内容に対応するコミットSHAを返す。branchフィールドは返さない。

## 9. File Create API
<!-- hldocs:sec_id=sec_f620a3f29d77c5d7b10a590307bf6517 -->

### 9.1 Request

```http
POST /api/v1/projects/{project_id}/repository/files/{file_path}
```

```json
{
  "branch": "feature/test",
  "content": "new file content",
  "commit_message": "add file"
}
```

### 9.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "result": "created"
}
```

## 10. File Update API
<!-- hldocs:sec_id=sec_d61f4982626a262bbdb1f40e41f7459a -->

### 10.1 Request

```http
PUT /api/v1/projects/{project_id}/repository/files/{file_path}
```

```json
{
  "branch": "feature/test",
  "content": "updated file content",
  "commit_message": "update file"
}
```

### 10.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "result": "updated"
}
```

## 11. Merge Request Create API
<!-- hldocs:sec_id=sec_6d0c625873d58995d2f136ce4c62dabb -->

### 11.1 Request

```http
POST /api/v1/projects/{project_id}/merge-requests
```

```json
{
  "source_branch": "feature/test",
  "target_branch": "develop",
  "title": "Update README"
}
```

### 11.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "merge_request_id": 10,
  "url": "https://gitlab.example.com/..."
}
```

## 12. Issue Create API
<!-- hldocs:sec_id=sec_10207ba68993cc01c9b4c8353ec28c62 -->

### 12.1 Request

```http
POST /api/v1/projects/{project_id}/issues
```

```json
{
  "title": "Bug report",
  "description": "issue body"
}
```

### 12.2 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "issue_id": 20,
  "url": "https://gitlab.example.com/..."
}
```

## 13. 監査ログ
<!-- hldocs:sec_id=sec_f693a2fda373bc00273d47f6830452fa -->

全 API 呼び出しについて、以下を記録する。

- request_id
- timestamp
- caller_ip
- endpoint
- project_id
- operation_type
- execution_result
- 接続主体、GitLab接続先、秘密情報や要求本文を含まない操作パラメータ
- 応答ハッシュ、応答バイト数、取得可能なコミットSHA

監査v1のメタデータはSQLiteへ永続化し、JSON構造化ログは診断用途として維持する。要求・応答本文および秘密情報は保存しない。監査レコードはハッシュチェーンにより関連付け、外部チェックポイントを別管理領域に保持する。Public Gatewayから過去のチェックポイントを変更・削除できないようにする。GitLabの履歴保持やforce-push制限をGitLab自体へ強制する要件とはせず、過去内容の再現は保存されているGitLabの履歴等に依存する。

## 14. 制限事項

### 14.1 初期禁止操作
<!-- hldocs:sec_id=sec_5baee229ebee0d7b3352be4608ee8240 -->

初期実装では以下を禁止する。

- branch delete
- project delete
- force push
- protected branch update
- CI/CD variable read
- secret read
- runner operation
- GitLab admin API

### 14.2 ファイルサイズ制限
<!-- hldocs:sec_id=sec_5064e79e1206abde125104a73544eaaf -->

初期実装ではファイルサイズ上限を設定する。

初期値:

```text
1 MiB
```

### 14.3 接続許可
<!-- hldocs:sec_id=sec_70187943d6fe74ec072ee3bdaa5db10f -->

LLM接続主体とGitLab接続先の組合せを管理者が明示的に許可した場合に限り接続を許可する。未知・未許可・遮断中の組合せは既定で拒否する。管理者は許可、遮断、解除および履歴確認が可能であり、遮断後も履歴を保持する。

## 15. HTTP Status Code
<!-- hldocs:sec_id=sec_06d45ffd2bd835a9268fc9960d208c50 -->

| Status | 用途 |
| --- | --- |
| 200 | 成功 |
| 400 | リクエスト不正 |
| 401 | 認証失敗 |
| 403 | 禁止操作 |
| 404 | 対象なし |
| 409 | 競合 |
| 500 | 内部エラー |
| 502 | Private Bridge Agent 通信失敗 |
| 503 | トンネル未接続（error.code=tunnel_unavailable） |
| 504 | トンネル応答期限超過（error.code=tunnel_timeout） |

トンネル未接続でもHealth APIはPublic Gatewayプロセスの稼働状態を示す。GitLab操作の実行可否とは区別する。

## 16. 決定事項
<!-- hldocs:sec_id=sec_cd855d56731e458cd08ce930a3a34d12 -->

- ChatGPT からは Public Gateway Service のみへアクセスする
- GitLab API は直接公開しない
- Public Gateway Service は GitLab Token を保持しない
- 全操作へ request_id を付与する
- 初期実装では破壊的操作を禁止する

## 17. Repository Tree API

### 17.1 Request
<!-- hldocs:sec_id=sec_94a3427eaa6ec73155bbbf5f3dd39906 -->

```http
GET /api/v1/projects/{project_id}/repository/tree?ref=main&path=docs&page=1&per_page=20
```

| パラメータ | 必須 | 型 | 既定値・制約 |
| --- | --- | --- | --- |
| ref | 任意 | 文字列 | 省略時は対象プロジェクトの実際のデフォルトブランチ。branch名、tag名、commit SHAを指定できる |
| path | 任意 | 文字列 | 省略または空文字はルート。リポジトリ内のディレクトリを指定する |
| page | 任意 | 整数 | 1、1以上 |
| per_page | 任意 | 整数 | 20、1〜100 |

### 17.2 取得条件
<!-- hldocs:sec_id=sec_7b3fcfc2ac0ed3dd1790b1b49ee2c49b -->

- 指定したディレクトリの直下要素のみを取得する。再帰取得は行わない。
- GitLabが返す順序とページングを維持する。独自の並べ替え、全要素の事前取得、ページング専用セッションまたはキャッシュは設けない。
- refをGitLabによってコミットSHAに解決し、解決後のSHAでTreeを取得する。同名branch・tagの解決はGitLabに委ね、Gateway独自の優先順位または同名判定用の追加API呼び出しを設けない。
- 後続ページは取得側が返却済みcommit_shaをrefに指定し、同じpathとper_pageを維持する。SHAを指定しない場合のページ間整合性は保証しない。
- シンボリックリンクの参照先、サブモジュール内部を自動取得しない。ファイル内容・サイズを得る目的の追加API呼び出しも行わない。

Public Gateway Serviceは内部APIで確定したページング情報を正規化応答として返却する。GitLabのページング情報欠落時はPrivate Bridge Agentが次ページを判定する。追加取得失敗を成功応答に変換しない。

### 17.3 Response
<!-- hldocs:sec_id=sec_b7a586ed054da993d6caadf08b517339 -->

| フィールド | 内容 |
| --- | --- |
| request_id | 要求識別子 |
| project_id | 対象プロジェクトの識別子 |
| commit_sha | 解決済みコミットSHA（文字列）。コミットなしの特例のみnull |
| path | 取得対象ディレクトリ。ルートは空文字 |
| page | 取得したページ番号（整数） |
| per_page | 指定された1ページ当たりの上限（整数） |
| has_next | 次ページの有無（真偽値） |
| next_page | 次ページが存在するときはpage + 1（整数）、存在しないときはnull |
| entries | 直下要素の配列 |

各entries要素は以下の5項目を持ち、GitLabの値を変換せず保持する。

| フィールド | 内容 |
| --- | --- |
| id | GitLabが返すオブジェクト識別子（文字列） |
| name | 要素名（文字列） |
| path | リポジトリ内での要素のパス（文字列） |
| type | GitLabが返す種別（文字列） |
| mode | GitLabが返すモード（文字列） |

GitLabが返す未知のtype・modeもそのまま返却する。ファイル内容、ファイルサイズは応答に含めない。

```json
{
  "request_id": "req_xxxxxxxx",
  "project_id": 1,
  "commit_sha": "0123456789abcdef0123456789abcdef01234567",
  "path": "docs",
  "page": 1,
  "per_page": 20,
  "has_next": false,
  "next_page": null,
  "entries": [
    {
      "id": "abcdef0123456789abcdef0123456789abcdef01",
      "name": "README.md",
      "path": "docs/README.md",
      "type": "blob",
      "mode": "100644"
    }
  ]
}
```

### 17.4 特例・エラー
<!-- hldocs:sec_id=sec_b5034ad5d98dfe1396c79574d3ebbc09 -->

- 存在するディレクトリに対する最終ページ超過はHTTP 200、entries=[]、has_next=false、next_page=nullとする。
- pageが1未満、per_pageが1〜100の範囲外、または整数として不正な場合はHTTP 400とする。
- 存在しないref・commit SHA・ディレクトリはHTTP 404とする。ファイルをディレクトリとして指定した場合もHTTP 404とする。
- コミットが存在しないリポジトリに対し、ref省略かつルート指定で、他の入力条件が有効な場合はHTTP 200、commit_sha=null、entries=[]、has_next=false、next_page=nullとする。明示した存在しないrefまたはディレクトリに対する要求はHTTP 404とする。


---

[目次](../目次.md) > 仕様 > Public Gateway Service API仕様
