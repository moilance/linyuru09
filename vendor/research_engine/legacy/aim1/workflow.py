"""Aim 1 local research analysis. Synthetic reference run; actual data require separate PI approval.
Scope: balanced M1, C/A/R/S, T0/E48/R6/R24/R72, individual destructive sampling.
"""
from __future__ import annotations
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','VECLIB_MAXIMUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ[k]='4'
import argparse, hashlib, itertools, json, math, platform, sys, time, warnings, resource
from importlib.metadata import version
from pathlib import Path
import numpy as np
import pandas as pd
from scipy import stats
from scipy.special import expit, logit
import statsmodels.formula.api as smf
from statsmodels.stats.multitest import multipletests
import psutil
from threadpoolctl import threadpool_limits, threadpool_info
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

GROUPS=('C','A','R','S'); TIMES=('T0','E48','R6','R24','R72'); MARKS=('H3K4me3','H3K27me3','H3K27ac','H3K9me3'); HEMO=('H1','H2','H3','H4')
MNASE=(0,5,10,20,30); SEED=20261204
# unit, transform, technical replicate count, time scope; counts are NOT repeated animals
SPECS={
 'phago':('cell/cell','count_ratio',1,TIMES),
 **{f'hemo_{k}':('cell/cell','subgroup',1,TIMES) for k in HEMO},
 'THC':('cells/mL','scalar_positive',1,TIMES),
 'PO':('delta_A490/min/mg_protein','scalar_nonnegative',2,TIMES),
 'ROS':('relative_fluorescence','ratio_positive',2,TIMES),
 'osm_hemolymph':('mOsm/kg','scalar_positive',1,TIMES),
 **{k:('mark/total_H3','ratio_positive',2,('E48','R24')) for k in MARKS},
 **{f'MNase_{k}':('intact_DNA/total_DNA','ratio_fraction',1,('E48','R24')) for k in MNASE},
 'meth_region_demo':('methylated/covered','count_ratio',1,('E48','R24')),
}
TABLES={
 'tanks':['tank_id','batch','water_loop','group','exposure_start','exposure_end','recovery_at','initial_n','randomization_id'],
 'samples':['animal_id','tank_id','time','status','missing_reason','collected_at','molt_stage','body_mass_g'],
 'observations':['animal_id','specimen_id','tissue','feature','rep','a','b','unit','method_id','assay_batch','source_id','raw_locator','measured_at','available_at','qc','reason'],
 'water':['tank_id','time','water_osm','unit','sampled_at','source_id','qc','reason'],
 'disposition':['tank_id','time','dead_interval','removed_interval','remaining_n','source_id'],
 'sources':['source_id','relative_path','sha256','kind'],
}

def require(ok,msg):
    if not bool(ok): raise ValueError(msg)
def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def jsonwrite(p,obj): Path(p).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')
def iso(ts): return pd.Timestamp(ts).isoformat()
def timestamp(col):
    # Require explicit offset for nonempty timestamps, not assumed UTC.
    require(col.astype(str).str.contains(r'(?:Z|[+-]\d\d:\d\d)$',regex=True).all(),'時間缺時區')
    return pd.to_datetime(col,utc=True,errors='raise',format='mixed')
def ints(s,name,minimum=0):
    x=pd.to_numeric(s,errors='raise').to_numpy(dtype=float)
    require(np.isfinite(x).all() and (x>=minimum).all() and (x==np.floor(x)).all(),f'{name} 須有限整數且符合界線')
    return x.astype(np.int64)
def finite(s,name):
    x=pd.to_numeric(s,errors='raise').to_numpy(dtype=float);require(np.isfinite(x).all(),f'{name} 非有限');return x

def make_fixture(root,seed=SEED):
    root=Path(root);root.mkdir(parents=True,exist_ok=False);rng=np.random.default_rng(seed)
    cfg=dict(study_id='SYNTHETIC_M1',data_kind='synthetic',sap_version='M1-python-v1',blocks=3,tanks_per_group=3,animals_per_time=2,seed=seed,allocation='uniform_within_batch_conditional_AR',min_phago_events=100,min_region_coverage=20,tost_margin_pp=10,water_pair_minutes=60,time_tolerance_hours=1.0,method_status='synthetic_demo_not_validated')
    jsonwrite(root/'study.json',cfg)
    tanks=[];samples=[];obs=[];water=[];disp=[]
    def add(aid,f,a,b,rep,ts,ab):
        tissue='hemolymph' if f=='osm_hemolymph' else 'hemocytes'
        obs.append([aid,aid+'-'+tissue,tissue,f,rep,a,b,SPECS[f][0],f'DEMO_{f}',ab,'SYN_SOURCE',f'{aid}/{f}/{rep}',iso(ts+pd.Timedelta(hours=2)),iso(ts+pd.Timedelta(hours=4)),'pass',''])
    for bi in range(3):
        start=pd.Timestamp('2026-01-01T08:00:00+08:00')+pd.Timedelta(days=14*bi); end=start+pd.Timedelta(hours=48); recovery=end+pd.Timedelta(hours=2)
        labels=np.repeat(GROUPS,3);rng.shuffle(labels)
        for j,g in enumerate(labels):
            tank=f'B{bi+1}-T{j+1:02}';shift=rng.normal(0,.035)
            tanks.append([tank,f'B{bi+1}',tank,g,iso(start),iso(end),iso(recovery),20,f'SYN-RAND-B{bi+1}']);remain=20
            for ti,t in enumerate(TIMES):
                ts={'T0':start-pd.Timedelta(hours=1),'E48':end-pd.Timedelta(minutes=5),'R6':recovery+pd.Timedelta(hours=6),'R24':recovery+pd.Timedelta(hours=24),'R72':recovery+pd.Timedelta(hours=72)}[t]
                wo=650-(40 if t=='E48' and g!='C' else 0)+rng.normal(0,6);water.append([tank,t,wo,'mOsm/kg',iso(ts),'SYN_SOURCE','pass',''])
                remain-=2;disp.append([tank,t,0,2,remain,'SYN_SOURCE'])
                for ai in range(2):
                    aid=f'{tank}-{t}-{ai+1}';samples.append([aid,tank,t,'collected','',iso(ts+pd.Timedelta(minutes=ai)), 'intermolt',float(rng.uniform(8,12))]);ab=f'AB{bi+1}-{t}'
                    probs=np.array([.15,.30,.30,.25]);p=.55+shift-(.09 if g=='R' and t=='R24' else 0)+rng.normal(0,.025)
                    n=rng.multinomial(160,probs);k=rng.binomial(n,np.clip(p+np.array([-.2,-.02,.04,.1]),.03,.97));add(aid,'phago',int(k.sum()),int(n.sum()),1,ts,ab)
                    for ix,h in enumerate(HEMO):add(aid,'hemo_'+h,int(k[ix]),int(n[ix]),1,ts,ab)
                    add(aid,'THC',float(rng.lognormal(np.log(1.5e7),.13)),1,1,ts,ab)
                    add(aid,'osm_hemolymph',float(710+rng.normal(0,10)),1,1,ts,ab)
                    for rep in (1,2):
                        add(aid,'PO',float(max(0,rng.normal(.12,.012))),1,rep,ts,ab)
                        add(aid,'ROS',float(rng.lognormal(.1,.12))*1000,1000,rep,ts,ab)
                        if t in ('E48','R24'):
                            for mark in MARKS: add(aid,mark,float(rng.lognormal(0,.15))*1000,1000,rep,ts,ab)
                    if t in ('E48','R24'):
                        for m in MNASE:add(aid,f'MNase_{m}',float(np.clip(.96*np.exp(-m/35)+rng.normal(0,.01),.01,1))*1000,1000,1,ts,ab)
                        nn=100;add(aid,'meth_region_demo',int(rng.binomial(nn,.45+shift)),nn,1,ts,ab)
    source=root/'synthetic_provenance.txt';source.write_text('合成數值由 workflow.py 依固定亂數產生；沒有原始儀器影像、真實蝦隻或實驗成果。\n',encoding='utf-8')
    for name,rows in [('tanks',tanks),('samples',samples),('observations',obs),('water',water),('disposition',disp),('sources',[['SYN_SOURCE',source.name,sha(source),'synthetic_generator_note']])]: pd.DataFrame(rows,columns=TABLES[name]).to_csv(root/f'{name}.csv',index=False)
    return root

