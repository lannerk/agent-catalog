# agent-catalog

Frey 与 PiEv 共用的目录仓：插件市场、精选 skills、MCP 服务器目录。**没有服务器**——客户端只读这里的 raw 文件（`https://raw.githubusercontent.com/lannerk/agent-catalog/main/<路径>`），GitHub Actions 每天把官方 MCP 注册表同步过来。

*The shared catalog of Frey and PiEv: plugin marketplaces, curated skills, and a daily mirror of the official MCP Registry. No server: clients read the raw files.*

| 路径 | 是什么 | 谁写 |
|---|---|---|
| `frey/marketplace.json` | Frey 的插件市场（Agent Plugins 1.0 插件；条目只用 Claude Code 与 Codex 市场共有的字段，所以两家也能读） | 人手工 |
| `piev/marketplace.json` | PiEv 的插件市场（同一格式） | 人手工 |
| `apps/<id>/<id>-<版本>.pievpkg` | PiEv 官方应用的包（T-0371 第 10 条：市场里的应用真装真卸）；`piev/marketplace.json` 里 `category:"app"` 那一条的 `source.archive` 指过来，带 sha256。PiEv 先装随包那份（同一个 sha256），随包没有才按这里取 | 构建脚本产出后人手工放 |
| `skills/index.json` | 在 Frey 里试过的 skills（Agent Skills 格式），每条带 `frey skills add` / `npx skills add` 认的来源 | 人手工 |
| `mcp/servers.json` ＋ `mcp/servers/<0-f>.json` | 官方 MCP 注册表的镜像：每个没被删除的服务器的最新版本，按 `sha256(名字)` 的首位分成 16 份，一行一个 | `sync.yml` 每天 |
| `mcp/curated.json` | 在 Frey 里跑通、核过的服务器，带连接器配置模板（不含凭据）；**只有这里的标「已验证」**，装镜像里的其他服务器要确认「来源未经验证」 | 人手工 |
| `catalog/models-facts.json` | Frey 的模型事实表（窗口、输出上限、价格、模态、自报评测），从我们审过的 models.dev fork（`lannerk/models.dev` 的 `dev`）生成；`frey models refresh` 读它，费用与积分只用这一份 | `models-facts.yml` 每周 |
| `catalog/decision-models.json` | Frey 的本地决策模型目录（T-0124，AD139）：llama.cpp 运行时钉的版本与各平台包的 SHA-256，每个型号的 GGUF 地址（钉提交号）、SHA-256、大小、内存、许可分级、分数（带尺子与出处）；`frey decision list --refresh` 读它，整份检查、比随包的新才用。**与 Frey 仓 `src/frey/configs/decision-models.json` 逐字节相同**（测试核）；改它先改 Frey 那份，由 `claude-outputs/developer/2026-11-07-T-0124-实录/make_catalog.py` 生成 | 人手工 |
| `catalog/agent-models.json` | PiEv 的外部 Agent 模型表（T-0366）：Claude Agent、Codex、Antigravity、OpenCode 自家的模型和思考档，**按 Agent＋模型写**，字段照 `models-facts.json`（`thinking_levels`、`limit.context`），每个模型带来源网址和核对日期；格式 `catalog/agent-models-1.schema.json`，提交前 `python3 scripts/check_agent_models.py catalog/agent-models.json catalog/agent-models-1.schema.json`。PiEv 随包一份（`apps/desktop/web/src/catalog/agent-models.json`，逐字节相同，自测核），打开单子／设置时来这里取一次新的 | 人手工 |
| `catalog/models-dev.json` | PiEv 能力卡用的 models.dev 快照（T-0366 退回 9）：每个模型只留看图、附件、推理、调工具、上下文、输出上限、价格（`fields` 写次序）；键是「models.dev 服务商 id/模型 id」，`agent-models.json` 的 `models_dev` 指过来。PiEv 随包一份（逐字节相同），打开单子时随目录取一次新的。重做：`curl -fsSL https://models.dev/api.json -o api.json && node scripts/build_models_dev.mjs api.json catalog/models-dev.json <日期>` | 人手工 |
| `catalog/provider-protocols.json` | PiEv 的服务商协议登记表（T-0373）：每家收哪几种协议（`chat`＝OpenAI Chat Completions、`responses`＝OpenAI Responses、`anthropic`＝Anthropic Messages），每种写官方根地址和文档链接，`tidy` 写转之前照哪份兼容表整理。PiEv 的模型网关照它把 Codex 的 Responses 请求转过去；没登记的服务商当作只收 `chat`。PiEv 随包一份（逐字节相同，自测核），打开单子时随目录取一次新的 | 人手工 |
| `catalog/local-models.json` | 本地模型目录（Frey T-0209；格式两边审查席 12-15 定稿，`catalog/local-models.schema.json`）：对话、向量、重排、看图、OCR、语音识别、语音合成七类（决策模型不在这里，在上一行那份），每条的 GGUF 地址（钉提交号）、SHA-256、大小、上下文、看图与语音的 `mmproj`（12-20 Frey 开发席加，待对齐）、内存与显存、许可分级；同一类里按下载量排（Hugging Face 加魔搭，出草稿时的数）。`frey models local catalog --refresh` 读它，读宽、比随包的新才用。**与 Frey 仓 `src/frey/configs/local-models.json` 逐字节相同**（测试核）；PiEv 读同一份 | `local-models.yml` 每周出草稿，人审后手工并入 |
| `*.schema.json` | 上面各文件的 JSON Schema | 人手工 |
| `scripts/sync_mcp.py` / `test_sync_mcp.py` | 同步脚本（只用标准库，装了 jsonschema 就按官方 schema 核每条）与它的测试 | 人手工 |
| `scripts/local_models.py` / `test_local_models.py` | 本地模型目录的草稿、检查与并入（只用标准库）与它的测试（录下来的回答） | 人手工 |
| `scripts/build_models_facts.sh` / `check_models_facts.py` | 生成事实表（用 fork 自己 `frey/` 下的生成器、预设、修正与 schema）与提交前的检查（合 schema、至少 10 个预设 500 个模型） | 人手工 |

