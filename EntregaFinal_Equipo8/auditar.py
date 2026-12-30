"""Comprueba de forma independiente los archivos ya calculados, sin optimizar."""
import json,sys
from pathlib import Path
import numpy as np
import pandas as pd
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/'src'))
from control import validar
if not __debug__:raise RuntimeError('Ejecutar sin -O para conservar los controles.')
R=BASE/'resultados'
def read(path):return json.loads(path.read_text(encoding='utf-8'))
def check():
    for name in ['historico','base','corregido']:
        plan=BASE/'historico' if name=='historico' else R/'plan'/name
        desc=R/'programa'/name
        comp=pd.read_csv(desc/'comparacion.csv').set_index('metodo')
        for rule in [*comp.index,'urgencia']:
            folder=desc/rule
            if rule!='urgencia' and not comp.loc[rule,'factible']:continue
            seq=pd.read_csv(folder/'secuencia.csv').set_index('recurso')
            validar(folder,plan,seq.to_dict('index'),rule=='urgencia')
            orders=pd.read_csv(folder/'pedidos.csv')
            deadlines=pd.to_datetime(orders.vencimiento)
            delays=(pd.to_datetime(orders.fin)-deadlines).dt.total_seconds().clip(lower=0)/3600
            assert np.abs(delays-orders.T_h).max()<=.51/3600
            if rule!='urgencia':
                x=comp.loc[rule]
                assert abs(x.wT-orders.wT.sum())<1e-5
                assert x.atrasadas==int((orders.T_h>1e-7).sum())
                assert abs(x.Cmax-seq.Cmax.max())<1e-5
                assert abs(x.costo-(seq.cip.sum()*74000+seq.formatos.sum()*38000+seq.loc['L2','extra']*168000+seq.loc['MEZCLA','extra']*121000+orders.multa.sum()))<.05
            print(name,rule,'OK',len(orders),'pedidos, tardanza ponderada',round(orders.wT.sum(),4))
    corr=R/'programa/corregido'
    assert np.allclose(pd.read_csv(corr/'brecha.csv').delta_h,0)
    assert np.allclose(pd.read_csv(corr/'desplazamientos.csv').cambio_h,0)
    x=read(corr/'adicional/costo.json')
    assert abs(sum(x[k] for k in ('variable','extra_mezcla','extra_envasado','inventario'))-x['incremento_operativo'])<.01
    for name in ['base','corregido','referencia']:
        assert read(R/'plan'/name/'verificacion.json')['factible']
    print('Comparaciones, urgencia y balances comprobados.')
if __name__=='__main__':check()
from continuidad import auditar_enlace
auditar_enlace(BASE)
