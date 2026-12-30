"""Contrastes posteriores al plan. Conserva los lotes del MIP y distingue calendario y costos."""

from pathlib import Path
from itertools import permutations
import json
import pandas as pd
import numpy as np


def diagnosticos(raiz, dest):
    r = raiz / "resultados"
    dev = pd.read_csv(r / "entrada/errores_desarrollo.csv")
    ext = (
        pd.read_csv(r / "entrada/externa.csv")
        .query("nivel=='SKU' and evaluable")
        .copy()
    )
    ventas = pd.read_csv(raiz / "datos/demanda_semanal.csv").set_index(
        ["sku", "semana"]
    )
    niveles = (
        pd.read_csv(raiz / "datos/inventario_inicial.csv")
        .set_index("sku")
        .nivel_servicio_objetivo
    )
    filas = []
    for sku, g in dev.groupby("nodo"):
        alpha = niveles[sku]
        q = g.error_estandarizado.quantile(alpha, interpolation="higher")
        cola = g[g.error_estandarizado >= q]
        # Retirar una fecha completa cada vez, conservando los pronósticos originales.
        for semana in sorted(g.semana.unique()):
            h = g[g.semana != semana]
            z = h.e / h.groupby("h").e.transform("std")
            filas.append(
                [
                    sku,
                    semana,
                    ventas.loc[(sku, semana), "promocion"],
                    q,
                    len(cola),
                    cola.semana.nunique(),
                    sum(cola.semana == semana),
                    z.quantile(alpha, interpolation="higher"),
                ]
            )
    pd.DataFrame(
        filas,
        columns=[
            "sku",
            "semana_retirada",
            "promo",
            "q_base",
            "n_cola",
            "fechas_cola",
            "pares_retirados_cola",
            "q_reestimado",
        ],
    ).to_csv(dest / "promociones.csv", index=False)
    sen = pd.read_csv(r / "senales_we_cartas_XR.csv")
    sen = sen[
        (sen.linea == "L1")
        & (sen.fase == "II")
        & sen.reglas.str.contains("WE1", na=False)
    ]
    print("L1, WE1 antes y después de S8", sum(sen.semana <= 8), sum(sen.semana > 8))
    sen.to_csv(dest / "medias_L1.csv", index=False)
    plan = pd.read_csv(r / "plan/corregido/plan_sku.csv")
    j = ext.merge(plan, left_on=["nodo", "h"], right_on=["sku", "t"]).sort_values(
        ["sku", "origen", "h"]
    )
    j["error_simulado"] = (j.demanda_cajas + j.e).clip(lower=0) - j.demanda_cajas
    j["saldo"] = (
        j.inventario_cajas - j.groupby(["sku", "origen"]).error_simulado.cumsum()
    )
    j["sin_deficit"] = j.saldo >= -1e-7
    j["cobertura_puntual"] = j.e <= j.stock_seguridad_cajas
    j.groupby("sku")[["cobertura_puntual", "sin_deficit"]].mean().to_csv(
        dest / "estres.csv"
    )
    # Merma histórica completa aplicada a los mismos bloques. Sin compensar con inventario.
    at = pd.read_csv(raiz / "datos/calidad_atributos.csv").query("linea=='L2'")
    rechazo = at.n_defectuosas.sum() / at.n_inspeccionadas.sum()
    prueba = plan.query("t==12 and linea=='L2'").copy()
    prueba["bruto_bloque"] = np.where(
        prueba.sku == "FUN-B15",
        prueba.cartera_min_cajas / (1 - prueba.rho),
        prueba.produccion_bruta_cajas,
    )
    prueba["neto_estres"] = prueba.bruto_bloque * (1 - rechazo)
    prueba["brutas_adicionales"] = (
        prueba.cartera_min_cajas / (1 - rechazo) - prueba.bruto_bloque
    ).clip(lower=0)
    prueba[
        [
            "sku",
            "cartera_min_cajas",
            "bruto_bloque",
            "neto_estres",
            "brutas_adicionales",
        ]
    ].to_csv(dest / "merma.csv", index=False)
    # Umbral por familia que permite ejecutar el mismo plan si disminuye el saldo inicial.
    jar = pd.read_csv(r / "plan/corregido/plan_mezcla.csv")
    tabla = jar.groupby("familia").agg(
        inicial=("jarabe_inicial_L", "first"),
        minimo=("inventario_jarabe_L", "min"),
        maximo_cierre=("inventario_jarabe_L", "max"),
    )
    tabla["deficit_con_10pct_menos"] = (0.1 * tabla.inicial - tabla.minimo).clip(
        lower=0
    )
    tabla.to_csv(dest / "jarabe.csv")


