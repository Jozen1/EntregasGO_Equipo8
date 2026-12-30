"""Auditoría externa, comparación económica y gráficos de operación."""
import pandas as pd, numpy as np, json, hashlib
from pathlib import Path
from statistics import NormalDist
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
root=Path(__file__).resolve().parents[1]
r=root/'resultados'
p=r/'programa'/'corregido'
def leer(x):return json.loads(x.read_text(encoding='utf-8'))
test=pd.read_csv(r/'entrada/externa.csv')
test=test[(test.nivel=='SKU')&test.evaluable].copy()
test['z']=test.e/test.sigma_error
dev=pd.read_csv(r/'entrada/errores_desarrollo.csv')
lista=[]
for sku,alpha in pd.read_csv(root/'datos/inventario_inicial.csv').set_index('sku').nivel_servicio_objetivo.items():
    train=dev.loc[dev.nodo==sku,'error_estandarizado']
    v=test[test.nodo==sku]
    for a in [alpha-.02,alpha,alpha+.02]:
        a=min(.999,a)
        q=np.quantile(train,a,method='higher')
        n=NormalDist().inv_cdf(a)
        for h,g in [(0,v)]+list(v.groupby('h')):
            lista.append(dict(sku=sku,h=h,objetivo=a,base=a==alpha,N=len(g),media=g.z.mean(),asimetria=g.z.skew(),q=q,z=n,
                               empirica=(g.z<=q).mean(),normal=(g.z<=n).mean(),
                               c80=g.y.between(g.lo80,g.hi80).mean(),c95=g.y.between(g.lo95,g.hi95).mean()))
cal=pd.DataFrame(lista)
cal.to_csv(r/'calibracion.csv',index=False)
print(cal[cal.base&(cal.h==0)].round(4).to_string(index=False))
data=[]
for f in sorted((r/'plan').glob('*/registro.json')):
    reg=leer(f);sku=pd.read_csv(f.parent/'plan_sku.csv')
    reg.update(caso=f.parent.name,SS_medio_semanal=sku.stock_seguridad_cajas.sum()/13)
    data.append(reg)
pd.DataFrame(data).to_csv(r/'resumen.csv',index=False)
b=pd.read_csv(r/'programa/base/brecha.csv').delta_CLP.sum()
a,c=[leer(r/'plan'/name/'registro.json') for name in ('base','corregido')]
log={'desviacion_preparacion':b}
for k in ('costo_operativo_clp','valor_objetivo_clp'):
    log[k]={'diferencia_bruta':a[k]-c[k],'diferencia_neta':a[k]+b-c[k]}
