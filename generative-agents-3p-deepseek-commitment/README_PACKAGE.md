# generative-agents-3p-deepseek-commitment

这是 3 人底稿（`base_the_ville_isabella_maria_klaus`）+ DeepSeek API 的**创新版**。

在原论文框架上增加了：
- 承诺/意向表（与记忆流分开，状态含 heard / interested / committed / cancelled / completed / missed）
- 薄环境约束检查（营业时间、单人卫生间等）
- 承诺评估日志（JSONL）

用法见 `DEEPSEEK_SETUP.md` 和 `COMMITMENT.md`。密钥从环境变量 `DEEPSEEK_API_KEY` 读取，不要写入代码。

本包为控制体积，去掉了前端不会加载的官方封面和未引用地图素材源目录，不影响 3 人模拟显示。