def load(root):
    root=Path(root).resolve();cfg=json.loads((root/'study.json').read_text());d={}
    for name,cols in TABLES.items():
        require((root/f'{name}.csv').stat().st_size<=250_000_000,f'{name} 超過本機核心表格 250 MB 預算；先分流')
        x=pd.read_csv(root/f'{name}.csv',keep_default_na=False,dtype=str)
        require(list(x.columns)==cols,f'{name} 欄位或順序與契約不同');d[name]=x
    return cfg,d

def validate(root,cfg,d):
    root=Path(root).resolve();t,s,o,w,dis,src=[d[k] for k in ('tanks','samples','observations','water','disposition','sources')]
    require(cfg['data_kind'] in ('synthetic','local_research'),'資料類別未知')
    require(cfg['allocation']=='uniform_within_batch_conditional_AR','不支援此分派；須另審 SAP')
    B,N,K=[cfg[k] for k in ('blocks','tanks_per_group','animals_per_time')];require(all(isinstance(x,int) and not isinstance(x,bool) and x>0 for x in (B,N,K)) and B>=2 and N>=2,'不支援配置')
    require(B<=10 and N<=12 and K<=20,'超出本地示範驗收範圍，先審查')
    require(0<cfg['tost_margin_pp']<100 and 0<cfg['time_tolerance_hours']<=2 and 0<cfg['water_pair_minutes']<=120,'界值未鎖定或無效')
    require(isinstance(cfg['min_phago_events'],int) and cfg['min_phago_events']>0 and isinstance(cfg['min_region_coverage'],int) and cfg['min_region_coverage']>0,'事件數／覆蓋門檻無效')
    for table,keys in [(t,['tank_id']),(t,['water_loop']),(s,['animal_id']),(o,['animal_id','feature','rep']),(w,['tank_id','time']),(dis,['tank_id','time']),(src,['source_id'])]: require(not table[keys].eq('').any().any() and not table.duplicated(keys).any(),f'重複／空白識別：{keys}')
    require(set(t.group)==set(GROUPS) and t.batch.nunique()==B and len(t)==4*B*N and t.groupby(['batch','group']).size().eq(N).all() and len(t.groupby(['batch','group']))==4*B,'分派不均衡')
    require(t[['batch','randomization_id']].ne('').all().all() and t.groupby('batch').randomization_id.nunique().eq(1).all(),'分派紀錄缺漏')
    require(set(s.tank_id)==set(t.tank_id) and set(s.time)==set(TIMES) and len(s)==len(t)*5*K and s.groupby(['tank_id','time']).size().eq(K).all(),'計畫取樣 roster 不完整')
    require(set(s.status)<= {'collected','not_collected','dead_before_sampling','technical_failure'},'取樣狀態未知')
    collected=s.status.eq('collected');require(s.loc[collected,'missing_reason'].eq('').all() and s.loc[~collected,'missing_reason'].ne('').all(),'缺失理由錯誤')
    require(s.loc[~collected,'collected_at'].eq('').all(),'未採樣不得有採樣時戳')
    require(set(o.animal_id)==set(s.loc[collected,'animal_id']),'觀測與採樣身分不符')
    start=timestamp(t.exposure_start);end=timestamp(t.exposure_end);rec=timestamp(t.recovery_at);require(((start<end)&(end<=rec)).all(),'暴露與恢復順序錯誤')
    sm=s.loc[collected].merge(t,on='tank_id',validate='many_to_one');ct=timestamp(sm.collected_at);a=timestamp(sm.exposure_start);e=timestamp(sm.exposure_end);r=timestamp(sm.recovery_at);tol=cfg['time_tolerance_hours']
    for tt,hrs in [('R6',6),('R24',24),('R72',72)]:
        sel=sm.time==tt;require(((ct[sel]-r[sel]).dt.total_seconds()/3600-hrs).abs().le(tol).all(),f'{tt} 時點偏離')
    require(((ct[sm.time=='T0']<a[sm.time=='T0']).all()),'T0 不在暴露前')
    sel=sm.time=='E48';require(((e[sel]-ct[sel]).dt.total_seconds().between(0,tol*3600)).all(),'E48 不是回復前末端')
    require((finite(sm.body_mass_g,'體重')>0).all() and sm.molt_stage.ne('').all(),'個體欄位不合格')
    require(set(o.feature)<=set(SPECS),'未核准量測 feature')
    for name,table in [('observations',o),('water',w)]:
        require(set(table.qc)<= {'pass','fail','missing'},f'{name} QC 狀態未知');good=table.qc.eq('pass');require(table.loc[good,'reason'].eq('').all() and table.loc[~good,'reason'].ne('').all(),f'{name} QC 理由缺漏')
    require(o[['method_id','assay_batch','specimen_id','tissue','raw_locator']].ne('').all().all(),'量測方法／批次／檢體／原始讀值位置缺漏')
    require(o.groupby('specimen_id')[['animal_id','tissue']].nunique().le(1).all().all(),'檢體身分跨個體或組織')
    require(o.groupby(['animal_id','feature'])[['specimen_id','method_id','assay_batch']].nunique().le(1).all().all(),'同量測技術重複跨檢體、方法或批次')
    require(o.groupby('feature').method_id.nunique().le(1).all(),'同一 feature 的方法版本混用；先另審')
    require(cfg['data_kind']=='synthetic' or (not o.method_id.str.startswith('DEMO_').any() and cfg.get('method_status')=='PI_LOCKED'),'真實資料不得使用示範方法或未鎖定方法')
    om=o.merge(sm[['animal_id','time','collected_at']],on='animal_id',validate='many_to_one');good=om.qc.eq('pass');mt=timestamp(om.loc[good,'measured_at']);at=timestamp(om.loc[good,'available_at']);c=timestamp(om.loc[good,'collected_at']);require(((c<=mt)&(mt<=at)).all(),'量測可得時間錯序')
    for f,(unit,kind,nrep,ts) in SPECS.items():
        g=om[om.feature==f];expected=set(sm.loc[sm.time.isin(ts),'animal_id']);require(set(g.animal_id)==expected,f'{f} 計畫量測缺列／錯時點；失效須顯式留列')
        require(g.tissue.eq('hemolymph' if f=='osm_hemolymph' else 'hemocytes').all(),f'{f} 組織不符此核心合成／局部契約')
        require(g.unit.eq(unit).all() and g.groupby('animal_id').rep.apply(lambda x:set(x)==set(map(str,range(1,nrep+1)))).all(),f'{f} 單位／技術重複錯誤')
        v=g[g.qc=='pass'];aa=finite(v.a,f);bb=finite(v.b,f)
        if kind in ('count_ratio','subgroup'):
            ai=ints(v.a,f);bi=ints(v.b,f);require((ai<=bi).all(),f'{f} 分子大於分母')
            minimum=cfg['min_phago_events'] if f=='phago' else cfg['min_region_coverage'] if f=='meth_region_demo' else 0
            require((bi>=minimum).all(),f'{f} 合格分母不足')
        elif kind.startswith('scalar'):
            require((bb==1).all() and (aa>=0).all() and (kind!='scalar_positive' or (aa>0).all()),f'{f} 純量不合法')
        else:
            require((bb>0).all() and (aa>0 if kind=='ratio_positive' else aa>=0).all() and (kind!='ratio_fraction' or (aa<=bb).all()),f'{f} 比值不合法')
    # Confirm a technical batch is not completely separated by treatment in the primary comparison.
    j=om[om.qc=='pass'].merge(sm[['animal_id','group','batch']],on='animal_id');j=j[(j.time=='R24')&j.group.isin(['A','R'])]
    for f,g in j.groupby('feature'):
        if set(g.group)=={'A','R'} and not g.groupby('assay_batch').group.nunique().ge(2).any():raise ValueError(f'{f} R24 處理與檢測批次完全混雜；先審查')
    # Complete, mutually exclusive hemocyte gates must reconstruct phagocytosis counts.
    he=om[om.feature.isin(['phago']+['hemo_'+h for h in HEMO])]
    for _,g in he.groupby('animal_id'):
        if g.qc.eq('pass').all():
            total=g[g.feature=='phago'];sub=g[g.feature!='phago'];require(ints(total.a,"total positives")[0]==ints(sub.a,'sub positives').sum() and ints(total.b,"total eligible")[0]==ints(sub.b,'sub denominator').sum(),'血球門控無法重建整體吞噬')
    expected=set(itertools.product(t.tank_id,TIMES));require(set(zip(w.tank_id,w.time))==expected and set(zip(dis.tank_id,dis.time))==expected,'水樣或個體去向缺少計畫缸時點')
    goodw=w[w.qc=='pass'];require(w.unit.eq('mOsm/kg').all() and (finite(goodw.water_osm,'water osm')>0).all(),'水體滲透壓單位／值錯誤');timestamp(goodw.sampled_at)
    for tank,g in dis.groupby('tank_id'):
        init=int(ints(t.loc[t.tank_id==tank,'initial_n'],'initial',1)[0]);g=g.set_index('time').loc[list(TIMES)];dead=ints(g.dead_interval,'dead');rem=ints(g.removed_interval,'removed');left=ints(g.remaining_n,'remaining');require(np.array_equal(init-np.cumsum(dead+rem),left),'死亡／採樣移除／剩餘數不守恆')
        ncol=s[(s.tank_id==tank)&collected].groupby('time').size().reindex(TIMES,fill_value=0).to_numpy();require((rem>=ncol).all(),'移除量小於採集個體')
    referenced=set(o.source_id)|set(w.source_id)|set(dis.source_id);require(referenced<=set(src.source_id),'未知原始來源')
    for row in src.itertuples():
        p=(root/row.relative_path).resolve();require(p.is_relative_to(root) and p.is_file() and sha(p)==row.sha256,'來源路徑／雜湊失效')
        require(cfg['data_kind']=='synthetic' or row.kind!='synthetic_generator_note','真實資料不得使用合成來源')
    return {'planned_animals':len(s),'collected_animals':int(collected.sum()),'independent_tank_runs':len(t),'observations':len(o),'failed_or_missing_assays':int((o.qc!='pass').sum()),'sample_status_counts':s.status.value_counts().to_dict(),'all_dead_interval':int(ints(dis.dead_interval,'dead').sum())}