def continuidad(raiz):
    r = raiz / "resultados"
    dest = r / "continuidad"
    dest.mkdir(exist_ok=True)
    diagnosticos(raiz, dest)
    datos = raiz / "datos"
    cap = pd.read_csv(datos / "capacidad_horizonte.csv").set_index("t")
    mat = (
        pd.read_csv(datos / "setups_cip.csv")
        .set_index(["familia_origen", "familia_destino"])
        .horas_limpieza_cip
    )
    plan = r / "plan/corregido"
    s = pd.read_csv(plan / "plan_sku.csv").set_index(["sku", "t"])
    m = pd.read_csv(plan / "plan_mezcla.csv").set_index(["familia", "t"])
    rec = pd.read_csv(plan / "recursos.csv").set_index(["recurso", "t"])
    cartera = pd.read_csv(datos / "compromisos_semana_focal.csv").sort_values(
        ["dia_comprometido", "hora_comprometida"]
    )
    base = r / "programa/corregido"
    costo = json.loads((base / "adicional/costo.json").read_text())

    def cambio(a, b):
        if a is None or a[:7] == b[:7]:
            return 0.0
        if len(b) == 3:
            return cap.loc[12, "cip_mezcla_horas"]
        return 0.6 if a[:3] == b[:3] else mat.loc[a[:3], b[:3]]

    def prep(ant, orden):
        return sum(cambio(i, j) for i, j in zip([ant] + list(orden), orden))

    # El inicio de S11 se condiciona a un cierre posible de S10. No se conoce el parte real.
    sec11 = {
        "L1": ["CIT-L05"],
        "L2": ["NEC-D15", "NEC-D30", "CIT-L15"],
        "MEZCLA": ["NEC", "FUN"],
    }
    fin10 = {"L1": "FUN-B05", "L2": "NEC-D15", "MEZCLA": "CIT"}
    sec12 = (
        pd.read_csv(base / "exacto/secuencia.csv")
        .set_index("recurso")
        .secuencia.str.split()
        .to_dict()
    )
    sec12["MEZCLA"] = [
        "FUN",
        "CIT",
    ]  # Continuidad de la mezcla y ampliación de CIT al final.
    fin11 = {k: v[-1] for k, v in sec11.items()}
    fin12 = {k: v[-1] for k, v in sec12.items()}

    def activos(linea, t):
        if linea == "MEZCLA":
            return [
                f
                for f in m.index.levels[0]
                if m.loc[(f, t), "produccion_jarabe_L"] > 1e-6
            ]
        return [
            i
            for i in s.index.levels[0]
            if s.loc[(i, t), "linea"] == linea
            and s.loc[(i, t), "produccion_bruta_cajas"] > 1e-6
        ]

    sec13 = {}
    for k in sec11:
        assert fin10[k] in activos(k, 10)
        assert set(sec11[k]) == set(activos(k, 11))
        assert set(i[:7] for i in sec12[k]) == set(activos(k, 12))
        sec13[k] = min(
            permutations(activos(k, 13)),
            key=lambda orden: (prep(fin12[k], orden), orden),
        )
    filas = []
    for t, prev, sec in [(11, fin10, sec11), (12, fin11, sec12), (13, fin12, sec13)]:
        for k, orden in sec.items():
            recurso = "mezcla" if k == "MEZCLA" else k
            h = prep(prev[k], orden)
            carga = rec.loc[(k, t), "horas_produccion"] + h
            regular = cap.loc[t, "horas_" + recurso + "_regular"]
            maximo = regular + cap.loc[t, "horas_" + recurso + "_extra_max"]
            assert carga <= maximo + 1e-6
            filas.append(
                [
                    t,
                    k,
                    prev[k],
                    " ".join(orden),
                    h,
                    carga,
                    max(0, carga - regular),
                    maximo - carga,
                ]
            )
    recursos = pd.DataFrame(
        filas,
        columns=[
            "t",
            "recurso",
            "anterior",
            "orden",
            "prep",
            "carga",
            "extra",
            "holgura",
        ],
    )
    # Mismos cambios de formato que el táctico (1, 3 y 1 en L2). Varía el CIP.
    for t, prev, sec, esperado in [
        (11, fin10, sec11, 1),
        (12, fin11, sec12, 3),
        (13, fin12, sec13, 1),
    ]:
        assert (
            sum(
                cambio(a, b) == 0.6
                for a, b in zip([prev["L2"]] + list(sec["L2"]), sec["L2"])
            )
            == esperado
        )
    recursos["delta_cip_clp"] = [
        (v.prep - rec.loc[(v.recurso, v.t), "horas_preparacion"]) * 74000
        for v in recursos.itertuples()
    ]
    recursos["delta_he_conocida"] = [
        (
            (v.extra - rec.loc[(v.recurso, v.t), "horas_extra"])
            * rec.loc[(v.recurso, v.t), "costo_hora_extra"]
            if v.recurso != "L1"
            else 0
        )
        for v in recursos.itertuples()
    ]
    recursos.to_csv(dest / "enlace.csv", index=False)
    operativo = json.loads((plan / "registro.json").read_text())["costo_operativo_clp"]
    parcial = (
        operativo + recursos.delta_cip_clp.sum() + recursos.delta_he_conocida.sum()
    )
    # La hora adicional de L1 se informa aparte porque su tarifa no figura en los datos.
    libre = recursos.set_index(["t", "recurso"]).loc[(13, "L2"), "holgura"]
    cit = "CIT-L15"
    nec = "NEC-D15"
    horas = costo["cajas_brutas_reponer"] / s.loc[(cit, 13), "tasa_cajas_h"]
    adelanto = max(0, horas - libre)
    brutas = adelanto * s.loc[(nec, 12), "tasa_cajas_h"]
    netas = brutas * (1 - s.loc[(nec, 12), "rho"])
    assert (
        s.loc[(nec, 13), "produccion_bruta_cajas"] - brutas
        >= s.loc[(nec, 13), "lote_minimo_cajas"]
    )
    assert (
        m.loc[("NEC", 12), "inventario_jarabe_L"]
        >= brutas * s.loc[(nec, 12), "litros_por_caja_bruta"]
    )
    assert (
        s.loc[(cit, 12), "inventario_cajas"] >= 400
        and s.loc[(cit, 13), "produccion_bruta_cajas"] > 0
    )
    assert (
        abs(
            costo["litros"]
            - costo["cajas_brutas_reponer"] * s.loc[(cit, 13), "litros_por_caja_bruta"]
        )
        < 1e-5
    )
    assert horas - adelanto <= libre + 1e-7
    costo_nuevo = (
        costo["variable"]
        + costo["extra_mezcla"]
        + costo["extra_envasado"]
        + (netas - 400) * 95
    )
    medidas = dict(
        plan_sin_tarifa_L1=parcial,
        horas_extra_L1=recursos.loc[recursos.recurso == "L1", "extra"].sum(),
        libre_L2=libre,
        horas_reponer=horas,
        adelanto_h=adelanto,
        brutas=brutas,
        netas=netas,
        inventario=(netas - 400) * 95,
        costo_operativo=costo_nuevo,
        objetivo=costo_nuevo + 400 * 1400,
        ahorro=costo["incremento_operativo"] - costo_nuevo,
        limpio_h=libre + cambio(fin12["L2"], sec13["L2"][0]),
        limpio_costo=costo_nuevo - netas * 95,
    )
    (dest / "comparacion.json").write_text(json.dumps(medidas, indent=2))
    print(recursos.to_string(index=False), medidas)
    return dest, sec12, fin11, recursos, s, m, cartera, cap, cambio, costo, adelanto


