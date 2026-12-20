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

镜像名固定为 `vertical-agent-lab:latest`（见 `docker-compose.yml` 的 `image:`），与仓库目录名无关。本机 Docker Desktop 与本地模型网关的额外注意事项见 §11。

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

镜像名固定为 `vertical-agent-lab:latest`，回滚 = 把已知良好的旧镜像重新打回 `latest`，并禁止 compose 重新构建。

```bash
# 升级前：给当前已知良好的镜像留一个 tag
docker tag vertical-agent-lab:latest vertical-agent-lab:previous
docker compose up -d --build            # 升级

# 需要回滚时（演练已通过，2026-12-20）
docker compose down
docker tag vertical-agent-lab:previous vertical-agent-lab:latest
docker compose up -d --no-build --force-recreate
```

- 必须加 `--no-build`：否则 compose 可能按 `Dockerfile` 重新构建，把刚回滚的 `latest` 再次覆盖。
- 用 `docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | grep vertical-agent-lab` 确认 `latest` 与 `previous` 指向同一个旧镜像 ID。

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
| 宿主 `8000` 的 curl 超时（HTTP 000），但容器 `healthy` | 宿主 8000 被系统进程先占（实测 Win11 `iphlpsvc`） | 见 §11 第 2 条，用 override 换宿主机端口 |
| 容器内 `/run` 连不上模型网关（127.0.0.1 refused） | 容器里的 `127.0.0.1` 是容器自身 | 见 §11 第 1 条，改用 `host.docker.internal` |

## 10. 安全与运维

- `.env` 不进镜像、不进 Git；轮换 key 后重启服务。
- `logs/` 可能含问题文本，按数据分级保留/脱敏。
- 生产环境在容器外再加 API 网关、鉴权、限流、TLS。
- 真实设备控制不要直接暴露在这个服务里；走 Week 9 的 guardrail + 硬件急停。

## 11. 本机 Docker Desktop + 本地网关（实测注意事项，2026-12-20）

1. **容器里的 `127.0.0.1` 是容器自己。** 如果 `.env` 的 `LLM_BASE_URL` 指向宿主上的本地网关（如 `http://127.0.0.1:3424/v1`），容器内要改用 `host.docker.internal`。**不要改 `.env`**，用放在仓库外的临时 override 文件覆盖（compose 的 `environment` 优先于 `env_file`）：

   ```yaml
   # /tmp/override.yml（不要提交进仓库）
   services:
     agent:
       environment:
         LLM_BASE_URL: http://host.docker.internal:3424/v1
   ```

   ```bash
   docker compose -f docker-compose.yml -f /tmp/override.yml up -d
   ```

   Docker Desktop（Windows/macOS）自带 `host.docker.internal` → 宿主网关映射（实测解析为 `192.168.65.254`，可直连宿主 `127.0.0.1:3424`，`/v1/models` 返回 200）。Linux 上如该域名不可达，可给服务加 `extra_hosts: ["host.docker.internal:host-gateway"]`；仍不通时在宿主机临时起 TCP 转发（例如 `0.0.0.0:3426 → 127.0.0.1:3424`），把 `LLM_BASE_URL` 指向 `http://host.docker.internal:3426/v1`，转发进程用完即停。

2. **宿主 8000 端口可能被系统进程占用。** 实测 Windows 11 上 `iphlpsvc` 监听 `0.0.0.0:8000`：此时 compose 仍会显示 `0.0.0.0:8000->8000/tcp` 且容器 `healthy`，但请求 `http://127.0.0.1:8000` 到的是占用者（curl 超时、HTTP 000）。先用 `netstat -ano | findstr :8000` 确认。冲突时在 override 里用 `!override` **替换**端口列表（不写 `!override` 时 compose 会把两个文件的 `ports` 合并，两个端口都会被发布）：

   ```yaml
   services:
     agent:
       ports: !override
         - "127.0.0.1:8010:8000"
   ```

   之后把验证命令里的 `8000` 换成 `8010`。容器内端口不变，`HEALTHCHECK` 不受影响。

3. **本地网关不是公网服务。** 不要把 `host.docker.internal`、端口转发或 `--network host` 写进生产/公网部署；它们只用于本机联调。
