"""Referencia autónoma de campañas por cobertura y nivelación. No usa solver."""
from modelo import read_data,kpis,export_week12
from plan import out,cfg
from verificar import verificar
import numpy as np, pandas as pd, json

def propuesta(D,horizonte):
    I,T,F,L=(D[k] for k in ('I','T','F','L'))
    eta={i:1-D['rho'][i] for i in I}
    x={(i,t):0. for i in I for t in T}
    resto={}
    for i in I:
        req=(D['d'][i,1]+D['ss'][i,1]-D['i0'][i])/eta[i]
        x[i,1]=max(D['lot'][i],req) if req>0 else 0
        resto[i]=(sum(D['d'][i,t] for t in T)+D['terminal'][i]-D['i0'][i])/eta[i]-x[i,1]
    # Distribución proporcional a horas netas de L2, respetando cartera y mínimos.
    h={t:D['H']['L2',t]+D['E']['L2',t]-sum(D['cip'].values())-1.8 for t in T[1:]}
    for i in I:
        if D['line'][i]=='L2':
            for t in h:
                x[i,t]=max(D['lot'][i],resto[i]*h[t]/sum(h.values()),D['orders'][i]/eta[i] if t==12 else 0)
        else:
            x[i,12]=max(D['lot'][i],D['orders'][i]/eta[i])
            resto[i]-=x[i,12]
    # L1 saturada: agrupar por SKU. Priorizar el producto con menos cobertura
    # prospectiva y llenar la capacidad neta, dejando mínimos para el saldo.
    A=[i for i in I if D['line'][i]=='L1']
    for t in [*range(2,12),13,12]:
        horas=D['H']['L1',t]-(sum(D['cip'].values())+sum(x[i,12]/D['rate'][i] for i in A) if t==12 else 0.)
        def cobertura(i):
            saldo=D['i0'][i]+sum(eta[i]*x[i,k]-D['d'][i,k] for k in T if k<t)
            proy=sum(D['d'][i,k] for k in range(t,min(14,t+horizonte)))
            return (saldo-D['ss'][i,t])/proy
        for i in sorted(A,key=cobertura):
            if resto[i]<1e-6:continue
            setup=0 if t==12 else D['cip'][D['fam'][i]]
            cap=(horas-setup)*D['rate'][i]
            if cap<1e-6 or (cap<D['lot'][i] and t!=12):continue
            u=min(resto[i],cap)
            if t!=12:u=max(u,D['lot'][i])
            x[i,t]+=u; resto[i]-=u; horas-=u/D['rate'][i]+setup
    if max(resto[i] for i in A)>1e-5:raise ValueError(str(resto))
    # Mezcla justo la semana anterior. Anticipar al período precedente
    # si la capacidad neta de limpieza de las tres familias no basta.
    q={(f,t):sum(D['a'][i]*x[i,t+1] for i in I if D['fam'][i]==f) if t<13 else D['j0'][f] for f in F for t in T}
    for t in reversed(T):
        cap=(D['H']['MEZCLA',t]+D['E']['MEZCLA',t]-len(F)*D['cap'].loc[t,'cip_mezcla_horas'])*D['cap'].loc[t,'tasa_mezcla_L_h']
        exceso=max(0,sum(q[f,t] for f in F)-cap)
        for f in sorted(F,key=lambda f:-q[f,t]):
            if exceso<1e-8:break
            if t==1:raise ValueError('Insuficiente capacidad de mezcla')
            u=min(exceso,q[f,t]);q[f,t]-=u;q[f,t-1]+=u;exceso-=u
    return x,q

