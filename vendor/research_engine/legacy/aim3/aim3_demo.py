"""SYNTHETIC ONLY. Independent Aim 3 research-method demonstration; never deploy."""
import os
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','VECLIB_MAXIMUM_THREADS','NUMEXPR_NUM_THREADS'): os.environ[k]='4'
import argparse,json,platform,time,resource,math
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.special import expit,logit
from scipy.optimize import brentq
from sklearn.metrics import brier_score_loss,average_precision_score,roc_auc_score
TIERS='CBA'
TIER_COST={'A':0.,'B':180.,'C':420.} # hypothetical incremental NTD/window, NOT quotes or actual costs
THRESHOLD=.30 # arbitrary synthetic demonstration, not a farming threshold

def finite_probability(p): return np.isfinite(p) and 0<p<1

def intercept_update(p,y):
    p=np.asarray(p,float); y=np.asarray(y,int)
    if len(p)!=len(y) or not np.all((p>0)&(p<1)&np.isfinite(p)) or not np.all(np.isin(y,[0,1])): raise ValueError('invalid calibration inputs')
    # Conservative illustrative feasibility gate only, not a formal sample-size criterion.
    if len(y)<20 or min(y.sum(),len(y)-y.sum())<5: return None
    lp=logit(p)
    return float(brentq(lambda a: np.sum(expit(lp+a)-y),-40,40))

def make_data(seed=20261204):
    rng=np.random.default_rng(seed); rows=[]
    start=pd.Timestamp('2031-01-01T08:00:00+08:00')
    for fi,offset in enumerate([-.65,.40,.75,-.35],1):
        for pond in range(1,3):
            for n in range(40):
                t=start+pd.Timedelta(days=2*n)
                a,b,c=rng.normal(size=3); base=-1.55+.65*a
                pA,pB,pC=expit([base,base+.6*b,base+.6*b+.45*c]); y=int(rng.random()<expit(base+.6*b+.45*c+offset))
                # Non-overlap windows, disjoint synthetic new events; not a mechanistic event process.
                complete=bool(rng.random()>.06); event=t+pd.Timedelta(hours=float(rng.uniform(5,47))) if y else pd.NaT
                # An adjudicated event or negative record is available only after its horizon.
                verified=t+pd.Timedelta(hours=48)
                # Last calibration window closes at test start. Freeze is test start; inclusive availability accepted.
                ood=bool(rng.random()<.05); A=bool(rng.random()>.08); B=A and bool(rng.random()>.22); C=B and bool(rng.random()>.36)
                # Delayed computation is rejected (does not produce retrospectively 'timely' predictions).
                out=t+pd.Timedelta(minutes=int(rng.integers(1,30)))
                rows.append(dict(index_id=f'SYN-F{fi}-P{pond}-W{n:02}',farm_id=f'SYN-F{fi}',pond_id=f'SYN-F{fi}-P{pond}',cycle_id=f'SYN-F{fi}-P{pond}-C1',phase='calibration' if n<20 else 'test',t0=t,horizon_end=t+pd.Timedelta(hours=48),observed_y=y if complete else np.nan,event_id=f'SYN-F{fi}-P{pond}-E{n:02}' if y and complete else '',event_at=event if complete else pd.NaT,adjudicated_at=verified if complete else pd.NaT,output_at=out,ood=ood,A_ok=A,B_ok=B,C_ok=C,p_A=float(pA),p_B=float(pB),p_C=float(pC),source='SYNTHETIC_ONLY'))
    return pd.DataFrame(rows)

