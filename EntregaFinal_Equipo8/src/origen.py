"""Calidad y pronósticos del Equipo 8 (E2), adaptados para ejecución local."""


# Bloque E2 3
# Configuración común para 1A y 1B.
import os, sys, json, random, hashlib, warnings, time, platform, shutil, subprocess, urllib.request
import importlib.metadata as im
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import matplotlib.pyplot as plt
from scipy import stats
from scipy.stats import norm
from statsmodels.tsa.holtwinters import ExponentialSmoothing
from statsmodels.tsa.stattools import acf
from statsmodels.tsa.statespace.sarimax import SARIMAX
from IPython.display import display, Markdown, FileLink

warnings.filterwarnings("ignore")

COMMIT_DATOS = "4f2718dc185dd3a5e94243424e386b558a460178"

PAQUETES = ["numpy", "pandas", "scipy", "matplotlib", "statsmodels"]
VERSIONES = {}
for paquete in PAQUETES:
    try:
        VERSIONES[paquete] = im.version(paquete)
    except im.PackageNotFoundError as error:
        raise ImportError(f"Falta instalar {paquete}.") from error

print("Python", sys.version.split()[0], "| versiones activas:", VERSIONES)
print("Revisión fija de datos:", COMMIT_DATOS)



# Bloque E2 5
# Parámetros y rutas específicos de la Parte 1A.
warnings.filterwarnings("ignore")
pd.set_option("display.width", 220); pd.set_option("display.max_columns", 40)

# ---- Semillas (el análisis es determinista; se fijan igualmente) ----
SEED = 42
random.seed(SEED); np.random.seed(SEED); os.environ["PYTHONHASHSEED"] = str(SEED)

# ---- Parámetros del análisis (todo parametrizable aquí) ----
N = 5                                  # tamaño de subgrupo
D2, A2, D3, D4 = 2.326, 0.577, 0.0, 2.114   # constantes de carta para n = 5
SEM_FASE1_MAX = 8                      # Fase I por defecto: semanas 1-8 (se acorta si se detecta un cambio de nivel)
UMBRAL_CAMBIO = 2.0                    # cambio de nivel detectable: diferencia de medias > 2 sigma_Xbar
CP_OBJETIVO = 1.33                     # criterio de capacidad
ORDEN_TURNO = ["A (06-14)", "B (14-22)", "C (22-06)"]
ALFA_ESTABILIDAD = 0.01                # prueba binomial complementaria (¿el número de señales 3σ es compatible con el azar?)
FACTOR_FASE1 = {"L2": ("turno", "C (22-06)")}   # factor donde se concentran las señales de L2 (contraste por turno, sección 3)
EVENTO_ATRIBUTOS = {"L2": [8]}         # evento especial de la carta p (semana 8 de L2), identificado en la sección 5
PCT_MAX_T1 = 2.5                       # OIML R87: a lo más 2,5 % de unidades bajo Qn − T

HUELLAS_DATOS = {
    "calidad_atributos.csv": "7fc1587bbc5a4ff2e9033ae314850096b7ef9587a77660ed9c4874940875c3f5",
    "calidad_llenado.csv": "8727bc61bcd80cdf5a748abc6b265f636c9a593c2e9dfac31d1a599a6564a469",
    "capacidad_horizonte.csv": "3085e32cfdfecbeaf5c343aba481fa752d9a7eb09c7e1768235a9ded3f7ada34",
    "compromisos_semana_focal.csv": "c973af5a19f588192c4f4869b4e132f60bc0dab8b06f0cef0337e0d35dc4629b",
    "demanda_semanal.csv": "449ca7aaa5c64e3958e38b11c023ad22588c1e422bf0ee129c8794f8591d9f8e",
    "especificaciones_calidad.csv": "1e4a9f746f401e55a5bf1288dd8e68d71478ce63414694483151c2af491d90df",
    "inventario_inicial.csv": "322bab95e66145ba685a9660ac606ea8930870a4e486ce29580770bd6e84373b",
    "maestro_sku.csv": "23fa78966c5db09a8cf3c69949c3d38664a3e472fb48e1f16e81b20568d18cbf",
    "setups_cip.csv": "22eedfc8ac5d918d5117119d4193a6231a1a8e9514d0a9cf620288a4630bab21",
    "metadatos.json": "95e7880a417b8faa603e623624332af4c1b6e70ddad82e95e4be539327ca89f1"
}


DATA=Path("datos").resolve()
for archivo, huella in HUELLAS_DATOS.items():
    ruta = DATA / archivo
    if not ruta.is_file() or hashlib.sha256(ruta.read_bytes()).hexdigest() != huella:
        raise ValueError(f'El archivo {ruta} no coincide con la revisión oficial auditada.')
RES = Path("resultados"); FIG = RES / "figuras"
FIG.mkdir(parents=True, exist_ok=True)
print("Datos en:", DATA.resolve()); print("Resultados en:", RES.resolve())


# Bloque E2 6
d_llenado   = pd.read_csv(DATA / "calidad_llenado.csv")
specs       = pd.read_csv(DATA / "especificaciones_calidad.csv").set_index("formato_L")
d_atributos = pd.read_csv(DATA / "calidad_atributos.csv")
maestro     = pd.read_csv(DATA / "maestro_sku.csv")
d_demanda   = pd.read_csv(DATA / "demanda_semanal.csv")

# ---- Validaciones de calidad de datos ----
chk = {}
chk["llenado sin nulos"]      = int(d_llenado.isna().sum().sum()) == 0
chk["llenado sin duplicados"] = int(d_llenado.duplicated().sum()) == 0
chk["todos los subgrupos tienen n=5"] = bool((d_llenado.groupby("subgrupo").size() == N).all())
chk["cada subgrupo = 1 línea/SKU/turno"] = bool((d_llenado.groupby("subgrupo")[["linea","sku","turno"]].nunique() == 1).all().all())
chk["atributos sin nulos"]    = int(d_atributos.isna().sum().sum()) == 0
chk["defectuosas <= inspeccionadas"] = bool((d_atributos.n_defectuosas <= d_atributos.n_inspeccionadas).all())
chk["límite legal del CSV = Qn − T (OIML R87)"] = bool(np.isclose(specs.limite_legal_inferior_mL, specs.nominal_mL - specs.tolerancia_oiml_mL).all())
print(pd.Series(chk).to_string())
print("\nNaN en ventas_cajas (demanda_semanal):", int(d_demanda.ventas_cajas.isna().sum()),
      "| semanas:", d_demanda.semana.nunique())
print("\nEspecificaciones (LIE/LSE = ingeniería; límite legal = OIML):"); print(specs)
print("\nn_inspeccionadas varía entre", d_atributos.n_inspeccionadas.min(), "y", d_atributos.n_inspeccionadas.max(),
      "-> carta p (no np), porque el tamaño de muestra no es constante.")
assert all(chk.values())


# Bloque E2 8
# ---- Tabla de subgrupos (X̄ y R) en orden temporal ----
sub = (d_llenado.groupby("subgrupo")
       .agg(linea=("linea","first"), formato=("formato_L","first"), sku=("sku","first"), turno=("turno","first"),
            semana=("semana_registro","first"), fecha=("fecha","first"), hora=("hora","first"),
            X=("volumen_mL","mean"), R=("volumen_mL", lambda v: v.max() - v.min()))
       .reset_index())
sub = sub.sort_values(["linea","formato","fecha","hora","subgrupo"]).reset_index(drop=True)
sub["orden"] = sub.groupby(["linea","formato"]).cumcount() + 1

COMBOS = sub[["linea","formato"]].drop_duplicates().itertuples(index=False, name=None)
COMBOS = list(COMBOS)

def detectar_cambio_nivel(s, max_sem=SEM_FASE1_MAX, umbral=UMBRAL_CAMBIO):
    # Mayor diferencia de medias de X̄ entre semanas<=k y semanas>k (k=2..max_sem-2), usando SOLO semanas <= max_sem.
    f = s[s.semana <= max_sem]
    sx = (f.R.mean() / D2) / np.sqrt(N)
    mejor = (0.0, None)
    for k in range(2, max_sem - 1):
        dk = abs(f[f.semana > k].X.mean() - f[f.semana <= k].X.mean()) / sx
        if dk > mejor[0]: mejor = (dk, k)
    return mejor

def tiene_causa(df, lin):
    # True para los subgrupos que pertenecen a la causa asignable identificada para la línea (si existe).
    if lin not in FACTOR_FASE1: return pd.Series(False, index=df.index)
    campo, valor = FACTOR_FASE1[lin]
    return df[campo] == valor

def limites_fase1(f1):
    # Límites X̄-R: se excluyen iterativamente SOLO los subgrupos fuera de límites que tienen causa asignable;
    # los fuera de límites sin causa identificada se mantienen (no se descartan datos sin explicación).
    c = f1.copy(); quitados = []; lin = f1.linea.iloc[0]
    for _ in range(25):
        xb, rb = c.X.mean(), c.R.mean()
        fuera = ~(c.X.between(xb - A2*rb, xb + A2*rb) & (c.R <= D4*rb) & (c.R >= D3*rb))
        excluir = fuera & tiene_causa(c, lin)
        if not excluir.any(): break
        quitados += list(c.subgrupo[excluir]); c = c[~excluir]
    sig = rb / D2
    return dict(xb=xb, rb=rb, sigma=sig, sigma_xbar=sig/np.sqrt(N), ucl_x=xb + A2*rb, lcl_x=xb - A2*rb,
                ucl_r=D4*rb, lcl_r=D3*rb, n_inicial=len(f1), n_final=len(c), quitados=quitados)

def reglas_we(z):
    # Reglas Western Electric sobre z=(X̄-CL)/sigma_Xbar. R1: >3s; R2: 2 de 3 >2s mismo lado;
    # R3: 4 de 5 >1s mismo lado; R4: 8 seguidos del mismo lado. Devuelve matriz booleana (n x 4).
    # Cada regla se evalúa sobre la ventana que termina en el punto i y la señal se registra en ese punto.
    z = np.asarray(z); n = len(z); out = np.zeros((n, 4), bool)
    for i in range(n):
        out[i, 0] = abs(z[i]) > 3
        if i >= 2:
            w = z[i-2:i+1]
            out[i, 1] = ((w > 2).sum() >= 2) or ((w < -2).sum() >= 2)
        if i >= 4:
            w = z[i-4:i+1]
            out[i, 2] = ((w > 1).sum() >= 4) or ((w < -1).sum() >= 4)
        if i >= 7:
            w = z[i-7:i+1]
            out[i, 3] = bool((w > 0).all() or (w < 0).all())
    return out

RESULT = {}; filas_lim = []; filas_diag = []
for (lin, fmt) in COMBOS:
    s = sub[(sub.linea == lin) & (sub.formato == fmt)].copy()
    dk, k = detectar_cambio_nivel(s)
    cambio = dk >= UMBRAL_CAMBIO and k is not None
    f1_max = k if cambio else SEM_FASE1_MAX
    regimen_desde = (k + 1) if cambio else 1
    f1 = s[s.semana <= f1_max]
    lim = limites_fase1(f1)
    s["fase"] = np.where(s.semana <= f1_max, "I", "II")
    z = (s.X.values - lim["xb"]) / lim["sigma_xbar"]
    we = reglas_we(z)
    for j in range(4): s[f"WE{j+1}"] = we[:, j]
    s["senal_X"] = we.any(axis=1)
    s["senal_R"] = (s.R > lim["ucl_r"]) | (s.R < lim["lcl_r"])
    s["reglas"] = [",".join(f"WE{j+1}" for j in range(4) if we[i, j]) for i in range(len(s))]
    RESULT[(lin, fmt)] = dict(s=s, lim=lim, f1_max=f1_max, regimen_desde=regimen_desde, cambio=cambio, dk=dk, k=k)
    filas_diag.append(dict(linea=lin, formato=fmt, dif_max_medias_en_sigmaXbar=round(dk, 2),
                           semana_corte=k, cambio_nivel=cambio, fase1_semanas=f"1-{f1_max}",
                           fase2_semanas=f"{f1_max+1}-{s.semana.max()}", regimen_actual_desde_sem=regimen_desde))
    filas_lim.append(dict(linea=lin, formato=fmt, n_subg_faseI=lim["n_inicial"], n_subg_depurados=lim["n_inicial"]-lim["n_final"],
                          X_doble_barra=round(lim["xb"], 2), LCI_X=round(lim["lcl_x"], 2), LCS_X=round(lim["ucl_x"], 2),
                          R_barra=round(lim["rb"], 2), LCS_R=round(lim["ucl_r"], 2), sigma_dentro=round(lim["sigma"], 3)))

df_diag = pd.DataFrame(filas_diag); df_lim = pd.DataFrame(filas_lim)
print("Diagnóstico de la Fase I (¿hay un cambio de nivel dentro de las semanas 1-8?)\n"); print(df_diag.to_string(index=False))
print("\nLímites de control CONGELADOS (calculados solo con Fase I depurada)\n"); print(df_lim.to_string(index=False))
df_diag.to_csv(RES / "diagnostico_fase1.csv", index=False); df_lim.to_csv(RES / "limites_control.csv", index=False)

# ---- Subgrupos excluidos de la Fase I, con su causa asignable ----
quitados = [q for r in RESULT.values() for q in r["lim"]["quitados"]]
df_dep = sub[sub.subgrupo.isin(quitados)][["linea","formato","subgrupo","semana","fecha","hora","turno","sku","X","R"]].round(2)
df_dep["factor_de_concentracion"] = [" = ".join(FACTOR_FASE1[l]) for l in df_dep.linea]
df_dep.to_csv(RES / "subgrupos_depurados_faseI.csv", index=False)
print(f"\nSubgrupos excluidos de la Fase I (fuera de límites y del factor donde se concentran las señales): {len(df_dep)}. Distribución por turno:")
for (lin, fmt), g in df_dep.groupby(["linea","formato"]):
    f1 = RESULT[(lin, fmt)]["s"]; f1 = f1[f1.fase == "I"]
    t = pd.DataFrame({"%_excluidos": g.turno.value_counts(normalize=True)*100, "%_subgrupos_faseI": f1.turno.value_counts(normalize=True)*100}).fillna(0).round(1)
    print(f"-- {lin} · {fmt} L ({len(g)} excluidos)"); print(t.to_string())

print("\nMedia semanal de X̄ (mL) — evidencia del cambio de nivel:")
print(sub.pivot_table(index="semana", columns=["linea","formato"], values="X").round(2).T.to_string())


# Bloque E2 10
# ---- Contraste de ventanas y depuración: no se cambia el resultado base sin evidencia física. ----
# El factor turno C es evidencia estadística, no una causa de falla verificada en planta.
filas_sensibilidad = []
filas_excluidas = []
for (lin, fmt), r in RESULT.items():
    s = r["s"]
    # La decisión original y dos ventanas de contraste: solo información de semanas 1..8.
    ventanas = sorted(set([r["f1_max"], 5, 6, SEM_FASE1_MAX]))
    for corte in ventanas:
        tramo = s[s.semana <= corte]
        if len(tramo) == 0:
            continue
        lim_depurado = limites_fase1(tramo)
        media_original, rango_original = tramo.X.mean(), tramo.R.mean()
        filas_sensibilidad.append(dict(
            linea=lin, formato=fmt, ultima_semana_faseI=corte,
            ventana_base=(corte == r["f1_max"]), n_subgrupos=len(tramo),
            excluidos_hipotesis=lim_depurado["n_inicial"]-lim_depurado["n_final"],
            media_sin_exclusiones=media_original,
            media_con_exclusiones=lim_depurado["xb"],
            diferencia_media=lim_depurado["xb"]-media_original,
            LCS_X_sin_exclusiones=media_original+A2*rango_original,
            LCS_X_con_exclusiones=lim_depurado["ucl_x"],
            LCS_R_sin_exclusiones=D4*rango_original,
            LCS_R_con_exclusiones=lim_depurado["ucl_r"],
        ))
    for identificador in r["lim"]["quitados"]:
        g = s.loc[s.subgrupo == identificador].iloc[0]
        filas_excluidas.append(dict(
            linea=lin, formato=fmt, subgrupo=identificador,
            semana=g.semana, turno=g.turno, sku=g.sku,
            X=g.X, R=g.R,
            motivo_estadistico="señal en el factor turno C",
            causa_fisica_confirmada=False,
            decision="exclusión exploratoria; contrastar con datos sin depurar",
        ))
df_sens_fase1 = pd.DataFrame(filas_sensibilidad)
df_exclusiones_auditadas = pd.DataFrame(filas_excluidas)
df_sens_fase1.to_csv(RES / "sensibilidad_fase1_y_depuracion.csv", index=False)
df_exclusiones_auditadas.to_csv(RES / "auditoria_exclusiones_faseI.csv", index=False)
print("Sensibilidad de límites por ventana y depuración (sin usar semanas futuras):")
print(df_sens_fase1.round(3).to_string(index=False))
print(f"Subgrupos excluidos en el análisis original: {len(df_exclusiones_auditadas)}; su causa física sigue pendiente de confirmar.")



# Bloque E2 11
# ---- Gráficos: X̄ y R por línea × formato (Fase I | Fase II). La especificación NO se grafica sobre X̄. ----
COLOR_T = {"A (06-14)": "#2b6cb0", "B (14-22)": "#38a169", "C (22-06)": "#d69e2e"}
def graficar_cartas(lin, fmt):
    r = RESULT[(lin, fmt)]; s, lim = r["s"], r["lim"]
    fig, ax = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
    corte = s.loc[s.fase == "I", "orden"].max() + 0.5
    for t, g in s.groupby("turno"):
        ax[0].scatter(g.orden, g.X, s=14, color=COLOR_T[t], label=f"Turno {t}", zorder=3)
        ax[1].scatter(g.orden, g.R, s=14, color=COLOR_T[t], zorder=3)
    ax[0].plot(s.orden, s.X, color="gray", lw=0.4, zorder=2); ax[1].plot(s.orden, s.R, color="gray", lw=0.4, zorder=2)
    for m, ls in [(1, ":"), (2, "--")]:
        for sg in (+1, -1):
            ax[0].axhline(lim["xb"] + sg*m*lim["sigma_xbar"], color="gray", lw=0.6, ls=ls)
    ax[0].axhline(lim["xb"], color="k", lw=1); ax[0].axhline(lim["ucl_x"], color="r", lw=1.2); ax[0].axhline(lim["lcl_x"], color="r", lw=1.2)
    ax[1].axhline(lim["rb"], color="k", lw=1); ax[1].axhline(lim["ucl_r"], color="r", lw=1.2)
    se = s[s.senal_X]; sr = s[s.senal_R]
    ax[0].scatter(se.orden, se.X, s=60, facecolors="none", edgecolors="red", lw=1.3, zorder=4, label="Señal WE")
    ax[1].scatter(sr.orden, sr.R, s=60, facecolors="none", edgecolors="red", lw=1.3, zorder=4)
    for a in ax:
        a.axvline(corte, color="purple", ls="-.", lw=1); a.axvspan(corte, s.orden.max() + 1, color="purple", alpha=0.05)
    ymax = ax[0].get_ylim()[1]
    ax[0].text(corte/2, ymax, "Fase I (establece límites)", ha="center", va="top", fontsize=9, color="purple")
    ax[0].text((corte + s.orden.max())/2, ymax, "Fase II (monitoreo)", ha="center", va="top", fontsize=9, color="purple")
    ax[0].set_ylabel("Volumen medio del subgrupo X̄ (mL)"); ax[1].set_ylabel("Rango del subgrupo R (mL)")
    ax[1].set_xlabel("Subgrupo (orden temporal, cada 2 h)")
    ax[0].set_title(f"Carta X̄–R · {lin} · {fmt} L · límites 3σ de Fase I (líneas punteadas: ±1σ, ±2σ)", fontweight="bold")
    ax[0].legend(ncol=4, fontsize=8, loc="lower left"); fig.tight_layout()
    fig.savefig(FIG / f"carta_XR_{lin}_{fmt}L.png", dpi=130); plt.close("all")

