# Week 11 运行手册（Runbook）

## 1. 启动

```bash
cd D:\Project\agent\cc\vertical-agent-lab-template

# 首次：准备配置
copy .env.example .env
# 编辑 .env，填入 LLM_BASE_URL / LLM_API_KEY / LLM_MODEL

# 启动
docker compose up -d --build
```

本机直接运行（不用 Docker）：

```bash
pip install -r requirements-web.txt
python week05/ingest.py
uvicorn week11.app:app --host 127.0.0.1 --port 8000
```

## 2. 健康检查

```bash
curl http://127.0.0.1:8000/health
```

期望：

```json
{"status":"ok","ready":true,"error":null,"uptime_seconds":12.3,"version":"week11"}
```

如果 `ready=false`，看 `error`：常见是 `.env` 未配置或 `week05/index` 不存在。

## 3. 发一个请求

```bash
curl -X POST http://127.0.0.1:8000/run ^
  -H "Content-Type: application/json" ^
  -d "{\"question\":\"What is the input voltage range of TPS54331?\",\"top_k\":5}"
```

返回里带 `trace_id`、`answer`、`sufficient`、`citations`、`metrics`。

## 4. 查 trace

```bash
curl http://127.0.0.1:8000/trace/<trace_id>
```

## 5. 看指标

```bash
curl http://127.0.0.1:8000/metrics
```

生成 Markdown 报告：

```bash
python week11/metrics_report.py --log logs/week11_service.jsonl --out week11/metrics_report.md
```

## 6. 看日志

```bash
docker compose logs -f agent
```

容器内结构化日志在 `/app/logs/week11_service.jsonl`；宿主机映射到 `./logs/`。

## 7. 停止 / 重启

```bash
docker compose stop
docker compose restart
docker compose down
```

## 8. 回滚

```bash
# 回滚到上一个镜像（需要你之前打过 tag）
docker compose down
docker tag <previous-image> vertical-agent-lab:previous
docker compose up -d
```

如果没有镜像 tag，回滚代码：

```bash
git checkout <previous-commit>
docker compose up -d --build
```

回滚后必须重新验证：`/health` → `/run` → `/trace` → `/metrics`，不要只看容器是否 `Up`。

## 9. 常见故障

| 症状 | 可能原因 | 处理 |
|---|---|---|
| `/health` 返回 `ready=false` | `.env` 缺失/占位符未填；`week05/index` 不存在 | 检查 `.env`；运行 `python week05/ingest.py` |
| `/run` 返回 503 | 服务未就绪 | 看 `/health.error`，修复后重启 |
| `/run` 返回 502 | 模型超时/限流/鉴权失败 | 看 detail 里的 `trace_id`，查 trace 与容器日志 |
| 容器反复重启 | 端口冲突、依赖缺失 | `docker compose logs`；检查 8000 端口占用 |
| P95 延迟突然升高 | 模型服务慢、重试、上下文过长 | 看 `/metrics`；检查 trace 的 `latency_ms` |
| 成本异常 | 上下文过长/重试过多 | 检查 top_k、重试策略、模型选择 |
| 索引为空 | 构建时未生成索引 | 重新 `docker compose build --no-cache` 或挂载索引 |

## 10. 安全与运维

- `.env` 不进镜像、不进 Git；轮换 key 后重启服务。
- `logs/` 可能含问题文本，按数据分级保留/脱敏。
- 生产环境在容器外再加 API 网关、鉴权、限流、TLS。
- 真实设备控制不要直接暴露在这个服务里；走 Week 9 的 guardrail + 硬件急停。
