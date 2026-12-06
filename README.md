# 青石偶戏馆离线跟演服务

编排员登记纸鸢起势的动作谱，主讲老师和引导老师分别配词。场务按路递送冻结稿，学员在馆端停机后仍可开幕和领页。散场时，教师凭闭幕定稿核对实际发给两组学员的提示。

## 运行

使用 Python 3.11，运行时只用标准库。在项目根目录执行：

```sh
python3 -B check_project.py
python3 -B -m rehearsal_demo
```

`check_project.py` 由运行平台在物化时提供。普通 unittest 入口也可直接使用 `python3 -B -m unittest discover -s tests -t . -v`。演示使用临时目录内两个独立的库，启动两个环回服务，实际登记、签发、投递、停馆、续领并重开现场台，输出原场和下一场的用稿与定稿。

手动运行时，先初始化馆端库，再分别在两个终端启动服务。数据库文件的上级目录须已存在。

```sh
python3 -B -m score.initialize --db hall.sqlite3
python3 -B -m publish.http --db hall.sqlite3 --port 8761
python3 -B -m follow.http --db follow.sqlite3 --port 8762
```

初始化从 `samples/evening.json` 登记缺失的样例幕。以场次和幕号辨认已有样例幕，重跑保留其工作稿、校样和发行历史。`samples/late.json` 是整套晚到换版使用的工作稿。现场台接受场务递交的馆端原件，两个服务不共享库，现场台处理请求时也不访问馆端服务。端口只绑定 `127.0.0.1`。

## 馆端 API

写请求使用 JSON 对象。成功回包为 HTTP 200 的 JSON 对象。表中省略的可选字段在下文说明。路径中的标识如含斜杠，按单个路径段进行 URL 编码。

| 方法和路径 | 输入 | 成功响应 |
|---|---|---|
| `POST /revise` | `scene`、`curtain`，以及新 `actions` 或已有 `score_id` | `revision_id`、`scene`、`curtain`、`score_id`、本次新增的 `drafts` 路线到稿号映射 |
| `GET /scenes/<scene>/curtains` | 场次 | 按 `position` 排列的 `curtains`，无登记时为空 |
| `GET /revisions/<revision_id>` | 修订号 | 原修订 |
| `GET /scores/<score_id>` | 谱号 | 谱快照，含录入顺序和动作 |
| `GET /drafts/<draft_id>` | 工作稿号 | 原工作稿 |
| `POST /preview` | `scene`、`curtain`、`left_draft`、`right_draft`、`page_size` | 预览号 `proof_id`、指定的稿号、动作顺序、双路分页、`missing` 和 `approvable` |
| `GET /proofs/<proof_id>` | 校样号 | 原预览 |
| `POST /approve` | `proof_id` | 同一 `proof_id` 和 `status: approved` |
| `POST /issue` | `proof_id`、`route`、`request_id` | 可独立递送的路线件 |
| `GET /issues/<route>/<issue_no>` | 路线及该路发行号 | 原路线件 |

新幕的 `revise` 还须同时提供 `scene_title`、`curtain_title` 和 `position`。幕位置是同一场次内唯一的正整数。已有幕按原标识使用，重报幕资料须与原资料一致。`actions` 是按录入顺序排列的对象数组，每项含 `occurrence_id`、`name` 和整数 `beat`。出现号在幕内标识一次动作。下一谱可继续使用同一出现号，替换为另一次同名动作须给新号。带 `score_id` 的修订用于改词，须提供至少一路 `drafts`。`drafts` 的键是 `left` 或 `right`，每路的值是出现号到词的对象。缺键、`null` 或全空白词会留给预览报告，引用不属于该谱则整次修订失败。

校样只接受同场同幕、同谱的指定左稿和右稿。拍数使用精确整数，同拍按录入顺序。`page_size` 是正整数，每页按该动作数切分，末页可短。页号和页内 `slot` 均从 1 起。`missing` 列出确切路线与出现号。空谱不能审定。发行请求同号同参复领原件，同号换路线或校样返回冲突。发行号在各路线独立递增，原件有 `version`、`scene`、`curtain`、`proof_id`、`route`、`draft_id`、`issue_no` 和 `pages`。每页含 `page` 及 `cues`，每条提示含 `slot`、`name`、`beat`、`text`。

## 现场台 API

| 方法和路径 | 输入 | 成功响应 |
|---|---|---|
| `POST /intake` | `scene`、完整 `payload` | `receipt_id`、场幕、路线、校样和发行号 |
| `GET /receipts/<scene>/<curtain>` | 场幕 | 按实收登记顺序列出的 `receipts` |
| `GET /receipts/<receipt_id>` | 实收号 | 登记信息及原件 `payload` |
| `POST /open` | `scene`、`curtain`、`session_id` | `status: open` 和第一页回执，或 `status: waiting` |
| `POST /page` | `session_id`、`page` | 原页或下一页的双路提示和回执 |
| `POST /close` | `session_id`、`request_id` | `status: closed` 和定稿，或 `status: incomplete` 与分路 `missing` |
| `GET /closures/<closure_id>` | 定稿号 | 原定稿 |

现场台检查来件结构、接收场次和不可变发行身份。相同发行身份及相同内容的原样重送复领原实收，JSON 对象的键顺序不影响相等。同校样件的页位置、名称和拍值须一致。开幕在已有完整的同校样套件中选校样号最大的一套，同一路有多件时选本地最后登记的那件。第一页回执与实收选择一起提交，待件不会生成回执。回执带 `session_id`、`page`、`receipt`、分路 `sources` 和 `routes`。已开幕同号同参返回原第一页，同号改场幕拒绝。领页可按序领取，也可随时复领旧页。闭幕定稿包括 `closure_id`、实收 `sources`、实际 `pages` 回执列表和按页号、槽位合并的 `sequence`。未齐页的原闭幕请求号可在补齐后使用。封存后同号同参及按定稿号查询均返回原快照，另一个闭幕请求号不能重复封存该跟演。

错误回包含 `error` 和 `message`。无效输入为 400，未知记录为 404，身份或状态冲突为 409。待件和未齐页是可继续办理的业务结果。本地持久化失败返回 500；未提交的业务写入回滚。

## 样例核对

纸鸢起势原谱先录转腕 9 拍，再录两次 8 拍提线、收线 10 拍及归架 11 拍。每页两次动作时，页序为两次提线、转腕与收线、归架。两次提线的第二个出现号在字典序上更小，仍按录入顺序交付。回归经真实 HTTP 核对缺第二次提线、同拍跨页、独立发行、错场投递、待件重试、跳页、补页后闭幕，以及晚到整套新稿和重开现场台后的原回执与定稿。
