"""Secuenciamiento por enumeración exacta de campañas SKU y calendario de 5 días."""
from pathlib import Path
import pandas as pd, numpy as np, json, itertools as it, math
from datetime import datetime,timedelta
from plan import ROOT,out,ejecutar
RES=ROOT/'resultados'/'programa'
raw=ROOT/'datos'
M=pd.read_csv(raw/'maestro_sku.csv').set_index('sku')
CIP=pd.read_csv(raw/'setups_cip.csv').set_index(['familia_origen','familia_destino']).horas_limpieza_cip.to_dict()
O=pd.read_csv(raw/'compromisos_semana_focal.csv')
CAP=pd.read_csv(raw/'capacidad_horizonte.csv').set_index('t').loc[12]
P={r:float(CAP['horas_'+r+'_regular']) for r in ('L1','L2')}
P['MEZCLA']=float(CAP.horas_mezcla_regular)
E={'L1':0.,'L2':float(CAP.horas_L2_extra_max),'MEZCLA':float(CAP.horas_mezcla_extra_max)}
tarifa={'L1':0,'L2':CAP.costo_hora_extra_L2_clp,'MEZCLA':CAP.costo_hora_extra_mezcla_clp}
lunes=datetime.fromisoformat(CAP.fecha_lunes)
corte=57
EPS=1e-7
# Horas civiles desde el lunes a las 00:00. Cada turno empieza a las 06:00.
def fecha(h):return (lunes+timedelta(seconds=round(h*3600))).strftime('%Y-%m-%d %H:%M:%S')
def hora(u,d,fin=True):
    dia=max(0,math.floor((u+(-1 if fin else 1)*1e-8)/d))
    return 6+24*dia+u-dia*d
def bloques(r,a,b,d,tipo,sku):
    for day in range(5):
        start=max(a,d*day);end=min(b,d*(day+1))
        if end-start>EPS:
            x=day*24+6+start-day*d;y=x+end-start
            yield dict(recurso=r,tipo=tipo,lote=sku,inicio_h=x,fin_h=y,inicio=fecha(x),fin=fecha(y),duracion=y-x,turno_h=d)
def trans(a,b,r):
    if a is None:return ('arranque',0)
    if a[:7]==b[:7]:return ('continuidad',0)
    if r=='MEZCLA':return ('CIP',CAP.cip_mezcla_horas)
    if a[:3]==b[:3]:return ('formato',.6)
    return ('CIP',CIP[a[:3],b[:3]])
def datos(folder):
    s=pd.read_csv(folder/'semana12.csv').set_index('sku')
    c=pd.read_csv(folder/'puente_semana12_campanas.csv').set_index('familia')
    tiempos=(s.produccion_bruta_cajas/s.tasa_cajas_h).to_dict()
    tiempos.update({k:v/CAP.tasa_mezcla_L_h for k,v in c.produccion_jarabe_L.items() if v>EPS})
    orders={i:[] for i in tiempos}
    for o in O.itertuples():
        due=(o.dia_comprometido-1)*24+int(o.hora_comprometida[:2])
        orders[o.sku].append((due,o.orden,o.cantidad_comprometida_cajas,o.peso_prioridad,o.multa_atraso_clp_h))
    for o in orders.values():o.sort()
    for i,z in s.iterrows():
        assert z.produccion_vendible_cajas+EPS>=sum(o[2] for o in orders[i])
        assert z.produccion_bruta_cajas+EPS>=z.lote_minimo_cajas
        assert z.linea==M.loc[i,'linea_envasado']
    for f,g in s.groupby('familia'):
        assert (g.produccion_bruta_cajas*g.litros_por_caja_bruta).sum()<=c.loc[f,'jarabe_disponible_inicio_semana12_L']+EPS
    rates=(s.tasa_cajas_h*(1-s.rho)).to_dict()
    return s,c,tiempos,orders,rates
def evalua(D,r,seq,turno=None,det=False):
    s,c,p,orders,rates=D
    seq=tuple(seq)
    pre=[trans(a,b,r) for a,b in zip((None,)+seq,seq)]
    cip=sum(h for k,h in pre if k=='CIP')
    fmt=sum(k=='formato' for k,h in pre)
    prod=sum(p[i] for i in seq)
    total=prod+cip+.6*fmt
    extra=max(0,total-P[r])
    d=turno or (P[r]+extra)/5
    fact=total<=5*d+EPS and d*5<=P[r]+E[r]+EPS
    u=0;wT=0;late=0;fine=0;ops=[];ship=[];starts={}
    for i,(k,h) in zip(seq,pre):
        starts[i]=hora(u,d,False)
        if det:ops.extend(bloques(r,u,u+h,d,k,i))
        u+=h
        if det:ops.extend(bloques(r,u,u+p[i],d,'mezcla' if r=='MEZCLA' else 'envasado',i))
        qty=0
        for due,j,q,w,multa in orders[i]:
            qty+=q
            fin=hora(u+qty/rates[i],d)
            if j=='URG':fin=max(corte,fin)
            T=max(fin-due,0)
            wT+=w*T;late+=int(T>EPS);fine+=multa*T
            if det:ship.append(dict(orden=j,sku=i,cajas=q,peso=w,vencimiento=fecha(due),fin=fecha(fin),fin_h=fin,T_h=T,wT=w*T,multa=multa*T))
        u+=p[i]
    costo=cip*74000+fmt*38000+extra*tarifa[r]+fine
    row=dict(recurso=r,secuencia=' '.join(seq),produccion=prod,cip=cip,formatos=fmt,prep=cip+.6*fmt,carga=total,extra=extra,turno=d,factible=bool(fact),wT=wT,atrasadas=late,multa=fine,Cmax=hora(u,d),costo=costo)
    return row,ops,ship,starts
def lineas(D,r):
    return [i for i in D[2] if ('MEZCLA' if len(i)==3 else D[0].loc[i,'linea'])==r]
def clave(d):
    return (round(d['wT'],7),round(d['costo'],3),round(d['Cmax'],6),d['secuencia'])
def mejor(D,r,pref=(),turno=None,patron=None):
    libres=[i for i in lineas(D,r) if i not in pref]
    rows=[]
    for perm in it.permutations(libres):
        if 'FUN-B15b' in perm and 'FUN-B15' in perm and perm.index('FUN-B15b')<perm.index('FUN-B15'):continue
        row=evalua(D,r,tuple(pref)+perm,turno)[0]
        if patron and (abs(row['cip']-patron['cip'])>EPS or row['formatos']!=patron['formatos']):continue
        if row['factible']:rows.append(row)
    if not rows:raise ValueError(f'Sin programa para {r}')
    win=min(rows,key=clave)
    return win,rows
def reglas(D,r):
    s,c,p,orders,rates=D
    def due(i):return min((o[0] for o in orders[i]),default=999)
    def ws(i):return p[i]/max(1,sum(o[3] for o in orders[i]))
    L=lineas(D,r)
    return {'EDD':sorted(L,key=lambda i:(due(i),i)),'WSPT':sorted(L,key=lambda i:(ws(i),i)),
            'Campañas':sorted(L,key=lambda i:(['CIT','FUN','NEC'].index(i[:3]),due(i),i))}
def info(folder):
    D=datos(folder)
    print(folder,D[0].produccion_vendible_cajas.round(2).to_dict())
    for r in P:
        win,_=mejor(D,r);print(win)
        print(evalua(D,r,win['secuencia'].split(),det=True)[2][-1:])
if __name__=='__main__':
    info(ROOT/'historico');info(out/'base')
