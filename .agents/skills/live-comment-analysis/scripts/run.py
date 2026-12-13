"""Single cloud entry point. Process a private video and produce a checked report."""
import argparse, hashlib, json, os, re
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import report, roster


def read(path):
    return json.loads(path.read_text(encoding='utf-8')) if path else None


def save(path,obj):
    tmp=path.with_suffix('.partial')
    tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)


def write_book(tabs,dest):
    from openpyxl import Workbook,load_workbook
    from openpyxl.styles import Font,PatternFill,Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    book=Workbook()
    book.remove(book.active)
    header=Font(name='微软雅黑',color='FFFFFF',bold=True)
    fill=PatternFill('solid',fgColor='164763')
    red=Font(name='微软雅黑',bold=True,color='CC183A')
    wrap=Alignment(vertical='center',wrap_text=True)
    band=PatternFill('solid',fgColor='EFF6FA')
    for title,rows in tabs.items():
        sh=book.create_sheet(title)
        sh.freeze_panes='B2'
        sh.sheet_view.showGridLines=False
        for j,col in enumerate(rows[0],1):
            width=48 if re.search('内容|依据|证据|说明|处理|问题|文字|查询键',col) else 25 if re.search('昵称|名称|时间|分会|舞队|位置',col) else max(17,len(col)*2+4)
            sh.column_dimensions[get_column_letter(j)].width=width
        for i,row in enumerate(rows,1):
            if len(row)!=len(rows[0]):raise ValueError(title+' 列数有误')
            sh.row_dimensions[i].height=32 if i==1 else 36
            for j,v in enumerate(row,1):
                if isinstance(v,str):
                    v=ILLEGAL_CHARACTERS_RE.sub('',v)
                    if len(v)>32767:raise ValueError('单元格过长，请拆分')
                c=sh.cell(i,j,v)
                if isinstance(v,str): c.data_type='s'
                if isinstance(v,datetime):c.number_format='yyyy-mm-dd hh:mm:ss.000'
                if isinstance(v,float):c.number_format='0.00%' if row[0]=='历史先锋重复率' else '0.00'
                c.alignment=wrap
                if i==1:c.font=header;c.fill=fill
                elif i%2==0:c.fill=band
                if title=='先锋舞队' and j==3 and 2<=i<=31:c.font=red
        sh.auto_filter.ref=sh.dimensions
    tmp=dest.with_name('partial-'+dest.name)
    book.save(tmp)
    wb=load_workbook(tmp,read_only=True)
    try:
        if wb.sheetnames!=list(tabs):raise ValueError('工作表不符')
        for sh in wb:
            rows=tabs[sh.title]
            if sh.max_row!=len(rows) or list(next(sh.values))!=rows[0]:raise ValueError('回读行数或表头异常')
        ids=[r[0] for r in wb['评论明细'].iter_rows(min_row=2,values_only=True)]
        total=sum(r[1] for r in wb['评论用户数据库'].iter_rows(min_row=2,values_only=True))
        if len(ids)!=len(set(ids)) or total!=len(ids):raise ValueError('评论次数对账失败')
    finally:wb.close()
    tmp.replace(dest)


def main():
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('video',type=Path)
    p.add_argument('work',type=Path)
    p.add_argument('--date',default=datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat())
    for k in ('snapshot','history','previous','decisions'):
        p.add_argument('--'+k,type=Path)
    args=p.parse_args()
    day=date.fromisoformat(args.date).isoformat()
    root=args.work.resolve()
    if any((x/'.git').exists() for x in (root,*root.parents)):
        p.error('输出目录必须在 Git 仓库外')
    with args.video.open('rb') as stream:
        digest=hashlib.file_digest(stream,'sha256').hexdigest()
    root.mkdir(parents=True,exist_ok=True)
    job=root/(day+'-'+digest[:16]+'-v3')
    job.mkdir(exist_ok=True)
    cache=job/'events.json'
    if not cache.exists():
        from split_video import split
        from extract import extract
        folder=job/'parts'
        if folder.exists() and not (folder/'manifest.json').exists():
            folder.rename(job/('incomplete-'+str(datetime.now().timestamp())))
        manifest=read(folder/'manifest.json') if folder.exists() else split(args.video,folder)
        result=extract(folder,manifest)
        if sum(c['decoded'] for c in result['coverage'])!=manifest['frames']:
            raise ValueError('覆盖清单不符')
        save(cache,result)
    data=read(cache)
    directory=None
    state='名录缺失，未执行归队'
    if os.getenv('TEAM_CODES_URL') and os.getenv('TEAM_SHARE_KEY'):
        try:
            obj=roster.fetch()
            rows=roster.validate(obj)
            directory=dict(rows=list(rows.values()),count=len(rows),updated=obj.get('updated'))
            state='只读接口'
        except (RuntimeError,ValueError,KeyError,TypeError):
            state='接口不可用，未执行归队'
    private_snapshot=Path.home()/'.config'/'live-comment-analysis'/'roster.json'
    snapshot=args.snapshot or (Path(os.environ['TEAM_SNAPSHOT']) if os.getenv('TEAM_SNAPSHOT') else private_snapshot)
    if directory is None and snapshot and snapshot.is_file():
        directory=read(snapshot)
        roster.validate(directory)
        state='私有快照，非实时'
    data['source']=state
    decisions=read(args.decisions) or {}
    history=read(args.history)
    previous=read(args.previous)
    tabs,metrics=report.build(day,data,directory,history,previous,decisions)
    fingerprint=hashlib.sha256(json.dumps([digest,directory,history,previous,decisions,state],sort_keys=True).encode()).hexdigest()
    target=job/fingerprint[:16]
    target.mkdir(exist_ok=True)
    dest=target/(day+'-晚场直播统计.xlsx')
    # Evidence is relative to the directory containing the workbook.
    for k,jj in [('评论明细',[15]),('系统互动',[8]),('识别复核',[8]),('重复评论复核',[10,11])]:
        for row in tabs[k][1:]:
            for j in jj:
                if row[j]:row[j]='../'+row[j]
    tabs['统计总览'].append(['视频 SHA256',digest,'按实际播放位置换算'])
    write_book(tabs,dest)
    if directory:save(target/'metrics.json',metrics)
    save(target/'review.json',dict(date=day,summary=tabs['统计总览'],questions=tabs['方案Review'],
                                    evidence='../proof',source=digest,
                                    pending=[r[0] for r in tabs['识别复核'][1:] if r[2]=='未决文字'],
                                    candidates=[r[:2] for r in tabs['重复评论复核'][1:] if r[1] not in decisions]))
    print('报表已回读，尚需核对复盘记录和交付位置',dest)


if __name__=='__main__':
    main()