(r/'puente_economico.json').write_text(json.dumps(log,indent=2))
def gantt(folder):
    g=pd.read_csv(p/folder/'operaciones.csv')
    col={'CIT':'#00797F','FUN':'#553C78','NEC':'#285079','CIP':'#F29338','formato':'#849CAC'}
    fig,ax=plt.subplots(figsize=(15,3.8))
    for day,label in enumerate(['Lunes 14','Martes 15','Miércoles 16','Jueves 17','Viernes 18']):
        start=day*14
        ax.text(start+6.5,2.88,label,fontsize=15,weight='bold',ha='center',color='#0E293F')
        for hour in (6,12,18):
            x=start+hour-6
            ax.axvline(x,color='#DFE8EB',lw=1,zorder=0)
            ax.text(x,-.82,str(hour).zfill(2),ha='center',fontsize=11,color='#416078')
        ax.axvspan(start+13,start+14,color='#F0F5F6',zorder=0)
    for t in g.itertuples():
        y={'MEZCLA':2,'L1':1,'L2':0}[t.recurso]
        x=int(t.inicio_h//24)*14+t.inicio_h%24-6
        key=t.tipo if t.tipo in col else t.lote[:3]
        ax.barh(y,t.duracion,left=x,height=.69,color=col[key],edgecolor='white',linewidth=.65)
        if t.duracion>=1.95:
            label=key if key in ('CIP','formato') or len(t.lote)==3 else t.lote[0]+t.lote[5:]
            ax.text(x+t.duracion/2,y,label,ha='center',va='center',color='white' if key!='CIP' else '#142B3D',fontsize=10.5,weight='bold')
    ax.axvline(31,color='#D93F37',lw=2,ls='--',ymin=.15,ymax=.86)
    ax.set(xlim=(-.8,70),ylim=(-1,3.26),xticks=[],yticks=[2,1,0],yticklabels=['Mezcla','L1','L2'])
    ax.tick_params(length=0,labelsize=15,labelcolor='#0E293F')
    for sp in ax.spines.values():sp.set_visible(False)
    ax.legend(handles=[Patch(color=v,label=label) for v,label in zip(col.values(),['Cítricos','Berries','Néctar','Limpieza CIP','Formato'])]+[plt.Line2D([],[],ls='--',color='#D93F37',label='Miércoles 09:00')],loc='upper center',bbox_to_anchor=(.5,-.015),frameon=False,ncol=6,fontsize=13)
    fig.subplots_adjust(left=.072,right=.997,bottom=.19,top=.97)
    fig.savefig(p/folder/'gantt.png',dpi=175)
    plt.close(fig)
for f in ('exacto','adicional'):gantt(f)
archivos=[*root.glob('datos/*'),*root.glob('historico/*'),*root.glob('src/*.py'),root/'config.json',root/'run.py',root/'requirements.txt',r/'resumen.csv',p/'comparacion.csv',p/'exacto/operaciones.csv']
(r/'huellas.txt').write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+str(f.relative_to(root))+'\n' for f in sorted(archivos) if f.is_file()))
# Alternativa operativa con CIP sin pausas y bolsa semanal de horas.
# La primera limpieza de L1 exige programar este turno antes del lunes.
def continuo(folder):
    path=p/folder
    ops=pd.read_csv(path/'operaciones.csv')
    new=[]
    for res,g in ops.groupby('recurso'):
        dur=g.groupby((g.inicio_h//24).astype(int)).duracion.sum().to_numpy()
        if res=='L1':dur[0]+=1;dur[4]-=1
        if res=='MEZCLA' and folder=='adicional':dur[2]+=.51;dur[4]-=.51
        assert max(dur)<={'MEZCLA':13,'L1':9.6,'L2':12.8}[res]+1e-6
        cum=np.r_[0,dur.cumsum()]
        pos=0
        for (tipo,lote),part in g.groupby(['tipo','lote'],sort=False):
            end=pos+part.duracion.sum();n=0
            for day in range(5):
                a=max(pos,cum[day]);b=min(end,cum[day+1])
                if b-a>1e-7:
                    ini=24*day+6+a-cum[day]
                    new.append(dict(recurso=res,tipo=tipo,lote=lote,inicio_h=ini,fin_h=ini+b-a,duracion=b-a))
                    n+=1
            if tipo=='CIP':assert n==1
            pos=end
    df=pd.DataFrame(new)
    for c in ['inicio','fin']:
        df[c]=(pd.to_datetime(pd.read_csv(root/'datos/capacidad_horizonte.csv').set_index('t').loc[12,'fecha_lunes'])+pd.to_timedelta(df[c+'_h'],unit='h')).dt.round('s')
    df.to_csv(path/'continuo.csv',index=False)
    pedidos=pd.read_csv(p/'exacto/pedidos.csv')
    s=pd.read_csv(r/'plan/corregido/semana12.csv').set_index('sku')
    for o in pedidos.itertuples():
        u=df[(df.lote==o.sku)&(df.tipo=='envasado')]
        acumulado=pedidos[(pedidos.sku==o.sku)&(pedidos.fin_h<=o.fin_h)].cajas.sum()
        tasa=s.loc[o.sku,'tasa_cajas_h']*(1-s.loc[o.sku,'rho'])
        assert ((u.fin_h.clip(upper=o.fin_h)-u.inicio_h).clip(lower=0)).sum()*tasa>=acumulado-1e-5
    return df
def prefijo(df):
    return [(o.recurso,o.tipo,o.lote,round(o.inicio_h,5),round(min(o.fin_h,57),5)) for o in df.itertuples() if o.inicio_h<57]
assert prefijo(continuo('exacto'))==prefijo(continuo('adicional'))
# Reconstrucción del balance afectado por el pedido nuevo.
delta=leer(p/'adicional/costo.json')
s=pd.read_csv(r/'plan/corregido/plan_sku.csv').set_index(['sku','t'])
aj=[]
for i,x12,x13,d in [('CIT-L15',0,delta['cajas_brutas_reponer'],400),('NEC-D15',delta['NEC_adelantadas_brutas'],-delta['NEC_adelantadas_brutas'],0)]:
    inv=s.loc[(i,11),'inventario_cajas']
    for t,dx in [(12,x12),(13,x13)]:
        a=s.loc[(i,t)];x=a.produccion_bruta_cajas+dx
        dem=a.demanda_cajas+(d if t==12 else 0)
        inv+=x*(1-a.rho)-dem
        assert x>=a.lote_minimo_cajas and inv>=0
        aj.append(dict(sku=i,t=t,produccion_bruta=x,demanda=dem,inventario=inv,faltante_SS=max(0,a.stock_seguridad_cajas-inv)))
    assert abs(inv-a.inventario_cajas)<1e-5
pd.DataFrame(aj).to_csv(p/'adicional/balance.csv',index=False)
for escenario_enlace in ('regular','venta'):gantt('../../continuidad/'+escenario_enlace)
