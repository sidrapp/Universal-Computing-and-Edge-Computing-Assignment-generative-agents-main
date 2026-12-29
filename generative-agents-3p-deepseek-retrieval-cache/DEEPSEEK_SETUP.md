# DeepSeek 三人对跑说明

这份代码从官方 [Generative Agents](https://github.com/joonspk-research/generative_agents)（UIST 2023，Reverie 仿真）整理而来，**只改了 DeepSeek API 适配和少量运行修复**，不含后续的承诺机制、约束检查或评估日志。检索仍使用原版 `new_retrieve`（recency + importance + MiniLM 余弦相似度）。

本压缩包只带官方 3 人底稿 `base_the_ville_isabella_maria_klaus`（Isabella Rodriguez、Maria Lopez、Klaus Mueller）。完整官方仓库里还有 25 人底稿 `base_the_ville_n25`，以及用于回放演示的 `July1_the_ville_isabella_maria_klaus-step-3-*` 预计算结果，本包为控制体积未收录。

## DeepSeek 适配说明

- 聊天调用走 OpenAI 兼容接口 `https://api.deepseek.com`，默认模型为 `deepseek-flash`。可用环境变量 `DEEPSEEK_CHAT_MODEL` 换成其他模型。
- 密钥**只**从环境变量 `DEEPSEEK_API_KEY` 读取，不要写进 `utils.py` 或其他文件。
- 如需改接口地址，设置 `DEEPSEEK_API_BASE`（默认已是 `https://api.deepseek.com`）。
- 记忆检索使用本地模型 `sentence-transformers/all-MiniLM-L6-v2`（DeepSeek 没有公开的 embeddings 接口）。首次运行会下载该模型，请保证网络畅通。
- `openai` 依赖版本为官方锁定的 `openai==0.27.0`。
- `load history` 时会临时使用模拟时间，但不会提前把角色的 `curr_time` 写死，以免跳过第一天日程规划。
- 写入行动结果前会自动创建 `movement/` 目录。

`reverie/backend_server/utils.py` 与 `utils.py.example` 内容相同，已按上述方式配置好。该文件在官方 `.gitignore` 中被忽略；若你自行用 git 管理，请不要把填了密钥的版本提交进去。

## 运行前准备

1. 使用 **Python 3.9**（官方依赖按 3.9 测试，推荐 3.9.12）。
2. 建立虚拟环境并安装依赖：

```bash
python3.9 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt` 已在官方列表末尾加入 `sentence-transformers>=2.2.0`。

3. 导出密钥（把下面换成你自己的密钥，不要把密钥写进仓库）：

```bash
export DEEPSEEK_API_KEY=你的密钥
```

4. 若本地没有 `reverie/backend_server/utils.py`，复制示例文件：

```bash
cp reverie/backend_server/utils.py.example reverie/backend_server/utils.py
```

本压缩包已包含该文件。

## 启动前端与后端

需要同时开两个终端。

**终端 1：Django 环境服务器**

```bash
cd environment/frontend_server
python manage.py runserver
```

浏览器打开 http://127.0.0.1:8000/ ，看到环境服务器已启动即可。建议使用 Chrome 或 Safari。保持该终端不要关。

**终端 2：Reverie 仿真服务器**

```bash
cd reverie/backend_server
python reverie.py
```

提示 `Enter the name of the forked simulation:` 时输入：

```
base_the_ville_isabella_maria_klaus
```

提示 `Enter the name of the new simulation:` 时输入一个新名字，例如 `test-simulation`。不要直接改写底稿目录。

然后打开 http://127.0.0.1:8000/simulator_home ，在仿真服务器提示 `Enter option:` 后可以：

- `call -- load history the_ville/agent_history_init_n3.csv`：载入 3 人初始历史（可选，但建议在首次 `run` 前执行）
- `run 10`：推进 10 步（每步对应游戏内 10 秒）
- `fin`：保存并退出
- `exit`：不保存退出

更完整的操作说明见官方 `README.md`。


## 检索语义缓存与调用计数

在官方 `new_retrieve` 入口加了一层可选的语义缓存。每个角色单独缓存，不会全员共用。默认开启，基线对比时设 `USE_RETRIEVAL_CACHE=0`。阈值默认 `0.90`（`RETRIEVAL_CACHE_THRESHOLD`）。日志在 `reverie/backend_server/logs/retrieve_cache.jsonl` 与 `llm_usage.jsonl`。这一层只跳过检索打分，不跳过后续 LLM，也不改认知架构。完整规则见 `RETRIEVAL_CACHE.md`。

## 注意

- 不要把 API 密钥、虚拟环境或运行产生的 `storage/` 模拟数据提交进仓库。
- 本包不含承诺机制（`intention_store` / `commitment` / `constraint_check` / `eval_log`）。本包在官方检索入口加了语义缓存和调用计数，说明见 `RETRIEVAL_CACHE.md`。
- 本包未包含官方 25 人底稿和预计算回放数据；如需这些内容，请到官方仓库获取。

## 关于压缩包体量
为把附件控制在 25 MB 以内，本包去掉了运行时不会加载的官方素材：仓库封面 `cover.png`、未引用的 tileset 源目录 `Cute RPG World 40 usd packet`、未使用的 `Interiors_32x32_full.png`，以及旧地图 `the_ville_dec31.json` / `the_ville_old.json`。前端实际加载的是 `the_ville_jan7.json` 和对应 tileset，模拟可以正常显示。若需要完整素材，可从官方仓库补回。
