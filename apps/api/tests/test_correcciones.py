"""Correcciones del profesor: solo TEA, sin TCEA, plazo de 5 meses, validaciones y mora visible."""

from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text

from app import migrations
from app.core import enums
from app.core.errors import BusinessRuleError
from app.services import finance
from tests.conftest import TODAY


def _terms(client_id: int, **overrides) -> dict:
    base = {
        "client_id": client_id,
        "amount": "120.00",
        "annual_rate": "25.00",
        "start_date": TODAY.isoformat(),
        "term_days": 14,
        "installments_count": 2,
        "payment_frequency_days": 7,
    }
    return base | overrides


def _overdue_credit(auth_client: TestClient, client_id: int) -> dict:
    """Credit that started 20 days ago: installment 1 is 13 days late, 2 is 6 days late."""
    start = (TODAY - timedelta(days=20)).isoformat()
    response = auth_client.post("/api/credits", json=_terms(client_id, start_date=start))
    assert response.status_code == 201, response.text
    return response.json()


# ── Solo TEA, sin TCEA ─────────────────────────────────────────────────────


def test_no_existe_tipo_de_tasa_nominal() -> None:
    assert not hasattr(enums, "RateType")


def test_simulacion_sin_tipo_de_tasa_ni_tcea(auth_client: TestClient, client_id: int) -> None:
    body = auth_client.post("/api/credits/simulate", json=_terms(client_id)).json()
    assert "rate_type" not in body
    assert "tcea" not in body
    assert body["annual_rate"] == "25.00"


def test_el_detalle_del_credito_no_trae_tcea(auth_client: TestClient, client_id: int) -> None:
    credit = auth_client.post("/api/credits", json=_terms(client_id)).json()
    detail = auth_client.get(f"/api/credits/{credit['id']}").json()
    assert "tcea" not in detail
    assert "rate_type" not in detail


# ── Plazo maximo de 5 meses (150 dias) ─────────────────────────────────────


def test_credito_a_5_meses_con_cuotas_semanales(
    auth_client: TestClient, client_id: int
) -> None:
    """150 dias caben 21 cuotas semanales (147 dias)."""
    response = auth_client.post(
        "/api/credits",
        json=_terms(client_id, amount="200.00", term_days=150, installments_count=21),
    )
    assert response.status_code == 201, response.text
    credit = response.json()
    dues = [i["due_date"] for i in credit["installments"]]
    assert len(dues) == 21
    assert dues[-1] == (TODAY + timedelta(days=147)).isoformat()
    assert credit["outstanding_balance"] == credit["total_payment"]


def test_22_cuotas_semanales_no_caben_en_150_dias(
    auth_client: TestClient, client_id: int
) -> None:
    response = auth_client.post(
        "/api/credits/simulate",
        json=_terms(client_id, term_days=150, installments_count=22),
    )
    assert response.json()["code"] == "SCHEDULE_EXCEEDS_TERM"


@pytest.mark.parametrize("frequency", [1, 14, 30])
def test_las_cuotas_son_siempre_semanales(
    auth_client: TestClient, client_id: int, frequency: int
) -> None:
    response = auth_client.post(
        "/api/credits/simulate",
        json=_terms(client_id, payment_frequency_days=frequency, installments_count=1),
    )
    assert response.status_code == 422
    assert response.json()["code"] == "FREQUENCY_NOT_WEEKLY"


def test_sin_frecuencia_se_asume_semanal(auth_client: TestClient, client_id: int) -> None:
    terms = _terms(client_id)
    del terms["payment_frequency_days"]
    body = auth_client.post("/api/credits/simulate", json=terms).json()
    assert body["payment_frequency_days"] == 7


def test_plazo_de_151_dias_es_rechazado() -> None:
    with pytest.raises(BusinessRuleError) as error:
        finance.build_schedule(
            amount=Decimal("200.00"), annual_rate=Decimal("25.00"), start_date=TODAY,
            term_days=151, installments_count=21, payment_frequency_days=7,
        )
    assert error.value.code == "TERM_ABOVE_MAX"


def test_config_expone_150_dias_y_cuotas_semanales(client: TestClient) -> None:
    config = client.get("/api/config").json()
    assert config["max_term_days"] == 150
    assert config["payment_frequency_days"] == 7


# ── Validaciones de entrada ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"amount": "100.005"}, "AMOUNT_DECIMALS"),
        ({"annual_rate": "40.123"}, "RATE_DECIMALS"),
        ({"start_date": (TODAY + timedelta(days=1)).isoformat()}, "START_DATE_IN_FUTURE"),
    ],
)
def test_simulacion_rechaza_datos_invalidos(
    auth_client: TestClient, client_id: int, overrides: dict, code: str
) -> None:
    response = auth_client.post("/api/credits/simulate", json=_terms(client_id, **overrides))
    assert response.status_code == 422
    assert response.json()["code"] == code