def freeze(root):
    root=Path(root).resolve();cfg,d=load(root);validate(root,cfg,d)
    files={p.name:sha(p) for p in [root/'study.json']+[root/f'{x}.csv' for x in TABLES]}
    files.update({'source:'+r.relative_path:r.sha256 for r in d['sources'].itertuples()})
    digest=hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest();return {'study_id':cfg['study_id'],'data_kind':cfg['data_kind'],'freeze_sha256':digest,'files':files}

def approve(cfg,frozen,approval):
    if cfg['data_kind']=='synthetic':return 'SYNTHETIC_ONLY'
    require(approval is not None,'真實資料須提供 PI 審查記錄；僅允許 validate／freeze')
    ap=json.loads(Path(approval).read_text());require(ap.get('freeze_sha256')==frozen['freeze_sha256'] and ap.get('sap_version')==cfg['sap_version'],'PI 凍結版本不一致')
    require(all(ap.get(k) is True for k in ['rights_confirmed','ethics_confirmed','methods_and_thresholds_confirmed','independent_allocation_confirmed','blinded_qc_confirmed','local_environment_reviewed','analysis_draft_authorized']) and ap.get('reviewer') and ap.get('reviewed_at'),'PI 核准項目不完整')
    timestamp(pd.Series([ap['reviewed_at']]))
    return 'LOCAL_RESEARCH_DRAFT_PI_REVIEW_REQUIRED'