for (lin, fmt) in COMBOS: graficar_cartas(lin, fmt)


# Bloque E2 12
# ---- Histogramas de volumen individual: AQUÍ sí se muestran LIE/LSE/nominal/límite legal ----
fig, axs = plt.subplots(1, 3, figsize=(15, 4))
for ax, (lin, fmt) in zip(axs, COMBOS):
    e = specs.loc[fmt]; g = d_llenado[(d_llenado.linea == lin) & (d_llenado.formato_L == fmt)]
    ax.hist(g.volumen_mL, bins=40, color="#4a6fa5", alpha=0.85)
    for v, c, l in [(e.LIE_mL, "red", "LIE"), (e.LSE_mL, "red", "LSE"), (e.nominal_mL, "k", "Nominal")]:
        ax.axvline(v, color=c, ls="--" if l != "Nominal" else "-", lw=1.3); ax.text(v, ax.get_ylim()[1]*0.95, l, ha="center", color=c, fontsize=8)
    ax.axvline(g.volumen_mL.mean(), color="orange", lw=1.5, label=f"Media = {g.volumen_mL.mean():.1f} mL")
    w = e.LSE_mL - e.LIE_mL; ax.set_xlim(e.LIE_mL - 0.3*w, e.LSE_mL + 0.3*w)
    ax.set_title(f"{lin} · {fmt} L  (límite legal inf. = {e.limite_legal_inferior_mL:g} mL, fuera de escala)", fontsize=9)
    ax.set_xlabel("Volumen neto por botella (mL)"); ax.set_ylabel("Frecuencia"); ax.legend(fontsize=8)
fig.suptitle("Distribución del volumen de llenado vs especificación de ingeniería", fontweight="bold"); fig.tight_layout()
fig.savefig(FIG / "histogramas_volumen.png", dpi=130); plt.close("all")


# Bloque E2 14
filas = []
for (lin, fmt), r in RESULT.items():
    s = r["s"]
    for _, row in s[s.senal_X | s.senal_R].iterrows():
        filas.append(dict(linea=lin, formato=fmt, fase=row.fase, subgrupo=row.subgrupo, fecha=row.fecha, semana=row.semana,
                          turno=row.turno, sku=row.sku, X=round(row.X, 2), R=round(row.R, 2),
                          carta=("X̄" if row.senal_X else "") + ("+R" if (row.senal_R and row.senal_X) else ("R" if row.senal_R else "")),
                          reglas=row.reglas))
df_senales = pd.DataFrame(filas)

# Lift del turno de cada señal dentro de su combinación y fase (evidencia cuantitativa para la causa)
def lift_turno(lin, fmt, fase, turno):
    s = RESULT[(lin, fmt)]["s"]; s = s[s.fase == fase]; sen = s[s.senal_X | s.senal_R]
    return round((sen.turno == turno).mean() / (s.turno == turno).mean(), 2) if len(sen) else np.nan

def causa_senal(row):
    r = RESULT[(row.linea, row.formato)]
    lt = lift_turno(row.linea, row.formato, row.fase, row.turno)
    if r["cambio"] and row.semana >= r["regimen_desde"]:
        return ("cambio de nivel (ajuste de setpoint / dosificador)",
                f"media salta desde la semana {r['regimen_desde']} con R̄ estable; lift turno = {lt}",
                "nuevo régimen: se verifica su estabilidad y se recalcula capacidad (sección 3.1)")
    if row.linea in FACTOR_FASE1 and getattr(row, FACTOR_FASE1[row.linea][0]) == FACTOR_FASE1[row.linea][1]:
        return ("se concentra en el turno C; plausibles: calibración del llenador, procedimiento nocturno, temperatura (requiere verificación)",
                f"media y R̄ del turno más altos; lift turno = {lt}",
                "Fase I: excluido de los límites si está fuera; Fase II: investigar el turno C" )
    return ("sin causa asignable identificada",
            f"no se concentra en turno/semana/SKU; lift turno = {lt}",
            "se mantiene en los límites; posible falsa alarma, se sigue monitoreando")

df_senales[["causa_plausible", "evidencia", "decision"]] = pd.DataFrame([causa_senal(r) for r in df_senales.itertuples()], index=df_senales.index)
df_senales.to_csv(RES / "senales_we_cartas_XR.csv", index=False)
print("Señales agrupadas por causa plausible (detalle por señal en senales_we_cartas_XR.csv)\n")
print(df_senales.groupby(["linea","formato","fase","causa_plausible"]).agg(n_senales=("subgrupo","size"), decision=("decision","first")).to_string())
print()

resumen = []
for (lin, fmt), r in RESULT.items():
    s = r["s"]
    for fase in ["I", "II"]:
        t = s[s.fase == fase]
        resumen.append(dict(linea=lin, formato=fmt, fase=fase, n_subgrupos=len(t), senales_X=int(t.senal_X.sum()), senales_R=int(t.senal_R.sum()),
                            WE1=int(t.WE1.sum()), WE2=int(t.WE2.sum()), WE3=int(t.WE3.sum()), WE4=int(t.WE4.sum()),
                            pct_subgrupos_con_senal_X=round(100*t.senal_X.mean(), 1)))
df_res_senales = pd.DataFrame(resumen); df_res_senales.to_csv(RES / "resumen_senales.csv", index=False)
print("Resumen de señales por fase (límites congelados de Fase I)\n"); print(df_res_senales.to_string(index=False))

# Contraste con los campos disponibles: ¿las señales se concentran en algún turno / semana / SKU?
def contraste(s, factor):
    base = s[factor].value_counts(normalize=True) * 100
    sig = s[s.senal_X | s.senal_R][factor].value_counts(normalize=True) * 100
    t = pd.DataFrame({"%_subgrupos": base, "%_senales": sig}).fillna(0)
    t["lift"] = (t["%_senales"] / t["%_subgrupos"]).round(2)
    return t.round(1).sort_index()

filas_c = []
for (lin, fmt), r in RESULT.items():
    s = r["s"]
    for fase in ["I", "II"]:
        s2 = s[s.fase == fase]; nsen = int((s2.senal_X | s2.senal_R).sum())
        print(f"\n=== {lin} · {fmt} L — señales de Fase {fase} ({nsen} de {len(s2)} subgrupos) ===")
        if nsen < 3:
            print("muy pocas señales para contrastar"); continue
        for factor in ["turno", "semana", "sku"]:
            t = contraste(s2, factor); print(f"-- por {factor}"); print(t.to_string())
            for idx, row in t.iterrows(): filas_c.append(dict(linea=lin, formato=fmt, fase=fase, factor=factor, nivel=idx, **row.to_dict()))
pd.DataFrame(filas_c).to_csv(RES / "contraste_senales.csv", index=False)

# Medias y variabilidad por turno y SKU (todo el período) para contrastar causas
rows = []
for (lin, fmt), r in RESULT.items():
    s = r["s"]
    for f in ["turno", "sku"]:
        g = s.groupby(f).agg(X_media=("X", "mean"), R_media=("R", "mean"), n=("X", "size")).round(2); g.insert(0, "agrupado_por", f)
        g.insert(0, "formato", fmt); g.insert(0, "linea", lin); rows.append(g.reset_index().rename(columns={f: "nivel"}))
print("\nMedia de X̄ y R̄ por turno y por SKU (todo el período)\n")
df_turno_sku = pd.concat(rows); df_turno_sku.to_csv(RES / "media_por_turno_y_sku.csv", index=False); print(df_turno_sku.to_string(index=False))


# Bloque E2 17
P0_SUBGRUPO = 1 - (1 - 2*stats.norm.sf(3))**2      # prob. de falsa alarma 3σ por subgrupo (carta X̄ o carta R)

def estabilidad(s):
    # Límites X̄-R recalculados SOLO con el tramo evaluado. Estable = ninguna señal 3σ en X̄ ni en R.
    s = s.sort_values("orden"); xb, rb = s.X.mean(), s.R.mean(); sx = (rb / D2) / np.sqrt(N)
    z = (s.X.values - xb) / sx
    fuera_x = np.abs(z) > 3
    fuera_r = ((s.R > D4*rb) | (s.R < D3*rb)).values
    k = int((fuera_x | fuera_r).sum()); n = len(s)
    p_valor = float(stats.binom.sf(k - 1, n, P0_SUBGRUPO)) if k > 0 else 1.0
    we = reglas_we(z)
    estable_3sigma = bool(k == 0)
    estable_WE = bool((not fuera_r.any()) and (not we.any()))
    return dict(n_subgrupos=n, X_doble_barra=xb, R_barra=rb, senales_3s_X=int(fuera_x.sum()), senales_3s_R=int(fuera_r.sum()),
                senales_WE_informativas=int(we.any(axis=1).sum()),
                senales_WE2_WE4=int(we[:, 1:].any(axis=1).sum()),
                senales_esperadas_azar=round(n*P0_SUBGRUPO, 2),
                p_valor_binomial_complementario=p_valor,
                estable_3sigma=estable_3sigma, estable_WE=estable_WE,
                estable=estable_WE)

filas_e = []; ESTAB = {}; ESTAB_3S = {}
for (lin, fmt), r in RESULT.items():
    s = r["s"]; act = s[s.semana >= r["regimen_desde"]]
    tramos = [("Todo el período", "Todos", s), ("Régimen actual", "Todos", act)]
    tramos += [("Régimen actual", t, act[act.turno == t]) for t in ORDEN_TURNO if (act.turno == t).any()]
    for alcance, turno, g in tramos:
        e = estabilidad(g); ESTAB[(lin, fmt, alcance, turno)] = e["estable_WE"]; ESTAB_3S[(lin, fmt, alcance, turno)] = e["estable_3sigma"]
        filas_e.append(dict(linea=lin, formato=fmt, alcance=alcance, turno=turno,
                            semanas=f"{g.semana.min()}-{g.semana.max()}", **e))
df_estab = pd.DataFrame(filas_e); df_estab.to_csv(RES / "estabilidad_por_tramo.csv", index=False)
print("Estabilidad de cada tramo usado para capacidad (límites recalculados con el propio tramo)\n")
print(df_estab.round(4).to_string(index=False))

# ---- Puntos 3σ que impiden declarar estable un tramo del régimen actual (para investigar en planta) ----
filas_p = []
for (lin, fmt), r in RESULT.items():
    act = r["s"][r["s"].semana >= r["regimen_desde"]]
    for t in ["Todos"] + ORDEN_TURNO:
        g = act if t == "Todos" else act[act.turno == t]
        if not len(g) or ESTAB_3S[(lin, fmt, "Régimen actual", t)]: continue
        xb, rb = g.X.mean(), g.R.mean(); sx = (rb / D2) / np.sqrt(N)
        fuera_x = np.abs((g.X - xb) / sx) > 3; fuera_r = (g.R > D4*rb) | (g.R < D3*rb)
        for _, p in g[fuera_x | fuera_r].iterrows():
            filas_p.append(dict(linea=lin, formato=fmt, tramo=t, subgrupo=p.subgrupo, semana=p.semana, turno=p.turno, sku=p.sku,
                                X=round(p.X, 2), R=round(p.R, 2), carta="X̄" if fuera_x[_] else "R",
                                decision="señal sin causa asignable explicada: el tramo no se declara estable; investigar en planta"))
df_p3 = pd.DataFrame(filas_p); df_p3.to_csv(RES / "puntos_3s_tramos_no_estables.csv", index=False)
print(f"\nSeñales 3σ que impiden declarar estable un tramo del régimen actual: {len(df_p3)}")
if len(df_p3): print(df_p3.to_string(index=False))

