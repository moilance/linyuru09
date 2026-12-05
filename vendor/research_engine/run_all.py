"""Sequential local acceptance. Originals retained; logs and all generated outputs in a new folder."""
import os,sys,subprocess,argparse,json,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','VECLIB_MAXIMUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[k]='4'
p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--with-legacy-demos',action='store_true');a=p.parse_args();out=Path(a.out).resolve();out.mkdir(parents=True,exist_ok=False)
def call(name,args,cwd=ROOT):
 print(name,flush=True)
 with (out/(name+'.log')).open('w') as f:subprocess.run([sys.executable,*map(str,args)],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env=os.environ)
for tag,file in [('aim1','test_workflow.py'),('aim2','test_aim2.py'),('aim3','test_aim3.py')]:call(tag+'_tests',['-m','pytest','-q',file],ROOT/'legacy'/tag)
call('linked_tests',['-m','pytest','-q','test_integrated.py'])
call('linked_demo',['integrated.py','demo','--out',out/'linked_demo']);call('verify_probabilities',['verify_outputs.py',out/'linked_demo'/'results'])
if a.with_legacy_demos:
 call('legacy_aim1',['workflow.py','run','--data',ROOT/'legacy/aim1/synthetic_data','--out',out/'aim1_demo'],ROOT/'legacy/aim1')
 call('legacy_aim2',['aim2_demo.py','--output',out/'aim2_demo'],ROOT/'legacy/aim2');call('legacy_aim3',['aim3_demo.py','--out',out/'aim3_demo'],ROOT/'legacy/aim3')
print('All requested local commands finished. Scientific/prediction release remains false.')