def derive(cfg,d):
    s,t,o,w=d['samples'],d['tanks'],d['observations'],d['water'];passed=o[o.qc=='pass'].copy();passed[['a','b']]=passed[['a','b']].apply(pd.to_numeric)
    rows=[]
    for (aid,f),g in passed.groupby(['animal_id','feature']):
        if len(g)!=SPECS[f][2]:continue # no partial technical repeats
        if f.startswith('hemo_') or f.startswith('MNase_'):continue
        value=float((g.a/g.b).mean()); rows.append([aid,f,value])
    x=pd.DataFrame(rows,columns=['animal_id','endpoint','value'])
    extra=[]
    for aid,g in passed.groupby('animal_id'):
        h=g[g.feature.isin(['hemo_'+h for h in HEMO])]
        if len(h)==4 and h.b.sum()>0 and len(g[g.feature=='phago'])==1:
            for z in h.itertuples():
                extra.append([aid,z.feature+'_fraction',float(z.b/h.b.sum())]);
                if z.b>0:extra.append([aid,z.feature+'_phago',float(z.a/z.b)])
        mn=g[g.feature.isin(['MNase_'+str(m) for m in MNASE])].set_index('feature')
        if len(mn)==len(MNASE):
            v=(mn.a/mn.b).reindex(['MNase_'+str(m) for m in MNASE]).to_numpy();
            if v[0]>0:extra.append([aid,'MNase_normalized_AUC',float(np.trapezoid(v/v[0],MNASE)/30)])
    x=pd.concat([x,pd.DataFrame(extra,columns=x.columns)],ignore_index=True).merge(s[['animal_id','tank_id','time','collected_at']],on='animal_id').merge(t[['tank_id','batch','group']],on='tank_id')
    osm=x[x.endpoint=='osm_hemolymph'].merge(w[w.qc=='pass'][['tank_id','time','water_osm','sampled_at']],on=['tank_id','time'])
    close=(timestamp(osm.collected_at)-timestamp(osm.sampled_at)).dt.total_seconds().abs()<=cfg['water_pair_minutes']*60;osm=osm[close].copy();osm['endpoint']='osm_OC';osm['value']=osm.value-pd.to_numeric(osm.water_osm);x=pd.concat([x,osm[x.columns]],ignore_index=True)
    # For positive ratio endpoints, model log2 of each animal's technical-repeat mean, not log2 of tank mean.
    positive_log=set(MARKS)|{'ROS','THC'};x['analysis_value']=x.value;idx=x.endpoint.isin(positive_log);x.loc[idx,'analysis_value']=np.log2(x.loc[idx,'value']);x['scale']=np.where(idx,'log2 ratio','native');x.loc[x.endpoint=='THC','scale']='log2 cells/mL';x.loc[x.endpoint.isin(['osm_hemolymph','osm_OC']),'scale']='mOsm/kg';x.loc[x.endpoint=='PO','scale']='delta_A490/min/mg_protein';x.loc[x.endpoint=='MNase_normalized_AUC','scale']='normalized fraction (AUC/30 min)'
    # Compute absolute subpopulation concentration only with compatible, validated gates and THC.
    abs_sub=x[x.endpoint.str.endswith('_fraction')].merge(x[x.endpoint=='THC'][['animal_id','value']].rename(columns={'value':'thc'}),on='animal_id');abs_sub['endpoint']=abs_sub.endpoint.str.replace('_fraction','_absolute',regex=False);abs_sub['value']=abs_sub.value*abs_sub.thc;abs_sub['analysis_value']=abs_sub.value;abs_sub['scale']='cells/mL';x=pd.concat([x,abs_sub[x.columns]],ignore_index=True)
    tank=x.groupby(['batch','tank_id','group','time','endpoint','scale'],as_index=False).agg(value=('analysis_value','mean'),raw_mean=('value','mean'),n_animals=('animal_id','nunique'));return x,tank

def contrast(tank,endpoint,tt,g1='R',g0='A',expected=2,blocks=3,n=3):
    z=tank[(tank.endpoint==endpoint)&(tank.time==tt)&tank.group.isin([g1,g0])].copy()
    if len(z)!=blocks*n*2 or z.n_animals.ne(expected).any() or len(z.groupby(['batch','group']))!=2*blocks or not z.groupby(['batch','group']).size().eq(n).all(): return {'endpoint':endpoint,'time':tt,'comparison':f'{g1}-{g0}','status':'STOP_INCOMPLETE','n_tanks':len(z)}
    z['treated']=(z.group==g1).astype(int);fit=smf.ols('value ~ treated + C(batch)',data=z).fit();co=float(fit.params['treated']);ci=fit.conf_int().loc['treated'].tolist();hc=fit.get_robustcov_results(cov_type='HC3',use_t=True);ix=list(fit.params.index).index('treated');hc_ci=hc.conf_int()[ix].tolist()
    if not np.isfinite([co,*ci,*hc_ci,fit.pvalues['treated']]).all() or fit.mse_resid<=1e-16: return {'endpoint':endpoint,'time':tt,'comparison':f'{g1}-{g0}','status':'STOP_DEGENERATE_VARIANCE','n_tanks':len(z)}
    scale=100 if endpoint=='phago' or endpoint.endswith(('_fraction','_phago')) or endpoint=='meth_region_demo' else 1
    return {'endpoint':endpoint,'time':tt,'comparison':f'{g1}-{g0}','status':'ESTIMATED_DRAFT','n_tanks':len(z),'effect':co*scale,'ci_low':ci[0]*scale,'ci_high':ci[1]*scale,'hc3_low':hc_ci[0]*scale,'hc3_high':hc_ci[1]*scale,'p_ols':float(fit.pvalues['treated']),'df_resid':float(fit.df_resid),'scale':'percentage_points' if scale==100 else str(z.scale.iloc[0]),'max_cooks_d':float(fit.get_influence().cooks_distance[0].max()),'min_raw_tank_mean':float(z.raw_mean.min()),'max_raw_tank_mean':float(z.raw_mean.max())}