def programar_enlace(raiz):
    dest, orden, prev, rec, s, m, cartera, cap, cambio, costo, adelanto = continuidad(
        raiz
    )
    lunes = pd.Timestamp(cap.loc[12, "fecha_lunes"])

    def fecha_e(h):
        return (lunes + pd.to_timedelta(h, unit="h")).round("s")

    duracion_l2 = rec.set_index(["t", "recurso"]).loc[(12, "L2"), "carga"] / 5
    for urg in [False, True]:
        carpeta = dest / ("venta" if urg else "regular")
        carpeta.mkdir(exist_ok=True)
        turnos = {
            "L1": [8.5, 8.5, 8, 8, 8],
            "L2": [duracion_l2] * 5,
            "MEZCLA": [11.0] * 5,
        }
        if urg:
            turnos["L2"][4] += adelanto
            turnos["MEZCLA"][4] += costo["mezcla_adicional_h"]
        filas = []
        for k, lotes in orden.items():
            ant = prev[k]
            jornada = turnos[k]
            bordes = np.cumsum([0] + jornada)
            pos = 0
            for lote in lotes:
                i = lote[:7]
                if k == "MEZCLA":
                    litros = m.loc[(i, 12), "produccion_jarabe_L"] + (
                        costo["litros"] if urg and i == "CIT" else 0
                    )
                    trabajo = litros / cap.loc[12, "tasa_mezcla_L_h"]
                else:
                    a = s.loc[(i, 12)]
                    trabajo = a.produccion_bruta_cajas / a.tasa_cajas_h
                    if i == "FUN-B15":
                        firme = a.cartera_min_cajas / (1 - a.rho) / a.tasa_cajas_h
                        trabajo = firme if lote == i else trabajo - firme
                    if urg and i == "NEC-D15":
                        trabajo += adelanto
                for tipo, h in [
                    ("CIP" if lote[:3] != ant[:3] else "formato", cambio(ant, lote)),
                    ("mezcla" if k == "MEZCLA" else "envasado", trabajo),
                ]:
                    partes = 0
                    for dia in range(5):
                        lo = max(pos, bordes[dia])
                        hi = min(pos + h, bordes[dia + 1])
                        if hi - lo > 1e-7:
                            x = 24 * dia + 6 + lo - bordes[dia]
                            y = x + hi - lo
                            filas.append(
                                [k, tipo, lote, x, y, y - x, fecha_e(x), fecha_e(y)]
                            )
                            partes += 1
                    if tipo in ("CIP", "formato"):
                        assert partes <= 1
                    pos += h
                ant = lote
            assert abs(pos - sum(jornada)) < 1e-6
        df = pd.DataFrame(
            filas,
            columns=[
                "recurso",
                "tipo",
                "lote",
                "inicio_h",
                "fin_h",
                "duracion",
                "inicio",
                "fin",
            ],
        )
        df.to_csv(carpeta / "operaciones.csv", index=False)
        pedidos = []
        for i, grupo in cartera.groupby("sku"):
            a = s.loc[(i, 12)]
            acumulado = 0
            for o in grupo.itertuples():
                acumulado += o.cantidad_comprometida_cajas
                restante = acumulado / (a.tasa_cajas_h * (1 - a.rho))
                for z in df[(df.tipo == "envasado") & (df.lote == i)].itertuples():
                    if restante <= z.duracion + 1e-6:
                        fin = z.inicio_h + restante
                        break
                    restante -= z.duracion
                else:
                    raise ValueError(i)
                plazo = 24 * (o.dia_comprometido - 1) + int(o.hora_comprometida[:2])
                pedidos.append(
                    [
                        o.orden,
                        i,
                        o.cantidad_comprometida_cajas,
                        fecha_e(fin),
                        fin,
                        plazo,
                        max(0, fin - plazo) * o.peso_prioridad,
                    ]
                )
        if urg:
            pedidos.append(["URG", "CIT-L15", 400, fecha_e(57), 57, 110, 0])
        pd.DataFrame(
            pedidos, columns=["orden", "sku", "cajas", "fin", "fin_h", "plazo", "wT"]
        ).sort_values("orden").to_csv(carpeta / "pedidos.csv", index=False)
    auditar_enlace(raiz)


