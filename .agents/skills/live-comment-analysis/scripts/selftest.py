"""Synthetic regression tests, no mailbox or private data needed."""
from tempfile import TemporaryDirectory
from pathlib import Path
from openpyxl import load_workbook
from report import build
from run import write_book
from audit_pairs import self_test

def test():
    self_test()
    directory={'rows':[dict(code=x,name='示例队',org='示例分会',zone='示例赛区') for x in ('0001','0002')],'count':2}
    events=[]
    def add(actor,ms,body='0001'):
        events.append(dict(id=str(len(events)),actor=actor,ms=ms,body=body,kind='评论',
                           segment=ms//600000+1,status='示例',evidence='proof/example.jpg'))
    for i in range(10):
        add('示例'+str(i),0)
        add('示例'+str(i),900000)
    add('',200)
    add('多个编号',300,'0001 0002')
    add('单次',500,'=1+1')
    day='2026-12-11'
    data={'events':events}
    tabs,meta=build(day,data,directory)
    assert len(tabs)==13 and len(tabs['评论用户数据库'])==14
    assert meta['teams']['0001']['online']==10 and meta['teams']['0001']['total']==10
    assert tabs['首次达标舞队'][1][9]=='历史不足'
    assert next(r for r in tabs['评论用户数据库'] if r[0]=='单次')[5]==3
    assert next(r for r in tabs['评论用户数据库'] if r[0]=='多个编号')[8] is None
    with TemporaryDirectory() as tmp:
        path=Path(tmp)/'test.xlsx'
        write_book(tabs,path)
        wb=load_workbook(path)
        assert wb['先锋舞队']['C2'].font.color.rgb.endswith('CC183A')
        assert wb['先锋舞队']['B2'].value=='0001'
        assert next(c for c in wb['评论明细']['C'] if c.value=='=1+1').data_type=='s'
        wb.close()
    history=dict(pioneer_complete=True,first_complete=True,rows=[
        dict(type='先锋',code='0001',date='2026-11-30',source='合成记录')])
    tabs,_=build('2026-12-12',data,directory,history,meta)
    assert tabs['首次达标舞队'][1][9]=='首次达标'
    assert tabs['先锋对比'][1][6]==0
    assert next(r for r in tabs['统计总览'] if r[0]=='历史先锋重复率')[1]==1
    assert not build(day,data)[1]['teams']
    events[1]['ms']=899999
    assert len(build(day,data,directory)[0]['先锋舞队'])==1
    add('单次',700,'=1+1')
    fixed,_=build(day,data,directory,decisions={'23':{'merge_into':'22','reason':'示例轨迹持续显示'}})
    assert len(fixed['评论明细'])==24
    print('PASS: workbook schema, duration threshold, IDs, anonymous rows, multi-team, missing history, prior rank and merge')

if __name__=='__main__':
    test()
