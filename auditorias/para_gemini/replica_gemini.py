from pathlib import Path
import numpy as np
import pandas as pd

TOL = 1e-9


def menor_o_igual_tol(a: float, b: float, tol: float = TOL) -> bool:
    """Devuelve verdadero si a <= b dentro de una tolerancia relativa."""
    escala = max(abs(a), abs(b), 1.0)
    return (a - b) <= tol * escala


def cargar_y_completar_velas(ruta_csv: Path) -> dict[str, pd.DataFrame]:
    bruto = pd.read_csv(ruta_csv)
    bruto["fecha"] = pd.to_datetime(bruto["fecha"], utc=True)
    salida = {}
    for activo, grupo in bruto.groupby("activo", sort=True):
        df = grupo.sort_values("fecha").set_index("fecha").copy()
        rango = pd.date_range(start=df.index.min(), end=df.index.max(), freq="1h", tz="UTC")
        df = df.reindex(rango)
        df.index.name = "fecha"

        df["cierre"] = df["cierre"].ffill()
        faltan = df["apertura"].isna()
        for col in ("apertura", "maximo", "minimo"):
            df.loc[faltan, col] = df.loc[faltan, "cierre"]
        df["volumen"] = df["volumen"].fillna(0.0)
        df["num_operaciones"] = df["num_operaciones"].fillna(0).astype(int)
        df["activo"] = activo
        salida[activo] = df
    return salida


