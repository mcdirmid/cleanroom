"""Low-level interface specification for SemVer 2.0 parsing and dependency resolution."""

from __future__ import annotations

from dataclasses import dataclass
import enum
from typing import Any, Callable, Collection, Dict, FrozenSet, Generic, List, Mapping, Optional, Protocol, Sequence, Set, Tuple
from support.lib.framework import data_type, operation, poly_type


@dataclass
class SemVerError(Exception):
    """Base exception for all semantic versioning and dependency solver errors.

    Args:
        message: Diagnostic description of the error. Verification suites MUST NOT assert on specific wording or prefixes within message, and MUST assert on exception types and structured attributes.
    """
    message: str


@dataclass
class InvalidVersionError(SemVerError):
    """Raised when an unparseable or grammar-violating version string is encountered.

    Args:
        message: Diagnostic description of the error.
        raw_text: Original unparseable version string.
    """
    raw_text: str


@dataclass
class InvalidRangeError(SemVerError):
    """Raised when a version range expression contains malformed syntax.

    Args:
        message: Diagnostic description of the error.
        raw_range: Original malformed range expression string.
    """
    raw_range: str


@dataclass
class ResolutionConflictError(SemVerError):
    """Raised when dependency constraints cannot be satisfied mutually.

    Args:
        message: Diagnostic description of the conflict.
        conflicting_packages: Sequence of package names involved in the conflict.
        explanation: Detailed diagnostic derivation of the unsatisfiable conflict.
    """
    conflicting_packages: Tuple[str, ...]
    explanation: str


@dataclass
class PackageNotFoundError(SemVerError):
    """Raised when a referenced package name does not exist in the repository.

    Args:
        message: Diagnostic description of the missing package.
        package_name: Name of the missing package.
    """
    package_name: str


class ComparatorOp(enum.Enum):
    """Relational comparison operator for version constraints."""
    EQ = "=="
    NE = "!="
    LT = "<"
    LE = "<="
    GT = ">"
    GE = ">="


@data_type
@dataclass(frozen=True)
class Version:
    """Immutable semantic version representation conforming to SemVer 2.0.0.

    Args:
        major: Non-negative integer major version.
        minor: Non-negative integer minor version.
        patch: Non-negative integer patch version.
        prerelease: Ordered tuple of dot-separated pre-release identifiers.
        build: Ordered tuple of dot-separated build metadata identifiers.
    """
    major: int
    minor: int
    patch: int
    prerelease: Tuple[str, ...] = ()
    build: Tuple[str, ...] = ()

    @property
    def is_prerelease(self) -> bool:
        """Indicates whether this version contains pre-release identifiers."""
        ...

    def format(self) -> str:
        """Formats the version into a canonical SemVer 2.0.0 string representation."""
        ...

    def __str__(self) -> str:
        """Returns the canonical SemVer string representation, equivalent to format()."""
        ...


@data_type
@dataclass(frozen=True)
class VersionRange:
    """Immutable representation of a version constraint expression.

    Args:
        raw_text: Canonical text representation of the range expression.
    """
    raw_text: str

    def __str__(self) -> str:
        """Returns the raw range text representation."""
        ...


@data_type
@dataclass(frozen=True)
class PackageDependency:
    """Requirement specification on an external package and version range.

    Args:
        name: Name of the required package.
        range_constraint: Acceptable version range constraint.
    """
    name: str
    range_constraint: VersionRange


@data_type
@dataclass(frozen=True)
class PackageRelease:
    """Immutable publication record of a package at a specific semantic version.

    Args:
        name: Name of the package.
        version: Semantic version of this release.
        dependencies: Declared prerequisite package dependencies.
    """
    name: str
    version: Version
    dependencies: Tuple[PackageDependency, ...] = ()


@data_type
@dataclass(frozen=True)
class ResolutionOutcome:
    """Outcome report of a successful dependency resolution run.

    Args:
        selected_versions: Mapping of package names to their selected semantic versions.
    """
    selected_versions: Mapping[str, Version]


