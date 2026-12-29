"""Planificación táctica BdM. Cantidades de producción en cajas brutas esperadas.
Fuentes: Enunciado §7, Unidad4 y scripts docentes CLSP03 y MLCLSP06.
Los supuestos no observados se mantienen en configuración, no se ocultan en CSV.
"""
from pathlib import Path
from statistics import NormalDist
import json, time, hashlib, importlib.metadata
import numpy as np
import pandas as pd
import pulp

ROOT=Path(__file__).resolve().parents[1]

def read_data(cfg):
    raw=ROOT/'datos'; inherited=ROOT/'resultados'/'entrada'
    p=pd.read_csv(raw/'maestro_sku.csv').set_index('sku')
    ini=pd.read_csv(raw/'inventario_inicial.csv').set_index('sku')
    cap=pd.read_csv(raw/'capacidad_horizonte.csv').set_index('t')
    if not ini.lead_time_jarabe_semanas.eq(1).all():
        raise ValueError('El desfase del modelo requiere un lead time de jarabe de una semana.')
    bridge=pd.read_csv(inherited/'traspaso_entrega2.csv')
    if 't' not in bridge:
        if 'h' in bridge: bridge=bridge.rename(columns={'h':'t'})
        elif 'horizonte' in bridge: bridge=bridge.rename(columns={'horizonte':'t'})
    b=bridge.set_index(['sku','t'])
    orders=pd.read_csv(raw/'compromisos_semana_focal.csv').groupby('sku').cantidad_comprometida_cajas.sum()
    matrix=pd.read_csv(raw/'setups_cip.csv')
    I=list(p.index); T=list(range(1,14)); F=sorted(p.familia.unique()); L=['L1','L2']; R=['MEZCLA']+L
    assert len(bridge)==117 and not b.index.duplicated().any()
    assert set(b.index)=={(i,t) for i in I for t in T}
    if set(cap.index)!=set(T):raise ValueError('La capacidad debe cubrir exactamente las 13 semanas oficiales')
    numeric=bridge[['d_hat_cajas','sigma_hat_cajas','rho_linea','rho_linea_conservador','litros_jarabe_extra_por_caja']].to_numpy(float)
    if not np.isfinite(numeric).all():raise ValueError('El traspaso contiene nulos o valores no finitos')
    if (bridge[['d_hat_cajas','sigma_hat_cajas','litros_jarabe_extra_por_caja']]<0).any().any():raise ValueError('Demanda, dispersión y sobrellenado no pueden ser negativos')
    if not ((bridge[['rho_linea','rho_linea_conservador']]>=0)&(bridge[['rho_linea','rho_linea_conservador']]<1)).all().all():raise ValueError('La merma debe ser una fracción entre cero y uno')
    for sku,g in bridge.groupby('sku'):
        if g[['rho_linea','rho_linea_conservador','litros_jarabe_extra_por_caja']].nunique().max()>1:raise ValueError(f'Parámetros de calidad inconsistentes entre semanas de {sku}')
        for row in g.itertuples():
            if pd.Timestamp(row.fecha_lunes)!=pd.Timestamp(cap.loc[row.t,'fecha_lunes']):raise ValueError(f'Fecha de pronóstico y capacidad incompatibles: {sku}, semana {row.t}')
    d={(i,t):float(b.loc[(i,t),'d_hat_cajas']) for i in I for t in T}
    sig={(i,t):float(b.loc[(i,t),'sigma_hat_cajas']) for i in I for t in T}
    # La sigma de E1 conserva su interpretación estadística.
    # El factor unilateral procede solo de errores del desarrollo; es adicional.
    if cfg.get('usar_factor_seguridad', True):
        if 'factor_seguridad_desarrollo' not in b.columns:
            raise ValueError('Falta calibración unilateral de Entrega 1; ejecutar primero el traspaso corregido')
        factor_ss={i:float(b.loc[(i,1),'factor_seguridad_desarrollo']) for i in I}
        if not all(np.isfinite(v) and v>0 for v in factor_ss.values()):
            raise ValueError('Factores de seguridad no positivos o inválidos')
    else:
        factor_ss={i:1.0 for i in I}

    rho={i:float(b.loc[(i,1),'rho_linea_conservador' if cfg['rho_conservadora'] else 'rho_linea']) for i in I}
    extra={i:float(b.loc[(i,1),'litros_jarabe_extra_por_caja']) for i in I}
    a={i:float(p.loc[i,'litros_por_caja'])+extra[i] for i in I}
    level={i:float(np.clip(ini.loc[i,'nivel_servicio_objetivo']+cfg['delta_servicio'],0.5001,0.999)) for i in I}
    if cfg.get('usar_factor_seguridad', True):
        for i in I:
            servicio_referencia=float(b.loc[(i,1),'nivel_servicio_base'])
            servicio_oficial=float(ini.loc[i,'nivel_servicio_objetivo'])
            if abs(servicio_referencia-servicio_oficial)>1e-9:
                raise ValueError(f'Nivel de servicio heredado no coincide con CSV oficial: {i}')
    if cfg.get('piso_sigma_L2',False):
        accumulated=pd.read_csv(inherited/'C5_sigma_error_acumulado_lead_time.csv')
        piso=accumulated[accumulated.L==2].set_index('sku').sigma_error_acumulado.to_dict()
        sig_ss={(i,t):max(sig[i,t],float(piso[i])) for i in I for t in T}
    else: sig_ss=sig
    # Stock de seguridad = z(nivel) × sigma histórica × factor unilateral de desarrollo.
    # No se usan errores de la prueba externa para ajustar esta decisión.
    ss={(i,t):NormalDist().inv_cdf(level[i])*sig_ss[i,t]*factor_ss[i] for i in I for t in T}
    # Reestimar el cuantil por nivel en vez de mantener el multiplicador fijo.
    if cfg.get('metodo','empirico')=='empirico':
        zerr=pd.read_csv(inherited/'errores_desarrollo.csv')
        for i in I:
            q=np.quantile(zerr.loc[zerr.nodo==i,'error_estandarizado'],level[i],method='higher')
            factor_ss[i]=float(q/NormalDist().inv_cdf(level[i]))
            for t in T:
                if cfg['delta_servicio']==0:
                    assert abs(ss[i,t]-q*sig_ss[i,t])<1e-6
                ss[i,t]=float(q*sig_ss[i,t])
    i0={i:float(ini.loc[i,'inventario_inicial_cajas']) for i in I}
    lot={i:float(ini.loc[i,'lote_minimo_cajas']) for i in I}
    fam=p.familia.to_dict(); line=p.linea_envasado.to_dict(); rate=p.tasa_envasado_cajas_h.to_dict()
    cip={f:float(getattr(matrix[(matrix.familia_destino==f)&(matrix.requiere_cip==1)].horas_limpieza_cip,cfg['cip_estadistico'])()) for f in F}
    H={}; E={}; co={}
    for t in T:
        H['MEZCLA',t]=float(cap.loc[t,'horas_mezcla_regular'])*cfg['factor_capacidad_mezcla']
        E['MEZCLA',t]=float(cap.loc[t,'horas_mezcla_extra_max'])*cfg['factor_capacidad_mezcla']
        co['MEZCLA',t]=float(cap.loc[t,'costo_hora_extra_mezcla_clp'])
        for l in L:
            H[l,t]=float(cap.loc[t,f'horas_{l}_regular'])
            E[l,t]=float(cap.loc[t,f'horas_{l}_extra_max']) if l=='L2' or cfg['habilitar_extra_L1'] else 0.0
            co[l,t]=float(cap.loc[t,'costo_hora_extra_L2_clp'])
    # No se vuelve a descontar mantenimiento: ya viene neteado en H.
    M={(i,t):max(0,(H[line[i],t]+E[line[i],t]-cip[fam[i]])*rate[i]) for i in I for t in T}
    j0={f:0.0 for f in F}
    # J0 no depende de la decisión x del solver: es un supuesto fijo exógeno.
    # Se calcula SIEMPRE con nivel de servicio y merma BASE para comparar escenarios.
    base_rho={i:float(b.loc[(i,1),'rho_linea']) for i in I}
    for i in I:
        factor_jarabe_base=float(b.loc[(i,1),'factor_seguridad_desarrollo'])
        base_ss=NormalDist().inv_cdf(float(ini.loc[i,'nivel_servicio_objetivo']))*sig[i,1]*factor_jarabe_base
        need=max(0,(d[i,1]+base_ss-i0[i])/(1-base_rho[i]))
        j0[fam[i]]+=a[i]*(max(lot[i],need) if need>1e-9 else 0)
    factor_jarabe = 0 if cfg['jarabe_inicial_cero'] else cfg.get('factor_jarabe_inicial', 1.0)
    j0={f:litros*factor_jarabe for f,litros in j0.items()}
    terminal={i:ss[i,13]+(cfg['cobertura_terminal_semanas']*max(d[i,t] for t in [10,11,12,13]) if fam[i] in ['CIT','FUN'] else 0) for i in I}
    if not cfg.get('terminal_PT',True):
        terminal={i:0.0 for i in I}
    jar_h=float(np.mean([float(p.loc[i,'costo_inventario_caja_semana_clp'])/float(p.loc[i,'litros_por_caja']) for i in I])) if cfg['costo_jarabe_imputado'] else 0.0
    return dict(matriz=matrix.set_index(['familia_origen','familia_destino']).horas_limpieza_cip.to_dict(),p=p,ini=ini,cap=cap,b=b,I=I,T=T,F=F,L=L,R=R,d=d,sig=sig,factor_ss=factor_ss,rho=rho,a=a,extra=extra,level=level,ss=ss,i0=i0,lot=lot,fam=fam,line=line,rate=rate,cip=cip,H=H,E=E,co=co,M=M,j0=j0,terminal=terminal,orders=orders.to_dict(),jar_h=jar_h)


