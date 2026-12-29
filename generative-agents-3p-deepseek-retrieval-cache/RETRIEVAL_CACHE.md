# 检索语义缓存与调用计数（Retrieval Cache + Token/Call Counters）

在官方 Generative Agents（Reverie）认知循环里，**不改** perceive → memory stream → retrieve → plan/reflect → act，只在 `new_retrieve` 入口加一层轻量语义缓存，并记录检索命中与 LLM 调用次数。这一版是逻辑实现，**尚未跑仿真实验，也没有调用 DeepSeek**。

本包不含承诺机制。检索缓存与承诺机制相互独立，可分别加在官方框架上。

## 开关与超参数

配置写在 `reverie/backend_server/utils.py`（可由 `utils.py.example` 复制），也可用环境变量覆盖：

| 变量 | 默认 | 含义 |
| --- | --- | --- |
| `USE_RETRIEVAL_CACHE` | `1`（开启） | `0` / `false` / `off` 时走官方 `new_retrieve`，用于基线对比 |
| `RETRIEVAL_CACHE_THRESHOLD` | `0.90` | 查询嵌入余弦相似度阈值，建议在 0.85–0.95 之间扫 |
| `RETRIEVAL_CACHE_MAX_SIZE` | `128` | 每个智能体的 LRU 容量 |
| `RETRIEVAL_CACHE_TTL_SEC` | `3600` | 缓存条目墙钟过期时间（秒） |

对比实验：基线设 `USE_RETRIEVAL_CACHE=0`，实验组保持默认开启（或扫阈值）。密钥仍然只从 `DEEPSEEK_API_KEY` 读取。

## 缓存如何工作

1. 缓存按智能体隔离（键为 `persona.name`），条目为「查询嵌入 → 官方检索返回的记忆 `node_id` 列表（按分数从高到低）」以及写入时的记忆流指纹。
2. 新查询先用官方同一条本地 MiniLM 路径嵌入（`sentence-transformers/all-MiniLM-L6-v2`，`get_embedding`），与该智能体已缓存查询做余弦相似度。
3. 最大相似度 ≥ 阈值则尝试命中：解析 ID 为当前 `ConceptNode`，更新 `last_accessed`，**跳过** recency / relevance / importance 加权打分。
4. 未命中则调用原版 `new_retrieve_official`（`gw=[0.5, 3, 2]`，默认 `n_count=30`），再把结果写回缓存。
5. 本实现**不**在命中时跳过后续 LLM 调用（文档里那一步是可选且有风险的）；缓存只跳过完整检索打分，记忆仍交回原来的 plan / reflect / converse 调用方。

### 失效规则（避免脏 ID）

出现以下任一情况时，丢弃该条目并按未命中处理，**不会**返回已删除或不存在的记忆，也不会在记忆流已变化时盲目复用旧列表：

1. **ID 无法解析**：任一缓存 `node_id` 不在 `persona.a_mem.id_to_node` 中。不返回残缺列表。
2. **记忆流变化**：对非 idle 记忆（与官方检索相同的过滤：`seq_event + seq_thought`，`"idle" not in embedding_key`）计算指纹（数量 + ID 序列）。新增、删除或替换都会使指纹变化，从而失效。因此记忆流增长后不会漏掉新写入的候选记忆。
3. **TTL**：超过 `RETRIEVAL_CACHE_TTL_SEC`。
4. **LRU**：超出每智能体容量时淘汰最久未使用的条目。
5. **n_count**：仅当缓存条目的 `n_count` ≥ 本次请求时才可命中，并截取前 n 条（写入顺序即官方分数序）。

`last_accessed` 单独变化不会使条目失效。这是有意的折中：在记忆 ID 集合不变时，相似查询可以复用上次的 top-n，即使时近性权重可能造成轻微重排。命中时仍会把返回节点的 `last_accessed` 更新为当前模拟时间。

零向量或长度不一致的嵌入，余弦相似度视为 `0.0`，不会误命中。空缓存、空查询按未命中处理。

## 日志位置

目录 `reverie/backend_server/logs/` 已被 gitignore。JSONL 文件：

- `retrieve_cache.jsonl`：每次按 focal point 的检索。字段包括 `persona`、`hit`、`similarity`、`threshold`、`latency_ms`、`reason`（如 `hit` / `empty_cache` / `below_threshold` / `stale_stream` / `stale_missing_ids` / `expired` / `disabled`）、`focal_preview`、`sim_time`、`cache_enabled`。
- `llm_usage.jsonl`：每次聊天补全（挂钩在 `gpt_structure._chat_completion`）。记录 `prompt_tokens` / `completion_tokens` / `total_tokens`（仅当 API 返回 `usage`；否则为 `null`）、`call_index` 与累计次数。不把未返回的 usage 编造成 token 数。日志中不含 API 密钥。

关闭缓存时，检索仍会写 `hit=false, reason=disabled` 的延迟日志，方便基线对比；检索结果与官方实现相同。

## 代码入口

- 新模块：`reverie/backend_server/persona/cognitive_modules/retrieve_cache.py`
- 计数器：`reverie/backend_server/persona/cognitive_modules/token_counter.py`
- 挂钩：`retrieve.py` 中的 `new_retrieve`；未改 prompt 或规划 / 反思 / 行动逻辑。
- 离线逻辑测试（不加载仿真、不调用 DeepSeek、不下载 MiniLM）：`reverie/backend_server/tests/test_retrieve_cache.py`

运行测试（在 `reverie/backend_server` 下）：

```bash
python tests/test_retrieve_cache.py
```
