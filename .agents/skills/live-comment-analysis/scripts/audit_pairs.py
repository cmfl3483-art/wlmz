#!/usr/bin/env python3
"""Check whether same-text candidates have physical continuity in supplied video observations."""

import argparse
import json
import math
from pathlib import Path
import unicodedata


def normalize(text):
    if not isinstance(text, str):
        raise ValueError('昵称、正文和邻行键必须是文本')
    return ''.join(unicodedata.normalize('NFKC', text).split())


def integer(value, label):
    if type(value) is not int or value < 0:
        raise ValueError(f'{label} 必须是非负整数毫秒')
    return value


def position(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError('位置和行高必须是非负有限像素')
    return value


def event(data):
    first = integer(data['first_ms'], 'first_ms')
    proof = integer(data['proof_ms'], 'proof_ms')
    last = integer(data['last_ms'], 'last_ms')
    if not first <= proof <= last:
        raise ValueError('证据帧必须位于记录的初见和末见之间')
    if not isinstance(data['id'], str) or not data['id'].strip():
        raise ValueError('记录 ID 必须是非空文本')
    return first, last, proof, normalize(data['nickname']), normalize(data['body'])


def observations(frames, start, end):
    selected = []
    visited = set()
    for frame in frames:
        time = integer(frame['ms'], 'frames[].ms')
        if time in visited:
            raise ValueError('同一原帧的多个 OCR 结果需先合成一份物理观察')
        visited.add(time)
        if start <= time <= end:
            positions = sorted(position(y) for y in frame['positions_px'])
            context = frame.get('neighbors', {})
            nearby = {name: normalize(context.get(name, '')) for name in ('above', 'below')}
            selected.append((time, positions, nearby))
    return sorted(selected, key=lambda item: item[0])


def classify(pair):
    a, b = pair['first'], pair['second']
    if a['id'] == b['id']:
        raise ValueError('候选必须引用两条不同的记录')
    t1, end1, proof1, name1, text1 = event(a)
    t2, end2, proof2, name2, text2 = event(b)
    line = position(pair['line_height_px'])
    if line == 0:
        raise ValueError('估算行高必须大于零')
    ids = [a['id'], b['id']]

    def result(decision, reason, witness=None):
        return dict(ids=ids, decision=decision, reason=reason, witness_ms=witness,
                    proposed_keep_id=min(((t1, a['id']), (t2, b['id'])))[1] if decision == 'merge_candidate' else None)

    if not name1 or not text1 or (name1, text1) != (name2, text2):
        return result('review', '昵称或正文缺失或不一致，需查原帧')

    start, end = sorted((proof1, proof2))
    frames = observations(pair['frames'], min(t1, t2), max(end1, end2))
    for time, locations, _ in frames:
        if any(y1 - y0 >= line * .7 for y0, y1 in zip(locations, locations[1:])):
            return result('keep_separate', '同一帧可见两条独立且同昵称同正文的行', time)

    bridge = [row for row in frames if start <= row[0] <= end]
    if any(len(row[1]) > 1 for row in bridge):
        return result('review', '目标位置过近，需查原帧确认是否独立显示')
    visible = [row for row in bridge if len(row[1]) == 1]
    for left, right in zip(visible, visible[1:]):
        downward = right[1][0] - left[1][0] >= line * 1.5
        context_changed = all(left[2][k] and right[2][k] and left[2][k] != right[2][k] for k in ('above', 'below'))
        if downward and context_changed:
            return result('keep_separate', '目标行位置显著下移且上下两侧邻行均改变，支持独立发言', right[0])

    if len(visible) < 2 or visible[0][0] != start or visible[-1][0] != end or end - start > 3200:
        return result('review', '两侧证据帧或滚动间隔缺少有效观察')
    if any(not positions for _, positions, _ in bridge):
        return result('review', '中间帧目标行缺失，需确认是遮挡还是重新发言')
    interval = max(b_frame[0] - a_frame[0] for a_frame, b_frame in zip(visible, visible[1:]))
    stationary_or_up = all(b_frame[1][0] - a_frame[1][0] <= line * .55
                           for a_frame, b_frame in zip(visible, visible[1:]))
    if interval > 800 or not stationary_or_up:
        return result('review', '滚动轨迹不够连续或位置向下回跳')
    before, after = visible[0], visible[-1]
    anchor = any(before[2][k] and before[2][k] == after[2][k] for k in ('above', 'below'))
    upward_trace = len(visible) >= 3 and before[1][0] - after[1][0] >= line * .7
    if anchor:
        return result('merge_candidate', '目标行持续显示，且至少一侧相邻评论保持一致')
    if upward_trace:
        return result('merge_candidate', '至少三帧观察支持同一行连续向上滚动')
    return result('review', '只有昵称正文相同，缺少连续位置或相邻评论证据')


def self_test():
    first = dict(id='segment-1-A', nickname='示例甲', body='００００１', first_ms=100, last_ms=540, proof_ms=300)
    second = dict(id='segment-2-B', nickname=' 示例甲 ', body='00001', first_ms=610, last_ms=1450, proof_ms=900)
    pair = dict(first=first, second=second, line_height_px=40)

    def verdict(*frames):
        return classify(dict(pair, frames=list(frames)))

    def frame(ms, positions, above='', below=''):
        return dict(ms=ms, positions_px=positions, neighbors=dict(above=above, below=below))

    merged = verdict(frame(300, [480], '邻行'), frame(650, [421], '邻行'), frame(900, [365], '邻行'))
    assert (merged['decision'], merged['proposed_keep_id']) == ('merge_candidate', 'segment-1-A')
    assert verdict(frame(300, [480]), frame(650, [421]), frame(900, [365]))['decision'] == 'merge_candidate'
    assert verdict(frame(300, [300]), frame(600, [266, 480]), frame(900, [390]))['decision'] == 'keep_separate'
    assert verdict(frame(300, [226], '甲', '乙'), frame(600, []), frame(900, [480], '丙', '丁'))['decision'] == 'keep_separate'
    assert verdict(frame(300, [226], '甲', '乙'), frame(600, []), frame(900, [480], '甲', '乙'))['decision'] == 'review'
    assert verdict(frame(300, [226]), frame(600, []), frame(900, [480]))['decision'] == 'review'
    assert verdict(frame(300, [420], '甲'), frame(600, [410, 413]), frame(900, [400], '甲'))['decision'] == 'review'
    assert verdict(frame(300, [400]), frame(900, [400]))['decision'] == 'review'
    assert verdict(frame(300, [480], '邻行'), frame(600, []), frame(900, [390], '邻行'))['decision'] == 'review'
    assert classify({**pair, 'second': {**second, 'nickname': ''}, 'frames': []})['decision'] == 'review'
    print('PASS: continuous scroll, duplicate across a boundary, simultaneous repeats, re-entry, obscured line, missing nickname')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', nargs='?', type=Path)
    parser.add_argument('--self-test', action='store_true')
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return
    if args.input is None:
        parser.error('provide the JSON candidate file or run --self-test')
    try:
        payload = json.loads(args.input.read_text(encoding='utf-8'))
        if not isinstance(payload, list):
            raise ValueError('输入必须为候选 JSON 数组')
        verdicts = [classify(pair) for pair in payload]
    except (OSError, KeyError, TypeError, ValueError) as exc:
        parser.exit(2, f'无法判定候选，输入无效。{exc}\n')
    print(json.dumps(verdicts, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
