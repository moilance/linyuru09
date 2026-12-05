"""Synthetic-only research acceptance. Not a production system or validated shrimp model."""
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS'): os.environ.setdefault(k,'4')
import argparse, hashlib, json, platform, sys, time, warnings, re
from pathlib import Path
import numpy as np
import pandas as pd
import scipy
from scipy.special import expit,logit
import sklearn
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold,GridSearchCV
from sklearn.metrics import roc_auc_score,average_precision_score,brier_score_loss,log_loss
from sklearn.calibration import calibration_curve
from sklearn.exceptions import ConvergenceWarning,FitFailedWarning
import statsmodels.api as sm
import statsmodels
from threadpoolctl import threadpool_limits
import resource
SEED=20261204
H=pd.Timedelta(hours=48)
A=['sal_dev','sal_rate','do_min','temp_range','feed_ratio','rain24','rain_prob','tide_exchange','age_days']
B=A+['phago','osmo']
C=B+['marker']
SETS={'A':A,'B':B,'C':C}
AGE={'phago':72,'osmo':72,'marker':72,**{x:24 for x in A}}
UNITS={'sal_dev':'g/kg','sal_rate':'g/kg/h','do_min':'mg/L','temp_range':'degC','feed_ratio':'ratio','rain24':'mm','rain_prob':'probability','tide_exchange':'m*m3','age_days':'day','phago':'fraction','osmo':'mOsm/kg','marker':'log2_relative'}
FORECAST={'rain_prob'}
# All example numerical boundaries and data below are synthetic, not shrimp biology or health thresholds.
def parse(s):
    s=pd.Series(s)
    if s.isna().any() or not s.astype(str).str.contains(r'(?:Z|[+-]\d\d:\d\d)$',regex=True).all(): raise ValueError('time zone required')
    return pd.to_datetime(s,utc=True,errors='raise')
def stamp(x): return x.isoformat()
def generate():
    rng=np.random.default_rng(SEED);risk=[];obs=[]
    for f in range(8):
        farm=f'SYN-F{f+1:02d}'; site_bias=rng.normal(0,.35)
        for p in range(3):
            pond=f'{farm}-P{p+1}';pond_bias=rng.normal(0,.3)
            for cy in (range(3) if f<6 else [2]):
                cycle=f'{pond}-C{cy+1}';split='development' if cy<2 else ('later_cycle' if f<6 else 'new_farm');base=pd.Timestamp('2024-01-01T08:00:00+08:00')+pd.Timedelta(days=180*cy)
                for j in range(18):
                    t=base+pd.Timedelta(hours=48*j);idx=f'{cycle}-D{j+1:02d}'
                    z=rng.normal();bio=rng.normal();m=rng.normal();rain=max(0,rng.gamma(1.5,9)+4*z);age=30+2*j
                    a=[abs(2+1.2*z+rng.normal(0,.5)),abs(.4+.2*z+rng.normal(0,.12)),np.clip(5.5-.45*z+rng.normal(0,.45),1,9),abs(2+.65*z+rng.normal(0,.45)),np.clip(.9-.055*z-.05*bio+rng.normal(0,.08),.3,1.3),rain,float(expit(-.7+z+rng.normal(0,.5))),float(rng.uniform(-1,1)*rng.uniform(0,10)),age]
                    b=[float(expit(.6-.75*bio-.2*z+rng.normal(0,.3))),float(520+30*bio+10*z+rng.normal(0,12))];c=[float(m+.35*bio+rng.normal(0,.3))]
                    prob=expit(-1.65+.7*z+.85*bio+.5*m+site_bias+pond_bias+(cy==2)*.15);y=int(rng.random()<prob)
                    complete=rng.random()>.025;active=rng.random()<.01
                    risk.append(dict(origin='SYNTHETIC_ONLY',index_id=idx,farm_id=farm,pond_id=pond,cycle_id=cycle,split=split,index_at=stamp(t),followup_through=stamp(t+pd.Timedelta(hours=48 if complete else 24)),label_available_at=stamp(t+pd.Timedelta(hours=60)),active_at_index=active,endpoint_version='SYN_EVENT_V1',event_id=f'{idx}-E' if y else '',event_onset=stamp(t+pd.Timedelta(hours=12)) if y else '',event_verified=bool(y),event_status='verified' if y else 'none'))
                    for feature,val in zip(C,a+b+c):
                        biological=feature in B[len(A):]+C[len(B):]
                        measured=t-pd.Timedelta(hours=12 if biological else 1)
                        delay=(rng.random()<(.12 if feature=='marker' else .06)) if biological else rng.random()<.012
                        available=t+pd.Timedelta(hours=2) if delay else t-pd.Timedelta(minutes=15)
                        qc='fail' if (biological and rng.random()<.025) else 'pass'
                        obs.append(dict(origin='SYNTHETIC_ONLY',record_id=f'{idx}-{feature}',index_id=idx,farm_id=farm,pond_id=pond,cycle_id=cycle,feature=feature,value=val,unit=UNITS[feature],kind='forecast' if feature in FORECAST else 'observation',observed_or_issued_at=stamp(measured),available_at=stamp(available),valid_from=stamp(t) if feature in FORECAST else '',valid_to=stamp(t+H) if feature in FORECAST else '',qc=qc,release='SYN_L3' if biological else 'SYN_ENV',source_id='SYN-GENERATOR-v1'))
    return pd.DataFrame(risk),pd.DataFrame(obs)