def permutation_matrix(blocks,n,rng,max_exact=100000,draws=3999):
    total=math.comb(2*n,n)**blocks;exact=total<=max_exact
    if exact:
        combos=[]
        for inds in itertools.combinations(range(2*n),n):
            v=np.full(2*n,-1.,dtype=float);v[list(inds)]=1.;combos.append(v/n/blocks)
        mat=np.array([np.concatenate(v) for v in itertools.product(combos,repeat=blocks)])
    else:
        mat=np.full((draws,blocks,2*n),-1.,dtype=float);idx=rng.random(mat.shape).argsort(axis=2)[:,:,:n];np.put_along_axis(mat,idx,1.,axis=2);mat=mat.reshape(draws,-1)/n/blocks
    return mat,exact,total

def primary(cfg,tank):
    b,n,k=[cfg[x] for x in ('blocks','tanks_per_group','animals_per_time')];res=contrast(tank,'phago','R24',expected=k,blocks=b,n=n)
    if res['status']!='ESTIMATED_DRAFT':return res
    z=tank[(tank.endpoint=='phago')&(tank.time=='R24')&tank.group.isin(['R','A'])].sort_values(['batch','group','tank_id']);v=z.value.to_numpy();observed=res['effect']/100
    direct=np.mean([g[g.group=='R'].value.mean()-g[g.group=='A'].value.mean() for _,g in z.groupby('batch')]);require(np.isclose(observed,direct),'區組估計與手算不符')
    m,exact,total=permutation_matrix(b,n,np.random.default_rng(cfg['seed']));hits=int((np.abs(m@v)>=abs(observed)-1e-12).sum());res.update(p_randomization=hits/len(m) if exact else (hits+1)/(len(m)+1),permutation_exact=exact,conditional_assignments=total,permutations_evaluated=len(m),null='sharp null; conditional on actual allocation; complete balanced outcomes required');return res

def secondary(cfg,tank):
    b,n,k=[cfg[x] for x in ('blocks','tanks_per_group','animals_per_time')];rows=[]
    # One predeclared family per biological module; R24 R−A, not all pairwise tests.
    families={'immune':['THC','PO','ROS']+[f'hemo_{h}_{s}' for h in HEMO for s in ('fraction','phago','absolute')], 'osm':['osm_hemolymph','osm_OC'],'chromatin':list(MARKS)+['MNase_normalized_AUC'],'methylation':['meth_region_demo']}
    for fam,eps in families.items():
        rr=[contrast(tank,e,'R24',expected=k,blocks=b,n=n) for e in eps];eligible=[r for r in rr if r['status']=='ESTIMATED_DRAFT'];
        # Fixed family size: unavailable endpoints count as p=1 for multiplicity, but no estimate is emitted.
        pv=[r.get('p_ols',1.) for r in rr];adj=multipletests(pv,method='holm')[1]
        for r,p in zip(rr,adj):r['family']=fam;r['p_holm']=float(p) if r['status']=='ESTIMATED_DRAFT' else None;rows.append(r)
    return pd.DataFrame(rows)

def recovery(cfg,tank):
    rows=[];b,n,k=[cfg[x] for x in ('blocks','tanks_per_group','animals_per_time')];delta=cfg['tost_margin_pp']
    for tt in ('R24','R72'):
        for g in ('A','R','S'):
            res=contrast(tank,'phago',tt,g,'C',k,b,n)
            if res['status']=='ESTIMATED_DRAFT':
                z=tank[(tank.endpoint=='phago')&(tank.time==tt)&tank.group.isin([g,'C'])].copy();z['treated']=(z.group==g).astype(int);fit=smf.ols('value ~ treated + C(batch)',data=z).fit();ci=100*fit.conf_int(alpha=.1).loc['treated'].to_numpy();co=100*fit.params['treated'];se=100*fit.bse['treated'];df=fit.df_resid;p=max(stats.t.sf((co+delta)/se,df),stats.t.cdf((co-delta)/se,df));res.update(ci90_low=ci[0],ci90_high=ci[1],margin_pp=delta,p_tost=float(p),equiv_unadjusted=bool(ci[0]>-delta and ci[1]<delta))
            rows.append(res)
    adj=multipletests([r.get('p_tost',1.) for r in rows],method='holm')[1]
    for r,p in zip(rows,adj):r['p_tost_holm']=float(p) if 'p_tost' in r else None;r['equivalence_familywise']=bool(p<.05) if 'p_tost' in r else None
    return pd.DataFrame(rows)

def decomposition(cfg,d):
    o=d['observations'];s=d['samples'];t=d['tanks'];g=o[o.feature.isin(['phago']+['hemo_'+h for h in HEMO])].merge(s[['animal_id','tank_id','time']],on='animal_id').merge(t[['tank_id','group','batch']],on='tank_id');g=g[(g.time=='R24')&g.group.isin(['A','R'])].copy();b,n,k=[cfg[x] for x in ('blocks','tanks_per_group','animals_per_time')]
    if len(g)!=b*n*2*k*5 or not g.qc.eq('pass').all():return {'status':'STOP_INCOMPLETE'}
    g=g[g.feature!='phago'].copy();g[['a','b']]=g[['a','b']].apply(pd.to_numeric);g['total']=g.groupby('animal_id').b.transform('sum');g['w']=g.b/g.total;g['wq']=g.a/g.total
    # equal animals within equal-size tanks; average w and wq within blocks, compatible q=wq/w.
    rr=[]
    for batch,z in g.groupby('batch'):
        a=z.groupby(['group','feature'])[['w','wq']].mean();wa=a.loc['A'].w.to_numpy();wr=a.loc['R'].w.to_numpy();
        if np.any(wa<=0) or np.any(wr<=0):return {'status':'STOP_ZERO_SUBGROUP_WEIGHT'}
        qa=a.loc['A'].wq.to_numpy()/wa;qr=a.loc['R'].wq.to_numpy()/wr;cp=np.sum((wr-wa)*(qr+qa)/2);fn=np.sum((qr-qa)*(wr+wa)/2);total=np.sum(wr*qr-wa*qa);require(np.isclose(cp+fn,total),'分解不守恆');rr.append([cp,fn,total])
    mean=np.mean(rr,axis=0)*100;return dict(status='DESCRIPTIVE_ONLY',composition_pp=float(mean[0]),within_subgroup_pp=float(mean[1]),total_pp=float(mean[2]),interpretation='相容加權之對稱描述分解；非因果中介')

