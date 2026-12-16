<!--
HLDocS:LLM-MANAGED
doc_id: doc-20260513-000007Z-LGG-PB-API
lang: ja-JP
canonical_title: Private Bridge Agent API仕様
document_type: spec
canonical_document: true
-->

[目次](../目次.md) > 仕様 > Private Bridge Agent API仕様

# Private Bridge Agent API仕様

本書は、Public Gateway Service から呼び出される Private Bridge Agent の内部 API を定義する仕様書である。

## 1. 目的

本書は、Public Gateway Service から呼び出される Private Bridge Agent の内部 API を定義する。

Private Bridge Agent は、Public Gateway Service から受け取った要求を Managed GitLab の REST API v4 へ変換し、実行結果を返却する。

## 2. 基本方針
<!-- hldocs:sec_id=sec_71bd15755b9a69279eb7bc2feec9aac8 -->

- Private Bridge Agent は Private GitLab Host 上で動作する
- Private Bridge Agent はファイアウォール内部からのみ到達可能とし、FW内から開始された認証済みReverse WebSocket（WSS）を経由する要求を受け付ける。外部に直接公開しない
- Private Bridge Agent は GitLab Personal Access Token を保持する
- GitLab Personal Access Token は Public Gateway Service へ返却しない
- Private Bridge Agent は GitLab REST API v4 を代理実行する
- Public Gateway Service から渡された request_id を維持する
- 内部 API も JSON API とする

## 3. エンドポイント一覧
<!-- hldocs:sec_id=sec_499b7d0bd29ae254fef82e2503d6154c -->

| Method | Path | 役割 |
| --- | --- | --- |
| GET | `/internal/health` | 内部ヘルスチェック |
| GET | `/internal/api/v1/projects` | Project 一覧取得 |
| GET | `/internal/api/v1/projects/{project_id}/repository/branches` | Branch 一覧取得 |
| GET | `/internal/api/v1/projects/{project_id}/repository/tree` | Repository Tree 取得 |
| GET | `/internal/api/v1/projects/{project_id}/repository/files/{file_path}` | File 取得 |
| POST | `/internal/api/v1/projects/{project_id}/repository/files/{file_path}` | File 作成 |
| PUT | `/internal/api/v1/projects/{project_id}/repository/files/{file_path}` | File 更新 |
| POST | `/internal/api/v1/projects/{project_id}/merge-requests` | Merge Request 作成 |
| POST | `/internal/api/v1/projects/{project_id}/issues` | Issue 作成 |

Branch・File・Repository Treeのパスはrepository配下に統一する。旧パスを互換APIとして提供しない。

## 4. 共通仕様

### 4.1 Content-Type

```text
application/json
```

### 4.2 内部認証
<!-- hldocs:sec_id=sec_065fd354a0f67166b498cc92e6d17126 -->

FW内のトンネルクライアントから Private Bridge Agent への要求には内部 API Key を使用する。公開API用API KeyおよびWSSトンネル専用資格情報とは分離する。

```text
Authorization: Bearer <INTERNAL_API_KEY>
```

### 4.3 request_id
<!-- hldocs:sec_id=sec_7693dec469307625500ff1dbf4b56599 -->

Public Gateway Service から渡された `request_id` をそのまま使用する。

```json
{
  "request_id": "req_xxxxxxxx"
}
```

### 4.4 共通エラー応答
<!-- hldocs:sec_id=sec_6caff375acf7531801a45ad0c112bf6c -->

```json
{
  "request_id": "req_xxxxxxxx",
  "error": {
    "code": "GITLAB_API_ERROR",
    "message": "GitLab API request failed"
  }
}
```

## 5. Health API
<!-- hldocs:sec_id=sec_7af093fb83088e9e13d6e7a1616e88d4 -->

### 5.1 Request

```http
GET /internal/health
```

### 5.2 Response

```json
{
  "status": "ok",
  "request_id": "req_xxxxxxxx"
}
```

## 6. Project List API
<!-- hldocs:sec_id=sec_cd373fcd0c4cb3583620cc8acda081e2 -->

### 6.1 Request

```http
GET /internal/api/v1/projects
```

### 6.2 GitLab API Mapping

```http
GET /api/v4/projects
```

### 6.3 Response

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
<!-- hldocs:sec_id=sec_58b4880b5ae54ddae83dec5ebfea14e8 -->

### 7.1 Request

```http
GET /internal/api/v1/projects/{project_id}/repository/branches
```

### 7.2 GitLab API Mapping

```http
GET /api/v4/projects/{project_id}/repository/branches
```

