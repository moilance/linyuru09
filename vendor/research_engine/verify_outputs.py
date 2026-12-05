"""Verify generated evidence and reconstruct held-out probabilities from exported coefficient tables."""
import argparse,json,sqlite3,hashlib
from pathlib import Path
import numpy as np,pandas as pd
from scipy.special import expit

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main(path):
 p=Path(path);expected=json.loads((p/'output_hashes.json').read_text());assert all((p/n).is_file() and sha(p/n)==v for n,v in expected.items()),'output checksum mismatch'
 x=pd.read_csv(p/'ml_features_asof.csv').set_index('index_id');assert not(set(x.columns)&{'y','event_at','event_id','followup_complete','label_available_at'})
 pred=pd.read_csv(p/'paired_predictions.csv');weights=pd.read_csv(p/'model_coefficients.csv');cards=json.loads((p/'model_cards.json').read_text());trajectory=json.loads((p/'trajectory_model.json').read_text());n=0;err=0.
 for card in cards:
  name,tier=card['cohort'],card['tier'];cols=card['features'];w=weights[(weights.cohort==name)&(weights.tier==tier)].set_index('feature').loc[cols];z=pred[(pred.cohort==name)&(pred.tier==tier)];v=x.loc[z.index_id,cols].to_numpy();q=expit(((v-w.training_mean.to_numpy())/w.training_sd.to_numpy())@w.coefficient_std.to_numpy()+card['intercept_std']);err=max(err,float(np.max(np.abs(q-z.p))) if len(q) else 0.);assert np.allclose(q,z.p,rtol=1e-10,atol=1e-10)
  if 'trajectory_delta_pp' in cols:assert card['trajectory_model_sha256']==trajectory['model_sha256'];n+=len(z)
 with sqlite3.connect(p/'research_snapshot.sqlite') as con:assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
 result={'checked_output_files':len(expected),'prediction_rows':len(pred),'rows_from_models_using_trajectory':n,'max_absolute_probability_reconstruction_error':err,'database_integrity':'ok','scientific_release':False}
 print(json.dumps(result,indent=2));return result
if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('results');args=parser.parse_args();main(args.results)