@poly_type
class VersionEngine(Protocol):
    """Provides semantic version parsing, precedence comparison, and range matching."""

    @operation
    def parse_version(self, text: str) -> Version:
        """Parses a version string conforming to SemVer 2.0.0.

        Args:
            text: Raw version string to parse.

        Returns:
            The parsed immutable Version record.

        Raises:
            InvalidVersionError: If text violates SemVer 2.0.0 grammar or contains leading zeroes.

        PRECONDITIONS:
        - [slug:semver.parse_version.leading_zero_grammar]: WHEN text contains leading zeroes in numeric identifiers or violates grammar, MUST raise InvalidVersionError.

        POSTCONDITIONS:
        - [slug:semver.parse_version.valid_syntax]: MUST parse valid SemVer 2.0.0 strings into Version records with major, minor, patch, prerelease, and build tuples.
        """
        ...

    @operation
    def compare_precedence(self, v1: Version, v2: Version) -> int:
        """Determines ordering precedence between two semantic versions.

        Args:
            v1: First semantic version.
            v2: Second semantic version.

        Returns:
            Negative integer if v1 < v2, zero if v1 == v2, positive integer if v1 > v2.

        POSTCONDITIONS:
        - [slug:semver.compare_precedence.tri_state]: MUST evaluate to a negative integer when v1 < v2, zero when v1 == v2, and a positive integer when v1 > v2 under SemVer 2.0.0 RFC rules.
        - [slug:semver.compare_precedence.numerical_components]: MUST compare major, minor, and patch numerically.
        - [slug:semver.compare_precedence.normal_vs_prerelease]: MUST rank normal versions higher than prerelease versions sharing identical major, minor, and patch numbers.
        - [slug:semver.compare_precedence.prerelease_ordering]: MUST compare prerelease segments numerically when both numeric, ASCII-lexicographically when string, and rank numeric below string.
        - [slug:semver.compare_precedence.build_metadata_ignored]: MUST ignore build metadata entirely when comparing precedence.
        """
        ...

    @operation
    def parse_range(self, text: str) -> VersionRange:
        """Parses a version range expression into an immutable VersionRange record.

        Args:
            text: Raw range expression text.

        Returns:
            The parsed VersionRange.

        Raises:
            InvalidRangeError: If text contains malformed range syntax.

        PRECONDITIONS:
        - [slug:semver.parse_range.bare_partials_prohibited]: WHEN text supplies bare partial versions lacking wildcard characters across any comparator or hyphen expression (such as '1', '1.2', '>1.2', '^0.0', or '1.2 - 2.3'), MUST raise InvalidRangeError.
        - [slug:semver.parse_range.malformed_syntax]: WHEN text is empty, contains only whitespace, contains empty union clauses, uses comma delimiters, attaches prerelease or build metadata to wildcard bounds (e.g. '1.x-alpha', '1.x.2-alpha', '1.x+build.5'), or violates range syntax, MUST raise InvalidRangeError.

        POSTCONDITIONS:
        - [slug:semver.parse_range.comparators_and_prefixes]: MUST parse range expression text supporting basic comparators (==, =, !=, <, <=, >, >=), caret ranges (^), and tilde ranges (~) applied to either full semantic versions or wildcard expressions (e.g. '>=1.x', '!=1.x', '>1.*' -> '>=2.0.0', '^1.x' / '^1.2.x' -> '>=1.0.0 <2.0.0' / '>=1.2.0 <2.0.0' bumping the first non-zero component, '^0.x' -> '>=0.0.0 <1.0.0' and '^0.0.x' -> '>=0.0.0 <0.1.0' bumping the last specified numeric component when all specified components are zero, '~1.2.x' -> '>=1.2.0 <1.3.0', '>=*').
        - [slug:semver.parse_range.hyphen_ranges]: MUST parse hyphen ranges connecting two version bounds ('bound1 - bound2'), where each bound is either a full semantic version or a wildcard expression (e.g. '1.0.0 - 2.x', '1.x - 2.x').
        - [slug:semver.parse_range.union_alternatives]: MUST parse union alternatives separated by '||'.
        - [slug:semver.parse_range.whitespace_trimming]: MUST trim surrounding whitespace around range expressions and individual clauses, storing the trimmed range expression in raw_text.
        - [slug:semver.parse_range.operator_whitespace]: MUST accept optional whitespace between relational/prefix operators and target versions or wildcards (e.g. '>= 1.0.0' is equivalent to '>=1.0.0', '>= 1.x' is equivalent to '>=1.x').
        - [slug:semver.parse_range.whitespace_delimited]: MUST delimit comparators within clauses strictly by whitespace; commas are not permitted.
        """
        ...

    @operation
    def satisfies(
        self,
        version: Version,
        range_constraint: VersionRange,
        include_prerelease: bool,
    ) -> bool:
        """Evaluates whether a semantic version satisfies a range constraint.

        Args:
            version: Candidate semantic version to test.
            range_constraint: Version range to evaluate against.
            include_prerelease: Whether to allow pre-release versions to match non-prerelease ranges.

        Returns:
            True if the version satisfies the range, False otherwise.

        POSTCONDITIONS:
        - [slug:semver.satisfies.boolean_match]: MUST evaluate to True when version satisfies range_constraint, and False otherwise.
        - [slug:semver.satisfies.prerelease_filter]: WHEN version is a prerelease and include_prerelease is False, MUST evaluate to False unless range explicitly targets that prerelease by specifying a prerelease identifier sharing the same major, minor, and patch numbers.
        - [slug:semver.satisfies.prerelease_inequality]: WHEN include_prerelease is True, MUST evaluate candidate prerelease version directly against comparator boundary inequalities using precedence ordering without shifting numerical boundaries (e.g. 1.0.0-alpha ranks strictly lower than 1.0.0 and does not satisfy >=1.0.0).
        """
        ...


