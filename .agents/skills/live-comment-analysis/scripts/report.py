"""Build the fixed report schema from reviewed observations."""
from collections import defaultdict, Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean
import re, unicodedata, json
import roster

def norm(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC',s or ''))

def person(e):
    x=norm(e['actor'])
    if x in ('','?','…','...','未知','匿名','未识别','□') or (x.isdigit() and len(x)<3) or e['kind']=='合并评论':
        return None
    return x

def build(date, data, directory=None, history=None, prev=None, decisions=None):
    history=history or {}
    prev=prev or {}
    if prev and (prev['date']>=date or prev['version']!='v3'):
        raise ValueError('上场数据日期或版本不符')
    for r in history.get('rows',[]):
        if r['date']>=date or not isinstance(r['code'],str):
            raise ValueError('仅接受本场之前的历史记录和文本编号')
    teams=roster.validate(directory) if directory else {}
    start=datetime.fromisoformat(date+'T19:00:00')
    headers=json.loads((Path(__file__).resolve().parents[1]/'references/headers.json').read_text())
    tabs={name:[cols] for name,cols in headers.items()}
    overview,best,top,compare,first,users,comments,check,hist,review,pairs,system,unknown=tabs.values()
    def when(e):return start+timedelta(milliseconds=e['ms'])
    def pos(e):return str(timedelta(milliseconds=e['ms']))
    def info(c):
        t=teams.get(c,{})
        name=t.get('name')
        if c and (not name or name==c):name='赛事数据系统中不存在'
        return [name,t.get('org'),t.get('zone')]
    raw={e['id']:dict(e) for e in data['events']}
    if len(raw)!=len(data['events']):raise ValueError('重复事件 ID')
    decisions=decisions or {}
    if set(decisions)-set(raw):raise ValueError('无效复核 ID')
    dropped={}
    for k,d in decisions.items():
        e=raw[k]
        if not d.get('reason'):raise ValueError('缺少复核证据说明')
        for field in ('actor','body','kind','confirmed_666_icon'):
            if field in d:e[field]=d[field]
        e['status']='复核：'+d['reason']
        if d.get('merge_into'):
            a=raw[d['merge_into']]
            if a['ms']>e['ms'] or a==e or decisions.get(a['id'],{}).get('merge_into'):
                raise ValueError('保留 ID 须为最早的独立记录')
            dropped[k]=a
    groups=defaultdict(list)
    events=[]
    prior={}
    for e in sorted(raw.values(),key=lambda r:r['ms']):
        k=e['id']
        ev=e['evidence']
        if e['kind'] in ('未决文字','排除') or k in decisions:
            unknown.append([k,e['segment'],e['kind'],e['status'],decisions.get(k,{}).get('merge_into'),e.get('raw'),e['body'],pos(e),ev])
        if e['kind'] in ('未决文字','排除'):continue
        if e['kind'] not in ('评论','合并评论'):
            if k not in dropped:system.append([k,e['kind'],e['actor'],e['body'],e.get('qty'),e['segment'],pos(e),when(e),ev,e['status']])
            continue
        who=person(e)
        key=(who,norm(e['body']))
        a=dropped.get(k) or prior.get(key)
        if a and (k in dropped or (who and e['ms']-a['ms']<=5000)):
            anchors=[l for l,r in zip(a.get('neighbors',[]),e.get('neighbors',[])) if l and l==r]
            pairs.append([a['id'],k,'合并' if k in dropped else '分别保留',a['id'] if k in dropped else None,
                          decisions.get(k,{}).get('reason','独立轨迹，需核看证据'),a['actor'],e['actor'],e['body'],
                          when(a),when(e),a['evidence'],ev,' / '.join(anchors),decisions.get(k,{}).get('witness')])
        if k in dropped:continue
        prior[key]=e
        e['nickname_key']=who
        e['group']='N:'+who if who else 'E:'+k
        groups[e['group']].append(e)
        events.append(e)
    result=roster.match(events,teams)
    people={x['nickname_key']:x for x in result['users']}
    mapping={}
    for e,m in zip(events,result['comments']):
        codes=people[e['nickname_key']]['codes'] if e['nickname_key'] else m['hits']
        c=codes[0] if len(codes)==1 else None
        mapping[e['group']]=(c,codes)
        comments.append([e['id'],e['actor'],e['body'],e['segment'],pos(e),when(e),'、'.join(m['numbers']),
                         '、'.join(m['hits']) if teams else None,c,*info(c),'按昵称' if e['nickname_key'] else '不可归并',
                         e['group'],e['status'],e['evidence'],e.get('icon')])
    by_team=defaultdict(list)
    for group,entries in groups.items():
        c,codes=mapping[group]
        name,org,zone=info(c)
        n=len(entries)
        a,b=entries[0],entries[-1]
        identifiable=group.startswith('N:')
        duration=(3 if n==1 else (b['ms']-a['ms'])/60000) if identifiable else None
        label=Counter(r['actor'] for r in entries).most_common(1)[0][0]
        body=' | '.join((r['body'] or '') for r in entries)
        status='名录缺失' if not teams else '多个有效编号待核' if len(codes)>1 else '唯一编号' if c else '未命中'
        users.append([label,n,'、'.join(str(i) for i in sorted({r['segment'] for r in entries})),when(a),when(b),
                      duration,org,name,c,body[:32000],'、'.join(codes),status,'按显示昵称去重' if identifiable else '仅本条线索',group])
        if identifiable and c:
            by_team[c].append((duration,all(norm(r['body'])==c for r in entries if c in norm(r['body']))))
    users[1:]=sorted(users[1:],key=lambda r:(-(r[5] if r[5] is not None else -1),-r[1],r[3],r[-1]))
    for row in users[1:31]:
        if row[5] is not None:
            best.append([len(best),row[0],row[6],row[7],row[8],row[5],row[1],row[3],row[4],row[9],row[-1]])
    metrics={}
    for c,rows in by_team.items():
        active=[d for d,_ in rows if d>=15]
        metrics[c]=dict(total=len(rows),online=len(active),average=mean(d for d,_ in rows),
                        qualified=mean(active) if active else None,pure=sum(p for _,p in rows))
    order=sorted((c for c,x in metrics.items() if x['online']>=10),
                 key=lambda c:(-metrics[c]['online'],-metrics[c]['total'],-metrics[c]['average'],c))
    old=prev.get('teams',{})
    ranks={c:i for i,c in enumerate(order,1)}
    awards={}
    for r in history.get('rows',[]):
        c=r['code']
        if r['type'] not in ('先锋','首次达标') or not r.get('source'):raise ValueError('缺少历史依据')
        hist.append([r['type'],c,*info(c)[:2],r['date'],r.get('count'),r.get('rank'),r['source'],r.get('note')])
        awards.setdefault((r['type'],c),r)
    for c in sorted(set(metrics)|set(old)):
        x,y=metrics.get(c,{}),old.get(c,{})
        def status(v):return ('达标' if v['online']>=10 else '未达标') if v else '无数据'
        check.append([c,*info(c),x.get('total'),x.get('online'),x.get('average'),status(x),
                      y.get('total'),y.get('online'),y.get('average'),status(y),x.get('pure')])
    for c in order:
        x,y=metrics[c],old.get(c,{})
        rank=ranks[c]
        x['rank']=rank
        prior_rank=y.get('rank')
        row=[rank,c,*info(c),x['average'],x['online'],x['total'],x['qualified']]
        winner=('先锋',c) in awards
        record=awards.get(('首次达标',c),{})
        top.append(row+['前30' if rank<=30 else '', '已获奖' if winner else '未获奖' if history.get('pioneer_complete') is True else '历史不足',
                        None,prior_rank,x['pure']])
        first.append(row+['已达标过' if record else '首次达标' if history.get('first_complete') is True else '历史不足',
                          record.get('date'),record.get('count'),status(y),record.get('source')])
    for c in sorted(set(order[:30])|{c for c,x in old.items() if (x.get('rank') or 99)<=30},key=lambda c:(ranks.get(c,999999),c)):
        x,y=metrics.get(c,{}),old.get(c,{})
        a,b=x.get('rank'),y.get('rank')
        row=[c,*info(c),a,b,b-a if a and b else None]
        for key in ('online','total','average'):
            row.extend([x.get(key),y.get(key),x[key]-y[key] if x and y else None])
        row.extend(['上场缺失' if not prev else '留榜' if (a or 99)<=30 and (b or 99)<=30 else '新进' if (a or 99)<=30 else '退出',None])
        compare.append(row)
    repeat=sum(('先锋',c) in awards for c in order[:30])
    ratio=repeat/min(len(order),30) if order and history.get('pioneer_complete') is True else None
    overview.extend([['场次',date,'v3 · 北京时间 19:00 起算，首见估计发言时间'],
       ['独立评论',len(events),'含昵称缺失，排除系统通知及未决文字'],['可辨发言人数',len(people),'按规范化昵称'],
       ['不可归并评论',len(result['ungrouped']),'保留原行'],['系统互动',len(system)-1,'按事件条数'],
       ['待识别',sum(e['kind']=='未决文字' for e in raw.values()),'不进确认总数'],
       ['复核合并',len(dropped),'按删除的唯一记录 ID 计'],['达标舞队',len(order) if teams else None,'至少10人各满15分钟'],
       ['历史先锋重复率',ratio,'历史缺失或没有入榜队伍时留空'],
       ['名录',len(teams) or None,str((directory or {}).get('updated') or '未提供版本')+' '+data.get('source','')],
       ['上场',prev.get('date'),'仅使用相同口径'],['准确率与召回率',None,'未经独立标注验收，不推断准确率']])
    for item in data.get('coverage',[]):
        overview.append([f"分段 {item['segment']}",item['decoded'],f"OCR {item['ocr']} 帧"])
    review.extend([['口径','在线时长为发言跨度','单次按3分钟，不等于真实停留时间'],
                   ['身份','同名及缺失昵称','无法归并者不计入人数，保留明细'],
                   ['缺失','历史与名录',data.get('source','未注明')+'，缺历史时不推断首次'],
                   ['复核','同文独立轨迹','查看重复评论复核及证据，未确认合并的轨迹保留']])
    return tabs,dict(version='v3',date=date,teams=metrics)
