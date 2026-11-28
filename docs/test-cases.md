# Anexo C — Cronogramas de prueba
> Documento generado automaticamente por `apps/api/scripts/generate_docs.py`.
> No lo edites a mano: su contenido se lee del sistema real.

Casos de prueba del motor financiero. Los mismos numeros estan verificados por `pytest` en `apps/api/tests/test_finance.py`.

Convenciones: metodo frances con cuota constante, cuotas semanales, base 360 dias, TEA entre 15 % y 35 %, todos los calculos con 7 decimales. Gracia: T = total (el interes se capitaliza), P = parcial (solo interes), S = sin gracia.

## Caso 1 — S/ 200.00, TEA 35 %, 14 dias, 2 cuotas semanales

### Datos iniciales

| Variable | Valor |
| --- | --- |
| Capital (P) | S/ 200.00 |
| TEA | 35.00 % |
| Fecha de inicio | 12/09/2026 |
| Plazo | 14 dias |
| Numero de periodos (n) | 2 |
| Frecuencia de pago | semanal, cada 7 dias |
| Plan de gracia | Sin gracia |
| Base anual | 360 dias |

### Conversion de la tasa

```
i_d = (1 + TEA)^(d / 360) - 1
i_7 = (1 + 0.35)^(7 / 360) - 1
i_7 = 0.005852426
i_7 = 0.5852426 %
```

### Cuota constante (metodo frances)

```
C = P' * [ i (1+i)^m ] / [ (1+i)^m - 1 ]
P' = saldo despues de la gracia = 200.0000000   m = periodos sin gracia = 2
C = 200.0000000 * [ 0.005852426 (1+0.005852426)^2 ] / [ (1+0.005852426)^2 - 1 ]
C = 100.8787177
```

### Cronograma de amortizacion

| # | Fecha | Gracia | Saldo inicial | Interes | Amortizacion | Cuota | Saldo final |
| ---: | --- | :---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 19/09/2026 | S | 200.0000000 | 1.1704852 | 99.7082325 | 100.8787177 | 100.2917675 |
| 2 | 26/09/2026 | S | 100.2917675 | 0.5869502 | 100.2917675 | 100.8787177 | 0.0000000 |

### Resultados

| Variable | Valor |
| --- | --- |
| Tasa efectiva por periodo | 0.5852426 % |
| Cuota constante | 100.8787177 (S/ 100.88) |
| Interes total | 1.7574354 |
| Total a pagar | 201.7574354 |
| **Saldo final** | **0.0000000** |

> Todas las cuotas sin gracia son iguales. En el ultimo periodo se amortiza el saldo completo y su interes es la cuota menos ese saldo: asi el residuo del septimo decimal no altera la cuota y el saldo cierra exactamente en 0.

---

## Caso 2 — S/ 120.00, TEA 20 %, 14 dias, 2 cuotas semanales

### Datos iniciales

| Variable | Valor |
| --- | --- |
| Capital (P) | S/ 120.00 |
| TEA | 20.00 % |
| Fecha de inicio | 12/09/2026 |
| Plazo | 14 dias |
| Numero de periodos (n) | 2 |
| Frecuencia de pago | semanal, cada 7 dias |
| Plan de gracia | Sin gracia |
| Base anual | 360 dias |

### Conversion de la tasa

```
i_d = (1 + TEA)^(d / 360) - 1
i_7 = (1 + 0.20)^(7 / 360) - 1
i_7 = 0.003551433
i_7 = 0.3551433 %
```

### Cuota constante (metodo frances)

```
C = P' * [ i (1+i)^m ] / [ (1+i)^m - 1 ]
P' = saldo despues de la gracia = 120.0000000   m = periodos sin gracia = 2
C = 120.0000000 * [ 0.003551433 (1+0.003551433)^2 ] / [ (1+0.003551433)^2 - 1 ]
C = 60.3198178
```

### Cronograma de amortizacion

| # | Fecha | Gracia | Saldo inicial | Interes | Amortizacion | Cuota | Saldo final |
| ---: | --- | :---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 19/09/2026 | S | 120.0000000 | 0.4261720 | 59.8936458 | 60.3198178 | 60.1063542 |
| 2 | 26/09/2026 | S | 60.1063542 | 0.2134636 | 60.1063542 | 60.3198178 | 0.0000000 |

### Resultados

| Variable | Valor |
| --- | --- |
| Tasa efectiva por periodo | 0.3551433 % |
| Cuota constante | 60.3198178 (S/ 60.32) |
| Interes total | 0.6396356 |
| Total a pagar | 120.6396356 |
| **Saldo final** | **0.0000000** |

> Todas las cuotas sin gracia son iguales. En el ultimo periodo se amortiza el saldo completo y su interes es la cuota menos ese saldo: asi el residuo del septimo decimal no altera la cuota y el saldo cierra exactamente en 0.

---

## Caso 3 — S/ 150.00, TEA 30 %, 28 dias, 4 periodos: gracia total, parcial y 2 cuotas

### Datos iniciales

| Variable | Valor |
| --- | --- |
| Capital (P) | S/ 150.00 |
| TEA | 30.00 % |
| Fecha de inicio | 12/09/2026 |
| Plazo | 28 dias |
| Numero de periodos (n) | 4 |
| Frecuencia de pago | semanal, cada 7 dias |
| Plan de gracia | periodo 1 total, periodo 2 parcial |
| Base anual | 360 dias |

### Conversion de la tasa

```
i_d = (1 + TEA)^(d / 360) - 1
i_7 = (1 + 0.30)^(7 / 360) - 1
i_7 = 0.005114562
i_7 = 0.5114562 %
```

### Cuota constante (metodo frances)

```
C = P' * [ i (1+i)^m ] / [ (1+i)^m - 1 ]
P' = saldo despues de la gracia = 150.7671843   m = periodos sin gracia = 2
C = 150.7671843 * [ 0.005114562 (1+0.005114562)^2 ] / [ (1+0.005114562)^2 - 1 ]
C = 75.9624150
```

### Cronograma de amortizacion

| # | Fecha | Gracia | Saldo inicial | Interes | Amortizacion | Cuota | Saldo final |
| ---: | --- | :---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 19/09/2026 | T | 150.0000000 | 0.7671843 | 0.0000000 | 0.0000000 | 150.7671843 |
| 2 | 26/09/2026 | P | 150.7671843 | 0.7711081 | 0.0000000 | 0.7711081 | 150.7671843 |
| 3 | 03/10/2026 | S | 150.7671843 | 0.7711081 | 75.1913069 | 75.9624150 | 75.5758774 |
| 4 | 10/10/2026 | S | 75.5758774 | 0.3865376 | 75.5758774 | 75.9624150 | 0.0000000 |

### Resultados

| Variable | Valor |
| --- | --- |
| Tasa efectiva por periodo | 0.5114562 % |
| Cuota constante | 75.9624150 (S/ 75.96) |
| Interes total | 2.6959381 |
| Total a pagar | 152.6959381 |
| **Saldo final** | **0.0000000** |

> Todas las cuotas sin gracia son iguales. En el ultimo periodo se amortiza el saldo completo y su interes es la cuota menos ese saldo: asi el residuo del septimo decimal no altera la cuota y el saldo cierra exactamente en 0.

---

