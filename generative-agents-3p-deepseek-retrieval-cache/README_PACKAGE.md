# generative-agents-3p-deepseek-retrieval-cache

这是 3 人底稿（`base_the_ville_isabella_maria_klaus`）+ DeepSeek API 的**检索语义缓存版**。

在原论文框架的检索入口加了：
- 按角色隔离的语义缓存（相似查询直接复用上次的记忆 ID，跳过完整打分）
- LLM 调用次数与 token 日志

不含承诺机制。用法见 `DEEPSEEK_SETUP.md` 和 `RETRIEVAL_CACHE.md`。密钥从环境变量 `DEEPSEEK_API_KEY` 读取，不要写入代码。

关掉缓存、与原框架对比时设置：`export USE_RETRIEVAL_CACHE=0`