# ---- Carta X̄ de verificación: régimen actual de L1 y cada turno de L2 (límites del propio tramo) ----
paneles = [(lin, fmt, t) for (lin, fmt, alc, t) in ESTAB if alc == "Régimen actual" and (t != "Todos" or lin == "L1")]
paneles = [p for p in paneles if not (p[0] == "L1" and p[2] != "Todos")]
fig, axs = plt.subplots(1 + (len(paneles) - 1) // 3, 3, figsize=(16, 3.4 * (1 + (len(paneles) - 1) // 3)), squeeze=False)
for ax, (lin, fmt, t) in zip(axs.flat, paneles):
    r = RESULT[(lin, fmt)]; g = r["s"][r["s"].semana >= r["regimen_desde"]]
    g = (g if t == "Todos" else g[g.turno == t]).sort_values("orden")
    xb, rb = g.X.mean(), g.R.mean(); sx = (rb / D2) / np.sqrt(N); senal = np.abs((g.X.values - xb) / sx) > 3
    k = np.arange(1, len(g) + 1)
    ax.plot(k, g.X, color="gray", lw=0.5); ax.scatter(k, g.X, s=10, color=COLOR_T.get(t, "#2b6cb0"), zorder=3)
    ax.scatter(k[senal], g.X.values[senal], s=45, facecolors="none", edgecolors="red", lw=1.2, zorder=4)
    for v, c in [(xb, "k"), (xb + 3*sx, "r"), (xb - 3*sx, "r")]: ax.axhline(v, color=c, lw=1)
    est = "estable WE" if ESTAB[(lin, fmt, "Régimen actual", t)] else "NO estable WE"
    ax.set_title(f"{lin} · {fmt} L · turno {t} · {est}", fontsize=9, fontweight="bold"); ax.set_ylabel("X̄ (mL)")
for ax in list(axs.flat)[len(paneles):]: ax.axis("off")
fig.suptitle("Estabilidad local: criterio WE completo (círculos = puntos 3σ)", fontweight="bold")
fig.tight_layout(); fig.savefig(FIG / "estabilidad_regimen_actual.png", dpi=130); plt.close("all")


# Bloque E2 19
def capacidad(g, e):
    r = g.groupby("subgrupo").volumen_mL.agg(lambda v: v.max() - v.min())
    sw = r.mean() / D2; x = g.volumen_mL; m = x.mean(); st = x.std(ddof=1)
    LIE, LSE = e.LIE_mL, e.LSE_mL; Qn, T = e.nominal_mL, e.tolerancia_oiml_mL
    return dict(n_subgrupos=len(r), n_botellas=len(x), media=m, sigma_dentro=sw, sigma_total=st,
                Cp=(LSE-LIE)/(6*sw), Cpk=min(LSE-m, m-LIE)/(3*sw),
                Pp=(LSE-LIE)/(6*st), Ppk=min(LSE-m, m-LIE)/(3*st),
                pct_sobre_LSE=100*(x > LSE).mean(), pct_bajo_LIE=100*(x < LIE).mean(),
                pct_fuera_normal=100*(stats.norm.sf((LSE-m)/st) + stats.norm.cdf((LIE-m)/st)),
                pct_bajo_legal=100*(x < e.limite_legal_inferior_mL).mean(),
                pct_bajo_T1=100*(x < Qn - T).mean(), n_bajo_T2=int((x < Qn - 2*T).sum()),
                min_obs=x.min(), media_ge_nominal=bool(m >= e.nominal_mL), shapiro_p=stats.shapiro(x).pvalue,
                asimetria=stats.skew(x))

filas_g, filas_t = [], []
for (lin, fmt), r in RESULT.items():
    e = specs.loc[fmt]; base = d_llenado[(d_llenado.linea == lin) & (d_llenado.formato_L == fmt)]
    actual = base[base.semana_registro >= r["regimen_desde"]]
    for alcance, g in [("Todo el período", base), ("Régimen actual", actual)]:
        filas_g.append(dict(linea=lin, formato=fmt, alcance=alcance, turno="Todos", semanas=f"{g.semana_registro.min()}-{g.semana_registro.max()}",
                            estable=ESTAB[(lin, fmt, alcance, "Todos")], estable_3sigma=ESTAB_3S[(lin, fmt, alcance, "Todos")], **capacidad(g, e)))
    for t in ORDEN_TURNO:
        gt = actual[actual.turno == t]
        if len(gt): filas_t.append(dict(linea=lin, formato=fmt, turno=t, alcance="Régimen actual",
                                        estable=ESTAB[(lin, fmt, "Régimen actual", t)], estable_3sigma=ESTAB_3S[(lin, fmt, "Régimen actual", t)], **capacidad(gt, e)))
df_cap = pd.DataFrame(filas_g); df_cap_t = pd.DataFrame(filas_t)
for d in (df_cap, df_cap_t): d["uso"] = np.where(d.estable, "capacidad", "solo descriptiva (señales Western Electric)")
df_cap.to_csv(RES / "capacidad_global.csv", index=False); df_cap_t.to_csv(RES / "capacidad_por_turno.csv", index=False)

cols = ["linea","formato","alcance","semanas","estable_3sigma","estable","uso","media","sigma_dentro","sigma_total","Cp","Cpk","Pp","Ppk","pct_sobre_LSE","pct_bajo_LIE"]
print("CAPACIDAD GLOBAL (especificación de ingeniería LIE/LSE)\n"); print(df_cap[cols].round(3).to_string(index=False))
print("\nNormalidad de las observaciones individuales (Shapiro-Wilk) y % fuera de especificación predicho por el modelo normal vs observado\n")
print(df_cap.assign(obs_fuera=lambda d: d.pct_sobre_LSE + d.pct_bajo_LIE)[["linea","formato","alcance","shapiro_p","asimetria","pct_fuera_normal","obs_fuera"]].round(4).to_string(index=False))
print("\nCAPACIDAD DESAGREGADA POR TURNO (régimen actual)\n")
print(df_cap_t[["linea","formato","turno","estable_3sigma","estable","uso","n_subgrupos","media","sigma_dentro","Cp","Cpk","Pp","Ppk","pct_sobre_LSE"]].round(3).to_string(index=False))

# ---- Lectura de la normalidad (generada desde los datos) ----
print("\nLectura de normalidad:")
for _, c in df_cap[df_cap.alcance == "Régimen actual"].iterrows():
    obs = c.pct_sobre_LSE + c.pct_bajo_LIE; dif = obs - c.pct_fuera_normal
    print(f"  {c.linea} {c.formato} L: Shapiro p = {c.shapiro_p:.3f} ({'se rechaza' if c.shapiro_p < 0.05 else 'no se rechaza'} normalidad), "
          f"asimetría = {c.asimetria:+.2f}; % fuera observado = {obs:.2f} vs normal = {c.pct_fuera_normal:.2f} "
          f"({'el modelo normal SUBESTIMA la cola' if dif > 0.5 else 'el modelo normal es una aproximación razonable'}).")
print("  Con cientos de botellas Shapiro-Wilk rechaza desviaciones pequeñas; lo relevante para decidir es si la traducción a % fuera de"
      " especificación (que supone normalidad) coincide con lo observado. Por eso se reporta siempre el % OBSERVADO, no solo el predicho.")


# Bloque E2 20
# ---- Límite legal (OIML R87). Para cada lote: (1) media ≥ nominal; (2) ≤ 2,5 % de unidades bajo Qn − T (T1);
#      (3) ninguna unidad bajo Qn − 2T (T2). El campo limite_legal_inferior_mL del CSV corresponde a Qn − T (verificado en §1). ----
leg = df_cap[df_cap.alcance == "Régimen actual"][["linea","formato","media","min_obs","media_ge_nominal","pct_bajo_T1","n_bajo_T2"]].copy()
leg["Qn_menos_T"] = leg.formato.map(specs.nominal_mL - specs.tolerancia_oiml_mL)
leg["Qn_menos_2T"] = leg.formato.map(specs.nominal_mL - 2*specs.tolerancia_oiml_mL)
leg["cumple_media"] = leg.media_ge_nominal
leg["cumple_T1"] = leg.pct_bajo_T1 <= PCT_MAX_T1
leg["cumple_T2"] = leg.n_bajo_T2 == 0
leg["cumple_legal"] = leg.cumple_media & leg.cumple_T1 & leg.cumple_T2
leg.to_csv(RES / "verificacion_oiml_r87.csv", index=False)
print("Verificación del límite legal OIML R87 (régimen actual)\n"); print(leg.round(2).to_string(index=False))

# ---- Pregunta de decisión: ¿qué acción corrige cada situación? media (recentrar) vs variabilidad ----
# Ambas columnas usan σ DENTRO (capacidad potencial: el proceso estable y centrado). El % fuera observado es el dato real.
filas = []
for _, c in pd.concat([df_cap[df_cap.alcance == "Régimen actual"], df_cap_t]).iterrows():
    e = specs.loc[c.formato]; w = e.LSE_mL - e.LIE_mL
    sig_obj = w / (6 * CP_OBJETIVO)
    fuera_centrado = 100 * 2 * stats.norm.sf((e.LSE_mL - e.nominal_mL) / c.sigma_dentro)
    filas.append(dict(linea=c.linea, formato=c.formato, turno=c.turno, estable=c.estable, Cpk_actual=c.Cpk, Cp_potencial_si_se_centra=c.Cp,
                      alcanza_1_33_solo_recentrando=c.Cp >= CP_OBJETIVO,
                      pct_fuera_espec_observado=c.pct_sobre_LSE + c.pct_bajo_LIE, pct_fuera_espec_si_se_centra=fuera_centrado,
                      reduccion_sigma_necesaria_pct=max(0.0, 100*(1 - sig_obj/c.sigma_dentro)),
                      desplazamiento_media_mL=c.media - e.nominal_mL))
df_acc = pd.DataFrame(filas); df_acc.to_csv(RES / "acciones_media_vs_variabilidad.csv", index=False)
print("\nAcción sobre la MEDIA (recentrar al nominal) vs sobre la VARIABILIDAD (reducir sigma) · σ dentro en ambas\n"); print(df_acc.round(3).to_string(index=False))


# Bloque E2 23
at = d_atributos.copy()
at["p"] = at.n_defectuosas / at.n_inspeccionadas
at = at.sort_values(["linea", "fecha", "turno", "sku"]).reset_index(drop=True)
at["orden"] = at.groupby("linea").cumcount() + 1
SEM_FASE1_P = 8

def es_evento(df):
    # True para las inspecciones que pertenecen al evento especial identificado (línea y semana).
    return pd.Series([s in EVENTO_ATRIBUTOS.get(l, []) for l, s in zip(df.linea, df.semana_registro)], index=df.index)

def limites_p(f1):
    # p̄ de Fase I ponderado por unidades inspeccionadas, excluyendo SOLO el evento especial con causa asignable.
    c = f1[~es_evento(f1)]
    pb = c.n_defectuosas.sum() / c.n_inspeccionadas.sum()
    return pb, len(f1) - len(c)

PRES = {}; filas_rho = []
for lin, g in at.groupby("linea"):
    g = g.copy(); f1 = g[g.semana_registro <= SEM_FASE1_P]
    pb, n_dep = limites_p(f1)
    sd = np.sqrt(pb * (1 - pb) / g.n_inspeccionadas)
    g["CL"] = pb; g["UCL"] = pb + 3*sd; g["LCL"] = np.maximum(0, pb - 3*sd)
    g["fase"] = np.where(g.semana_registro <= SEM_FASE1_P, "I", "II")
    g["fuera_3s"] = (g.p > g.UCL) | (g.p < g.LCL)
    sign = np.sign(g.p - pb).values; run8 = np.zeros(len(g), bool)
    for i in range(7, len(g)): run8[i] = abs(sign[i-7:i+1].sum()) == 8
    g["run8"] = run8; g["senal"] = g.fuera_3s | g.run8
    PRES[lin] = dict(g=g, pb=pb, n_dep=n_dep)
    rho_total = g.n_defectuosas.sum() / g.n_inspeccionadas.sum()
    ok = g[~es_evento(g)]; rho_base = ok.n_defectuosas.sum() / ok.n_inspeccionadas.sum()
    filas_rho.append(dict(linea=lin, n_puntos=len(g), p_barra_faseI=pb, inspecciones_evento_excluidas=n_dep,
                          senales_faseI=int(g[g.fase == "I"].senal.sum()), senales_faseII=int(g[g.fase == "II"].senal.sum()),
                          senales_fuera_del_evento=int((g.senal & ~es_evento(g)).sum()),
                          rho_total_diez_semanas=rho_total, rho_sin_evento_especial=rho_base))
df_rho = pd.DataFrame(filas_rho)
print("Carta p por línea (límites de Fase I congelados) y tasa de merma\n"); print(df_rho.round(4).to_string(index=False))

fig, axs = plt.subplots(2, 1, figsize=(12, 7))
for ax, (lin, d) in zip(axs, PRES.items()):
    g = d["g"]; ax.plot(g.orden, g.p*100, color="gray", lw=0.5, zorder=2); ax.scatter(g.orden, g.p*100, s=14, color="#2b6cb0", zorder=3)
    ax.step(g.orden, g.UCL*100, where="mid", color="r"); ax.step(g.orden, g.LCL*100, where="mid", color="r")
    ax.axhline(d["pb"]*100, color="k"); s_ = g[g.senal]; ax.scatter(s_.orden, s_.p*100, s=60, facecolors="none", edgecolors="red", lw=1.3, zorder=4)
    c = g[g.fase == "I"].orden.max() + 0.5; ax.axvline(c, color="purple", ls="-.", lw=1); ax.axvspan(c, g.orden.max()+1, color="purple", alpha=0.05)
    ax.set_title(f"Carta p · {lin} · p̄ (Fase I sin evento especial) = {d['pb']*100:.2f}%", fontweight="bold"); ax.set_ylabel("% defectuosas")
axs[1].set_xlabel("Inspección de fin de turno (orden temporal)  ·  zona sombreada = Fase II")
fig.tight_layout(); fig.savefig(FIG / "carta_p_por_linea.png", dpi=130); plt.close("all")


# Bloque E2 24
# ---- Señales de la carta p: contraste con semana, turno, SKU y causa ----
sen_p = pd.concat([d["g"].assign(linea=lin) for lin, d in PRES.items()])
sen_p = sen_p[sen_p.senal][["linea","fase","fecha","semana_registro","turno","sku","n_inspeccionadas","n_defectuosas","p","causa_principal","fuera_3s","run8"]]
sen_p["decision"] = np.where(es_evento(sen_p), "evento especial (semana con causa asignable): excluido de p̄ y de ρ base",
                             "sin causa común identificada: se mantiene en p̄ y en ρ")
sen_p.to_csv(RES / "senales_carta_p.csv", index=False)
print("Señales de la carta p:", len(sen_p)); print(sen_p.round(4).to_string(index=False))

for lin, d in PRES.items():
    g = d["g"]; sig = g[g.senal]
    if len(sig) == 0: print(f"\n{lin}: sin señales"); continue
    print(f"\n=== {lin}: % de señales por semana vs % de inspecciones ===")
    t = pd.DataFrame({"%_inspecciones": g.semana_registro.value_counts(normalize=True)*100, "%_señales": sig.semana_registro.value_counts(normalize=True)*100}).fillna(0).round(1).sort_index()
    print(t.T.to_string())
    print("\ncausas en las señales:", sig.groupby("causa_principal").n_defectuosas.sum().to_dict())
    wk = g.groupby("semana_registro").apply(lambda x: 100*x.n_defectuosas.sum()/x.n_inspeccionadas.sum()).round(2)
    print("% defectuosas por semana:", wk.to_dict())


# Bloque E2 25
# ---- Pareto de causas de defecto (se excluye la categoría 'Sin defectos', que no es una causa) ----
dd = d_atributos[d_atributos.causa_principal != "Sin defectos"]
def tabla_pareto(df):
    p = df.groupby("causa_principal").n_defectuosas.sum().sort_values(ascending=False)
    t = pd.DataFrame({"Frecuencia": p}); t["% del total"] = (100*p/p.sum()).round(1); t["% acumulado"] = (100*p.cumsum()/p.sum()).round(1); return t
par_g = tabla_pareto(dd); par_l = {l: tabla_pareto(dd[dd.linea == l]) for l in ["L1", "L2"]}
par_g.to_csv(RES / "pareto_global.csv")
pd.concat({l: t for l, t in par_l.items()}).to_csv(RES / "pareto_por_linea.csv")
print("Pareto global\n"); print(par_g.to_string())
fig, axs = plt.subplots(1, 3, figsize=(16, 4.5))
for ax, (nombre, t) in zip(axs, [("Global", par_g), ("L1", par_l["L1"]), ("L2", par_l["L2"])]):
    ax.bar(t.index, t["Frecuencia"], color="#2b5c8f", alpha=0.85); ax.tick_params(axis="x", rotation=30)
    ax.set_ylabel("Unidades defectuosas"); ax2 = ax.twinx(); ax2.plot(t.index, t["% acumulado"], color="#d95f02", marker="D")
    ax2.axhline(80, color="gray", ls="--"); ax2.set_ylim(0, 105); ax2.set_ylabel("% acumulado"); ax.set_title(f"Pareto de causas · {nombre}", fontweight="bold")
fig.tight_layout(); fig.savefig(FIG / "pareto_causas.png", dpi=130); plt.close("all")


# Bloque E2 27
nom = specs.nominal_mL
med_actual = df_cap[df_cap.alcance == "Régimen actual"].set_index("formato").media
sobrell_fmt = (med_actual - nom).clip(lower=0)         # mL por botella

# ---- Demanda anual estimada (no ventas censuradas), con supuestos compatibles con la Parte 1B ----
# Censura: demanda = venta·7/(7 − días sin stock). Error de unidad: venta > 4× mediana de las 13 semanas previas
# y divisible por botellas/caja → se divide. Faltantes: se omiten al promediar. La Parte 1C contrasta este
# volumen con la demanda transformada de 1B.
filas_d = []
for sku, g in d_demanda.sort_values("semana").groupby("sku"):
    bot = maestro.set_index("sku").botellas_por_caja[sku]; previas = []
    for row in g.itertuples():
        v = row.ventas_cajas; med = np.nanmedian(previas[-13:]) if len(previas) >= 6 else np.nan
        if np.isfinite(v) and np.isfinite(med) and med > 0 and v > 4*med and float(v / bot).is_integer():
            v = v / bot                                           # posible error de unidad (botellas en vez de cajas)
        d_est = v * 7 / (7 - row.dias_sin_stock) if np.isfinite(v) and np.isfinite(row.dias_sin_stock) else np.nan
        filas_d.append(dict(sku=sku, semana=row.semana, demanda_estimada=d_est)); previas.append(v)
dem = pd.DataFrame(filas_d); fuente_dem = "reconstrucción con los supuestos de censura y unidad de la Parte 1B"
dem_anual = (dem.groupby("sku").demanda_estimada.mean() * 52).rename("cajas_anio")   # media semanal (faltantes omitidos) × 52
ventas_anual = (d_demanda.groupby("sku").ventas_cajas.sum() / (d_demanda.semana.nunique() / 52.0)).rename("ventas_crudas_anio")
print("Volumen anual desde:", fuente_dem)

rho_lin = df_rho.set_index("linea").rho_sin_evento_especial
sob = maestro.merge(dem_anual, on="sku").merge(ventas_anual, on="sku")
sob["cajas_producidas_anio"] = sob.cajas_anio / (1 - sob.linea_envasado.map(rho_lin))   # se llenan también las que se descartan
sob["sobrellenado_mL_bot"]   = sob.formato_L.map(sobrell_fmt)
sob["litros_extra_por_caja"] = sob.botellas_por_caja * sob.sobrellenado_mL_bot / 1000
sob["litros_regalados_anio"] = sob.cajas_producidas_anio * sob.litros_extra_por_caja
sob["clp_por_litro"]         = sob.costo_variable_caja_clp / sob.litros_por_caja
sob["clp_regalados_anio"]    = sob.litros_regalados_anio * sob.clp_por_litro
sob.to_csv(RES / "sobrellenado_por_sku.csv", index=False)

df_sob = (sob.groupby("formato_L").agg(sobrellenado_mL_bot=("sobrellenado_mL_bot", "first"), litros_extra_por_caja=("litros_extra_por_caja", "first"),
          cajas_anio=("cajas_anio", "sum"), cajas_producidas_anio=("cajas_producidas_anio", "sum"), litros_regalados_anio=("litros_regalados_anio", "sum"), clp_regalados_anio=("clp_regalados_anio", "sum")).reset_index())
df_sob["MM_CLP_anio"] = df_sob.clp_regalados_anio / 1e6
tot = dict(litros=df_sob.litros_regalados_anio.sum(), clp=df_sob.clp_regalados_anio.sum())
print("Sobrellenado por formato (régimen actual)\n"); print(df_sob.round(4).to_string(index=False))
print(f"\nTOTAL: {tot['litros']:,.0f} litros/año regalados  =  ${tot['clp']/1e6:,.2f} millones CLP/año (a costo variable; cota superior, ver supuesto)")
df_sob.to_csv(RES / "sobrellenado_por_formato.csv", index=False)

# ---- ¿Cuánto aporta cada turno? (participación = % de subgrupos del turno en el régimen actual) ----
filas = []
for (lin, fmt), r in RESULT.items():
    s = r["s"]; s = s[s.semana >= r["regimen_desde"]]
    cajas = df_sob.set_index("formato_L").loc[fmt, "cajas_producidas_anio"]
    clp_l = (sob[sob.formato_L == fmt].eval("cajas_producidas_anio*clp_por_litro").sum()) / sob[sob.formato_L == fmt].cajas_producidas_anio.sum()
    bot = maestro[maestro.formato_L == fmt].botellas_por_caja.iloc[0]
    for t, gt in d_llenado[(d_llenado.linea == lin) & (d_llenado.formato_L == fmt) & (d_llenado.semana_registro >= r["regimen_desde"])].groupby("turno"):
        part = (s.turno == t).mean(); ov = max(0.0, gt.volumen_mL.mean() - nom[fmt])
        filas.append(dict(linea=lin, formato=fmt, turno=t, participacion_pct=100*part, sobrellenado_mL=ov,
                          litros_anio=cajas*part*bot*ov/1000, MM_CLP_anio=cajas*part*bot*ov/1000*clp_l/1e6))
df_sob_t = pd.DataFrame(filas); df_sob_t.to_csv(RES / "sobrellenado_por_turno.csv", index=False)
# Sensibilidad: si en vez del régimen actual se usara la media de todo el período
med_todo = df_cap[df_cap.alcance == "Todo el período"].set_index("formato").media
ov_todo = (med_todo - nom).clip(lower=0)
tot_todo = (sob.assign(ov=sob.formato_L.map(ov_todo)).eval("cajas_producidas_anio*botellas_por_caja*ov/1000*clp_por_litro")).sum()
tot_ventas = (sob.eval("ventas_crudas_anio*litros_extra_por_caja*clp_por_litro")).sum()
print(f"Sensibilidad: con la media de todo el período (mezcla de regímenes en L1) el costo sería ${tot_todo/1e6:,.1f} MM CLP/año; "
      f"el régimen actual de L1 (+{sobrell_fmt[0.5]:.1f} mL) es el que debe usarse hacia adelante.")
print(f"Sensibilidad: con ventas crudas (censuradas y con posibles errores de unidad) en vez de demanda estimada sería ${tot_ventas/1e6:,.1f} MM CLP/año.")
print("\nSobrellenado por turno\n"); print(df_sob_t.round(3).to_string(index=False))
print(f"\nSuma por turnos: ${df_sob_t.MM_CLP_anio.sum():,.2f} MM CLP (debe coincidir con el total: ${tot['clp']/1e6:,.2f} MM CLP)")


# Bloque E2 29
# ρℓ: se traspasa la tasa SIN el evento especial con causa asignable (semana 8 de L2, EVENTO_ATRIBUTOS)
# y se entrega también la tasa total de las diez semanas como escenario conservador para la sensibilidad de la Entrega 2.
trasp_rho = df_rho[["linea", "rho_sin_evento_especial", "rho_total_diez_semanas"]].rename(
    columns={"linea": "Línea", "rho_sin_evento_especial": "rho_base (usar en E2)", "rho_total_diez_semanas": "rho_conservador (sensibilidad)"})
trasp_sob = df_sob[["formato_L", "sobrellenado_mL_bot", "litros_extra_por_caja"]].rename(
    columns={"formato_L": "Formato (L)", "sobrellenado_mL_bot": "Sobrellenado medio (mL/botella)", "litros_extra_por_caja": "Litros de jarabe extra por caja"})
trasp_rho.to_csv(RES / "traspaso_E2_rho.csv", index=False); trasp_sob.to_csv(RES / "traspaso_E2_sobrellenado.csv", index=False)
print("Tasa de merma efectiva ρℓ\n"); print(trasp_rho.round(4).to_string(index=False))
print("\nSobrellenado medio y consumo adicional de mezcla\n"); print(trasp_sob.round(4).to_string(index=False))
print("\nPendientes de la Parte B (pronóstico): d̂_it (t=1..13) y σ̂_{i,h} por SKU y horizonte.")


# Bloque E2 31
checks = {}
# 1) La Fase I precede temporalmente a la Fase II en cada combinación
checks["Fase I termina antes de que empiece Fase II"] = all(
    r["s"][r["s"].fase == "I"].semana.max() < r["s"][r["s"].fase == "II"].semana.min() for r in RESULT.values())
# 2) Los límites congelados se reproducen usando exclusivamente filas de Fase I
ok2 = True
for (lin, fmt), r in RESULT.items():
    s0 = sub[(sub.linea == lin) & (sub.formato == fmt)]
    l2 = limites_fase1(s0[s0.semana <= r["f1_max"]])
    ok2 &= np.isclose(l2["xb"], r["lim"]["xb"]) and np.isclose(l2["rb"], r["lim"]["rb"])
checks["Límites = f(solo Fase I)"] = bool(ok2)
# 3) Contaminar adrede la Fase II no altera los límites (detecta fuga temporal)
ok3 = True
for (lin, fmt), r in RESULT.items():
    s0 = sub[(sub.linea == lin) & (sub.formato == fmt)].copy()
    s0.loc[s0.semana > r["f1_max"], ["X", "R"]] *= 1.5
    l3 = limites_fase1(s0[s0.semana <= r["f1_max"]])
    ok3 &= np.isclose(l3["xb"], r["lim"]["xb"]) and np.isclose(l3["ucl_r"], r["lim"]["ucl_r"])
checks["Límites invariantes ante cambios en Fase II"] = bool(ok3)
# 4) La detección de cambio de nivel usa solo semanas <= 8
ok4 = True
for (lin, fmt), r in RESULT.items():
    s0 = sub[(sub.linea == lin) & (sub.formato == fmt)].copy(); s0.loc[s0.semana > SEM_FASE1_MAX, ["X", "R"]] *= 2
    ok4 &= detectar_cambio_nivel(s0)[1] == r["k"]
checks["Detección de cambio de nivel no usa semanas 9-10"] = bool(ok4)
# 5) Carta p: p̄ de Fase I no depende de Fase II
ok5 = True
for lin, d in PRES.items():
    a = at[at.linea == lin].copy(); a.loc[a.semana_registro > SEM_FASE1_P, "n_defectuosas"] = 0   # contaminar Fase II
    ok5 &= np.isclose(limites_p(a[a.semana_registro <= SEM_FASE1_P])[0], d["pb"])
checks["p̄ de Fase I independiente de Fase II"] = bool(ok5)
# 6) Especificación de ingeniería usada (no OIML) en capacidad
checks["Capacidad usa LIE/LSE (no tolerancia OIML)"] = bool(((specs.LSE_mL - specs.LIE_mL) != 2*specs.tolerancia_oiml_mL).all())
# 7) Determinismo: dos ejecuciones de los límites dan exactamente lo mismo
a = limites_fase1(sub[(sub.linea == "L1") & (sub.semana <= RESULT[("L1", 0.5)]["f1_max"])]); b = limites_fase1(sub[(sub.linea == "L1") & (sub.semana <= RESULT[("L1", 0.5)]["f1_max"])])
checks["Resultados deterministas"] = (a["xb"] == b["xb"]) and (a["rb"] == b["rb"])
# 8) Coherencia de cifras económicas
checks["Suma por turno = total por formato"] = bool(np.isclose(df_sob_t.MM_CLP_anio.sum(), tot["clp"]/1e6, rtol=1e-6))
# 9) Reglas WE: la señal se marca en el punto que completa el patrón y del mismo lado
we_a = reglas_we([0.0, 2.5, 2.4, 0.2]); we_b = reglas_we([0.0, 2.5, -2.4, 0.2]); we_c = reglas_we([0.0, 1.5, 1.2, 0.3, 1.1, 1.4])
checks["WE2 = 2 de 3 > 2σ mismo lado; WE3 = 4 de 5 > 1σ mismo lado"] = bool(we_a[3, 1] and not we_b[3, 1] and we_c[5, 2])
# 10) Solo se excluyen de la Fase I subgrupos con causa asignable; ρ base excluye solo el evento especial
checks["Exclusiones de Fase I tienen causa asignable"] = bool(all(tiene_causa(sub[sub.subgrupo.isin(r["lim"]["quitados"])], lin).all()
                                                                 for (lin, fmt), r in RESULT.items()))
checks["ρ base excluye solo el evento especial"] = bool(all(
    np.isclose(df_rho.set_index("linea").loc[lin, "rho_sin_evento_especial"],
               d["g"][~es_evento(d["g"])].n_defectuosas.sum() / d["g"][~es_evento(d["g"])].n_inspeccionadas.sum()) for lin, d in PRES.items()))
# 11) Capacidad solo se declara como tal en tramos estables
checks["Criterio 3σ auditable"] = bool(((df_estab.senales_3s_X + df_estab.senales_3s_R == 0) == df_estab.estable_3sigma).all())
checks["Criterio WE más exigente que 3σ"] = bool((~df_estab.estable_WE | df_estab.estable_3sigma).all())
checks["Exclusiones auditadas con causa física no confirmada"] = bool(not df_exclusiones_auditadas.causa_fisica_confirmada.any())
checks["Filas 'capacidad' corresponden a tramos estables"] = bool((pd.concat([df_cap, df_cap_t]).query("uso == 'capacidad'").estable).all())
# 12) OIML: el límite legal del CSV es Qn − T
checks["Límite legal del CSV = Qn − T"] = bool(np.isclose(specs.limite_legal_inferior_mL, specs.nominal_mL - specs.tolerancia_oiml_mL).all())
# 13) Archivos de resultados generados
esperados = ["limites_control.csv","capacidad_global.csv","capacidad_por_turno.csv","senales_we_cartas_XR.csv","senales_carta_p.csv","pareto_global.csv",
             "sobrellenado_por_formato.csv","traspaso_E2_rho.csv","traspaso_E2_sobrellenado.csv","estabilidad_por_tramo.csv",
             "verificacion_oiml_r87.csv","subgrupos_depurados_faseI.csv", "sensibilidad_fase1_y_depuracion.csv", "auditoria_exclusiones_faseI.csv"]
checks["Todos los CSV de resultados existen"] = all((RES / f).exists() for f in esperados)
print(pd.Series(checks).to_string())
assert all(checks.values()), "Falló alguna verificación"
print("\nTodas las verificaciones pasaron.")


# Bloque E2 33
act = df_cap[df_cap.alcance == "Régimen actual"].set_index(["linea", "formato"])
print("PREGUNTA DE DECISIÓN — ¿se puede estar bajo control y ser incapaz?  Sí, conceptualmente. Evaluación de BdM:\n")
print("Por combinación (la capacidad global solo se interpreta si el tramo es estable):")
for (lin, fmt), c in act.iterrows():
    a = df_acc[(df_acc.linea == lin) & (df_acc.formato == fmt) & (df_acc.turno == "Todos")].iloc[0]
    print(f"  {lin} {fmt} L ({'estable' if c.estable else 'NO estable → solo descriptivo'}): media {c.media:.1f} mL "
          f"({c.media - specs.loc[fmt].nominal_mL:+.1f} sobre nominal) · Cpk={c.Cpk:.2f}, Ppk={c.Ppk:.2f} · "
          f"{c.pct_sobre_LSE:.1f}% de botellas sobre LSE · Cp potencial centrando={a.Cp_potencial_si_se_centra:.2f} · "
          f"{'recentrar basta' if a.alcanza_1_33_solo_recentrando else 'hay que reducir σ ≈ %.0f%%' % a.reduccion_sigma_necesaria_pct}")
print("\nCapacidad por turno sin señales WE1-WE4 ni puntos fuera en R (criterio completo):")
estables_we = df_acc[(df_acc.turno != "Todos") & df_acc.estable]
if len(estables_we) == 0:
    print("  Ningún turno satisface todas las reglas WE: no se declara capacidad predictiva a partir de estos tramos.")
for _, a in estables_we.iterrows():
    print(f"  {a.linea} {a.formato} L turno {a.turno}: Cpk={a.Cpk_actual:.2f} · Cp centrando={a.Cp_potencial_si_se_centra:.2f} · "
          f"{'recentrar basta' if a.alcanza_1_33_solo_recentrando else 'reducir σ ≈ %.0f%%' % a.reduccion_sigma_necesaria_pct}")
ine = df_cap_t[~df_cap_t.estable]
if len(ine): print("Tramos con señales Western Electric (capacidad solo descriptiva): " + "; ".join(f"{r.linea} {r.formato} L turno {r.turno}" for _, r in ine.iterrows()))
print(f"\nLímite legal OIML R87: cumple en {int(leg.cumple_legal.sum())} de {len(leg)} combinaciones · máx. % bajo Qn−T = {leg.pct_bajo_T1.max():.2f}% "
      f"(tope {PCT_MAX_T1}%) · unidades bajo Qn−2T = {int(leg.n_bajo_T2.sum())} -> BdM cumple la ley, pero regala producto y se sale de su LSE."
      if leg.cumple_legal.all() else f"\nLímite legal OIML R87: NO cumple en {int((~leg.cumple_legal).sum())} combinaciones (ver verificacion_oiml_r87.csv).")
for (lin, fmt), gt in df_cap_t.groupby(["linea", "formato"]):
    p = gt.sort_values("Cpk").iloc[0]
    print(f"Peor turno en {lin} {fmt} L: {p.turno}  Cpk={p.Cpk:.2f}, {p.pct_sobre_LSE:.1f}% de botellas sobre LSE.")
print(f"\nSobrellenado: {tot['litros']:,.0f} L/año regalados = ${tot['clp']/1e6:,.1f} MM CLP/año a costo variable (cota superior).")
tt = df_sob_t.groupby("turno").MM_CLP_anio.sum().round(2).to_dict(); print("Por turno (MM CLP/año):", tt)
print("\nMerma: ρ_L1 = %.2f%% · ρ_L2 = %.2f%% (base, sin el evento de la semana 8) / %.2f%% (conservador)." % (100*df_rho.set_index('linea').loc['L1','rho_sin_evento_especial'],
      100*df_rho.set_index('linea').loc['L2','rho_sin_evento_especial'], 100*df_rho.set_index('linea').loc['L2','rho_total_diez_semanas']))
print("Pareto global: " + "; ".join(f"{i} {r['% del total']}%" for i, r in par_g.head(3).iterrows()) + f" (las 3 primeras suman {par_g['% acumulado'].iloc[2]}%).")


# Bloque E2 36
# Parámetros y carpetas específicos de la Parte 1B.
SEED = 20261014
random.seed(SEED)
np.random.seed(SEED)
rng = np.random.default_rng(SEED)

CFG = {
    "semilla": SEED,
    "m": 52,                    # Ciclo estacional anual aproximado en semanas.
    "h": 13,                    # Semanas que pronosticamos de una sola vez.
    "fin_desarrollo": 136,     # Último dato permitido en la selección.
    "origenes_desarrollo": list(range(104, 124)),
    "origenes_prueba": list(range(136, 144)),
    "ventana_proporciones": 52,
    "recuperacion_censura": 1.0,
    "corregir_unidades": True,
    "pesos": {"SKU": 0.60, "Familia": 0.25, "Planta": 0.15},
    "commit_fuentes": COMMIT_DATOS,
}

SAL = Path.cwd() / "salidas_avance1b"
CRUDOS = SAL / "datos_crudos"
TAB = SAL / "tablas"
FIG = SAL / "figuras"

for carpeta in [CRUDOS, TAB, FIG]:
    carpeta.mkdir(parents=True, exist_ok=True)

AVISOS = []  # Registro de problemas de ajuste: nunca ocultamos un fallback.
plt.rcParams.update({
    "figure.dpi": 110,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.alpha": 0.18,
})
pd.set_option("display.max_columns", 18)



# Bloque E2 37
def tabla(df, nombre, mostrar=True, max_filas=18):
    """Guarda el CSV completo; solo limita las filas visibles en pantalla."""
    df.to_csv(TAB / f"{nombre}.csv", index=False, encoding="utf-8")
    if mostrar:
        display(df.head(max_filas).round(4))
        if len(df) > max_filas:
            print(f"{len(df)} filas completas en tablas/{nombre}.csv")
    return df


def figura(fig, nombre):
    """Muestra una figura y también la exporta como PNG."""
    fig.tight_layout()
    fig.savefig(FIG / f"{nombre}.png", dpi=180, bbox_inches="tight")
    plt.close("all")
    plt.close(fig)


def guardar_json(obj, nombre):
    """Guarda resultados y parámetros en un archivo JSON."""
    destino = SAL / nombre
    destino.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str),
                       encoding="utf-8")


