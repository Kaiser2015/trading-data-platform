import pandas as pd
import numpy as np

# 1. Cargar datos
raw = pd.read_csv('velas_2020.csv')
raw['fecha'] = pd.to_datetime(raw['fecha'], utc=True)

def preparar_datos(df_activo):
    df = df_activo.sort_values('fecha').set_index('fecha').copy()
    rango_completo = pd.date_range(start=df.index.min(), end=df.index.max(), freq='1h', tz='UTC')
    df = df.reindex(rango_completo)
    df.index.name = 'fecha'
    
    # Completar horas faltantes
    df['cierre'] = df['cierre'].ffill()
    faltantes = df['apertura'].isna()
    for col in ['apertura', 'maximo', 'minimo']:
        df.loc[faltantes, col] = df.loc[faltantes, 'cierre']
    df['volumen'] = df['volumen'].fillna(0.0)
    df['num_operaciones'] = df['num_operaciones'].fillna(0).astype(int)
    df['activo'] = df['activo'].ffill().bfill()
    return df

def calcular_indicadores_y_senal(df):
    df = df.copy()
    # Rango verdadero
    prev_cierre = df['cierre'].shift(1)
    tr1 = df['maximo'] - df['minimo']
    tr2 = (df['maximo'] - prev_cierre).abs()
    tr3 = (df['minimo'] - prev_cierre).abs()
    df['tr'] = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    
    # ATR: promedio simple del rango verdadero de las últimas 14 velas
    df['atr'] = df['tr'].rolling(window=14, min_periods=14).mean()
    
    # VWAP del día (desde las 00:00 UTC del mismo día hasta la vela actual incluida)
    tp = (df['maximo'] + df['minimo'] + df['cierre']) / 3.0
    df['tp_vol'] = tp * df['volumen']
    dia = df.index.normalize()
    cum_tp_vol = df['tp_vol'].groupby(dia).cumsum()
    cum_vol = df['volumen'].groupby(dia).cumsum()
    df['vwap'] = np.where(cum_vol > 0, cum_tp_vol / cum_vol, np.nan)
    
    # Señal: cierre(t) > VWAP(t) y cierre(t) > cierre(t-20)
    cond_vwap = df['cierre'] > df['vwap']
    cond_sma = df['cierre'] > df['cierre'].shift(20)
    indicadores_validos = df['vwap'].notna() & df['cierre'].shift(20).notna()
    df['senal'] = np.where(indicadores_validos & cond_vwap & cond_sma, 1, 0)
    return df

def ejecutar_backtest(df, activo):
    efectivo = 10000.0
    cantidad = 0.0
    stop = np.nan
    bloqueado = False
    detenido = False
    fecha_detencion = None
    
    capital_max = 10000.0
    caida_max = 0.0
    comision_total = 0.0
    ejecuciones = []
    
    fechas = df.index
    aperturas = df['apertura'].to_numpy()
    minimos = df['minimo'].to_numpy()
    cierres = df['cierre'].to_numpy()
    num_ops = df['num_operaciones'].to_numpy()
    atrs = df['atr'].to_numpy()
    senales = df['senal'].to_numpy()
    
    n = len(df)
    for t in range(n):
        if t == 0:
            capital = efectivo + cantidad * cierres[t]
            if capital > capital_max:
                capital_max = capital
            caida = (capital / capital_max) - 1.0
            if caida < caida_max:
                caida_max = caida
            continue
            
        senal_prev = senales[t - 1]
        atr_prev = atrs[t - 1]
        ap = aperturas[t]
        mi = minimos[t]
        ci = cierres[t]
        ops = num_ops[t]
        fecha = fechas[t].strftime('%Y-%m-%d %H:%M:%S')
        
        # Paso A: desbloqueo
        if senal_prev == 0:
            bloqueado = False
            
        # Paso B: velas sin mercado
        if ops > 0:
            # Paso C: apertura
            if cantidad > 0 and (senal_prev == 0 or detenido):
                motivo = 'parada' if detenido else 'señal'
                precio_ej = ap * 0.9995
                ingreso = cantidad * precio_ej
                comision = ingreso * 0.001
                efectivo += ingreso - comision
                comision_total += comision
                ejecuciones.append({
                    'activo': activo,
                    'fecha': fecha,
                    'lado': 'venta',
                    'motivo': motivo,
                    'cantidad': -cantidad,
                    'precio': precio_ej,
                    'comision': comision
                })
                cantidad = 0.0
                stop = np.nan
            elif cantidad == 0 and senal_prev == 1 and (not bloqueado) and (not detenido):
                if not np.isnan(atr_prev) and atr_prev > 0:
                    entrada = ap * 1.0005
                    stop_calc = entrada - 2.0 * atr_prev
                    if stop_calc > 0:
                        pago = entrada * 1.001
                        recibo = stop_calc * 0.9995 * 0.999
                        if pago - recibo > 0:
                            q = min(efectivo * 0.01 / (pago - recibo), efectivo / pago)
                            if q > 0:
                                comision = q * entrada * 0.001
                                efectivo -= q * entrada + comision
                                comision_total += comision
                                cantidad = q
                                stop = stop_calc
                                ejecuciones.append({
                                    'activo': activo,
                                    'fecha': fecha,
                                    'lado': 'compra',
                                    'motivo': 'señal',
                                    'cantidad': q,
                                    'precio': entrada,
                                    'comision': comision
                                })
                                
            # Paso D: stop
            if cantidad > 0 and mi <= stop:
                precio_mercado = min(ap, stop)
                precio_ej = precio_mercado * 0.9995
                ingreso = cantidad * precio_ej
                comision = ingreso * 0.001
                efectivo += ingreso - comision
                comision_total += comision
                ejecuciones.append({
                    'activo': activo,
                    'fecha': fecha,
                    'lado': 'venta',
                    'motivo': 'stop',
                    'cantidad': -cantidad,
                    'precio': precio_ej,
                    'comision': comision
                })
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
            
        if (not detenido) and capital <= 0.85 * capital_max:
            detenido = True
            fecha_detencion = fecha
            
    capital_final = efectivo + cantidad * cierres[-1]
    resumen = {
        'activo': activo,
        'velas_totales': n,
        'compras': sum(1 for e in ejecuciones if e['lado'] == 'compra'),
        'ventas_senal': sum(1 for e in ejecuciones if e['lado'] == 'venta' and e['motivo'] == 'señal'),
        'ventas_stop': sum(1 for e in ejecuciones if e['lado'] == 'venta' and e['motivo'] == 'stop'),
        'ventas_parada': sum(1 for e in ejecuciones if e['lado'] == 'venta' and e['motivo'] == 'parada'),
        'posicion_abierta_final': cantidad,
        'capital_final': capital_final,
        'comision_total': comision_total,
        'caida_maxima': caida_max,
        'fecha_detencion': fecha_detencion
    }
    return resumen, ejecuciones

todas_ejecuciones = []
resumenes = []

for activo in ['BTC', 'ETH']:
    sub = raw[raw['activo'] == activo]
    df_prep = preparar_datos(sub)
    df_ind = calcular_indicadores_y_senal(df_prep)
    res, ej = ejecutar_backtest(df_ind, activo)
    resumenes.append(res)
    todas_ejecuciones.extend(ej)

df_ej = pd.DataFrame(todas_ejecuciones)
df_ej.to_csv('resultado_gemini.csv', index=False)