def assemble(risk,obs):
    r=risk.copy();o=obs.copy()
    if set(r.origin)!={'SYNTHETIC_ONLY'} or set(o.origin)!={'SYNTHETIC_ONLY'}: raise ValueError('synthetic only')
    if r.index_id.duplicated().any() or o.record_id.duplicated().any() or o.duplicated(['index_id','feature']).any():raise ValueError('duplicate key: demonstration expects one candidate per index/feature')
    if not pd.api.types.is_bool_dtype(r.active_at_index) or not pd.api.types.is_bool_dtype(r.event_verified):raise ValueError('boolean fields required')
    if not set(o.index_id)<=set(r.index_id):raise ValueError('orphan feature')
    if set(r.endpoint_version)!={'SYN_EVENT_V1'}:raise ValueError('endpoint mismatch')
    if not set(r.split)<={'development','later_cycle','new_farm'}:raise ValueError('split')
    if set(o.feature)-set(C):raise ValueError('unexpected feature')
    for col in ['index_at','followup_through','label_available_at']:r[col]=parse(r[col]).array
    for col in ['observed_or_issued_at','available_at']:o[col]=parse(o[col]).array
    # Reject impossible lineage/units outright, rather than silently repairing.
    j=o.merge(r[['index_id','farm_id','pond_id','cycle_id','index_at']],on='index_id',suffixes=('','_risk'),validate='many_to_one')
    for col in ['farm_id','pond_id','cycle_id']:
        if (j[col]!=j[col+'_risk']).any():raise ValueError('lineage mismatch '+col)
    if (j.unit!=j.feature.map(UNITS)).any():raise ValueError('unit mismatch')
    if (j.available_at<j.observed_or_issued_at).any():raise ValueError('availability before measurement or issue')
    j['value']=pd.to_numeric(j.value,errors='raise')
    if not np.isfinite(j.value).all():raise ValueError('nonfinite input')
    for k,low,hi in [('phago',0,1),('rain_prob',0,1),('feed_ratio',0,2),('age_days',0,1000)]:
        s=j.loc[j.feature==k,'value'];
        if not s.between(low,hi).all():raise ValueError('synthetic range '+k)
    isfc=j.feature.isin(FORECAST)
    if not ((j.kind=='forecast')==isfc).all():raise ValueError('forecast kind')
    lag=(j.index_at-j.observed_or_issued_at).dt.total_seconds()/3600
    eligible=(j.qc=='pass')&(j.available_at<=j.index_at)&(lag>=0)&(lag<=j.feature.map(AGE))
    eligible &= np.where(j.feature.isin(A),j.release=='SYN_ENV',j.release=='SYN_L3')
    if isfc.any():
        vfrom=parse(j.loc[isfc,'valid_from']);vto=parse(j.loc[isfc,'valid_to']);vfrom.index=j.index[isfc];vto.index=j.index[isfc]
        if (vto<vfrom).any():raise ValueError('forecast window invalid')
        eligible.loc[isfc]&=(vfrom<=j.loc[isfc,'index_at'])&(vto>=j.loc[isfc,'index_at']+H)
    j['eligible']=eligible
    # Ascertainment requires full followup even when a positive is recorded; real protocols may refine this before lock.
    r['risk_eligible']=(~r.active_at_index.astype(bool))&(r.followup_through>=r.index_at+H)&(r.label_available_at>=r.index_at+H)
    r['y']=0
    for i,row in r.iterrows():
        if row.event_status=='verified':
            if not row.event_verified or not row.event_id or pd.isna(row.event_onset) or not row.event_onset:raise ValueError('missing verified event')
            onset=parse([row.event_onset]).iloc[0]
            if not row.index_at<onset<=row.index_at+H:raise ValueError('event outside target window')
            r.loc[i,'y']=1
        elif row.event_status!='none':r.loc[i,'risk_eligible']=False
        elif row.event_verified or (pd.notna(row.event_id) and bool(row.event_id)):raise ValueError('inconsistent negative event')
    wide=j.loc[j.eligible].pivot(index='index_id',columns='feature',values='value').reindex(columns=C)
    x=r.merge(wide,left_on='index_id',right_index=True,how='left',validate='one_to_one')
    for tier,cols in SETS.items():
        x['input_ok_'+tier]=(~x.active_at_index)&x[cols].notna().all(axis=1)
        x['ok_'+tier]=x.risk_eligible&x['input_ok_'+tier]
    x['route']=np.select([x.input_ok_C,x.input_ok_B,x.input_ok_A],['C','B','A'],default='ABSTAIN')
    check_split(x)
    return x,j[['record_id','index_id','feature','eligible']]
