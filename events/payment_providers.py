from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


class InvalidWebhook(Exception):
    """Provider signature or webhook payload validation failed."""


@dataclass(frozen=True)
class CheckoutSession:
    provider_reference: str
    checkout_url: str


@dataclass(frozen=True)
class VerifiedPayment:
    event_id: str
    payload_digest: str
    payment_attempt_id: int
    provider_reference: str
    amount: Decimal
    currency: str


class PaymentProvider(Protocol):
    code: str

    def create_checkout(self, *, order, idempotency_key: str) -> CheckoutSession:
        ...

    def verify_webhook(self, request) -> VerifiedPayment:
        """Must verify the provider signature and normalize the signed payload."""
        ...


_PROVIDERS: dict[str, PaymentProvider] = {}


def register_provider(provider: PaymentProvider) -> None:
    if not provider.code or provider.code in _PROVIDERS:
        raise ValueError("Code fournisseur vide ou déjà enregistré.")
    _PROVIDERS[provider.code] = provider


def get_provider(code: str) -> PaymentProvider | None:
    return _PROVIDERS.get(code)
