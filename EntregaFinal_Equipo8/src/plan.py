"""Escenarios sobre los mismos datos, sin mezclar corridas."""
from modelo import read_data,solve,ROOT
from verificar import verificar
import json,sys
import pandas as pd
from concurrent.futures import ProcessPoolExecutor
out=ROOT/'resultados'/'plan'
cfg=json.loads((ROOT/'config.json').read_text())
def ejecutar(nombre,**cambios):
    opt=dict(cfg,nombre=nombre,**cambios)
    D=read_data(opt)
    rec=solve(D,opt,out/nombre)
    if not rec['factible']: raise RuntimeError(str(rec))
    verificar(D,opt,out/nombre)
    print(nombre,rec['valor_objetivo_clp'],rec['brecha_relativa'],flush=True)
    return rec

def tarea(par):
    name,mods=par
    return ejecutar(name,**mods)

def escenarios():
    casos={'base':{},'mezcla_menos':dict(factor_capacidad_mezcla=.9),'mezcla_mas':dict(factor_capacidad_mezcla=1.1),
           'atraso_mitad':dict(factor_penalidad=.5),'atraso_doble':dict(factor_penalidad=2.)}
    for metodo in ['normal','empirico','fijo']:
        for label,delta in [('bajo',-.02),('base',0),('alto',.02)]:
            if delta==0 and metodo!='normal':continue
            casos[metodo+'_'+label]=dict(metodo=metodo,usar_factor_seguridad=metodo!='normal',delta_servicio=delta)
    with ProcessPoolExecutor(max_workers=4) as pool:
        list(pool.map(tarea,casos.items()))
if __name__=='__main__':escenarios()
