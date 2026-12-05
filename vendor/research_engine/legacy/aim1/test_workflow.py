from pathlib import Path
import copy, json, shutil
import numpy as np
import pandas as pd
import pytest
from workflow import *

@pytest.fixture(scope='module')
def fixture_dir(tmp_path_factory):
    return make_fixture(tmp_path_factory.mktemp('dataset')/'synthetic')
@pytest.fixture
def bundle(fixture_dir):
    cfg,d=load(fixture_dir);return fixture_dir,cfg,d

def test_baseline(bundle):
    r,c,d=bundle;v=validate(r,c,d);assert v['planned_animals']==360 and v['independent_tank_runs']==36 and v['observations']==5976

def test_primary_exact(bundle):
    r,c,d=bundle;validate(r,c,d);a,t=derive(c,d);p=primary(c,t);assert p['conditional_assignments']==8000 and p['permutation_exact'] and p['n_tanks']==18 and p['df_resid']==14
    z=t[(t.endpoint=='phago')&(t.time=='R24')];direct=np.mean([g[g.group=='R'].value.mean()-g[g.group=='A'].value.mean() for _,g in z.groupby('batch')]);assert np.isclose(p['effect'],100*direct);assert 0<=p['p_randomization']<=1

def test_fraction_decimal_csv(bundle):
    r,c,d=bundle;assert '.' in d['observations'].loc[d['observations'].feature=='phago','a'].iloc[0];assert validate(r,c,d)['collected_animals']==360

def test_decomposition_identity(bundle):
    r,c,d=bundle;validate(r,c,d);a,t=derive(c,d);z=decomposition(c,d);assert np.isclose(z['composition_pp']+z['within_subgroup_pp'],z['total_pp']);assert np.isclose(z['total_pp'],primary(c,t)['effect'])

def test_osm_pair_and_technical_repeat(bundle):
    r,c,d=bundle;validate(r,c,d);a,t=derive(c,d);aid=d['samples'].animal_id.iloc[0];row=d['samples'].iloc[0];w=float(d['water'].loc[(d['water'].tank_id==row.tank_id)&(d['water'].time==row.time),'water_osm'].iloc[0]);x=a[a.animal_id==aid].set_index('endpoint');assert np.isclose(x.loc['osm_OC','value'],x.loc['osm_hemolymph','value']-w);g=d['observations'][(d['observations'].animal_id==aid)&(d['observations'].feature=='ROS')];assert np.isclose(x.loc['ROS','value'],(g.a.astype(float)/g.b.astype(float)).mean());assert np.isclose(x.loc['ROS','analysis_value'],np.log2(x.loc['ROS','value']));assert np.isclose(x.loc['hemo_H1_absolute','value'],x.loc['hemo_H1_fraction','value']*x.loc['THC','value'])

def test_mnase_known_area(bundle):
    r,c,d=bundle;a,t=derive(c,d);g=d['observations'][d['observations'].feature.str.startswith('MNase_')];aid=g.animal_id.iloc[0];rows=g[g.animal_id==aid].set_index('feature');v=(rows.a.astype(float)/rows.b.astype(float)).reindex([f'MNase_{m}' for m in MNASE]);assert np.isclose(a.loc[(a.animal_id==aid)&(a.endpoint=='MNase_normalized_AUC'),'value'].iloc[0],np.trapezoid(v/v.iloc[0],MNASE)/30)

@pytest.mark.parametrize('table,field,mutator',[
 ('tanks','water_loop',lambda x:x.iloc[1]),('tanks','group',lambda x:'invalid'),('samples','animal_id',lambda x:x.iloc[1]),('samples','tank_id',lambda x:'unknown'),('samples','collected_at',lambda x:'2026-01-01 08:00'),('observations','unit',lambda x:'bad-unit'),('observations','a',lambda x:'999999'),('observations','b',lambda x:'0'),('observations','a',lambda x:'0.5'),('observations','rep',lambda x:'9'),('observations','available_at',lambda x:'2020-01-01T00:00:00+08:00'),('observations','source_id',lambda x:'missing'),('observations','tissue',lambda x:'wrong'),('observations','raw_locator',lambda x:''),('disposition','remaining_n',lambda x:'999'),('sources','sha256',lambda x:'0'*64),('sources','relative_path',lambda x:'../other'),('water','unit',lambda x:'ppt')])
def test_invalid_fields(bundle,table,field,mutator):
    r,c,d=bundle;d[table].loc[0,field]=mutator(d[table][field]);with_error=False
    with pytest.raises(ValueError):validate(r,c,d)

def test_missing_observation_row(bundle):
    r,c,d=bundle;d['observations']=d['observations'].iloc[1:];
    with pytest.raises(ValueError):validate(r,c,d)

