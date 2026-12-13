from collections import Counter, defaultdict
from difflib import SequenceMatcher
import re
import unicodedata

notice_patterns = {
    '进场': re.compile(r'来了(?:\s*[·•・：:，,。]|\s*(?:来自|你的粉丝|关注|在[\u3400-\u9fff]{2,7}[市区县]|评论活跃)|\s*$)|[进加][入到](?:了)?直播间'),
    '点赞': re.compile(r'为你点赞了|点赞了你的直播|给主播点了赞|赞了直播间'),
    '送礼': re.compile(r'送\s*出|赠送(?:了)?|送了(?:个|份)'),
    '关注': re.compile(r'关注了(?:主播|你|本直播间)|成为了你的粉丝'),
    '预约': re.compile(r'预约了(?:你的)?(?:下一场|下场|直播)|预约成功'),
    '分享': re.compile(r'分享了(?:你的)?直播'),
    '加入粉丝团': re.compile(r'加入了(?:你的)?粉丝团'),
    '粉丝团互动': re.compile(r'点亮了(?:你的)?粉丝团|升级了粉丝团'),
}
gift_name = re.compile(r'^(?:送(?:出)?|赠送)\s*(.+)$')
aggregate = re.compile(r'等\s*([0-9]{1,4})\s*人(?:说|[:：])')
overlay = re.compile(r'(?:[123１２３][.、．:]?\s*)?[点点击]{1,2}\s*(?:[小]?[黄黃][心星]|[关關]注|加入粉[丝絲]|加入粉|粉[丝絲]团)')
policy = re.compile(r'严禁|谨防|理性消费|信息安全|直播协议|诈骗|人身攻击|文明发言|直播内容仅供|未成年|平台规则|切勿私下|直播间内交易')
levels = re.compile(r'^\s*(?:[•·●○◉◎◇◆♥♡❤▶@＠©③ⓒ⑦⑨【(（)）〉＞<>\[\]〕丨？?]+\s*)+(?:(?:\d{1,2})\s+)?')
word = re.compile(r'[\W_]+', re.UNICODE)
emoji = re.compile(r'[\U0001f300-\U0001faff\u2764\ufe0f]')


def norm(text):
    return unicodedata.normalize('NFKC', text).strip()


def key(text):
    return word.sub('', norm(text)).lower()


def similar(a, b):
    if a == b:
        return 1.0
    if not a or not b or min(len(a), len(b)) / max(len(a), len(b)) < .43:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def clean_name(text, x):
    text = levels.sub('', text).strip()
    if 30<=x<=65:
        text=re.sub(r'^\d{1,2}(?=[\u3400-\u9fff])','',text)
    if x < 93:
        text=re.sub(r'^\d{1,2}\s*[♥♡❤（(©⑦◆•·@＠]+\s*(?=\D)', '', text)
    if x < 175:
        text=re.sub(r'^[四七⑦Ⓥ©◎][（( ]?舞林[团團國国园団]\s*(?=.{3})','',text)
    if x < 73:
        text = re.sub(r'^\d{1,2}\s+(?=\D)', '', text)
        text = text.lstrip('♥♡❤〉>）)©•·◎◎艾') if text.startswith(('♥','♡','❤','〉','>','）',')','©','•','·','◎')) else text
    return text.strip()