# Registrar la configuración antes de mirar la prueba.
guardar_json(CFG, "configuracion.json")
print("Los resultados se guardarán en:", SAL)



# Bloque E2 39
# La Parte 1B lee los mismos archivos ya validados para 1A.
HASH_ESPERADO = {
    nombre: HUELLAS_DATOS[nombre]
    for nombre in ('demanda_semanal.csv', 'maestro_sku.csv', 'metadatos.json')
}
CONEXIONES = []
for nombre_archivo in HASH_ESPERADO:
    contenido = (DATA / nombre_archivo).read_bytes()
    (CRUDOS / nombre_archivo).write_bytes(contenido)
    CONEXIONES.append({
        "archivo": nombre_archivo,
        "origen": "Datos oficiales verificados",
        "sha256": HUELLAS_DATOS[nombre_archivo],
        "url_fuente": (
            "https://raw.githubusercontent.com/LuisRojo-Gonzalez/Operations-Management/"
            f"{COMMIT_DATOS}/CaseStudy/Datos/{nombre_archivo}"
        ),
    })
tabla(pd.DataFrame(CONEXIONES), "fuentes_datos")



# Bloque E2 41
ventas = pd.read_csv(CRUDOS / "demanda_semanal.csv", parse_dates=["fecha_lunes"])
maestro = pd.read_csv(CRUDOS / "maestro_sku.csv")
meta = json.loads((CRUDOS / "metadatos.json").read_text(encoding="utf-8"))

SKUS = sorted(maestro.sku)
FAMILIAS = sorted(maestro.familia.unique())
FAM = maestro.set_index("sku").familia.to_dict()
BOTELLAS = maestro.set_index("sku").botellas_por_caja.to_dict()

NODOS = ["PLANTA"] + ["FAM_" + familia for familia in FAMILIAS] + SKUS
NIVEL = {
    nodo: "SKU" if nodo in SKUS else "Planta" if nodo == "PLANTA" else "Familia"
    for nodo in NODOS
}
calendario = (
    ventas[["semana", "fecha_lunes"]]
    .drop_duplicates()
    .sort_values("semana")
    .set_index("semana")
    .fecha_lunes
)

print("Columnas disponibles:", ventas.columns.tolist())
display(ventas.head())



# Bloque E2 42
# Si falla alguna regla básica de integridad, la ejecución se detiene.
assert len(ventas) == 156 * 9 and len(SKUS) == 9
assert not ventas.duplicated(["sku", "semana"]).any()
assert ventas.groupby("sku").semana.apply(
    lambda semanas: sorted(semanas) == list(range(1, 157))
).all()
assert (calendario.diff().dropna() == pd.Timedelta(days=7)).all()
assert (ventas.fecha_lunes.dt.dayofweek == 0).all()
assert ventas.ventas_cajas.dropna().ge(0).all()
assert ventas.dias_sin_stock.dropna().between(0, 6).all(), (
    "Con 7 días sin stock no es posible dividir por días disponibles."
)
assert ventas.promocion.isin([0, 1]).all()
assert ventas.precio_efectivo_clp.gt(0).all()
assert ventas.sku.isin(SKUS).all()

print(f"Datos válidos: {len(ventas)} filas, {len(SKUS)} SKU y {len(FAMILIAS)} familias.")
tabla(ventas.isna().sum().rename_axis("columna").reset_index(name="faltantes"),
      "integridad_faltantes")


# Bloque E2 44
desarrollo = ventas[ventas.semana <= CFG['fin_desarrollo']].copy()

fig, axes = plt.subplots(3, 3, figsize=(15, 9), sharex=True, sharey=True)

for ax, sku in zip(axes.flat, SKUS):
    g = desarrollo[desarrollo.sku == sku]
    ax.plot(g.fecha_lunes, g.ventas_cajas, lw=1, color='#24496b', label='Venta registrada')
    p = g[g.promocion == 1]
    ax.scatter(p.fecha_lunes, p.ventas_cajas, s=12, color='#d38921', label='Promoción', zorder=3)
    ax.set_title(sku)
    ax.set_ylabel('Cajas/semana')
    ax.tick_params(axis='x', rotation=30)
    ax.tick_params(axis='y', labelleft=True)

axes.flat[0].legend(fontsize=8)

fig.suptitle('Ventas crudas del desarrollo: picos, ceros y cambios que deben explicarse', y=1.02)

figura(fig, '01_ventas_crudas_9_sku')



# Bloque E2 46
def intermitencia(y):
    """Clasifica una serie con ADI y CV² (umbral orientativo, no una prueba causal).

    ADI: separación media entre períodos con demanda positiva.
    CV²: variabilidad relativa del tamaño de la demanda positiva.
    """
    serie = np.asarray(y, dtype=float)
    serie = serie[np.isfinite(serie)]
    positivos = serie[serie > 0]

    if len(positivos) == 0:
        return {"ADI": np.inf, "CV2": np.nan,
                "p_ceros": 1.0, "clase": "sin demanda"}

    adi = len(serie) / len(positivos)
    cv2 = (np.std(positivos, ddof=1) / positivos.mean()) ** 2 if len(positivos) > 1 else 0.0

    if adi < 1.32:
        clase = "suave" if cv2 < 0.49 else "errática"
    else:
        clase = "intermitente" if cv2 < 0.49 else "grumosa"

    return {"ADI": adi, "CV2": cv2,
            "p_ceros": np.mean(serie == 0), "clase": clase}



# Bloque E2 47
def preparar(historia, recuperacion=1.0, corregir_unidades=True):
    """Prepara únicamente el pasado recibido, sin usar semanas posteriores.

    Parámetros:
        historia: DataFrame de ventas semanales, ya recortado al origen.
        recuperacion: 0=no reponer ventas perdidas, 1=reposición total del ritmo estimado.
        corregir_unidades: si True, examina errores plausibles de botellas vs cajas.

    Devuelve:
        DataFrame con demanda estimada y marcadores, más bitácora de decisiones.
    """
    filas = []
    bitacora = []

    # No se mezclan semanas ni productos al calcular referencias históricas.
    for sku, grupo in historia.groupby("sku", sort=True):
        ventas_previas = []
        demandas_previas = []

        for fila in grupo.sort_values("semana").itertuples():
            venta = float(fila.ventas_cajas)
            dias_sin_stock = float(fila.dias_sin_stock)
            disponible = np.isfinite(venta) and np.isfinite(dias_sin_stock)

            venta_ajustada = venta
            unidad_corregida = False
            imputada = not disponible

            # La mediana usa como máximo las 13 semanas ANTERIORES.
            ventana_previa = np.asarray(ventas_previas[-13:], dtype=float)
            ventana_previa = ventana_previa[np.isfinite(ventana_previa)]
            mediana_previa = (
                float(np.median(ventana_previa)) if len(ventana_previa) else np.nan
            )

            # Paso A. Señalar y corregir un posible error de unidad.
            posible_error = (
                corregir_unidades and disponible and len(ventana_previa) >= 6
                and mediana_previa > 0
                and intermitencia(ventas_previas)["ADI"] < 1.32
                and venta > 4 * mediana_previa
            )
            if posible_error:
                botellas_por_caja = int(BOTELLAS[sku])
                candidato = venta / botellas_por_caja
                entero = abs(candidato - round(candidato)) < 1e-8
                rango_plausible = 0.45 * mediana_previa <= candidato <= 2.5 * mediana_previa

                if entero and rango_plausible:
                    venta_ajustada = candidato
                    unidad_corregida = True
                    bitacora.append({
                        "sku": sku, "semana": fila.semana,
                        "tipo": "posible_error_unidad", "antes": venta,
                        "despues": venta_ajustada, "referencia_previa": mediana_previa,
                        "regla": f"división por {botellas_por_caja} botellas/caja; confirmar ERP",
                    })

            # Paso B. Demanda estimada: compensar días sin stock.
            if disponible:
                factor = 1 + recuperacion * (7 / (7 - dias_sin_stock) - 1)
                demanda_estimada = venta_ajustada * factor
                if dias_sin_stock > 0:
                    bitacora.append({
                        "sku": sku, "semana": fila.semana, "tipo": "censura",
                        "antes": venta_ajustada, "despues": demanda_estimada,
                        "referencia_previa": mediana_previa,
                        "regla": "ritmo diario uniforme; estimación, no observación",
                    })
            else:
                # Paso C. Faltante: tomar t-52 si existe, si no mediana del pasado.
                posicion_anual = len(demandas_previas) - CFG["m"]
                if posicion_anual >= 0:
                    demanda_estimada = demandas_previas[posicion_anual]
                    regla = "demanda estimada t-52"
                elif demandas_previas:
                    demanda_estimada = float(np.median(demandas_previas[-13:]))
                    regla = "mediana de pasado"
                else:
                    raise ValueError(f"{sku}: faltante inicial sin información para imputar.")

                bitacora.append({
                    "sku": sku, "semana": fila.semana, "tipo": "faltante",
                    "antes": None, "despues": demanda_estimada,
                    "referencia_previa": None, "regla": regla,
                })

            # Paso D. Una alerta estadística no equivale a borrar un valor.
            atipico = False
            if len(ventana_previa) >= 6 and mediana_previa > 0 and not unidad_corregida and disponible:
                mad = float(np.median(abs(ventana_previa - mediana_previa)))
                umbral = max(6 * 1.4826 * mad, 0.75 * mediana_previa)
                atipico = abs(venta_ajustada - mediana_previa) > umbral

                if atipico:
                    bitacora.append({
                        "sku": sku, "semana": fila.semana, "tipo": "atipico_conservado",
                        "antes": venta, "despues": venta_ajustada,
                        "referencia_previa": mediana_previa,
                        "regla": f"bandera robusta; promoción={fila.promocion}; no borrar sin evidencia",
                    })

            # Resultado de la semana: observación cruda + ajustes + trazabilidad.
            filas.append({
                "sku": sku, "semana": fila.semana, "fecha_lunes": fila.fecha_lunes,
                "ventas_originales": venta, "ventas_corregidas": venta_ajustada,
                "demanda_estimada": demanda_estimada,
                "dias_sin_stock": dias_sin_stock, "promocion": fila.promocion,
                "precio_lista_clp": fila.precio_lista_clp,
                "precio_efectivo_clp": fila.precio_efectivo_clp,
                "imputada": imputada, "unidad_corregida": unidad_corregida,
                "atipico": atipico, "objetivo_evaluable": disponible,
            })

            # Actualizamos el historial SOLO DESPUÉS de procesar esta semana.
            ventas_previas.append(venta_ajustada if np.isfinite(venta_ajustada) else np.nan)
            demandas_previas.append(float(demanda_estimada))

    return pd.DataFrame(filas), pd.DataFrame(bitacora)



