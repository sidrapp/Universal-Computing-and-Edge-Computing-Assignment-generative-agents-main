# Packages / 附加代码包

The root of this repository is the existing DeepSeek-adapted simulation (`README.md`, `DEEPSEEK_SETUP.md`, `environment/`, `reverie/`). Three self-contained packages sit beside it.

本仓库根目录仍是现有的 DeepSeek 适配仿真。下面三个目录是另外放进来的完整代码包，互不覆盖。

## `generative-agents-3p-deepseek/`

Official Generative Agents / Reverie framework, adapted only for the DeepSeek chat API. It uses the official 3-person base `base_the_ville_isabella_maria_klaus` (Isabella Rodriguez, Maria Lopez, Klaus Mueller).

官方 Generative Agents / Reverie 原框架，仅做 DeepSeek API 适配。使用官方 3 人底稿 `base_the_ville_isabella_maria_klaus`（Isabella Rodriguez、Maria Lopez、Klaus Mueller）。

Setup: [`generative-agents-3p-deepseek/DEEPSEEK_SETUP.md`](generative-agents-3p-deepseek/DEEPSEEK_SETUP.md).

## `generative-agents-3p-deepseek-commitment/`

The same 3-person DeepSeek setup, plus the research additions: a future-intention / commitment table kept separate from the memory stream, thin environment constraint checks, and JSONL evaluation logs.

同一套 3 人 DeepSeek 仿真，并加上研究改动：与记忆流分开的未来意向 / 承诺表、薄环境约束检查，以及 JSONL 评估日志。

Setup: [`generative-agents-3p-deepseek-commitment/DEEPSEEK_SETUP.md`](generative-agents-3p-deepseek-commitment/DEEPSEEK_SETUP.md), [`COMMITMENT.md`](generative-agents-3p-deepseek-commitment/COMMITMENT.md), [`README_PACKAGE.md`](generative-agents-3p-deepseek-commitment/README_PACKAGE.md).

## `generative-agents-3p-deepseek-retrieval-cache/`

The same 3-person DeepSeek baseline (`base_the_ville_isabella_maria_klaus`), plus a per-persona semantic cache around official `new_retrieve` and token/call counters. It does not include the commitment, constraint, or eval-log work. `USE_RETRIEVAL_CACHE` defaults to on; set it to `0` for official retrieve. The similarity threshold defaults to `0.90`.

同一套 3 人 DeepSeek 基线，并在官方 `new_retrieve` 外包了一层按角色隔离的语义检索缓存和 token / 调用计数。不含承诺表、环境约束或评估日志。`USE_RETRIEVAL_CACHE` 默认开启，设为 `0` 即走官方检索。相似度阈值默认 `0.90`。

Setup: [`DEEPSEEK_SETUP.md`](generative-agents-3p-deepseek-retrieval-cache/DEEPSEEK_SETUP.md), [`RETRIEVAL_CACHE.md`](generative-agents-3p-deepseek-retrieval-cache/RETRIEVAL_CACHE.md), [`README_PACKAGE.md`](generative-agents-3p-deepseek-retrieval-cache/README_PACKAGE.md).

All three packages read `DEEPSEEK_API_KEY` from the environment. The tracked config is `reverie/backend_server/utils.py.example` (same contents as a local `utils.py`). Copy that example to `utils.py` before running if the file is missing.

三个包都只从环境变量 `DEEPSEEK_API_KEY` 读取密钥。仓库里跟踪的是 `reverie/backend_server/utils.py.example`；若本地没有 `utils.py`，运行前复制该示例即可。
