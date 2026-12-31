"""Cobranças PIX no Asaas, para quem assina dentro do WhatsApp."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import requests

from lotoia.clients.phone_utils import mobile_with_ninth_digit

PAID_STATUSES = frozenset({"RECEIVED", "CONFIRMED"})
PAGE_SIZE = 100


class AsaasError(RuntimeError):
    """Falha do Asaas. Leva só o status e os códigos: a descrição pode repetir dados pessoais."""


@dataclass(frozen=True)
class PixCharge:
    payment_id: str
    copy_paste: str
    expires_at: str


class AsaasClient:
    def __init__(self, *, session: requests.Session | None = None, timeout_seconds: float = 15.0) -> None:
        self.base_url = str(os.getenv("ASAAS_API_URL", "") or "https://api.asaas.com/v3").rstrip("/")
        self.api_key = str(os.getenv("ASAAS_API_KEY", "") or "").strip()
        self.timeout_seconds = timeout_seconds
        self.session = session or requests.Session()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        try:
            response = self.session.request(
                method,
                f"{self.base_url}{path}",
                json=body,
                params=params,
                headers={"access_token": self.api_key, "User-Agent": "LotoIA-WhatsApp/1.0"},
                timeout=self.timeout_seconds,
            )
            payload = response.json()
        except (requests.RequestException, ValueError) as exc:
            raise AsaasError(f"{method} falhou: {type(exc).__name__}") from None
        if not response.ok:
            errors = payload.get("errors") if isinstance(payload, dict) else None
            codes = ",".join(str(item.get("code")) for item in errors or [] if isinstance(item, dict))
            raise AsaasError(f"{method} status={response.status_code} codes={codes}")
        return dict(payload)

    def create_pix_charge(
        self, *, name: str, cpf_cnpj: str, phone: str, plan: str, value: float
    ) -> PixCharge:
        """`phone` com 55 e DDD: é por ele que o aviso de pagamento sabe quem liberar."""
        customer = self._request(
            "POST",
            "/customers",
            {
                "name": name,
                "cpfCnpj": cpf_cnpj,
                "mobilePhone": mobile_with_ninth_digit(phone)[2:],
                # O cliente já é avisado pelo bot; sem isto o Asaas manda as próprias mensagens.
                "notificationDisabled": True,
            },
        )
        payment = self._request(
            "POST",
            "/payments",
            {
                "customer": customer["id"],
                "billingType": "PIX",
                "value": round(float(value), 2),
                "dueDate": (datetime.now(UTC) + timedelta(days=1)).date().isoformat(),
                "description": "LotoIA — plano mensal (30 dias)",
                "externalReference": f"lotoia:{plan}:{phone}",
            },
        )
        return self.get_pix(str(payment["id"]))

    def get_pix(self, payment_id: str) -> PixCharge:
        pix = self._request("GET", f"/payments/{payment_id}/pixQrCode")
        copy_paste = str(pix.get("payload") or "").strip()
        if not copy_paste:
            raise AsaasError("PIX sem código copia e cola")
        return PixCharge(payment_id, copy_paste, str(pix.get("expirationDate") or ""))

    def get_payment(self, payment_id: str) -> dict[str, Any]:
        return self._request("GET", f"/payments/{payment_id}")

    def list_payments_since(self, day: date) -> list[dict[str, Any]]:
        """Cobranças pagas desde `day`, de qualquer origem da conta."""
        payments: list[dict[str, Any]] = []
        while True:
            page = self._request(
                "GET",
                "/payments",
                None,
                {"paymentDate[ge]": day.isoformat(), "limit": PAGE_SIZE, "offset": len(payments)},
            )
            rows = list(page.get("data") or [])
            payments.extend(rows)
            if not rows or not page.get("hasMore"):
                return payments