def calcular_indicadores_y_senal(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    cierre_prev = out["cierre"].shift(1)
    tr = pd.concat(
        [
            out["maximo"] - out["minimo"],
            (out["maximo"] - cierre_prev).abs(),
            (out["minimo"] - cierre_prev).abs(),
        ],
        axis=1,
    ).max(axis=1)
    out["atr"] = tr.rolling(window=14, min_periods=14).mean()

    precio_tipico = (out["maximo"] + out["minimo"] + out["cierre"]) / 3.0
    dia = out.index.normalize()
    acum_pv = (precio_tipico * out["volumen"]).groupby(dia).cumsum()
    acum_v = out["volumen"].groupby(dia).cumsum()
    vwap = np.where(acum_v > 0.0, acum_pv / acum_v, np.nan)

    cierre_20 = out["cierre"].shift(20)
    valida = (~np.isnan(vwap)) & (~cierre_20.isna()) & (~out["atr"].isna())
    out["senal"] = np.where(
        valida & (out["cierre"] > vwap) & (out["cierre"] > cierre_20),
        1,
        0,
    )
    return out


def simular_serie(
    aperturas: np.ndarray,
    minimos: np.ndarray,
    cierres: np.ndarray,
    num_ops: np.ndarray,
    atrs: np.ndarray,
    senales: np.ndarray,
    riesgos: np.ndarray,
    capital_inicial: float,
    etiquetas: list,
    nombre_activo: str | None = None,
    es_caso_limite: bool = False,
    nombre_caso: str | None = None,
):
    efectivo = float(capital_inicial)
    cantidad = 0.0
    stop = np.nan
    bloqueado = False
    detenido = False
    fecha_detencion = None

    capital_max = float(capital_inicial)
    caida_max = 0.0
    comision_total = 0.0
    ejecuciones = []

    n = len(aperturas)
    for t in range(n):
        if t == 0:
            capital = efectivo + cantidad * cierres[t]
            if capital > capital_max:
                capital_max = capital
            caida = (capital / capital_max) - 1.0
            if caida < caida_max:
                caida_max = caida
            continue

        senal_prev = int(senales[t - 1])
        atr_prev = float(atrs[t - 1]) if not np.isnan(atrs[t - 1]) else np.nan
        riesgo_t = float(riesgos[t])
        ap = float(aperturas[t])
        mi = float(minimos[t])
        ci = float(cierres[t])
        ops = int(num_ops[t])
        etiqueta = etiquetas[t]

        # Paso A: desbloqueo
        if senal_prev == 0:
            bloqueado = False

        # Paso B: velas sin mercado
        if ops > 0:
            # Paso C: apertura
            if cantidad > 0.0 and (senal_prev == 0 or detenido):
                motivo = "parada" if detenido else "señal"
                precio_ej = ap * 0.9995
                ingreso = cantidad * precio_ej
                comision = ingreso * 0.001
                efectivo += ingreso - comision
                comision_total += comision
                fila = {
                    "lado": "venta",
                    "motivo": motivo,
                    "cantidad": -cantidad,
                    "precio": precio_ej,
                    "comision": comision,
                }
                if es_caso_limite:
                    fila = {"caso": nombre_caso, "vela": int(etiqueta), **fila}
                else:
                    fila = {"activo": nombre_activo, "fecha": etiqueta, **fila}
                ejecuciones.append(fila)
                cantidad = 0.0
                stop = np.nan
            elif cantidad == 0.0 and senal_prev == 1 and (not bloqueado) and (not detenido):
                if not np.isnan(atr_prev) and atr_prev > 0.0:
                    entrada = ap * 1.0005
                    stop_calc = entrada - 2.0 * atr_prev
                    if stop_calc > 0.0 and (not menor_o_igual_tol(ap, stop_calc)):
                        pago = entrada * 1.001
                        recibo = stop_calc * 0.9995 * 0.999
                        if (pago - recibo) > 0.0:
                            q = min(efectivo * riesgo_t / (pago - recibo), efectivo / pago)
                            if q > 0.0:
                                comision = q * entrada * 0.001
                                efectivo -= q * entrada + comision
                                comision_total += comision
                                cantidad = q
                                stop = stop_calc
                                fila = {
                                    "lado": "compra",
                                    "motivo": "señal",
                                    "cantidad": q,
                                    "precio": entrada,
                                    "comision": comision,
                                }
                                if es_caso_limite:
                                    fila = {"caso": nombre_caso, "vela": int(etiqueta), **fila}
                                else:
                                    fila = {"activo": nombre_activo, "fecha": etiqueta, **fila}
                                ejecuciones.append(fila)

            # Paso D: stop
            if cantidad > 0.0 and menor_o_igual_tol(mi, stop):
                precio_mercado = min(ap, stop)
                precio_ej = precio_mercado * 0.9995
                ingreso = cantidad * precio_ej
                comision = ingreso * 0.001
                efectivo += ingreso - comision
                comision_total += comision
                fila = {
                    "lado": "venta",
                    "motivo": "stop",
                    "cantidad": -cantidad,
                    "precio": precio_ej,
                    "comision": comision,
                }
                if es_caso_limite:
                    fila = {"caso": nombre_caso, "vela": int(etiqueta), **fila}
                else:
                    fila = {"activo": nombre_activo, "fecha": etiqueta, **fila}
                ejecuciones.append(fila)
                cantidad = 0.0
                stop = np.nan
                bloqueado = True

        # Paso E: cierre
        capital = efectivo + cantidad * ci
        if capital > capital_max:
            capital_max = capital
        caida = (capital / capital_max) - 1.0
        if caida < caida_max:
            caida_max = caida

        if (not detenido) and menor_o_igual_tol(capital, 0.85 * capital_max):
            detenido = True
            fecha_detencion = etiqueta

    capital_final = efectivo + cantidad * float(cierres[-1])
    resumen = {
        "activo": nombre_activo,
        "compras": sum(1 for e in ejecuciones if e["lado"] == "compra"),
        "ventas_senal": sum(1 for e in ejecuciones if e["lado"] == "venta" and e["motivo"] == "señal"),
        "ventas_stop": sum(1 for e in ejecuciones if e["lado"] == "venta" and e["motivo"] == "stop"),
        "ventas_parada": sum(1 for e in ejecuciones if e["lado"] == "venta" and e["motivo"] == "parada"),
        "capital_final": capital_final,
        "comision_total": comision_total,
        "caida_maxima": caida_max,
        "fecha_detencion": fecha_detencion,
    }
    return resumen, ejecuciones, capital_final


def main() -> None:
    carpeta = Path(__file__).resolve().parent
    ruta_velas = carpeta / "velas_2020.csv"
    ruta_casos = carpeta / "casos_limite.csv"
    ruta_resultado = carpeta / "resultado_gemini.csv"
    ruta_casos_salida = carpeta / "casos_limite_gemini.csv"

    series = cargar_y_completar_velas(ruta_velas)
    todas_ejecuciones = []
    resumenes = []

    for activo, df in series.items():
        df_ind = calcular_indicadores_y_senal(df)
        etiquetas = [idx.strftime("%Y-%m-%d %H:%M:%S") for idx in df_ind.index]
        riesgos = np.full(len(df_ind), 0.01, dtype=float)
        resumen, ej, _ = simular_serie(
            aperturas=df_ind["apertura"].to_numpy(dtype=float),
            minimos=df_ind["minimo"].to_numpy(dtype=float),
            cierres=df_ind["cierre"].to_numpy(dtype=float),
            num_ops=df_ind["num_operaciones"].to_numpy(dtype=int),
            atrs=df_ind["atr"].to_numpy(dtype=float),
            senales=df_ind["senal"].to_numpy(dtype=int),
            riesgos=riesgos,
            capital_inicial=10000.0,
            etiquetas=etiquetas,
            nombre_activo=activo,
            es_caso_limite=False,
        )
        resumenes.append(resumen)
        todas_ejecuciones.extend(ej)

    cols_res = ["activo", "fecha", "lado", "motivo", "cantidad", "precio", "comision"]
    pd.DataFrame(todas_ejecuciones, columns=cols_res).to_csv(ruta_resultado, index=False)

    casos_df = pd.read_csv(ruta_casos)
    filas_casos = []
    for caso, grupo in casos_df.groupby("caso", sort=False):
        g = grupo.sort_values("vela").reset_index(drop=True)
        cap_ini = float(g.loc[0, "capital_inicial"])
        _, ej, cap_final = simular_serie(
            aperturas=g["apertura"].to_numpy(dtype=float),
            minimos=g["minimo"].to_numpy(dtype=float),
            cierres=g["cierre"].to_numpy(dtype=float),
            num_ops=g["num_operaciones"].to_numpy(dtype=int),
            atrs=g["atr"].to_numpy(dtype=float),
            senales=g["senal"].to_numpy(dtype=int),
            riesgos=g["riesgo_por_operacion"].to_numpy(dtype=float),
            capital_inicial=cap_ini,
            etiquetas=g["vela"].tolist(),
            es_caso_limite=True,
            nombre_caso=caso,
        )
        if ej:
            for fila in ej:
                fila["capital_final"] = cap_final
                filas_casos.append(fila)
        else:
            filas_casos.append(
                {
                    "caso": caso,
                    "vela": 0,
                    "lado": "ninguna",
                    "motivo": 0,
                    "cantidad": 0,
                    "precio": 0,
                    "comision": 0,
                    "capital_final": cap_final,
                }
            )

    cols_casos = ["caso", "vela", "lado", "motivo", "cantidad", "precio", "comision", "capital_final"]
    pd.DataFrame(filas_casos, columns=cols_casos).to_csv(ruta_casos_salida, index=False)

    print("=== RESUMEN POR ACTIVO ===")
    print(pd.DataFrame(resumenes).to_string(index=False))
    print("\n=== CASOS LIMITE ===")
    print(pd.DataFrame(filas_casos).to_string(index=False))


if __name__ == "__main__":
    main()