# Bloque E2 48
desarrollo = ventas[ventas.semana <= CFG["fin_desarrollo"]].copy()
lim_dev, bit_dev = preparar(desarrollo)

tabla(bit_dev, "02_bitacora_desarrollo")
tabla(bit_dev[bit_dev.tipo.isin(["posible_error_unidad", "faltante"])],
      "02_anomalias_prioritarias_desarrollo")

# La bitácora indica cuánto se cambió y por qué. No reemplaza revisar el ERP.
print("Registros originales del desarrollo:", len(desarrollo))
print("Registros preparados:", len(lim_dev))



# Bloque E2 50
def quiebre_candidato(g):
    """Señala candidatos a quiebre comparando razones anuales sin imputaciones.

    Es un indicador exploratorio robusto, NO una confirmación del cambio
    estructural ni una prueba formal de significancia estadística.
    """
    grupo = g.sort_values("semana").set_index("semana")
    demanda = grupo.demanda_estimada
    razon_anual = demanda / demanda.shift(52).replace(0, np.nan)

    valido = (
        (~grupo.imputada)
        & (~grupo.imputada.shift(52, fill_value=True))
        & grupo.promocion.eq(0)
        & grupo.promocion.shift(52).eq(0)
    )
    razones = razon_anual[valido].replace([np.inf, -np.inf], np.nan).dropna()

    if len(razones) < 32:
        return {"semana_quiebre": np.nan, "salto_relativo": np.nan,
                "reduccion_sse": np.nan}

    valores = razones.to_numpy()
    sse_original = np.sum((valores - np.median(valores)) ** 2)
    opciones = []

    for posicion in range(12, len(razones) - 11):
        antes = valores[:posicion]
        despues = valores[posicion:]
        if np.median(antes) <= 0:
            continue

        salto = np.median(despues) / np.median(antes) - 1
        sse = (
            np.sum((antes - np.median(antes)) ** 2)
            + np.sum((despues - np.median(despues)) ** 2)
        )
        opciones.append((sse, posicion, salto))

    sse, posicion, salto = min(opciones)
    reduccion = 1 - sse / sse_original if sse_original > 0 else 0
    detectado = abs(salto) >= 0.25 and reduccion >= 0.20

    return {
        "semana_quiebre": int(razones.index[posicion]) if detectado else np.nan,
        "salto_relativo": salto,
        "reduccion_sse": reduccion,
    }



# Bloque E2 51
diagnosticos = []
promociones = []

for sku, grupo in lim_dev.groupby("sku"):
    grupo = grupo.sort_values("semana")
    demanda = grupo.demanda_estimada.to_numpy()

    # La autocorrelación a 52 semanas aproxima la repetición anual.
    autocorr_52 = acf(demanda, nlags=52, fft=True)[52] if np.std(demanda) > 0 else np.nan
    pendiente = np.polyfit(grupo.semana, demanda, 1)[0]

    diagnosticos.append({
        "sku": sku, "familia": FAM[sku],
        **intermitencia(demanda),
        "pendiente_cajas_semana": pendiente,
        "acf_lag52": autocorr_52,
        "faltantes": int(grupo.imputada.sum()),
        "semanas_censuradas": int((grupo.dias_sin_stock > 0).sum()),
        "posibles_errores_unidad": int(grupo.unidad_corregida.sum()),
        "atipicos_conservados": int(grupo.atipico.sum()),
        "promociones": int(grupo.promocion.sum()),
        **quiebre_candidato(grupo),
    })

    # Comparación descriptiva con la demanda del mismo período del año previo.
    por_semana = grupo.set_index("semana")
    razon_anual = (
        por_semana.demanda_estimada
        / por_semana.demanda_estimada.shift(52).replace(0, np.nan)
    )
    razon_promo = razon_anual[por_semana.promocion.eq(1)]
    razon_sin_promo = razon_anual[por_semana.promocion.eq(0)]
    razon_promo = razon_promo.replace([np.inf, -np.inf], np.nan).dropna()
    razon_sin_promo = razon_sin_promo.replace([np.inf, -np.inf], np.nan).dropna()

    descuento = (
        1 - por_semana.loc[por_semana.promocion.eq(1), "precio_efectivo_clp"]
        / por_semana.loc[por_semana.promocion.eq(1), "precio_lista_clp"]
    ).mean()

    promociones.append({
        "sku": sku,
        "n_promo": len(razon_promo),
        "n_sin_promo": len(razon_sin_promo),
        "mediana_ratio_promo": razon_promo.median(),
        "mediana_ratio_sin_promo": razon_sin_promo.median(),
        "descuento_medio_promo": descuento,
    })

diagnostico = tabla(pd.DataFrame(diagnosticos), "03_diagnostico_9_sku")
tabla(pd.DataFrame(promociones), "03_promociones_asociacion_no_causal")



# Bloque E2 53
DETECCION = {
    "faltante": "ventas_cajas o dias_sin_stock vacío (NaN) en el CSV",
    "posible_error_unidad": "venta > 4× mediana de las 13 semanas previas, serie no intermitente y división exacta por botellas/caja",
    "censura": "dias_sin_stock > 0 en la semana",
    "atipico_conservado": "|venta − mediana previa| > máx(6·1,4826·MAD; 0,75·mediana) con las 13 semanas previas",
}
TRATAMIENTO = {
    "faltante": "imputado con la demanda estimada t−52 (o mediana del pasado); no se usa como objetivo de evaluación",
    "posible_error_unidad": "se divide por botellas/caja; marcado para confirmar en ERP; excluido de la evaluación 'observada'",
    "censura": "demanda = venta·7/(7 − días sin stock) (ritmo diario uniforme); sensibilidad 0/50/100 % en §14",
    "atipico_conservado": "se conserva (puede ser demanda real o promoción); solo se marca, no se borra",
}

filas = []
for (sku, tipo), g in bit_dev.groupby(["sku", "tipo"]):
    semanas = g.semana.astype(int).tolist()
    detalle = ", ".join(map(str, semanas[:10])) + (" …" if len(semanas) > 10 else "")
    if tipo == "atipico_conservado":
        en_promo = lim_dev[(lim_dev.sku == sku) & lim_dev.atipico].promocion.mean()
        detalle += f" ({100 * en_promo:.0f} % en semanas con promoción)"
    filas.append({"sku": sku, "anomalia": tipo, "n_casos": len(g), "semanas": detalle,
                  "deteccion": DETECCION[tipo], "tratamiento": TRATAMIENTO[tipo]})

for fila in diagnostico.itertuples():
    if fila.ADI >= 1.32:
        filas.append({"sku": fila.sku, "anomalia": "intermitencia", "n_casos": int(round(fila.p_ceros * len(lim_dev[lim_dev.sku == fila.sku]))),
                      "semanas": f"ADI = {fila.ADI:.2f}, CV² = {fila.CV2:.2f} ({fila.clase})",
                      "deteccion": "ADI ≥ 1,32 (clasificación Syntetos–Boylan)",
                      "tratamiento": "se conservan los ceros; se evalúa SBA (candidato ETS_SBA) en la validación temporal"})
    if pd.notna(fila.semana_quiebre):
        filas.append({"sku": fila.sku, "anomalia": "quiebre_estructural_candidato", "n_casos": 1,
                      "semanas": f"desde semana {int(fila.semana_quiebre)} (salto {100 * fila.salto_relativo:+.0f} %)",
                      "deteccion": "cambio en la mediana de la razón anual (salto ≥ 25 % y reducción de SSE ≥ 20 %)",
                      "tratamiento": "se conserva la historia completa; el cambio de nivel lo absorben Estacional_nivel/ETS/SARIMA y lo juzga la validación"})
    if fila.promociones > 0:
        filas.append({"sku": fila.sku, "anomalia": "promocion", "n_casos": int(fila.promociones), "semanas": "ver 03_promociones_asociacion_no_causal",
                      "deteccion": "campo promocion = 1 (precio efectivo < precio lista)",
                      "tratamiento": "no se elimina ni se usa como regresor (ver §5.2); se separa de la estacionalidad al no imputar ni suavizar picos"})

anomalias = pd.DataFrame(filas).sort_values(["sku", "anomalia"]).reset_index(drop=True)
tabla(anomalias, "03_tabla_anomalias_deteccion_tratamiento", max_filas=60)
print(anomalias.groupby("anomalia").n_casos.agg(["count", "sum"]).rename(columns={"count": "sku_afectados", "sum": "casos"}))


# Bloque E2 55
# Evidencia de la razón 1: no existe información exógena futura en los datos del caso.
print("Última semana con promoción/precio conocidos:", int(ventas.semana.max()),
      "| semanas a pronosticar:", f"{ventas.semana.max() + 1}–{ventas.semana.max() + CFG['h']}")
print("Semanas con promoción en el desarrollo:", int(lim_dev.promocion.sum()), "de", len(lim_dev), "pares SKU-semana")


# Bloque E2 56
# Ventas originales frente a demanda corregida: interpretar las diferencias.
fig, axes = plt.subplots(3, 3, figsize=(15, 9), sharex=True, sharey=True)

for ax, sku in zip(axes.flat, SKUS):
    g = lim_dev[lim_dev.sku == sku]
    ax.plot(g.fecha_lunes, g.ventas_corregidas, label='Venta con unidad revisada', alpha=0.65, lw=1)
    ax.plot(g.fecha_lunes, g.demanda_estimada, label='Demanda estimada', lw=1, color='#b04c38')
    f = g[g.imputada]
    ax.scatter(f.fecha_lunes, f.demanda_estimada, marker='x', color='black', s=35, label='Imputada')
    ax.set_title(sku)
    ax.set_ylabel('Cajas/semana')
    ax.tick_params(axis='x', rotation=30)
    ax.tick_params(axis='y', labelleft=True)

axes.flat[0].legend(fontsize=7)

figura(fig, '03_ventas_y_demanda_estimada')



# Bloque E2 58
# Dos ciclos completos; un tercer año parcial podría sesgar el perfil.
anual = lim_dev[lim_dev.semana <= 104].copy()
anual = anual.assign(
    familia=anual.sku.map(FAM),
    fase=(anual.semana - 1) % 52,
)

# El índice normalizado permite comparar la forma de las 3 familias.
perfil = anual.groupby(["familia", "fase"]).demanda_estimada.mean().unstack("familia")
perfil = perfil / perfil.mean()
correlacion = perfil.corr()
tabla(
    correlacion.rename_axis("familia").reset_index(),
    "03_correlacion_perfiles_familia",
)

volumen_familia = anual.groupby("familia").demanda_estimada.sum()
pesos_fam = volumen_familia / volumen_familia.sum()
indice_total = perfil.mul(pesos_fam, axis=1).sum(axis=1)

# Contraste: amplitud de total frente a suma de amplitudes de familias.
sd_sin_cancelacion = sum(pesos_fam[f] * perfil[f].std() for f in FAMILIAS)
cancelacion = 1 - indice_total.std() / sd_sin_cancelacion

tabla(pd.DataFrame([{
    "ciclos_completos": 2,
    "sd_perfil_total": indice_total.std(),
    "cota_sd_correlacion_positiva_perfecta": sd_sin_cancelacion,
    "reduccion_relativa_amplitud": cancelacion,
}]), "03_evidencia_cancelacion_estacional")

fig, ax = plt.subplots(figsize=(11, 4))
for familia in FAMILIAS:
    # Este suavizado centrado SOLO aparece en un gráfico descriptivo.
    perfil_suave = perfil[familia].rolling(5, center=True, min_periods=1).mean()
    ax.plot(perfil.index + 1, perfil_suave, label=familia)
ax.set(
    xlabel="Semana del ciclo desde 2 de octubre (no semana ISO)",
    ylabel="Índice: media de familia = 1",
    title="Fases familiares: agregar puede cancelar parte de la señal",
)
ax.legend()
figura(fig, "03_fases_estacionales_familias")
print("El suavizado centrado SOLO ilustra el perfil; no se usa para pronosticar.")



# Bloque E2 60
MODELOS = [
    "Ingenuo",
    "Estacional",
    "Estacional_nivel",
    "ETS_AAA",
    "ETS_AdAA",
    "SARIMA_100_010",
    "ETS_SBA",
]

print("Candidatos predefinidos:", MODELOS)



# Bloque E2 62
def sba(y, h, alpha=0.1):
    """Demanda intermitente: tamaño esperado corregido / intervalo esperado."""
    tamano = None
    intervalo_suavizado = None
    intervalo_desde_pedido = 1

    for valor in y:
        if valor > 0:
            if tamano is None:
                tamano = float(valor)
                intervalo_suavizado = float(intervalo_desde_pedido)
            else:
                tamano = alpha * valor + (1 - alpha) * tamano
                intervalo_suavizado = (
                    alpha * intervalo_desde_pedido
                    + (1 - alpha) * intervalo_suavizado
                )
            intervalo_desde_pedido = 1
        else:
            intervalo_desde_pedido += 1

    demanda_media = 0 if tamano is None else (1 - alpha / 2) * tamano / intervalo_suavizado
    return np.repeat(demanda_media, h)



# Bloque E2 64
def estacional_nivel(y, h, g, pronostico_estacional):
    """Escala el ingenuo estacional por una razón anual reciente y robusta."""
    razones = y[52:] / np.where(y[:-52] > 0, y[:-52], np.nan)

    if g is not None:
        # Comparar solo pares históricos confiables para ajustar el nivel.
        no_imputado = (
            ~g.imputada.to_numpy()[52:]
            & ~g.imputada.to_numpy()[:-52]
        )
        sin_promocion_actual = g.promocion.to_numpy()[52:] == 0
        razones = np.where(no_imputado & sin_promocion_actual, razones, np.nan)

    ultimas_razones = razones[-13:]
    ultimas_razones = ultimas_razones[np.isfinite(ultimas_razones)]
    cambio_nivel = np.median(ultimas_razones) if len(ultimas_razones) >= 4 else 1.0
    return pronostico_estacional * cambio_nivel


def pronostico_ets(y, h, modelo):
    """Suavizamiento exponencial con estacionalidad aditiva (ETS)."""
    escala = max(y.mean(), 1.0)
    especificacion = ExponentialSmoothing(
        y / escala,
        trend="add",
        damped_trend=modelo != "ETS_AAA",
        seasonal="add",
        seasonal_periods=52,
        initialization_method="estimated",
    )
    ajuste = especificacion.fit(optimized=True, use_brute=False)

    if not ajuste.mle_retvals.get("success", True):
        # Segundo intento de la MISMA especificación, no selección por prueba.
        ajuste = especificacion.fit(
            optimized=True, use_brute=False, method="L-BFGS-B",
            minimize_kwargs={"options": {"maxiter": 2000}},
        )
    if not ajuste.mle_retvals.get("success", True):
        raise RuntimeError("ETS no convergió")

    return np.asarray(ajuste.forecast(h)) * escala


def pronostico_sarima(y, h, pronostico_estacional):
    """SARIMA(1,0,0)(0,1,0)[52] con constante; devuelve unidades originales."""
    escala = max(y.mean(), 1.0)
    ajuste = SARIMAX(
        y / escala,
        order=(1, 0, 0),
        seasonal_order=(0, 1, 0, 52),
        trend="c",
        simple_differencing=True,
        enforce_stationarity=True,
        enforce_invertibility=True,
    ).fit(disp=False, maxiter=300)

    if not ajuste.mle_retvals.get("converged", False):
        raise RuntimeError("SARIMA no convergió")
    assert h <= 52, "Para h > 52 debe invertirse la diferencia recursivamente."

    return np.asarray(ajuste.forecast(h)) * escala + pronostico_estacional



# Bloque E2 65
def pronosticar(y, h, modelo, origen, nodo, g=None):
    """Selecciona un método, verifica su salida y registra avisos/fallbacks.

    El fallback al ingenuo estacional se contabiliza posteriormente para
    no declarar como ganador a un modelo que casi nunca logró ajustarse.
    """
    y = np.asarray(y, dtype=float)
    assert np.isfinite(y).all() and len(y) >= 104
    pronostico_estacional = y[-52:][np.arange(h) % 52]

    modelo_usado = modelo
    mensajes = []
    try:
        with warnings.catch_warnings(record=True) as capturadas:
            warnings.simplefilter("always")

            if modelo == "Ingenuo":
                pred = np.repeat(y[-1], h)
            elif modelo == "Estacional":
                pred = pronostico_estacional.copy()
            elif modelo == "Estacional_nivel":
                pred = estacional_nivel(y, h, g, pronostico_estacional)
            elif modelo == "ETS_SBA" and intermitencia(y)["ADI"] >= 1.32:
                pred = sba(y, h)
                modelo_usado = "SBA_alpha_0.1"
            elif modelo in ["ETS_AAA", "ETS_AdAA", "ETS_SBA"]:
                pred = pronostico_ets(y, h, modelo)
            elif modelo == "SARIMA_100_010":
                pred = pronostico_sarima(y, h, pronostico_estacional)
            else:
                raise ValueError(modelo)

            mensajes = [str(aviso.message)[:200] for aviso in capturadas]

        if len(pred) != h or not np.isfinite(pred).all():
            raise ValueError("Pronóstico no finito o largo incorrecto")

    except Exception as error:
        pred = pronostico_estacional.copy()
        modelo_usado = "RETORNO_ESTACIONAL"
        mensajes.append(f"{type(error).__name__}: {error}")

    cantidad_negativos = int((pred < 0).sum())
    pred = np.maximum(pred, 0)

    AVISOS.append({
        "origen": origen, "nodo": nodo,
        "candidato": modelo, "usado": modelo_usado,
        "recortes_negativos": cantidad_negativos,
        "aviso": " | ".join(mensajes),
    })
    return pred



