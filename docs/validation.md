# Anexo F — Evidencias de validacion
> Documento generado automaticamente por `apps/api/scripts/generate_docs.py`.
> No lo edites a mano: su contenido se lee del sistema real.

Generado el 28/11/2026.

## 1. Como obtener cada evidencia

| # | Evidencia | Como obtenerla |
| --- | --- | --- |
| 1 | Ejecucion de la bateria de tests | `cd apps/api && uv run pytest -v` |
| 2 | Resultado del caso de prueba 1 | `uv run pytest -v -k caso-1` |
| 3 | Resultado del caso de prueba 2 | `uv run pytest -v -k caso-2` |
| 4 | Respuesta JSON de `/credits/simulate` | Ver el comando del punto 4 mas abajo |
| 5 | Captura del frontend con el cronograma | [docs/evidence/04-simulador-cronograma.png](evidence/04-simulador-cronograma.png), o abrir http://localhost:5173 -> Nuevo credito -> Simular |
| 6 | Comparacion esperado vs obtenido | Tabla de la seccion 5 de este documento |
| 7 | Saldo final = 0 | Ultima fila de cada cronograma en [Anexo C](test-cases.md) |
| 8 | Contraste contra Excel | [prestameami-cronogramas.xlsx](evidence/prestameami-cronogramas.xlsx) — ver seccion 5 |

### Comando para la evidencia 4

```bash
TOKEN=$(curl -s -X POST http://localhost:8000/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@prestameami.pe","password":"admin123"}' | jq -r .access_token)

curl -s -X POST http://localhost:8000/api/credits/simulate \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{
    "client_id": 1,
    "amount": "150.00",
    "annual_rate": "30.00",
    "start_date": "2026-09-12",
    "term_days": 28,
    "installments_count": 4,
    "payment_frequency_days": 7,
    "grace_plan": ["total", "partial"]
  }' | jq
```

## 2. Resultado de la bateria de tests

```
$ uv run pytest -q
283 passed, 11 skipped, 2 warnings in 76.88s (0:01:16)
```

Los tests cubren la conversion de la TEA (15 % a 35 %), el metodo frances con cuota constante a 7 decimales, el plan de gracia por periodos (total y parcial), los limites de monto y plazo, el interes moratorio (TEA 60 %), el cobro en centimos, el bloqueo de clientes morosos y el flujo completo de la demo por HTTP.

## 3. Capturas de la aplicacion

Capturadas sobre la aplicacion en ejecucion (API en el puerto 8000 y frontend
en el 5173) con la base cargada por `scripts/seed.py`.

### Simulador con el cronograma frances

![Simulador de credito](evidence/04-simulador-cronograma.png)

El simulador muestra la tasa semanal con 7 decimales, la cuota constante, el
plan de gracia de cada periodo (T, P o S) y el cronograma completo, que cierra
en **saldo final 0**. Los mismos numeros que devuelve `POST /api/credits/simulate`
y que verifican los tests.

### Dashboard

![Dashboard](evidence/02-dashboard.png)

### Clientes

![Clientes](evidence/03-clientes.png)

### Morosos y clientes bloqueados

![Morosos](evidence/05-morosos.png)

### Interfaz en ingles (i18n)

![Dashboard en ingles](evidence/06-dashboard-en.png)

## 4. Contraste contra Excel

El archivo [prestameami-cronogramas.xlsx](evidence/prestameami-cronogramas.xlsx)
reconstruye los tres casos **con formulas vivas de Excel**, no con numeros
pegados. Cada hoja trae abajo una tabla que resta lo que calcula Excel menos lo
que devuelve el sistema; la columna Diferencia debe dar 0 en todas las filas.

| Concepto | Formula en la hoja |
| --- | --- |
| Tasa semanal | `=REDONDEAR((1+TEA)^(7/360)-1; 9)` |
| Cuota constante | `=REDONDEAR(PAGO(i; n - gracia; -saldo despues de la gracia); 7)` |
| Interes del periodo | `=REDONDEAR(saldo_anterior * i; 7)` |
| Gracia total (T) | cuota 0, saldo = saldo_anterior + interes |
| Gracia parcial (P) | cuota = interes, el saldo no cambia |
| Amortizacion (S) | `=REDONDEAR(cuota - interes; 7)` |
| Saldo | `=REDONDEAR(saldo_anterior - amortizacion; 7)` |
| Ultimo periodo | amortiza todo el saldo; interes = cuota - saldo (la cuota no cambia) |

La hoja **Simulador libre** permite cambiar capital, TEA, numero de periodos y
el plan de gracia (T / P / S por periodo), y recalcula el cronograma completo
dentro de Excel.

Esta equivalencia no se afirma de palabra: `tests/test_excel.py` regenera el
libro, se lo entrega a LibreOffice para que **recalcule de verdad** todas las
formulas, y compara celda por celda contra el motor. Si alguna vez divergen, la
bateria de tests se pone en rojo.

Para regenerarlo:

```bash
cd apps/api && uv run python scripts/generate_excel.py
```

