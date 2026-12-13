# 知络 · 自建 SearXNG 免费元搜索（可选增强）

知络默认自带**零配置免费多源联网**，不装任何容器即可直接使用。  
如果你平时高频深度检索，或希望同时聚合百度、Bing、搜狗、GitHub、arXiv、StackOverflow 等更多引擎并获得更稳定的并发体验，可以用本目录一键启动本地 SearXNG。

## 一键启动

1. 安装并启动 Docker Desktop。
2. 在本目录执行：
   ```bash
   docker compose up -d
   ```
3. 打开知络，进入 **设置 → 隐私与联网**（或在桌面设置页的联网检索区块）：
   - 联网来源选 **自动（优先自建，免费兜底）** 或 **优先自建 SearXNG**
   - 自建 SearXNG 地址填 `http://127.0.0.1:8088`
   - 点 **测试联网** 即可验证。

## 停止与卸载

```bash
docker compose down
```