# Bloque E2 67
def jerarquia(datos):
    """Devuelve las series de demanda de SKU, familias y planta por semana."""
    sku_semanal = datos.pivot(
        index="semana", columns="sku", values="demanda_estimada"
    ).reindex(columns=SKUS)

    agregados = pd.DataFrame(index=sku_semanal.index)
    agregados["PLANTA"] = sku_semanal.sum(axis=1)
    for familia in FAMILIAS:
        productos = [sku for sku in SKUS if FAM[sku] == familia]
        agregados["FAM_" + familia] = sku_semanal[productos].sum(axis=1)

    return pd.concat([agregados, sku_semanal], axis=1)[NODOS]


def mascara_jerarquia(datos):
    """Un agregado es evaluable si todas sus observaciones SKU lo son."""
    mascara_sku = datos.pivot(
        index="semana", columns="sku", values="objetivo_evaluable"
    ).reindex(columns=SKUS)

    agregados = pd.DataFrame(index=mascara_sku.index)
    agregados["PLANTA"] = mascara_sku.all(axis=1)
    for familia in FAMILIAS:
        productos = [sku for sku in SKUS if FAM[sku] == familia]
        agregados["FAM_" + familia] = mascara_sku[productos].all(axis=1)

    return pd.concat([agregados, mascara_sku], axis=1)[NODOS]



# Bloque E2 68
def reconciliar(pronosticos_base, historia, estrategia):
    """Convierte pronósticos base en una jerarquía coherente.

    BU: pronosticar cada SKU; TD: repartir pronóstico planta;
    MO: repartir los pronósticos de las familias.
    """
    reciente = historia[SKUS].tail(CFG["ventana_proporciones"])

    if estrategia == "BU":
        hojas = pronosticos_base[SKUS].copy()

    elif estrategia == "TD":
        proporcion_sku = reciente.sum() / reciente.sum().sum()
        assert np.isclose(proporcion_sku.sum(), 1)
        hojas = pd.DataFrame({
            sku: pronosticos_base.PLANTA * proporcion_sku[sku]
            for sku in SKUS
        })

    elif estrategia == "MO":
        hojas = pd.DataFrame(index=pronosticos_base.index)
        for familia in FAMILIAS:
            productos = [sku for sku in SKUS if FAM[sku] == familia]
            participacion = reciente[productos].sum()
            if participacion.sum() > 0:
                participacion = participacion / participacion.sum()
            else:
                participacion = pd.Series(1 / len(productos), index=productos)

            for sku in productos:
                hojas[sku] = pronosticos_base["FAM_" + familia] * participacion[sku]
    else:
        raise ValueError(estrategia)

    # Recalcular los niveles altos garantiza coherencia matemática.
    totales = pd.DataFrame(index=pronosticos_base.index)
    totales["PLANTA"] = hojas.sum(axis=1)
    for familia in FAMILIAS:
        productos = [sku for sku in SKUS if FAM[sku] == familia]
        totales["FAM_" + familia] = hojas[productos].sum(axis=1)
    reconciliado = pd.concat([totales, hojas], axis=1)[NODOS]

    assert np.allclose(reconciliado.PLANTA, reconciliado[SKUS].sum(axis=1))
    for familia in FAMILIAS:
        productos = [sku for sku in SKUS if FAM[sku] == familia]
        assert np.allclose(
            reconciliado["FAM_" + familia], reconciliado[productos].sum(axis=1)
        )
    return reconciliado



# Bloque E2 69
def predecir_origen(crudos, corte, modelos, estrategias,
                   recuperacion=1, corregir_unidades=True):
    """Genera h pronósticos a partir de la historia conocida hasta 'corte'."""
    historia_visible = crudos[crudos.semana <= corte].copy()
    assert historia_visible.semana.max() == corte

    preparados, bitacora = preparar(
        historia_visible, recuperacion, corregir_unidades
    )
    series = jerarquia(preparados)
    predicciones = {}

    for modelo in modelos:
        base = pd.DataFrame(index=np.arange(1, CFG["h"] + 1))
        for nodo in NODOS:
            detalle_sku = (
                preparados[preparados.sku == nodo].sort_values("semana")
                if nodo in SKUS else None
            )
            base[nodo] = pronosticar(
                series[nodo], CFG["h"], modelo, corte, nodo, detalle_sku
            )

        for estrategia in estrategias:
            predicciones[(modelo, estrategia)] = reconciliar(base, series, estrategia)

    return predicciones, series



# Bloque E2 71
def evaluar_ventanas(crudos, origenes, modelos, estrategias, etiqueta):
    """Pronostica desde varios orígenes y evalúa solamente semanas posteriores."""
    filas = []
    auditoria = []

    for corte in origenes:
        inicio = time.perf_counter()
        predicciones, entrenamiento = predecir_origen(
            crudos, corte, modelos, estrategias
        )

        # Las semanas objetivo se recuperan DESPUÉS de generar el pronóstico.
        datos_hasta_objetivo = crudos[crudos.semana <= corte + CFG["h"]]
        datos_objetivo, _ = preparar(datos_hasta_objetivo)
        real = jerarquia(datos_objetivo).loc[corte + 1: corte + CFG["h"]]
        evaluable = mascara_jerarquia(datos_objetivo).loc[real.index]

        # Escala MASE: naive estacional calculado SOLO con entrenamiento.
        escala = (entrenamiento - entrenamiento.shift(52)).abs().iloc[52:].mean()
        assert entrenamiento.index.max() == corte
        assert real.index.min() > corte

        for (modelo, estrategia), pronostico in predicciones.items():
            for horizonte in range(1, CFG["h"] + 1):
                semana_objetivo = corte + horizonte
                for nodo in NODOS:
                    valor_real = float(real.loc[semana_objetivo, nodo])
                    estimacion = float(pronostico.loc[horizonte, nodo])

                    # Separa la evaluación de ventas directamente observadas.
                    es_observado = False
                    if nodo in SKUS:
                        registro = datos_objetivo[
                            (datos_objetivo.sku == nodo)
                            & (datos_objetivo.semana == semana_objetivo)
                        ].iloc[0]
                        es_observado = bool(
                            registro.objetivo_evaluable
                            and registro.dias_sin_stock == 0
                            and not registro.unidad_corregida
                        )

                    filas.append({
                        "etapa": etiqueta,
                        "origen": corte,
                        "semana": semana_objetivo,
                        "h": horizonte,
                        "modelo": modelo,
                        "estrategia": estrategia,
                        "nodo": nodo,
                        "nivel": NIVEL[nodo],
                        "y": valor_real,
                        "yhat": estimacion,
                        "e": valor_real - estimacion,
                        "escala_mase": float(escala[nodo]),
                        "evaluable": bool(evaluable.loc[semana_objetivo, nodo]),
                        "sin_censura_ni_unidad": es_observado,
                    })

        duracion = time.perf_counter() - inicio
        auditoria.append({
            "etapa": etiqueta, "origen": corte,
            "max_ajuste": int(entrenamiento.index.max()),
            "min_objetivo": int(real.index.min()),
            "max_objetivo": int(real.index.max()),
            "segundos": duracion,
        })
        print(f"{etiqueta}: origen {corte}, objetivos "
              f"{corte+1}–{corte+CFG['h']}, {duracion:.1f} s")

    return pd.DataFrame(filas), pd.DataFrame(auditoria)



# Bloque E2 72
def resumir(ev, grupos):
    """Resumen comparable de errores usando solo pares considerados evaluables."""
    filas = []
    for clave, grupo in ev[ev.evaluable].groupby(grupos, sort=False):
        if not isinstance(clave, tuple):
            clave = (clave,)

        volumen = grupo.y.abs().sum()
        escala = grupo.escala_mase.replace(0, np.nan)
        error = grupo.e

        filas.append({
            **dict(zip(grupos, clave)),
            "n_pares": len(grupo),
            "n_origenes": grupo.origen.nunique(),
            "WAPE_pct": 100 * error.abs().sum() / volumen if volumen else np.nan,
            "MASE": (error.abs() / escala).mean(),
            "sesgo_cajas": error.mean(),
            "sesgo_pct": 100 * error.sum() / volumen if volumen else np.nan,
            "MAE_cajas": error.abs().mean(),
        })
    return pd.DataFrame(filas)



# Bloque E2 74
# Esta celda hace numerosos ajustes ETS y SARIMA; puede tardar varios minutos.
cv, audit_dev = evaluar_ventanas(
    ventas, CFG["origenes_desarrollo"], MODELOS,
    ["BU", "TD", "MO"], "desarrollo",
)

tabla(cv, "05_predicciones_desarrollo", mostrar=False)
tabla(audit_dev, "05_auditoria_ventanas_desarrollo")
metricas_dev = tabla(
    resumir(cv, ["modelo", "estrategia", "nivel"]),
    "05_comparacion_jerarquica_por_nivel", max_filas=30,
)
por_h = tabla(
    resumir(cv, ["modelo", "estrategia", "nivel", "h"]),
    "05_metricas_por_horizonte_desarrollo", mostrar=False,
)



# Bloque E2 76
# BU se mantiene fija para comparar modelos antes de comparar estrategias.
comparacion = metricas_dev[
    (metricas_dev.estrategia == "BU") & (metricas_dev.nivel == "SKU")
].sort_values("WAPE_pct")
tabla(comparacion, "05_modelos_comparables_BU")

fig, ejes = plt.subplots(1, 3, figsize=(15, 4))
for ax, nivel in zip(ejes, ["SKU", "Familia", "Planta"]):
    for modelo in MODELOS:
        grupo = por_h[
            (por_h.estrategia == "BU")
            & (por_h.nivel == nivel)
            & (por_h.modelo == modelo)
        ]
        ax.plot(grupo.h, grupo.WAPE_pct, marker=".", label=modelo)
    ax.set(
        title=nivel,
        xlabel="Horizonte h (semanas)",
        ylabel="WAPE (%)",
        xticks=[1, 4, 7, 10, 13],
    )
ejes[2].legend(fontsize=7, bbox_to_anchor=(1.02, 1))
figura(fig, "05_error_por_horizonte_modelos_BU")

# También preservamos el detalle por nodo (no solo promedios de 9 SKU).
tabla(resumir(cv, ["modelo", "estrategia", "nodo", "nivel"]),
      "05_metricas_por_nodo_desarrollo", mostrar=False)



# Bloque E2 78
ranking = metricas_dev.pivot(
    index=["modelo", "estrategia"], columns="nivel", values="WAPE_pct"
).reset_index()

# Estos pesos son una decisión operacional declarada por el equipo.
ranking["puntaje"] = sum(
    CFG["pesos"][nivel] * ranking[nivel] for nivel in CFG["pesos"]
)

# Un candidato que casi siempre falla no debe ganar bajo un nombre engañoso.
salud_dev = pd.DataFrame(AVISOS).assign(
    retorno=lambda df: df.usado.eq("RETORNO_ESTACIONAL")
)
tasa_retorno = salud_dev.groupby("candidato").retorno.mean()
ranking["tasa_retorno"] = ranking.modelo.map(tasa_retorno)
ranking["elegible"] = ranking.tasa_retorno.le(0.05)

# Desempate predefinido, sin mirar la prueba.
ranking["orden_modelo"] = ranking.modelo.map(
    {modelo: posicion for posicion, modelo in enumerate(MODELOS)}
)
ranking = ranking.sort_values(
    ["elegible", "puntaje", "orden_modelo", "estrategia"],
    ascending=[False, True, True, True],
).reset_index(drop=True)
tabla(ranking, "06_ranking_seleccion", max_filas=21)

assert ranking.iloc[0].elegible, "Ningún candidato cumple la salud mínima de ajuste."
MODELO_ELEGIDO = str(ranking.iloc[0].modelo)
ESTRATEGIA_ELEGIDA = str(ranking.iloc[0].estrategia)

SELECCION = {
    "modelo": MODELO_ELEGIDO,
    "estrategia": ESTRATEGIA_ELEGIDA,
    "ultima_semana_objetivo_seleccion": int(cv.semana.max()),
    "criterio": "0.60 WAPE SKU + 0.25 WAPE Familia + 0.15 WAPE Planta",
    "puntaje_desarrollo": float(ranking.iloc[0].puntaje),
    "configuracion": CFG,
}
assert SELECCION["ultima_semana_objetivo_seleccion"] == 136

guardar_json(SELECCION, "seleccion_cerrada_antes_prueba.json")
FIRMA_SELECCION = hashlib.sha256(
    json.dumps(SELECCION, sort_keys=True).encode()
).hexdigest()
print("Selección cerrada:", MODELO_ELEGIDO, ESTRATEGIA_ELEGIDA)
print("Huella SHA-256:", FIRMA_SELECCION)



# Bloque E2 79
cv_elegido = cv[
    (cv.modelo == MODELO_ELEGIDO)
    & (cv.estrategia == ESTRATEGIA_ELEGIDA)
].copy()

# Para el mismo modelo, comparar el efecto de cada reconciliación.
tabla(
    resumir(cv[cv.modelo == MODELO_ELEGIDO], ["estrategia", "nivel"]),
    "06_jerarquias_mismo_modelo", max_filas=9,
)

estabilidad = resumir(cv_elegido, ["origen", "nivel"])
tabla(estabilidad, "06_estabilidad_por_origen", mostrar=False)



# Bloque E2 81
# La calibración utiliza ÚNICAMENTE errores del desarrollo.
calibracion = (
    cv_elegido[cv_elegido.evaluable]
    .groupby(["nodo", "nivel", "h"])
    .e.agg(
        sesgo_calibracion="mean",
        sigma_error="std",
        n_calibracion="size",
    )
    .reset_index()
)

assert len(calibracion) == len(NODOS) * CFG["h"]
assert calibracion.n_calibracion.min() >= 8
assert np.isfinite(calibracion.sigma_error).all()
tabla(calibracion, "07_sigma_y_sesgo_por_nodo_h", mostrar=False)

FIRMA_CALIBRACION = hashlib.sha256(
    calibracion.to_csv(index=False).encode()
).hexdigest()

# ---- Calibración unilateral de seguridad, sin usar el conjunto de prueba. ----
# Se conserva sigma como desviación estándar; el factor es un parámetro adicional.
# Los orígenes rodantes se superponen: la calibración es empírica, no garantía formal.
niveles_servicio = pd.read_csv(DATA / "inventario_inicial.csv").set_index("sku").nivel_servicio_objetivo
normalizados = cv_elegido[(cv_elegido.nivel == "SKU") & cv_elegido.evaluable].merge(
    calibracion[["nodo", "nivel", "h", "sigma_error"]],
    on=["nodo", "nivel", "h"], how="left", validate="many_to_one"
)
normalizados["error_estandarizado"] = normalizados.e / normalizados.sigma_error
filas_seguridad = []
for sku, grupo in normalizados.groupby("nodo"):
    objetivo = float(niveles_servicio.loc[sku])
    z = float(norm.ppf(objetivo))
    if objetivo <= 0.5 or z <= 0:
        raise ValueError(f"El nivel de servicio de {sku} debe ser mayor a 50 %")
    errores = grupo.error_estandarizado.to_numpy()
    if not np.isfinite(errores).all() or len(errores) < 30:
        raise ValueError(f"No hay errores suficientes para calibrar la seguridad de {sku}")
    cuantil = float(np.quantile(errores, objetivo, method="higher"))
    factor = max(0.0, cuantil) / z
    if factor <= 0:
        raise ValueError(f"Calibración unilateral no positiva para {sku}; revisar errores")
    filas_seguridad.append(dict(sku=sku, nivel_servicio_base=objetivo,
                                n_errores_desarrollo=len(errores),
                                cuantil_error_estandarizado=cuantil,
                                z_normal=z, factor_seguridad_desarrollo=factor))
factores_seguridad = pd.DataFrame(filas_seguridad)
assert len(factores_seguridad) == len(SKUS)
assert factores_seguridad.factor_seguridad_desarrollo.gt(0).all()
tabla(factores_seguridad, "07_factor_seguridad_desarrollo_por_sku")
FIRMA_SEGURIDAD = hashlib.sha256(
    factores_seguridad.to_csv(index=False).encode()
).hexdigest()

# ---- Multiplicadores bilaterales empíricos de desarrollo, por nodo. ----
# Se agrupan horizontes normalizados para evitar estimar un cuantil con solo 20 orígenes.
# Las ventanas rodantes se solapan: estas bandas no constituyen cobertura garantizada.
normal_bandas = cv_elegido[cv_elegido.evaluable].merge(
    calibracion[["nodo", "nivel", "h", "sigma_error"]],
    on=["nodo", "nivel", "h"], how="left", validate="many_to_one"
)
normal_bandas["error_abs_estandarizado"] = (normal_bandas.e / normal_bandas.sigma_error).abs()
filas_bandas = []
for (nodo, nivel), grupo in normal_bandas.groupby(["nodo", "nivel"]):
    errores = grupo.error_abs_estandarizado.to_numpy()
    if len(errores) < 50 or not np.isfinite(errores).all():
        raise ValueError(f"Errores insuficientes para calibrar las bandas de {nodo}")
    filas_bandas.append(dict(
        nodo=nodo, nivel=nivel, n_desarrollo=len(errores),
        factor_banda_80=float(np.quantile(errores, .80, method="higher")),
        factor_banda_95=float(np.quantile(errores, .95, method="higher")),
    ))
factores_bandas = pd.DataFrame(filas_bandas)
assert (factores_bandas.factor_banda_95 >= factores_bandas.factor_banda_80).all()
tabla(factores_bandas, "07_factores_bandas_desarrollo", mostrar=False)
FIRMA_BANDAS = hashlib.sha256(factores_bandas.to_csv(index=False).encode()).hexdigest()



# Bloque E2 82
def con_intervalos(pronosticos, calibracion):
    """Añade bandas 80 % y 95 % con cuantiles empíricos de errores de desarrollo.

    Las bandas se centran en yhat (el mismo número que se entrega como pronóstico puntual);
    el sesgo de calibración queda en su columna como diagnóstico, sin desplazar el intervalo.
    """
    datos = pronosticos.merge(
        calibracion, on=["nodo", "nivel", "h"],
        how="left", validate="many_to_one"
    )
    assert datos.sigma_error.notna().all()
    datos = datos.merge(factores_bandas[["nodo", "nivel", "factor_banda_80", "factor_banda_95"]],
                        on=["nodo", "nivel"], how="left", validate="many_to_one")
    assert datos[["factor_banda_80", "factor_banda_95"]].notna().all().all()

    for nivel in [80, 95]:
        z = datos[f"factor_banda_{nivel}"]
        centro = datos.yhat
        datos[f"lo{nivel}"] = np.maximum(0, centro - z * datos.sigma_error)
        datos[f"hi{nivel}"] = np.maximum(0, centro + z * datos.sigma_error)

    assert (datos.lo95 <= datos.lo80 + 1e-8).all()
    assert (datos.hi95 >= datos.hi80 - 1e-8).all()
    return datos


