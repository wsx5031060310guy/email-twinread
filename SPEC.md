# email-twinread 第一版規格（2026-12-11）

## 一句話

把同一個 email 地址（或一份名單）交給前後端實際在用的驗證器各判一次，列出誰收、誰拒、拒絕的理由，以及收下之後被改寫成什麼（正規化）。

使用者：前端和後端各用不同驗證器的團隊（例如 zod 或 yup 對上 pydantic 或 Django），要換驗證器或升版的團隊，以及替他們寫程式的 coding agent。最常見的事故是「前端放行、送出後才被後端拒絕」，以及「換了驗證器，舊會員的地址突然變成無效」。

## 範圍

**做：**
- 指令 `email-twinread ADDRESS [ADDRESS ...]`，選項：
  - `--file PATH`：每行一個地址，`-` 表示 stdin。只去掉行尾的 `\r\n`，不去其他空白（頭尾空白本身就是要測的情況）；跳過空行。可以和位置參數一起用（位置參數在前）。
  - `--libs LIST`：逗號分隔，只跑指定的驗證器。典型用法是只比自己專案用的兩個，例如 `--libs zod,pydantic`。
  - `--json`
  - `--install-js`：把 Node 函式庫裝到快取資料夾（見下文）。
- 八個驗證器，名稱和順序固定（下文稱「標準順序」）：`email-validator`、`pydantic`、`django`、`validator`、`zod`、`yup`、`joi`、`html5`。
- 輸出要寫上當次各驗證器的版本，因為改版就可能改變判斷。

**不做（第一版）：**
- DNS、MX、SMTP 檢查（只比語法）。email-validator 一律 `check_deliverability=False`。
- 拋棄式信箱清單、各驗證器的自訂選項（只比預設值）。
- Angular、class-validator、Laravel、Rails 等其他驗證器。
- 讀 CSV 的某一欄（README 示範用 `cut` 或 `csvcut` 取欄再用 `--file -`）。
- MCP server、自動修正地址。

## 套件

- PyPI 名稱 `email-twinread`；匯入名稱 `email_twinread`；指令 `email-twinread`（`pyproject.toml` 已寫好，不要改相依套件和版本）。
- `src/` 版面，Python `>=3.12`（Django 6 需要 3.12 以上）。執行期相依只有 `email-validator`、`pydantic`、`django`，其餘只用標準函式庫。
- 用 uv 管理：`uv run pytest` 要能直接跑。`uv.lock` 已產生，相依有變才更新。驗收值是用 `[tool.uv] constraint-dependencies` 釘住的版本實測的。
- 版本號只寫在 `pyproject.toml`（`0.1.0`）。`__version__` 用 `importlib.metadata.version("email-twinread")` 讀。
- 檔案：
  - `src/email_twinread/libs.py`：八個驗證器的轉接、可用性和版本偵測、`--install-js`。
  - `src/email_twinread/js_runner.js`：Node 端腳本（以 package data 發布，`pyproject.toml` 已設定）。
  - `src/email_twinread/compare.py`：分組、提示、樣式統計、報告資料結構。
  - `src/email_twinread/cli.py`：argparse、文字與 JSON 輸出、結束碼。
  - `src/email_twinread/__init__.py`
- 已備好的檔案（不要改）：
  - `tests/expected.json`：2026-12-11 實測的 30 個地址、八個驗證器的判斷（收或拒、正規化結果、錯誤訊息）。Python 3.12 和 3.13 結果相同。
  - `tests/package.json`、`tests/package-lock.json`：把測試用的 Node 函式庫固定在 validator 13.15.35、zod 4.6.7、yup 1.7.1、joi 18.3.2。用 `npm ci --prefix tests --ignore-scripts` 安裝。
  - `.github/workflows/test.yml`、`.github/workflows/publish.yml`、`LICENSE`、`.gitignore`。

## 驗證器

每個驗證器對每個地址得出一個**結果**：