def mixed_time(cfg,tank):
    z=tank[tank.endpoint=='phago'].copy();b,n,k=[cfg[x] for x in ('blocks','tanks_per_group','animals_per_time')]
    if len(z)!=b*n*4*5 or z.n_animals.ne(k).any():return {'status':'STOP_INCOMPLETE'}
    z['time']=pd.Categorical(z.time,categories=TIMES);z['group']=pd.Categorical(z.group,categories=GROUPS)
    try:
        with warnings.catch_warnings(record=True) as ws:
            warnings.simplefilter('always');fit=smf.mixedlm('value ~ C(group)*C(time) + C(batch)',z,groups=z.tank_id).fit(reml=True,method='lbfgs',maxiter=200)
        warn=[str(w.message) for w in ws];var=float(fit.cov_re.iloc[0,0]);ok=fit.converged and np.isfinite(var) and var>1e-8 and np.isfinite(fit.bse_fe).all() and not warn
        return {'status':'ESTIMATED_EXPLORATORY' if ok else 'STOP_DIAGNOSTIC','converged':bool(fit.converged),'tank_variance':var if np.isfinite(var) else None,'residual_variance':float(fit.scale),'warnings':warn,'fixed_effects':{k:float(v) for k,v in fit.fe_params.items()} if ok else {},'fallback':'預先指定分時點缸層級估計；不按顯著性切換'}
    except Exception as e:return {'status':'STOP_DIAGNOSTIC','error':str(e),'fallback':'預先指定分時點缸層級估計'}

# Simulate correlated tank time effects, independently sampled animals, binomial cell counts.
# Primary R24 uses the SAME conditional assignment statistic as primary(); no pooling across times.
def power_sim(blocks=3,n=3,k=2,nsim=1000,delta_pp=-10,tank_sd=.25,animal_sd=.25,ar_sd=.20,rho=.6,block_sd=.12,loss_prob=0,seed=SEED):
    require(nsim>=100 and nsim<=10000 and 2<=blocks<=6 and 2<=n<=8 and 1<=k<=10 and 0<=loss_prob<1 and 0<=rho<1 and abs(delta_pp)<35,'模擬參數不在驗收範圍')
    rng=np.random.default_rng(seed);mat,exact,total=permutation_matrix(blocks,n,rng,max_exact=100000,draws=3999)
    B=blocks;T=2*n;N=nsim;zs=rng.normal(0,ar_sd,(N,B,T,5));
    for ti in range(1,5):zs[:,:,:,ti]=rho*zs[:,:,:,ti-1]+np.sqrt(1-rho*rho)*zs[:,:,:,ti]
    base=logit(.55)+rng.normal(0,block_sd,(N,B,1,1,1))+rng.normal(0,tank_sd,(N,B,T,1,1))+zs[...,None]+rng.normal(0,animal_sd,(N,B,T,5,k))
    base[:,:,n:,3,:]+=logit(.55+delta_pp/100)-logit(.55)
    proportions=rng.binomial(150,expit(base))/150
    v=proportions[:,:,:,3,:].mean(axis=-1).reshape(N,B*T);obs=(v.reshape(N,B,T)[:,:,n:].mean(axis=(1,2))-v.reshape(N,B,T)[:,:,:n].mean(axis=(1,2)))
    # Missing measurement at animal level; primary stops if any planned R24 A/R endpoint missing.
    valid=~(rng.random((N,B,T,k))<loss_prob).any(axis=(1,2,3));hits=np.zeros(N,dtype=int)
    for i in range(0,N,64):hits[i:i+64]=(np.abs(v[i:i+64]@mat.T)>=np.abs(obs[i:i+64,None])-1e-12).sum(axis=1)
    pv=hits/len(mat) if exact else (hits+1)/(len(mat)+1);reject=(pv<.05)&valid;success=int(reject.sum());ci=stats.binomtest(success,N).proportion_ci(method='wilson');vv=int(valid.sum())
    # model interval uses additive OLS residual variance in the balanced design; coverage uses MC population estimand, not nominal logit shift.
    vvmat=v.reshape(N,B,T);groupmeans=np.stack([vvmat[:,:,:n].mean(axis=(1,2)),vvmat[:,:,n:].mean(axis=(1,2))],axis=1);blockmeans=vvmat.mean(axis=2);grand=vvmat.mean(axis=(1,2));pred=blockmeans[:,:,None]-grand[:,None,None]+np.repeat(groupmeans,n,axis=1)[:,None,:];df=B*T-B-1;mse=((vvmat-pred)**2).sum(axis=(1,2))/df;se=np.sqrt(mse*2/(B*n));half=stats.t.ppf(.975,df)*se
    # Integrate true marginal expected difference under Gaussian latent effects via deterministic Gauss-Hermite quadrature.
    q,w=np.polynomial.hermite.hermgauss(40);sd=np.sqrt(block_sd**2+tank_sd**2+ar_sd**2+animal_sd**2);p0=np.sum(w*expit(logit(.55)+np.sqrt(2)*sd*q))/np.sqrt(np.pi);p1=np.sum(w*expit(logit(.55+delta_pp/100)+np.sqrt(2)*sd*q))/np.sqrt(np.pi);truth=p1-p0
    cover=(np.abs(obs-truth)<=half)&valid
    return dict(blocks=B,tanks_per_group_per_block=n,animals_per_tank_time=k,nsim=N,nominal_delta_pp=delta_pp,model_marginal_delta_pp=float(truth*100),tank_sd_logit=tank_sd,animal_sd_logit=animal_sd,time_sd_logit=ar_sd,rho=rho,block_sd_logit=block_sd,loss_prob_per_R24_animal=loss_prob,valid_runs=vv,stopped_runs=N-vv,rejections=success,unconditional_rejection_rate=success/N,mc_ci_low=float(ci.low),mc_ci_high=float(ci.high),conditional_rejection_rate=success/vv if vv else None,conditional_OLS_coverage=float(cover.sum()/vv) if vv else None,conditional_bias_pp=float((obs[valid].mean()-truth)*100) if vv else None,exact=exact,permutations=len(mat),seed=seed,status='SIMULATION_ONLY')

def environment():
    return dict(machine=platform.machine(),system=platform.system(),platform=platform.platform(),python=sys.version,packages={k:version(k) for k in ['numpy','pandas','scipy','statsmodels','matplotlib','psutil','pytest','threadpoolctl']},ram_bytes=psutil.virtual_memory().total,available_bytes=psutil.virtual_memory().available,swap_used_bytes=psutil.swap_memory().used,disk_free_bytes=psutil.disk_usage('.').free,threadpools=threadpool_info(),mac_arm64=platform.system()=='Darwin' and platform.machine()=='arm64')
def savefig(fig,folder,name,status):
    fig.text(.99,.007,status+' | Not validated biological results' if status in ('SYNTHETIC_ONLY','SIMULATION_ONLY') else status,ha='right',fontsize=8,color='#596b78');fig.savefig(folder/(name+'.png'),dpi=300,bbox_inches='tight',facecolor='white');fig.savefig(folder/(name+'.pdf'),bbox_inches='tight',facecolor='white');plt.close(fig)