def line_rows(lines):
    groups = []
    for l in lines:
        x, y = l['x'], l['y']
        text = norm(l['text'])
        alt = norm(l.get('alternate') or '')
        text = overlay.sub('', text).strip() if x >= 452 or l['h'] >= 46 else text
        if x+l['w']>=592 and l['h']>=33:
            text=re.sub(r'\s*(?:[123][.、．]?\s*)?[点击]{1,2}关注$', '', text).strip()
        if x > 521 or not text or policy.search(text):
            continue
        if (x < 79 and l['w'] <= 62 and l['h'] < 24 and len(key(text)) <= 4) or (not key(text) and not emoji.search(text)):
            continue
        if text in ('左','右','左1','右1','关注','粉丝团','说点什么','人气榜','刚刚','关注》','赞助','你的粉丝','你的粉絲','评论活跃','新增关注','来自直播预告','来自关注','首条评论'):
            continue
        if max(y, 0) < 216 or y > 562:
            continue
        if ':' not in text and ':' in alt and similar(key(text),key(alt)) >= .86:
            text = alt
        center = y + min(l['h'], 33) / 2
        found = next((g for g in groups if abs(g['center'] - center) <= 11), None)
        value = dict(l, text=text, center=center)
        if found is None:
            groups.append({'center':center,'pieces':[value]})
        else:
            found['pieces'].append(value)
    for group in groups:
        ps = sorted(group['pieces'], key=lambda a: (a['x'], -a['confidence']))
        keep = []
        for r in ps:
            if keep and r['x'] < keep[-1]['x'] + keep[-1]['w'] - 8 and similar(key(r['text']),key(keep[-1]['text'])) >= .78:
                continue
            keep.append(r)
        if not keep:
            continue
        raw = ' '.join(piece['text'] for piece in keep)
        if keep[0]['x'] > 240 and ':' not in raw and not re.fullmatch(r'\d{4,5}',raw):
            continue
        yield min(r['y'] for r in keep), keep[0]['x'], raw, max(r['confidence'] for r in keep), keep


def parse_line(y, x, raw, confidence, pieces):
    text = clean_name(raw, x)
    if not text:
        return None
    kind = '未决文字'
    quality = 'OCR待对原图'
    actor = ''
    body = text
    quantity = None
    if match := aggregate.search(text):
        actor = text[:match.start()].strip()
        body = text[match.end():].lstrip('：: ')
        kind, quality, quantity = '合并评论', '平台多人折叠', int(match[1])
    else:
        found = [(typ, pattern.search(text)) for typ, pattern in notice_patterns.items()]
        tag = next(((typ, m) for typ, m in found if m and m.start() > 0 and ':' not in text[:m.start()]), None)
        if tag:
            kind, match = tag
            actor = text[:match.start()].strip(' ·•')
            if kind == '送礼':
                body = text[match.end():].strip()
                q = re.search(r'[xX×]\s*(\d{1,5})\s*$', body)
                if q:
                    body = body[:q.start()].strip()
                    quantity = int(q[1])
            quality = '可辨互动通知'
        elif ':' in text and x < 245:
            left, _, right = text.partition(':')
            if right.strip() and (not left.strip() or 1 <= len(key(left)) <= 36) and not policy.search(left):
                actor, body = left.strip(), right.strip()
                kind, quality = '评论', '分隔符明确'
            elif 1 <= len(key(left)) <= 36 and not right.strip():
                actor, body = left.strip(), ''
                kind, quality = '评论', '正文缺字或纯表情'
        elif 2 <= len(pieces) and pieces[1]['x'] - pieces[0]['x'] - pieces[0]['w'] >= 12 and x < 163:
            left = clean_name(pieces[0]['text'],x)
            right = ' '.join(z['text'] for z in pieces[1:])
            if 2 <= len(key(left)) <= 24 and len(key(right)) >= 3:
                actor, body = left, right
                kind, quality = '未决文字', '疑似评论分隔符不可辨'
    if not key(text) and not emoji.search(text):
        return None
    if len(key(text)) < 2 and not actor and kind != '评论':
        return None
    lead=re.match(r'^\s*[◆•●◎③©♥·]\s*(\d{1,2})\s+',raw) if x<70 else None
    return dict(y=y, x=x, raw=text, kind=kind, actor=actor, body=body, confidence=confidence,
                user_level=int(lead[1]) if lead else None,
                quality=quality, quantity=quantity, channel='评论区')