| 結果 | 欄位 |
|---|---|
| 收 | `ok: true`；`normalized`：驗證器交回來的值，和輸入**不同**時才有，相同就是 `null` |
| 拒 | `ok: false`；`error`：訊息第一行，最多 200 字。地址不是秘密，可以照印 |

每個驗證器先判斷可不可用：可用時附 `version`；不可用就是 `skipped` 並附 `reason`。Python 三個是必要相依，只有 import 失敗時才 skipped。

| 名稱 | 怎麼判 | 收下時的 `normalized` | 拒絕時的 `error` | 版本 |
|---|---|---|---|---|
| `email-validator` | `email_validator.validate_email(s, check_deliverability=False)`，例外 `EmailNotValidError` 算拒 | 回傳值的 `.normalized` | `str(e)` | `importlib.metadata.version("email-validator")` |
| `pydantic` | `TypeAdapter(EmailStr).validate_python(s)`（FastAPI 的 `EmailStr` 欄位就是這個），例外 `ValidationError` 算拒。`TypeAdapter` 只建一次 | 回傳值 | `e.errors()[0]["msg"]` | `importlib.metadata.version("pydantic")` |
| `django` | `django.core.validators.validate_email(s)`，例外 `ValidationError` 算拒。呼叫前：`django.conf.settings.configured` 是 false 時，執行 `settings.configure(USE_I18N=False)`（不關掉翻譯，讀錯誤訊息會丟 `AppRegistryNotReady`） | 一律 `null` | `e.messages[0]` | `importlib.metadata.version("django")` |
| `validator` | Node：`require("validator").isEmail(s)`，預設選項 | 一律 `null` | 固定 `isEmail returned false` | 函式庫的 `package.json` |
| `zod` | Node：`z.email`存在就用 `z.email()`，否則 `z.string().email()`（zod 3）；`safeParse(s)` | `data` 和輸入不同時才給 | `error.issues[0].message` | 同上 |
| `yup` | Node：`yup.string().email().validateSync(s)`，丟例外算拒 | 回傳值和輸入不同時才給 | `e.message` | 同上 |
| `joi` | Node：`Joi.string().email().validate(s)`，有 `error` 算拒 | `value` 和輸入不同時才給 | `error.message` | 同上 |
| `html5` | Python 實作 HTML 規格的 `<input type="email">`：先做規格的 value sanitization（拿掉所有 `\n`、`\r`，再去掉頭尾的 ASCII 空白：TAB、LF、FF、CR、SPACE），再用規格的正規表示式整串比對（見下方） | sanitization 後的值和輸入不同時才給（這是瀏覽器實際送出的值） | 固定 `does not match the HTML email pattern` | 固定 `HTML Living Standard` |

`html5` 的正規表示式（HTML Living Standard，valid email address），用 `re.fullmatch`：

```
[a-zA-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*
```

12-11 用 Chrome 158 實測 18 個地址，`<input type="email">` 的 `validity.valid` 和這個規則全部一致，包括頭尾空白會先被去掉。

### Node 端

- 開一個 `node js_runner.js` 子行程（不要用 shell），環境變數照抄目前的環境。從 stdin 傳 JSON：地址清單、要跑的 JS 驗證器、搜尋路徑。從 stdout 讀 JSON：每個驗證器的版本與路徑（或找不到的原因），以及每個地址的結果。
- 找函式庫：`require.resolve(name, {paths: [process.cwd(), 快取資料夾]})`。**目前資料夾優先**，因為使用者專案裡裝的版本才是他們實際在跑的。版本從解析到的檔案往上找，第一個 `name` 等於函式庫名稱的 `package.json`。測試要能把搜尋路徑指到 `tests/`。
- 找不到 `node`：四個 JS 驗證器都 skipped，reason `node not found`。找不到某個函式庫：reason `not installed (run email-twinread --install-js, or run from a project that has it)`。
- 子行程逾時 60 秒，逾時就四個都 skipped，reason `node timed out`。

