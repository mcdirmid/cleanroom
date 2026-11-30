"""Pretense interface state machine, fake, and fuzzing for vault."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from pretense import (
    StateMachine,
    invalid,
    require_arg,
    require_env,
    synthesize_fake,
    transition,
    valid,
)
from pretense.compiler import compile_hypothesis_test_case
from benchmarks.parts.inter_interface.lib.vault import (
    InsufficientFundsError,
    Vault,
    VaultError,
    VaultInactiveException,
)


class VaultStateMachine(StateMachine[Any]):
    """Stateless interface state machine for Vault."""

    def inner_balance(self) -> int:
        ...

    def inner_is_active(self) -> bool:
        ...

    @transition(name="balance")
    def balance(self) -> int:
        ret = self.inner_balance()
        assert ret >= 0
        return ret

    @transition(Vault.deposit)
    def deposit(self, amount: int) -> None:
        valid(amount, lambda: (1, 10, 50))
        invalid(amount, lambda: (0, -5))
        require_arg(amount > 0, error=VaultError)
        require_env(self.inner_is_active(), VaultInactiveException)
        before = self.inner_balance()
        self.inner_deposit(amount)
        after = self.inner_balance()
        assert after == before + amount

    def inner_deposit(self, amount: int) -> None:
        ...

    @transition(Vault.withdraw)
    def withdraw(self, amount: int) -> None:
        valid(amount, lambda: (1, 5, self.inner_balance()) if self.inner_balance() > 0 else ())
        invalid(amount, lambda: (0, -1, self.inner_balance() + 100))
        require_arg(amount > 0, error=VaultError)
        require_arg(amount <= self.inner_balance(), error=InsufficientFundsError)
        require_env(self.inner_is_active(), VaultInactiveException)
        before = self.inner_balance()
        self.inner_withdraw(amount)
        after = self.inner_balance()
        assert after == before - amount

    def inner_withdraw(self, amount: int) -> None:
        ...


@dataclass
class VaultState:
    balance: int = 100
    active: bool = True


class VaultFakeStateMachine(VaultStateMachine):
    """Stateful in-memory fake for Vault."""

    def make_initial_state(self) -> VaultState:
        return VaultState()

    @transition.initial_seeding()
    def seed_initial(self) -> None:
        self.state.balance = 100
        self.state.active = True

    def inner_balance(self) -> int:
        return self.state.balance

    def inner_is_active(self) -> bool:
        return self.state.active

    def inner_deposit(self, amount: int) -> None:
        self.state.balance += amount

    def inner_withdraw(self, amount: int) -> None:
        self.state.balance -= amount


FakeVault = synthesize_fake(VaultFakeStateMachine)


def make_vault_fake(state: Optional[VaultState] = None) -> Any:
    return FakeVault(state=state)


FakeVaultFuzzTest = compile_hypothesis_test_case(
    VaultFakeStateMachine,
    name="FakeVaultFuzzTest",
)