def comments_at(scan):
    pending = []
    for y, x, raw, conf, pieces in line_rows(scan['lines']):
        row = parse_line(y,x,raw,conf,pieces)
        if row is None:
            continue
        prior = pending[-1] if pending else None
        wrapped_code=re.fullmatch(r'[0-9]{4,5}',row['body']) and x<=525
        if row['kind']=='未决文字' and (x<37 or wrapped_code) and prior and prior['kind'] in ('评论','合并评论') and 23 <= y-prior.get('bottom',prior['y']) <= (45 if wrapped_code else 44):
            prior['raw'] += ' ' + row['raw']
            prior['body'] = (prior['body'] + ' ' + row['body']).strip()
            prior['bottom'] = y
        else:
            pending.append(row)
    return pending


def gifts_at(scan):
    items=[]
    lines=scan.get('gift') or []
    for y in (65,167):
        descriptions=[l for l in lines if abs(l['y']-y)<26 and 53<=l['x']<236 and gift_name.match(norm(l['text']))]
        if not descriptions:
            continue
        g=min(descriptions,key=lambda l:abs(l['y']-y)); body=gift_name.match(norm(g['text']))[1]
        names=[l for l in lines if 15 <= g['y']-l['y'] <= 48 and 56 <= l['x'] <= 150 and not gift_name.match(norm(l['text']))]
        if not names:
            continue
        user=min(names,key=lambda l:abs(g['y']-32-l['y'])); actor=clean_name(norm(user['text']),user['x'])
        if len(key(actor)) < 1 or len(key(body)) < 2:
            continue
        near=' '.join(norm(l['text']) for l in lines if abs(l['y']-y) <= 32 and 275 <= l['x'] <= 462)
        q=re.search(r'[xX×]\s*(\d{1,5})',near)
        items.append(dict(y=y,x=user['x'],raw=actor+' '+g['text']+(' '+q[0] if q else ''),kind='送礼',actor=actor,body=body,
                          confidence=max(g['confidence'],user['confidence']),quality='礼物浮层展示',quantity=int(q[1]) if q else None,channel='礼物浮层'))
    return items


def possible(observation, prior):
    a=observation; b=prior
    ka = a['key']; kb = b['key']
    if a['kind']=='未决文字' or b['kind']=='未决文字':
        pass
    elif a['kind'] != b['kind']:
        return 0.0
    raw = similar(ka,kb)
    if raw >= .88:
        return raw
    if min(len(ka),len(kb))>=5 and (ka in kb or kb in ka):
        raw=max(raw,.82)
    if a['actor_key'] and b['actor_key'] and a['kind']==b['kind']:
        actor = similar(a['actor_key'], b['actor_key'])
        body = similar(a['body_key'], b['body_key'])
        if actor>=.89 and (body>=.55 or not a['body_key'] or not b['body_key']):
            raw=max(raw,.68+.22*body+.10*actor)
        elif actor < .44 and body>=.93:
            raw=min(raw,.57)
    return raw


class Tracker:
    def __init__(self, moving):
        self.moving = moving
        self.active = []
        self.all = []

    def step(self, frame, observations):
        max_gap=35 if self.moving else 57
        self.active=[t for t in self.active if frame-t[-1]['frame']<=max_gap]
        for r in observations:
            r.update(frame=frame,key=key(r['raw']),actor_key=key(r['actor']),body_key=key(r['body']))
        near=[]
        for j,r in enumerate(observations):
            if not r['key']:
                continue
            for i,t in enumerate(self.active):
                b=t[-1]
                rise=b['y']-r['y']
                if self.moving and not -21<=rise<=244:
                    continue
                score=possible(r,b)
                if score>=.72:
                    near.append((score,i,j,rise,frame-b['frame']))
        recent=[v for v in near if v[0]>=.94 and v[4]<=19]
        offsets=Counter(round(v[3]/7)*7 for v in recent)
        shift=offsets.most_common(1)[0][0] if offsets else None
        if shift is not None and (not self.moving or (len(recent)==1 and shift>145)):
            shift=None
        keys=[]
        for score,i,j,rise,ago in near:
            if shift is not None and ago<=18 and abs(rise-shift)>31:
                continue
            penalty=(abs(rise-shift)*.002 if shift is not None and ago<=18 else abs(rise)*.0006) if self.moving else abs(rise)*.00025
            keys.append((score-penalty-ago*.0013,i,j))
        matched_tracks=set(); matched_rows=set()
        for _,i,j in sorted(keys,reverse=True):
            if i in matched_tracks or j in matched_rows:
                continue
            self.active[i].append(observations[j]); matched_rows.add(j); matched_tracks.add(i)
        for j,r in enumerate(observations):
            if j not in matched_rows:
                t=[r]; self.active.append(t); self.all.append(t)


