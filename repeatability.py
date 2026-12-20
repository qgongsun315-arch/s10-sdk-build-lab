"""Supplementary 8-job repetitions. They do not replace the three baseline pairs."""
from pathlib import Path
import json, statistics, csv
e=Path(__file__).resolve().parent/'evidence'
summary=[]
for i in range(1,8):
    folder=e if i<=3 else e/'extra'
    a,b=[json.loads((folder/(k+str(i))/'metrics.json').read_text()) for k in ('previous/old','opt')]
    for key in ['arch','argv','compiler','cpus','distro','flags']:
        assert a[key]==b[key]
    assert a['cpus']==list(range(8)) and a['flags']['CCACHE_DISABLE']=='1'
    assert a['full']['objects']==28 and b['full']['objects']==29
    assert a['inc']['objects']==b['inc']['objects']==1
    if i>=4:
        assert json.loads((folder/f'inputs{i}.json').read_text())['status']=='PASS'
        assert not json.loads((folder/f'generated{i}.json').read_text())['differences']
        diff=json.loads((folder/f'audit{i}.json').read_text())
        assert diff['groups']=={'failures':0,'review':1,'incomplete':0} and diff['review'][0]['check']=='install.added'
    summary.append([i,*[t[k]['seconds'] for k in ('full','inc') for t in (a,b)]])
with (e/'repeated.csv').open('w',newline='') as f:
    out=csv.writer(f)
    out.writerow(['pair','v7_full','v8_full','v7_inc','v8_inc'])
    out.writerows(summary)
    for label,rows in [('main',summary[:3]),('supplement',summary[3:]),('all',summary)]:
        med=[round(statistics.median(i),6) for i in list(zip(*rows))[1:]]
        out.writerow([label,*med])
        print(label,med,'full wins',sum(b<a for _,a,b,c,d in rows))

