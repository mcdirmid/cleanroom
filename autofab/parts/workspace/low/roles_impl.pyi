"""Low-level implementation specification for roles_impl."""

from typing import Optional, Sequence
from support.lib.framework import operation, override, singleton_type
from support.lib.lifecycle import Singleton
from session import AgentSessionTier
import roles


@singleton_type("agent_session")
class RoleResolver(roles.RoleResolver):
    """Realizes role configuration parsing, constraint verification, and methodology resolution.

    GROUNDING:
    - Parses role declarations from declarative TOML files and build file AST structures, enforcing
      dependency declaration constraints, qualifying addresses, and caching parsed definitions.
    """

    @operation
    @override
    def resolve_role_definition(
        self,
        role_name_or_address: str,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> roles.RoleDefinition:
        """Resolves a role definition from a role name or qualified role address.

        GROUNDING:
        - Evaluates repository role declarations via TOML parsing or build file AST evaluation,
          discovering package methodology configurations and active experiments across directory scopes,
          evaluating role `enabled_if` conditions and `when` conditional dependency overrides,
          enforcing dependency validation rules, and qualifying returned definitions.
        """
        ...

    @operation
    @override
    def list_roles(
        self,
        repo_root: Optional[str] = None,
        dir_scope: Optional[str] = None,
    ) -> Sequence[roles.RoleDefinition]:
        """Loads and resolves all role definitions declared in the repository or bound methodology configuration.

        GROUNDING:
        - Evaluates all declared role definitions from repository TOML files or build file AST structures,
          discovering package methodology configurations and active experiments, evaluating role `enabled_if`
          conditions and `when` conditional dependency overrides, expanding parameterized role and fused-role
          `instances` with parameter plumbing and explicit `readonly_file_patterns` interpolation (suppressing
          automatic constituent pattern propagation from fused-role dependencies when explicitly configured),
          pruning disabled roles from fused roles and
          dependency lists, and filtering listed roles according to the scope's active pipeline (including
          composite fused roles marked `dag_node=True` and defaulting to 'standard' when unconfigured),
          validating constraints and returning resolved definitions.
        """
        ...


def __orphan__() -> None:
    """Orphan contracts for role definition parsing and validation routines.

    POSTCONDITIONS:
    - WHEN feedback role dependencies are redundantly declared as role dependencies, MUST raise ValueError.
    - WHEN star role dependencies are redundantly declared as role dependencies, MUST raise ValueError.
    - WHEN a dependency is declared as both a role dependency and a silent role dependency, MUST raise ValueError.
    - WHEN an auditor role is declared as a role dependency, a star role dependency, or a feedback role dependency, MUST raise ValueError.
    - MUST return validated role definitions parsed from raw role attribute dictionaries.
    """
    ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-26T20:38:00Z
# LAST_CHANGED: 2026-11-04T10:33:00Z
# CHANGE: Default active pipeline to standard when no pipeline is explicitly configured
# SPEC_QA_AUDIT: 2026-10-15T17:42:47Z
# --- END CLEANROOM METADATA ---
