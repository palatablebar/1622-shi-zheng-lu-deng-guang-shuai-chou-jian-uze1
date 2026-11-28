# 市政路灯光衰抽检

照明养护巡检员每日核对灯杆抽检单。学习照明系统老化导致的光衰曲线，按路段等级和巡测间距排夜间抽检。同一路段邻杆抽检受间距和封路窗口限制，先覆盖照度偏低和高等级路段。
内置数据是模拟业务单据，带历史结果、迟到回报、失校与缺测等情况，供本地复盘。

## 启动与跑一班

```sh
docker compose up --build -d --wait
curl -fsS http://127.0.0.1:19291/health
docker compose exec -T app python -m lamplux.cli validate
docker compose exec -T app python -m lamplux.cli preview --budget 13 --reserve 1
docker compose exec -T app python -m lamplux.cli replay
docker compose exec -T app pytest -q -p no:cacheprovider
```

打开 [工作台](http://127.0.0.1:19291/)，可以调预算、选片区、看单据与近窗回放。 [接口说明](http://127.0.0.1:19291/docs)由 OpenAPI 生成，可离线获取 `/openapi.json`。
查询 `/api/decisions?limit=5` 可快速查看当班处置，`/api/replay` 返回近窗实测对照，`/api/compare` 同时回看两个方案的处置变化和预计暴露。
`POST /api/revision` 对已发当班清单应用迟到复测做增量重裁：保留未受影响与已开工窗口，按机动点优先、替换低保护点位其次的规则补排，逐条返回保留/调整/下批依据。
`POST /api/scenario` 接收 `budget`、`reserve`、`region`、`start`、`stop`。在 `POST /api/compare` 中将两份参数分别放进 `baseline`、`proposal`。发布时把预览的摘要、版号与当时参数交给 `/api/publish`。

通过 `SOURCE_FILE` 指定自备 CSV，在隔离环境中使用 `DISPATCH_STORE` 指向独立归档目录。
`docker compose down` 停止服务，已发布记录保存在 Compose 的归档卷中。

[数据和模型契约](docs/SPEC.md) · [操作与处置流程](docs/OPERATIONS.md) · [回归索引](docs/DEPTH.md)