def plots(tank,secondary_table,primary_res,power,folder,status):
    folder.mkdir(exist_ok=True);plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'pdf.fonttype':42,'axes.titleweight':'bold','axes.labelcolor':'#243746','axes.edgecolor':'#a3b2bb'})
    colors=dict(C='#607D8B',A='#467DB0',R='#B64E5A',S='#299581')
    z=tank[(tank.endpoint=='phago')];fig,ax=plt.subplots(figsize=(8,4.5));rng=np.random.default_rng(SEED)
    for g in GROUPS:
        zz=z[z.group==g];m=zz.groupby('time').value.mean().reindex(TIMES)*100;ax.plot(range(5),m,marker='o',lw=2,label=g,color=colors[g]);
        for ti,tt in enumerate(TIMES):v=zz.loc[zz.time==tt,'value']*100;ax.scatter(ti+rng.uniform(-.09,.09,len(v)),v,s=13,color=colors[g],alpha=.42)
    ax.set(xticks=range(5),xticklabels=TIMES,ylabel='Phagocytosis-positive cells (%)',xlabel='Sampling event (not equal elapsed intervals)',title='A | Tank-level immune response trajectories');ax.legend(frameon=False,ncol=4);ax.set_ylim(0,100);fig.tight_layout();savefig(fig,folder,'24_phagocytosis_trajectory',status)
    fig,ax=plt.subplots(figsize=(7,4.6));zz=z[(z.time=='R24')&z.group.isin(['A','R'])];
    for i,g in enumerate(['A','R']):
        v=zz[zz.group==g];ax.scatter(i+rng.uniform(-.12,.12,len(v)),v.value*100,c=colors[g],s=46,alpha=.8);ax.hlines(v.value.mean()*100,i-.2,i+.2,color='black',lw=2)
    ax.set(xticks=[0,1],xticklabels=['Acute (A)','Repeated (R)'],ylabel='Tank mean phagocytosis (%)',title='B | R24 primary comparison');ax.set_ylim(0,100)
    if primary_res.get('status')=='ESTIMATED_DRAFT':ax.text(.02,.97,f"R − A: {primary_res['effect']:.2f} pp\n95% CI [{primary_res['ci_low']:.2f}, {primary_res['ci_high']:.2f}]\nConditional randomization p = {primary_res['p_randomization']:.4f}",transform=ax.transAxes,va='top',fontsize=10,bbox=dict(facecolor='white',edgecolor='#d1dbe0',pad=6))
    fig.tight_layout();savefig(fig,folder,'25_primary_effect',status)
    rr=secondary_table[(secondary_table.status=='ESTIMATED_DRAFT')&secondary_table.endpoint.isin(MARKS+('ROS','THC'))];fig,ax=plt.subplots(figsize=(7,4.3));yy=np.arange(len(rr));
    if len(rr):ax.errorbar(rr.effect,yy,xerr=[rr.effect-rr.ci_low,rr.ci_high-rr.effect],fmt='o',color='#216a80',capsize=3)
    else:ax.text(.5,.5,'No eligible endpoints',ha='center',transform=ax.transAxes)
    ax.axvline(0,color='#9faab2',ls='--');ax.set(yticks=yy,yticklabels=rr.endpoint,xlabel='Difference on log2 scale (R − A), 95% model CI',title='C | Selected molecular / physiological effect sizes');ax.invert_yaxis();fig.tight_layout();savefig(fig,folder,'26_log2_effects',status)
    # Separate scales for PO, ROS, osmolality and methylation; each point is a tank.
    fig,axs=plt.subplots(2,2,figsize=(8.2,6.0));
    for ax,ep,lab in zip(axs.flat,['PO','ROS','osm_OC','meth_region_demo'],['PO (ΔA490/min/mg protein)','ROS (relative fluorescence)','Osmoregulatory capacity (mOsm/kg)','Target-region methylation (%)']):
        zz=tank[(tank.endpoint==ep)&(tank.time=='R24')];mult=100 if ep=='meth_region_demo' else 1
        for i,g in enumerate(GROUPS):
            v=zz[zz.group==g].raw_mean*mult
            if len(v):ax.scatter(i+rng.uniform(-.11,.11,len(v)),v,s=21,color=colors[g],alpha=.75);ax.hlines(v.mean(),i-.19,i+.19,color='#243746',lw=1.8)
        ax.set(xticks=range(4),xticklabels=GROUPS,ylabel=lab);ax.set_title(ep,loc='left',fontsize=11)
    fig.suptitle('E | R24 tank-level physiological / molecular summaries',fontsize=13,fontweight='bold');fig.tight_layout(rect=[0,.02,1,.95]);savefig(fig,folder,'28_assay_panel',status)
    fig,ax=plt.subplots(figsize=(7.5,4.5));zz=tank[(tank.endpoint=='MNase_normalized_AUC') & tank.time.isin(['E48','R24'])]
    for i,g in enumerate(GROUPS):
        for j,t in enumerate(['E48','R24']):
            vv=zz[(zz.group==g)&(zz.time==t)].raw_mean;xx=i+(j-.5)*.32
            if len(vv):ax.scatter(xx+rng.uniform(-.055,.055,len(vv)),vv,color=colors[g],marker='o' if j==0 else '^',s=23,alpha=.7);ax.hlines(vv.mean(),xx-.10,xx+.10,color='#243746',lw=1.6)
    ax.set(xticks=range(4),xticklabels=GROUPS,ylabel='Normalized intact-DNA AUC / 30 min',xlabel='Circle: E48  |  Triangle: R24',title='F | MNase digestion summary');fig.tight_layout();savefig(fig,folder,'29_MNase_AUC',status)
    if power is not None:
        fig,ax=plt.subplots(figsize=(8,4.8));df=pd.DataFrame(power);df=df[df.scenario=='base_grid']
        for loss,c in [(0,'#216a80'),(.01,'#b27435')]:
            v=df[(df.loss_prob_per_R24_animal==loss)&(df.nominal_delta_pp==-10)].sort_values('tanks_per_group_per_block');x=v.blocks*v.tanks_per_group_per_block;y=v.unconditional_rejection_rate*100;ax.errorbar(x,y,yerr=[y-v.mc_ci_low*100,v.mc_ci_high*100-y],marker='o',capsize=4,lw=2,color=c,label=f'Per-animal missingness {loss:.0%}')
        ax.axhline(80,color='#83939d',ls='--',lw=1);ax.set(ylim=(0,100),xlabel='Independent tanks per group across 3 blocks',ylabel='Unconditional rejection rate (%)',title='D | Design sensitivity under hypothetical assumptions');ax.legend(frameon=False);fig.tight_layout();savefig(fig,folder,'27_power_sensitivity','SIMULATION_ONLY')