## MCP 服务器镜像

- 来源：`https://registry.modelcontextprotocol.io/v0.1/servers`。第一次（或手动运行时选 `full`）全量；之后每天 `updated_since=<上次的开始时间>` 增量：一条记录是它那个服务器的最新版本、没被删，就替换；某个服务器有版本被删，就再问一次它的最新版本，没了就从镜像里删掉。
- 每条进镜像前先核：客户端要读的字段在、`$schema` 指的官方 schema 过得了；过不了的不收、在运行日志里列名字。
- 服务器没变就不提交。
- 客户端怎么读：先读 `mcp/servers.json`（`count`、每份的 `count` 与 `sha256`），再按需读分片；按 `sha256` 判断分片变没变、要不要重新下。
- 官方注册表只核了「命名空间归谁」，没核代码安全：镜像只用来**发现**，装什么由人决定。

## 模型事实表

- 链路：上游 `anomalyco/models.dev` → 我们的 fork `lannerk/models.dev`（每周 `frey-sync` 开 PR：价格变动超过 30%、模型被删、新模型列在描述里，人看过再合进 `dev`；我们的修正只放 fork 的 `frey/overrides/`）→ 这里每周 `models-facts.yml` 从 fork 的 `dev` 生成 `catalog/models-facts.json` → 客户端 `frey models refresh`（或打开 `models.auto_refresh`）。
- 手动跑一遍：`git clone -b dev https://github.com/lannerk/models.dev .fork && bash scripts/build_models_facts.sh .fork`（要装 jsonschema）。

## 加一条