def build_model(D,cfg,targets=None,stage='cost',max_deviation=None):
    I,T,F,L,R=(D[k] for k in ['I','T','F','L','R'])
    m=pulp.LpProblem('BdM_lot_sizing',pulp.LpMinimize)
    x=pulp.LpVariable.dicts('x',[(i,t) for i in I for t in T],lowBound=0)
    y=pulp.LpVariable.dicts('y',[(i,t) for i in I for t in T],cat='Binary')
    inv=pulp.LpVariable.dicts('I',[(i,t) for i in I for t in T],lowBound=0)
    back=pulp.LpVariable.dicts('B',[(i,t) for i in I for t in T],lowBound=0)
    shortage=pulp.LpVariable.dicts('SS_faltante',[(i,t) for i in I for t in T],lowBound=0)
    positive=pulp.LpVariable.dicts('con_inventario',[(i,t) for i in I for t in T],cat='Binary')
    active=pulp.LpVariable.dicts('A',[(f,l,t) for f in F for l in L for t in T],cat='Binary')
    fmt=pulp.LpVariable.dicts('Z',[(f,t) for f in F for t in T],cat='Binary')
    q=pulp.LpVariable.dicts('Q',[(f,t) for f in F for t in T],lowBound=0)
    j=pulp.LpVariable.dicts('J',[(f,t) for f in F for t in T],lowBound=0)
    w=pulp.LpVariable.dicts('W',[(f,t) for f in F for t in T],cat='Binary')
    ot=pulp.LpVariable.dicts('O',[(r,t) for r in R for t in T],lowBound=0)
    for i in I:
        for t in T:
            prev=(D['i0'][i] if t==1 else inv[i,t-1])-(0 if t==1 else back[i,t-1])
            m+=prev+(1-D['rho'][i])*x[i,t]-D['d'][i,t]==inv[i,t]-back[i,t],f'balance_{i}_{t}'
            m+=back[i,t]<=(0 if t==1 else back[i,t-1])+D['d'][i,t],f'envios_no_negativos_{i}_{t}'
            m+=x[i,t]<=D['M'][i,t]*y[i,t],f'M_{i}_{t}'
            m+=x[i,t]>=D['lot'][i]*y[i,t],f'lote_{i}_{t}'
            # Cotas físicas: existencias <= inicial + producción vendible acumulable;
            # atraso <= toda la demanda llegada. Una sola de I y B puede ser positiva.
            max_inv=D['i0'][i]+sum((1-D['rho'][i])*D['M'][i,k] for k in T if k<=t)
            max_back=sum(D['d'][i,k] for k in T if k<=t)
            m+=inv[i,t]<=max_inv*positive[i,t]
            m+=back[i,t]<=max_back*(1-positive[i,t])
            m+=inv[i,t]+shortage[i,t]>=D['ss'][i,t],f'seguridad_{i}_{t}'
            m+=shortage[i,t]<=D['ss'][i,t]
            if cfg.get('seguridad_estricta',False):m+=shortage[i,t]==0
        m+=inv[i,13]-back[i,13]>=D['terminal'][i],f'terminal_{i}'
        m+=back[i,13]==0,f'atraso_final_{i}'
        m+=(1-D['rho'][i])*x[i,12]>=D['orders'].get(i,0),f'cartera_{i}'
    for f in F:
        for t in T:
            for l in L:
                group=[i for i in I if D['fam'][i]==f and D['line'][i]==l]
                for i in group: m+=y[i,t]<=active[f,l,t]
                m+=active[f,l,t]<=pulp.lpSum(y[i,t] for i in group)
            pair=[i for i in I if D['fam'][i]==f and D['line'][i]=='L2']
            for i in pair: m+=fmt[f,t]<=y[i,t]
            m+=fmt[f,t]>=pulp.lpSum(y[i,t] for i in pair)-1
            arrived=0 if t==1 else q[f,t-1]
            prevj=D['j0'][f] if t==1 else j[f,t-1]
            m+=j[f,t]==prevj+arrived-pulp.lpSum(D['a'][i]*x[i,t] for i in I if D['fam'][i]==f),f'jarabe_{f}_{t}'
            qmax=max(0,(D['H']['MEZCLA',t]+D['E']['MEZCLA',t]-float(D['cap'].loc[t,'cip_mezcla_horas']))*float(D['cap'].loc[t,'tasa_mezcla_L_h']))
            m+=q[f,t]<=qmax*w[f,t],f'M_jarabe_{f}_{t}'
            if cfg.get('jarabe_sin_acopio',False):m+=j[f,t]==0,f'sin_acopio_{f}_{t}'
        if cfg['terminal_jarabe']:
            m+=j[f,13]+q[f,13]>=D['j0'][f],f'pipeline_terminal_{f}'
        else:
            m+=q[f,13]==0,f'sin_mezcla_inutil_{f}'
    # En S12 la cartera obliga a activar los nueve SKU. Reemplazar promedios
    # por las horas y cambios del patrón elegido. Arranque limpio en mezcla.
    cor=cfg.get('correccion')
    if cor:
        primera=pulp.LpVariable('mezcla_en_S12',cat='Binary')
        for f in F: m+=primera>=w[f,12]
        m+=primera<=pulp.lpSum(w[f,12] for f in F)
        # Garantizar las fechas de las órdenes firmes para el patrón del programa.
        # Las aperturas diarias reparten por igual la extensión semanal.
        cartera=pd.read_csv(ROOT/'datos'/'compromisos_semana_focal.csv')
        for r in L:
            seq=cor[r]['secuencia'].split()
            work=pulp.LpAffineExpression()
            ant=None
            for pos,i in enumerate(seq):
                sku=i[:7]
                if ant and ant!=sku:
                    work+=.6 if ant[:3]==sku[:3] else float(D['matriz'][ant[:3],sku[:3]])
                g=cartera[cartera.sku==sku].sort_values(['dia_comprometido','hora_comprometida','orden'])
                cum=0
                if i==sku:
                    for o in g.itertuples():
                        cum+=o.cantidad_comprometida_cajas
                        hasta=work+cum/((1-D['rho'][sku])*D['rate'][sku])
                        dia=o.dia_comprometido
                        n_horas=int(o.hora_comprometida[:2])-6
                        duracion=(D['H'][r,12]+ot[r,12])/5
                        m+=hasta<=dia*duracion,'turno_'+o.orden
                        m+=hasta<=(dia-1)*duracion+n_horas,'plazo_'+o.orden
                if i=='FUN-B15' and 'FUN-B15b' in seq:
                    parcial=cum/(1-D['rho'][sku])
                    m+=x[sku,12]>=parcial+D['lot'][sku]
                    work+=parcial/D['rate'][sku]
                elif i=='FUN-B15b':
                    work+=(x[sku,12]-parcial)/D['rate'][sku]
                else:work+=x[sku,12]/D['rate'][sku]
                ant=sku

    for t in T:
        for r in R:
            m+=ot[r,t]<=D['E'][r,t],f'extra_max_{r}_{t}'
            if r=='MEZCLA':
                load=pulp.lpSum(q[f,t]/float(D['cap'].loc[t,'tasa_mezcla_L_h'])+float(D['cap'].loc[t,'cip_mezcla_horas'])*w[f,t] for f in F)
            else:
                load=pulp.lpSum(x[i,t]/D['rate'][i] for i in I if D['line'][i]==r)+pulp.lpSum(D['cip'][f]*active[f,r,t] for f in F)
                if r=='L2': load+=0.6*pulp.lpSum(fmt[f,t] for f in F)
            if cor and t==12:
                if r=='MEZCLA':load-=float(D['cap'].loc[t,'cip_mezcla_horas'])*primera
                else:load=pulp.lpSum(x[i,t]/D['rate'][i] for i in I if D['line'][i]==r)+cor[r]['cip']+.6*cor[r]['formatos']
            m+=load<=D['H'][r,t]+ot[r,t],f'cap_{r}_{t}'
    parts={
      'produccion_variable':pulp.lpSum(float(D['p'].loc[i,'costo_variable_caja_clp'])*x[i,t] for i in I for t in T),
      'faltante_seguridad_proxy':pulp.lpSum(cfg.get('factor_costo_seguridad',1)*float(D['p'].loc[i,'penalidad_atraso_caja_semana_clp'])*shortage[i,t] for i in I for t in T),
      'inventario_PT':pulp.lpSum(float(D['p'].loc[i,'costo_inventario_caja_semana_clp'])*inv[i,t] for i in I for t in T),
      'atraso':pulp.lpSum(cfg['factor_penalidad']*float(D['p'].loc[i,'penalidad_atraso_caja_semana_clp'])*back[i,t] for i in I for t in T),
      'CIP_envasado':pulp.lpSum(74000*D['cip'][f]*active[f,l,t] for f in F for l in L for t in T),
      'cambio_formato':pulp.lpSum(38000*fmt[f,t] for f in F for t in T),
      'CIP_mezcla':pulp.lpSum(74000*float(D['cap'].loc[t,'cip_mezcla_horas'])*w[f,t] for f in F for t in T),
      'horas_extra':pulp.lpSum(D['co'][r,t]*ot[r,t] for r in R for t in T),
      'inventario_jarabe':pulp.lpSum(D['jar_h']*j[f,t] for f in F for t in T)}
    if cor:
        parts['CIP_mezcla']-=74000*float(D['cap'].loc[12,'cip_mezcla_horas'])*primera
        parts['CIP_envasado']+=74000*(sum(cor[r]['cip'] for r in L)-pulp.lpSum(D['cip'][f]*active[f,l,12] for f in F for l in L))
        parts['cambio_formato']+=38000*(cor['L2']['formatos']-pulp.lpSum(fmt[f,12] for f in F))
    if cfg.get('politica_fija_semanal' ,False):
        rotation=cfg.get('rotacion_campanas',0)
        def calendar(f,t):
            return int(t in [1,12,13] or f!=D['F'][(t+rotation)%3])
        for (i,t),var in y.items():m+=var==calendar(D['fam'][i],t)
        for (f,t),var in w.items():m+=var==(calendar(f,t+1) if t<13 else int(cfg['terminal_jarabe'] and D['j0'][f]>0))
    dev=None
    if targets is not None:
        dev=pulp.LpVariable.dicts('desvio',list(targets),lowBound=0)
        for k,v in targets.items():
            m+=dev[k]>=x[k]-v
            m+=dev[k]>=v-x[k]
        if max_deviation is not None:m+=pulp.lpSum(dev.values())<=max_deviation+1e-4
    m+=pulp.lpSum(dev.values()) if stage=='deviation' else pulp.lpSum(parts.values())
    return m,dict(x=x,y=y,inv=inv,back=back,shortage=shortage,active=active,fmt=fmt,q=q,j=j,w=w,ot=ot,dev=dev),parts