# Bloque E2 84
# El modelo y la estrategia fueron elegidos ANTES de mirar esta prueba.
modelos_test = list(dict.fromkeys([MODELO_ELEGIDO, "Estacional"]))
estrategias_test = list(dict.fromkeys([ESTRATEGIA_ELEGIDA, "BU"]))
prueba, audit_test = evaluar_ventanas(
    ventas, CFG["origenes_prueba"],
    modelos_test, estrategias_test, "prueba",
)

test = prueba[
    (prueba.modelo == MODELO_ELEGIDO)
    & (prueba.estrategia == ESTRATEGIA_ELEGIDA)
].copy()
base_test = prueba[
    (prueba.modelo == "Estacional")
    & (prueba.estrategia == "BU")
].copy()

test = con_intervalos(test, calibracion)
tabla(test, "08_predicciones_prueba_con_intervalos", mostrar=False)
met_test = tabla(resumir(test, ["nivel"]), "08_metricas_prueba_por_nivel")
tabla(resumir(base_test, ["nivel"]), "08_benchmark_prueba_por_nivel")
tabla(resumir(test, ["nivel", "h"]),
      "08_metricas_prueba_por_horizonte", max_filas=39)
tabla(resumir(test, ["nodo", "nivel"]), "08_metricas_prueba_por_nodo")

# Evaluación secundaria solo en semanas con ventas realmente observadas.
observados = test[(test.nivel == "SKU") & test.sin_censura_ni_unidad]
tabla(resumir(observados, ["nodo"]),
      "08_desempeno_sin_censura_ni_error_unidad")



# Bloque E2 85
def evaluar_intervalos(datos, grupos):
    """Cobertura real y amplitud de cada nivel de banda en datos evaluables."""
    filas = []
    for clave, grupo in datos[datos.evaluable].groupby(grupos, sort=False):
        if not isinstance(clave, tuple):
            clave = (clave,)

        for nivel in [80, 95]:
            inferior = grupo[f"lo{nivel}"]
            superior = grupo[f"hi{nivel}"]
            alpha = 1 - nivel / 100

            proporcion_dentro = (
                (grupo.y >= inferior) & (grupo.y <= superior)
            ).mean()
            puntuacion = (
                (superior - inferior)
                + (2 / alpha) * (inferior - grupo.y).clip(lower=0)
                + (2 / alpha) * (grupo.y - superior).clip(lower=0)
            )
            filas.append({
                **dict(zip(grupos, clave)),
                "intervalo_pct": nivel,
                "n": len(grupo),
                "cobertura_pct": 100 * proporcion_dentro,
                "ancho_medio_cajas": (superior - inferior).mean(),
                "interval_score": puntuacion.mean(),
            })
    return pd.DataFrame(filas)



# Bloque E2 86
cobertura = tabla(evaluar_intervalos(test, ['nivel']), '08_cobertura_prueba_por_nivel')

tabla(evaluar_intervalos(test, ['nivel', 'h']), '08_cobertura_prueba_por_horizonte', mostrar=False)

tabla(evaluar_intervalos(test, ['nodo']), '08_cobertura_prueba_por_nodo', max_filas=26)

# Auditoría externa: cobertura y ancho por SKU/horizonte (n pequeño por horizonte).
tabla(evaluar_intervalos(test, ["nodo", "h"]), "08_cobertura_prueba_por_sku_h", mostrar=False)



# Bloque E2 87
# Comprobar que la prueba no alteró ni selección ni calibración.
assert FIRMA_SELECCION == hashlib.sha256(
    json.dumps(SELECCION, sort_keys=True).encode()
).hexdigest()
assert FIRMA_CALIBRACION == hashlib.sha256(
    calibracion.to_csv(index=False).encode()
).hexdigest()
assert test.semana.min() > SELECCION["ultima_semana_objetivo_seleccion"]
assert FIRMA_SEGURIDAD == hashlib.sha256(factores_seguridad.to_csv(index=False).encode()).hexdigest()
assert FIRMA_BANDAS == hashlib.sha256(factores_bandas.to_csv(index=False).encode()).hexdigest()

# Una visualización muestra precisión y otra la cobertura de incertidumbre.
fig, ejes = plt.subplots(1, 2, figsize=(12, 4))
for nivel in ["SKU", "Familia", "Planta"]:
    errores_nivel = resumir(test, ["nivel", "h"])
    errores_nivel = errores_nivel[errores_nivel.nivel == nivel]
    ejes[0].plot(
        errores_nivel.h, errores_nivel.WAPE_pct, marker="o", label=nivel
    )

    cobertura_nivel = evaluar_intervalos(test, ["nivel", "h"])
    cobertura_nivel = cobertura_nivel[
        (cobertura_nivel.nivel == nivel)
        & (cobertura_nivel.intervalo_pct == 95)
    ]
    ejes[1].plot(
        cobertura_nivel.h, cobertura_nivel.cobertura_pct,
        marker=".", label=nivel,
    )

ejes[0].set(title="Error externo por horizonte",
            xlabel="h (semanas)", ylabel="WAPE (%)")
ejes[1].axhline(95, color="black", ls="--", label="95% nominal")
ejes[1].set(title="Cobertura externa de bandas 95%",
            xlabel="h (semanas)", ylabel="Cobertura (%)", ylim=(0, 103))
for ax in ejes:
    ax.legend(fontsize=8)
figura(fig, "08_error_y_cobertura_externos")



# Bloque E2 89
comprobaciones = []


def comprobar(nombre, condicion):
    assert bool(condicion), nombre
    comprobaciones.append({"comprobacion": nombre, "resultado": "OK"})


# Perturbar datos futuros deliberadamente NO debe cambiar pronósticos pasados.
corte = 110
alteradas = ventas.copy()
futuro = alteradas.semana > corte
alteradas.loc[futuro, "ventas_cajas"] = (
    alteradas.loc[futuro, "ventas_cajas"].fillna(10) * 1000 + 999
)
alteradas.loc[futuro, "dias_sin_stock"] = 0

original_past, _ = preparar(ventas[ventas.semana <= corte])
alterado_past, _ = preparar(alteradas[alteradas.semana <= corte])
comprobar("Limpieza no cambia al perturbar el futuro",
          original_past.equals(alterado_past))

pred_original, hist_original = predecir_origen(
    ventas, corte, [MODELO_ELEGIDO], ["BU", "TD", "MO"]
)
pred_alterado, hist_alterado = predecir_origen(
    alteradas, corte, [MODELO_ELEGIDO], ["BU", "TD", "MO"]
)
comprobar("Pronóstico y proporciones invariantes al futuro", all(
    np.allclose(pred_original[clave], pred_alterado[clave])
    for clave in pred_original
))

# El prefijo de una limpieza larga coincide con limpiar el prefijo corto.
transformacion_larga, _ = preparar(desarrollo)
comprobar("Transformación causal dentro del prefijo", np.allclose(
    original_past.demanda_estimada,
    transformacion_larga[
        transformacion_larga.semana <= corte
    ].demanda_estimada,
))

auditoria = pd.concat([audit_dev, audit_test], ignore_index=True)
comprobar("Ningún ajuste incluye una semana objetivo",
          (auditoria.max_ajuste < auditoria.min_objetivo).all())
comprobar("20 orígenes de desarrollo y 8 externos",
          len(audit_dev) == 20 and len(audit_test) == 8)
comprobar("Horizontes completos en cada origen", (
    cv.groupby(["modelo", "estrategia", "origen"]).h.nunique() == 13
).all())



# Bloque E2 90
# Ejemplo verificable a mano: ingenuo estacional en la semana 105.
sku = "CIT-L15"
h = 1
entrenamiento_manual, _ = preparar(ventas[ventas.semana <= 104])
historia_manual = jerarquia(entrenamiento_manual)

# Para h=1 desde origen 104, el SNaive repite la semana 53.
pronostico_manual = float(historia_manual.loc[104 + h - 52, sku])
pronostico_codigo = float(cv[
    (cv.modelo == "Estacional")
    & (cv.estrategia == "BU")
    & (cv.origen == 104)
    & (cv.h == h)
    & (cv.nodo == sku)
].yhat.iloc[0])
comprobar("Ingenuo estacional: yhat105 = y53",
          np.isclose(pronostico_manual, pronostico_codigo))

# Denominador de MASE: promedio de errores del naive estacional del entrenamiento.
serie = historia_manual[sku].to_numpy()
escala_manual = np.mean(np.abs(serie[52:] - serie[:-52]))
escala_guardada = cv[
    (cv.origen == 104) & (cv.nodo == sku)
].escala_mase.iloc[0]
comprobar("Denominador MASE calculado solo con entrenamiento",
          np.isclose(escala_manual, escala_guardada))

print(f"Comprobación manual {sku}:")
print(f"  SNaive h=1: {pronostico_manual:.3f} cajas")
print(f"  Escala MASE: {escala_manual:.3f} cajas")



# Bloque E2 91
comprobar("Desarrollo termina en 136 y prueba comienza 137",
          cv.semana.max() == 136 and test.semana.min() == 137)
comprobar("Datos crudos conservan las huellas SHA-256 del original", all(
    hashlib.sha256((CRUDOS / nombre).read_bytes()).hexdigest() == sha
    for nombre, sha in HASH_ESPERADO.items()
))
tabla(pd.DataFrame(comprobaciones), "09_comprobaciones")
tabla(auditoria, "09_auditoria_todas_ventanas", mostrar=False)



# Bloque E2 93
# Reentrenar sobre las 156 semanas disponibles, SIN cambiar la receta elegida.
pred_final, hist_final = predecir_origen(
    ventas, 156, [MODELO_ELEGIDO], [ESTRATEGIA_ELEGIDA]
)
pronosticos = pred_final[(MODELO_ELEGIDO, ESTRATEGIA_ELEGIDA)]
pf = pronosticos  # Alias usado después en el análisis de sensibilidad.

fechas = pd.date_range(
    calendario.loc[156] + pd.Timedelta(weeks=1),
    periods=13, freq="W-MON",
)

registros = []
for h in range(1, 14):
    for nodo in NODOS:
        registros.append({
            "nodo": nodo, "nivel": NIVEL[nodo],
            "h": h, "semana": 156 + h,
            "fecha_lunes": fechas[h - 1],
            "yhat": pronosticos.loc[h, nodo],
            "modelo": MODELO_ELEGIDO,
            "estrategia": ESTRATEGIA_ELEGIDA,
        })

final = con_intervalos(pd.DataFrame(registros), calibracion)
final_sku = final[final.nivel == "SKU"].rename(
    columns={"nodo": "sku", "yhat": "pronostico_cajas"}
)
final_sku = final_sku.merge(
    maestro[["sku", "familia", "linea_envasado", "litros_por_caja"]],
    on="sku", validate="many_to_one",
)

tabla(final_sku, "10_pronostico_final_sku_13_semanas", max_filas=18)
tabla(final, "10_pronostico_final_todos_niveles", mostrar=False)



# Bloque E2 95
# Distinguimos sigma de desarrollo (para decisión) y sigma de prueba (auditoría).
sigma_test = (
    test[(test.nivel == "SKU") & test.evaluable]
    .groupby(["nodo", "h"])
    .e.agg(sigma_prueba="std", sesgo_prueba="mean", n_prueba="size")
    .reset_index()
    .rename(columns={"nodo": "sku"})
)

columnas_entrega = [
    "sku", "familia", "linea_envasado", "h", "semana", "fecha_lunes",
    "pronostico_cajas", "sigma_error", "sesgo_calibracion",
    "n_calibracion", "lo80", "hi80", "lo95", "hi95", "litros_por_caja",
]
traspaso = final_sku[columnas_entrega].merge(
    sigma_test, on=["sku", "h"]
)
traspaso = traspaso.rename(columns={
    "sigma_error": "sigma_i_h_desarrollo",
    "sesgo_calibracion": "sesgo_i_h_desarrollo",
})
# Factor empírico para seguridad en E2; no cambia el significado de sigma.
traspaso = traspaso.merge(
    factores_seguridad[["sku", "factor_seguridad_desarrollo", "nivel_servicio_base"]],
    on="sku", how="left", validate="many_to_one")
assert traspaso.factor_seguridad_desarrollo.gt(0).all()

traspaso["litros_nominales_pronosticados"] = (
    traspaso.pronostico_cajas * traspaso.litros_por_caja
)
traspaso["origen_sigma"] = "validación desarrollo, pipeline reconciliado"
tabla(traspaso, "10_traspaso_parte_C_pronostico_sigma", mostrar=False)

# Sigma del ERROR ACUMULADO para diferentes lead times L.
acumulados = []
for L in [1, 2, 4, 13]:
    elegibles = cv_elegido[
        (cv_elegido.nivel == "SKU")
        & cv_elegido.evaluable
        & (cv_elegido.h <= L)
    ]
    for (sku, origen), grupo in elegibles.groupby(["nodo", "origen"]):
        if len(grupo) == L:
            acumulados.append({
                "sku": sku, "origen": origen,
                "L": L, "error_acumulado": grupo.e.sum(),
            })

sigma_acum = (
    pd.DataFrame(acumulados)
    .groupby(["sku", "L"])
    .error_acumulado.agg(
        sigma_error_acumulado="std", sesgo_acumulado="mean",
        n_origenes="size",
    )
    .reset_index()
)
tabla(sigma_acum, "10_sigma_error_acumulado_lead_time", mostrar=False)



# Bloque E2 97
comprobar("Pronóstico final tiene 117 filas SKU y 13 semanas",
          len(final_sku) == 117 and final_sku.h.nunique() == 13)
comprobar("Fechas finales coinciden con horizonte del caso",
          fechas[0] == pd.Timestamp("2026-09-28")
          and fechas[-1] == pd.Timestamp("2026-12-21"))

# Reconciliación: comprobar que se cumplen las sumas EN CADA semana futura.
for h, grupo in final.groupby("h"):
    pronostico_h = grupo.set_index("nodo").yhat
    cuadra_planta = np.isclose(pronostico_h.PLANTA, pronostico_h[SKUS].sum())
    cuadra_familias = all(
        np.isclose(
            pronostico_h["FAM_" + familia],
            pronostico_h[[sku for sku in SKUS if FAM[sku] == familia]].sum(),
        ) for familia in FAMILIAS
    )
    comprobar(f"Coherencia puntual final h={h}",
              cuadra_planta and cuadra_familias)

# Datos originales y transformados se guardan por separado.
lim_final, bit_final = preparar(ventas)
tabla(bit_final, "10_bitacora_completa", mostrar=False)
tabla(lim_final, "10_datos_transformados_trazables", mostrar=False)

fig, ejes = plt.subplots(3, 3, figsize=(15, 10), sharex=True, sharey=True)
for ax, sku in zip(ejes.flat, SKUS):
    historia = lim_final[lim_final.sku == sku].tail(52)
    futuro = final_sku[final_sku.sku == sku].sort_values("h")

    ax.plot(historia.fecha_lunes, historia.demanda_estimada,
            color="#64748b", lw=1, label="Historia estimada")
    ax.fill_between(futuro.fecha_lunes, futuro.lo95, futuro.hi95,
                    color="#21768a", alpha=0.14, label="95% aproximado")
    ax.fill_between(futuro.fecha_lunes, futuro.lo80, futuro.hi80,
                    color="#21768a", alpha=0.28, label="80% aproximado")
    ax.plot(futuro.fecha_lunes, futuro.pronostico_cajas,
            color="#075367", lw=2, label="Puntual")
    ax.axvline(fechas[0], color="gray", ls=":", lw=1)
    ax.set_title(sku)
    ax.set_ylabel("Cajas/semana")
    ax.tick_params(axis="x", rotation=30)
    ax.tick_params(axis="y", labelleft=True)

ejes.flat[0].legend(fontsize=7)
fig.suptitle(
    f"Próximas 13 semanas · {MODELO_ELEGIDO} / {ESTRATEGIA_ELEGIDA}",
    y=1.02,
)
figura(fig, "10_pronostico_final_9_sku_intervalos")



# Bloque E2 99
# Repetimos solo la predicción final; NO volvemos a seleccionar modelos.
escenarios = [
    ("recuperacion_0", 0.0, True),
    ("recuperacion_50", 0.5, True),
    ("base_recuperacion_100", 1.0, True),
    ("sin_corregir_unidad", 1.0, False),
]

sens = []
for nombre, recuperacion, corregir_unidad in escenarios:
    if nombre == "base_recuperacion_100":
        pronostico_escenario = pf
    else:
        proyecciones, _ = predecir_origen(
            ventas, 156, [MODELO_ELEGIDO], [ESTRATEGIA_ELEGIDA],
            recuperacion, corregir_unidad,
        )
        pronostico_escenario = proyecciones[(MODELO_ELEGIDO, ESTRATEGIA_ELEGIDA)]

    for sku in SKUS:
        base = pf[sku].sum()
        total = pronostico_escenario[sku].sum()
        sens.append({
            "escenario": nombre,
            "sku": sku,
            "total_13_semanas_cajas": total,
            "cambio_vs_base_pct": 100 * (total / base - 1) if base else np.nan,
        })

sensibilidad = tabla(pd.DataFrame(sens), "11_sensibilidad_supuestos", max_filas=36)



# Bloque E2 101
# Todo número del texto final se extrae de tablas calculadas arriba.
avisos = pd.DataFrame(AVISOS)
tabla(avisos, "12_registro_ajustes_y_avisos", mostrar=False)

retornos = (
    avisos.assign(retorno=avisos.usado.eq("RETORNO_ESTACIONAL"))
    .groupby("candidato")
    .agg(
        ajustes=("usado", "size"),
        retornos=("retorno", "sum"),
        recortes_negativos=("recortes_negativos", "sum"),
    )
    .reset_index()
)
tabla(retornos, "12_salud_ajustes")

met_sku = met_test.set_index("nivel").loc["SKU"]
bench_sku = resumir(base_test, ["nivel"]).set_index("nivel").loc["SKU"]
inter = diagnostico[diagnostico.ADI >= 1.32].sku.tolist()
elegido_dev = ranking.iloc[0]
c95 = cobertura[
    (cobertura.nivel == "SKU") & (cobertura.intervalo_pct == 95)
].iloc[0]
c80 = cobertura[
    (cobertura.nivel == "SKU") & (cobertura.intervalo_pct == 80)
].iloc[0]
sumas = final_sku.groupby("sku").pronostico_cajas.sum().sort_values(ascending=False)

# Construcción del resumen a partir de los resultados calculados.
lineas = ["### Resultados del análisis", ""]
lineas.append(
    f"- **Receta elegida solo en desarrollo:** {MODELO_ELEGIDO} + "
    f"{ESTRATEGIA_ELEGIDA}; puntaje ponderado {elegido_dev.puntaje:.2f}."
)