def test_failed_primary_stops_but_keeps_reason(bundle):
    r,c,d=bundle;z=d['samples'].merge(d['tanks'][['tank_id','group']],on='tank_id');aid=z[(z.time=='R24')&(z.group=='A')].animal_id.iloc[0];i=d['observations'].index[(d['observations'].animal_id==aid)&(d['observations'].feature=='phago')][0];d['observations'].loc[i,['qc','reason']]=['fail','synthetic QC challenge'];assert validate(r,c,d)['failed_or_missing_assays']==1;a,t=derive(c,d);p=primary(c,t);assert p['status']=='STOP_INCOMPLETE' and 'p_randomization' not in p;assert decomposition(c,d)['status']=='STOP_INCOMPLETE'

def test_technical_repeat_failure_no_partial_average(bundle):
    r,c,d=bundle;i=d['observations'].index[d['observations'].feature=='ROS'][0];aid=d['observations'].loc[i,'animal_id'];d['observations'].loc[i,['qc','reason']]=['fail','synthetic test'];validate(r,c,d);a,t=derive(c,d);assert not ((a.animal_id==aid)&(a.endpoint=='ROS')).any()

def test_mnase_t0_zero_stops_auc(bundle):
    r,c,d=bundle;i=d['observations'].index[d['observations'].feature=='MNase_0'][0];aid=d['observations'].loc[i,'animal_id'];d['observations'].loc[i,'a']='0';validate(r,c,d);a,t=derive(c,d);assert not ((a.animal_id==aid)&(a.endpoint=='MNase_normalized_AUC')).any()

def test_water_lag_no_OC(bundle):
    r,c,d=bundle;row=d['water'].iloc[0];d['water'].loc[0,'sampled_at']=iso(pd.Timestamp(row.sampled_at)+pd.Timedelta(hours=5));validate(r,c,d);a,t=derive(c,d);assert not ((a.tank_id==row.tank_id)&(a.time==row.time)&(a.endpoint=='osm_OC')).any()

def test_gate_mismatch(bundle):
    r,c,d=bundle;i=d['observations'].index[d['observations'].feature=='hemo_H1'][0];x=float(d['observations'].loc[i,'a']);d['observations'].loc[i,'a']=str(int(x)+1);
    with pytest.raises(ValueError):validate(r,c,d)

def test_qc_reason_required(bundle):
    r,c,d=bundle;d['observations'].loc[0,'qc']='fail';
    with pytest.raises(ValueError):validate(r,c,d)

def test_batch_confound(bundle):
    r,c,d=bundle;z=d['observations'].merge(d['samples'][['animal_id','tank_id']],on='animal_id').merge(d['tanks'][['tank_id','group']],on='tank_id');d['observations']['assay_batch']=z.group;
    with pytest.raises(ValueError,match='混雜'):validate(r,c,d)

def test_true_data_gate(bundle,tmp_path):
    r,c,d=bundle;f=freeze(r);assert approve(c,f,None)=='SYNTHETIC_ONLY';c['data_kind']='local_research'
    with pytest.raises(ValueError):approve(c,f,None)
    p=tmp_path/'approval.json';jsonwrite(p,{'freeze_sha256':'wrong','sap_version':c['sap_version']});
    with pytest.raises(ValueError):approve(c,f,p)
    with pytest.raises(ValueError):validate(r,c,d)

def test_freeze_detects_edit(fixture_dir,tmp_path):
    dest=tmp_path/'copy';shutil.copytree(fixture_dir,dest);before=freeze(dest);p=dest/'study.json';c=json.loads(p.read_text());c['tost_margin_pp']=9;jsonwrite(p,c);assert freeze(dest)['freeze_sha256']!=before['freeze_sha256']

def test_exact_and_mc_partition():
    m,e,total=permutation_matrix(3,3,np.random.default_rng(1));assert e and total==8000 and m.shape==(8000,18) and np.allclose(m.sum(axis=1),0);m,e,total=permutation_matrix(3,7,np.random.default_rng(1));assert not e and len(m)==3999 and np.allclose(m.sum(axis=1),0)

def test_power_repeatability_and_loss():
    a=power_sim(nsim=100,n=3,seed=11);b=power_sim(nsim=100,n=3,seed=11);assert a==b and a['valid_runs']==100 and a['stopped_runs']==0;c=power_sim(nsim=100,n=3,loss_prob=.5,seed=11);assert c['valid_runs']<100 and c['unconditional_rejection_rate']<=a['unconditional_rejection_rate']

def test_all_missing_optional_not_primary(bundle):
    r,c,d=bundle;idx=d['observations'].feature=='meth_region_demo';d['observations'].loc[idx,'qc']='missing';d['observations'].loc[idx,'reason']='not_scheduled';validate(r,c,d);a,t=derive(c,d);z=secondary(c,t);assert z.loc[z.endpoint=='meth_region_demo','status'].iloc[0]=='STOP_INCOMPLETE';assert primary(c,t)['status']=='ESTIMATED_DRAFT'

def test_tost_holm_and_equivalence(bundle):
    r,c,d=bundle;a,t=derive(c,d);z=recovery(c,t);assert len(z)==6;assert (z.p_tost_holm>=z.p_tost-1e-12).all();assert (z.equiv_unadjusted==((z.ci90_low>-c['tost_margin_pp'])&(z.ci90_high<c['tost_margin_pp']))).all()
