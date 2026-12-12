# 数据校验规则引擎

接收各数据源提交的校验任务，按规则集分配可过期的校验租约，核对校验报告与异常记录。

运行 `make setup` 安装依赖，`make run` 启动服务。OpenAPI 规范位于 `/openapi.json`，交互式接口文档位于 `/docs`。运行 `make test` 检查服务契约。

```sh
curl http://127.0.0.1:8000/api/health
curl -X POST http://127.0.0.1:8000/api/dispatch/jobs -H 'Content-Type: application/json' -d '{"reference":"RADIO-017","message":"发送排期"}'
curl -X POST http://127.0.0.1:8000/api/dispatch/claim -H 'Content-Type: application/json' -d '{"worker":"node-01"}'
curl http://127.0.0.1:8000/api/dispatch/jobs
```

用领取响应中的 `id` 与 `token` 向 `POST /api/dispatch/jobs/{id}/ack` 发送完成回执。租约有效期为 60 秒。重复投递相同编号及内容会返回原记录，编号冲突或租约失效返回 HTTP 409。数据保存在 `backend/runtime/`。`POST /api/intake/{模块}` 按各模块的字段契约登记资料。

## 报告行数字段迁移

新版数据库把校验报告的 `校验行数/通过行数/异常行数` 从字符串迁移为可验证整数，旧字符串原字段永不覆盖：

- `POST /api/intake/report`：旧客户端字符串登记继续可用，原字段内容原样保留，系统严格解析后额外写入 `*_整数` 字段与迁移回执。只有纯数字串（含全角数字）才能解析成整数；含义不明的记录标记 `pending` 待校正，**绝不默认为 0**，字符串 `"12"` 在整数记录里仍是十二行。
- `POST /api/reports/register-integer`：新登记方式，三个计数必须是可验证非负整数，非法值直接 422，不产生待校正记录。
- `POST /api/reports/{id}/corrections`：旧入口提交更正，返回 202「已受理」，确认前不写整数、不进通过率；`POST /api/reports/{id}/corrections/{request_id}/confirm` 凭原请求验证并完成更正。同一请求号重投/重复确认只回放同一笔正式修改（HTTP 幂等），实际更正结果回写报告复核台账 `GET /api/reports/review-ledger`，旧入口与新环境只有一个能产生正式修改，已确认整数不会回退成旧格式。
- `POST /api/reports/migration/run|resume|rollback`：字段迁移逐报告事务提交，可在任意报告前中断、从旧编号检查点恢复；回滚只撤销迁移来源的回执与整数，已确认更正的整数保留。
- `GET /api/reports/reconcile`：质量统计凭此核对已生效整数、待校正历史数据与未确认更正。通过率只统计可验证、已生效的整数；仅「已受理」的更正不计入，含待校正字段的报告如实标注而非按 0 计算。

