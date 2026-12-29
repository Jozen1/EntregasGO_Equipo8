"""Verificación de candidatos y reprogramación a partir del estado observado."""
from ensayo import dividir
from programa import *
from control import validar
import shutil
def guardar(folder,dest,D,winners,urg=False):
    dest.mkdir(exist_ok=True,parents=True)
    rows=[];orders=[]
    for r,w in winners.items():
        row,ops,ordr,_=evalua(D,r,w['secuencia'].split(),w['turno'],True)
        assert row['factible']
        rows.extend(ops);orders.extend(ordr)
    pd.DataFrame(rows).to_csv(dest/'operaciones.csv',index=False)
    pd.DataFrame(orders).sort_values('orden').to_csv(dest/'pedidos.csv',index=False)
    pd.DataFrame(winners.values()).to_csv(dest/'secuencia.csv',index=False)
    validar(dest,folder,winners,urg)
def evaluar_plan(folder,nombre):
    dest=RES/nombre;dest.mkdir(parents=True,exist_ok=True)
    unida=datos(folder);D=dividir(unida)
    data=[];met=[];activos={}
    for tipo in ['Sin_dividir','EDD','WSPT','Campañas','exacto']:
        caso=unida if tipo=='Sin_dividir' else D
        winners={}
        for r in P:
            if tipo in ('exacto','Sin_dividir') or r=='MEZCLA':
                w,rows=mejor(caso,r)
                if tipo=='exacto':
                    pd.DataFrame(rows).to_csv(dest/('factibles_'+r+'.csv'),index=False)
            else:
                w=evalua(caso,r,reglas(caso,r)[tipo])[0]
            winners[r]=w;data.append(dict(metodo=tipo,**w))
        ok=all(z['factible'] for z in winners.values())
        if ok:guardar(folder,dest/tipo,caso,winners)
        tot={k:sum(z[k] for z in winners.values()) for k in ['prep','extra','wT','atrasadas','multa','costo']}
        met.append(dict(metodo=tipo,factible=ok,Cmax=max(z['Cmax'] for z in winners.values()),**tot))
        if tipo=='exacto':activos=winners
    pd.DataFrame(data).to_csv(dest/'reglas_recursos.csv',index=False)
    pd.DataFrame(met).to_csv(dest/'comparacion.csv',index=False)
    presupuesto=pd.read_csv(folder/'puente_semana12_recursos.csv').set_index('recurso')
    brecha=[]
    for r,w in activos.items():
        b=presupuesto.loc[r]
        nf=3 if r=='L2' else 0
        c0=(b.horas_preparacion-.6*nf)*74000+nf*38000+b.horas_extra*tarifa[r]
        brecha.append(dict(recurso=r,estimado=b.horas_preparacion,real=w['prep'],delta_h=w['prep']-b.horas_preparacion,
                           costo_estimado=c0,costo_programado=w['costo'],delta_CLP=w['costo']-c0))
    pd.DataFrame(brecha).to_csv(dest/'brecha.csv',index=False)
    return D,activos

def urgencia(D,winners,folder):
    # Escenario de compromiso incluido en la venta pronosticada. La disponibilidad se
    # calcula al corte, sin anticipar otras salidas que no tienen fecha en los datos.
    s,c,p,orders,rates=D
    i='CIT-L15';cantidad=400
    dest=RES/folder.name
    ordenes={k:list(v) for k,v in orders.items()}
    ordenes[i].append((110,'URG',cantidad,5,130000))
    assert s.loc[i,'produccion_vendible_cajas']>=sum(o[2] for o in ordenes[i])
    DU=(s,c,p,ordenes,rates)
    prefijos={};nuevos={};exploradas={}
    for r,w in winners.items():
        sec=w['secuencia'].split()
        ini=evalua(D,r,sec,w['turno'])[3]
        prefijos[r]=[k for k in sec if ini[k]<corte-EPS]
        # Los inicios de preparación ya comprometen la operación siguiente.
        nuevos[r],alts=mejor(DU,r,prefijos[r],w['turno'])
        exploradas[r]=len(alts)
    guardar(folder,dest/'urgencia',DU,nuevos,True)
    orig=pd.read_csv(dest/'exacto'/'pedidos.csv')
    seg=pd.read_csv(dest/'urgencia'/'pedidos.csv')
    tabla=orig[['orden','fin','fin_h']].merge(seg[['orden','fin','fin_h']],on='orden',suffixes=('_base','_nuevo'))
    tabla['cambio_h']=tabla.fin_h_nuevo-tabla.fin_h_base
    tabla.to_csv(dest/'desplazamientos.csv',index=False)
    o=pd.read_csv(dest/'exacto'/'operaciones.csv')
    u=o[(o.lote==i)&(o.tipo=='envasado')]
    producido=(u.fin_h.clip(upper=corte)-u.inicio_h).clip(lower=0).sum()*rates[i]
    libre=producido-sum(o[2] for o in orders[i])
    assert libre>=cantidad
    rec=dict(prefijo=prefijos,alternativas_factibles=exploradas,disponible_no_firme=libre,
             saldo=libre-cantidad,movidas=int((tabla.cambio_h.abs()>EPS).sum()),
             costo_interrupcion=sum(z['costo'] for z in nuevos.values())-sum(z['costo'] for z in winners.values()))
    (dest/'urgencia'/'estado.json').write_text(json.dumps(rec,indent=2))
    return rec
