# Week 11：部署 + 可观测性

**目标**：把 Agent 变成一个别人能跑起来的小服务。

## 交付物

- Dockerfile + docker-compose.yml
- FastAPI：/health、/run、/trace/{id}
- runbook.md、metrics_report.md

## 验收标准

- [ ] 一条命令能启动
- [ ] 能用 trace_id 查完整轨迹
- [ ] 指标可见
- [ ] 回滚演练成功

## 参考实现（建议先自己写一遍，再看）

- `service.py`：指标存储、JSONL trace 存储、请求处理、健康检查；不依赖 FastAPI，可单独测试
- `app.py`：FastAPI 适配层，暴露 `/health`、`/run`、`/trace/{trace_id}`、`/metrics`；可选 `WEEK11_API_KEY` 鉴权、每客户端限流、请求体上限、`/run` 软超时、`X-Request-ID` 贯穿 trace
- `metrics_report.py`：从 trace JSONL 生成 Markdown 指标报告
- `sample_service.log` + `metrics_report.md`：合成样例与对应报告
- `Dockerfile`、`docker-compose.yml`、`.dockerignore`、`requirements-web.txt`
- `runbook.md`：启动/停止/回滚/常见故障/验证清单
- `preflight.py` + `preflight.md`：服务核心与部署配置的离线预检（不需要 FastAPI / Docker）
- `tests/test_week11_service.py`：14 条测试（含 trace 脱敏/保留、限流单元、鉴权/429/413/504/Request-ID 端点测试）；FastAPI 未安装时端点测试自动跳过
- `tests/test_week11_preflight.py`：18 条测试

```bash
# 本机运行
pip install -r requirements-web.txt
python week05/ingest.py
uvicorn week11.app:app --host 127.0.0.1 --port 8000

# 或 Docker
copy .env.example .env
docker compose up -d --build
```

接口：

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/metrics
curl -X POST http://127.0.0.1:8000/run \
  -H "Content-Type: application/json" \
  -d "{\"question\":\"What is the input voltage range of TPS54331?\",\"top_k\":5}"
curl http://127.0.0.1:8000/trace/<trace_id>
```

生成指标报告：

```bash
python week11/metrics_report.py \
  --log logs/week11_service.jsonl \
  --out week11/metrics_report.md
```

### 关键设计

- **trace_id/请求 ID 贯穿请求**：`/run` 使用中间件生成的 `X-Request-ID`（未提供则自动生成）作为 trace_id，写入 JSONL；`/trace/{id}` 直接回读；`TraceStore` 默认脱敏邮箱/令牌式字符串并只保留最近 200 条。
- **指标在内存里**：请求数、已回答、拒答、错误、成功率、错误率、平均成本、P95 延迟。
- **启动降级**：`.env` 或索引缺失时服务仍启动，`/health` 返回 `degraded`，`/run` 返回 503，而不是容器直接崩溃。
- **服务保护（可选，默认开启限流/体上限/超时）**：`WEEK11_API_KEY` 设置后 `/run`、`/trace`、`/metrics` 需 `X-API-Key` 或 Bearer；默认每客户端 60 次/分钟；体 >16 KB 返回 413；`/run` 超过 45 s 返回 504；`WEEK11_LLM_MAX_RETRIES` 默认 2 对瞬时 429/5xx/超时做退避重试。详见 `runbook.md` §12。
- **Docker healthcheck**：每 30 秒请求 `/health`；但健康检查通过只代表进程活着，业务验证还要看 `/run` + `/trace` + `/metrics`。
- **runbook 明确回滚**：先降级/回滚，再重新验证四层，而不是只看 `docker ps`。
- **样例指标报告**：`sample_service.log` 是 5 条合成记录，`metrics_report.md` 用于展示报告格式，不代表真实流量。

> 系统 Python 未安装 FastAPI 时端点测试自动跳过；安装 `requirements-web.txt` 后可运行端点测试。

## 预检（不需要 FastAPI / Docker）

```bash
python week11/preflight.py
```

9 项检查：

| 检查 | 验证什么 |
|---|---|
| `metrics-math` | 3 次请求 → 1 回答 / 1 拒答 / 1 错误，比率与 P95 正确 |
| `trace-roundtrip` | 按 trace_id 能回读；不存在的 id 返回 None |
| `request-success` | 成功请求留下 citations、trace 和指标 |
| `request-refusal` | 拒答计入 refusals，不计入 errors |
| `request-error` | 异常抛 `ServiceError`，并留下 error trace |
| `degraded-startup` | `ready=False` 时 `/health` 报 degraded 而不是崩溃 |
| `deployment-files` | Dockerfile / compose / runbook 存在，入口与端口一致 |
| `routes` | `/health` `/run` `/trace/{trace_id}` `/metrics` 都在，且声明了 503/404 |
| `secret-hygiene` | `.env` 与 `logs/` 不会进镜像或 Git |

预检**不能**证明 `docker compose up` 真能跑起来——2026-12-20 已在 Docker Desktop 上实测 `/health` → `/run` → `/trace` → `/metrics` 与镜像 tag 回滚（见 `docs/VERIFICATION.md` §8）；Dockerfile/compose 同时通过静态预检。
> 未做公网/集群部署；服务仍未做鉴权、TLS、多租户隔离。

## 工作区

本周代码放在 `week11/`。公共代码放 `shared/`。

详细任务与常见坑见 `../docs/PLAN.md` 的 Week 11。

> 先写测试/评测，再写实现；每周日更新 `../docs/LOG.md`。