def check_split(x):
    d=x[x.split=='development'];l=x[x.split=='later_cycle'];n=x[x.split=='new_farm']
    if min(len(d),len(l),len(n))==0:raise ValueError('empty split')
    if set(d.farm_id)&set(n.farm_id) or set(l.farm_id)&set(n.farm_id):raise ValueError('new farm leakage')
    if not set(l.farm_id)<=set(d.farm_id):raise ValueError('later cycle unknown farm')
    if set(d.cycle_id)&(set(l.cycle_id)|set(n.cycle_id)) or set(l.cycle_id)&set(n.cycle_id):raise ValueError('cycle leakage')
    if d.label_available_at.max()>=min(l.index_at.min(),n.index_at.min()):raise ValueError('training labels not available before holdout')
    if (x.groupby('pond_id').farm_id.nunique()>1).any() or (x.groupby('cycle_id').pond_id.nunique()>1).any():raise ValueError('hierarchy inconsistency')
    for _,s in x.sort_values('index_at').groupby('cycle_id'):
        if (s.index_at.diff().dropna()<H).any():raise ValueError('overlapping primary windows')
def salinity_window(records,index_at,baseline):
    """Hourly grid example: no future values, no gap bridging. Full AUC only when all 25 grid values are present."""
    t=parse([index_at]).iloc[0];o=records.copy();o['observed_at']=parse(o.observed_at).array;o['available_at']=parse(o.available_at).array
    if o.observed_at.duplicated().any() or (o.available_at<o.observed_at).any():raise ValueError('water timestamp')
    q=o[(o.observed_at>=t-pd.Timedelta(hours=24))&(o.observed_at<=t)&(o.available_at<=t)&(o.qc=='pass')].set_index('observed_at').salinity
    q=q.reindex(pd.date_range(t-pd.Timedelta(hours=24),t,freq='h'));coverage=float(q.notna().mean())
    run=q.isna().astype(int);gap=int(run.groupby((run==0).cumsum()).sum().max());delta=q-baseline
    v=q.dropna(); observed_auc=float(((delta.abs()+delta.abs().shift())/2).sum(min_count=1))
    return {'coverage':coverage,'missing_run_h':gap,'max_deviation':float(delta.abs().max()),'observed_auc':observed_auc,'full_auc':observed_auc if coverage==1 else None,'max_abs_rate':float(q.diff().abs().max()),'eligible_summary':bool(coverage>=.9 and gap<=2)}
def candidates():
    lr=lambda **kwargs:LogisticRegression(max_iter=3000,random_state=SEED,**kwargs)
    # Pin known compatible 1.8 API. Other releases require real compatibility verification.
    pipe=Pipeline([('scale',StandardScaler()),('model',lr())]);grid=[{'model':[lr(solver='lbfgs',l1_ratio=0.0)],'model__C':[.1,1,10]},{'model':[lr(solver='saga',l1_ratio=.5)],'model__C':[.1,1,10]},{'scale':['passthrough'],'model':[RandomForestClassifier(n_estimators=150,random_state=SEED,n_jobs=1,min_samples_leaf=10)],'model__max_depth':[3,5]}]
    return pipe,grid
