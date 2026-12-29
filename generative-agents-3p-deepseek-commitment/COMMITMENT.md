# 承诺管理与评估（方向 2、5、8）

这是加在官方规划 / 执行流程上的一层：长期一致性靠单独管理“未来要做的事”，而不是只检索过去的记忆。

## 做了什么

1. **未来意图表**（`persona/memory_structures/intention_store.py`）
   - 与记忆流分开，状态为 `heard` / `interested` / `committed` / `cancelled` / `completed` / `missed`。
   - 邀请不会自动变成承诺；只有明确答应或约定时才会 `allow_promote` 升到 `committed`。
   - 随角色存到 `bootstrap_memory/intentions.json`。

2. **识别、触发、冲突**（`persona/cognitive_modules/commitment.py`）
   - 对话（`_chat_react` 之后）和 `load history` / whisper 之后抽取意图。
   - 先用关键词门控（invite、party、promise、cancel 等），命中才调用一次短 JSON 分类，避免每句对话都打模型。
   - 当天已承诺事项写入 `daily_req`，并在小时日程生成后强制插入对应时间块，全天仍合计 1440 分钟；防止模型漏排。
   - 出发前约 15 分钟若当前动作会挡住赴约，则打断并改去承诺地点（地点从空间记忆匹配，不另耗 token）。匹配不到地址时只记日志，等下一轮正常规划。
   - 冲突时保留已承诺事项，记录 `conflict_detected`；取消或改期会记下需要通知的对象（`notify_needed`），第一版不做完整协商对话。
   - 超过结束时间仍未执行则标为 `missed`。

3. **薄环境约束**（`persona/cognitive_modules/constraint_check.py`）
   - 只检查营业时间（Hobbs Cafe、Willows、药房、Harvey Oak、Rose and Crown、Oak Hill College、图书馆）和单人隔间（bathroom / toilet / restroom / shower 已被他人占用）。
   - 住所豁免营业时间：地址含 `dorm for` 或 `apartment`（例如 `Dorm for Oak Hill College`）不套用 PLACE_HOURS。`oak hill college` 只匹配冒号分隔后的精确 sector，宿舍因此不会继承校园时段。
   - 不可行则改为在当前格子等待 10 分钟，并记 `constraint_blocked`。
   - 不读取角色看不到的全局世界状态。

4. **评估日志**（`persona/cognitive_modules/eval_log.py`）
   - JSONL：`reverie/backend_server/logs/commitment_eval.jsonl`
   - 事件包括意图创建 / 更新 / 取消 / 改期、日程注入、日程插入、触发、冲突、未完成错过、完成、需通知、约束阻断等，便于事后统计履行、守时、合理取消、及时通知和误执行旧计划。

## 开关

`utils.py` 中默认开启，也可用环境变量关闭：

- `USE_COMMITMENT=0`
- `USE_CONSTRAINT_CHECK=0`

## 没有做的

人格建模、记忆压缩、模型路由，以及完整的多轮协商对话，都不在这一版里。也没有再跑消耗 token 的完整仿真；要验证行为，用带邀请的 history 跑短模拟，然后看 `intentions.json` 和评估日志即可。
