"""Verificador aritmético independiente. No consulta restricciones ni estado del solver.
Si cualquiera de los contratos físicos/económicos falla, la ejecución termina.
"""
from pathlib import Path
import json
import numpy as np
import pandas as pd

def verificar(D,cfg,out,*,fixed_x=None):
    S=pd.read_csv(out/'plan_sku.csv');Q=pd.read_csv(out/'plan_mezcla.csv');R=pd.read_csv(out/'recursos.csv');C=pd.read_csv(out/'costos.csv')
    sk=S.set_index(['sku','t']);mq=Q.set_index(['familia','t']);tol=0.003
    checks=[]
    def ok(name,good,detail=None):
        checks.append(dict(control=name,cumple=bool(good),detalle=detail))
        if not good:raise AssertionError(f'{name}: {detail}')
    ok('malla_117_filas',len(S)==117 and not sk.index.duplicated().any())
    ok('malla_PT_claves',set(sk.index)=={(i,t) for i in D['I'] for t in D['T']})
    ok('malla_jarabe_39',len(Q)==39 and not mq.index.duplicated().any() and set(mq.index)=={(f,t) for f in D['F'] for t in D['T']})
    ok('malla_recursos_39',len(R)==39 and not R.set_index(['recurso','t']).index.duplicated().any() and set(R.set_index(['recurso','t']).index)=={(r,t) for r in D['R'] for t in D['T']})
    for col in ['produccion_bruta_cajas','inventario_cajas','atraso_cajas','faltante_seguridad_cajas']:
        ok('no_negativo_'+col,S[col].min()>=-tol,float(S[col].min()))
    for frame, columns in [(S,['preparar']), (Q,['activar_mezcla','activar_L1','activar_L2','ambos_formatos_L2'])]:
        for column in columns:
            values=frame[column]
            ok('binaria_'+column, np.max(np.minimum(abs(values),abs(values-1)))<1e-5)
    errbal=[];errjar=[]
    for i in D['I']:
        prev=D['i0'][i];prevB=0
        for t in D['T']:
            s=sk.loc[i,t];x=s.produccion_bruta_cajas
            errbal.append(abs(prev+(1-D['rho'][i])*x-D['d'][i,t]-s.inventario_cajas+s.atraso_cajas))
            prev=s.inventario_cajas-s.atraso_cajas
            ok(f'envios_no_negativos_{i}_{t}',D['d'][i,t]+prevB-s.atraso_cajas>=-tol)
            prevB=s.atraso_cajas
            ok(f'herencia_demanda_{i}_{t}',abs(s.demanda_cajas-D['d'][i,t])<1e-8)
            ok(f'herencia_rho_{i}_{t}',abs(s.rho-D['rho'][i])<1e-10)
            ok(f'herencia_sigma_{i}_{t}',abs(s.sigma_cajas-D['sig'][i,t])<1e-8)
            ok(f'herencia_servicio_{i}_{t}',abs(s.nivel_servicio_objetivo-D['level'][i])<1e-10)
            ok(f'exportacion_SS_{i}_{t}',abs(s.stock_seguridad_cajas-D['ss'][i,t])<1e-8)
            ok(f'exportacion_vendible_{i}_{t}',abs(s.produccion_vendible_cajas-(1-D['rho'][i])*x)<1e-7)
            ok(f'exportacion_M_{i}_{t}',abs(s.M_cajas-D['M'][i,t])<1e-7)
            ok(f'exportacion_lote_{i}_{t}',abs(s.lote_minimo_cajas-D['lot'][i])<1e-8)
            ok(f'exportacion_terminal_{i}_{t}',abs(s.terminal_min_cajas-D['terminal'][i])<1e-7)
            ok(f'exportacion_tasa_{i}_{t}',abs(s.tasa_cajas_h-D['rate'][i])<1e-8)
            ok(f'exportacion_inicial_{i}_{t}',abs(s.inventario_inicial_cajas-D['i0'][i])<1e-8)
            ok(f'exportacion_cartera_{i}_{t}',abs(s.cartera_min_cajas-D['orders'].get(i,0))<1e-8)
            ok(f'exportacion_familia_linea_{i}_{t}',s.familia==D['fam'][i] and s.linea==D['line'][i])
            if cfg.get('politica_fija_semanal',False):
                rot=cfg.get('rotacion_campanas',0)
                expected=int(t in [1,12,13] or D['fam'][i]!=D['F'][(t+rot)%3])
                ok(f'calendario_campana_{i}_{t}',abs(s.preparar-expected)<tol)
            ok(f'herencia_litros_{i}_{t}',abs(s.litros_por_caja_bruta-D['a'][i])<1e-10)
            ok(f'enlace_M_{i}_{t}',x<=D['M'][i,t]*s.preparar+tol)
            ok(f'lote_minimo_{i}_{t}',x+tol>=D['lot'][i]*s.preparar)
            ok(f'reserva_SS_{i}_{t}',s.inventario_cajas+s.faltante_seguridad_cajas+tol>=D['ss'][i,t])
            ok(f'exclusion_inventario_atraso_{i}_{t}',min(s.inventario_cajas,s.atraso_cajas)<tol)
            ok(f'faltante_SS_cota_{i}_{t}',s.faltante_seguridad_cajas<=D['ss'][i,t]+tol)
            if cfg.get('seguridad_estricta',False):ok(f'SS_estricto_{i}_{t}',s.faltante_seguridad_cajas<tol)
            if fixed_x is not None:
                ok(f'cantidad_LFL_{i}_{t}',abs(x-fixed_x[i,t])<tol)
        s=sk.loc[i,13]
        ok('terminal_neto_'+i,s.inventario_cajas-s.atraso_cajas+tol>=D['terminal'][i])
        ok('backlog_final_'+i,abs(s.atraso_cajas)<tol)
        ok('cartera_vendible_'+i,sk.loc[i,12].produccion_bruta_cajas*(1-D['rho'][i])+tol>=D['orders'].get(i,0))
    ok('balances_PT_todos',max(errbal)<tol,max(errbal))
    for f in D['F']:
        prev=D['j0'][f]
        for t in D['T']:
            row=mq.loc[f,t];arrive=0 if t==1 else mq.loc[f,t-1].produccion_jarabe_L
            use=sum(D['a'][i]*sk.loc[i,t].produccion_bruta_cajas for i in D['I'] if D['fam'][i]==f)
            errjar.append(abs(prev+arrive-use-row.inventario_jarabe_L));prev=row.inventario_jarabe_L
            qmax=max(0,(D['H']['MEZCLA',t]+D['E']['MEZCLA',t]-float(D['cap'].loc[t,'cip_mezcla_horas']))*float(D['cap'].loc[t,'tasa_mezcla_L_h']))
            ok(f'exportacion_jarabe_inicial_{f}_{t}',abs(row.jarabe_inicial_L-D['j0'][f])<1e-7)
            ok(f'exportacion_CIP_{f}_{t}',abs(row.horas_CIP_por_activacion-D['cip'][f])<1e-8)
            ok(f'jarabe_no_negativo_{f}_{t}',min(row.produccion_jarabe_L,row.inventario_jarabe_L)>=-tol)
            ok(f'enlace_jarabe_{f}_{t}',row.produccion_jarabe_L<=qmax*row.activar_mezcla+tol)
            if cfg.get('jarabe_sin_acopio',False):ok(f'sin_acopio_{f}_{t}',abs(row.inventario_jarabe_L)<tol)
            if cfg.get('politica_fija_semanal',False):
                rot=cfg.get('rotacion_campanas',0);next_t=t+1
                expected=int(next_t in [1,12,13] or f!=D['F'][(next_t+rot)%3]) if t<13 else int(cfg['terminal_jarabe'] and D['j0'][f]>0)
                ok(f'calendario_mezcla_{f}_{t}',abs(row.activar_mezcla-expected)<tol)
            for l in D['L']:
                act=max(sk.loc[i,t].preparar for i in D['I'] if D['fam'][i]==f and D['line'][i]==l)
                ok(f'OR_familia_{f}_{l}_{t}',abs(getattr(row,'activar_'+l)-act)<tol)
            both=min(sk.loc[i,t].preparar for i in D['I'] if D['fam'][i]==f and D['line'][i]=='L2')
            ok(f'AND_formatos_{f}_{t}',abs(row.ambos_formatos_L2-both)<tol)
        last=mq.loc[f,13]
        if cfg['terminal_jarabe']:ok('restitucion_pipeline_'+f,last.inventario_jarabe_L+last.produccion_jarabe_L+tol>=D['j0'][f])
        else:ok('q13_sin_destino_'+f,abs(last.produccion_jarabe_L)<tol)
    ok('balances_jarabe_LT1_todos',max(errjar)<tol,max(errjar))
    loads={};prep={}
    for row in R.itertuples():
        t=row.t;r=row.recurso
        if r=='MEZCLA':
            prod=sum(mq.loc[f,t].produccion_jarabe_L for f in D['F'])/float(D['cap'].loc[t,'tasa_mezcla_L_h'])
            ps=sum(mq.loc[f,t].activar_mezcla for f in D['F'])*float(D['cap'].loc[t,'cip_mezcla_horas'])
        else:
            prod=sum(sk.loc[i,t].produccion_bruta_cajas/D['rate'][i] for i in D['I'] if D['line'][i]==r)
            ps=sum(D['cip'][f]*getattr(mq.loc[f,t],'activar_'+r) for f in D['F'])
            if r=='L2':ps+=.6*sum(mq.loc[f,t].ambos_formatos_L2 for f in D['F'])
        if t==12 and cfg.get('correccion'):
            if r=='MEZCLA':ps=max(0,sum(mq.loc[f,t].activar_mezcla for f in D['F'])-1)*D['cap'].loc[t,'cip_mezcla_horas']
            else:
                pat=cfg['correccion'][r]
                ps=pat['cip']+.6*pat['formatos']
        loads[r,t]=prod+ps;prep[r,t]=ps
        ok(f'capacidad_{r}_{t}',prod+ps<=D['H'][r,t]+row.horas_extra+tol)
        ok(f'OT_bounds_{r}_{t}',-tol<=row.horas_extra<=D['E'][r,t]+tol)
        ok(f'carga_recalculada_{r}_{t}',abs(row.horas_carga-prod-ps)<tol)
        ok(f'exportacion_produccion_h_{r}_{t}',abs(row.horas_produccion-prod)<tol)
        ok(f'exportacion_preparacion_h_{r}_{t}',abs(row.horas_preparacion-ps)<tol)
        ok(f'exportacion_capacidad_{r}_{t}',abs(row.horas_regular-D['H'][r,t])<1e-8 and abs(row.horas_extra_max-D['E'][r,t])<1e-8)
        ok(f'exportacion_utilizacion_{r}_{t}',abs(row.utilizacion_regular-(prod+ps)/D['H'][r,t])<1e-8 and abs(row.utilizacion_disponible-(prod+ps)/(D['H'][r,t]+D['E'][r,t]))<1e-8)
    bridge_sku=pd.read_csv(out/'semana12.csv')
    bridge_res=pd.read_csv(out/'puente_semana12_recursos.csv')
    bridge_mix=pd.read_csv(out/'puente_semana12_campanas.csv').set_index('familia')
    for label,actual,expected in [('SKU',bridge_sku,S[S.t==12]),('recursos',bridge_res,R[R.t==12])]:
        pd.testing.assert_frame_equal(actual,expected.reset_index(drop=True),check_exact=False,rtol=1e-9,atol=1e-8)
        ok('puente_'+label,True)
    ok('puente_familias',len(bridge_mix)==len(D['F']) and set(bridge_mix.index)==set(D['F']))
    for f in D['F']:
        row=bridge_mix.loc[f]
        disponible=mq.loc[f,11].inventario_jarabe_L+mq.loc[f,11].produccion_jarabe_L
        consumo=sum(D['a'][i]*sk.loc[i,12].produccion_bruta_cajas for i in D['I'] if D['fam'][i]==f)
        ok(f'puente_jarabe_{f}',abs(row.jarabe_disponible_inicio_semana12_L-disponible)<tol
           and abs(row.jarabe_arrastra_semana11_L-mq.loc[f,11].inventario_jarabe_L)<tol
           and abs(row.jarabe_recibe_mezcla_semana11_L-mq.loc[f,11].produccion_jarabe_L)<tol
           and abs(row.jarabe_consumido_semana12_L-consumo)<tol
           and abs(disponible-consumo-row.inventario_jarabe_L)<tol
           and abs(row.produccion_jarabe_L-mq.loc[f,12].produccion_jarabe_L)<tol)
    costs={
      'produccion_variable':sum(float(D['p'].loc[i,'costo_variable_caja_clp'])*sk.loc[i,t].produccion_bruta_cajas for i in D['I'] for t in D['T']),
      'faltante_seguridad_proxy':sum(cfg.get('factor_costo_seguridad',1)*float(D['p'].loc[i,'penalidad_atraso_caja_semana_clp'])*sk.loc[i,t].faltante_seguridad_cajas for i in D['I'] for t in D['T']),
      'inventario_PT':sum(float(D['p'].loc[i,'costo_inventario_caja_semana_clp'])*sk.loc[i,t].inventario_cajas for i in D['I'] for t in D['T']),
      'atraso':sum(cfg['factor_penalidad']*float(D['p'].loc[i,'penalidad_atraso_caja_semana_clp'])*sk.loc[i,t].atraso_cajas for i in D['I'] for t in D['T']),
      'CIP_envasado':sum(74000*D['cip'][f]*(mq.loc[f,t].activar_L1+mq.loc[f,t].activar_L2) for f in D['F'] for t in D['T']),
      'cambio_formato':sum(38000*mq.loc[f,t].ambos_formatos_L2 for f in D['F'] for t in D['T']),
      'CIP_mezcla':sum(74000*float(D['cap'].loc[t,'cip_mezcla_horas'])*mq.loc[f,t].activar_mezcla for f in D['F'] for t in D['T']),
      'horas_extra':sum(D['co'][row.recurso,row.t]*row.horas_extra for row in R.itertuples()),
      'inventario_jarabe':sum(D['jar_h']*mq.loc[f,t].inventario_jarabe_L for f in D['F'] for t in D['T'])}
    if cfg.get('correccion'):
        costs['CIP_mezcla']=74000*sum(prep['MEZCLA',t] for t in D['T'])
        cambios=sum(mq.loc[f,t].ambos_formatos_L2 for f in D['F'] for t in D['T'] if t!=12)+cfg['correccion']['L2']['formatos']
        costs['cambio_formato']=38000*cambios
        costs['CIP_envasado']=74000*(sum(prep[l,t] for l in D['L'] for t in D['T'])-.6*cambios)
    for k,v in costs.items():ok('costo_'+k,abs(v-float(C.set_index('partida').loc[k,'costo_clp']))<=1.0,v)
    rec=json.loads((out/'registro.json').read_text())
    ok('objetivo_reconstruido',abs(sum(costs.values())-rec['valor_objetivo_clp'])<=1.0)
    if rec['etapa']=='cost':
        ok('objetivo_solver_reconstruido',abs(sum(costs.values())-rec['objetivo_solver'])<=1.0)
    ok('balance_global',abs(sum(D['i0'].values())+S.produccion_vendible_cajas.sum()-S.demanda_cajas.sum()-S[S.t==13].inventario_cajas.sum())<tol)
    result=dict(factible=True,controles=len(checks),tolerancia_cajas_L_h=tol,desbalance_max_PT=max(errbal),desbalance_max_jarabe=max(errjar),controles_detalle=checks)
    (out/'verificacion.json').write_text(json.dumps(result,indent=2,ensure_ascii=False))
    return result