def grouped_splits(df,n):
    if df.farm_id.nunique()<n:raise ValueError('insufficient farms')
    g=GroupKFold(n_splits=n);splits=list(g.split(df,df.y,df.farm_id))
    for a,b in splits:
        if set(df.iloc[a].farm_id)&set(df.iloc[b].farm_id) or df.iloc[a].y.nunique()<2 or df.iloc[b].y.nunique()<2:raise ValueError('ineligible fold')
    return splits
def select(df,cols,n=3,fixed_l2=False):
    pipe,grid=candidates();cv=grouped_splits(df,n)
    if fixed_l2:grid=grid[:1]
    search=GridSearchCV(pipe,grid,scoring='neg_brier_score',cv=cv,refit=True,n_jobs=1,error_score='raise')
    with warnings.catch_warnings():
        warnings.simplefilter('error',ConvergenceWarning);warnings.simplefilter('error',FitFailedWarning);search.fit(df[cols],df.y)
    return search

def metrics(y,p):
    y=np.asarray(y);p=np.asarray(p)
    if len(np.unique(y))<2:return {'n':len(y),'events':int(y.sum()),'brier':float(brier_score_loss(y,p)),'auroc':None,'ap':None,'logloss':None,'calibration_intercept':None,'calibration_slope':None}
    score=logit(np.clip(p,1e-6,1-1e-6));inter=slope=None
    try:
        if np.std(score)>1e-8:
            with warnings.catch_warnings():
                warnings.simplefilter('error')
                fit=sm.GLM(y,sm.add_constant(score),family=sm.families.Binomial()).fit()
                fit0=sm.GLM(y,np.ones((len(y),1)),offset=score,family=sm.families.Binomial()).fit()
                if fit.converged and fit0.converged and np.isfinite(fit.params).all() and np.isfinite(fit0.params).all():
                    slope=float(fit.params[1]);inter=float(fit0.params[0])
    except Exception:pass
    return {'n':len(y),'events':int(y.sum()),'brier':float(brier_score_loss(y,p)),'auroc':float(roc_auc_score(y,p)),'ap':float(average_precision_score(y,p)),'logloss':float(log_loss(y,p,labels=[0,1])),'calibration_intercept':inter,'calibration_slope':slope}
def paired_delta(df,left,right):
    v=(df[left]-df.y)**2-(df[right]-df.y)**2
    # Descriptive paired point estimate only. No inferential interval in this synthetic demo.
    return float(v.mean())
