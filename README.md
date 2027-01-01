# Bud

一个人用的常驻 agent。它在你自己的服务器上一直开着，替你盯邮件和日历，按时给早报，把交代的事办完；往外发的东西先问你。

## 在哪里用

| 入口 | 怎么用 |
|---|---|
| 网页 | 浏览器打开服务器地址。手机和电脑都能用 |
| Mac 客户端 | [desktop/](desktop/README.md)。同一个界面装进自己的窗口，另外能跟着本地文件更新、弹系统通知 |

开启[云电脑](computer/README.md)后，主聊天里的 Bud 可以操作 Linux 桌面、保存开发项目、运行构建和常驻服务。你可以随时观看或接管。连接自己的 Mac 需要另外配对和授权。

## 跑起来

解压 `bud-v1.0.0.zip`，在能看到 `pyproject.toml` 的目录打开终端。装好 [uv](https://docs.astral.sh/uv/) 和带 npm 的 [Node.js](https://nodejs.org/)（推荐 24 或 26）。第一次运行需要联网，uv 会准备 Python 3.12 和依赖。

### 用自己的模型

准备一个 [DeepSeek API key](https://platform.deepseek.com/)，运行下面这条命令。

```sh
uv run python -m bud
```

第一次启动时粘贴 API key 并按回车。输入时终端不显示字符。Bud 会构建页面，然后打印地址和访问令牌。更新代码后再启动，页面会自动重新构建。浏览器打开那个地址，填令牌，就可以交代事情了。令牌只显示这一次。

设置和数据都在 `~/.local/share/bud`，换地方用环境变量 `BUD_DATA_DIR`。设置存在其中的 `service.env`：换模型改 `BUD_MODEL` 和 `BUD_MODEL_BASE_URL`（要 Anthropic 兼容的接口），每天的花费上限改 `BUD_DAILY_USD`（默认 2 美元）。同名的环境变量优先于这个文件。

### 不用 API key，先试试审批

如果 Bud 正在运行，先在终端按 Ctrl+C 停掉。下面三条命令会构建网页，用模拟模型和本地测试数据启动 Bud。

```sh
npm --prefix web ci
npm --prefix web run build
uv run python scripts/dev.py
```

在浏览器里打开终端显示的本机地址（去掉末尾的 `/api`），输入测试令牌 `dev`。在对话里发「审批」，可以看到模拟发邮件时的确认过程。测试数据放在 `.dev/`，不会发送真实邮件。

## 接着看

| 想知道 | 看 |
|---|---|
| 运行时如何提交和恢复 | [docs/PLAN.md](docs/PLAN.md) |
| 云电脑、浏览器和 Mac 的分工 | [computer/README.md](computer/README.md) |
| 前后端之间的接口 | [docs/CONTRACT.md](docs/CONTRACT.md) |
| 界面怎么写 | [docs/FRONTEND.md](docs/FRONTEND.md) |
| 成果页怎么生成、怎么更新 | [docs/PAGES.md](docs/PAGES.md) |
| 长相和说话 | [docs/BRAND.md](docs/BRAND.md) |
| 第 15、16 篇的文件恢复实验 | [实验代码和运行方法](labs/file-recovery/README.md) |
| 第 26 篇的模型评测 | [首轮结果](docs/reports/M2-benchmark.md) · [复测结果](docs/reports/M2-fixes.md) |
| 预约实验的代码和记录 | [docs/reservation-lab.md](docs/reservation-lab.md) |
| 服务器部署 | [deploy/README.md](deploy/README.md) |