def solve(D,cfg,out,targets=None,stage='cost',max_deviation=None,*,fixed_x=None,warm_start=None):
    out.mkdir(parents=True,exist_ok=True)
    # Evitar interpretar CSV de una corrida antigua si esta termina sin solución.
    # Las salidas históricas se conservan por separado en el paquete del cuaderno.
    for name in ('plan_sku.csv','plan_mezcla.csv','recursos.csv','costos.csv',
                 'semana12.csv','puente_semana12_recursos.csv','puente_semana12_campanas.csv',
                 'parametros_sku.csv','marginales.csv','verificacion.json','incumbente.json','registro.json'):
        p=out/name
        if p.exists(): p.unlink()
    m,v,parts=build_model(D,cfg,targets,stage,max_deviation)
    if fixed_x is not None:
        for (i,t), value in fixed_x.items():
            m += v['x'][i,t] == value, f'referencia_LFL_{i}_{t}'
    m.writeLP(str(out/'modelo.lp'))
    solver=pulp.HiGHS(msg=False,mip_max_nodes=cfg["nodos"],timeLimit=cfg['tiempo_limite_s'],gapRel=cfg['brecha_objetivo'],threads=1,random_seed=cfg['semilla'],output_flag=True,log_to_console=False,log_file=str(out/'solver.log'))
    start=time.perf_counter()
    solver.createAndConfigureSolver(m);solver.buildSolverModel(m)
    if warm_start is not None:
        warm = json.loads(warm_start.read_text())
        variables = m.variables()
        indices = np.array([k for k,var in enumerate(variables) if var.name in warm], dtype=np.int32)
        values = np.array([warm[variables[k].name] for k in indices], dtype=np.float64)
        hs_start = m.solverModel.setSolution(len(indices), indices, values)
        if str(hs_start) != 'HighsStatus.kOk':
            raise RuntimeError(f'HiGHS rechazó la inicialización de {cfg["nombre"]}: {hs_start}')
    if warm_start is None:
        # Sugerencia parcial de las activaciones publicadas, sin fijar las decisiones.
        hist=pd.read_csv(ROOT/'historico'/'plan_sku.csv')
        indices=np.array([v['y'][z.sku,z.t].index for z in hist.itertuples()],dtype=np.int32)
        m.solverModel.setSolution(len(indices),indices,hist.preparar.round().to_numpy(dtype=float))
    m.solverModel.changeObjectiveOffset(float(m.objective.constant))
    solver.callSolver(m)
    # PuLP 3.3 no traduce kSolutionLimit. El estado y la cota se leen de HiGHS.
    sol=m.solverModel.getSolution()
    if sol.value_valid:
        values=sol.col_value
        for var in m.variables():var.varValue=values[var.index]
    seconds=time.perf_counter()-start
    hs=m.solverModel; info=hs.getInfo();status=str(hs.getModelStatus()).split('.')[-1]
    valid=bool(info.primal_solution_status==2)
    # HiGHS devuelve mip_gap infinito cuando el presolve elimina todas las
    # enteras. En un LP óptimo su cota coincide con el objetivo certificado.
    bound=float(info.mip_dual_bound);gap=float(info.mip_gap)
    if status=='kOptimal' and (not np.isfinite(gap) or bound==0):
        bound=float(info.objective_function_value);gap=0.0
    rec=dict(nodos=int(info.mip_node_count),escenario=cfg['nombre'],estado=status,factible=valid,valor_objetivo_clp=(sum(pulp.value(c) for c in parts.values()) if valid else None),objetivo_solver=(float(info.objective_function_value) if valid else None),cota_solver=bound if valid else None,brecha_relativa=gap if valid else None,segundos=seconds,semilla=cfg['semilla'],tiempo_limite_s=cfg['tiempo_limite_s'],brecha_objetivo=cfg['brecha_objetivo'],variables=len(m.variables()),restricciones=len(m.constraints),etapa=stage)
    if warm_start is not None:
        rec['inicio_desde'] = warm_start.parent.name
    if valid:
        val=lambda ob: float(pulp.value(ob))
        if cfg['nombre']=='base':
            (out/'incumbente.json').write_text(json.dumps({var.name:val(var) for var in m.variables()},allow_nan=False))
        rec['desviacion_LFL_cajas']=sum(val(c) for c in v['dev'].values()) if v['dev'] else None
        costs=[dict(partida=k,costo_clp=val(c)) for k,c in parts.items()]
        pd.DataFrame(costs).to_csv(out/'costos.csv',index=False)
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
                if t==12 and cfg.get('correccion'):
                    if r=='MEZCLA': prep=max(0,prep-float(D['cap'].loc[t,'cip_mezcla_horas']))
                    else:
                        c=cfg['correccion'][r]
                        prep=c['cip']+.6*c['formatos']
                extra=val(v['ot'][r,t]);load=prod+prep
                res.append(dict(recurso=r,t=t,horas_produccion=prod,horas_preparacion=prep,horas_carga=load,horas_regular=D['H'][r,t],horas_extra=extra,horas_extra_max=D['E'][r,t],utilizacion_regular=load/D['H'][r,t],utilizacion_disponible=load/(D['H'][r,t]+D['E'][r,t]),holgura_horas=D['H'][r,t]+extra-load,costo_hora_extra=D['co'][r,t]))
        R=pd.DataFrame(res)
        S.to_csv(out/'plan_sku.csv',index=False);Q.to_csv(out/'plan_mezcla.csv',index=False);R.to_csv(out/'recursos.csv',index=False)
        export_week12(S,Q,R,out)
        rec.update(kpis(D,S,Q,R,costs))
    (out/'configuracion.json').write_text(json.dumps(cfg,indent=2,ensure_ascii=False))
    (out/'registro.json').write_text(json.dumps(rec,indent=2,ensure_ascii=False,allow_nan=False))
    return rec