def incremental(folder):
    # Variante más exigente: demanda NUEVA. Reponer en S13, adelantando parte de
    # NEC-D15 a la cola de la campaña en curso en S12. Mismo plan hasta el miércoles 09.
    dest=RES/folder.name;src=dest/'exacto';d=dest/'adicional';d.mkdir(exist_ok=True)
    S=pd.read_csv(folder/'plan_sku.csv').set_index(['sku','t'])
    Q=pd.read_csv(folder/'plan_mezcla.csv').set_index(['familia','t'])
    R=pd.read_csv(folder/'recursos.csv').set_index(['recurso','t'])
    i='CIT-L15';k='NEC-D15'
    cajas=400.;x=cajas/(1-S.loc[(i,12),'rho']);litros=x*S.loc[(i,12),'litros_por_caja_bruta']
    tasa=S.loc[(i,12),'tasa_cajas_h']; t13=R.loc[('L2',13)]
    hueco=t13.horas_regular+t13.horas_extra_max-t13.horas_carga
    adelanto=max(0,x/tasa-hueco)
    y=adelanto*S.loc[(k,12),'tasa_cajas_h']
    yn=y*(1-S.loc[(k,12),'rho'])
    assert S.loc[(k,13),'produccion_bruta_cajas']-y>=S.loc[(k,13),'lote_minimo_cajas']
    assert S.loc[(i,13),'produccion_bruta_cajas']>0
    assert Q.loc[('NEC',12),'inventario_jarabe_L']>=S.loc[(k,12),'litros_por_caja_bruta']*y
    assert S.loc[(i,12),'inventario_cajas']>=cajas
    # Ampliar la mezcla en ejecución sin cambiar el pasado. Solo se alarga el viernes.
    base=pd.read_csv(src/'operaciones.csv')
    mezcla=litros/CAP.tasa_mezcla_L_h
    ext={'MEZCLA':mezcla,'L2':adelanto,'L1':0.}
    nuevo=[]
    for r,g in base.groupby('recurso'):
        dur=g.turno_h.iloc[0]
        assert dur+ext[r]<= (P[r]+E[r])/5+EPS
        total=0
        for (tipo,lote),part in g.groupby(['tipo','lote'],sort=False):
            inicio=total
            mas=ext[r] if (lote,tipo) in [(k,'envasado'),('CIT','mezcla')] else 0.
            if mas:assert part.fin_h.max()>corte
            total+=part.duracion.sum()+mas
            for a in range(5):
                lo=max(inicio,a*dur);hi=min(total,(a+1)*dur+(ext[r] if a==4 else 0.))
                if hi-lo>EPS:
                    h=a*24+6+lo-a*dur;fin=h+hi-lo
                    nuevo.append(dict(recurso=r,lote=lote,tipo=tipo,inicio_h=h,fin_h=fin,inicio=fecha(h),fin=fecha(fin),duracion=hi-lo))
    nn=pd.DataFrame(nuevo)
    for r,g in nn.groupby('recurso'):
        old=base[base.recurso==r]
        for h in [old,g]:
            assert (h.inicio_h.values[1:]>=h.fin_h.values[:-1]-EPS).all()
        def prefix(h):
            z=h[h.inicio_h<corte].copy()
            return [(t.tipo,t.lote,round(t.inicio_h,6),round(min(corte,t.fin_h),6)) for t in z.itertuples()]
        assert prefix(g)==prefix(old)
        assert abs(g.duracion.sum()-old.duracion.sum()-ext[r])<EPS
    # Las campañas largas quedan al final: comprobar por volúmenes cada pedido original.
    for pedido in pd.read_csv(src/'pedidos.csv').itertuples():
        z=nn[(nn.lote==pedido.sku)&(nn.tipo=='envasado')]
        pro=((z.fin_h.clip(upper=pedido.fin_h)-z.inicio_h).clip(lower=0).sum()
             *S.loc[(pedido.sku,12),'tasa_cajas_h']*(1-S.loc[(pedido.sku,12),'rho']))
        entreg=pd.read_csv(src/'pedidos.csv')
        assert pro+EPS>=entreg[(entreg.sku==pedido.sku)&(entreg.fin_h<=pedido.fin_h+EPS)].cajas.sum()
    nn.to_csv(d/'operaciones.csv',index=False)
    rec=dict(cajas_brutas_reponer=x,litros=litros,mezcla_adicional_h=mezcla,L2_adelanto_h=adelanto,
             NEC_adelantadas_brutas=y,NEC_adelantadas_netas=yn,extra_L2_S13=hueco,
             inventario_CIT_final12=S.loc[(i,12),'inventario_cajas']-cajas,
             variable=x*M.loc[i,'costo_variable_caja_clp'],extra_mezcla=mezcla*tarifa['MEZCLA'],
             extra_envasado=x/tasa*tarifa['L2'],inventario=(yn-cajas)*95,penalizacion_referencial=cajas*1400)
    rec['incremento_operativo']=sum(rec[a] for a in ['variable','extra_mezcla','extra_envasado','inventario'])
    rec['incremento_objetivo']=rec['incremento_operativo']+rec['penalizacion_referencial']
    (d/'costo.json').write_text(json.dumps(rec,indent=2))
    return rec
def programas():
    for name,folder in [('historico',ROOT/'historico'),('base',out/'base'),('corregido',out/'corregido')]:
        D,w=evaluar_plan(folder,name)
        print(name,urgencia(D,w,folder))
    print(incremental(out/'corregido'))
if __name__=='__main__':programas()
