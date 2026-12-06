# 跟演班单办理约定

馆端和现场台继续使用 README 中的跟演 API。限员办理从发一张班单开始，两张指定的桌分别实收。馆内信任值班员录入的学员号和递送的馆端原件。桌别来自现场台启动配置 `--desk-id`，沿用原启动入口及 `--db`、`--port`。普通跟演仍可用原启动参数。班单名额仅用于对应的限员跟演，已用名额在本班内保留。

## 馆端签发和查询

`POST /class-passes` 接收 `request_id`、`left_issue_no`、`right_issue_no`、`desk_ids`、`learner_id`，以及所公布口径对应的 `last_desk` 或 `last_learner_id`。`desk_ids` 是两个不同桌号的数组，两桌无先后，`learner_id` 是保证跨桌的学员号。文字标识使用现有接口的非空文本规则。发行号沿用各路线的正整数编号。两个指定的发行件须已存在且同场、同幕、同校样。

全馆公布一种末席口径。指定桌口径以 `last_desk` 指明两桌中的一桌，采用 `last_mode` 值 `desk`。具名口径以 `last_learner_id` 指明另一位学员，采用 `last_mode` 值 `named`。签发请求使用公布口径的字段。

指定桌口径的签发示例

```json
{"request_id":"kite-4","left_issue_no":1,"right_issue_no":1,"desk_ids":["jia","yi"],"learner_id":"xiaohe","last_desk":"jia"}
```

具名口径的同班示例

```json
{"request_id":"kite-4","left_issue_no":1,"right_issue_no":1,"desk_ids":["jia","yi"],"learner_id":"xiaohe","last_learner_id":"xiaocen"}
```

HTTP 200 返回 `class_pass` 对象。对象含馆端分配的正整数 `class_pass_id`、`scene`、`curtain`、`proof_id`、签发请求中的两个发行号、`desk_ids`、`learner_id`、`last_mode` 和所采用的末席字段。下例中的编号来自空库样例，办理时使用实际返回的编号。

```json
{"class_pass":{"class_pass_id":1,"scene":"evening","curtain":"kite","proof_id":1,"left_issue_no":1,"right_issue_no":1,"desk_ids":["jia","yi"],"learner_id":"xiaohe","last_mode":"desk","last_desk":"jia"}}
```

已成功的办理号原参复领原班单，改参返 409。JSON 键顺序不影响同参。馆端 `GET /class-passes/<class_pass_id>` 返回同一回包且不写入。

## 现场实收、开幕和闭幕

原 `POST /intake` 继续接收 `scene` 与 `payload`。递送班单时提交 `scene` 和馆端回包里的完整 `class_pass` 对象。指定桌收妥或原样重送返回 200，含 `class_pass_id` 和 `desk_id`。错桌、来件场次不符或同号班单内容冲突返回 409。有效的其他路线件仍可照常实收，限员开幕只认可班单指定的两笔原发行。

现场台 `GET /class-passes/<class_pass_id>` 返回 `class_pass`、本桌 `desk_id` 和 `admissions`，每名已入班学员在本桌出现一次。每项资格的字段为 `class_pass_id`、`desk_id`、`learner_id` 和 `category`。`category` 取 `cross_desk` 或 `local`。已收班单在没有学员办成时返回空的 `admissions`。查询不写入。

在原 `POST /open` 的 `scene`、`curtain`、`session_id` 之外，同时提交 `class_pass_id` 和 `learner_id` 以办理限员开幕。两字段均省略时沿用普通跟演。例如

```json
{"scene":"evening","curtain":"kite","session_id":"he-jia","class_pass_id":1,"learner_id":"xiaohe"}
```

具名跨桌学员在两桌都可办，不占本桌候补席。其余学员由本桌值班员按本桌候补办理，学员号无须预登记。一桌给候补的资格在另一桌不会自动生效。候补席按本桌首次成功开幕先后兑现。同班同桌同一学员可换跟演号开幕，仍只占一个名额。成功返回原 `status: open` 首页回执，并增加按上述字段返回的 `admission`。该次首页及入班资格同时成立。重复成功号只接受相同班单、学员和场幕。新旧开幕共用原跟演号范围。

合格请求仅欠任一路指定原件时返回 HTTP 202 和 `{"status":"waiting"}`。当原件到齐，同号可继续办理。待办、拒办及未提交的持久化失败均不占额。无效字段返 400，未知班单或发行等记录返 404，场幕冲突、错桌、成功号改参或候补满额返 409。其他错误回包沿用 README。

限员跟演按原 `/page` 与 `/close` 领页和闭幕。欠页仍返回原 `incomplete` 响应。齐页后返回原定稿字段，并在定稿中增加该次开幕的 `admission`。原 `sources` 列该班实际使用的左右原发行和实收。原参复领或用 `/closures/<closure_id>` 查询继续得到同一定稿。

## 办理样例

纸鸢起势的原左右件与班单已备妥。馆端停机后，小禾在甲乙分别办理，甲桌接小竹，乙桌接小石。小宁接着到甲，随后小岑先到乙再到甲。若公布由甲桌分配末席，小宁在甲办成，小岑两次均返 409。若公布末席预留给小岑，小宁返 409，小岑在两桌均办成，两次合计一人。

另用空桌收妥班单，只送指定左件、同校样另发的右件及一套新版齐件。合格候补开幕返 202，查询仍看不到该候补。补送指定右件后，同号成功并回执指定两路。成功后按原桌数据库重开，再交相同请求应取回原首页。小禾也可在另一桌用自己的跟演号读到该班原件。领完各自的页再闭幕，定稿按本次实领记录返回。

## 本地运行

`python3 -B -m classroom_fixture check` 使用现有样例走普通跟演。它准备馆端与两个独立现场库，展示馆端停止后的待件、复领、闭幕和两桌各自的改版结果。`classroom_fixture.classroom()` 可用于控制两桌的递件及重开。它提供 `original`、`other_right`、`late` 和 `scope`，并可用 `desk_factory` 参数传入按数据库路径与桌别启动的现场处理器。原全量回归和原演示仍用 `python3 -B check_project.py` 和 `python3 -B -m rehearsal_demo`。

`.pointwise-runtime.json` 的 API 启动入口接收 `POINTWISE_HOST` 和 `POINTWISE_PORT` 所给的环回地址与端口。启动的馆端已载入纸鸢样例，可读 `/scenes/evening/curtains`。
