from pathlib import Path
import copy,json,sqlite3
import numpy as np
import pandas as pd
import pytest
from scipy.special import expit
import integrated as m

@pytest.fixture(scope='module')
def bundle(tmp_path_factory):
 p=tmp_path_factory.mktemp('linked')/'input';m.make_fixture(p);cfg,d=m.read_tables(p);model,tank,est,comp,lab,primary=m.laboratory(p,cfg,d,None);x,f=m.assemble(cfg,d,model);return p,cfg,d,model,tank,est,comp,lab,primary,x,f

def test_design_and_independent_studies(bundle):
 p,cfg,d,model,tank,est,comp,lab,pr,x,f=bundle
 assert len(lab)==72 and lab.groupby('split').tank_id.nunique().eq(36).all()
 assert len(set(tank.study_id))==2
 assert model['input_freezes']['lab_development']['freeze_sha256']!=model['input_freezes']['lab_validation']['freeze_sha256']
 assert all(z['n_tanks']==18 for z in pr)

def test_aim1_actual_coefficients_used(bundle):
 p,cfg,d,model,tank,est,comp,lab,pr,x,f=bundle
 for row in x[x.trajectory_delta_pp.notna()].itertuples():
  phase=m.PHASE[row.recovery_hours]
  assert row.trajectory_delta_pp==pytest.approx(model['params_delta_pp'][row.matched_scenario][phase])
  if row.matched_scenario!='C':
   q=est[(est.split=='lab_development')&(est.group==row.matched_scenario)&(est.time==phase)]
   assert row.trajectory_delta_pp==pytest.approx(q.effect.iloc[0])
 assert x.trajectory_delta_pp.nunique()>1

def test_primary_consistency(bundle):
 p,cfg,d,model,tank,est,comp,lab,pr,x,f=bundle
 z=est[(est.split=='lab_development')&(est.time=='R24')].set_index('group').effect
 assert pr[0]['effect']==pytest.approx(z.R-z.A)

def test_input_counts_and_scope(bundle):
 *_,x,f=bundle
 assert len(x)==720 and x.farm_id.nunique()==8 and x.cycle_id.nunique()==60
 assert x.input_ok_CE.le(x.input_ok_C).all() and x.input_ok_C.le(x.input_ok_B).all() and x.input_ok_BE.le(x.input_ok_B).all()
 assert x.input_ok_AE.le(x.input_ok_A).all()
 assert x.loc[x.trajectory_reason!='eligible_model_estimate','trajectory_delta_pp'].isna().all()
 assert x.input_ok_A.sum()>x.input_ok_AE.sum()

def test_asof_late_excluded(bundle):
 *_,x,f=bundle
 assert not f.loc[f.available_at>f.t0,'eligible'].any()

def test_asof_unknown_not_negative(bundle):
 *_,x,f=bundle
 assert x.loc[~x.followup_complete,'y'].isna().all()
 assert not x.loc[~x.followup_complete,'eval_ok_A'].any()
 assert x.loc[~x.followup_complete,'input_ok_A'].any()

def test_active_excluded(bundle):
 *_,x,f=bundle
 assert not x.loc[x.active_at_index,'input_ok_A'].any()

@pytest.mark.parametrize('failure',['duplicate','water_unit','early_availability','hash','release','orphan','time_zone'])
def test_contract_errors(bundle,tmp_path,failure):
 import shutil
 root=tmp_path/'input';shutil.copytree(bundle[0],root)
 table='field_water' if failure in ['duplicate','water_unit','early_availability','time_zone'] else 'feature_release' if failure=='release' else 'field_features' if failure=='orphan' else 'sources'
 fp=root/(table+'.csv');q=pd.read_csv(fp,dtype=str,keep_default_na=False)
 if failure=='duplicate':q=pd.concat([q,q.iloc[[0]]],ignore_index=True)
 elif failure=='water_unit':q.loc[0,'unit']='ppt'
 elif failure=='early_availability':q.loc[0,'available_at']=q.loc[0,'bin_start']
 elif failure=='hash':q.loc[0,'sha256']='x'
 elif failure=='release':q.loc[0,'evidence_id']='missing'
 elif failure=='orphan':q.loc[0,'index_id']='unknown'
 elif failure=='time_zone':q.loc[0,'bin_start']='2032-01-01T00:00:00'
 q.to_csv(fp,index=False)
 with pytest.raises(ValueError):
  cfg,d=m.read_tables(root)
  if failure=='orphan':m.validate_field(d,cfg)

@pytest.mark.parametrize('failure',['new_farm_reused','event_cluster_overlap','late_label','negative_unknown','event_outside','water_network_overlap','duplicate_index','empty_id'])
def test_split_leakage(bundle,failure):
 p,cfg,d,*_=bundle;q={k:v.copy() for k,v in d.items()};w=q['field_windows'];dev=w.partition.eq('development');later=w.partition.eq('later_cycle');new=w.partition.eq('new_farm');i=w.index[dev][0]
 if failure=='new_farm_reused':w.loc[i,'partition']='new_farm'
 elif failure=='event_cluster_overlap':w.loc[w.index[new][0],'event_cluster_id']=w.loc[i,'event_cluster_id']
 elif failure=='late_label':w.loc[i,'label_available_at']='2040-01-01T00:00:00+08:00';w.loc[i,'followup_complete']='1';w.loc[i,'y']='0';w.loc[i,['event_at','event_id']]=''
 elif failure=='negative_unknown':w.loc[i,['followup_complete','y']]=['0','0']
 elif failure=='event_outside':ii=w.index[w.y.eq('1')][0];w.loc[ii,'event_at']='2040-01-01T00:00:00+08:00'
 elif failure=='water_network_overlap':w.loc[w.index[new][0],'water_network_id']=w.loc[i,'water_network_id']
 elif failure=='duplicate_index':w.loc[1,'index_id']=w.loc[0,'index_id']
 elif failure=='empty_id':w.loc[0,'pond_id']=''
 with pytest.raises(ValueError):m.validate_field(q,cfg)