def run(root,out,approval=None,do_power=True):
    started=time.perf_counter();cfg,d=load(root);qc=validate(root,cfg,d);frozen=freeze(root);status=approve(cfg,frozen,approval);out=Path(out);out.mkdir(parents=True,exist_ok=False);env=environment();
    require(env['available_bytes']>2*1024**3,'可用記憶體不足')
    with threadpool_limits(limits=4):
        env['threadpools_during_run']=threadpool_info()
        animals,tank=derive(cfg,d);pr=primary(cfg,tank);sec=secondary(cfg,tank);rec=recovery(cfg,tank);decomp=decomposition(cfg,d);mix=mixed_time(cfg,tank)
        power=[power_sim(n=n,nsim=1000,loss_prob=loss,delta_pp=delta,seed=SEED+n*100+int(loss*1000)+int(delta+20)) for n in (3,5,7) for loss in (0,.01) for delta in (-10,0)] if do_power else None
        if power is not None:
            for idx,kwargs in enumerate([{'k':1},{'k':4},{'tank_sd':.4},{'rho':.2},{'rho':.85},{'blocks':4}]) :
                p=power_sim(nsim=1000,seed=SEED+5000+idx,**kwargs);p['scenario']='sensitivity_'+str(idx+1);power.append(p)
            for p in power[:12]:p['scenario']='base_grid'
        # Descriptive pointwise contrasts are the predeclared fallback, not a new primary endpoint.
        pointwise=pd.DataFrame([contrast(tank,'phago',tt,expected=cfg['animals_per_time'],blocks=cfg['blocks'],n=cfg['tanks_per_group']) for tt in TIMES]);pointwise.assign(data_status=status).to_csv(out/'time_contrasts.csv',index=False)
        d['samples'].merge(d['tanks'][['tank_id','group','batch']],on='tank_id').groupby(['group','time','status']).size().rename('n_planned_slots').reset_index().assign(data_status=status).to_csv(out/'sample_status_by_group.csv',index=False)
        dd=d['disposition'].merge(d['tanks'][['tank_id','group','batch']],on='tank_id');dd[['dead_interval','removed_interval','remaining_n']]=dd[['dead_interval','removed_interval','remaining_n']].apply(pd.to_numeric);dd.groupby(['group','time'])[['dead_interval','removed_interval','remaining_n']].sum().reset_index().assign(data_status=status).to_csv(out/'disposition_by_group.csv',index=False)
        d['observations'].loc[d['observations'].qc!='pass'].assign(data_status=status).to_csv(out/'assay_failures.csv',index=False)
        d['samples'].loc[d['samples'].status!='collected'].assign(data_status=status).to_csv(out/'uncollected_samples.csv',index=False)
        d['observations'].groupby(['feature','qc']).size().rename('n_rows').reset_index().assign(data_status=status).to_csv(out/'assay_qc_by_feature.csv',index=False)
        animals.assign(data_status=status).to_csv(out/'animal_endpoints.csv',index=False);tank.assign(data_status=status).to_csv(out/'tank_endpoints.csv',index=False);sec.assign(data_status=status).to_csv(out/'secondary.csv',index=False);rec.assign(data_status=status).to_csv(out/'recovery.csv',index=False);jsonwrite(out/'primary.json',dict(data_status=status,**pr));jsonwrite(out/'composition.json',dict(data_status=status,**decomp));jsonwrite(out/'mixed_time.json',dict(data_status=status,**mix));jsonwrite(out/'freeze.json',frozen);jsonwrite(out/'qc.json',dict(data_status=status,**qc));
        if power is not None:pd.DataFrame(power).to_csv(out/'power_simulation.csv',index=False)
        plots(tank,sec,pr,power,out/'figures',status)
        if approval and cfg['data_kind']=='local_research':jsonwrite(out/'pi_review_record.json',json.loads(Path(approval).read_text()))
    rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if platform.system()=='Darwin' else 1024);report=dict(status=status,scientific_release=False,mac_arm64_environment=env['mac_arm64'],environment=env,elapsed_seconds=time.perf_counter()-started,peak_self_RSS_bytes=int(rss),swap_after_bytes=psutil.swap_memory().used,code_sha256=sha(__file__),primary_status=pr['status'],mixed_model_status=mix['status'],limits={'threads':4,'soft_analysis_RSS_GB':24,'scope':'process RSS high-water mark; not machine-wide peak, not M5 benchmark' },prediction_release=False);report['within_soft_RSS_budget']=rss<=24_000_000_000;report['disk_free_meets_planning_target']=env['disk_free_bytes']>=100_000_000_000;jsonwrite(out/'run_report.json',report)
    # output checksums excluding the manifest itself
    jsonwrite(out/'output_hashes.json',{str(p.relative_to(out)):sha(p) for p in sorted(out.rglob('*')) if p.is_file()});return report

def cli():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('fixture');a.add_argument('--out',required=True);a=sub.add_parser('validate');a.add_argument('--data',required=True);a=sub.add_parser('freeze');a.add_argument('--data',required=True);a.add_argument('--out',required=True);a=sub.add_parser('run');a.add_argument('--data',required=True);a.add_argument('--out',required=True);a.add_argument('--approval');a.add_argument('--skip-power',action='store_true');a=sub.add_parser('power');a.add_argument('--config',required=True);a.add_argument('--out',required=True);a=sub.add_parser('env');a.add_argument('--out',required=True);a.add_argument('--require-mac-arm64',action='store_true');args=p.parse_args()
    if args.cmd=='fixture':make_fixture(args.out)
    elif args.cmd=='validate':c,d=load(args.data);print(json.dumps(validate(args.data,c,d),ensure_ascii=False,indent=2))
    elif args.cmd=='freeze':jsonwrite(args.out,freeze(args.data))
    elif args.cmd=='power':
        kwargs=json.loads(Path(args.config).read_text());jsonwrite(args.out,power_sim(**kwargs))
    elif args.cmd=='run':print(json.dumps(run(args.data,args.out,args.approval,not args.skip_power),ensure_ascii=False,indent=2))
    else:
        e=environment();jsonwrite(args.out,e);require(not args.require_mac_arm64 or e['mac_arm64'],'不是原生 arm64 macOS；停止');print(json.dumps(e,ensure_ascii=False,indent=2))
if __name__=='__main__':cli()
