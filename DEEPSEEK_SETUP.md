# DeepSeek 适配说明

这份仓库基于官方 [Generative Agents](https://github.com/joonspk-research/generative_agents)（UIST 2023），并改成用 DeepSeek 的 Chat API 跑三人实时模拟。

## 和官方代码的主要差别

- 聊天调用走 `https://api.deepseek.com`，模型默认 `deepseek-flash`，并关闭 thinking，避免短回复被推理占用。
- 密钥只从环境变量 `DEEPSEEK_API_KEY` 读取，不要写进 `utils.py` 或其他文件。
- DeepSeek 没有公开 embeddings 接口，记忆检索改用本地 `sentence-transformers/all-MiniLM-L6-v2`。
- `load history` 时会临时使用模拟时间，但不会提前写入角色的 `curr_time`，以免跳过第一天日程规划。
- 写入行动结果前会自动创建 `movement/` 目录。

## 运行前

1. 使用 Python 3.9（官方依赖需要这个版本）。
2. 安装依赖，并额外安装 `sentence-transformers`。
3. 导出环境变量：`export DEEPSEEK_API_KEY=你的密钥`
4. 按官方 README 启动前端 `manage.py runserver`，再运行 `reverie/backend_server/reverie.py`。
5. 从 `base_the_ville_isabella_maria_klaus` 分叉出新模拟，再执行：
   `call -- load history the_ville/agent_history_init_n3.csv`
6. 打开 `http://127.0.0.1:8000/simulator_home` 后，用 `run N` 推进步数。

不要把 API 密钥、`.venv` 或运行中的 `storage/` 模拟数据提交进仓库。