def digest(model):
 model['model_sha256']=m.canonical_json_hash({k:v for k,v in model.items() if k!='model_sha256'});return model

def test_bad_model_hash_rejected(bundle):
 p,cfg,d,model,*_=bundle;bad=copy.deepcopy(model);bad['params_delta_pp']['R']['R24']+=1
 with pytest.raises(ValueError,match='雜湊'):m.assemble(cfg,d,bad)

def test_failed_trajectory_still_preserves_abc(bundle):
 p,cfg,d,model,*_,x,f=bundle;bad=copy.deepcopy(model);bad['status']='STOP_TRAJECTORY_VALIDATION';digest(bad);y,_=m.assemble(cfg,d,bad)
 assert y.trajectory_delta_pp.isna().all() and not y.input_ok_AE.any()
 pd.testing.assert_series_equal(x.input_ok_A,y.input_ok_A);pd.testing.assert_series_equal(x.input_ok_B,y.input_ok_B);pd.testing.assert_series_equal(x.input_ok_C,y.input_ok_C)

def test_unapproved_field_bridge(bundle):
 p,cfg,d,model,*_,x,f=bundle;y,_=m.assemble(cfg,d,model,False);assert not y.input_ok_AE.any() and y.input_ok_A.sum()==x.input_ok_A.sum()

def test_future_model_not_available(bundle):
 p,cfg,d,model,*_,x,f=bundle;bad=copy.deepcopy(model);bad['model_available_at']='2040-01-01T00:00:00+08:00';digest(bad);y,_=m.assemble(cfg,d,bad);assert not y.input_ok_AE.any() and y.input_ok_A.sum()==x.input_ok_A.sum()

def test_feature_release_l2_rejected(bundle):
 p,cfg,d,model,*_=bundle;q={k:v.copy() for k,v in d.items()};q['feature_release'].loc[q['feature_release'].feature=='phago','level']='L2';y,f=m.assemble(cfg,q,model);assert not f.loc[f.feature=='phago','eligible'].any() and not y.input_ok_B.any()

def test_future_labels_do_not_change_features(bundle):
 p,cfg,d,model,*_,x,f=bundle;q={k:v.copy() for k,v in d.items()};w=q['field_windows'];w.loc[w.partition!='development',['y','event_id','event_at','label_available_at']]='';w.loc[w.partition!='development','followup_complete']='0';y,_=m.assemble(cfg,q,model)
 pd.testing.assert_frame_equal(x[m.CE+['highest_input_tier']],y[m.CE+['highest_input_tier']])

def test_grouped_cv_no_overlap(bundle):
 *_,x,f=bundle;d=x[(x.partition=='development')&x.eval_ok_CE].reset_index(drop=True)
 for a,b in m.splits(d):assert not set(d.iloc[a].cv_group)&set(d.iloc[b].cv_group)

def test_no_p_values_or_label_in_feature_sets():
 assert all(not(set(cols)&{'y','event_id','group','farm_id','p_ols','p_randomization','followup_complete','label_available_at','matched_scenario'}) for cols in m.FEATURES.values())

def test_missing_bin_no_interpolation(bundle):
 p,cfg,d,model,*_=bundle;w=d['field_windows'].iloc[0];t=pd.Timestamp(w.t0);g=d['field_water'][d['field_water'].index_id==w.index_id].copy();g=g.iloc[1:];q,cover,why=m.get_curve(g,w.episode_start,w.recovery_at,t,cfg);assert q is None and cover<1

def test_trajectory_parameters_affect_ml_predictions(bundle):
 *_,x,f=bundle;d=x[(x.partition=='development')&x.eval_ok_AE].reset_index(drop=True);e=x[(x.partition=='new_farm')&x.input_ok_AE].copy();mod=m.fit(d,m.AE);p=mod.predict_proba(e[m.AE])[:,1];e['trajectory_delta_pp']+=10;q=mod.predict_proba(e[m.AE])[:,1];assert 'trajectory_delta_pp' in mod.best_estimator_.feature_names_in_ and np.max(np.abs(q-p))>1e-8

def test_cluster_ci_gate():
 z=m.paired_cluster_interval([.1,-.1],['f1','f2']);assert z['ci_low'] is None
 z=m.paired_cluster_interval(np.arange(8)/10,[str(i) for i in range(8)]);assert z['ci_low']<z['ci_high']

def test_real_mode_requires_approval(bundle):
 p,cfg,*_=bundle;q=dict(cfg,origin='LOCAL_RESEARCH_DRAFT');
 with pytest.raises(ValueError,match='核准'):m.approval(p,q,None,{})

def test_output_in_input_denied(bundle):
 with pytest.raises(ValueError,match='輸出'):m.run(bundle[0],bundle[0]/'outputs')
