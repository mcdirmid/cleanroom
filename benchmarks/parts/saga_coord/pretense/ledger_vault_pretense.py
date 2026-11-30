"""Pretense interface state machine, fake, and fuzzing for ledger_vault."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple
import unittest

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    valid,
    whenRaised,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.saga_coord.lib.ledger_vault import (
    AccountId,
    CurrencyCode,
    DuplicateHoldError,
    HoldExpiredError,
    HoldId,
    HoldRecord,
    HoldStatus,
    InsufficientFundsError,
    InvalidAmountError,
    InvalidHoldStateError,
    LedgerVault,
    UnknownHoldError,
    VaultUnavailableException,
)


class LedgerVaultStateMachine(StateMachine[Any]):
    """Stateless interface state machine for LedgerVault."""

    def inner_available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
        ...

    def inner_hold_exists(self, hold_id: HoldId) -> bool:
        ...

    def inner_hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
        ...

    def inner_held_amount(self, hold_id: HoldId) -> int:
        ...

    def inner_is_available(self) -> bool:
        ...

    def inner_total_holds(self) -> int:
        ...

    def inner_hold_account(self, hold_id: HoldId) -> Optional[Tuple[AccountId, CurrencyCode]]:
        ...

    def inner_hold_ids_with_status(self, status: HoldStatus) -> Tuple[HoldId, ...]:
        ...

    def inner_hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        ...

    def inner_capture(self, hold_id: HoldId) -> HoldRecord:
        ...

    def inner_release(self, hold_id: HoldId) -> HoldRecord:
        ...

    def inner_refund(self, hold_id: HoldId) -> HoldRecord:
        ...

    @transition(LedgerVault.hold)
    def hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        valid(hold_id, lambda: tuple(hid for hid in (HoldId("h1"), HoldId("h2"), HoldId("h3"), HoldId("h4"), HoldId("h5"), HoldId("h6")) if not self.inner_hold_exists(hid)))
        valid(account_id, lambda: (AccountId("acct-1"), AccountId("acct-2")))
        valid(currency, lambda: (CurrencyCode("USD"), CurrencyCode("EUR")))
        valid(amount, lambda: tuple(a for a in (10, 25, 50) if a <= self.inner_available_balance(account_id, currency)))
        invalid(amount, lambda: (0, -5))
        require_arg(amount > 0, error=InvalidAmountError)  # [slug:ledger_vault.hold.invalid_amount]
        require_arg(not self.inner_hold_exists(hold_id), error=DuplicateHoldError)  # [slug:ledger_vault.hold.duplicate_hold]
        require_arg(self.inner_available_balance(account_id, currency) >= amount, error=InsufficientFundsError)  # [slug:ledger_vault.hold.insufficient_funds]
        before_bal = self.inner_available_balance(account_id, currency)
        before_total = self.inner_total_holds()
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.hold.unavailable]
        ret = self.inner_hold(hold_id, account_id, currency, amount)
        after_bal = self.inner_available_balance(account_id, currency)
        after_status = self.inner_hold_status(hold_id)
        assert after_bal == before_bal - amount  # [slug:ledger_vault.hold.held]
        assert after_status == HoldStatus.HELD
        assert ret.hold_id == hold_id  # [slug:ledger_vault.hold.return]
        assert ret.status == HoldStatus.HELD
        with whenRaised(VaultUnavailableException):
            assert self.inner_available_balance(account_id, currency) == before_bal
            assert self.inner_total_holds() == before_total
        return ret

    @transition(LedgerVault.capture)
    def capture(self, hold_id: HoldId) -> HoldRecord:
        valid(hold_id, lambda: self.inner_hold_ids_with_status(HoldStatus.HELD))
        invalid(hold_id, lambda: (HoldId("missing"),))
        require_arg(self.inner_hold_exists(hold_id), error=UnknownHoldError)  # [slug:ledger_vault.capture.unknown_hold]
        require_arg(self.inner_hold_status(hold_id) != HoldStatus.EXPIRED, error=HoldExpiredError)  # [slug:ledger_vault.capture.expired]
        require_arg(self.inner_hold_status(hold_id) == HoldStatus.HELD, error=InvalidHoldStateError)  # [slug:ledger_vault.capture.invalid_state]
        before_status = self.inner_hold_status(hold_id)
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.capture.unavailable]
        ret = self.inner_capture(hold_id)
        after_status = self.inner_hold_status(hold_id)
        assert after_status == HoldStatus.CAPTURED  # [slug:ledger_vault.capture.captured]
        assert ret.status == HoldStatus.CAPTURED
        with whenRaised(VaultUnavailableException):
            assert self.inner_hold_status(hold_id) == before_status
        return ret

    @transition(LedgerVault.release)
    def release(self, hold_id: HoldId) -> HoldRecord:
        valid(hold_id, lambda: self.inner_hold_ids_with_status(HoldStatus.HELD))
        invalid(hold_id, lambda: (HoldId("missing"),))
        require_arg(self.inner_hold_exists(hold_id), error=UnknownHoldError)  # [slug:ledger_vault.release.unknown_hold]
        require_arg(self.inner_hold_status(hold_id) != HoldStatus.EXPIRED, error=HoldExpiredError)  # [slug:ledger_vault.release.expired]
        require_arg(self.inner_hold_status(hold_id) == HoldStatus.HELD, error=InvalidHoldStateError)  # [slug:ledger_vault.release.invalid_state]
        acct_cur = self.inner_hold_account(hold_id)
        held_amt = self.inner_held_amount(hold_id)
        before_bal = self.inner_available_balance(acct_cur[0], acct_cur[1]) if acct_cur is not None else 0
        before_status = self.inner_hold_status(hold_id)
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.release.unavailable]
        ret = self.inner_release(hold_id)
        after_bal = self.inner_available_balance(acct_cur[0], acct_cur[1]) if acct_cur is not None else 0
        after_status = self.inner_hold_status(hold_id)
        assert after_bal == before_bal + held_amt  # [slug:ledger_vault.release.released]
        assert after_status == HoldStatus.RELEASED
        assert ret.status == HoldStatus.RELEASED  # [slug:ledger_vault.release.return]
        with whenRaised(VaultUnavailableException):
            assert self.inner_hold_status(hold_id) == before_status
            assert (self.inner_available_balance(acct_cur[0], acct_cur[1]) if acct_cur is not None else 0) == before_bal
        return ret

    @transition(LedgerVault.refund)
    def refund(self, hold_id: HoldId) -> HoldRecord:
        valid(hold_id, lambda: self.inner_hold_ids_with_status(HoldStatus.CAPTURED))
        invalid(hold_id, lambda: (HoldId("missing"),))
        require_arg(self.inner_hold_exists(hold_id), error=UnknownHoldError)  # [slug:ledger_vault.refund.unknown_hold]
        require_arg(self.inner_hold_status(hold_id) == HoldStatus.CAPTURED, error=InvalidHoldStateError)  # [slug:ledger_vault.refund.invalid_state]
        acct_cur = self.inner_hold_account(hold_id)
        held_amt = self.inner_held_amount(hold_id)
        before_bal = self.inner_available_balance(acct_cur[0], acct_cur[1]) if acct_cur is not None else 0
        before_status = self.inner_hold_status(hold_id)
        require_env(self.inner_is_available(), VaultUnavailableException)  # [slug:ledger_vault.refund.unavailable]
        ret = self.inner_refund(hold_id)
        after_bal = self.inner_available_balance(acct_cur[0], acct_cur[1]) if acct_cur is not None else 0
        after_status = self.inner_hold_status(hold_id)
        assert after_bal == before_bal + held_amt  # [slug:ledger_vault.refund.refunded]
        assert after_status == HoldStatus.REFUNDED
        assert ret.status == HoldStatus.REFUNDED  # [slug:ledger_vault.refund.return]
        with whenRaised(VaultUnavailableException):
            assert self.inner_hold_status(hold_id) == before_status
            assert (self.inner_available_balance(acct_cur[0], acct_cur[1]) if acct_cur is not None else 0) == before_bal
        return ret


@dataclass
class LedgerVaultState:
    balances: Dict[Tuple[str, str], int] = field(default_factory=dict)
    holds: Dict[str, HoldRecord] = field(default_factory=dict)
    available: bool = True


class LedgerVaultFakeStateMachine(LedgerVaultStateMachine):
    """Stateful in-memory fake for LedgerVault."""

    def make_initial_state(self) -> LedgerVaultState:
        return LedgerVaultState(
            balances={("acct-1", "USD"): 500, ("acct-1", "EUR"): 300, ("acct-2", "USD"): 500},
            holds={},
            available=True,
        )

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.balances = {("acct-1", "USD"): 500, ("acct-1", "EUR"): 300, ("acct-2", "USD"): 500}
        self.state.holds = {
            "h_seed_held": HoldRecord(HoldId("h_seed_held"), AccountId("acct-1"), CurrencyCode("USD"), 20, HoldStatus.HELD),
            "h_seed_cap": HoldRecord(HoldId("h_seed_cap"), AccountId("acct-1"), CurrencyCode("USD"), 30, HoldStatus.CAPTURED),
        }
        self.state.available = True

    @transition.seeding()
    def seed_expired_hold(self) -> None:
        self.state.holds["h_exp"] = HoldRecord(
            HoldId("h_exp"), AccountId("acct-1"), CurrencyCode("USD"), 15, HoldStatus.EXPIRED
        )

    @transition.seeding()
    def seed_unavailable(self) -> None:
        self.state.available = False

    @transition.seeding()
    def seed_available(self) -> None:
        self.state.available = True

    def inner_available_balance(self, account_id: AccountId, currency: CurrencyCode) -> int:
        return self.state.balances.get((str(account_id), str(currency)), 0)

    def inner_hold_exists(self, hold_id: HoldId) -> bool:
        return str(hold_id) in self.state.holds

    def inner_hold_status(self, hold_id: HoldId) -> Optional[HoldStatus]:
        rec = self.state.holds.get(str(hold_id))
        return rec.status if rec is not None else None

    def inner_held_amount(self, hold_id: HoldId) -> int:
        rec = self.state.holds.get(str(hold_id))
        return rec.amount if rec is not None else 0

    def inner_is_available(self) -> bool:
        return self.state.available

    def inner_total_holds(self) -> int:
        return len(self.state.holds)

    def inner_hold_account(self, hold_id: HoldId) -> Optional[Tuple[AccountId, CurrencyCode]]:
        rec = self.state.holds.get(str(hold_id))
        if rec is None:
            return None
        return (rec.account_id, rec.currency)

    def inner_hold_ids_with_status(self, status: HoldStatus) -> Tuple[HoldId, ...]:
        return tuple(
            HoldId(hid)
            for hid in sorted(self.state.holds.keys())
            if self.state.holds[hid].status == status
        )

    def inner_hold(
        self,
        hold_id: HoldId,
        account_id: AccountId,
        currency: CurrencyCode,
        amount: int,
    ) -> HoldRecord:
        key = (str(account_id), str(currency))
        self.state.balances[key] = self.state.balances.get(key, 0) - amount
        rec = HoldRecord(hold_id, account_id, currency, amount, HoldStatus.HELD)
        self.state.holds[str(hold_id)] = rec
        return rec

    def inner_capture(self, hold_id: HoldId) -> HoldRecord:
        rec = self.state.holds[str(hold_id)]
        updated = HoldRecord(rec.hold_id, rec.account_id, rec.currency, rec.amount, HoldStatus.CAPTURED)
        self.state.holds[str(hold_id)] = updated
        return updated

    def inner_release(self, hold_id: HoldId) -> HoldRecord:
        rec = self.state.holds[str(hold_id)]
        key = (str(rec.account_id), str(rec.currency))
        self.state.balances[key] = self.state.balances.get(key, 0) + rec.amount
        updated = HoldRecord(rec.hold_id, rec.account_id, rec.currency, rec.amount, HoldStatus.RELEASED)
        self.state.holds[str(hold_id)] = updated
        return updated

    def inner_refund(self, hold_id: HoldId) -> HoldRecord:
        rec = self.state.holds[str(hold_id)]
        key = (str(rec.account_id), str(rec.currency))
        self.state.balances[key] = self.state.balances.get(key, 0) + rec.amount
        updated = HoldRecord(rec.hold_id, rec.account_id, rec.currency, rec.amount, HoldStatus.REFUNDED)
        self.state.holds[str(hold_id)] = updated
        return updated


FakeLedgerVault = synthesize_fake(LedgerVaultFakeStateMachine)


def make_ledger_vault_fake(state: Optional[LedgerVaultState] = None) -> Any:
    return FakeLedgerVault(state=state)


FakeLedgerVaultFuzzTest = compile_hypothesis_test_case(
    LedgerVaultFakeStateMachine,
    name="FakeLedgerVaultFuzzTest",
)


class TestLedgerVaultFake(unittest.TestCase):
    """Deterministic unit checks for FakeLedgerVault transitions."""

    def test_hold_capture_release_refund(self) -> None:
        fake_vault = make_ledger_vault_fake()
        rec1 = fake_vault.hold(HoldId("h1"), AccountId("acct-1"), CurrencyCode("USD"), 100)
        assert rec1.status == HoldStatus.HELD
        cap1 = fake_vault.capture(HoldId("h1"))
        assert cap1.status == HoldStatus.CAPTURED
        ref1 = fake_vault.refund(HoldId("h1"))
        assert ref1.status == HoldStatus.REFUNDED
        rec2 = fake_vault.hold(HoldId("h2"), AccountId("acct-1"), CurrencyCode("USD"), 50)
        assert rec2.status == HoldStatus.HELD
        rel2 = fake_vault.release(HoldId("h2"))
        assert rel2.status == HoldStatus.RELEASED

# --- AUTOFAB METADATA ---
# LAST_CLEANED: 2026-11-19T02:00:00Z
# LAST_CHANGED: 2026-11-19T02:00:00Z
# CHANGE: new file
# --- END AUTOFAB METADATA ---