- **skill**：在 Frey 里 `frey skills add <来源>` 装上、真用一次，再往 `skills/index.json` 加一条（`verified` 写日期、Frey 版本、提交号）。
- **MCP 服务器**：在 Frey 里 `frey connectors add <注册表名>` 跑通（工具列得出来、调一个工具成功）后，往 `mcp/curated.json` 加一条，`connector` 照 Frey 写进 `~/.frey/connectors.toml` 的那一段抄（凭据不写）。
- **插件**：兼容的直接推荐，不要求先真用一次（需求方 2026-11-13，Frey AD162 ④）。兼容＝插件包过 `strict` 校验、在 Frey 里 `frey plugins add` 装得上、`frey plugins list` 里它的各部分没有「不支持」。之后往对应的 `marketplace.json` 加一条（`name`、`source`、`description`、`version`、`category`、`policy`；要置顶加 `tags: ["recommended"]`）。`frey/marketplace.json` 里的条目就是 Frey 的**精选**：装时不带「来源未验证」，`plugins.allow_third_party` 关着也能装（T-0132）。别人仓里的插件钉 `sha` 指过去（整个仓就是一个插件用 `github`，仓里的一个子目录用 `git-subdir`），不拷进本仓。

- **本地模型**：每周一 `local-models.yml` 出一份草稿（Actions 的产物 `local-models-draft`：`local-models.draft.json`、`review.md`、`review.json`）；也可以本地 `python3 scripts/local_models.py draft --out draft [--repo chat=<owner>/<name> …]`。读 `review.md`：改过的副本（abliterated、uncensored 这类）、许可写成 conditional 的、文件挑得不对的，在草稿里改或不要；`recommended` 只给开放许可、自己愿意推荐的；然后 `python3 scripts/local_models.py promote draft/local-models.draft.json --pick <id> … --into catalog/local-models.json`，先在 Frey 仓改随包那份，再推到这里。语音识别一类只列不装（llama.cpp 的服务端只在 `/v1/realtime` 上转写）；语音合成要有编解码器（`mmproj`）才进可装的。

改完本地跑一次 `python3 scripts/test_sync_mcp.py`（装了 jsonschema 才会核 schema）。

## 跟版本

钉了版本的条目不追每一次提交；要升的时候把「加一条」那几样重新过一遍，再改钉的版本：

- `mattpocock-skills`（插件）：只跟它的小版本号（1.3 → 1.4 这种）；周一更新这个仓时看一眼它 `.claude-plugin/plugin.json` 的 `version`（Frey T-0237）。
- `forma`（技能）与 `io.github.wrong-nebula/forma`（MCP）：**升之前重核许可和命令**——它开仓三天内许可从 MIT 改成了 GPL-3.0，早先文档里的 `npx -y forma-3d-mcp` 也装不上（npm 上没有这个包，只是 `forma-3d` 里的一个命令）（Frey T-0238）。
- `org.blender/mcp-server`：跟 Blender Lab 的发布标签；它不在 PyPI 上，PyPI 上同名的 `blender-mcp` 是社区那个，别换成它（Frey T-0238）。
- `ponytail`（技能，只取 `skills/ponytail` 一个目录）：不追每一次提交；升之前先看它改了什么，再用 Frey 的 24 题常设评测开和不开各跑一遍（`frey eval run --suite core --model deepseek-flash`，开的那遍 `--home-from` 一个只装了它的 home），通过率不掉才改钉的提交，描述里的数跟着换（Frey T-0255）。dev-win 上按 git 地址装时 `git fetch` 60 秒没动静，改用 GitHub 的 zip（`https://codeload.github.com/DietrichGebert/ponytail/zip/<提交> --skill ponytail`）装上的，两条路装的是同一个 `SKILL.md`。

## 维护

这个仓的骨架在 Frey 的私有仓 `ops/release/agent-catalog/`，在那里改、再推到这里（`mcp/servers*` 由 Actions 生成，不在骨架里）。
