"""Punto único. Los procesos aislados evitan heredar estado de un notebook."""
import os,sys,pathlib,subprocess,time
base=pathlib.Path(__file__).resolve().parent
env=dict(os.environ,MPLBACKEND='Agg',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',PYTHONHASHSEED='0',PYTHONUTF8='1')
env.pop('PYTHONOPTIMIZE',None)
log=base/'resultados'/'logs'
log.mkdir(exist_ok=True,parents=True)
for fase in ('origen','plan','heuristica','cierre','operaciones','continuidad','resumen'):
    t=time.monotonic()
    print('Ejecutando',fase,flush=True)
    with (log/(fase+'.log')).open('w',encoding='utf8') as f:
        r=subprocess.run([sys.executable,'src/'+fase+'.py'],cwd=base,env=env,stdout=f,stderr=subprocess.STDOUT)
    if r.returncode:sys.exit('Falló '+fase+'. Consultar resultados/logs/'+fase+'.log')
    print('OK',round(time.monotonic()-t,2),'s',flush=True)
