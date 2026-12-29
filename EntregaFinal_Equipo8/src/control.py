"""Validación de archivos del programa sin consultar las permutaciones del optimizador."""
from pathlib import Path
import pandas as pd, numpy as np
from collections import Counter
def validar(folder,plan,esperado,urg=False):
    raiz=Path(__file__).resolve().parents[1]/'datos'
    cartera=pd.read_csv(raiz/'compromisos_semana_focal.csv').set_index('orden')
    cip=pd.read_csv(raiz/'setups_cip.csv').set_index(['familia_origen','familia_destino'])
    sku=pd.read_csv(plan/'semana12.csv').set_index('sku')
    mix=pd.read_csv(plan/'puente_semana12_campanas.csv').set_index('familia')
    cap=pd.read_csv(raiz/'capacidad_horizonte.csv').set_index('t').loc[12]
    df=pd.read_csv(folder/'operaciones.csv')
    desp=pd.read_csv(folder/'pedidos.csv').set_index('orden')
    assert len(desp)==len(cartera)+int(urg) and desp.index.is_unique
    eps=1e-5
    # El comprobador reconstruye los bloques de trabajo interrumpidos por cierre diario.
    for r,g in df.groupby('recurso'):
        g=g.sort_values('inicio_h')
        assert (g.inicio_h.values[1:]>=g.fin_h.values[:-1]-eps).all(), 'Solapamiento'
        assert (abs(g.fin_h-g.inicio_h-g.duracion)<eps).all() and g.duracion.min()>0
        assert (g.inicio_h>=6-eps).all() and g.fin_h.max()<120
        assert g.turno_h.nunique()==1
        reg=cap['horas_'+('mezcla' if r=='MEZCLA' else r)+'_regular']
        lim=0 if r=='L1' else cap['horas_'+('mezcla' if r=='MEZCLA' else r)+'_extra_max']
        assert g.turno_h.max()*5<=reg+lim+eps
        assert ((g.inicio_h%24)>=6-eps).all() and ((g.fin_h%24)<=6+g.turno_h+eps).all()
        assert np.all(g.inicio_h//24==g.fin_h//24)
        ant=None;pendiente=0;tipo=None;sig=None;vistos=set()
        for z in g.itertuples():
            if z.tipo in ['CIP','formato']:
                assert ant and (not tipo or (tipo==z.tipo and sig==z.lote))
                pendiente+=z.duracion;tipo=z.tipo;sig=z.lote
                continue
            assert z.tipo==('mezcla' if r=='MEZCLA' else 'envasado')
            if z.lote!=ant:
                assert z.lote not in vistos
                vistos.add(z.lote)
                h=0;k=None
                if ant and ant[:3]!=z.lote[:3]:
                    h=cap.cip_mezcla_horas if r=='MEZCLA' else cip.loc[(ant[:3],z.lote[:3]),'horas_limpieza_cip']
                    k='CIP'
                elif ant and ant[:7]!=z.lote[:7]:k='formato';h=.6
                assert abs(pendiente-h)<eps and tipo==k and (not k or sig==z.lote),'Transición'
                pendiente=0;tipo=None;ant=z.lote
            else:assert pendiente==0
        assert pendiente==0
        e=esperado[r]
        assert abs(g.duracion.sum()-e['carga'])<eps
        assert abs(g.loc[g.tipo.isin(['CIP','formato']),'duracion'].sum()-e['prep'])<eps
    for f,m in mix.iterrows():
        dur=df.loc[(df.tipo=='mezcla')&(df.lote==f),'duracion'].sum()
        assert abs(dur*cap.tasa_mezcla_L_h-m.produccion_jarabe_L)<eps
        s=sku[sku.familia==f]
        assert (s.produccion_bruta_cajas*s.litros_por_caja_bruta).sum()<=m.jarabe_disponible_inicio_semana12_L+eps
    for i,s in sku.iterrows():
        z=df[(df.tipo=='envasado')&(df.lote.str[:7]==i)].sort_values('inicio_h')
        assert z.recurso.eq(s.linea).all()
        assert abs(z.duracion.sum()*s.tasa_cajas_h-s.produccion_bruta_cajas)<eps
        assert min(z.groupby('lote').duracion.sum()*s.tasa_cajas_h)>s.lote_minimo_cajas-eps
        kum=0
        for j,o in cartera[cartera.sku==i].sort_values(['dia_comprometido','hora_comprometida']).iterrows():
            kum+=o.cantidad_comprometida_cajas
            rest=kum/(s.tasa_cajas_h*(1-s.rho))
            for b in z.itertuples():
                if rest<=b.duracion+eps:break
                rest-=b.duracion
            assert rest<=b.duracion+eps
            C=b.inicio_h+rest
            assert abs(C-desp.loc[j,'fin_h'])<eps and desp.loc[j,'cajas']==o.cantidad_comprometida_cajas
            T=max(0,C-24*(o.dia_comprometido-1)-int(o.hora_comprometida[:2]))
            assert abs(T*o.peso_prioridad-desp.loc[j,'wT'])<eps and abs(T*o.multa_atraso_clp_h-desp.loc[j,'multa'])<.1
    assert abs(desp.wT.sum()-sum(e['wT'] for e in esperado.values()))<eps
    if urg:
        orig=pd.read_csv(folder.parent/'exacto'/'operaciones.csv')
        pd.testing.assert_frame_equal(orig[orig.inicio_h<57].reset_index(drop=True),df[df.inicio_h<57].reset_index(drop=True),atol=eps)
        assert 57<=desp.loc['URG','fin_h']<=110 and desp.loc['URG','cajas']==400
    return True
