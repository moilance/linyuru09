"""Local research reference workflow: Aim1 biostatistics -> independent trajectory validation -> field ML.
Synthetic fixtures are not experimental findings. Real mode is a research draft, never decision release.
"""
from __future__ import annotations
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[k]='4'
import argparse, hashlib, json, math, platform, resource, sqlite3, sys, time, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import expit,logit
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold,GridSearchCV
from sklearn.metrics import brier_score_loss,roc_auc_score,average_precision_score,log_loss
from sklearn.exceptions import ConvergenceWarning
from threadpoolctl import threadpool_limits
import statsmodels.api as sm
import statsmodels.formula.api as smf
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'legacy'/'aim1'))
import workflow as aim1
SEED=20261204
G=['C','A','R','S']; T=['T0','E48','R6','R24','R72']; PHASE={6:'R6',24:'R24',72:'R72'}
A=['peak_drop','down_auc','down_hours','episodes','max_rate','exposure_hours','recovery_hours','salinity_now','baseline_salinity','do_min','temperature_range','rain24','feed_ratio','age_days']
AE=A+['trajectory_delta_pp']; B=A+['phago','osm']; C=B+['marker_log2']; BE=B+['trajectory_delta_pp']; CE=C+['trajectory_delta_pp']
# No p-value, outcome, sample ID, farm ID, scenario truth or future record in any model.
FEATURES={'A':A,'AE':AE,'B':B,'BE':BE,'C':C,'CE':CE}
UNITS={'do_min':'mg/L','temperature_range':'degC','rain24':'mm','feed_ratio':'ratio','age_days':'day','phago':'fraction','osm':'mOsm/kg','marker_log2':'log2_ratio'}
COLS={
 'lab_water':['study_id','tank_id','bin_start','bin_end','available_at','value','unit','qc','source_id'],
 'field_windows':['index_id','farm_id','pond_id','cycle_id','water_network_id','event_cluster_id','partition','t0','episode_start','recovery_at','episode_known_at','active_at_index','followup_complete','y','event_id','event_at','label_available_at','source_id'],
 'field_water':['index_id','bin_start','bin_end','available_at','value','unit','qc','source_id'],
 'field_features':['index_id','feature','value','unit','observed_at','available_at','method_id','qc','source_id'],
 'feature_release':['feature','unit','method_id','level','evidence_id','reviewer','approved_at'],
 'sources':['source_id','relative_path','sha256','kind']}

def require(ok,msg):
 if not bool(ok):raise ValueError(msg)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for x in iter(lambda:f.read(1024*1024),b''):h.update(x)
 return h.hexdigest()
def jwrite(p,d):Path(p).write_text(json.dumps(d,ensure_ascii=False,indent=2,allow_nan=False,default=str)+'\n',encoding='utf-8')
def stamp(x):return pd.Timestamp(x).isoformat()
def ts(s):
 s=pd.Series(s)
 require(s.astype(str).str.contains(r'(?:Z|[+-]\d\d:\d\d)$',regex=True).all(),'缺少時區或時間')
 return pd.to_datetime(s,utc=True,format='mixed',errors='raise')