### `--install-js`

- 快取資料夾：`$XDG_CACHE_HOME/email-twinread/node`，沒設就 `~/.cache/email-twinread/node`。
- 先印出要執行的指令，再執行（不用 shell）：`npm install --prefix <快取資料夾> --ignore-scripts --no-audit --no-fund validator@13.15.35 zod@4.6.7 yup@1.7.1 joi@18.3.2`。
- 指令和 npm 的輸出都走 stderr，stdout 只留報告，`--json` 才能直接解析。
- 成功時，沒有給地址就結束碼 0；有給就接著比對。找不到 `npm`、逾時（120 秒）或安裝失敗就結束碼 3。

## 比對

每個地址分開比，只看可用的驗證器（skipped 的不算）。

1. **分組**：收的一組、拒的一組。兩組都有成員是 `differ`；只有一組是 `same`（全部收或全部拒）。只比收或拒，正規化結果不影響分組。
2. **提示**：只在 `differ` 時附上，只看地址字面。下表每一條都檢查，成立的依表格順序全部列出。「本地部分」是最後一個 `@` 之前的文字，「網域」是之後的文字，網域裡的 `。`（U+3002）、`．`（U+FF0E）、`｡`（U+FF61）先換成 `.`（IDNA 的 UTS #46 把這三個字元當成分隔點，email-validator、pydantic、joi 都接受 `user@example。com`）；地址裡沒有 `@` 時，只檢查前四條。

| 代碼 | 條件 | 說明文字 |
|---|---|---|
| `whitespace` | `s != s.strip()` | leading or trailing whitespace: some validators trim it before checking, others reject the address |
| `display_name` | 符合 `^[^<>]*<[^<>]+@[^<>]+>\s*$` | display-name form "Name <address>": some validators extract the address, others reject the whole string |
| `invisible` | 含 U+200B、U+200C、U+200D、U+2060、U+FEFF 任一個 | invisible character (zero-width space or similar), usually pasted in by accident |
| `non_ascii` | 含上一條以外、碼位大於 U+007F 的字元 | non-ASCII characters: internationalized addresses need SMTPUTF8 or IDNA support, and validators differ on both |
| `quoted_local` | 本地部分以 `"` 開頭 | quoted local part: allowed by the RFCs, rarely accepted by validators |
| `domain_literal` | 網域以 `[` 開頭 | IP address literal instead of a domain name |
| `ip_domain` | 網域符合 `^\d{1,3}(\.\d{1,3}){3}$` | IP address without brackets: not a valid domain name, but simple patterns accept it |
| `dot_placement` | 本地部分以 `.` 開頭或結尾，或含 `..` | dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it |
| `no_dot_domain` | 網域不含 `.`，也不以 `[` 開頭 | domain without a dot (like localhost): fine on an intranet, rejected by most server-side validators |
| `reserved_domain` | 網域含 `.`，而且轉小寫後最後一段是 `arpa`、`invalid`、`local`、`localhost`、`onion`、`test` 其中之一 | reserved domain (.test, .local, .localhost, .invalid, .onion, .arpa): some validators reject it because it cannot receive mail on the internet |
| `punycode` | 網域任一段（用 `.` 切）轉小寫後以 `xn--` 開頭 | punycode (IDNA) domain: some validators decode it, others reject the xn-- form |
| `long_local` | 本地部分超過 64 個字元 | local part longer than 64 characters, the RFC 5321 limit |
| `one_letter_tld` | 網域含 `.`，最後一段只有一個字元 | one-letter top-level domain: none exist, but pattern-based validators accept it |

3. **樣式統計**：把所有 `differ` 的地址依「哪些驗證器收」歸類，算每一類有幾個地址。排序：數量多的在前；一樣多時，在輸入裡先出現的在前。每類附最多 3 個範例地址（依輸入順序）。用途是跑一整份名單時，一眼看出差異集中在哪裡。