def run(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);start=time.perf_counter();risk,obs=generate();x,audit=assemble(risk,obs)
    risk.to_csv(out/'synthetic_risk_windows.csv',index=False);obs.to_csv(out/'synthetic_features.csv',index=False);audit.to_csv(out/'feature_eligibility.csv',index=False)
    x[['index_id','farm_id','pond_id','cycle_id','split','index_at','risk_eligible','y','input_ok_A','input_ok_B','input_ok_C','ok_A','ok_B','ok_C','route']].to_csv(out/'cohort_audit.csv',index=False)
    cov=[]
    for split,s in x.groupby('split'):
        q=s[s.risk_eligible];cov.append(dict(split=split,scheduled=len(s),verified=len(q),events=int(q.y.sum()),farms=q.farm_id.nunique(),pond_cycles=q.cycle_id.nunique(),**{k:int(q['ok_'+k].sum()) for k in SETS},abstain_A=int((~q.ok_A).sum()),**{'scheduled_input_'+k:int(s['input_ok_'+k].sum()) for k in SETS},scheduled_abstain=int((~s.input_ok_A).sum())))
    coverage=pd.DataFrame(cov);coverage.to_csv(out/'coverage.csv',index=False)
    matched=x[x.ok_C].copy();d=matched[matched.split=='development'].reset_index(drop=True);pred=[];results=[];choices=[]
    with threadpool_limits(limits=4):
        outer=grouped_splits(d,3)
        for tier,cols in SETS.items():
            oof=np.zeros(len(d));outer_choices=[]
            for i,(tr,va) in enumerate(outer):
                trd=d.iloc[tr].reset_index(drop=True);s=select(trd,cols,3);oof[va]=s.predict_proba(d.iloc[va][cols])[:,1];outer_choices.append(type(s.best_estimator_['model']).__name__)
            results.append(dict(cohort='ABC_matched',split='development_nested_oof',tier=tier,**metrics(d.y,oof)))
            final=select(d,cols,3);choices.append(dict(cohort='ABC_matched',tier=tier,chosen=type(final.best_estimator_['model']).__name__,params=str(final.best_params_),outer_models=outer_choices))
            for split in ['later_cycle','new_farm']:
                e=matched[matched.split==split].copy();p=final.predict_proba(e[cols])[:,1];results.append(dict(cohort='ABC_matched',split=split,tier=tier,**metrics(e.y,p)));pred.append(pd.DataFrame({'index_id':e.index_id,'farm_id':e.farm_id,'cycle_id':e.cycle_id,'split':split,'tier':tier,'y':e.y,'p':p}))
        # Fixed-family (L2) sensitivity: equal algorithm class across information layers.
        for tier,cols in SETS.items():
            final=select(d,cols,3,fixed_l2=True);choices.append(dict(cohort='ABC_L2',tier=tier,chosen='LogisticRegression_L2',params=str(final.best_params_)))
            for split in ['later_cycle','new_farm']:
                e=matched[matched.split==split].copy();p=final.predict_proba(e[cols])[:,1];results.append(dict(cohort='ABC_L2',split=split,tier=tier,**metrics(e.y,p)))
        # separate pragmatic AB comparison and A-only baseline (do not subtract metrics across different cohorts)
        for cohort,eligible,tiers in [('AB_matched','ok_B',['A','B']),('A_available','ok_A',['A'])]:
            q=x[x[eligible]];train=q[q.split=='development'].reset_index(drop=True)
            for tier in tiers:
                model=select(train,SETS[tier],3);choices.append(dict(cohort=cohort,tier=tier,chosen=type(model.best_estimator_['model']).__name__,params=str(model.best_params_)))
                for split in ['later_cycle','new_farm']:
                    e=q[q.split==split];p=model.predict_proba(e[SETS[tier]])[:,1];results.append(dict(cohort=cohort,split=split,tier=tier,**metrics(e.y,p)))
    pred=pd.concat(pred,ignore_index=True);pred.to_csv(out/'paired_predictions.csv',index=False)
    pd.DataFrame(results).to_csv(out/'metrics.csv',index=False);deltas=[]
    for split,s in pred.groupby('split'):
        wide=s.pivot(index=['index_id','farm_id','cycle_id','y'],columns='tier',values='p').reset_index()
        if wide[['A','B','C']].isna().any().any():raise ValueError('unpaired prediction')
        for left,right in [('B','A'),('C','B'),('C','A')]:deltas.append(dict(split=split,contrast=left+'-'+right,n=len(wide),delta_brier=paired_delta(wide,left,right),uncertainty='NOT_ESTIMATED_SYNTHETIC_DEMO'))
    pd.DataFrame(deltas).to_csv(out/'paired_deltas.csv',index=False)
    report={'origin':'SYNTHETIC_ONLY','seed':SEED,'risk_rows':len(risk),'feature_rows':len(obs),'matched_rows':len(matched),'metrics':results,'selection':choices,'coverage':cov,'paired_deltas':deltas,'elapsed_seconds':time.perf_counter()-start,'peak_rss_bytes':int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)*(1 if sys.platform=='darwin' else 1024),'platform':platform.platform(),'architecture':platform.machine(),'python':sys.version,'versions':{'numpy':np.__version__,'pandas':pd.__version__,'scipy':scipy.__version__,'scikit-learn':sklearn.__version__,'statsmodels':statsmodels.__version__},'limits':'4 threads; sequential grid search; no GPU; no saved model; no scientific inference or real data release; XGBoost and calibration update not implemented','input_sha256':{f:hashlib.sha256((out/f).read_bytes()).hexdigest() for f in ['synthetic_risk_windows.csv','synthetic_features.csv']}}
    (out/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False,default=str));print(json.dumps({k:report[k] for k in ['risk_rows','feature_rows','matched_rows','elapsed_seconds','peak_rss_bytes','coverage','paired_deltas']},indent=2,ensure_ascii=False))
if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',default='demo_results');args=parser.parse_args();run(args.output)