## 5. Comparacion esperado vs obtenido

La columna **Esperado** son los valores calculados a mano con las formulas del enunciado (definidos en `apps/api/scripts/academic_cases.py`). La columna **Sistema** es lo que devuelve el motor al ejecutarse ahora mismo.

### Caso 1 — S/ 200.00, TEA 35 %, 14 dias, 2 cuotas semanales

| Variable | Esperado | Sistema | Diferencia | Resultado |
| --- | ---: | ---: | ---: | :---: |
| Tasa efectiva por periodo (%) | 0.5852426 | 0.5852426 | +0.0000000 | OK |
| Cuota constante | 100.8787177 | 100.8787177 | +0.0000000 | OK |
| Interes total | 1.7574354 | 1.7574354 | +0.0000000 | OK |
| Total a pagar | 201.7574354 | 201.7574354 | +0.0000000 | OK |
| Saldo final | 0E-7 | 0E-7 | +0.0000000 | OK |
| Cuota 1 — interes | 1.1704852 | 1.1704852 | +0.0000000 | OK |
| Cuota 1 — amortizacion | 99.7082325 | 99.7082325 | +0.0000000 | OK |
| Cuota 1 — saldo final | 100.2917675 | 100.2917675 | +0.0000000 | OK |
| Cuota 2 — interes | 0.5869502 | 0.5869502 | +0.0000000 | OK |
| Cuota 2 — amortizacion | 100.2917675 | 100.2917675 | +0.0000000 | OK |
| Cuota 2 — saldo final | 0E-7 | 0E-7 | +0.0000000 | OK |

### Caso 2 — S/ 120.00, TEA 20 %, 14 dias, 2 cuotas semanales

| Variable | Esperado | Sistema | Diferencia | Resultado |
| --- | ---: | ---: | ---: | :---: |
| Tasa efectiva por periodo (%) | 0.3551433 | 0.3551433 | +0.0000000 | OK |
| Cuota constante | 60.3198178 | 60.3198178 | +0.0000000 | OK |
| Interes total | 0.6396356 | 0.6396356 | +0.0000000 | OK |
| Total a pagar | 120.6396356 | 120.6396356 | +0.0000000 | OK |
| Saldo final | 0E-7 | 0E-7 | +0.0000000 | OK |
| Cuota 1 — interes | 0.4261720 | 0.4261720 | +0.0000000 | OK |
| Cuota 1 — amortizacion | 59.8936458 | 59.8936458 | +0.0000000 | OK |
| Cuota 1 — saldo final | 60.1063542 | 60.1063542 | +0.0000000 | OK |
| Cuota 2 — interes | 0.2134636 | 0.2134636 | +0.0000000 | OK |
| Cuota 2 — amortizacion | 60.1063542 | 60.1063542 | +0.0000000 | OK |
| Cuota 2 — saldo final | 0E-7 | 0E-7 | +0.0000000 | OK |

### Caso 3 — S/ 150.00, TEA 30 %, 28 dias, 4 periodos: gracia total, parcial y 2 cuotas

| Variable | Esperado | Sistema | Diferencia | Resultado |
| --- | ---: | ---: | ---: | :---: |
| Tasa efectiva por periodo (%) | 0.5114562 | 0.5114562 | +0.0000000 | OK |
| Cuota constante | 75.9624150 | 75.9624150 | +0.0000000 | OK |
| Interes total | 2.6959381 | 2.6959381 | +0.0000000 | OK |
| Total a pagar | 152.6959381 | 152.6959381 | +0.0000000 | OK |
| Saldo final | 0E-7 | 0E-7 | +0.0000000 | OK |
| Cuota 1 — interes | 0.7671843 | 0.7671843 | +0.0000000 | OK |
| Cuota 1 — amortizacion | 0E-7 | 0E-7 | +0.0000000 | OK |
| Cuota 1 — saldo final | 150.7671843 | 150.7671843 | +0.0000000 | OK |
| Cuota 2 — interes | 0.7711081 | 0.7711081 | +0.0000000 | OK |
| Cuota 2 — amortizacion | 0E-7 | 0E-7 | +0.0000000 | OK |
| Cuota 2 — saldo final | 150.7671843 | 150.7671843 | +0.0000000 | OK |
| Cuota 3 — interes | 0.7711081 | 0.7711081 | +0.0000000 | OK |
| Cuota 3 — amortizacion | 75.1913069 | 75.1913069 | +0.0000000 | OK |
| Cuota 3 — saldo final | 75.5758774 | 75.5758774 | +0.0000000 | OK |
| Cuota 4 — interes | 0.3865376 | 0.3865376 | +0.0000000 | OK |
| Cuota 4 — amortizacion | 75.5758774 | 75.5758774 | +0.0000000 | OK |
| Cuota 4 — saldo final | 0E-7 | 0E-7 | +0.0000000 | OK |


## 6. Conclusion

Todas las variables comparadas coinciden exactamente con el calculo manual: diferencia de 0.00 en cada fila. El saldo final de ambos cronogramas cierra en S/ 0.00, como exige el metodo frances.
