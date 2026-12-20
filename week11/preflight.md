# Week 11 预检报告（无 LLM / 无 Docker）

> 本报告验证服务核心与部署配置，**不是** 真实 HTTP 全链路验证（Docker / 真实 HTTP 实测记录见 `docs/VERIFICATION.md` §8）。

- 检查项：9
- 通过：9
- 失败：0

## 逐项结果

| 检查 | 结果 | 说明 |
|---|---|---|
| metrics-math | PASS | 3 requests -> 1 answer/1 refusal/1 error |
| trace-roundtrip | PASS | read back by trace_id |
| request-success | PASS | answer + citations + trace + metric |
| request-refusal | PASS | counted as refusal, not error |
| request-error | PASS | ServiceError + error trace + error metric |
| degraded-startup | PASS | health reports degraded |
| deployment-files | PASS | Dockerfile/compose/runbook present |
| routes | PASS | health/run/trace/metrics declared |
| secret-hygiene | PASS | .env and logs excluded |

## 这能证明什么、不能证明什么

**能证明**：

- 指标口径正确：已回答/拒答/错误分开计数，P95 计算无误。
- trace 可按 trace_id 回查；错误请求也会留下 error trace。
- 启动降级时 `/health` 返回 degraded，而不是直接崩溃。
- Dockerfile/compose/runbook 存在且关键配置一致。
- `.env` 与 `logs/` 不会进镜像或 Git。

**不能证明**（本脚本离线运行，不调用 Docker、不启动服务、不发 HTTP 请求）：

- 容器能否真正启动并通过健康检查（实测见 `docs/VERIFICATION.md` §8）。
- 真实 HTTP 请求的响应与状态码（离线由 `tests/test_week11_service.py` 的 TestClient 覆盖，容器实测见 `docs/VERIFICATION.md` §8）。
- 容器内索引构建、模型连通性、TLS/鉴权。

## 真实环境补验清单

> 以下六项已于 2026-12-20 在 Docker Desktop 上完成实测，记录见 `docs/VERIFICATION.md` §8。

- [x] `docker compose up -d --build`
- [x] `curl /health` 返回 `ok`
- [x] `curl -X POST /run` 返回 citations 与 trace_id
- [x] `curl /trace/{id}` 能回查
- [x] `curl /metrics` 数字增长
- [x] 回滚后重跑以上四层