## 結束碼

| 碼 | 意思 |
|---|---|
| 0 | 至少 2 個驗證器可用，每個地址都是 `same` |
| 1 | 至少 2 個驗證器可用，有地址是 `differ` |
| 2 | 可用的驗證器少於 2 個，無法比對 |
| 3 | 參數錯誤：沒有地址（而且沒有 `--install-js`）、`--file` 讀不到、`--libs` 有不認得的名稱、`--install-js` 失敗。argparse 的錯誤也要回 3，不是 2 |

## 輸出

### 地址的寫法

文字輸出裡，地址原樣印出；但如果頭尾有空白，或含 Unicode 類別 `Cc`、`Cf` 的字元（控制字元、零寬空白等看不見的字），就改成用雙引號包起來：`Cc`、`Cf` 字元寫成 `\uXXXX`（小寫 4 位十六進位），`"` 和 `\` 前面加 `\`。例如 `" user@example.com "`、`"user​@example.com"`。正規化結果也用同一個規則。JSON 輸出一律是原值。

### 文字（預設）

`email-twinread a..b@example.com`（所有驗證器都可用時）：

```
email-twinread 0.1.0
checked by: email-validator 2.4.0, pydantic 2.14.4, django 6.1.4, validator 13.15.35, zod 4.6.7, yup 1.7.1, joi 18.3.2, html5 (HTML Living Standard)
skipped: none

DIFF  a..b@example.com  accepted by 2 of 8
  accepted: yup, html5
  rejected:
     email-validator: An email address cannot have two periods in a row.
     pydantic: value is not a valid email address: An email address cannot have two periods in a row.
     django: Enter a valid email address.
     validator: isEmail returned false
     zod: Invalid email address
     joi: "value" must be a valid email
  note: dot at the start or end of the local part, or two dots in a row: not allowed by RFC 5322, but simple patterns accept it

1 of 1 inputs checked differently.
```

`email-twinread USER@EXAMPLE.COM ' user@example.com ' a..b@example.com .user@example.com user@example..com`：每個地址之間空一行，第一個印成：

```
SAME  USER@EXAMPLE.COM  accepted by all 8
  normalized: USER@example.com (email-validator, pydantic)
```

第二個的 DIFF 標題和收下那行是：

```
DIFF  " user@example.com "  accepted by 2 of 8
  accepted: pydantic, html5
  normalized: user@example.com (pydantic, html5)
```

最後一個印成 `SAME  user@example..com  rejected by all 8`，下面不印錯誤訊息（JSON 裡有）。結尾：

```
patterns among inputs checked differently:
  2  accepted only by yup, html5
  1  accepted only by pydantic, html5

