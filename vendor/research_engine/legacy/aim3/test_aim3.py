import numpy as np
import pandas as pd
import pytest
from aim3_demo import *

def test_calibration_identity():
 assert abs(intercept_update([.3]*40,[1]*12+[0]*28))<1e-8

def test_calibration_prevalence():
 a=intercept_update([.2]*40,[1]*20+[0]*20);assert expit(logit(.2)+a)==pytest.approx(.5)
@pytest.mark.parametrize('p,y',[([.1]*10,[1]*5+[0]*5),([.1]*40,[0]*40)])
def test_calibration_gate(p,y): assert intercept_update(p,y) is None

def test_future_labels_do_not_affect_update():
 d=make_data();a=calibrate(d);d.loc[d.phase=='test','observed_y']=np.nan;d.loc[d.phase=='test',['event_id']]='';d.loc[d.phase=='test','event_at']=pd.NaT;b=calibrate(d);pd.testing.assert_frame_equal(a,b)

def test_delayed_label_excluded():
 d=make_data();d.loc[d.phase=='calibration','adjudicated_at']=pd.Timestamp('2032-01-01T08:00:00+08:00');assert calibrate(d).intercept.isna().all()

def good():
 d=make_data().iloc[0].to_dict();d.update(A_ok=True,B_ok=True,C_ok=True,ood=False,p_A=.1,p_B=.2,p_C=.7,output_at=d['t0']+pd.Timedelta(minutes=1));return d
@pytest.mark.parametrize('changes,approved,expected',[({},('A','B','C'),'C'),({'C_ok':False},('A','B','C'),'B'),({'C_ok':False,'B_ok':False},('A','B','C'),'A'),({},('A','B'),'B'),({},('A',),'A'),({'ood':True},('A','B','C'),'REJECT'),({'A_ok':False,'B_ok':False,'C_ok':False},('A','B','C'),'REJECT'),({},(),'REJECT')])
def test_tier_policy(changes,approved,expected):
 r=good();r.update(changes);assert choose(r,{},approved)[0]==expected

def test_late_reject():
 r=good();r['output_at']=r['t0']+pd.Timedelta(minutes=61);assert choose(r,{})[:2]==('REJECT','late_output')

def test_threshold(): assert choose(good(),{},threshold=.8)[-1] is False

def test_unknown_not_negative():
 d=make_data();z=predict(d,calibrate(d));m=metrics(z);assert m['known']==z.observed_y.notna().sum();assert m['negative_alert']==((z.observed_y==0)&z.alert).sum()

def test_reject_not_missing_event_denominator():
 d=make_data();z=predict(d,calibrate(d),approved=());m=metrics(z);assert m['served']==0 and m['hit']==0 and m['missed']==m['events']

def test_after_event_no_credit():
 d=make_data();z=predict(d,calibrate(d));i=z.index[z.observed_y==1][0];z.loc[i,'alert']=True;z.loc[i,'output_at']=z.loc[i,'event_at'];assert metrics(z)['late_positive_alert']>=1

def test_no_outcome_affects_policy():
 d=make_data();c=calibrate(d);z=predict(d,c);d.loc[d.phase=='test','observed_y']=1;w=predict(d,c);pd.testing.assert_frame_equal(z[['tier','p_cal','alert']],w[['tier','p_cal','alert']])
@pytest.mark.parametrize('bad',['duplicate','wrong_source','bad_probability','bad_tier','bad_horizon','bad_event','wrong_phase'])
def test_invalid_contract(bad):
 d=make_data()
 if bad=='duplicate':d.loc[1,'index_id']=d.loc[0,'index_id']
 if bad=='wrong_source':d.loc[0,'source']='REAL'
 if bad=='bad_probability':d.loc[0,'p_A']=1.2
 if bad=='bad_tier':d.loc[0,['A_ok','B_ok','C_ok']]=[False,True,True]
 if bad=='bad_horizon':d.loc[0,'horizon_end']=d.loc[0,'t0']+pd.Timedelta(hours=50)
 if bad=='bad_event':i=d.index[d.observed_y==1][0];d.loc[i,'event_at']=d.loc[i,'t0']
 if bad=='wrong_phase':d.loc[0,'phase']='test'
 with pytest.raises(ValueError): validate(d)

def test_break_even(): assert cost_break_even(18000,12000)==1.5

def test_break_even_invalid():
 with pytest.raises(ValueError):cost_break_even(100,0)

def test_zero_harvest():
 assert resource_summary(200,0,10,200,50)['economic_FCR'] is None
 assert partial_emissions(5,1,1,100,.5,0)['partial_intensity'] is None

def test_carbon_math(): assert partial_emissions(900,10,.3,3000,.5,1500)['partial_co2e']==pytest.approx(2751.9)

def test_negative_resource():
 with pytest.raises(ValueError): resource_summary(-1,2,1,1,1)

def test_na_carbon():
 with pytest.raises(ValueError):partial_emissions(np.nan,1,1,1,.5,1)