def test_no_se_otorga_un_credito_con_fecha_futura(
    auth_client: TestClient, client_id: int
) -> None:
    future = (TODAY + timedelta(days=3)).isoformat()
    response = auth_client.post("/api/credits", json=_terms(client_id, start_date=future))
    assert response.json()["code"] == "START_DATE_IN_FUTURE"


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        ({"amount_received": "10.555"}, "AMOUNT_DECIMALS"),
        (
            {"amount_received": "10.00", "payment_date": (TODAY + timedelta(days=1)).isoformat()},
            "PAYMENT_DATE_IN_FUTURE",
        ),
    ],
)
@pytest.mark.parametrize("endpoint", ["payments", "payments/preview"])
def test_pago_rechaza_datos_invalidos(
    auth_client: TestClient, client_id: int, payload: dict, code: str, endpoint: str
) -> None:
    credit = auth_client.post("/api/credits", json=_terms(client_id)).json()
    response = auth_client.post(f"/api/credits/{credit['id']}/{endpoint}", json=payload)
    assert response.status_code == 422
    assert response.json()["code"] == code


@pytest.mark.parametrize("name", ["Mar1a", "Ana@", "123"])
def test_nombres_solo_con_letras(auth_client: TestClient, name: str) -> None:
    response = auth_client.post(
        "/api/clients", json={"dni": "45678912", "first_name": name, "last_name": "Diaz"}
    )
    assert response.status_code == 422


def test_nombres_con_tildes_enie_y_guion_son_validos(auth_client: TestClient) -> None:
    response = auth_client.post(
        "/api/clients",
        json={"dni": "45678913", "first_name": "José  Ángel", "last_name": "Núñez-O'Brien"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["first_name"] == "José Ángel"


# ── Mora visible ───────────────────────────────────────────────────────────


def test_el_cronograma_muestra_la_mora_de_cada_cuota(
    auth_client: TestClient, client_id: int
) -> None:
    credit = _overdue_credit(auth_client, client_id)
    detail = auth_client.get(f"/api/credits/{credit['id']}").json()
    first, second = detail["installments"]

    assert first["days_late"] == 13
    expected = finance.late_interest(Decimal(first["outstanding_amount"]), 13)
    assert Decimal(first["late_interest"]) == expected > 0
    # What to collect today: owed + mora, rounded to cents.
    owed = Decimal(first["outstanding_amount"]) + expected
    assert Decimal(first["total_due"]) == owed.quantize(Decimal("0.01"))
    assert second["days_late"] == 6 and Decimal(second["late_interest"]) > 0

    late_total = Decimal(first["late_interest"]) + Decimal(second["late_interest"])
    assert Decimal(detail["late_interest_due"]) == late_total
    assert detail["days_late"] == 13
    overdue = Decimal(first["outstanding_amount"]) + Decimal(second["outstanding_amount"])
    assert Decimal(detail["overdue_amount"]) == overdue
    assert Decimal(detail["total_due_today"]) == sum(
        Decimal(i["total_due"]) for i in (first, second)
    )


def test_un_credito_al_dia_no_tiene_mora(auth_client: TestClient, client_id: int) -> None:
    credit = auth_client.post("/api/credits", json=_terms(client_id)).json()
    detail = auth_client.get(f"/api/credits/{credit['id']}").json()
    assert detail["late_interest_due"] == "0.0000000"
    assert all(i["late_interest"] == "0.0000000" for i in detail["installments"])


def test_la_mora_aparece_en_listados_ficha_y_dashboard(
    auth_client: TestClient, client_id: int
) -> None:
    credit = _overdue_credit(auth_client, client_id)
    late = auth_client.get(f"/api/credits/{credit['id']}").json()["late_interest_due"]

    listed = auth_client.get("/api/credits").json()["items"][0]
    assert listed["late_interest_due"] == late and listed["days_late"] == 13

    client_row = auth_client.get("/api/clients").json()["items"][0]
    assert client_row["late_interest_due"] == late
    assert auth_client.get(f"/api/clients/{client_id}").json()["late_interest_due"] == late

    # Dashboard totals are shown in cents.
    in_cents = f"{Decimal(late).quantize(Decimal('0.01'))}"
    assert auth_client.get("/api/dashboard").json()["late_interest_total"] == in_cents
    assert auth_client.get("/api/overdue").json()["late_interest_total"] == in_cents


def test_la_mora_cobrada_se_descuenta_de_la_pendiente(
    auth_client: TestClient, client_id: int
) -> None:
    credit = _overdue_credit(auth_client, client_id)
    before = auth_client.get(f"/api/credits/{credit['id']}").json()["installments"][0]
    # A small payment only covers part of the mora of installment 1.
    paid = auth_client.post(
        f"/api/credits/{credit['id']}/payments", json={"amount_received": "0.10"}
    )
    assert paid.status_code == 201, paid.text
    after = auth_client.get(f"/api/credits/{credit['id']}").json()["installments"][0]
    assert Decimal(after["late_interest"]) == Decimal(before["late_interest"]) - Decimal("0.10")
    overdue_row = auth_client.get("/api/overdue").json()["rows"][0]  # most days late first
    assert overdue_row["late_interest"] == after["late_interest"]


# ── Migracion de bases creadas con la version anterior ─────────────────────


def test_la_migracion_quita_rate_type_de_una_base_antigua(tmp_path) -> None:
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE credits (id INTEGER PRIMARY KEY, rate_type VARCHAR(10))"))
    migrations.upgrade(engine)
    migrations.upgrade(engine)  # idempotente
    assert "rate_type" not in {c["name"] for c in inspect(engine).get_columns("credits")}