def export_week12(S,Q,R,out):
    foco=12
    sku=S[S.t==foco]
    campanas=Q[Q.t==foco].copy()
    previo=Q[Q.t==foco-1].set_index('familia')
    consumo=(sku.produccion_bruta_cajas*sku.litros_por_caja_bruta).groupby(sku.familia).sum()
    campanas['jarabe_arrastra_semana11_L']=campanas.familia.map(previo.inventario_jarabe_L)
    campanas['jarabe_recibe_mezcla_semana11_L']=campanas.familia.map(previo.produccion_jarabe_L)
    campanas['jarabe_disponible_inicio_semana12_L']=(
        campanas.jarabe_arrastra_semana11_L+campanas.jarabe_recibe_mezcla_semana11_L
    )
    campanas['jarabe_consumido_semana12_L']=campanas.familia.map(consumo)
    sku.to_csv(out/'semana12.csv',index=False)
    R[R.t==foco].to_csv(out/'puente_semana12_recursos.csv',index=False)
    campanas.to_csv(out/'puente_semana12_campanas.csv',index=False)


def kpis(D,S,Q,R,costs):
    # Cada demanda atrasada se contabiliza solo la semana de su aparición;
    # B es una existencia y sum(B) es caja-semana, no número de faltantes.
    late=0.0;shipped=0.0
    for i,g in S.groupby('sku',sort=False):
        oldB=0
        for row in g.sort_values('t').itertuples():
            ship=row.demanda_cajas+oldB-row.atraso_cajas
            served_new=min(row.demanda_cajas,max(0,ship-oldB))
            late+=row.demanda_cajas-served_new;shipped+=ship;oldB=row.atraso_cajas
    stock=S.inventario_cajas.sum()/13
    total=sum(c['costo_clp'] for c in costs)
    cv=next(c['costo_clp'] for c in costs if c['partida']=='produccion_variable')
    return dict(faltante_seguridad_caja_semanas=float(S.faltante_seguridad_cajas.sum()),cumplimiento_seguridad_fraccion=float((S.inventario_cajas+1e-5>=S.stock_seguridad_cajas).mean()),costo_operativo_clp=total-next(c["costo_clp"] for c in costs if c["partida"]=="faltante_seguridad_proxy"),costo_total_clp=total,costo_gestion_clp=total-cv,inventario_medio_cajas=stock,inventario_final_cajas=float(S[S.t==13].inventario_cajas.sum()),atraso_caja_semanas=float(S.atraso_cajas.sum()),atraso_max_cajas=float(S.groupby('t').atraso_cajas.sum().max()),atraso_final_cajas=float(S[S.t==13].atraso_cajas.sum()),demanda_total_cajas=float(S.demanda_cajas.sum()),produccion_bruta_cajas=float(S.produccion_bruta_cajas.sum()),produccion_vendible_cajas=float(S.produccion_vendible_cajas.sum()),demanda_entregada_en_semana_cajas=float(S.demanda_cajas.sum()-late),fill_rate_semanal_FIFO=float(1-late/S.demanda_cajas.sum()),semanas_sin_atraso=float((S.groupby('t').atraso_cajas.sum()<1e-5).mean()),rotacion_horizonte_veces=shipped/stock,horas_extra_total=float(R.horas_extra.sum()),horas_extra_mezcla=float(R[R.recurso=='MEZCLA'].horas_extra.sum()),horas_extra_L2=float(R[R.recurso=='L2'].horas_extra.sum()),horas_extra_L1=float(R[R.recurso=='L1'].horas_extra.sum()),inventario_jarabe_medio_L=float(Q.inventario_jarabe_L.sum()/13),inventario_jarabe_max_L=float(Q.groupby('t').inventario_jarabe_L.sum().max()),jarabe_inicial_L=float(sum(D['j0'].values())),pipeline_final_L=float(Q[Q.t==13].produccion_jarabe_L.sum()),inventario_jarabe_final_L=float(Q[Q.t==13].inventario_jarabe_L.sum()),preparaciones_sku=float(S.preparar.sum()))