### 7.3 Response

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
<!-- hldocs:sec_id=sec_a8d49ead352d2ac5df9ae6aa0d1de0dc -->

### 8.1 Request

```http
GET /internal/api/v1/projects/{project_id}/repository/files/{file_path}?ref=main
```

refは任意とする。省略時は対象GitLabプロジェクトの実際のデフォルトブランチを使用し、main等の固定値を使用しない。branch名、tag名、commit SHAを指定できる。存在しないref、対象ファイル、またはコミットのないリポジトリのFile取得はHTTP 404とする。同名branch・tagの解決はGitLabに委ね、Gateway独自の優先順位・同名判定用追加API呼び出しを設けない。

### 8.2 GitLab API Mapping
<!-- hldocs:sec_id=sec_7b8005c9ddacaced4a019433055af27a -->

```http
GET /api/v4/projects/{project_id}/repository/files/{file_path}?ref={commit_sha}
```

GitLab API の `file_path` は URL encode して送信する。refをGitLabでコミットSHAに解決し、そのSHAを指定してファイルを取得する。取得対象と応答のcommit_shaは一致しなければならない。

### 8.3 Response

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
<!-- hldocs:sec_id=sec_c0335e4d4441c4cecd5639c700977fa9 -->

### 9.1 Request

```http
POST /internal/api/v1/projects/{project_id}/repository/files/{file_path}
```

```json
{
  "request_id": "req_xxxxxxxx",
  "branch": "feature/test",
  "content": "new file content",
  "commit_message": "add file"
}
```

### 9.2 GitLab API Mapping

```http
POST /api/v4/projects/{project_id}/repository/files/{file_path}
```

### 9.3 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "result": "created"
}
```

## 10. File Update API
<!-- hldocs:sec_id=sec_4ec50ca99bb830bd80afd5f285027798 -->

### 10.1 Request

```http
PUT /internal/api/v1/projects/{project_id}/repository/files/{file_path}
```

```json
{
  "request_id": "req_xxxxxxxx",
  "branch": "feature/test",
  "content": "updated file content",
  "commit_message": "update file"
}
```

### 10.2 GitLab API Mapping

```http
PUT /api/v4/projects/{project_id}/repository/files/{file_path}
```

### 10.3 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "result": "updated"
}
```

## 11. Merge Request Create API
<!-- hldocs:sec_id=sec_feff4e26abde2f5bbfffba46e642ecd7 -->

### 11.1 Request

```http
POST /internal/api/v1/projects/{project_id}/merge-requests
```

```json
{
  "request_id": "req_xxxxxxxx",
  "source_branch": "feature/test",
  "target_branch": "develop",
  "title": "Update README"
}
```

### 11.2 GitLab API Mapping

```http
POST /api/v4/projects/{project_id}/merge_requests
```