@poly_type
class PackageRepository(Protocol):
    """Maintains indexed package publications and release histories."""

    @operation
    def register_package(self, release: PackageRelease) -> None:
        """Registers a package release with its declared dependencies.

        Args:
            release: Package release publication to register.

        POSTCONDITIONS:
        - [slug:semver.repo.register_release]: MUST register the package release into the repository.
        """
        ...

    @operation
    def get_releases(self, name: str) -> List[PackageRelease]:
        """Retrieves all registered releases for a package name ordered by version precedence descending.

        Args:
            name: Package name to look up.

        Returns:
            List of package releases ordered by version precedence descending.

        Raises:
            PackageNotFoundError: If name is not registered in the repository.

        PRECONDITIONS:
        - [slug:semver.repo.missing_package]: WHEN name is not registered, MUST raise PackageNotFoundError.

        POSTCONDITIONS:
        - [slug:semver.repo.descending_releases]: MUST yield all registered releases for package name ordered by version precedence descending.
        """
        ...

    @operation
    def has_package(self, name: str) -> bool:
        """Checks whether a package exists within the repository.

        Args:
            name: Package name to check.

        Returns:
            True if the package exists, False otherwise.

        POSTCONDITIONS:
        - [slug:semver.repo.has_membership]: MUST evaluate to True when package name exists in repository, and False otherwise.
        """
        ...

    @operation
    def all_packages(self) -> Set[str]:
        """Provides the set of all registered package names.

        Returns:
            Set of registered package name strings.

        POSTCONDITIONS:
        - [slug:semver.repo.all_names]: MUST produce the set of all registered package names.
        """
        ...


@poly_type
class DependencySolver(Protocol):
    """Computes compatible version assignments satisfying transitive package dependencies."""

    @operation
    def resolve(
        self,
        root_dependencies: Collection[PackageDependency],
    ) -> ResolutionOutcome:
        """Computes a mutually compatible version assignment for root dependencies.

        Args:
            root_dependencies: Initial package dependencies to satisfy.

        Returns:
            ResolutionOutcome recording selected package versions.

        Raises:
            ResolutionConflictError: If dependencies cannot be satisfied mutually.

        PRECONDITIONS:
        - [slug:semver.solver.unsatisfiable_conflict]: WHEN dependencies are unsatisfiable or reference unregistered packages absent from repository, MUST raise ResolutionConflictError detailing conflicting packages and derivation explanation without allowing PackageNotFoundError to escape.

        POSTCONDITIONS:
        - [slug:semver.solver.compatible_assignment]: MUST compute a mutually compatible set of package releases satisfying root and transitive dependencies.
        - [slug:semver.solver.highest_precedence]: MUST select the highest precedence compatible version for each package.
        """
        ...

# --- CLEANROOM METADATA ---
# LAST_CLEANED: 2026-10-30T19:20:00Z
# LAST_CHANGED: 2026-10-30T19:20:00Z
# CHANGE: Align timestamps with planning grounding update
# CODE_HASH: 000000000000
# SPEC_QA_AUDIT: 2026-10-30T19:20:00Z
# --- END CLEANROOM METADATA ---