def consolidate(items):
    typed=[item for item in items if item['kind']!='未决文字']
    votes=Counter(item['kind'] for item in typed)
    kind=votes.most_common(1)[0][0] if votes else '未决文字'
    relevant=[r for r in items if r['kind']==kind]
    text_votes=Counter((r['actor_key'],r['body_key']) for r in relevant)
    best=max(relevant,key=lambda r: (.10*min(text_votes[r['actor_key'],r['body_key']],4) + .45*r['confidence']
             + .012*min(len(r['body_key']),42) + .12*bool(r['actor_key']) + .12*bool(r['body_key'])
             + .06*bool(r['quantity'])))
    count_conf=sum(r['actor_key']==best['actor_key'] and r['body_key']==best['body_key'] for r in relevant)
    levels=[]
    if not best['actor_key']:
        levels.append('昵称未识别')
    elif re.search(r'\.\.\.|…|□',best['actor']):
        levels.append('昵称疑似截断')
    elif len(relevant)>1 and sum(r['actor_key']==best['actor_key'] for r in relevant)==1:
        levels.append('昵称未完全核准')
    if not best['body_key'] and not best['body']:
        levels.append('正文未识别或纯表情')
    if count_conf>=2:
        levels.append('多帧文字相符')
    elif len(items)>1:
        levels.append('多帧轨迹，文字单次可读或有异文')
    else:
        levels.append('单帧转录')
    if kind=='合并评论':
        levels.append('平台合并展示')
    if best['confidence']<.55:
        levels.append('低OCR置信度')
    if not items[0]['frame']:
        levels.append('片头已在画面')
    alternate=' / '.join(dict.fromkeys(r['raw'] for r in relevant if r['raw']!=best['raw']))[:350]
    quantities=[r['quantity'] for r in relevant if r['quantity']]
    levels_seen=Counter(r['user_level'] for r in relevant if r.get('user_level') is not None)
    level=levels_seen.most_common(1)[0][0] if levels_seen and len(levels_seen)==1 else None
    return dict(kind=kind,first=items[0]['frame'],last=items[-1]['frame'],proof=best['frame'],actor=best['actor'],body=best['body'],
        raw=best['raw'],proof_y=best['y'],qty=(max(quantities) if quantities else None),status=' / '.join(levels),
        channel=best['channel'],n=len(items),matches=count_conf,confidence=round(best['confidence'],3),alternates=alternate,
        source_kind=best['quality'],user_level=level)


def fuse_gifts(main, floating):
    ground=[r for r in main if r['kind']=='送礼' and r['actor']]
    by_actor=defaultdict(list)
    for r in ground:
        by_actor[key(r['actor'])].append(r)
    fused=[]
    for f in floating:
        candidates=[r for r in by_actor.get(key(f['actor']),[]) if abs(f['first']-r['first'])<=102
                    and (key(f['body']) in key(r['body']) or key(r['body']) in key(f['body']))
                    and (not r['qty'] or not f['qty'] or r['qty']==f['qty'])]
        if len(candidates)==1:
            keep=candidates[0]
            if not keep.get('extra_proof'):
                keep['extra_proof']=f['proof'];keep['channel']='评论区、礼物浮层';continue
        fused.append(f)
    return main+fused