def validate(d):
    if not (d.source=='SYNTHETIC_ONLY').all(): raise ValueError('not synthetic')
    if d.index_id.duplicated().any(): raise ValueError('duplicate decision')
    if d[['t0','horizon_end','output_at']].isna().any().any(): raise ValueError('time missing')
    if not (d.horizon_end-d.t0==pd.Timedelta(hours=48)).all() or (d.output_at<d.t0).any(): raise ValueError('time order')
    if ((d.C_ok & ~d.B_ok)|(d.B_ok & ~d.A_ok)).any(): raise ValueError('tier nesting')
    if not set(d.phase).issubset({'calibration','test'}): raise ValueError('phase')
    if not d.observed_y.dropna().isin([0,1]).all(): raise ValueError('label')
    known=d.observed_y.notna(); pos=d.observed_y==1; neg=d.observed_y==0
    if d.loc[known,'adjudicated_at'].isna().any() or (d.loc[known,'adjudicated_at']<d.loc[known,'horizon_end']).any(): raise ValueError('adjudication')
    if d.loc[pos,'event_at'].isna().any() or (d.loc[pos,'event_at']<=d.loc[pos,'t0']).any() or (d.loc[pos,'event_at']>d.loc[pos,'horizon_end']).any(): raise ValueError('event outside horizon')
    if d.loc[pos,'event_id'].eq('').any() or d.loc[pos,'event_id'].duplicated().any(): raise ValueError('duplicate/missing event')
    if d.loc[~pos,'event_id'].ne('').any() or d.loc[~pos,'event_at'].notna().any(): raise ValueError('event without positive')
    for _,g in d.sort_values('t0').groupby('pond_id'):
        if (g.t0.iloc[1:].reset_index(drop=True)<g.horizon_end.iloc[:-1].reset_index(drop=True)).any(): raise ValueError('overlap')
    for _,g in d.groupby('farm_id'):
        cal=g[g.phase=='calibration']; test=g[g.phase=='test']
        if cal.empty or test.empty or cal.horizon_end.max()>test.t0.min(): raise ValueError('not chronological')
    for t in TIERS:
        if not d['p_'+t].map(finite_probability).all(): raise ValueError('invalid probability')

def calibrate(d):
    validate(d); out=[]
    for f,g in d.groupby('farm_id'):
        freeze=g.loc[g.phase=='test','t0'].min()
        # No test labels; no delayed calibration labels beyond the freeze.
        c=g[(g.phase=='calibration') & (g.adjudicated_at<=freeze) & ~g.ood & g.observed_y.notna()]
        for tier in TIERS:
            x=c[c[tier+'_ok'] & (c.output_at<=c.t0+pd.Timedelta(minutes=60))]
            a=intercept_update(x['p_'+tier],x.observed_y)
            out.append(dict(farm_id=f,tier=tier,n=len(x),events=int(x.observed_y.sum()),intercept=a if a is not None else np.nan,status='UPDATED_SYNTHETIC' if a is not None else 'KEEP_COMMON_SYNTHETIC',freeze_at=freeze))
    return pd.DataFrame(out)

def choose(row,offsets,approved=('A','B','C'),threshold=THRESHOLD,deadline_minutes=60):
    """Pure as-of policy; never accepts outcome columns; all approvals are fictional."""
    if not 0<threshold<1: raise ValueError('threshold')
    if row['output_at']<row['t0'] or row['output_at']>row['t0']+pd.Timedelta(minutes=deadline_minutes): return ('REJECT','late_output',np.nan,np.nan,False)
    if row['ood']: return ('REJECT','outside_demo_domain',np.nan,np.nan,False)
    for tier in TIERS:
        if tier in approved and row[tier+'_ok']:
            p=row['p_'+tier]
            if not finite_probability(p): raise ValueError('probability')
            a=offsets.get((row['farm_id'],tier),0.)
            if not np.isfinite(a): a=0.
            pc=float(expit(logit(p)+a))
            return (tier,'eligible',p,pc,pc>=threshold)
    return ('REJECT','no_approved_eligible_tier',np.nan,np.nan,False)

def predict(d,cal,approved=('A','B','C'),threshold=THRESHOLD):
    lookup=cal.set_index(['farm_id','tier']).intercept.to_dict()
    # explicit subset of inputs available at decision time; outcomes never passed to choose
    inp=['farm_id','t0','output_at','ood','A_ok','B_ok','C_ok','p_A','p_B','p_C']
    z=d[d.phase=='test'].copy()
    results=[choose(row,lookup,approved,threshold) for row in z[inp].to_dict('records')]
    z[['tier','reason','p_common','p_cal','alert']]=pd.DataFrame(results,index=z.index)
    z['alert']=z.alert.astype(bool)
    return z

