"""Read an authorized team directory and match deduplicated comments offline."""
import argparse
import collections
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch():
    url = os.environ.get('TEAM_CODES_URL', '')
    key = os.environ.get('TEAM_SHARE_KEY', '')
    u = urllib.parse.urlsplit(url)
    if not key or not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError('需要私有配置 TEAM_CODES_URL 和 TEAM_SHARE_KEY，禁止在 URL 中携带凭据')
    if u.scheme != 'https' and not (u.scheme == 'http' and u.hostname in ('127.0.0.1', '::1')):
        raise ValueError('请使用 HTTPS、受保护的本机转发或私有快照')
    request = urllib.request.Request(url, headers={'X-Share-Key': key})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=25) as response:
            doc = json.load(response)
    except Exception as exc:
        raise RuntimeError('读取名录失败，HTTP 状态 ' + str(getattr(exc, 'code', '未知'))) from None
    if doc.get('ok') is not True:
        raise ValueError('接口未返回成功状态')
    return doc


def validate(doc):
    rows = doc['rows']
    if not rows or doc.get('ok') is False or doc.get('offset', 0) != 0 or doc.get('count') != len(rows) or doc.get('returned', len(rows)) != len(rows):
        raise ValueError('名录为空或不完整，禁止据此归队')
    teams = {}
    for row in rows:
        code = row['code']
        if not isinstance(code, str) or not re.fullmatch('[0-9]+', code) or code in teams:
            raise ValueError('编号缺失、非文本或重复')
        fields = {k: row[k] or '' for k in ('code', 'name', 'org', 'zone')}
        if not all(isinstance(x,str) for x in fields.values()):
            raise ValueError('字段格式异常')
        teams[code] = fields
    return teams


def match(events, teams):
    people = collections.defaultdict(set)
    seen, details = set(), []
    for e in events:
        if e['id'] in seen or not e['id']:
            raise ValueError('事件 ID 为空或重复')
        seen.add(e['id'])
        person = e['nickname_key'] or None
        body = unicodedata.normalize('NFKC', e['body'] or '')
        if e.get('confirmed_666_icon') is True:
            alternate = re.findall(r'(?<!\d)[0-9]{4,5}(?!\d)', e.get('alternates') or '')
            def trim(m):
                return m[1] if m[1] in teams and m[1] in alternate else m[0]
            body = re.sub(r'(?<!\d)([0-9]{4,5})(?:666)+(?!\d)', trim, body)
        numbers = list(dict.fromkeys(re.findall(r'(?<!\d)[0-9]{4,5}(?!\d)', body)))
        hits = [s for s in numbers if s in teams]
        if person:
            people[person].update(hits)
        details.append(dict(id=e['id'], numbers=numbers, hits=hits, nickname_key=person))
    users = []
    for person, codes in people.items():
        code = next(iter(codes)) if len(codes) == 1 else None
        users.append(dict(nickname_key=person, codes=sorted(codes), team=teams.get(code),
                          status='matched' if code else ('multiple' if codes else 'unmatched')))
    ungrouped = [dict(id=x['id'], codes=x['hits'],
                      team=teams[x['hits'][0]] if len(x['hits']) == 1 else None)
                 for x in details if not x['nickname_key']]
    return dict(comments=details, users=users, ungrouped=ungrouped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path)
    parser.add_argument('--events', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    doc = json.loads(args.snapshot.read_text(encoding='utf-8')) if args.snapshot else fetch()
    teams = validate(doc)
    out = dict(count=len(teams), updated=doc.get('updated'), source='snapshot' if args.snapshot else 'api')
    if args.events:
        out.update(match(json.loads(args.events.read_text(encoding='utf-8')), teams))
    else:
        out['rows'] = list(teams.values())
    with args.output.open('x', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False)
    print('Validated directory size:', len(teams))


if __name__ == '__main__':
    main()
