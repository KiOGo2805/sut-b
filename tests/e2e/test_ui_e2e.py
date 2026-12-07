import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from playwright.sync_api import Page, expect
from testcontainers.postgres import PostgresContainer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from delivery_page import DeliveryPage


def _get_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="session")
def live_server():
    """Піднімає реальний PostgreSQL та реальний FastAPI сервер (разом із SUT C UI)."""
    project_root = Path(__file__).resolve().parents[2]
    migration_file = project_root / "migrations" / "V1__create_tables.sql"

    with PostgresContainer("postgres:17", driver=None) as postgres:
        db_host = postgres.get_container_host_ip()
        db_port = str(postgres.get_exposed_port(5432))

        with psycopg.connect(
            host=db_host,
            port=int(db_port),
            user=postgres.username,
            password=postgres.password,
            dbname=postgres.dbname,
            autocommit=True,
        ) as conn:
            conn.execute(migration_file.read_text(encoding="utf-8"))

        port = _get_free_port()
        base_url = f"http://127.0.0.1:{port}"

        env = os.environ.copy()
        env.update(
            {
                "DB_HOST": db_host,
                "DB_PORT": db_port,
                "DB_NAME": postgres.dbname,
                "DB_USER": postgres.username,
                "DB_PASSWORD": postgres.password,
                "SHIPPING_POLICY_URL": "",
            }
        )

        server = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "delivery.api:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(project_root),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        try:
            for _ in range(40):
                try:
                    urllib.request.urlopen(f"{base_url}/index.html", timeout=1)
                    break
                except Exception:
                    time.sleep(0.25)
            else:
                raise RuntimeError("Не вдалося запустити Uvicorn сервер для E2E тестів")

            yield base_url
        finally:
            server.terminate()
            server.wait(timeout=10)


@pytest.fixture
def prerequisite_ids(page: Page, live_server: str):
    """Підготовка незалежних тестових даних (клієнта та посилки) через реальний API."""
    uid = str(uuid4())[:8]
    cust_res = page.request.post(
        f"{live_server}/customers",
        data={"code": f"UI-CUST-{uid}", "regular": True},
    )
    assert cust_res.status == 201

    parc_res = page.request.post(
        f"{live_server}/parcels",
        data={"code": f"UI-PARC-{uid}", "weight_grams": 1500, "declared_value": 5000},
    )
    assert parc_res.status == 201

    return cust_res.json()["id"], parc_res.json()["id"]


def test_1_positive_create_shipment_and_reload(page: Page, live_server: str, prerequisite_ids):
    """1. Позитивний сценарій: створення відправлення через UI + перевірка після reload."""
    customer_id, parcel_id = prerequisite_ids
    ref = f"E2E-CREATE-{str(uuid4())[:6]}"
    ui = DeliveryPage(page, live_server)

    ui.open()
    ui.create_shipment(reference=ref, customer_id=customer_id, parcel_id=parcel_id, distance_km=100)

    expect(ui.shipment_reference).to_have_text(ref)
    expect(ui.shipment_status).to_have_attribute("data-status", "Registered")
    expect(ui.shipment_status).to_have_text("Зареєстровано")
    created_id = ui.shipment_id.inner_text()
    assert int(created_id) > 0

    # Перезавантаження сторінки та перевірка збереження стану в БД
    ui.reload_and_wait()
    expect(ui.shipment_id).to_have_text(created_id)
    expect(ui.shipment_reference).to_have_text(ref)
    expect(ui.shipment_status).to_have_attribute("data-status", "Registered")


def test_2_business_action_dispatch_and_reload(page: Page, live_server: str, prerequisite_ids):
    """2. Бізнес-дія через UI: відправлення (Dispatch) + перевірка після reload."""
    customer_id, parcel_id = prerequisite_ids
    ref = f"E2E-DISP-{str(uuid4())[:6]}"
    ui = DeliveryPage(page, live_server)

    ui.open()
    ui.create_shipment(reference=ref, customer_id=customer_id, parcel_id=parcel_id)
    expect(ui.shipment_status).to_have_attribute("data-status", "Registered")

    ui.dispatch()
    expect(ui.shipment_status).to_have_attribute("data-status", "Dispatched")
    expect(ui.shipment_status).to_have_text("Відправлено")

    ui.reload_and_wait()
    expect(ui.shipment_status).to_have_attribute("data-status", "Dispatched")
    expect(ui.shipment_status).to_have_text("Відправлено")


def test_3_backend_business_rejection_on_forbidden_action(page: Page, live_server: str, prerequisite_ids):
    """3. Бізнес-відмова backend через UI: спроба відправити вже скасовану посилку."""
    customer_id, parcel_id = prerequisite_ids
    ref = f"E2E-REJ-{str(uuid4())[:6]}"
    ui = DeliveryPage(page, live_server)

    ui.open()
    ui.create_shipment(reference=ref, customer_id=customer_id, parcel_id=parcel_id)

    ui.cancel()
    expect(ui.shipment_status).to_have_attribute("data-status", "Cancelled")

    ui.dispatch()
    expect(ui.error_banner).to_be_visible()
    expect(ui.error_banner).to_contain_text("заборонений")
    expect(ui.shipment_status).to_have_attribute("data-status", "Cancelled")


def test_4_personal_rule_coupon_discount_applied(page: Page, live_server: str, prerequisite_ids):
    """4. Персональне правило (умова спрацьовує): підтверджений промокод дає знижку 15%."""
    customer_id, parcel_id = prerequisite_ids
    ref = f"E2E-COUPON-YES-{str(uuid4())[:6]}"
    ui = DeliveryPage(page, live_server)

    ui.open()
    ui.create_shipment(
        reference=ref,
        customer_id=customer_id,
        parcel_id=parcel_id,
        distance_km=100,
        coupon_valid=True,
    )

    expect(ui.base_fee).to_have_attribute("data-kopecks", "8000")
    expect(ui.adjustment).to_have_attribute("data-kopecks", "-1200")
    expect(ui.total).to_have_attribute("data-kopecks", "6800")


def test_5_personal_rule_without_coupon_no_discount(page: Page, live_server: str, prerequisite_ids):
    """5. Персональне правило (умова не спрацьовує): без промокоду знижка нульова."""
    customer_id, parcel_id = prerequisite_ids
    ref = f"E2E-COUPON-NO-{str(uuid4())[:6]}"
    ui = DeliveryPage(page, live_server)

    ui.open()
    ui.create_shipment(
        reference=ref,
        customer_id=customer_id,
        parcel_id=parcel_id,
        distance_km=100,
        coupon_valid=False,
    )

    expect(ui.base_fee).to_have_attribute("data-kopecks", "8000")
    expect(ui.adjustment).to_have_attribute("data-kopecks", "0")
    expect(ui.total).to_have_attribute("data-kopecks", "8000")