### 11.3 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "merge_request_id": 10,
  "url": "https://gitlab.example.com/..."
}
```

## 12. Issue Create API
<!-- hldocs:sec_id=sec_497989f50699250fb3ea143615b9e693 -->

### 12.1 Request

```http
POST /internal/api/v1/projects/{project_id}/issues
```

```json
{
  "request_id": "req_xxxxxxxx",
  "title": "Bug report",
  "description": "issue body"
}
```

### 12.2 GitLab API Mapping

```http
POST /api/v4/projects/{project_id}/issues
```

### 12.3 Response

```json
{
  "request_id": "req_xxxxxxxx",
  "issue_id": 20,
  "url": "https://gitlab.example.com/..."
}
```

## 13. GitLab 認証情報管理

Private Bridge Agent は、GitLab Personal Access Token を設定ファイルまたは環境変数から読み込む。

Git 管理対象の設定例には、実トークンを含めない。

## 14. GitLab API 応答の正規化
<!-- hldocs:sec_id=sec_806e9a71c49a3f8d8b002bdc11cf52b5 -->

Private Bridge Agent は、GitLab API の応答を Public Gateway Service 向けに正規化する。

正規化対象:

- 不要な内部情報の除去
- GitLab Token の除去
- GitLab 詳細エラーの必要最小化
- ChatGPT が扱いやすい JSON 形式への変換

## 15. ログ
<!-- hldocs:sec_id=sec_77bdaa61f23e243ba9aa8774d56baed8 -->

Private Bridge Agent は、以下をログへ記録する。

- request_id
- timestamp
- endpoint
- project_id
- operation_type
- GitLab API endpoint
- execution_result

GitLab Personal Access Token、ファイル内容、秘密情報はログに出力しない。JSON構造化ログは診断用途とし、要求・応答本文を保存しない。取得対象のコミットSHAを取得可能な場合は記録する。

## 16. HTTP Status Code
<!-- hldocs:sec_id=sec_f7014bdf7adca875943e96a8d624f7f9 -->

| Status | 用途 |
| --- | --- |
| 200 | 成功 |
| 400 | リクエスト不正 |
| 401 | 内部認証失敗 |
| 403 | 禁止操作 |
| 404 | 対象なし |
| 409 | GitLab 側競合 |
| 500 | 内部エラー |
| 502 | GitLab API 通信失敗 |

## 17. 決定事項
<!-- hldocs:sec_id=sec_7aaa03d812b8c71983fd2640dc48ad75 -->

- Private Bridge Agent は内部 API のみ提供する
- Private Bridge Agent は GitLab Personal Access Token を保持する
- Public Gateway Service へ GitLab Personal Access Token を返却しない
- Public Gateway Service から渡された request_id を維持する
- GitLab API の詳細応答は必要最小限へ正規化する

## 18. Repository Tree API

### 18.1 Request
<!-- hldocs:sec_id=sec_05e0adbf9719f9f163a64b63c45dd954 -->

```http
GET /internal/api/v1/projects/{project_id}/repository/tree?ref=main&path=docs&page=1&per_page=20
```

| パラメータ | 必須 | 型 | 既定値・制約 |
| --- | --- | --- | --- |
| ref | 任意 | 文字列 | 省略時は対象プロジェクトの実際のデフォルトブランチ。branch名、tag名、commit SHAを指定できる |
| path | 任意 | 文字列 | 省略または空文字はルート。リポジトリ内のディレクトリを指定する |
| page | 任意 | 整数 | 1、1以上 |
| per_page | 任意 | 整数 | 20、1〜100 |

### 18.2 GitLab API Mapping
<!-- hldocs:sec_id=sec_2d7b8c8ea6414782c3fd312ddc75cee2 -->

```http
GET /api/v4/projects/{project_id}/repository/tree?ref={commit_sha}&path={path}&page={page}&per_page={per_page}
```

- 指定したディレクトリの直下要素のみを取得する。再帰取得は行わない。
- GitLabが返す順序とページングを維持する。独自の並べ替え、全要素の事前取得、ページング専用セッションまたはキャッシュは設けない。
- refをGitLabによってコミットSHAに解決し、解決後のSHAでTreeを取得する。同名branch・tagの解決はGitLabに委ね、Gateway独自の優先順位または同名判定用の追加API呼び出しを設けない。
- 後続ページは取得側が返却済みcommit_shaをrefに指定し、同じpathとper_pageを維持する。SHAを指定しない場合のページ間整合性は保証しない。
- シンボリックリンクの参照先、サブモジュール内部を自動取得しない。ファイル内容・サイズを得る目的の追加API呼び出しも行わない。

### 18.3 ページング情報の確定
<!-- hldocs:sec_id=sec_901bbe7373087409a0b88d59224465f6 -->

- GitLabのページング情報から次ページの有無を確定できる場合はその情報を利用する。
- 確定できない場合、現在ページの取得件数がper_page未満なら次ページなしとする。
- 現在ページの取得件数がper_pageと同数であり、ページング情報から次ページの有無を確定できない場合、同一commit SHA、path、per_pageでpageを1増加させて追加取得し、空なら次ページなし、要素があれば次ページありとする。この判定目的の追加取得は最大1回とする。
- 判定目的の追加取得が失敗した場合はエラー応答とし、次ページなしとみなして成功応答を返してはならない。
- 判定目的の追加取得の要素を現在ページのentriesに含めず、キャッシュしない。

### 18.4 Response
<!-- hldocs:sec_id=sec_964a1c575b6556c053ed1d6958e3e022 -->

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

### 18.5 特例・エラー
<!-- hldocs:sec_id=sec_dfb3b18eee1f793b47688a91b7287ca0 -->

- 存在するディレクトリに対する最終ページ超過はHTTP 200、entries=[]、has_next=false、next_page=nullとする。
- pageが1未満、per_pageが1〜100の範囲外、または整数として不正な場合はHTTP 400とする。
- 存在しないref・commit SHA・ディレクトリはHTTP 404とする。ファイルをディレクトリとして指定した場合もHTTP 404とする。
- コミットが存在しないリポジトリに対し、ref省略かつルート指定で、他の入力条件が有効な場合はHTTP 200、commit_sha=null、entries=[]、has_next=false、next_page=nullとする。明示した存在しないrefまたはディレクトリに対する要求はHTTP 404とする。


---

[目次](../目次.md) > 仕様 > Private Bridge Agent API仕様
