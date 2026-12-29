# DeepSeek 适配

这份代码从官方 [Generative Agents](https://github.com/joonspk-research/generative_agents)（UIST 2023）拉出，聊天调用改走 [DeepSeek API](https://api-docs.deepseek.com/)。检索仍使用原版 `new_retrieve`。

## DeepSeek

- 聊天调用走 OpenAI 兼容接口 `https://api.deepseek.com`，模型默认 `deepseek-flash`。可用 `DEEPSEEK_CHAT_MODEL` 改成其他模型。
- 密钥只从环境变量 `DEEPSEEK_API_KEY` 读取，不要写进 `utils.py` 或其他文件。可把 `reverie/backend_server/utils.py.example` 复制为 `utils.py`（该文件已被 gitignore）。
- 如需改接口地址，设置 `DEEPSEEK_API_BASE`。
- 记忆检索仍用本地 `sentence-transformers/all-MiniLM-L6-v2`。
- `load history` 时会临时使用模拟时间，但不会提前写入角色的 `curr_time`，以免跳过第一天日程规划。
- 写入行动结果前会自动创建 `movement/` 目录。

## 运行前

1. 使用 Python 3.9（官方依赖需要这个版本）。
2. 安装 `requirements.txt`（其中已加入 `sentence-transformers`）。
3. 导出环境变量：`export DEEPSEEK_API_KEY=你的密钥`
4. 如尚未生成 `utils.py`，执行：
   `cp reverie/backend_server/utils.py.example reverie/backend_server/utils.py`
5. 按官方 README 启动前端 `manage.py runserver`，再运行 `reverie/backend_server/reverie.py`。
6. 从 `base_the_ville_isabella_maria_klaus` 分叉出新模拟，再执行：
   `call -- load history the_ville/agent_history_init_n3.csv`
7. 打开 `http://127.0.0.1:8000/simulator_home` 后，用 `run N` 推进步数。

不要把 API 密钥、虚拟环境或运行中的 `storage/` 模拟数据提交进仓库。

## 承诺管理、约束检查与评估日志

默认开启，可用环境变量关闭：

- `USE_COMMITMENT=0` 关闭未来意图表和日程注入
- `USE_CONSTRAINT_CHECK=0` 关闭营业时间 / 单人隔间检查

意图表单独保存在角色的 `bootstrap_memory/intentions.json`，不是记忆流。对话或 `load history` 里出现邀请、答应、取消等线索时才会调用一次分类（节省 token）；邀请本身只会记成 `heard` / `interested`，不会自动升成 `committed`。

已承诺事项会写入当天 `daily_req`，并强制插入 1440 分钟日程。出发前约 15 分钟会打断当前动作。约束不通过时改为原地等待 10 分钟。事件追加写入 `reverie/backend_server/logs/commitment_eval.jsonl`（该目录已被 gitignore）。

更完整的说明见 `COMMITMENT.md`。
