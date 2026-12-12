# 候选去重证据

脚本接收候选数组的 JSON，输出 JSON 判定。先从原帧提取行位置和上下文，再交给脚本。保持原始昵称与正文在明细中可追溯。对昵称前数字，只有确认是界面徽章时才在输入候选里使用清理后的昵称。

```bash
python3 scripts/audit_pairs.py candidates.json > decisions.json
```

```json
[
  {
    "first": {"id": "A", "nickname": "示例甲", "body": "0001加油", "first_ms": 300, "last_ms": 750, "proof_ms": 400},
    "second": {"id": "B", "nickname": "示例甲", "body": "0001加油", "first_ms": 780, "last_ms": 1000, "proof_ms": 900},
    "line_height_px": 38,
    "frames": [
      {"ms": 400, "positions_px": [480], "neighbors": {"above": "邻行的规范化昵称和正文键"}},
      {"ms": 650, "positions_px": [434], "neighbors": {"above": "邻行的规范化昵称和正文键"}},
      {"ms": 900, "positions_px": [389], "neighbors": {"above": "邻行的规范化昵称和正文键"}}
    ]
  }
]
```

`positions_px` 自上而下取目标评论首行位置。数组里多项代表原帧中可分辨的独立气泡或行，不能用同一个气泡的换行填充。数组为空表示已观察但未识别目标。单帧漏识别后位置回跳不能证明重发。两侧邻行都改变且位置明显下移时才建议分计，否则先查原帧。`neighbors` 的 `above` 和 `below` 是目标上下最近的独立评论键，含昵称和正文，缺失时可留空。`ms` 用原视频偏移，跨段转成同一坐标。

输出 `merge_candidate` 表示有足够的初步证据，核看两张证据帧再应用。`keep_separate` 表示有同屏分列、重新从底部出现等依据。`review` 表示证据不足，原记录保留。可用原帧人工判断覆盖脚本候选，但须在报告的复核表写清理由。

批量应用时先检查合并链。若链内任意两条已有原帧分列或明确重发证据，整组回到复核。报表去重差额按删除的唯一记录 ID 计算。