def metrics(z):
    known=z.observed_y.notna(); served=z.tier!='REJECT'; eval_=known & served; pos=z.observed_y==1; neg=z.observed_y==0
    # nonoverlap primary windows; matching uses actual output time. Late-after-onset alerts are NOT hits.
    hit=pos & z.alert & (z.output_at<z.event_at)
    late=pos & z.alert & ~hit
    negative_alert=neg & z.alert
    unknown_alert=~known & z.alert
    lead=(z.loc[hit,'event_at']-z.loc[hit,'output_at']).dt.total_seconds()/3600
    y=z.loc[eval_,'observed_y']; p=z.loc[eval_,'p_cal']; raw=z.loc[eval_,'p_common']
    return dict(scheduled=len(z),served=int(served.sum()),known=int(known.sum()),eval_served=int(eval_.sum()),events=int(pos.sum()),hit=int(hit.sum()),missed=int(pos.sum()-hit.sum()),late_positive_alert=int(late.sum()),negative_alert=int(negative_alert.sum()),unknown_alert=int(unknown_alert.sum()),alerts=int(z.alert.sum()),pond_weeks_known=float(known.sum()*2/7),false_alert_per_known_pond_week=float(negative_alert.sum()/(known.sum()*2/7)) if known.any() else None,event_sensitivity_all_known=float(hit.sum()/pos.sum()) if pos.any() else None,lead_median_h=float(lead.median()) if len(lead) else None,brier_common=float(brier_score_loss(y,raw)) if len(y) else None,brier_cal=float(brier_score_loss(y,p)) if len(y) else None,ap=float(average_precision_score(y,p)) if y.nunique()==2 else None,auc=float(roc_auc_score(y,p)) if y.nunique()==2 else None)

def cost_break_even(cost,net_per_avoided_event):
    if not np.isfinite(cost) or not np.isfinite(net_per_avoided_event) or cost<0 or net_per_avoided_event<=0: raise ValueError('cost scenario invalid')
    return cost/net_per_avoided_event

def resource_summary(feed,harvest,stock_biomass,kwh,water):
    if not all(np.isfinite([feed,harvest,stock_biomass,kwh,water])) or min(feed,harvest,stock_biomass,kwh,water)<0: raise ValueError('negative or missing resource value')
    gain=harvest-stock_biomass
    return {'economic_FCR':feed/gain if gain>0 else None,'kwh_per_kg_harvest':kwh/harvest if harvest>0 else None,'water_m3_per_kg_harvest':water/harvest if harvest>0 else None}

def partial_emissions(co2,ch4,n2o,kwh,ef,harvest):
    # For example: net water-air CO2 exchange is not synonymous with net sequestration.
    # Use non-fossil methane GWP100 27, N2O 273, AR6 Table 7.15; electricity EF arbitrary example.
    if not np.all(np.isfinite([co2,ch4,n2o,kwh,ef,harvest])) or min(kwh,ef,harvest)<0: raise ValueError('invalid emissions input')
    pond=co2+27*ch4+273*n2o; power=kwh*ef; total=pond+power
    return {'measured_exchange_co2e':pond,'electricity_co2e':power,'partial_co2e':total,'partial_intensity':total/harvest if harvest>0 else None,'boundary':'illustrative pond exchange plus electricity only; not complete LCA'}

def main(out):
    start=time.perf_counter();out=Path(out);out.mkdir(parents=True,exist_ok=True)
    d=make_data();validate(d);cal=calibrate(d);z=predict(d,cal);m=metrics(z);base=predict(d,cal,approved=('A',));ma=metrics(base)
    d.to_csv(out/'synthetic_windows.csv',index=False);cal.to_csv(out/'calibration.csv',index=False);z.to_csv(out/'policy_outputs.csv',index=False)
    pd.DataFrame([dict(farm_id=f,**metrics(g)) for f,g in z.groupby('farm_id')]).to_csv(out/'farm_metrics.csv',index=False)
    costs=pd.DataFrame([dict(extra_cycle_cost_ntd=c,net_per_avoided_event_ntd=v,break_even_events=cost_break_even(c,v)) for c in [6000,12000,18000,24000] for v in [6000,12000,18000]])
    costs.to_csv(out/'hypothetical_break_even.csv',index=False)
    rep={'source':'SYNTHETIC_ONLY','n_all':len(d),'calibration_n':int((d.phase=='calibration').sum()),'test':m,'A_only':ma,'tiers':z.tier.value_counts().to_dict(),'updates':int(cal.intercept.notna().sum()),'calibration_attempts':len(cal),'threshold':THRESHOLD,'resource_scenario':resource_summary(1900,1500,25,3000,900),'carbon_scenario':partial_emissions(900,10,.3,3000,.5,1500),'elapsed_seconds':time.perf_counter()-start,'peak_rss_bytes':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if platform.system()=='Darwin' else 1024),'platform':platform.platform(),'python':platform.python_version()}
    (out/'report.json').write_text(json.dumps(rep,indent=2,ensure_ascii=False,allow_nan=False));print(json.dumps(rep,ensure_ascii=False,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',default='demo_results');args=p.parse_args();main(args.out)