def evaluar(D,x,q):
    I,T,F,L=(D[k] for k in ('I','T','F','L'))
    v=dict(x=x,q=q,y={k:int(a>1e-6) for k,a in x.items()},w={k:int(a>1e-6) for k,a in q.items()})
    for name in ['inv','back','shortage','j','active','fmt','ot']:v[name]={}
    for i in I:
        net=D['i0'][i]
        for t in T:
            net+=(1-D['rho'][i])*x[i,t]-D['d'][i,t]
            v['inv'][i,t]=max(net,0);v['back'][i,t]=max(-net,0)
            v['shortage'][i,t]=max(0,D['ss'][i,t]-v['inv'][i,t])
    for f in F:
        j=D['j0'][f]
        for t in T:
            j+=q.get((f,t-1),0)-sum(D['a'][i]*x[i,t] for i in I if D['fam'][i]==f)
            v['j'][f,t]=j
            for r in L:
                act=sum(v['y'][i,t] for i in I if D['fam'][i]==f and D['line'][i]==r)
                v['active'][f,r,t]=min(1,act)
                if r=='L2':v['fmt'][f,t]=int(act==2)
    val=float
    sku=[];mix=[];res=[]
    for i in D['I']:
        for t in D['T']:
            sku.append(dict(sku=i,t=t,fecha_lunes=str(D['cap'].loc[t,'fecha_lunes']),familia=D['fam'][i],linea=D['line'][i],demanda_cajas=D['d'][i,t],sigma_cajas=D['sig'][i,t],nivel_servicio_objetivo=D['level'][i],factor_seguridad_desarrollo=D['factor_ss'][i],stock_seguridad_cajas=D['ss'][i,t],faltante_seguridad_cajas=val(v['shortage'][i,t]),produccion_bruta_cajas=val(v['x'][i,t]),produccion_vendible_cajas=(1-D['rho'][i])*val(v['x'][i,t]),preparar=val(v['y'][i,t]),inventario_cajas=val(v['inv'][i,t]),atraso_cajas=val(v['back'][i,t]),M_cajas=D['M'][i,t],lote_minimo_cajas=D['lot'][i],rho=D['rho'][i],litros_por_caja_bruta=D['a'][i],tasa_cajas_h=D['rate'][i],inventario_inicial_cajas=D['i0'][i],terminal_min_cajas=D['terminal'][i],cartera_min_cajas=D['orders'].get(i,0)))
    for f in D['F']:
        for t in D['T']:
            mix.append(dict(familia=f,t=t,produccion_jarabe_L=val(v['q'][f,t]),inventario_jarabe_L=val(v['j'][f,t]),activar_mezcla=val(v['w'][f,t]),jarabe_inicial_L=D['j0'][f],activar_L1=val(v['active'][f,'L1',t]),activar_L2=val(v['active'][f,'L2',t]),ambos_formatos_L2=val(v['fmt'][f,t]),horas_CIP_por_activacion=D['cip'][f]))
    S=pd.DataFrame(sku);Q=pd.DataFrame(mix)
    for t in D['T']:
        for r in D['R']:
            if r=='MEZCLA':
                prod=Q[Q.t==t].produccion_jarabe_L.sum()/float(D['cap'].loc[t,'tasa_mezcla_L_h'])
                prep=Q[Q.t==t].activar_mezcla.sum()*float(D['cap'].loc[t,'cip_mezcla_horas'])
            else:
                st=S[(S.t==t)&(S.linea==r)];prod=(st.produccion_bruta_cajas/st.tasa_cajas_h).sum()
                qt=Q[Q.t==t];prep=(qt[f'activar_{r}']*qt.horas_CIP_por_activacion).sum()
                if r=='L2':prep+=0.6*qt.ambos_formatos_L2.sum()
            extra=max(0,prod+prep-D["H"][r,t]);load=prod+prep
            res.append(dict(recurso=r,t=t,horas_produccion=prod,horas_preparacion=prep,horas_carga=load,horas_regular=D['H'][r,t],horas_extra=extra,horas_extra_max=D['E'][r,t],utilizacion_regular=load/D['H'][r,t],utilizacion_disponible=load/(D['H'][r,t]+D['E'][r,t]),holgura_horas=D['H'][r,t]+extra-load,costo_hora_extra=D['co'][r,t]))
    R=pd.DataFrame(res)
    if R.holgura_horas.min()<-1e-6 or (R.horas_extra>R.horas_extra_max+1e-6).any():raise ValueError('Capacidad')
    parts=dict(produccion_variable=sum(D['p'].loc[i,'costo_variable_caja_clp']*x[i,t] for i,t in x),
        faltante_seguridad_proxy=1400*S.faltante_seguridad_cajas.sum(),inventario_PT=95*S.inventario_cajas.sum(),
        atraso=1400*S.atraso_cajas.sum(),CIP_envasado=74000*sum(D['cip'][f]*a for (f,l,t),a in v['active'].items()),
        cambio_formato=38000*sum(v['fmt'].values()),CIP_mezcla=74000*sum(D['cap'].loc[t,'cip_mezcla_horas']*a for (f,t),a in v['w'].items()),
        horas_extra=(R.horas_extra*R.costo_hora_extra).sum(),inventario_jarabe=0.)
    return S,Q,R,parts

def referencia():
    D=read_data(cfg);planes=[]
    for h in range(1,14):
        try:S,Q,R,p=evaluar(D,*propuesta(D,h))
        except ValueError as e:
            print(h,e);continue
        planes.append((sum(p.values()),h,S,Q,R,p))
    costo,h,S,Q,R,p=min(planes,key=lambda a:a[0])
    folder=out/'referencia';folder.mkdir(parents=True,exist_ok=True)
    costos=[dict(partida=k,costo_clp=v) for k,v in p.items()]
    for n,f in [('plan_sku',S),('recursos',R),('plan_mezcla',Q),('costos',pd.DataFrame(costos))]:
        f.to_csv(folder/(n+'.csv'),index=False)
    export_week12(S,Q,R,folder)
    rec=dict(escenario='referencia',etapa='regla',valor_objetivo_clp=costo,ventana=h,**kpis(D,S,Q,R,costos))
    (folder/'registro.json').write_text(json.dumps(rec,indent=2))
    verificar(D,cfg,folder)
    print(costo,h)
if __name__=='__main__':referencia()