def auditar_enlace(raiz):
    """Releer el programa sin usar el generador de bloques."""
    r = raiz / "resultados"
    d = r / "continuidad"
    s = pd.read_csv(r / "plan/corregido/semana12.csv").set_index("sku")
    matriz = (
        pd.read_csv(raiz / "datos/setups_cip.csv")
        .set_index(["familia_origen", "familia_destino"])
        .horas_limpieza_cip
    )
    original = pd.read_csv(raiz / "datos/compromisos_semana_focal.csv").set_index(
        "orden"
    )
    enlace = pd.read_csv(d / "enlace.csv").query("t==12").set_index("recurso")
    delta = json.loads((d / "comparacion.json").read_text())
    adicional = json.loads((r / "programa/corregido/adicional/costo.json").read_text())
    prefijos = []
    fines = []
    for nombre in ["regular", "venta"]:
        df = pd.read_csv(d / nombre / "operaciones.csv")
        ped = pd.read_csv(d / nombre / "pedidos.csv").set_index("orden")
        assert set(ped.index) == set(original.index) | (
            {"URG"} if nombre == "venta" else set()
        )
        prefijos.append(
            [
                (
                    v.recurso,
                    v.tipo,
                    v.lote,
                    round(v.inicio_h, 6),
                    round(min(v.fin_h, 57), 6),
                )
                for v in df.itertuples()
                if v.inicio_h < 57
            ]
        )
        fines.append(ped.loc[original.index, "fin_h"].values)
        assert set(df.recurso) == set(enlace.index)
        for k, g in df.groupby("recurso"):
            assert (g.inicio_h.values[1:] >= g.fin_h.values[:-1] - 1e-6).all()
            assert (
                np.allclose(g.duracion, g.fin_h - g.inicio_h) and g.duracion.min() > 0
            )
            assert g.duracion.sum() <= {"L1": 48, "L2": 64, "MEZCLA": 65}[k] + 1e-6
            assert (
                (g.inicio_h % 24 >= 6 - 1e-6)
                & (g.fin_h % 24 <= 6 + {"L1": 9.6, "L2": 12.8, "MEZCLA": 13}[k] + 1e-6)
            ).all()
            ant = enlace.loc[k, "anterior"]
            pend = []
            for v in g.itertuples():
                if v.tipo in ["CIP", "formato"]:
                    pend.append(v)
                    continue
                h = 0.0
                if ant[:3] != v.lote[:3]:
                    h = 1.2 if k == "MEZCLA" else matriz.loc[ant[:3], v.lote[:3]]
                elif ant[:7] != v.lote[:7]:
                    h = 0.6
                assert (
                    len(pend) == int(h > 0)
                    and abs(sum(x.duracion for x in pend) - h) < 1e-6
                )
                pend = []
                ant = v.lote
            assert not pend
        for i, a in s.iterrows():
            g = df[(df.tipo == "envasado") & (df.lote.str[:7] == i)]
            assert g.recurso.eq(a.linea).all()
            extra = delta["brutas"] if nombre == "venta" and i == "NEC-D15" else 0
            assert (
                abs(
                    g.duracion.sum() * a.tasa_cajas_h - a.produccion_bruta_cajas - extra
                )
                < 1e-5
            )
            for o, u in ped[ped.sku == i].iterrows():
                if o != "URG":
                    z = original.loc[o]
                    assert z.sku == i and z.cantidad_comprometida_cajas == u.cajas
                    assert u.plazo == 24 * (z.dia_comprometido - 1) + int(
                        z.hora_comprometida[:2]
                    )
                else:
                    assert u.fin_h == 57 and u.cajas == 400 and u.plazo == 110
                disponibles = (
                    (g.fin_h.clip(upper=u.fin_h) - g.inicio_h).clip(lower=0).sum()
                    * a.tasa_cajas_h
                    * (1 - a.rho)
                )
                assert (
                    disponibles + 1e-5
                    >= ped[(ped.sku == i) & (ped.fin_h <= u.fin_h)].cajas.sum()
                )
                assert u.fin_h <= u.plazo + 1e-6
        for z in pd.read_csv(
            r / "plan/corregido/puente_semana12_campanas.csv"
        ).itertuples():
            litros = (
                df[(df.tipo == "mezcla") & (df.lote == z.familia)].duracion.sum() * 2300
            )
            assert (
                abs(
                    litros
                    - z.produccion_jarabe_L
                    - (
                        adicional["litros"]
                        if nombre == "venta" and z.familia == "CIT"
                        else 0
                    )
                )
                < 1e-5
            )
    assert prefijos[0] == prefijos[1] and np.allclose(*fines)
    print(
        "Enlace S11–S13 verificado. Se conservan los 15 compromisos y el trabajo previo al corte."
    )


if __name__ == "__main__":
    programar_enlace(Path(__file__).resolve().parents[1])
