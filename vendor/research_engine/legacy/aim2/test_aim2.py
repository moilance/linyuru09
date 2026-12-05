import pytest
import pandas as pd
import numpy as np
from aim2_demo import generate,assemble,parse,H,grouped_splits,salinity_window,metrics,SETS,select
@pytest.fixture(scope='module')
def raw():return generate()
@pytest.fixture(scope='module')
def built(raw):return assemble(*raw)
def test_keys_and_count(raw):
 r,o=raw;assert len(r)==1080 and len(o)==12960 and r.index_id.is_unique and o.record_id.is_unique

def test_roles(built):
 x,a=built;assert (x.ok_C<=x.ok_B).all() and (x.ok_B<=x.ok_A).all();assert x.groupby('split').farm_id.nunique().to_dict()=={'development':6,'later_cycle':6,'new_farm':2}

def test_late_not_used(raw,built):
 r,o=raw;x,a=built;j=o.merge(r[['index_id','index_at']],on='index_id').merge(a[['record_id','eligible']],on='record_id');assert not j.loc[parse(j.available_at)>parse(j.index_at),'eligible'].any()

def test_forecast_future_valid_allowed(built,raw):
 r,o=raw;x,a=built;z=o.merge(a[['record_id','eligible']],on='record_id');assert z.query("kind=='forecast'").eligible.any()

@pytest.mark.parametrize('col,val,feature,expected',[('qc','fail','marker',False),('release','SYN_L1','phago',False),('release','SYN_L1','marker',False)])
def test_feature_gate(raw,col,val,feature,expected):
 r,o=raw;o=o.copy();idx=o.index[o.feature==feature][0];o.loc[idx,col]=val;_,a=assemble(r,o);assert a.set_index('record_id').loc[o.loc[idx,'record_id'],'eligible']==expected

@pytest.mark.parametrize('mutation,match',[('unit','unit mismatch'),('orphan','orphan feature'),('duplicate','duplicate key'),('lineage','lineage mismatch'),('origin','synthetic only'),('bad_number','nonfinite'),('forecast_kind','forecast kind'),('bad_time','time zone required'),('availability','availability before'),('range','synthetic range')])
def test_invalid(raw,mutation,match):
 r,o=raw;o=o.copy()
 if mutation=='unit':o.loc[0,'unit']='wrong'
 elif mutation=='orphan':o.loc[0,'index_id']='unknown'
 elif mutation=='duplicate':o=pd.concat([o,o.iloc[[0]]],ignore_index=True)
 elif mutation=='lineage':o.loc[0,'pond_id']='wrong'
 elif mutation=='origin':o.loc[0,'origin']='REAL'
 elif mutation=='bad_number':o.loc[0,'value']=np.inf
 elif mutation=='forecast_kind':o.loc[0,'kind']='forecast'
 elif mutation=='bad_time':o.loc[0,'available_at']='2024-01-01T01:00:00'
 elif mutation=='availability':o.loc[0,'available_at']='2020-01-01T00:00:00+08:00'
 elif mutation=='range':o.loc[o.index[o.feature=='phago'][0],'value']=1.2
 with pytest.raises(ValueError,match=match):assemble(r,o)

def test_incomplete_is_not_negative(built):
 x,_=built;assert not x.loc[x.followup_through<x.index_at+H,'risk_eligible'].any()

def test_active_exclusion(built):
 x,_=built;assert not x.loc[x.active_at_index,'risk_eligible'].any()

def test_short_forecast_window(raw):
 r,o=raw;o=o.copy();idx=o.index[o.feature=='rain_prob'][0];o.loc[idx,'valid_to']=o.loc[idx,'valid_from'];_,a=assemble(r,o);assert not a.set_index('record_id').loc[o.loc[idx,'record_id'],'eligible']

def test_stale_biology(raw):
 r,o=raw;o=o.copy();idx=o.index[o.feature=='phago'][0];o.loc[idx,'observed_or_issued_at']='2023-12-20T00:00:00+08:00';_,a=assemble(r,o);assert not a.set_index('record_id').loc[o.loc[idx,'record_id'],'eligible']

def test_split_and_inner(built):
 x,_=built;d=x[(x.split=='development')&x.ok_C].reset_index(drop=True);assert len(d)==405
 for a,b in grouped_splits(d,3):assert not (set(d.iloc[a].farm_id)&set(d.iloc[b].farm_id))

def test_farm_leak(raw):
 r,o=raw;r=r.copy();r.loc[r.farm_id=='SYN-F01','split']='new_farm'
 with pytest.raises(ValueError):assemble(r,o)

def test_label_leak(raw):
 r,o=raw;r=r.copy();r.loc[0,'label_available_at']='2026-01-01T00:00:00+08:00'
 with pytest.raises(ValueError,match='training labels'):assemble(r,o)

def test_event_outside_window(raw):
 r,o=raw;r=r.copy();idx=r.index[r.event_verified][0];r.loc[idx,'event_onset']='2027-01-01T00:00:00+08:00'
 with pytest.raises(ValueError,match='event outside'):assemble(r,o)

def test_window_math():
 t=pd.Timestamp('2025-01-02T08:00:00+08:00');tm=pd.date_range(t-pd.Timedelta(hours=24),t,freq='h');o=pd.DataFrame({'observed_at':[x.isoformat() for x in tm],'available_at':[x.isoformat() for x in tm],'qc':'pass','salinity':18.0});v=salinity_window(o,t.isoformat(),20);assert v['full_auc']==48 and v['coverage']==1
 o.loc[12,'qc']='fail';v=salinity_window(o,t.isoformat(),20);assert v['full_auc'] is None and v['observed_auc']==44 and v['eligible_summary']
 o.loc[10:14,'qc']='fail';v=salinity_window(o,t.isoformat(),20);assert not v['eligible_summary']

def test_single_class_metrics():assert metrics([0,0],[.1,.2])['auroc'] is None

def test_perfect_brier():assert metrics([0,1],[0,1])['brier']==0

def test_selected_features_only(built):
 x,_=built;d=x[(x.split=='development')&x.ok_C].reset_index(drop=True);m=select(d,SETS['A'],3,True);assert len(m.best_estimator_.feature_names_in_)==len(SETS['A'])

def test_operational_availability_does_not_use_future_outcome(raw,built):
 r,o=raw;x,_=built;rr=r.copy();idx=x.index[x.input_ok_A & x.risk_eligible][0];rr.loc[idx,'followup_through']=rr.loc[idx,'index_at'];new,_=assemble(rr,o);assert new.loc[idx,'input_ok_A'] and not new.loc[idx,'ok_A'];assert new.loc[idx,'route']==x.loc[idx,'route']