3 of 5 inputs checked differently.
```

- `checked by:` 每個驗證器寫成 `名稱 版本`，`html5` 寫成 `html5 (HTML Living Standard)`。`skipped:` 那行格式是 `名稱 (reason)`，用逗號分隔；沒有就印 `none`。
- DIFF 的順序：標題 → `accepted:`（標準順序）→ `normalized:`（若有）→ `rejected:` 加每個驗證器一行 `     名稱: error`（標準順序）→ 每個提示一行 `  note: 說明文字`。
- `normalized:` 一個不同的值一行：`  normalized: <值> (<驗證器，標準順序>)`；多個值時，依各值第一個驗證器在標準順序的位置排。只列收下而且值和輸入不同的驗證器。SAME 全收時也要列。
- SAME：全收是 `SAME  <地址>  accepted by all N`，全拒是 `SAME  <地址>  rejected by all N`，N 是可用的驗證器數。
- 樣式統計：輸入至少 2 個、而且有 `differ` 時才印。每類一行：收的數量 ≤ 拒的數量時寫 `accepted only by <收的驗證器>`，否則寫 `rejected only by <拒的驗證器>`；數字靠右對齊到最大數字的寬度。
- 最後一行 `K of M inputs checked differently.`。

### JSON（`--json`）

```json
{
  "tool": "email-twinread", "version": "0.1.0",
  "libraries": [{"name": "email-validator", "status": "ok", "version": "2.4.0", "reason": null}],
  "inputs": [{
    "input": "a..b@example.com", "status": "differ",
    "accepted": ["yup", "html5"],
    "rejected": ["email-validator", "pydantic", "django", "validator", "zod", "joi"],
    "errors": {"email-validator": "An email address cannot have two periods in a row."},
    "normalized": {},
    "notes": [{"code": "dot_placement", "text": "..."}]
  }],
  "patterns": [{"accepted": ["yup", "html5"], "rejected": ["email-validator", "..."], "count": 1, "examples": ["a..b@example.com"]}],
  "summary": {"inputs": 1, "differ": 1}
}
```

- `libraries` 照標準順序，`status` 是 `ok` 或 `skipped`。`accepted`、`rejected` 照標準順序。
- `errors`：每個拒絕的驗證器一筆（`same` 全拒時也有）。`normalized`：只有收下而且值和輸入不同的驗證器。`notes`：`same` 時是空陣列。
- `patterns` 照上面的排序，沒有 `differ` 時是空陣列。

## 測試

- `tests/test_libs.py`：`expected.json` 的每個案例，每個驗證器都跑一次，比對 `ok`、`normalized`、`error` 三項全部相同。Node 函式庫從 `tests/` 找，找不到 `node` 或函式庫時 skip 並寫原因；**環境變數 `CI` 有設時，skip 改成 fail**（CI 上每個函式庫都裝了，skip 代表搜尋路徑壞了）。
- `tests/test_compare.py`：用合成資料測分組、每一種提示（成立和不成立各一個例子）、樣式統計的分類、排序與範例上限、地址的寫法（頭尾空白、零寬空白、引號和反斜線）。
- `tests/test_cli.py`：結束碼 0、1、2、3；上面兩個文字範例逐字比對（`checked by:` 那行除外）；JSON 結構；`--file -` 從 stdin 讀（含頭尾空白的行要原樣保留）；`--libs` 名稱錯誤、`--file` 不存在都回 3；`--libs zod,pydantic` 只跑這兩個；`--install-js` 失敗時 stdout 是空的。
- CI 和發布的 workflow 已備好（見上），測試要能在那個環境全部通過、沒有 skip。

## Agent skill

`skills/email-twinread/SKILL.md`（英文），frontmatter 有 `name` 和 `description`。內容：
- 什麼時候用：做註冊、登入、邀請表單；前端和後端用不同的 email 驗證器；要換驗證器或升級 zod、pydantic、Django；匯入舊的會員名單；回報「合法的地址被拒」或「前端過了、後端報錯」。
- 怎麼跑：`uvx email-twinread '<address>'`；要比 JS 驗證器先跑一次 `uvx email-twinread --install-js`，或在已經裝了那些函式庫的專案資料夾裡執行。只比專案實際用的兩個時用 `--libs`。名單用 `--file`。
- 怎麼讀結果、樣式統計和結束碼。
- 修正原則：前後端用同一套規則，或以後端為準並把後端的錯誤訊息顯示給使用者；兩端都先去掉頭尾空白再驗證；明確決定要不要收國際化地址；用正規化後的值判斷是不是同一個帳號；測試帳號用 `example.com` 這類網域，不要用 `.test`（email-validator 和 pydantic 會拒）。

## README

英文。開頭一句話說明，接著用實際執行的輸出示範 `a..b@example.com`、`dev@myapp.test`、`"user​@example.com"`（零寬空白）三個例子，以及一個 `--file` 名單的樣式統計（**輸出要貼實際跑出來的，不可以手寫**）；再寫安裝、選項、結束碼、`--install-js`、`html5` 是怎麼實作的（規格的 sanitization 加正規表示式，12-11 用 Chrome 實測一致）、不支援的東西和原因、版本會影響結果。
