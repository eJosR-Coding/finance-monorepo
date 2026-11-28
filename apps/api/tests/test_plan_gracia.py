"""Plan de gracia por periodos, cuota constante a 7 decimales y cobro en centimos (API)."""

from datetime import timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from scripts.academic_cases import CASE_3
from tests.conftest import TODAY


def _terms(client_id: int, **overrides) -> dict:
    base = {
        "client_id": client_id,
        "amount": "150.00",
        "annual_rate": "30.00",
        "start_date": TODAY.isoformat(),
        "term_days": 28,
        "installments_count": 4,
        "grace_plan": ["total", "partial"],
    }
    return base | overrides


def test_la_simulacion_devuelve_el_plan_de_gracia(auth_client: TestClient, client_id: int) -> None:
    body = auth_client.post("/api/credits/simulate", json=_terms(client_id)).json()
    assert body["grace_periods"] == 2
    assert [row["grace_type"] for row in body["schedule"]] == ["total", "partial", "none", "none"]
    assert body["installment_amount"] == str(CASE_3.expected_installment)
    assert body["financed_principal"] == "150.7671843"
    assert [row["installment"] for row in body["schedule"]] == [
        "0.0000000", "0.7711081", "75.9624150", "75.9624150",
    ]
    assert body["final_balance"] == "0.0000000"


def test_el_credito_guarda_la_gracia_de_cada_cuota(auth_client: TestClient, client_id: int) -> None:
    credit = auth_client.post("/api/credits", json=_terms(client_id)).json()
    assert credit["grace_periods"] == 2
    detail = auth_client.get(f"/api/credits/{credit['id']}").json()
    assert detail["installment_amount"] == "75.9624150"  # la cuota constante, no la de gracia
    first, second = detail["installments"][:2]
    assert first["grace_type"] == "total"
    # La gracia total no cobra nada: nace saldada.
    assert first["status"] == "paid" and first["total_due"] == "0.00"
    assert second["grace_type"] == "partial" and second["total_due"] == "0.77"


def test_el_periodo_parcial_se_cobra_solo_el_interes(
    auth_client: TestClient, client_id: int
) -> None:
    credit = auth_client.post("/api/credits", json=_terms(client_id)).json()
    result = auth_client.post(
        f"/api/credits/{credit['id']}/payments",
        json={"amount_received": "0.77", "payment_date": TODAY.isoformat()},
    ).json()
    # Interest 0.7711081 is collected as S/ 0.77: the remaining 0.0011081 is below
    # half a cent, so the period is settled and no principal is touched.
    assert result["compensatory_interest_amount"] == "0.7700000"
    assert result["principal_amount"] == "0.0000000"
    detail = auth_client.get(f"/api/credits/{credit['id']}").json()
    assert detail["installments"][1]["status"] == "paid"
    assert detail["installments"][2]["outstanding_amount"] == "75.9624150"


def test_se_cancela_el_credito_con_gracia_cobrando_en_centimos(
    auth_client: TestClient, client_id: int
) -> None:
    credit = auth_client.post("/api/credits", json=_terms(client_id)).json()
    detail = auth_client.get(f"/api/credits/{credit['id']}").json()
    due = sum(Decimal(i["total_due"]) for i in detail["installments"])
    assert due == Decimal("0.77") + Decimal("75.96") * 2
    paid = auth_client.post(
        f"/api/credits/{credit['id']}/payments",
        json={"amount_received": str(due), "payment_date": TODAY.isoformat()},
    )
    assert paid.status_code == 201, paid.text
    assert paid.json()["credit_status"] == "paid"
    assert paid.json()["remaining_balance"] == "0.0000000"


def test_la_mora_de_un_periodo_parcial_usa_la_tea_moratoria(
    auth_client: TestClient, client_id: int
) -> None:
    start = (TODAY - timedelta(days=21)).isoformat()  # periodo 2 vencio hace 7 dias
    credit = auth_client.post("/api/credits", json=_terms(client_id, start_date=start)).json()
    second = auth_client.get(f"/api/credits/{credit['id']}").json()["installments"][1]
    assert second["days_late"] == 7
    factor = Decimal("1.6") ** (Decimal(7) / Decimal(360)) - 1
    expected = (Decimal("0.7711081") * factor).quantize(Decimal("0.0000001"))
    assert Decimal(second["late_interest"]) == expected