def lfl_targets(D):
    target={};inv=dict(D['i0'])
    for t in D['T']:
        for i in D['I']:
            need=D['d'][i,t]+D['ss'][i,t]-inv[i]
            if t==13:need=max(need,D['d'][i,t]+D['terminal'][i]-inv[i])
            gross=max(D['lot'][i],need/(1-D['rho'][i])) if need>1e-8 else 0.0
            if t==12 and D['orders'].get(i,0)>0:
                gross=max(gross,D['orders'][i]/(1-D['rho'][i]),D['lot'][i])
            target[i,t]=gross;inv[i]+=gross*(1-D['rho'][i])-D['d'][i,t]
    return target


def export_params(D,out):
    rows=[]
    for i in D['I']:
        rows.append(dict(sku=i,familia=D['fam'][i],linea=D['line'][i],rho=D['rho'][i],rendimiento=1-D['rho'][i],litros_nominales_caja=float(D['p'].loc[i,'litros_por_caja']),litros_extra_caja=D['extra'][i],litros_totales_caja_bruta=D['a'][i],inventario_inicial_cajas=D['i0'][i],jarabe_inicial_familia_L=D['j0'][D['fam'][i]],nivel_servicio=D['level'][i],z=NormalDist().inv_cdf(D['level'][i]),factor_seguridad_desarrollo=D['factor_ss'][i],stock_seguridad_semana1=D['ss'][i,1],stock_seguridad_semana13=D['ss'][i,13],terminal_min_cajas=D['terminal'][i],horas_CIP_familia=D['cip'][D['fam'][i]],costo_jarabe_L_semana=D['jar_h']))
    pd.DataFrame(rows).to_csv(out/'parametros_sku.csv',index=False)
    # Una caja vendible de la semana focal: mezcla en t=11 y envasado en t=12.
    rows=[]
    mix_t, pack_t = 11, 12
    for i in D['I']:
        eta=1-D['rho'][i]
        line=D['line'][i]
        mix_h=D['a'][i]/eta/float(D['cap'].loc[mix_t,'tasa_mezcla_L_h'])
        pack_h=1/eta/D['rate'][i]
        otmix=D['co']['MEZCLA',mix_t]*mix_h
        otpack=D['co'][line,pack_t]*pack_h if D['E'][line,pack_t]>0 else np.nan
        hold=float(D['p'].loc[i,'costo_inventario_caja_semana_clp'])
        late=float(D['p'].loc[i,'penalidad_atraso_caja_semana_clp'])
        rows.append(dict(sku=i, semana_envasado=pack_t, semana_mezcla=mix_t,
            horas_mezcla_por_caja_vendible=mix_h, horas_linea_por_caja_vendible=pack_h,
            costo_OT_mezcla_caja=otmix, costo_OT_linea_caja=otpack,
            costo_inventario_una_semana=hold, costo_atraso_una_semana=late,
            semanas_inventario_equivalentes_OT_mezcla=otmix/hold))
    pd.DataFrame(rows).to_csv(out/'marginales.csv',index=False)