mejora = "mejora" if met_sku.WAPE_pct < bench_sku.WAPE_pct else "no mejora"
lineas.append(
    f"- **Prueba externa SKU:** WAPE {met_sku.WAPE_pct:.2f}%, "
    f"MASE {met_sku.MASE:.3f}, sesgo {met_sku.sesgo_cajas:.2f} cajas por par "
    f"y sesgo relativo {met_sku.sesgo_pct:.2f}%. "
    f"El ingenuo estacional BU obtiene WAPE {bench_sku.WAPE_pct:.2f}%. "
    f"La receta elegida {mejora} esa referencia en esta prueba; "
    "no se cambia de ganador retrospectivamente."
)

advertencia_95 = (
    "La banda95 subcubre: debe advertirse al planificar."
    if c95.cobertura_pct < 95 else
    "La banda95 alcanza o supera el nominal agregado en esta muestra; "
    "revisar por SKU y horizonte."
)
advertencia_80 = (
    "es conservadora en esta muestra y su anchura puede elevar el inventario."
    if c80.cobertura_pct > 85 else
    "revisar anchura y cobertura por SKU antes de usar las bandas para stock."
)
lineas.append(
    f"- **Bandas externas SKU:** cobertura80 = {c80.cobertura_pct:.2f}% y "
    f"cobertura95 = {c95.cobertura_pct:.2f}%. {advertencia_95} "
    f"La cobertura80 difiere del nominal en {c80.cobertura_pct - 80:+.2f} puntos: "
    f"{advertencia_80}"
)
lineas.append(
    f"- **Anomalías documentadas:** {len(anomalias)} registros en "
    f"`03_tabla_anomalias_deteccion_tratamiento.csv` "
    f"({', '.join(f'{k}: {v}' for k, v in anomalias.anomalia.value_counts().items())}). "
    "Los quiebres candidatos se conservan y los evalúa la validación temporal."
)
lineas.append(
    f"- **Intermitencia en desarrollo:** {', '.join(inter) or 'ningún SKU con ADI≥1,32'}. "
    "Los ceros se conservan y se contrasta SBA sin imponer su selección."
)
lineas.append(
    f"- **Proyección final:** {final_sku.pronostico_cajas.sum():,.1f} cajas "
    f"en 13 semanas; mayor volumen acumulado: {sumas.index[0]} "
    f"({sumas.iloc[0]:,.1f} cajas). "
    "La suma por familia y planta coincide exactamente con los SKU."
)
lineas.extend(["",
    "**Interpretación y límites:** el objetivo reconstruido no es demanda observada; "
    "los días de quiebre no revelan qué ocurrió dentro del día. La promoción no "
    "es aleatoria y su asociación con ventas no identifica elasticidad causal. "
    "Promoción y precio no se usan como regresores porque su calendario futuro no está disponible (§5.2). "
    "Las bandas se centran en el pronóstico puntual; el sesgo se reporta como diagnóstico. "
    "La fase estacional familiar y los errores por nivel permiten explicar "
    "los límites del reparto fijo TD. Las bandas son aproximadas y los errores "
    "de ventanas solapadas están correlacionados. El ranking no es evidencia "
    "de dominancia universal; hay solo tres ciclos anuales.",
    "",
    "**Entrada a E2:** usar `10_traspaso_parte_C_pronostico_sigma.csv`, "
    "incluyendo fecha, h, pronóstico, σ, sesgo y origen de calibración. "
    "Integrar merma por línea y sobrellenado desde 1.A; no derivarlos de ventas ni inventarlos.",
])

salida = "\n".join(lineas) + "\n"
display(Markdown(salida))
(SAL / "conclusiones_generadas.md").write_text(salida, encoding="utf-8")

guardar_json({
    "seleccion": SELECCION,
    "firma": FIRMA_SELECCION,
    "metricas_prueba": met_test.to_dict("records"),
    "cobertura_prueba": cobertura.to_dict("records"),
    "pronostico_total_cajas": float(final_sku.pronostico_cajas.sum()),
}, "resumen_ejecutivo.json")


# Bloque E2 104
# Archivo de resultados y evidencia de reproducibilidad.
tabla(pd.DataFrame(comprobaciones), "09_comprobaciones", mostrar=False)

entorno = {
    "python": sys.version,
    "plataforma": platform.platform(),
    "paquetes": {paquete: im.version(paquete) for paquete in VERSIONES},
    "semilla": SEED,
    "commit_docente": CFG["commit_fuentes"],
    "firma_seleccion": FIRMA_SELECCION,
    "firma_calibracion": FIRMA_CALIBRACION,
}
guardar_json(entorno, "entorno_ejecucion.json")

(SAL / "LEEME.txt").write_text(
    "Avance 1.B - Pronóstico de demanda. Ejecutar todas las celdas en orden.\n"
    "El archivo 10_traspaso_parte_C_pronostico_sigma.csv es la salida para 1.C.\n"
    "Integrar calidad desde 1.A; crudos inmutables y correcciones trazables.\n"
    "Seleccion cerrada con objetivos hasta 136; prueba externa 137-156.\n",
    encoding="utf-8",
)

archivo_zip = Path(shutil.make_archive(
    str(SAL.parent / "Resultados_Avance1B"), "zip", SAL
))
print(f"Ejecución completa: {len(comprobaciones)} controles; "
      f"{len(final_sku)} pronósticos de SKU.")
display(FileLink(str(archivo_zip.relative_to(Path.cwd()))))


# Bloque E2 107
OUT_C = RES / "parte_1c"
OUT_C.mkdir(parents=True, exist_ok=True)

# ---- (1) Merma por línea, desde 1A ----
rho_c = df_rho[["linea", "rho_sin_evento_especial", "rho_total_diez_semanas"]].rename(columns={
    "linea": "linea_envasado", "rho_sin_evento_especial": "rho_linea", "rho_total_diez_semanas": "rho_linea_conservador"})
rho_c["factor_produccion"] = 1 / (1 - rho_c.rho_linea)                    # cajas a producir por caja vendible
rho_c["factor_produccion_conservador"] = 1 / (1 - rho_c.rho_linea_conservador)

# ---- (2) Sobrellenado por formato, desde 1A ----
sob_c = df_sob[["formato_L", "sobrellenado_mL_bot", "litros_extra_por_caja"]].rename(
    columns={"litros_extra_por_caja": "litros_jarabe_extra_por_caja"})

# ---- (3) y (4) Pronóstico y sigma por SKU y horizonte, desde 1B; factor de seguridad adicional ----
fmt_sku = maestro[["sku", "formato_L", "botellas_por_caja"]].drop_duplicates()
entrada_e2 = (
    traspaso
    .merge(fmt_sku, on="sku", how="left", validate="many_to_one")
    .merge(rho_c, on="linea_envasado", how="left", validate="many_to_one")
    .merge(sob_c, on="formato_L", how="left", validate="many_to_one")
    .rename(columns={"h": "t", "pronostico_cajas": "d_hat_cajas", "sigma_i_h_desarrollo": "sigma_hat_cajas",
                     "sigma_prueba": "sigma_prueba_auditoria"})
)
columnas_e2 = [
    "sku", "familia", "linea_envasado", "formato_L", "botellas_por_caja", "litros_por_caja",
    "t", "semana", "fecha_lunes",
    "d_hat_cajas", "sigma_hat_cajas", "lo80", "hi80", "lo95", "hi95",
    "rho_linea", "rho_linea_conservador", "factor_produccion", "factor_produccion_conservador",
    "sobrellenado_mL_bot", "litros_jarabe_extra_por_caja",
    "sesgo_i_h_desarrollo", "sigma_prueba_auditoria",
    "factor_seguridad_desarrollo", "nivel_servicio_base",
]
entrada_e2 = entrada_e2[columnas_e2].sort_values(["sku", "t"]).reset_index(drop=True)
entrada_e2.to_csv(OUT_C / "traspaso_entrega2.csv", index=False, encoding="utf-8")
print(f"Tabla de traspaso: {len(entrada_e2)} filas ({entrada_e2.sku.nunique()} SKU × {entrada_e2.t.nunique()} semanas)")
display(entrada_e2.head(13).round(4))


# Bloque E2 109
# C1 · ρℓ por línea
c1 = rho_c.copy()
c1.to_csv(OUT_C / "C1_rho_por_linea.csv", index=False)
print("C1 · Tasa de merma efectiva por línea\n"); print(c1.round(4).to_string(index=False))

# C2 · Sobrellenado por formato
c2 = sob_c.copy()
c2.to_csv(OUT_C / "C2_sobrellenado_por_formato.csv", index=False)
print("\nC2 · Sobrellenado medio por formato\n"); print(c2.round(4).to_string(index=False))

# C3 · d̂_it (SKU × t) y C4 · σ̂_i,h (SKU × h)
c3 = entrada_e2.pivot(index="sku", columns="t", values="d_hat_cajas")
c3["Total 13 sem"] = c3.sum(axis=1)
c3.loc["Total planta"] = c3.sum()
c3.to_csv(OUT_C / "C3_pronostico_dhat.csv")
c4 = entrada_e2.pivot(index="sku", columns="t", values="sigma_hat_cajas")
c4.to_csv(OUT_C / "C4_sigma_error.csv")
print("\nC3 · Pronóstico puntual d̂_it (cajas/semana)"); display(c3.round(0))
print("C4 · Desviación estándar del error σ̂_i,h (cajas)"); display(c4.round(0))

# C5 · σ del error acumulado para lead times (complemento para el stock de seguridad)
c5 = sigma_acum.copy()
c5.to_csv(OUT_C / "C5_sigma_error_acumulado_lead_time.csv", index=False)
print("C5 · σ del error acumulado por lead time L (semanas)"); display(c5.pivot(index="sku", columns="L", values="sigma_error_acumulado").round(0))
# C8 · calibración unilateral para el stock de seguridad de E2.
c8 = factores_seguridad.copy()
c8.to_csv(OUT_C / "C8_factor_seguridad_desarrollo.csv", index=False)
print("C8 · Factor empírico unilateral, calculado sin usar la prueba")
display(c8.round(4))



# Bloque E2 111
ref = entrada_e2.assign(
    cajas_brutas=lambda d: d.d_hat_cajas * d.factor_produccion,
    litros_nominales=lambda d: d.cajas_brutas * d.litros_por_caja,
    litros_jarabe_extra=lambda d: d.cajas_brutas * d.litros_jarabe_extra_por_caja,
)
carga = (ref.groupby(["linea_envasado", "t"])
         .agg(d_hat_cajas=("d_hat_cajas", "sum"), cajas_brutas=("cajas_brutas", "sum"),
              litros_nominales=("litros_nominales", "sum"), litros_jarabe_extra=("litros_jarabe_extra", "sum"))
         .reset_index())
carga.to_csv(OUT_C / "C6_carga_referencia_por_linea.csv", index=False)
res_carga = carga.groupby("linea_envasado")[["d_hat_cajas", "cajas_brutas", "litros_nominales", "litros_jarabe_extra"]].sum()
res_carga["cajas_extra_por_merma"] = res_carga.cajas_brutas - res_carga.d_hat_cajas
res_carga["pct_jarabe_extra"] = 100 * res_carga.litros_jarabe_extra / res_carga.litros_nominales
print("Totales de referencia en las 13 semanas, por línea\n"); print(res_carga.round(1).to_string())

fig, ax = plt.subplots(1, 2, figsize=(13, 4))
for lin, g in carga.groupby("linea_envasado"):
    ax[0].plot(g.t, g.cajas_brutas, marker="o", label=f"{lin} · cajas a envasar (con merma)")
    ax[0].plot(g.t, g.d_hat_cajas, ls="--", alpha=0.6, label=f"{lin} · d̂ (vendibles)")
    ax[1].bar(g.t + (-0.2 if lin == "L1" else 0.2), g.litros_jarabe_extra, width=0.4, label=lin)
ax[0].set_xlabel("Semana del horizonte t"); ax[0].set_ylabel("Cajas por semana"); ax[0].legend(fontsize=8)
ax[0].set_title("Pronóstico y cajas a envasar por línea", fontweight="bold")
ax[1].set_xlabel("Semana del horizonte t"); ax[1].set_ylabel("Litros de jarabe extra por sobrellenado"); ax[1].legend(fontsize=8)
ax[1].set_title("Consumo adicional de mezcla por sobrellenado", fontweight="bold")
fig.tight_layout(); fig.savefig(OUT_C / "C6_carga_referencia_por_linea.png", dpi=130); plt.close("all")


# Bloque E2 113
chk_c = {}
chk_c["Factor de seguridad trazable a desarrollo"] = bool(
    entrada_e2.factor_seguridad_desarrollo.gt(0).all() and
    np.allclose(entrada_e2.factor_seguridad_desarrollo,
        entrada_e2.sku.map(factores_seguridad.set_index("sku").factor_seguridad_desarrollo)))
chk_c["117 filas = 9 SKU × 13 semanas"] = len(entrada_e2) == len(SKUS) * CFG["h"]
chk_c["Sin pares (SKU, t) duplicados"] = int(entrada_e2[["sku", "t"]].duplicated().sum()) == 0
chk_c["t = 1…13 para cada SKU"] = bool((entrada_e2.groupby("sku").t.apply(lambda s: sorted(s) == list(range(1, CFG["h"] + 1)))).all())
chk_c["Sin valores faltantes en los 4 parámetros"] = bool(entrada_e2[["d_hat_cajas", "sigma_hat_cajas", "rho_linea",
                                                                     "sobrellenado_mL_bot", "litros_jarabe_extra_por_caja"]].notna().all().all())
chk_c["0 ≤ ρℓ < 1"] = bool(entrada_e2.rho_linea.between(0, 1, inclusive="left").all())
chk_c["d̂ ≥ 0 y σ̂ > 0"] = bool((entrada_e2.d_hat_cajas >= 0).all() and (entrada_e2.sigma_hat_cajas > 0).all())
chk_c["L jarabe/caja = botellas × mL / 1000"] = bool(np.allclose(entrada_e2.litros_jarabe_extra_por_caja,
                                                                   entrada_e2.botellas_por_caja * entrada_e2.sobrellenado_mL_bot / 1000))
chk_c["ρℓ coincide con la carta p de 1A"] = bool(np.allclose(entrada_e2.rho_linea,
                                                             entrada_e2.linea_envasado.map(df_rho.set_index("linea").rho_sin_evento_especial)))
chk_c["d̂ y σ̂ coinciden con la salida de 1B"] = bool(np.allclose(
    entrada_e2.set_index(["sku", "t"]).d_hat_cajas, traspaso.set_index(["sku", "h"]).pronostico_cajas.reindex(entrada_e2.set_index(["sku", "t"]).index))
    and np.allclose(entrada_e2.set_index(["sku", "t"]).sigma_hat_cajas,
                    traspaso.set_index(["sku", "h"]).sigma_i_h_desarrollo.reindex(entrada_e2.set_index(["sku", "t"]).index)))
chk_c["Bandas contienen al pronóstico (lo95 ≤ lo80 ≤ d̂ ≤ hi80 ≤ hi95)"] = bool(
    ((entrada_e2.lo95 <= entrada_e2.lo80 + 1e-9) & (entrada_e2.lo80 <= entrada_e2.d_hat_cajas + 1e-9)
     & (entrada_e2.d_hat_cajas <= entrada_e2.hi80 + 1e-9) & (entrada_e2.hi80 <= entrada_e2.hi95 + 1e-9)).all())

# Coherencia 1A ↔ 1B: el volumen anual usado para el sobrellenado (1A) frente a la demanda transformada de 1B
dem_1b = pd.read_csv(TAB / "10_datos_transformados_trazables.csv")
anual_1b = dem_1b.groupby("sku").demanda_estimada.mean() * 52
coh = pd.DataFrame({"cajas_anio_1A": dem_anual, "cajas_anio_1B": anual_1b})
coh["dif_pct"] = 100 * (coh.cajas_anio_1A / coh.cajas_anio_1B - 1)
coh.to_csv(OUT_C / "C7_coherencia_demanda_1A_1B.csv")
dif_total = 100 * (coh.cajas_anio_1A.sum() / coh.cajas_anio_1B.sum() - 1)
chk_c["Volumen anual 1A coincide con 1B (|dif. total| < 1 %)"] = abs(dif_total) < 1.0

print(pd.Series(chk_c).to_string())
print(f"\nVolumen anual de demanda: 1A = {coh.cajas_anio_1A.sum():,.0f} cajas · 1B = {coh.cajas_anio_1B.sum():,.0f} cajas "
      f"(diferencia {dif_total:+.2f} %; la diferencia refleja el manejo de faltantes y salvaguardas de revisión de unidades).")
assert all(chk_c.values()), "Falló alguna verificación de la Parte 1C"
print("Todas las verificaciones de la Parte 1C pasaron.")


# Bloque E2 115
r = c1.set_index("linea_envasado"); s = c2.set_index("formato_L")
texto = ["### Parámetros comprometidos para la Entrega 2", ""]
texto.append("- **Merma ρℓ:** " + "; ".join(
    f"{l} = {100*v.rho_linea:.2f} % (conservador {100*v.rho_linea_conservador:.2f} %), producir {v.factor_produccion:.4f} cajas por caja vendible"
    for l, v in r.iterrows()) + ".")
texto.append("- **Sobrellenado:** " + "; ".join(
    f"{f:g} L = {v.sobrellenado_mL_bot:.2f} mL/botella → {v.litros_jarabe_extra_por_caja:.4f} L de jarabe extra por caja"
    for f, v in s.iterrows()) + ".")
texto.append(f"- **Pronóstico d̂ᵢₜ:** {entrada_e2.d_hat_cajas.sum():,.0f} cajas en 13 semanas "
             f"(semana pico t = {int(c3.drop(index='Total planta').drop(columns='Total 13 sem').sum().idxmax())}); "
             f"modelo {MODELO_ELEGIDO} con reconciliación {ESTRATEGIA_ELEGIDA}.")
texto.append(f"- **σ̂ᵢ,ₕ:** entre {entrada_e2.sigma_hat_cajas.min():,.0f} y {entrada_e2.sigma_hat_cajas.max():,.0f} cajas; "
             "varía por SKU y por horizonte, por lo que el stock de seguridad debe usar σ̂ᵢ,ₕ (o el σ del error acumulado en el lead time, C5), no un valor único.")
texto.append(f"- **Carga de referencia:** la merma agrega {res_carga.cajas_extra_por_merma.sum():,.0f} cajas a envasar y el sobrellenado "
             f"{res_carga.litros_jarabe_extra.sum():,.0f} L de jarabe en el horizonte, si se produjera exactamente el pronóstico.")
texto += ["", "**Supuestos que viajan con la tabla:** ρℓ excluye el evento especial de la semana 8 de L2 (usar el conservador en "
          "sensibilidad); el sobrellenado corresponde al régimen actual y desaparece si se recentra el llenador (sección 4 de 1A); "
          "d̂ estima demanda (no ventas), con censura corregida; σ̂ proviene de errores fuera de muestra del desarrollo y su "
          "cobertura se verificó en la prueba externa (1B)."]
display(Markdown("\n".join(texto)))
(OUT_C / "resumen_parte_1c.md").write_text("\n".join(texto), encoding="utf-8")

out=Path('resultados/entrada')
out.mkdir(exist_ok=True,parents=True)
entrada_e2.to_csv(out/'traspaso_entrega2.csv',index=False)
normalizados.to_csv(out/'errores_desarrollo.csv',index=False)
test.to_csv(out/'externa.csv',index=False)
sigma_acum.to_csv(out/'C5_sigma_error_acumulado_lead_time.csv',index=False)
