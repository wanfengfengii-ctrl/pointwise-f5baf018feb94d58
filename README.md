# 社区文化馆导览补听服务

编辑从讲稿和录音交付清单整理具名段落和整条录音。发行员发布有完整听法的冻结版，访客点听错过的内容，值班员核对终端实播后签存本轮明细。馆内终端由独立 HTTP 服务和 SQLite 实播账模拟，终端记录播放事件及整条录音的实际覆盖。

## 运行

需要 Python 3.11，使用标准库。在仓库根目录运行。

```text
python3 -B check_project.py
python3 -B demo.py
```

控制台物化时提供 `check_project.py`，执行完整原回归。直接运行 unittest 可用 `python3 -B -m unittest discover`。演示与回归启动环回 HTTP 服务，并在临时目录使用独立数据库。手动试用可先初始化草稿，再在两个终端窗口分别启动终端和访客 API。

```text
python3 -B guide.py seed --db service.sqlite3 --draft-id opening --sample gallery
python3 -B guide.py terminal --db terminal.sqlite3 --edition-db service.sqlite3 --port 8766
python3 -B guide.py api --db service.sqlite3 --terminal-url http://127.0.0.1:8766 --port 8765
```

重新运行 `seed` 会输出该号已保存的完整草稿，保留人工修订。`samples/entrance.json` 提供整条组合加单段的样例，`samples/gallery.json` 提供有重叠选项的四段样例。身份为区分大小写的非空白字符串，放入 URL 时须按路径段编码。毫秒为正整数，布尔值及小数均拒绝。单条录音的 `segments` 按声音顺序排列，须非空且不能重复或引用未知段落。

## 访客和发行 API

写入请求用 UTF-8 JSON 对象。JSON 错误响应有 `error`，部分错误附 `detail`。

| 方法与路径 | 请求 | 成功结果 |
| --- | --- | --- |
| `PUT /drafts/{draft_id}` | `segments` 为含 `id`、`name` 的对象数组，`recordings` 为含 `id`、`duration_ms`、`segments` 的对象数组 | 200，草稿号及保存的完整清单 |
| `POST /editions` | `{"draft_id":"opening"}` | 201，`edition_id`、`draft_id` 及完整冻结清单 |
| `POST /rounds` | `{"edition_id":"<edition_id>"}` | 201，`round_id`、`edition_id`、按目录顺序的 `required_segments`、`status: open` |
| `POST /rounds/{round_id}/listen` | `{"request_id":"r1","target":"A"}` | 200，原实播或此次确定结果。202，本轮有待查投递 |
| `POST /rounds/{round_id}/auditions` | `{"request_id":"try-1","recording_id":"AC"}` | 201，首次试听实播；同参复领返回 200 |
| `GET /rounds/{round_id}/requests/{request_id}` | 无 | 200，`played` 或 `not_played`。202，`pending` |
| `POST /rounds/{round_id}/close` | `{"request_id":"closing"}` | 201，首次结轮。200，同号复领。202，本轮有待查投递 |
| `GET /rounds/{round_id}/closeouts/{request_id}` | 无 | 200，已固定的原结轮结果 |

播放终端另提供试听采用接口：`POST /auditions` 落账试听实播，`POST /auditions/{audition_id}/decision` 办 `use`/`skip`，`GET /auditions/{audition_id}/decisions/{request_id}` 按号取回裁决，`GET /auditions/{round_id}` 读取该轮试听状态。详见 `AUDITION.md`。

非法草稿返回 422 `invalid_draft` 并保留先前草稿。无法用互不重叠的整条录音恰好覆盖全版时返回 422 `no_complete_cover`，无新增发行。冻结清单包括名字、身份、整数毫秒及每条录音的声序。未知草稿、发行、轮次、点听请求或首执返回 404。请求字段缺失或类型错误返回 400。

点听先排除已确认的段落。合法录音须包含目标，完整覆盖都位于未听集合中，播放后还能用互不重叠的整条录音补全余项。空余项已自然满足。多解时本服务按毫秒和录音号稳定选择。四段样例中，较短 AB 播完只余 C、D，AC 与 BD 分别重复 A 与 B，因而不可先播 AB。先播 AC 后能用 BD 恰好补齐。已知没有合法选择返回 409 `no_legal_recording`，无实播。

点听响应有 `status`、`round_id`、`request_id`、`target` 和 `delivery_id`。`played` 同时返回 `playback`，其中 `recording_id`、按声序的 `segments` 和全终端 `sequence` 来自终端实播，并附所属发行、轮次、原请求、目标和投递身份。`pending` 响应指向正在待查的原请求和投递。出现待查时不预留第二笔点听，结轮也保持待查。原点听号同参已播时原样复领，异参报 409 `request_conflict`。同号已明确未播时可重投，再按当前覆盖核验并分配新投递。

结轮核对本轮实际历史、已确认实播和每段实际出现次数。未齐或不一致时返回 409 `incomplete_playback`，无首执。不能读取终端时返回 503。成功结果包含 `status: closed`、`round_id`、`edition_id`、首次成功的 `request_id`、`receipt_id` 及按实际 `sequence` 升序的 `playbacks`。关闭后新点听和使用其他号的新结轮报 409 `round_closed`。原请求查单和原首执复领在重开后仍可用。

## 终端与恢复

访客 API 拥有草稿、发行、轮次和首执。终端单独保存实播与投递终局，只读加载冻结清单。两端均绑定本机环回地址。终端接口供受信馆内程序与值班人员使用。

- `POST /deliveries` 交付服务预留的 `delivery_id`、`round_id`、`edition_id`、`request_id`、`target` 和 `recording_id`。
- `GET /deliveries/{delivery_id}` 读取终局。404 `unknown_delivery` 只表示尚无确定终局，服务查单继续返回待查。
- `POST /deliveries/finalize` 接收 `{"delivery_id":"<待查投递号>"}`。值班人员明确结清该投递时调用。若已实播就返回原实播，否则原子封存为 `not_played`。之后的旧投递只会得回未播终局。访客再用原请求号查单，然后可按原参续办。
- `GET /history/{round_id}` 返回 `playbacks`，按实播序号排序。试听实播带 `kind: audition`，普通实播不带该字段。

试听接口同在终端：

- `POST /auditions` 接收 `delivery_id`、`audition_id`、`round_id`、`edition_id`、`request_id`、`recording_id`，实播并落账试听。一轮至多一条试听。
- `POST /auditions/{audition_id}/decision` 接收 `{"request_id":"decide-1","action":"use"|"skip"}`。采用以终端已落账的普通实播核对：不相交且余项可恰好补齐才可采用，否则 409 `adoption_ineligible`。同号同参复领，改参 409 `decision_conflict`。
- `GET /auditions/{audition_id}/decisions/{request_id}` 按号读回裁决。未知试听 404 `unknown_audition`。
- `GET /auditions/{round_id}` 返回该轮试听状态，供访客 API 选择与结轮读取采用结果。

采用生效后，不相容的在途普通投递在终端落账时被封存为 `not_played`，不会首次出声。

用相同两个数据库文件重开服务与终端即可保留各自提交。提交后失答先查原号，提交前未决须等终端明确结清。原回归的环回转发夹具实际转发或扣留请求，并在终端已提交时主动断开回复连接。它用于确定性检验两种窗口、重开复领及迟到旧投递。