def canonical_json_hash(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
def input_hashes(root):
 root=Path(root).resolve(); files={}
 for p in sorted(root.rglob('*')):
  require(not p.is_symlink(),'資料目錄不得含符號連結')
  if p.is_file(): files[str(p.relative_to(root))]=sha(p)
 return files

def settings():return dict(protocol='LINKED_V1',origin='SYNTHETIC_ONLY',baseline_hours=6,exposure_hours=48,stabilization_hours=2,
 baseline_sd_max=.25,baseline_diff_max=1.0,peak_tol=.6,auc_tol=4.0,curve_rmse_tol=.40,recovery_tol=.5,
 deviation_detect=.5,lab_validation_rmse_pp=8.0,lab_validation_max_abs_pp=12.0,
 max_feature_age_h={x:72 if x in ['phago','osm','marker_log2'] else 24 for x in UNITS},
 min_feature_release_level='L3',bootstrap_min_groups=8,synthetic_warning_threshold=.30,trajectory_frozen_at='2027-01-01T00:00:00+08:00',method_status='synthetic_example_only',seed=SEED)
def template(g):
 # Hour-bin mean deficit, NOT a validated salinity prescription. Δ=4 g/kg only in the simulation.
 q=np.zeros(48)
 if g=='A':q[42:48]=4
 if g=='R':
  for a in [10,28,46]:q[a:a+2]=4
 if g=='S':q[:]=.5
 return q

def make_fixture(root,seed=SEED):
 root=Path(root);root.mkdir(parents=True,exist_ok=False);rng=np.random.default_rng(seed);cfg=settings();cfg['seed']=seed;jwrite(root/'protocol.json',cfg)
 lab=[]
 for name,add in [('lab_development',0),('lab_validation',8107)]:
  aim1.make_fixture(root/name,seed=seed+add);st=root/name/'study.json';s=json.loads(st.read_text());s['study_id']='SYN_'+name.upper();jwrite(st,s)
  if name=='lab_validation':
   # Physically separate study namespaces; distinct synthetic batch dates as well as RNG seed.
   for tab,cols in {'tanks':['exposure_start','exposure_end','recovery_at'],'samples':['collected_at'],'observations':['measured_at','available_at'],'water':['sampled_at']}.items():
    fp=root/name/(tab+'.csv');v=pd.read_csv(fp,keep_default_na=False)
    for col in cols:v[col]=v[col].map(lambda x:stamp(pd.Timestamp(x)+pd.Timedelta(days=120)) if x else '')
    v.to_csv(fp,index=False)
  # Independently generated synthetic traces paired with the synthetic lab fixtures.
  for row in pd.read_csv(root/name/'tanks.csv').itertuples():
   start=pd.Timestamp(row.exposure_start);base=25+rng.normal(0,.08)
   for h in range(-6,122):
    val=base-(template(row.group)[h] if 0<=h<48 else 0)+rng.normal(0,.035)
    a=start+pd.Timedelta(hours=h);b=a+pd.Timedelta(hours=1)
    lab.append([s['study_id'],row.tank_id,stamp(a),stamp(b),stamp(b+pd.Timedelta(minutes=1)),val,'g/kg','pass','SYN_SOURCE'])
 windows=[];water=[];feat=[];releases=[]
 for f,u in UNITS.items():releases.append([f,u,'SYN_'+f,'L3' if f in ['phago','osm','marker_log2'] else 'ENV','SYN_SOURCE','synthetic_fixture','2026-12-01T00:00:00+08:00'])
 for fi in range(8):
  farm=f'SYN_F{fi+1:02}';farm_shift=rng.normal(0,.3)
  for pi in range(3):
   pond=f'{farm}_P{pi+1}';pond_shift=rng.normal(0,.15)
   for cy in (range(3) if fi<6 else [2]):
    cycle=f'{pond}_C{cy+1}';part='development' if cy<2 else ('later_cycle' if fi<6 else 'new_farm')
    begin=pd.Timestamp('2032-01-01T08:00:00+08:00')+pd.Timedelta(days=160*cy)
    for j in range(12):
     i=f'{cycle}_W{j+1:02}';t=begin+pd.Timedelta(days=8*j);phase=int(rng.choice([6,24,72]));rec=t-pd.Timedelta(hours=phase);st=rec-pd.Timedelta(hours=50);g=str(rng.choice(G));base=25+rng.normal(0,.25)
     delta=template(g).copy(); unmatch=rng.random()<.09
     if unmatch:delta[0:12]+=2.2
     delay=rng.random()<.04;bad=rng.random()<.035
     missing_bin=int(rng.integers(0,48)) if bad else -999
     for h in range(-6,50+phase):
      if h==missing_bin:continue
      x=base-(delta[h] if 0<=h<48 else 0)+rng.normal(0,.06);a=st+pd.Timedelta(hours=h);b=a+pd.Timedelta(hours=1)
      avail=b+pd.Timedelta(minutes=0 if b==t else 5)
      if delay and h==40:avail=t+pd.Timedelta(hours=2)
      water.append([i,stamp(a),stamp(b),stamp(avail),x,'g/kg','pass','SYN_SOURCE'])
     z,bio,m=rng.normal(size=3); # independent latent mechanism; never reads estimated lab coefficients
     phago=float(expit(.20-.60*bio-(.38 if g=='R' and phase==24 else 0)+rng.normal(0,.25)))
     osm=float(710+18*bio+rng.normal(0,10));mark=float(m+.25*bio+rng.normal(0,.22))
     values={'do_min':float(np.clip(5.5-.5*z+rng.normal(0,.4),2,9)),'temperature_range':abs(2+.45*z),'rain24':max(0,9+5*z+rng.normal(0,5)),'feed_ratio':float(np.clip(.90-.05*z-.04*bio+rng.normal(0,.05),.4,1.25)),'age_days':20+8*j,'phago':phago,'osm':osm,'marker_log2':mark}
     # Event probability is arbitrary synthetic signal, not a real response or evidence for extra information.
     y=int(rng.random()<expit(-1.8+.50*z+.75*bio+.50*m+(.7 if g=='R' and phase==24 else 0)+farm_shift+pond_shift))
     known=bool(rng.random()>.035);active=bool(rng.random()<.015)
     event=stamp(t+pd.Timedelta(hours=12)) if y and known else ''
     windows.append([i,farm,pond,cycle,f'{farm}_WATER',i,part,stamp(t),stamp(st),stamp(rec),stamp(rec),int(active),int(known),str(y) if known else '',i+'_EVENT' if y and known else '',event,stamp(t+pd.Timedelta(hours=60)) if known else '', 'SYN_SOURCE'])
     for f,v in values.items():
      isbio=f in ['phago','osm','marker_log2'];meas=t-pd.Timedelta(hours=12 if isbio else 1);late=isbio and rng.random()<(.18 if f=='marker_log2' else .08)
      av=t+pd.Timedelta(hours=2) if late else t-pd.Timedelta(minutes=5);qc='fail' if isbio and rng.random()<.025 else 'pass'
      feat.append([i,f,v,UNITS[f],stamp(meas),stamp(av),'SYN_'+f,qc,'SYN_SOURCE'])
 note=root/'synthetic_source.txt';note.write_text('SYNTHETIC_ONLY. Entirely generated data, no farmer, shrimp, instrument or observed result. Lab curves are simulated hour means; health labels are synthetic.\n',encoding='utf-8')
 data={'lab_water':lab,'field_windows':windows,'field_water':water,'field_features':feat,'feature_release':releases,'sources':[['SYN_SOURCE',note.name,sha(note),'synthetic_generator_note']]}
 for n,rows in data.items():pd.DataFrame(rows,columns=COLS[n]).to_csv(root/(n+'.csv'),index=False)
 return root

def read_tables(root):
 root=Path(root).resolve();cfg=json.loads((root/'protocol.json').read_text());require(cfg['protocol']=='LINKED_V1','未知協定');require(cfg['origin'] in ['SYNTHETIC_ONLY','LOCAL_RESEARCH_DRAFT'],'未知資料性質');require([cfg[k] for k in ('baseline_hours','exposure_hours','stabilization_hours')]==[6,48,2],'此參考實作僅支援固定時間格；正式設計更動另驗收')
 require(isinstance(cfg['bootstrap_min_groups'],int) and cfg['bootstrap_min_groups']>=8,'群集CI至少8群集之程式下限；正式規模另審')
 for k in ['baseline_sd_max','baseline_diff_max','peak_tol','auc_tol','curve_rmse_tol','recovery_tol','deviation_detect','lab_validation_rmse_pp','lab_validation_max_abs_pp']:require(np.isfinite(cfg[k]) and cfg[k]>0,'品質參數無效 '+k)
 d={}
 for n,c in COLS.items():
  p=root/(n+'.csv');require(p.stat().st_size<=250_000_000,'超出核心表250 MB，需按事件切片驗收');x=pd.read_csv(p,dtype=str,keep_default_na=False);require(list(x.columns)==c,'欄位不符 '+n);d[n]=x
 s=d['sources'];require(s.source_id.is_unique and s.source_id.ne('').all(),'來源ID')
 for row in s.itertuples():
  p=(root/row.relative_path).resolve();require(p.is_relative_to(root) and p.is_file() and sha(p)==row.sha256,'原始來源雜湊或路徑不符')
 for n in ['lab_water','field_windows','field_water','field_features']:require(set(d[n].source_id)<=set(s.source_id),'來源未登錄 '+n)
 require(set(d['feature_release'].evidence_id)<=set(s.source_id),'特徵放行證據未登錄')
 for n in ['lab_water','field_water']:
  x=d[n];require(x.unit.eq('g/kg').all(),'鹽度單位不同，不直接轉換');require(x.qc.isin(['pass','fail','missing']).all(),'QC 狀態');
  for k in ['bin_start','bin_end','available_at']:x[k]=ts(x[k]).array
  require((x.bin_end-x.bin_start==pd.Timedelta(hours=1)).all() and (x.available_at>=x.bin_end).all(),'hour-bin 時間錯誤');x['value']=pd.to_numeric(x.value,errors='coerce');require(np.isfinite(x.loc[x.qc=='pass','value']).all() and x.loc[x.qc=='pass','value'].ge(0).all(),'pass鹽度數值無效');keys=['study_id','tank_id','bin_start'] if n=='lab_water' else ['index_id','bin_start'];require(not x.duplicated(keys).any(),'重複水質時格')
 return cfg,d

def approval(root,cfg,ap,hashes):
 if cfg['origin']=='SYNTHETIC_ONLY':return None
 require(ap is not None,'真實資料須PI核准');a=json.loads(Path(ap).read_text());require(a.get('input_manifest_sha256')==canonical_json_hash(hashes),'核准與資料快照不同')
 require(all(a.get(x) is True for x in ['rights_confirmed','ethics_confirmed','methods_confirmed','independent_labs_confirmed','thresholds_locked_before_analysis','field_event_definition_locked','split_confirmed','analysis_draft_authorized']) and a.get('reviewer'),'核准缺項');ts([a['reviewed_at']]);require(cfg['method_status']=='PI_LOCKED','真實研究協定未鎖定');require(a.get('trajectory_frozen_at')==cfg['trajectory_frozen_at'],'演變鎖定時間未核准')
 # approval JSON and two old Aim1 approval files must be outside the frozen input root.
 return a

def get_curve(g,start,rec,t0,cfg,strict=True):
 # Data are one-hour mean bins; do not bridge missing bins or use observations after cutoff.
 start=pd.Timestamp(start);rec=pd.Timestamp(rec);t0=pd.Timestamp(t0)
 duration=(rec-start).total_seconds()/3600-cfg['stabilization_hours'];recovery=(t0-rec).total_seconds()/3600
 if duration<1 or duration>168 or duration!=int(duration) or recovery<0 or recovery>168 or recovery!=int(recovery):return None,0.,'unsupported_hour_grid'
 duration=int(duration)
 expected=pd.date_range(start-pd.Timedelta(hours=6),t0-pd.Timedelta(hours=1),freq='h')
 v=g[(g.available_at<=t0)&(g.bin_end<=t0)&(g.qc=='pass')].set_index('bin_start').value.reindex(expected)
 coverage=float(v.notna().mean()) if len(v) else 0.
 if len(v)<6+duration+cfg['stabilization_hours'] or coverage!=1:return None,coverage,'missing_or_late_hour_bins'
 base=float(v.iloc[:6].mean());sd=float(v.iloc[:6].std(ddof=1));
 if sd>cfg['baseline_sd_max']:return None,coverage,'unstable_baseline'
 a=v.to_numpy();signed=base-a[6:6+duration];down=np.maximum(signed,0);mask=down>=cfg['deviation_detect'];episodes=int(np.sum(mask & ~np.r_[False,mask[:-1]]));recvals=a[6+duration:];
 result=dict(baseline_salinity=base,baseline_sd=sd,peak_drop=float(down.max()),down_auc=float(down.sum()),down_hours=int(mask.sum()),episodes=episodes,max_rate=float(np.max(np.abs(np.diff(a)))),exposure_hours=duration,recovery_hours=(t0-rec).total_seconds()/3600,salinity_now=float(a[-1]),max_recovery_deviation=float(np.max(np.abs(recvals-base))) if len(recvals) else 999.,signed=signed)
 return result,coverage,'ok'

def laboratory(root,cfg,d,ap):
 lab=[];est=[];frozen={};templates={};lab_matches=[];all_tanks=[];primary=[];study_ids=[]
 for name in ['lab_development','lab_validation']:
  folder=Path(root)/name;c,tables=aim1.load(folder);aim1.validate(folder,c,tables);fr=aim1.freeze(folder);frozen[name]=fr
  require((c['data_kind']=='synthetic')==(cfg['origin']=='SYNTHETIC_ONLY'),'禁止合成與真實混用');
  if cfg['origin']!='SYNTHETIC_ONLY':aim1.approve(c,fr,ap[name+'_approval_path'])
  require(c['study_id'] not in study_ids,'獨立Study ID 重複');study_ids.append(c['study_id'])
  animals,tank=aim1.derive(c,tables);all_tanks.append(tank.assign(study_id=c['study_id'],split=name,origin=cfg['origin']))
  pr=aim1.primary(c,tank);primary.append(dict(split=name,study_id=c['study_id'],**pr));require(pr['status']=='ESTIMATED_DRAFT','主要統計失效，不建立此示範演變特徵')
  w=d['lab_water'][d['lab_water'].study_id==c['study_id']];require(set(w.tank_id)==set(tables['tanks'].tank_id),'缸曝露資料未對應')
  curves={g:[] for g in G};baselines={g:[] for g in G}
  for row in tables['tanks'].itertuples():
   start,rec=pd.Timestamp(row.exposure_start),pd.Timestamp(row.recovery_at);require(pd.Timestamp(row.exposure_end)-start==pd.Timedelta(hours=48),'暴露窗非48小時');
   # retrospective lab trajectory estimation after all raw observations available, but evaluate hour-bin coverage at rec+72.
   # In lab, a bin can be recorded a little after its interval; use separate retrospective copy of receipt times for geometry only.
   w0=w[w.tank_id==row.tank_id].copy();require(w0.qc.eq('pass').all(),'室內暴露QC不全');w0['available_at']=w0.bin_end
   q,cover,why=get_curve(w0,start,rec,rec+pd.Timedelta(hours=72),cfg);require(q is not None and q['max_recovery_deviation']<=cfg['recovery_tol'],'室內軌跡不完整或未恢復 '+why)
   curves[row.group].append(q['signed']);baselines[row.group].append(q['baseline_salinity']);lab.append(dict(split=name,study_id=c['study_id'],tank_id=row.tank_id,group=row.group,**{k:v for k,v in q.items() if k!='signed'}))
  med={g:np.mean(curves[g],axis=0) for g in G};bs={g:float(np.mean(baselines[g])) for g in G};
  if name=='lab_development':
   templates={g:{'signed':med[g].tolist(),'baseline':bs[g]} for g in G}
  for g in G:
   for v,baseline in zip(curves[g],baselines[g]):
    q=np.asarray(templates[g]['signed']);require(np.sqrt(np.mean((v-q)**2))<=cfg['curve_rmse_tol'] and abs(baseline-templates[g]['baseline'])<=cfg['baseline_diff_max'],'室內曲線超出已鎖定支撐範圍');lab_matches.append(True)
  # Quantify A/R matching as a group-level diagnostic (physical/SOP approval still required).
  for g in ['R','S']:
   require(abs(np.maximum(med[g],0).sum()-np.maximum(med['A'],0).sum())<=cfg['auc_tol'],'累積暴露未匹配')
  require(abs(np.maximum(med['R'],0).max()-np.maximum(med['A'],0).max())<=cfg['peak_tol'],'A/R峰值未匹配')
  for tt in T:
   for g in ['A','R','S']:
    z=aim1.contrast(tank,'phago',tt,g1=g,g0='C',expected=c['animals_per_time'],blocks=c['blocks'],n=c['tanks_per_group']);require(z['status']=='ESTIMATED_DRAFT','時點效果不可估')
    est.append(dict(split=name,group=g,**z))
  # Most recent lab source time; do not use field outcome to estimate lab coefficients.
  frozen[name]['latest_available_at']=max(ts(tables['observations'].loc[tables['observations'].qc=='pass','available_at']).max(),w.available_at.max()).isoformat()
 require(set(d['lab_water'].study_id)==set(study_ids),'室內Study 對應錯誤')
 est=pd.DataFrame(est);a=est[est.split=='lab_development'].set_index(['group','time']);b=est[est.split=='lab_validation'].set_index(['group','time']);
 comp=a[['effect','ci_low','ci_high']].rename(columns={'effect':'dev_delta_pp','ci_low':'dev_ci_low','ci_high':'dev_ci_high'}).join(b[['effect','ci_low','ci_high']].rename(columns={'effect':'validation_delta_pp','ci_low':'validation_ci_low','ci_high':'validation_ci_high'}));comp['error_pp']=comp.dev_delta_pp-comp.validation_delta_pp
 # compare only eligible recovery phases; all 5 pointwise estimates retained; no tuning on validation.
 ev=comp[comp.index.get_level_values('time').isin(PHASE.values())];rmse=float(np.sqrt(np.mean(ev.error_pp**2)));mae=float(np.mean(np.abs(ev.error_pp)));mx=float(np.max(np.abs(ev.error_pp)));gate=rmse<=cfg['lab_validation_rmse_pp'] and mx<=cfg['lab_validation_max_abs_pp']
 params={g:{tt:0. if g=='C' else float(a.loc[(g,tt),'effect']) for tt in T} for g in G}
 model={'origin':cfg['origin'],'status':'ELIGIBLE_DRAFT' if gate else 'STOP_TRAJECTORY_VALIDATION','method':'tank equal means, pointwise block fixed effects, group minus concurrent C; independent lab validation; no smoothing/interpolation','params_delta_pp':params,'templates':templates,'input_freezes':frozen,'validation_mae_pp':mae,'validation_rmse_pp':rmse,'validation_max_abs_pp':mx,'validation_n_group_time':len(ev),'model_available_at':str(cfg['trajectory_frozen_at']),'not_measurement':True,'scientific_release':False}
 require(ts([model['model_available_at']]).iloc[0]>=max(pd.Timestamp(v['latest_available_at']) for v in frozen.values()),'演變模型鎖定時間早於實驗資料')
 model['model_sha256']=canonical_json_hash(model)
 return model,pd.concat(all_tanks,ignore_index=True),est,comp.reset_index(),pd.DataFrame(lab),primary

def validate_field(d,cfg):
 w=d['field_windows'].copy();require(w[['index_id','farm_id','pond_id','cycle_id','water_network_id','event_cluster_id']].ne('').all().all(),'空白識別');require(w.index_id.is_unique and w.index_id.ne('').all(),'決策索引重複');require(w.partition.isin(['development','later_cycle','new_farm']).all(),'分割未知')
 for k in ['t0','episode_start','recovery_at','episode_known_at']:w[k]=ts(w[k]).array
 require((w.episode_known_at<=w.t0).all() and (w.recovery_at<=w.episode_known_at).all() and (w.episode_start<w.recovery_at).all(),'情境資料於截點不可得或時間錯誤')
 for k in ['active_at_index','followup_complete']:require(w[k].isin(['0','1']).all(),'布林欄須0/1');w[k]=w[k].astype(int).astype(bool)
 require(w.y.isin(['','0','1']).all(),'標籤錯誤');w['y']=pd.to_numeric(w.y,errors='coerce');known=w.followup_complete;require(w.y.notna().eq(known).all(),'追蹤未知不能填陰性')
 for k in ['event_at','label_available_at']:
  present=w[k].ne('');v=pd.Series(pd.NaT,index=w.index,dtype='datetime64[ns, UTC]');v.loc[present]=ts(w.loc[present,k]);w[k]=v
 pos=w.y.eq(1);require(w.loc[pos,'event_id'].ne('').all() and w.loc[pos,'event_id'].is_unique and w.loc[~pos,'event_id'].eq('').all(),'事件ID重複或不符');require(w.event_at.notna().eq(pos).all(),'事件時間與標籤不符');require((w.loc[pos,'event_at']>w.loc[pos,'t0']).all() and (w.loc[pos,'event_at']<=w.loc[pos,'t0']+pd.Timedelta(hours=48)).all(),'事件不在48h窗');require(w.label_available_at.notna().eq(known).all() and (w.loc[known,'label_available_at']>=w.loc[known,'t0']+pd.Timedelta(hours=48)).all(),'標籤核驗時間不符')
 for key,parent in [('pond_id','farm_id'),('cycle_id','pond_id')]:require(w.groupby(key)[parent].nunique().max()==1,'父子識別不符')
 for k in ['cycle_id','event_cluster_id']:require(w.groupby(k).partition.nunique().max()==1,'週期/事件跨分割')
 for _,s in w.sort_values('t0').groupby('pond_id'):require((s.t0.diff().dropna()>=pd.Timedelta(hours=48)).all(),'主要窗口重疊')
 dev=w[w.partition=='development'];late=w[w.partition=='later_cycle'];new=w[w.partition=='new_farm'];require(min(len(dev),len(late),len(new))>0,'分割缺失');require(not(set(dev.farm_id)&set(new.farm_id)) and not(set(late.farm_id)&set(new.farm_id)) and set(late.farm_id)<=set(dev.farm_id),'新場域或較晚週期不符');require(not((set(dev.water_network_id)|set(late.water_network_id))&set(new.water_network_id)),'新場共享水系');require(dev.label_available_at.notna().any() and dev.label_available_at.dropna().max()<min(late.t0.min(),new.t0.min()),'開發標籤未在測試前取得')
 # Connected farms by common water/event groups for CV; never split connected sites.
 parent={f:f for f in w.farm_id.unique()}
 def find(a):
  while parent[a]!=a:parent[a]=parent[parent[a]];a=parent[a]
  return a
 for key in ['water_network_id','event_cluster_id']:
  for _,z in dev.groupby(key):
   fs=sorted(z.farm_id.unique());
   for f in fs[1:]:parent[find(f)]=find(fs[0])
 w['cv_group']=w.farm_id.map(find)
 # Evaluation grouping within each partition (water and event connected sites), not outcome-driven.
 for part,sub in w.groupby('partition'):
  parent={f:f for f in sub.farm_id.unique()}
  for key in ['water_network_id','event_cluster_id']:
   for _,z in sub.groupby(key):
    fs=sorted(z.farm_id.unique())
    for f in fs[1:]:parent[find(f)]=find(fs[0])
  w.loc[sub.index,'eval_cluster']=sub.farm_id.map(find)
 # Actual as-of record metadata cannot be learned from outcomes.

 for n in ['field_water','field_features']:require(set(d[n].index_id)<=set(w.index_id),'未對應決策 '+n)
 return w

def assemble(cfg,d,model,field_bridge_eligible=True):
 require(model['model_sha256']==canonical_json_hash({k:v for k,v in model.items() if k!='model_sha256'}),'演變模型雜湊不一致')
 w=validate_field(d,cfg)
 # Baseline A/B/C can be studied separately; E only available after lab and field-bridge lock.
 freeze_at=pd.Timestamp(model['model_available_at'])
 f=d['field_features'].copy();r=d['feature_release'].copy();require(not f.duplicated(['index_id','feature']).any(),'此版每截點每特徵只接受一個候選；多版本先事前規則選定');require(not r.duplicated(['feature','method_id']).any() and set(f.feature)<=set(UNITS),'特徵資格或名稱');require(f.unit.eq(f.feature.map(UNITS)).all(),'特徵單位錯誤');f['value']=pd.to_numeric(f.value,errors='coerce');require(np.isfinite(f.loc[f.qc=='pass','value']).all(),'合格特徵非有限');require(f.qc.isin(['pass','fail','missing']).all(),'特徵QC');require(f.loc[f.feature=='phago','value'].dropna().between(0,1).all(),'吞噬比例錯誤')
 for k in ['observed_at','available_at']:f[k]=ts(f[k]).array
 require((f.available_at>=f.observed_at).all(),'回報早於量測');r['approved_at']=ts(r.approved_at).array;require(r.evidence_id.ne('').all() and r.reviewer.ne('').all(),'方法放行無證據')
 f=f.merge(r,on=['feature','unit','method_id'],how='left',validate='many_to_one').merge(w[['index_id','t0']],on='index_id',validate='many_to_one');f['age_h']=(f.t0-f.observed_at).dt.total_seconds()/3600
 need=f.feature.isin(['phago','osm','marker_log2']);f['eligible']=(f.qc=='pass')&(f.available_at<=f.t0)&(f.age_h>=0)&(f.age_h<=f.feature.map(cfg['max_feature_age_h']))&(f.approved_at<=f.t0)&np.where(need,f.level=='L3',f.level=='ENV')
 f['reason']=np.select([f.qc.ne('pass'),f.available_at>f.t0,f.age_h>f.feature.map(cfg['max_feature_age_h']),~f.eligible],['qc_failed','late','stale','release_or_time_failed'],default='eligible')
 wide=f[f.eligible].pivot(index='index_id',columns='feature',values='value').reindex(columns=list(UNITS));wg={k:g for k,g in d['field_water'].groupby('index_id')};rows=[]
 for row in w.itertuples():
  q=None;coverage=0.;why='missing_water';sc=None;dist=None;delta=np.nan
  if row.index_id in wg:q,coverage,why=get_curve(wg[row.index_id],row.episode_start,row.recovery_at,row.t0,cfg)
  z={k:np.nan for k in A if k not in UNITS};
  if q is not None:
   z.update({k:q[k] for k in z})
   if q['exposure_hours']!=48:why='non_reference_exposure_duration'
   else:
    distances={g:float(np.sqrt(np.mean((q['signed']-np.asarray(model['templates'][g]['signed']))**2))) for g in G};sc=min(distances,key=distances.get);dist=distances[sc];
    phase=PHASE.get(q['recovery_hours']); tpl=np.asarray(model['templates'][sc]['signed']);
    match=(dist<=cfg['curve_rmse_tol'] and abs(q['baseline_salinity']-model['templates'][sc]['baseline'])<=cfg['baseline_diff_max'] and abs(q['peak_drop']-np.maximum(tpl,0).max())<=cfg['peak_tol'] and abs(q['down_auc']-np.maximum(tpl,0).sum())<=cfg['auc_tol'] and q['max_recovery_deviation']<=cfg['recovery_tol'] and phase is not None)
    if not match:why='outside_trajectory_support'
    elif model['status']!='ELIGIBLE_DRAFT':why='trajectory_validation_failed'
    elif not field_bridge_eligible:why='field_bridge_not_approved'
    elif freeze_at>=row.t0:why='trajectory_not_available_at_cutoff'
    else:delta=model['params_delta_pp'][sc][phase];why='eligible_model_estimate'
  rows.append(dict(index_id=row.index_id,**z,trajectory_delta_pp=delta,matched_scenario=sc,match_rmse=dist,water_coverage=coverage,trajectory_reason=why,trajectory_model_sha256=model['model_sha256']))
 x=w.merge(pd.DataFrame(rows),on='index_id',validate='one_to_one').merge(wide,left_on='index_id',right_index=True,how='left',validate='one_to_one');
 for tier,cols in FEATURES.items():
  x['input_ok_'+tier]=(~x.active_at_index)&x[cols].notna().all(axis=1);x['eval_ok_'+tier]=x['input_ok_'+tier]&x.followup_complete
 x['highest_input_tier']=np.select([x.input_ok_CE,x.input_ok_C,x.input_ok_BE,x.input_ok_B,x.input_ok_AE,x.input_ok_A],['CE','C','BE','B','AE','A'],default='REJECT')
 return x,f

def splits(df,n=3):
 require(df.cv_group.nunique()>=n,'開發獨立群集不足');pairs=list(GroupKFold(n_splits=n).split(df,df.y,df.cv_group));
 for a,b in pairs:require(not (set(df.iloc[a].cv_group)&set(df.iloc[b].cv_group)) and df.iloc[a].y.nunique()==2 and df.iloc[b].y.nunique()==2,'折內類別或獨立群集不足')
 return pairs

def fit(df,cols,n=3):
 require(set(cols)<=set(CE),'非事前特徵');pipe=Pipeline([('scale',StandardScaler()),('lr',LogisticRegression(solver='lbfgs',max_iter=2000,random_state=SEED))]);cv=splits(df,n)
 s=GridSearchCV(pipe,{'lr__C':[.1,1.,10.]},scoring='neg_brier_score',cv=cv,refit=True,n_jobs=1,error_score='raise')
 with warnings.catch_warnings():warnings.simplefilter('error',ConvergenceWarning);s.fit(df[cols],df.y.astype(int))
 return s

def scores(y,p):
 y=np.asarray(y,int);p=np.asarray(p,float);q={'n':len(y),'events':int(y.sum()),'brier':float(brier_score_loss(y,p)) if len(y) else None,'auc':None,'ap':None,'log_loss':None,'calibration_intercept':None,'calibration_slope':None}
 if len(np.unique(y))<2:return q
 q.update(auc=float(roc_auc_score(y,p)),ap=float(average_precision_score(y,p)),log_loss=float(log_loss(y,p,labels=[0,1])))
 try:
  lp=logit(np.clip(p,1e-6,1-1e-6))
  with warnings.catch_warnings():
   warnings.simplefilter('error');m=sm.GLM(y,sm.add_constant(lp),family=sm.families.Binomial()).fit();m0=sm.GLM(y,np.ones((len(y),1)),offset=lp,family=sm.families.Binomial()).fit()
   if m.converged and m0.converged and np.isfinite(m.params).all() and np.isfinite(m0.params).all():q.update(calibration_intercept=float(m0.params[0]),calibration_slope=float(m.params[1]))
 except Exception:pass
 return q

def paired_cluster_interval(loss,cluster,min_groups=8,draws=2000):
 # Descriptive conditional-on-frozen-model bootstrap; formal independent-cluster threshold PI-locks.
 a=pd.DataFrame({'loss':np.asarray(loss,float),'cluster':np.asarray(cluster)}).groupby('cluster').loss.agg(['sum','count']);n=len(a)
 if n<min_groups:return {'n_clusters':n,'ci_low':None,'ci_high':None,'uncertainty':'descriptive_only_insufficient_clusters'}
 rng=np.random.default_rng(SEED);idx=rng.integers(0,n,size=(draws,n));v=a['sum'].to_numpy()[idx].sum(1)/a['count'].to_numpy()[idx].sum(1);lo,hi=np.quantile(v,[.025,.975]);return {'n_clusters':n,'ci_low':float(lo),'ci_high':float(hi),'uncertainty':'paired_cluster_percentile_conditional_on_fixed_model'}

def fit_compare(x,trajectory_sha=None,input_sha=None,bootstrap_min_groups=8):
 metrics=[];preds=[];models=[];stops=[];weights=[];deltas=[]
 # Strong original A/B/C remains usable even if trajectory validation fails.
 for name,top,tiers in [('A_available','A',['A']),('AE_pair','AE',['A','AE']),('AB_pair','B',['A','B']),('ABC_pair','C',['A','B','C']),('ABE_pair','BE',['A','AE','B','BE']),('ABCE_pair','CE',['A','AE','B','BE','C','CE'])]:
  # Fit only rows whose labels are known in development. Predict EVERY eligible input row in test,
  # including unknown labels, to distinguish prospective coverage from evaluation coverage.
  q=x[x['input_ok_'+top]];d=q[(q.partition=='development')&q.followup_complete].reset_index(drop=True)
  try:
   outer=splits(d,3)
   for tr,va in outer:splits(d.iloc[tr].reset_index(drop=True),3)
  except (ValueError,TypeError) as e:stops.append(dict(cohort=name,reason=str(e)));continue
  for tier in tiers:
   cols=FEATURES[tier];oof=np.full(len(d),np.nan)
   for tr,va in outer:
    mod=fit(d.iloc[tr].reset_index(drop=True),cols,3);oof[va]=mod.predict_proba(d.iloc[va][cols])[:,1]
   metrics.append(dict(cohort=name,partition='development_nested_oof',tier=tier,**scores(d.y,oof)))
   mod=fit(d,cols,3);sc=mod.best_estimator_['scale'];lr=mod.best_estimator_['lr'];models.append(dict(cohort=name,tier=tier,features=cols,selected_C=float(mod.best_params_['lr__C']),intercept_std=float(lr.intercept_[0]),train_index_sha256=canonical_json_hash(sorted(d.index_id)),train_n=len(d),outer_folds=[{'train':sorted(d.iloc[tr].index_id.tolist()),'validation':sorted(d.iloc[va].index_id.tolist())} for tr,va in outer],trajectory_model_sha256=trajectory_sha if 'trajectory_delta_pp' in cols else None,input_manifest_sha256=input_sha,model_type='L2 logistic',data_origin='research_draft_no_deployment'))
   for feat,coef,mean,scale in zip(cols,lr.coef_[0],sc.mean_,sc.scale_):weights.append(dict(cohort=name,tier=tier,feature=feat,coefficient_std=float(coef),training_mean=float(mean),training_sd=float(scale)))
   for partition in ['later_cycle','new_farm']:
    e=q[q.partition==partition].copy();
    if len(e)==0:continue
    p=mod.predict_proba(e[cols])[:,1];e=e.assign(p=p);v=e[e.followup_complete];metrics.append(dict(cohort=name,partition=partition,tier=tier,**scores(v.y,v.p)))
    preds.append(e[['index_id','farm_id','cycle_id','eval_cluster','partition','followup_complete','y','p']].assign(cohort=name,tier=tier))
 p=pd.concat(preds,ignore_index=True) if preds else pd.DataFrame(columns=['index_id','farm_id','cycle_id','eval_cluster','partition','followup_complete','y','p','cohort','tier']);
 for (cohort,part),z in p[p.followup_complete].groupby(['cohort','partition']):
  wide=z.pivot(index=['index_id','farm_id','cycle_id','eval_cluster','y'],columns='tier',values='p').reset_index()
  for l,r in [('AE','A'),('B','A'),('C','B'),('BE','B'),('CE','C'),('BE','AE'),('CE','BE')]:
   if l in wide and r in wide:
    require(wide[[l,r]].notna().all().all(),'配對不完整');v=(wide[l]-wide.y)**2-(wide[r]-wide.y)**2;ci=paired_cluster_interval(v,wide.eval_cluster,bootstrap_min_groups);deltas.append(dict(cohort=cohort,partition=part,contrast=l+'-'+r,n=len(v),farms=wide.farm_id.nunique(),delta_brier=float(v.mean()),**ci))
 return pd.DataFrame(metrics),p,models,pd.DataFrame(weights),pd.DataFrame(deltas),stops

def policy_replay(x,p,cfg):
 """Offline policy comparison of held-out probabilities, not prospective alerts.
 In synthetic mode fixed 0.30 threshold is solely a code exercise. No real action output.
 """
 if cfg['origin']!='SYNTHETIC_ONLY':return pd.DataFrame(),pd.DataFrame()
 # Every candidate policy uses already trained and evaluated branch models; priority is fixed, not selected by test outcomes.
 routes=[('CE','ABCE_pair'),('C','ABC_pair'),('BE','ABE_pair'),('B','AB_pair'),('AE','AE_pair'),('A','A_available')]
 lookup={(r.index_id,r.tier,r.cohort):r.p for r in p.itertuples()};records=[]
 for row in x[x.partition!='development'].itertuples():
  for policy,order in [('A_only',[('A','A_available')]),('candidate_with_trajectory',routes)]:
   tier='REJECT';prob=np.nan
   for k,cohort in order:
    key=(row.index_id,k,cohort)
    if key in lookup:tier=k;prob=float(lookup[key]);break
   alert=bool(np.isfinite(prob) and prob>=cfg['synthetic_warning_threshold']);records.append(dict(index_id=row.index_id,partition=row.partition,policy=policy,tier=tier,p=prob,alert=alert,at_risk=not row.active_at_index,followup_complete=row.followup_complete,y=row.y,origin='SYNTHETIC_OFFLINE_REPLAY'))
 z=pd.DataFrame(records);metrics=[]
 for (part,policy),g in z.groupby(['partition','policy']):
  risk=g[g.at_risk];known=risk[risk.followup_complete];positives=known.y.eq(1);negatives=known.y.eq(0);metrics.append(dict(partition=part,policy=policy,scheduled=len(g),at_risk=len(risk),served=int(risk.tier.ne('REJECT').sum()),events=int(positives.sum()),alerted_event_windows=int((positives&known.alert).sum()),missed_including_reject=int((positives&~known.alert).sum()),negative_alert_windows=int((negatives&known.alert).sum()),unknown_alert_windows=int((~risk.followup_complete&risk.alert).sum()),note='OFFLINE threshold example; no actual alert completion time, no lead-time or management benefit'))
 return z,pd.DataFrame(metrics)

def coverage(x):
 rows=[]
 for part,g in x.groupby('partition'):
  rows.append(dict(partition=part,scheduled=len(g),at_risk=int((~g.active_at_index).sum()),followup_known=int(g.followup_complete.sum()),events=int(g.y.sum()),**{'input_'+t:int(g['input_ok_'+t].sum()) for t in FEATURES},**{'eval_'+t:int(g['eval_ok_'+t].sum()) for t in FEATURES}))
 return pd.DataFrame(rows)

def run(root,out,ap_path=None):
 start=time.perf_counter();root=Path(root).resolve();out=Path(out).resolve();require(not out.is_relative_to(root),'輸出不得寫入原始資料');require(not out.exists(),'輸出必須為新版本目錄');hashes=input_hashes(root);cfg,d=read_tables(root);ap=approval(root,cfg,ap_path,hashes);out.mkdir(parents=True);jwrite(out/'input_manifest.json',{'files':hashes,'sha256':canonical_json_hash(hashes)})
 with threadpool_limits(limits=4):
  model,tank,est,comp,lab,primary=laboratory(root,cfg,d,ap)
  bridge_ok=(cfg['origin']=='SYNTHETIC_ONLY')
  if ap is not None and ap.get('field_labs_bridge_confirmed') is True and ap.get('trajectory_model_sha256')==model['model_sha256'] and ap.get('bridge_evidence_id') in set(d['sources'].source_id) and ap.get('bridge_reviewed_at'):
   bridge_ok=ts([ap['bridge_reviewed_at']]).iloc[0]<=pd.Timestamp(cfg['trajectory_frozen_at'])
  x,f=assemble(cfg,d,model,bridge_ok);m,p,models,weights,delta,stops=fit_compare(x,model['model_sha256'],canonical_json_hash(hashes),int(cfg['bootstrap_min_groups']));cov=coverage(x);replay,policy=policy_replay(x,p,cfg)
 require(input_hashes(root)==hashes,'原始輸入於分析中被修改')
 # Explicit ML input table excludes future labels, followup and IDs that are not candidate features.
 asof=x[['index_id','t0']+list(dict.fromkeys(CE))+['trajectory_model_sha256','trajectory_reason']+['input_ok_'+t for t in FEATURES]]
 labels=x[['index_id','y','event_id','event_at','label_available_at','followup_complete']]
 tables={'ml_features_asof':asof,'labels_for_evaluation':labels,'lab_tank_endpoints':tank,'lab_pointwise_effects':est,'lab_independent_validation':comp,'lab_exposure_summary':lab,'field_input_audit':x,'field_feature_eligibility':f,'coverage':cov,'metrics':m,'paired_predictions':p,'model_coefficients':weights,'paired_deltas':delta,'policy_replay':replay,'policy_summary':policy}
 for n,t in tables.items():
  if 'origin' not in t.columns:t=t.assign(origin=cfg['origin']);tables[n]=t
  t.to_csv(out/(n+'.csv'),index=False)
 jwrite(out/'trajectory_model.json',model);jwrite(out/'lab_primary.json',primary);jwrite(out/'model_cards.json',models);jwrite(out/'model_stops.json',stops)
 # Local immutable-by-convention snapshot; source folder remains read-only. SQL is a research table, not server or release service.
 with sqlite3.connect(out/'research_snapshot.sqlite') as con:
  for name,t in {**d,**tables}.items():
   if len(t.columns):t.to_sql(name,con,index=False,if_exists='fail')
  require(con.execute('PRAGMA integrity_check').fetchone()[0]=='ok','SQLite完整性')
 # Visual QA with fully labelled synthetic or draft origin. No inference from these example metrics.
 if len(m):
  a=m[(m.cohort=='ABCE_pair')&(m.partition.isin(['later_cycle','new_farm']))];
  if len(a):
   fig,ax=plt.subplots(figsize=(8,4.5));
   for k,(part,g) in enumerate(a.groupby('partition')):ax.bar(np.arange(len(g))+(k-.5)*.35,g.brier,.35,label=part)
   ax.set_xticks(range(len(g)),g.tier);ax.set_ylabel('Brier score (lower is better)');ax.set_title(cfg['origin']+' | matched A/B/C and trajectory variants');ax.legend();fig.tight_layout();fig.savefig(out/'matched_brier.png',dpi=300);fig.savefig(out/'matched_brier.pdf');plt.close(fig)
 rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if platform.system()=='Darwin' else 1024)
 report=dict(origin=cfg['origin'],protocol=cfg['protocol'],scientific_release=False,prediction_release=False,trajectory_status=model['status'],field_bridge_eligible=bool(bridge_ok),lab_development_tanks=int(tank[tank.split=='lab_development'].tank_id.nunique()),lab_validation_tanks=int(tank[tank.split=='lab_validation'].tank_id.nunique()),field_windows=len(x),field_water_rows=len(d['field_water']),field_feature_rows=len(d['field_features']),trajectory_eligible=int(x.input_ok_AE.sum()),lab_validation_mae_pp=model['validation_mae_pp'],lab_validation_rmse_pp=model['validation_rmse_pp'],lab_validation_max_abs_pp=model['validation_max_abs_pp'],model_comparisons=len(m),stops=stops,coverage=cov.to_dict('records'),elapsed_seconds=time.perf_counter()-start,peak_rss_mib=rss/1024**2,platform=platform.platform(),python=sys.version,code_sha256=sha(__file__),versions={k:__import__('importlib.metadata',fromlist=['version']).version(k) for k in ['numpy','pandas','scipy','statsmodels','scikit-learn','matplotlib']},limits='CPU 4 threads; no M5 benchmark; no raw instrument processing, true farm verification, formal statistical intervals for external metrics, model deployment or AquaOmics connection')
 jwrite(out/'report.json',report);jwrite(out/'output_hashes.json',{p.name:sha(p) for p in sorted(out.iterdir()) if p.is_file()});return report

def cli():
 p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True);a=s.add_parser('fixture');a.add_argument('--out',required=True);a=s.add_parser('run');a.add_argument('--data',required=True);a.add_argument('--out',required=True);a.add_argument('--approval');a=s.add_parser('freeze');a.add_argument('--data',required=True);a.add_argument('--out',required=True);a=s.add_parser('demo');a.add_argument('--out',required=True);args=p.parse_args()
 if args.cmd=='fixture':make_fixture(args.out)
 elif args.cmd=='freeze':
  h=input_hashes(args.data);require(not Path(args.out).resolve().is_relative_to(Path(args.data).resolve()),'凍結記錄放資料目錄之外');jwrite(args.out,{'files':h,'sha256':canonical_json_hash(h)})
 elif args.cmd=='run':print(json.dumps(run(args.data,args.out,args.approval),ensure_ascii=False,indent=2))
 else:
  q=Path(args.out);q.mkdir(parents=True,exist_ok=False);make_fixture(q/'input');print(json.dumps(run(q/'input',q/'results'),ensure_ascii=False,indent=2))
if __name__=='__main__':cli()
