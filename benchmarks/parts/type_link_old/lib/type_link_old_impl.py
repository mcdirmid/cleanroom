"""In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Collection, Dict, List, Mapping, Optional, Sequence, Set, Tuple
from support.lib.lifecycle import singleton
from . import type_link_old


_BUILTIN_LITERAL_KINDS: Tuple[str, ...] = ("Int", "Bool", "Str")


@dataclass(frozen=True)
class _ExportedDigest:
    """Canonical alpha-normalized signature digest for early-cutoff comparison."""

    bindings: Tuple[Tuple[str, type_link_old.Scheme], ...]
    type_decls: Tuple[str, ...]
    traits: Tuple[type_link_old.TraitDef, ...]
    impls: Tuple[Tuple[str, type_link_old.TypeTerm, Tuple[type_link_old.TraitConstraint, ...], Tuple[Tuple[str, type_link_old.TypeTerm], ...]], ...]


@dataclass(frozen=True)
class _CertifiedSnapshot:
    """Certified check snapshot for a single module."""

    schemes: Dict[str, type_link_old.Scheme]
    digest: _ExportedDigest


@dataclass
class _WorkspaceState:
    """Mutable or staged workspace state for the incremental type linker."""

    modules: Dict[str, type_link_old.ModuleDef]
    checked: Dict[str, bool]
    own_dirty: Set[str]
    recheck_counts: Dict[str, int]
    snapshots: Dict[str, _CertifiedSnapshot]


class _FreshVarSupply:
    """Deterministic fresh unification variable generator."""

    def __init__(self, prefix: str = "_u") -> None:
        self._prefix = prefix
        self._counter = 0

    def next_var(self) -> type_link_old.TVar:
        name = f"{self._prefix}{self._counter}"
        self._counter += 1
        return type_link_old.TVar(name=name)


def _clone_state(state: _WorkspaceState) -> _WorkspaceState:
    """Return an isolated copy of workspace state for atomic staging."""
    return _WorkspaceState(
        modules=dict(state.modules),
        checked=dict(state.checked),
        own_dirty=set(state.own_dirty),
        recheck_counts=dict(state.recheck_counts),
        snapshots=dict(state.snapshots),
    )


def _apply_subst(subst: Mapping[str, type_link_old.TypeTerm], term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Apply a type variable substitution homomorphically to a type term."""
    if isinstance(term, type_link_old.TVar):
        if term.name in subst and subst[term.name] != term:
            return _apply_subst(subst, subst[term.name])
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            name=term.name,
            args=tuple(_apply_subst(subst, arg) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            param=_apply_subst(subst, term.param),
            ret=_apply_subst(subst, term.ret),
        )
    if isinstance(term, type_link_old.TRecord):
        return type_link_old.TRecord(
            fields=tuple((fname, _apply_subst(subst, ftype)) for fname, ftype in term.fields),
        )
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            target=_apply_subst(subst, term.target),
            trait_name=term.trait_name,
            assoc_name=term.assoc_name,
        )
    return term


def _apply_subst_scheme(
    subst: Mapping[str, type_link_old.TypeTerm],
    scheme: type_link_old.Scheme,
) -> type_link_old.Scheme:
    """Apply a substitution to a scheme while respecting its bound variables."""
    bound = set(scheme.quantified)
    filtered = {k: v for k, v in subst.items() if k not in bound}
    if not filtered:
        return scheme
    return type_link_old.Scheme(
        quantified=scheme.quantified,
        body=_apply_subst(filtered, scheme.body),
        constraints=tuple(
            type_link_old.TraitConstraint(
                trait_name=c.trait_name,
                target=_apply_subst(filtered, c.target),
            )
            for c in scheme.constraints
        ),
    )


def _ftv_term(term: type_link_old.TypeTerm) -> Set[str]:
    """Return the set of free type variable names occurring in a type term."""
    if isinstance(term, type_link_old.TVar):
        return {term.name}
    if isinstance(term, type_link_old.TCon):
        out: Set[str] = set()
        for arg in term.args:
            out.update(_ftv_term(arg))
        return out
    if isinstance(term, type_link_old.TFun):
        return _ftv_term(term.param) | _ftv_term(term.ret)
    if isinstance(term, type_link_old.TRecord):
        out_rec: Set[str] = set()
        for _, ftype in term.fields:
            out_rec.update(_ftv_term(ftype))
        return out_rec
    if isinstance(term, type_link_old.TProj):
        return _ftv_term(term.target)
    return set()


def _ftv_ordered(term: type_link_old.TypeTerm, seen: Set[str], out: List[str]) -> None:
    """Collect type variable names in deterministic first-appearance pre-order."""
    if isinstance(term, type_link_old.TVar):
        if term.name not in seen:
            seen.add(term.name)
            out.append(term.name)
        return
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _ftv_ordered(arg, seen, out)
        return
    if isinstance(term, type_link_old.TFun):
        _ftv_ordered(term.param, seen, out)
        _ftv_ordered(term.ret, seen, out)
        return
    if isinstance(term, type_link_old.TRecord):
        for _, ftype in sorted(term.fields, key=lambda item: item[0]):
            _ftv_ordered(ftype, seen, out)
        return
    if isinstance(term, type_link_old.TProj):
        _ftv_ordered(term.target, seen, out)


def _canonicalize_term_fields(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Sort closed record fields canonically across a type term."""
    if isinstance(term, type_link_old.TVar):
        return term
    if isinstance(term, type_link_old.TCon):
        return type_link_old.TCon(
            name=term.name,
            args=tuple(_canonicalize_term_fields(arg) for arg in term.args),
        )
    if isinstance(term, type_link_old.TFun):
        return type_link_old.TFun(
            param=_canonicalize_term_fields(term.param),
            ret=_canonicalize_term_fields(term.ret),
        )
    if isinstance(term, type_link_old.TRecord):
        sorted_fields = tuple(
            (fname, _canonicalize_term_fields(ftype))
            for fname, ftype in sorted(term.fields, key=lambda item: item[0])
        )
        return type_link_old.TRecord(fields=sorted_fields)
    if isinstance(term, type_link_old.TProj):
        return type_link_old.TProj(
            target=_canonicalize_term_fields(term.target),
            trait_name=term.trait_name,
            assoc_name=term.assoc_name,
        )
    return term


def _normalize_scheme(scheme: type_link_old.Scheme) -> type_link_old.Scheme:
    """Alpha-normalize a qualified type scheme to canonical quantified names t0, t1, ..."""
    canon_body = _canonicalize_term_fields(scheme.body)
    canon_constraints = sorted(
        (
            type_link_old.TraitConstraint(c.trait_name, _canonicalize_term_fields(c.target))
            for c in scheme.constraints
        ),
        key=lambda c: (c.trait_name, repr(c.target)),
    )
    quant_set = set(scheme.quantified)
    ordered_vars: List[str] = []
    seen_vars: Set[str] = set()
    _ftv_ordered(canon_body, seen_vars, ordered_vars)
    for c in canon_constraints:
        _ftv_ordered(c.target, seen_vars, ordered_vars)
    kept = [v for v in ordered_vars if v in quant_set]
    renaming: Dict[str, type_link_old.TypeTerm] = {}
    new_quantified: List[str] = []
    for idx, old_name in enumerate(kept):
        new_name = f"t{idx}"
        renaming[old_name] = type_link_old.TVar(name=new_name)
        new_quantified.append(new_name)
    normalized_body = _apply_subst(renaming, canon_body)
    normalized_constraints = tuple(
        sorted(
            (
                type_link_old.TraitConstraint(c.trait_name, _apply_subst(renaming, c.target))
                for c in canon_constraints
            ),
            key=lambda c: (c.trait_name, repr(c.target)),
        )
    )
    return type_link_old.Scheme(
        quantified=tuple(new_quantified),
        body=normalized_body,
        constraints=normalized_constraints,
    )


def _normalize_head_term(term: type_link_old.TypeTerm) -> type_link_old.TypeTerm:
    """Alpha-normalize all type variables in a trait impl head or signature term."""
    canon_term = _canonicalize_term_fields(term)
    ordered_vars: List[str] = []
    _ftv_ordered(canon_term, set(), ordered_vars)
    renaming: Dict[str, type_link_old.TypeTerm] = {
        old_name: type_link_old.TVar(name=f"t{idx}")
        for idx, old_name in enumerate(ordered_vars)
    }
    return _apply_subst(renaming, canon_term)


def _normalize_trait_def(trait: type_link_old.TraitDef) -> type_link_old.TraitDef:
    """Canonicalize a trait definition's type parameter, supertraits, and methods."""
    canon_methods: List[type_link_old.MethodSig] = []
    for method in sorted(trait.methods, key=lambda m: m.name):
        canon_params = tuple(
            _apply_subst({trait.type_param: type_link_old.TVar("t0")}, _canonicalize_term_fields(p))
            for p in method.params
        )
        canon_ret = _apply_subst(
            {trait.type_param: type_link_old.TVar("t0")},
            _canonicalize_term_fields(method.ret),
        )
        canon_methods.append(
            type_link_old.MethodSig(name=method.name, params=canon_params, ret=canon_ret)
        )
    return type_link_old.TraitDef(
        name=trait.name,
        type_param="t0",
        supertraits=tuple(sorted(trait.supertraits)),
        assoc_types=tuple(sorted(trait.assoc_types)),
        methods=tuple(canon_methods),
    )


def _freshen_term(term: type_link_old.TypeTerm, prefix: str) -> type_link_old.TypeTerm:
    """Rename all type variables in a term using a disjoint prefix."""
    ordered_vars: List[str] = []
    _ftv_ordered(term, set(), ordered_vars)
    mapping: Dict[str, type_link_old.TypeTerm] = {
        v: type_link_old.TVar(name=f"{prefix}_{i}_{v}") for i, v in enumerate(ordered_vars)
    }
    return _apply_subst(mapping, term)


def _normalize_proj(
    term: type_link_old.TypeTerm,
    subst: Mapping[str, type_link_old.TypeTerm],
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]],
    seen: Tuple[Tuple[str, str, str], ...] = (),
) -> type_link_old.TypeTerm:
    """Normalize associated type projections when a matching TraitImpl resolves."""
    resolved = _apply_subst(subst, term)
    if isinstance(resolved, type_link_old.TCon):
        return type_link_old.TCon(
            name=resolved.name,
            args=tuple(_normalize_proj(a, subst, visible_impls, seen) for a in resolved.args),
        )
    if isinstance(resolved, type_link_old.TFun):
        return type_link_old.TFun(
            param=_normalize_proj(resolved.param, subst, visible_impls, seen),
            ret=_normalize_proj(resolved.ret, subst, visible_impls, seen),
        )
    if isinstance(resolved, type_link_old.TRecord):
        return type_link_old.TRecord(
            fields=tuple(
                (fname, _normalize_proj(ftype, subst, visible_impls, seen))
                for fname, ftype in resolved.fields
            )
        )
    if isinstance(resolved, type_link_old.TProj):
        norm_target = _normalize_proj(resolved.target, subst, visible_impls, seen)
        key = (resolved.trait_name, resolved.assoc_name, repr(norm_target))
        if key in seen or len(seen) >= 16:
            return type_link_old.TProj(
                target=norm_target,
                trait_name=resolved.trait_name,
                assoc_name=resolved.assoc_name,
            )
        if not isinstance(norm_target, type_link_old.TVar):
            for _, impl in visible_impls:
                if impl.trait_name != resolved.trait_name:
                    continue
                matched = _match_pattern(impl.head, norm_target, {})
                if matched is not None:
                    assoc_map = dict(impl.assoc_bindings)
                    if resolved.assoc_name in assoc_map:
                        inst_rhs = _apply_subst(matched, assoc_map[resolved.assoc_name])
                        return _normalize_proj(inst_rhs, subst, visible_impls, seen + (key,))
        return type_link_old.TProj(
            target=norm_target,
            trait_name=resolved.trait_name,
            assoc_name=resolved.assoc_name,
        )
    return resolved


def _unify_or_none(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    subst: Dict[str, type_link_old.TypeTerm],
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]] = (),
) -> Optional[Dict[str, type_link_old.TypeTerm]]:
    """Attempt most-general unification with occurs check and projection normalization."""
    left = _normalize_proj(t1, subst, visible_impls) if visible_impls else _apply_subst(subst, t1)
    right = _normalize_proj(t2, subst, visible_impls) if visible_impls else _apply_subst(subst, t2)
    if left == right:
        return subst
    if isinstance(left, type_link_old.TVar):
        if left.name in _ftv_term(right):
            return None
        return {**subst, left.name: right}
    if isinstance(right, type_link_old.TVar):
        if right.name in _ftv_term(left):
            return None
        return {**subst, right.name: left}
    if isinstance(left, type_link_old.TCon) and isinstance(right, type_link_old.TCon):
        if left.name != right.name or len(left.args) != len(right.args):
            return None
        cur = subst
        for arg_l, arg_r in zip(left.args, right.args):
            nxt = _unify_or_none(arg_l, arg_r, cur, visible_impls)
            if nxt is None:
                return None
            cur = nxt
        return cur
    if isinstance(left, type_link_old.TFun) and isinstance(right, type_link_old.TFun):
        cur = _unify_or_none(left.param, right.param, subst, visible_impls)
        if cur is None:
            return None
        return _unify_or_none(left.ret, right.ret, cur, visible_impls)
    if isinstance(left, type_link_old.TRecord) and isinstance(right, type_link_old.TRecord):
        d1 = dict(left.fields)
        d2 = dict(right.fields)
        if set(d1.keys()) != set(d2.keys()):
            return None
        cur = subst
        for fname in sorted(d1.keys()):
            nxt = _unify_or_none(d1[fname], d2[fname], cur, visible_impls)
            if nxt is None:
                return None
            cur = nxt
        return cur
    if isinstance(left, type_link_old.TProj) and isinstance(right, type_link_old.TProj):
        if left.trait_name != right.trait_name or left.assoc_name != right.assoc_name:
            return None
        return _unify_or_none(left.target, right.target, subst, visible_impls)
    return None


def _unify(
    t1: type_link_old.TypeTerm,
    t2: type_link_old.TypeTerm,
    subst: Dict[str, type_link_old.TypeTerm],
    module_id: str,
    binding_name: str,
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]] = (),
) -> Dict[str, type_link_old.TypeTerm]:
    """Unify two type terms or raise TypeCheckError on mismatch or occurs-check failure."""
    result = _unify_or_none(t1, t2, subst, visible_impls)
    if result is None:
        raise type_link_old.TypeCheckError(
            message=f"Type unification failed in module '{module_id}' binding '{binding_name}'",
            module_id=module_id,
            binding_name=binding_name,
        )
    return result


def _match_pattern(
    pattern: type_link_old.TypeTerm,
    target: type_link_old.TypeTerm,
    bindings: Dict[str, type_link_old.TypeTerm],
) -> Optional[Dict[str, type_link_old.TypeTerm]]:
    """One-way structural match checking whether pattern subsumes target."""
    if isinstance(pattern, type_link_old.TVar):
        if pattern.name in bindings:
            return bindings if bindings[pattern.name] == target else None
        return {**bindings, pattern.name: target}
    if isinstance(pattern, type_link_old.TCon) and isinstance(target, type_link_old.TCon):
        if pattern.name != target.name or len(pattern.args) != len(target.args):
            return None
        cur = bindings
        for p_arg, t_arg in zip(pattern.args, target.args):
            nxt = _match_pattern(p_arg, t_arg, cur)
            if nxt is None:
                return None
            cur = nxt
        return cur
    if isinstance(pattern, type_link_old.TFun) and isinstance(target, type_link_old.TFun):
        cur = _match_pattern(pattern.param, target.param, bindings)
        if cur is None:
            return None
        return _match_pattern(pattern.ret, target.ret, cur)
    if isinstance(pattern, type_link_old.TRecord) and isinstance(target, type_link_old.TRecord):
        d1 = dict(pattern.fields)
        d2 = dict(target.fields)
        if set(d1.keys()) != set(d2.keys()):
            return None
        cur = bindings
        for fname in sorted(d1.keys()):
            nxt = _match_pattern(d1[fname], d2[fname], cur)
            if nxt is None:
                return None
            cur = nxt
        return cur
    return None


def _ftv_env(
    env: Mapping[str, type_link_old.Scheme],
    subst: Mapping[str, type_link_old.TypeTerm],
) -> Set[str]:
    """Compute free type variables across all schemes in an environment under subst."""
    out: Set[str] = set()
    for scheme in env.values():
        sub_scheme = _apply_subst_scheme(subst, scheme)
        scheme_ftv = set(_ftv_term(sub_scheme.body))
        for c in sub_scheme.constraints:
            scheme_ftv.update(_ftv_term(c.target))
        out.update(scheme_ftv - set(sub_scheme.quantified))
    return out


def _is_syntactic_value(expr: type_link_old.Expr) -> bool:
    """Return True if expr is a non-expansive syntactic value per ML value restriction."""
    if isinstance(expr, (type_link_old.Var, type_link_old.Lit, type_link_old.Lam)):
        return True
    if isinstance(expr, type_link_old.Record):
        return all(_is_syntactic_value(fexpr) for _, fexpr in expr.fields)
    if isinstance(expr, type_link_old.Let):
        return _is_syntactic_value(expr.value) and _is_syntactic_value(expr.body)
    return False


def _supertrait_ancestors(
    trait_name: str,
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
) -> Set[str]:
    """Return all strict supertrait names of trait_name."""
    ancestors: Set[str] = set()
    stack: List[str] = list(visible_traits[trait_name][1].supertraits)
    while stack:
        cur = stack.pop()
        if cur not in ancestors and cur in visible_traits:
            ancestors.add(cur)
            stack.extend(visible_traits[cur][1].supertraits)
    return ancestors


def _reduce_single_constraint(
    constraint: type_link_old.TraitConstraint,
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]],
    module_id: str,
    depth: int = 0,
) -> List[type_link_old.TraitConstraint]:
    """Reduce a constraint against visible TraitImpls, discharging concrete heads."""
    if depth > 32:
        raise type_link_old.TraitCoherenceError(
            message=f"Recursive trait constraint reduction depth exceeded for '{constraint.trait_name}'",
            module_id=module_id,
            trait_name=constraint.trait_name,
        )
    if constraint.trait_name not in visible_traits:
        raise type_link_old.TraitCoherenceError(
            message=f"Unknown trait '{constraint.trait_name}' in module '{module_id}'",
            module_id=module_id,
            trait_name=constraint.trait_name,
        )
    if isinstance(constraint.target, type_link_old.TVar):
        return [constraint]
    matched_impl: Optional[type_link_old.TraitImpl] = None
    matched_theta: Optional[Dict[str, type_link_old.TypeTerm]] = None
    for _, impl in visible_impls:
        if impl.trait_name != constraint.trait_name:
            continue
        theta = _match_pattern(impl.head, constraint.target, {})
        if theta is not None:
            matched_impl = impl
            matched_theta = theta
            break
    if matched_impl is None or matched_theta is None:
        raise type_link_old.TraitCoherenceError(
            message=f"No matching impl for '{constraint.trait_name}' in module '{module_id}'",
            module_id=module_id,
            trait_name=constraint.trait_name,
        )
    out: List[type_link_old.TraitConstraint] = []
    for bound in matched_impl.bounds:
        inst_target = _normalize_proj(_apply_subst(matched_theta, bound.target), {}, visible_impls)
        sub_c = type_link_old.TraitConstraint(bound.trait_name, inst_target)
        out.extend(_reduce_single_constraint(sub_c, visible_traits, visible_impls, module_id, depth + 1))
    return out


def _canonicalize_constraints(
    constraints: Sequence[type_link_old.TraitConstraint],
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
) -> Tuple[type_link_old.TraitConstraint, ...]:
    """Deduplicate constraints and drop supertrait constraints subsumed on the same target."""
    unique = list(dict.fromkeys(constraints))
    by_target: Dict[type_link_old.TypeTerm, Set[str]] = {}
    for c in unique:
        by_target.setdefault(c.target, set()).add(c.trait_name)
    kept: List[type_link_old.TraitConstraint] = []
    for c in unique:
        peers = by_target.get(c.target, set())
        subsumed = False
        for peer in peers:
            if peer != c.trait_name and peer in visible_traits:
                if c.trait_name in _supertrait_ancestors(peer, visible_traits):
                    subsumed = True
                    break
        if not subsumed:
            kept.append(c)
    return tuple(sorted(kept, key=lambda item: (item.trait_name, repr(item.target))))


def _generalize_qualified(
    env: Mapping[str, type_link_old.Scheme],
    subst: Mapping[str, type_link_old.TypeTerm],
    term: type_link_old.TypeTerm,
    constraints: Sequence[type_link_old.TraitConstraint],
    allow_generalize: bool,
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> Tuple[type_link_old.Scheme, Tuple[type_link_old.TraitConstraint, ...]]:
    """Reduce constraints, enforce value restriction and ambiguity check, and generalize."""
    norm_body = _normalize_proj(_apply_subst(subst, term), subst, visible_impls)
    reduced: List[type_link_old.TraitConstraint] = []
    for c in constraints:
        norm_target = _normalize_proj(_apply_subst(subst, c.target), subst, visible_impls)
        reduced.extend(
            _reduce_single_constraint(
                type_link_old.TraitConstraint(c.trait_name, norm_target),
                visible_traits,
                visible_impls,
                module_id,
            )
        )
    canon_constraints = _canonicalize_constraints(reduced, visible_traits)
    env_ftv = _ftv_env(env, subst)
    body_ftv = _ftv_term(norm_body)

    if not allow_generalize:
        return type_link_old.Scheme(quantified=(), body=norm_body, constraints=()), canon_constraints

    quant_candidates = body_ftv - env_ftv
    retained: List[type_link_old.TraitConstraint] = []
    floating: List[type_link_old.TraitConstraint] = []
    for c in canon_constraints:
        c_ftv = _ftv_term(c.target)
        if c_ftv <= body_ftv and c_ftv & quant_candidates:
            retained.append(c)
        elif c_ftv - env_ftv:
            if not (c_ftv <= body_ftv):
                raise type_link_old.TraitCoherenceError(
                    message=f"Ambiguous trait constraint '{c.trait_name}' in module '{module_id}'",
                    module_id=module_id,
                    trait_name=c.trait_name,
                )
            retained.append(c)
        else:
            floating.append(c)

    ordered: List[str] = []
    _ftv_ordered(norm_body, set(), ordered)
    quantified = tuple(v for v in ordered if v not in env_ftv)
    return (
        type_link_old.Scheme(quantified=quantified, body=norm_body, constraints=tuple(retained)),
        tuple(floating),
    )


def _instantiate(
    scheme: type_link_old.Scheme,
    supply: _FreshVarSupply,
) -> Tuple[type_link_old.TypeTerm, Tuple[type_link_old.TraitConstraint, ...]]:
    """Instantiate a qualified polymorphic scheme with fresh unification variables."""
    if not scheme.quantified:
        return scheme.body, scheme.constraints
    renaming: Dict[str, type_link_old.TypeTerm] = {
        q: supply.next_var() for q in scheme.quantified
    }
    inst_body = _apply_subst(renaming, scheme.body)
    inst_constraints = tuple(
        type_link_old.TraitConstraint(c.trait_name, _apply_subst(renaming, c.target))
        for c in scheme.constraints
    )
    return inst_body, inst_constraints


def _validate_module_graph(modules: Mapping[str, type_link_old.ModuleDef]) -> List[str]:
    """Validate imports and return dependency-first topological order of module IDs."""
    for mod_id in sorted(modules.keys()):
        mod = modules[mod_id]
        for imp in mod.imports:
            if imp == mod_id:
                raise type_link_old.ModuleDependencyCycleError(
                    message=f"Module '{mod_id}' cannot import itself",
                    cycle=(mod_id, mod_id),
                )
            if imp not in modules:
                raise type_link_old.MissingImportError(
                    message=f"Module '{mod_id}' imports unknown module '{imp}'",
                    module_id=mod_id,
                    missing_import=imp,
                )

    color: Dict[str, int] = {}
    stack: List[str] = []
    order: List[str] = []

    def visit(node_id: str) -> None:
        state = color.get(node_id, 0)
        if state == 2:
            return
        if state == 1:
            idx = stack.index(node_id)
            cycle = tuple(stack[idx:] + [node_id])
            raise type_link_old.ModuleDependencyCycleError(
                message=f"Module dependency cycle detected: {' -> '.join(cycle)}",
                cycle=cycle,
            )
        color[node_id] = 1
        stack.append(node_id)
        for imp in sorted(modules[node_id].imports):
            visit(imp)
        stack.pop()
        color[node_id] = 2
        order.append(node_id)

    for mod_id in sorted(modules.keys()):
        visit(mod_id)
    return order


def _transitive_imports(
    modules: Mapping[str, type_link_old.ModuleDef],
    root_id: str,
) -> List[str]:
    """Return dependency-first transitive import closure including root_id."""
    visited: Set[str] = set()
    closure: List[str] = []

    def walk(mid: str) -> None:
        if mid in visited:
            return
        visited.add(mid)
        for imp in sorted(modules[mid].imports):
            walk(imp)
        closure.append(mid)

    walk(root_id)
    return closure


def _transitive_dependents(
    modules: Mapping[str, type_link_old.ModuleDef],
    root_id: str,
) -> Set[str]:
    """Return all module IDs that directly or transitively import root_id."""
    rev_deps: Dict[str, Set[str]] = {mid: set() for mid in modules}
    for mid, mod in modules.items():
        for imp in mod.imports:
            if imp in rev_deps:
                rev_deps[imp].add(mid)

    dependents: Set[str] = set()
    frontier: List[str] = [root_id]
    while frontier:
        cur = frontier.pop()
        for dep in sorted(rev_deps.get(cur, set())):
            if dep not in dependents:
                dependents.add(dep)
                frontier.append(dep)
    return dependents


def _collect_visible_traits(
    modules: Mapping[str, type_link_old.ModuleDef],
    module_id: str,
) -> Dict[str, Tuple[str, type_link_old.TraitDef]]:
    """Collect visible trait definitions from module_id and its transitive closure."""
    closure = _transitive_imports(modules, module_id)
    visible: Dict[str, Tuple[str, type_link_old.TraitDef]] = {}
    for mid in closure:
        for trait in modules[mid].traits:
            if trait.name in visible:
                prev_mod, _ = visible[trait.name]
                if prev_mod == mid or mid == module_id:
                    raise type_link_old.TraitCoherenceError(
                        message=f"Duplicate trait '{trait.name}' in module '{module_id}'",
                        module_id=module_id,
                        trait_name=trait.name,
                    )
            visible[trait.name] = (mid, trait)
    return visible


def _verify_supertrait_dag(
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
    module_id: str,
) -> None:
    """Verify that all visible traits have known supertraits forming a strict DAG."""
    for trait_name in sorted(visible_traits.keys()):
        _, trait = visible_traits[trait_name]
        for st in trait.supertraits:
            if st not in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    message=f"Trait '{trait_name}' references unknown supertrait '{st}'",
                    module_id=module_id,
                    trait_name=trait_name,
                )

    color: Dict[str, int] = {}

    def visit(tname: str) -> None:
        st_color = color.get(tname, 0)
        if st_color == 2:
            return
        if st_color == 1:
            raise type_link_old.TraitCoherenceError(
                message=f"Supertrait cycle involving '{tname}' in module '{module_id}'",
                module_id=module_id,
                trait_name=tname,
            )
        color[tname] = 1
        _, tdef = visible_traits[tname]
        for st in sorted(tdef.supertraits):
            visit(st)
        color[tname] = 2

    for trait_name in sorted(visible_traits.keys()):
        visit(trait_name)


def _collect_visible_impls(
    modules: Mapping[str, type_link_old.ModuleDef],
    module_id: str,
) -> List[Tuple[str, type_link_old.TraitImpl]]:
    """Collect all trait implementations across module_id's transitive import closure."""
    closure = _transitive_imports(modules, module_id)
    impls: List[Tuple[str, type_link_old.TraitImpl]] = []
    for mid in closure:
        for impl in modules[mid].impls:
            impls.append((mid, impl))
    return impls


def _validate_trait_type_term(
    term: type_link_old.TypeTerm,
    module_id: str,
    trait_name: str,
) -> None:
    """Reject duplicate record field names inside trait method signatures or impl heads."""
    if isinstance(term, type_link_old.TCon):
        for arg in term.args:
            _validate_trait_type_term(arg, module_id, trait_name)
    elif isinstance(term, type_link_old.TFun):
        _validate_trait_type_term(term.param, module_id, trait_name)
        _validate_trait_type_term(term.ret, module_id, trait_name)
    elif isinstance(term, type_link_old.TRecord):
        seen: Set[str] = set()
        for fname, ftype in term.fields:
            if fname in seen:
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate record field '{fname}' in trait '{trait_name}' in module '{module_id}'",
                    module_id=module_id,
                    trait_name=trait_name,
                )
            seen.add(fname)
            _validate_trait_type_term(ftype, module_id, trait_name)


def _entails_under_bounds(
    required: type_link_old.TraitConstraint,
    assumed_bounds: Sequence[type_link_old.TraitConstraint],
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]],
    module_id: str,
    depth: int = 0,
) -> bool:
    """Check whether required is entailed by assumed_bounds or visible TraitImpls."""
    if depth > 32:
        return False
    for b in assumed_bounds:
        if b.target == required.target:
            if b.trait_name == required.trait_name:
                return True
            if b.trait_name in visible_traits and required.trait_name in _supertrait_ancestors(b.trait_name, visible_traits):
                return True
    for _, impl in visible_impls:
        if impl.trait_name != required.trait_name:
            continue
        theta = _match_pattern(impl.head, required.target, {})
        if theta is not None:
            if all(
                _entails_under_bounds(
                    type_link_old.TraitConstraint(sb.trait_name, _apply_subst(theta, sb.target)),
                    assumed_bounds,
                    visible_traits,
                    visible_impls,
                    module_id,
                    depth + 1,
                )
                for sb in impl.bounds
            ):
                return True
    return False


def _verify_module_coherence(
    modules: Mapping[str, type_link_old.ModuleDef],
    module_id: str,
) -> Tuple[Dict[str, Tuple[str, type_link_old.TraitDef]], List[Tuple[str, type_link_old.TraitImpl]]]:
    """Verify trait definitions, associated types, orphan rules, overlap, and bounded entailment."""
    mod = modules[module_id]
    visible_traits = _collect_visible_traits(modules, module_id)
    _verify_supertrait_dag(visible_traits, module_id)

    for tdef in mod.traits:
        seen_assoc: Set[str] = set()
        for aname in tdef.assoc_types:
            if aname in seen_assoc:
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate associated type '{aname}' on trait '{tdef.name}'",
                    module_id=module_id,
                    trait_name=tdef.name,
                )
            seen_assoc.add(aname)
        seen_methods: Set[str] = set()
        for msig in tdef.methods:
            if msig.name in seen_methods:
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate method '{msig.name}' on trait '{tdef.name}'",
                    module_id=module_id,
                    trait_name=tdef.name,
                )
            seen_methods.add(msig.name)
            for pty in msig.params:
                _validate_trait_type_term(pty, module_id, tdef.name)
            _validate_trait_type_term(msig.ret, module_id, tdef.name)

    local_trait_names = {t.name for t in mod.traits}
    local_type_names = set(mod.type_decls)

    for impl in mod.impls:
        _validate_trait_type_term(impl.head, module_id, impl.trait_name)
        if impl.trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Impl for unknown trait '{impl.trait_name}' in module '{module_id}'",
                module_id=module_id,
                trait_name=impl.trait_name,
            )
        head_is_local_con = isinstance(impl.head, type_link_old.TCon) and impl.head.name in local_type_names
        if impl.trait_name not in local_trait_names and not head_is_local_con:
            raise type_link_old.TraitCoherenceError(
                message=f"Orphan impl for foreign trait '{impl.trait_name}' in module '{module_id}'",
                module_id=module_id,
                trait_name=impl.trait_name,
            )
        head_ftv = _ftv_term(impl.head)
        for bound in impl.bounds:
            if bound.trait_name not in visible_traits:
                raise type_link_old.TraitCoherenceError(
                    message=f"Unknown bound trait '{bound.trait_name}' in impl for '{impl.trait_name}'",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
            _validate_trait_type_term(bound.target, module_id, impl.trait_name)
            if not (_ftv_term(bound.target) <= head_ftv):
                raise type_link_old.TraitCoherenceError(
                    message=f"Unconstrained bound variable in impl for '{impl.trait_name}'",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
        _, tdef = visible_traits[impl.trait_name]
        seen_bindings: Set[str] = set()
        for bname, btype in impl.assoc_bindings:
            if bname in seen_bindings:
                raise type_link_old.TraitCoherenceError(
                    message=f"Duplicate associated type binding '{bname}' in impl for '{impl.trait_name}'",
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )
            seen_bindings.add(bname)
            _validate_trait_type_term(btype, module_id, impl.trait_name)
        if seen_bindings != set(tdef.assoc_types):
            raise type_link_old.TraitCoherenceError(
                message=f"Associated type bindings mismatch in impl for '{impl.trait_name}'",
                module_id=module_id,
                trait_name=impl.trait_name,
            )

    visible_impls = _collect_visible_impls(modules, module_id)
    by_trait: Dict[str, List[Tuple[str, type_link_old.TraitImpl]]] = {}
    for owner_id, impl in visible_impls:
        by_trait.setdefault(impl.trait_name, []).append((owner_id, impl))

    for trait_name in sorted(by_trait.keys()):
        group = by_trait[trait_name]
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                _, impl_i = group[i]
                _, impl_j = group[j]
                head_i = _freshen_term(impl_i.head, f"L{i}")
                head_j = _freshen_term(impl_j.head, f"R{j}")
                if _unify_or_none(head_i, head_j, {}) is not None:
                    raise type_link_old.TraitCoherenceError(
                        message=f"Overlapping impls for trait '{trait_name}' in module '{module_id}'",
                        module_id=module_id,
                        trait_name=trait_name,
                    )

    for impl in mod.impls:
        _, tdef = visible_traits[impl.trait_name]
        for super_name in tdef.supertraits:
            super_group = by_trait.get(super_name, [])
            entailed = False
            for _, super_impl in super_group:
                theta = _match_pattern(super_impl.head, impl.head, {})
                if theta is not None:
                    if all(
                        _entails_under_bounds(
                            type_link_old.TraitConstraint(sb.trait_name, _apply_subst(theta, sb.target)),
                            impl.bounds,
                            visible_traits,
                            visible_impls,
                            module_id,
                        )
                        for sb in super_impl.bounds
                    ):
                        entailed = True
                        break
            if not entailed:
                raise type_link_old.TraitCoherenceError(
                    message=(
                        f"Impl for '{impl.trait_name}' in module '{module_id}' "
                        f"lacks entailed supertrait impl '{super_name}'"
                    ),
                    module_id=module_id,
                    trait_name=impl.trait_name,
                )

    return visible_traits, visible_impls


def _lookup_binding(
    name: str,
    local_env: Mapping[str, type_link_old.Scheme],
    mod: type_link_old.ModuleDef,
    snapshots: Mapping[str, _CertifiedSnapshot],
    binding_name: str,
) -> type_link_old.Scheme:
    """Resolve a variable reference from local scope or direct imports."""
    if name in local_env:
        return local_env[name]
    if "." in name:
        imp_mod, imp_bind = name.split(".", 1)
        if imp_mod in mod.imports and imp_mod in snapshots:
            snap = snapshots[imp_mod]
            if imp_bind in snap.schemes:
                return snap.schemes[imp_bind]
    else:
        for imp_mod in mod.imports:
            snap = snapshots.get(imp_mod)
            if snap is not None and name in snap.schemes:
                return snap.schemes[name]
    raise type_link_old.TypeCheckError(
        message=f"Unbound variable '{name}' in module '{mod.module_id}' binding '{binding_name}'",
        module_id=mod.module_id,
        binding_name=binding_name,
    )


def _resolve_trait_call_impl(
    trait_name: str,
    recv_type: type_link_old.TypeTerm,
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]],
    module_id: str,
) -> Tuple[type_link_old.TraitImpl, type_link_old.TypeTerm]:
    """Find the unique visible trait impl whose freshened head unifies with recv_type."""
    matches: List[Tuple[type_link_old.TraitImpl, type_link_old.TypeTerm]] = []
    for idx, (_, impl) in enumerate(visible_impls):
        if impl.trait_name != trait_name:
            continue
        fresh_head = _freshen_term(impl.head, f"T{idx}")
        if _unify_or_none(recv_type, fresh_head, {}) is not None:
            matches.append((impl, fresh_head))
    if len(matches) != 1:
        raise type_link_old.TraitCoherenceError(
            message=f"Cannot uniquely resolve trait '{trait_name}' in module '{module_id}'",
            module_id=module_id,
            trait_name=trait_name,
        )
    return matches[0]


def _expr_free_vars(expr: type_link_old.Expr, bound: Set[str]) -> Set[str]:
    """Return all free unqualified variable references in expr."""
    if isinstance(expr, type_link_old.Var):
        if "." not in expr.name and expr.name not in bound:
            return {expr.name}
        return set()
    if isinstance(expr, type_link_old.Lit):
        return set()
    if isinstance(expr, type_link_old.Lam):
        return _expr_free_vars(expr.body, bound | {expr.param})
    if isinstance(expr, type_link_old.App):
        return _expr_free_vars(expr.func, bound) | _expr_free_vars(expr.arg, bound)
    if isinstance(expr, type_link_old.Let):
        return _expr_free_vars(expr.value, bound) | _expr_free_vars(expr.body, bound | {expr.name})
    if isinstance(expr, type_link_old.Record):
        out: Set[str] = set()
        for _, fexpr in expr.fields:
            out.update(_expr_free_vars(fexpr, bound))
        return out
    if isinstance(expr, type_link_old.FieldAccess):
        return _expr_free_vars(expr.target, bound)
    if isinstance(expr, type_link_old.TraitMethodCall):
        out_tmc = _expr_free_vars(expr.receiver, bound)
        for a in expr.args:
            out_tmc.update(_expr_free_vars(a, bound))
        return out_tmc
    return set()


def _binding_sccs(bindings: Sequence[type_link_old.BindingDef]) -> List[List[type_link_old.BindingDef]]:
    """Partition module bindings into dependency-first Tarjan SCCs."""
    by_name: Dict[str, type_link_old.BindingDef] = {}
    for b in bindings:
        by_name[b.name] = b
    names = [b.name for b in bindings]
    deps: Dict[str, List[str]] = {
        b.name: sorted(v for v in _expr_free_vars(b.expr, set()) if v in by_name)
        for b in bindings
    }

    index_counter = 0
    indices: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    on_stack: Set[str] = set()
    stack: List[str] = []
    sccs: List[List[type_link_old.BindingDef]] = []

    def strongconnect(node: str) -> None:
        nonlocal index_counter
        indices[node] = index_counter
        lowlink[node] = index_counter
        index_counter += 1
        stack.append(node)
        on_stack.add(node)

        for dep in deps[node]:
            if dep not in indices:
                strongconnect(dep)
                lowlink[node] = min(lowlink[node], lowlink[dep])
            elif dep in on_stack:
                lowlink[node] = min(lowlink[node], indices[dep])

        if lowlink[node] == indices[node]:
            comp: List[type_link_old.BindingDef] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(by_name[w])
                if w == node:
                    break
            sccs.append(comp)

    for name in names:
        if name not in indices:
            strongconnect(name)
    return sccs


def _infer_expr(
    expr: type_link_old.Expr,
    local_env: Mapping[str, type_link_old.Scheme],
    subst: Dict[str, type_link_old.TypeTerm],
    supply: _FreshVarSupply,
    mod: type_link_old.ModuleDef,
    snapshots: Mapping[str, _CertifiedSnapshot],
    visible_traits: Mapping[str, Tuple[str, type_link_old.TraitDef]],
    visible_impls: Sequence[Tuple[str, type_link_old.TraitImpl]],
    binding_name: str,
) -> Tuple[type_link_old.TypeTerm, Dict[str, type_link_old.TypeTerm], Tuple[type_link_old.TraitConstraint, ...]]:
    """Infer the monomorphic type and emitted trait constraints of expr."""
    if isinstance(expr, type_link_old.Var):
        scheme = _lookup_binding(expr.name, local_env, mod, snapshots, binding_name)
        inst_ty, inst_constraints = _instantiate(scheme, supply)
        return inst_ty, subst, inst_constraints

    if isinstance(expr, type_link_old.Lit):
        if expr.kind not in _BUILTIN_LITERAL_KINDS:
            raise type_link_old.TypeCheckError(
                message=f"Unsupported literal kind '{expr.kind}' in module '{mod.module_id}'",
                module_id=mod.module_id,
                binding_name=binding_name,
            )
        return type_link_old.TCon(name=expr.kind, args=()), subst, ()

    if isinstance(expr, type_link_old.Lam):
        param_tv = supply.next_var()
        extended_env = {**local_env, expr.param: type_link_old.Scheme(quantified=(), body=param_tv)}
        body_ty, next_subst, body_cs = _infer_expr(
            expr.body,
            extended_env,
            subst,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        return type_link_old.TFun(param=_apply_subst(next_subst, param_tv), ret=body_ty), next_subst, body_cs

    if isinstance(expr, type_link_old.App):
        func_ty, s1, c1 = _infer_expr(
            expr.func,
            local_env,
            subst,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        arg_ty, s2, c2 = _infer_expr(
            expr.arg,
            local_env,
            s1,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        ret_tv = supply.next_var()
        s3 = _unify(
            func_ty,
            type_link_old.TFun(param=arg_ty, ret=ret_tv),
            s2,
            mod.module_id,
            binding_name,
            visible_impls,
        )
        return _apply_subst(s3, ret_tv), s3, c1 + c2

    if isinstance(expr, type_link_old.Let):
        val_ty, s1, c1 = _infer_expr(
            expr.value,
            local_env,
            subst,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        gen_scheme, floating_cs = _generalize_qualified(
            local_env,
            s1,
            val_ty,
            c1,
            _is_syntactic_value(expr.value),
            visible_traits,
            visible_impls,
            mod.module_id,
        )
        extended_env = {**local_env, expr.name: gen_scheme}
        body_ty, s2, c2 = _infer_expr(
            expr.body,
            extended_env,
            s1,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        return body_ty, s2, floating_cs + c2

    if isinstance(expr, type_link_old.Record):
        seen_fields: Set[str] = set()
        inferred_fields: List[Tuple[str, type_link_old.TypeTerm]] = []
        cur_subst = subst
        all_cs: List[type_link_old.TraitConstraint] = []
        for fname, fexpr in expr.fields:
            if fname in seen_fields:
                raise type_link_old.TypeCheckError(
                    message=f"Duplicate record field '{fname}' in module '{mod.module_id}'",
                    module_id=mod.module_id,
                    binding_name=binding_name,
                )
            seen_fields.add(fname)
            fty, cur_subst, fcs = _infer_expr(
                fexpr,
                local_env,
                cur_subst,
                supply,
                mod,
                snapshots,
                visible_traits,
                visible_impls,
                binding_name,
            )
            inferred_fields.append((fname, fty))
            all_cs.extend(fcs)
        return type_link_old.TRecord(fields=tuple(inferred_fields)), cur_subst, tuple(all_cs)

    if isinstance(expr, type_link_old.FieldAccess):
        target_ty, s1, c1 = _infer_expr(
            expr.target,
            local_env,
            subst,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        resolved = _normalize_proj(_apply_subst(s1, target_ty), s1, visible_impls)
        if not isinstance(resolved, type_link_old.TRecord):
            raise type_link_old.TypeCheckError(
                message=f"Field access '{expr.field_name}' on non-record type in module '{mod.module_id}'",
                module_id=mod.module_id,
                binding_name=binding_name,
            )
        field_map = dict(resolved.fields)
        if expr.field_name not in field_map:
            raise type_link_old.TypeCheckError(
                message=f"Missing record field '{expr.field_name}' in module '{mod.module_id}'",
                module_id=mod.module_id,
                binding_name=binding_name,
            )
        return field_map[expr.field_name], s1, c1

    if isinstance(expr, type_link_old.TraitMethodCall):
        if expr.trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Unknown trait '{expr.trait_name}' in module '{mod.module_id}'",
                module_id=mod.module_id,
                trait_name=expr.trait_name,
            )
        _, tdef = visible_traits[expr.trait_name]
        method_sig: Optional[type_link_old.MethodSig] = None
        for sig in tdef.methods:
            if sig.name == expr.method_name:
                method_sig = sig
                break
        if method_sig is None:
            raise type_link_old.TraitCoherenceError(
                message=f"Unknown method '{expr.method_name}' on trait '{expr.trait_name}'",
                module_id=mod.module_id,
                trait_name=expr.trait_name,
            )
        if len(expr.args) != len(method_sig.params):
            raise type_link_old.TypeCheckError(
                message=f"Arity mismatch calling '{expr.trait_name}.{expr.method_name}'",
                module_id=mod.module_id,
                binding_name=binding_name,
            )
        recv_ty, cur_subst, c_recv = _infer_expr(
            expr.receiver,
            local_env,
            subst,
            supply,
            mod,
            snapshots,
            visible_traits,
            visible_impls,
            binding_name,
        )
        arg_types: List[type_link_old.TypeTerm] = []
        all_cs: List[type_link_old.TraitConstraint] = list(c_recv)
        for arg_expr in expr.args:
            aty, cur_subst, acs = _infer_expr(
                arg_expr,
                local_env,
                cur_subst,
                supply,
                mod,
                snapshots,
                visible_traits,
                visible_impls,
                binding_name,
            )
            arg_types.append(aty)
            all_cs.extend(acs)

        resolved_recv = _normalize_proj(_apply_subst(cur_subst, recv_ty), cur_subst, visible_impls)
        param_map = {tdef.type_param: resolved_recv}
        for arg_ty, expected_param in zip(arg_types, method_sig.params):
            inst_param = _apply_subst(param_map, expected_param)
            cur_subst = _unify(arg_ty, inst_param, cur_subst, mod.module_id, binding_name, visible_impls)
        final_recv = _normalize_proj(_apply_subst(cur_subst, resolved_recv), cur_subst, visible_impls)
        all_cs.append(type_link_old.TraitConstraint(expr.trait_name, final_recv))
        inst_ret = _apply_subst({tdef.type_param: final_recv}, method_sig.ret)
        return _normalize_proj(_apply_subst(cur_subst, inst_ret), cur_subst, visible_impls), cur_subst, tuple(all_cs)

    raise type_link_old.TypeCheckError(
        message=f"Unsupported expression node in module '{mod.module_id}'",
        module_id=mod.module_id,
        binding_name=binding_name,
    )


def _normalize_impl_digest_entry(
    impl: type_link_old.TraitImpl,
) -> Tuple[str, type_link_old.TypeTerm, Tuple[type_link_old.TraitConstraint, ...], Tuple[Tuple[str, type_link_old.TypeTerm], ...]]:
    """Alpha-normalize a TraitImpl's head, bounds, and associated bindings for digesting."""
    canon_head = _canonicalize_term_fields(impl.head)
    ordered_vars: List[str] = []
    seen_vars: Set[str] = set()
    _ftv_ordered(canon_head, seen_vars, ordered_vars)
    renaming: Dict[str, type_link_old.TypeTerm] = {
        old: type_link_old.TVar(f"t{idx}") for idx, old in enumerate(ordered_vars)
    }
    norm_head = _apply_subst(renaming, canon_head)
    norm_bounds = tuple(
        sorted(
            (
                type_link_old.TraitConstraint(b.trait_name, _apply_subst(renaming, _canonicalize_term_fields(b.target)))
                for b in impl.bounds
            ),
            key=lambda b: (b.trait_name, repr(b.target)),
        )
    )
    norm_assocs = tuple(
        sorted(
            (
                (k, _apply_subst(renaming, _canonicalize_term_fields(v)))
                for k, v in impl.assoc_bindings
            ),
            key=lambda item: item[0],
        )
    )
    return (impl.trait_name, norm_head, norm_bounds, norm_assocs)


def _check_single_module(
    modules: Mapping[str, type_link_old.ModuleDef],
    snapshots: Mapping[str, _CertifiedSnapshot],
    module_id: str,
) -> _CertifiedSnapshot:
    """Verify trait coherence and infer normalized principal schemes for one module."""
    mod = modules[module_id]
    visible_traits, visible_impls = _verify_module_coherence(modules, module_id)

    seen_names: Set[str] = set()
    for bdef in mod.bindings:
        if bdef.name in seen_names:
            raise type_link_old.TypeCheckError(
                message=f"Duplicate binding '{bdef.name}' in module '{module_id}'",
                module_id=module_id,
                binding_name=bdef.name,
            )
        seen_names.add(bdef.name)

    module_env: Dict[str, type_link_old.Scheme] = {}
    exported_schemes: Dict[str, type_link_old.Scheme] = {}
    supply = _FreshVarSupply()

    for scc in _binding_sccs(mod.bindings):
        scc_tvs: Dict[str, type_link_old.TVar] = {b.name: supply.next_var() for b in scc}
        scc_env = {**module_env}
        for bname, tv in scc_tvs.items():
            scc_env[bname] = type_link_old.Scheme(quantified=(), body=tv, constraints=())

        cur_subst: Dict[str, type_link_old.TypeTerm] = {}
        scc_cs: List[type_link_old.TraitConstraint] = []
        for bdef in scc:
            inferred_ty, cur_subst, bcs = _infer_expr(
                bdef.expr,
                scc_env,
                cur_subst,
                supply,
                mod,
                snapshots,
                visible_traits,
                visible_impls,
                bdef.name,
            )
            cur_subst = _unify(scc_tvs[bdef.name], inferred_ty, cur_subst, module_id, bdef.name, visible_impls)
            scc_cs.extend(bcs)

        for bdef in scc:
            allow_gen = _is_syntactic_value(bdef.expr)
            raw_ty = _apply_subst(cur_subst, scc_tvs[bdef.name])
            principal, floating = _generalize_qualified(
                module_env,
                cur_subst,
                raw_ty,
                scc_cs,
                allow_gen,
                visible_traits,
                visible_impls,
                module_id,
            )
            if not allow_gen and _ftv_term(principal.body):
                raise type_link_old.TypeCheckError(
                    message=f"Value restriction: expansive binding '{bdef.name}' in '{module_id}' has unresolved type variable",
                    module_id=module_id,
                    binding_name=bdef.name,
                )
            if floating:
                raise type_link_old.TraitCoherenceError(
                    message=f"Unresolved trait constraint '{floating[0].trait_name}' in '{module_id}.{bdef.name}'",
                    module_id=module_id,
                    trait_name=floating[0].trait_name,
                )
            normalized = _normalize_scheme(principal)
            module_env[bdef.name] = normalized
            exported_schemes[bdef.name] = normalized

    digest = _ExportedDigest(
        bindings=tuple((name, exported_schemes[name]) for name in sorted(exported_schemes.keys())),
        type_decls=tuple(sorted(mod.type_decls)),
        traits=tuple(_normalize_trait_def(t) for t in sorted(mod.traits, key=lambda td: td.name)),
        impls=tuple(
            sorted(
                (_normalize_impl_digest_entry(impl) for impl in mod.impls),
                key=lambda item: (item[0], repr(item[1])),
            )
        ),
    )
    return _CertifiedSnapshot(schemes=exported_schemes, digest=digest)


def _run_incremental_check(staged: _WorkspaceState) -> type_link_old.WorkspaceReport:
    """Execute dependency-first incremental checking with early-cutoff over staged state."""
    topo_order = _validate_module_graph(staged.modules)
    digest_changed: Set[str] = set()
    impls_changed: Set[str] = set()
    checked_modules: List[str] = []
    skipped_modules: List[str] = []

    for mod_id in topo_order:
        mod = staged.modules[mod_id]
        was_checked = staged.checked.get(mod_id, False)
        is_own_dirty = mod_id in staged.own_dirty
        upstream_changed = any(imp in digest_changed for imp in mod.imports)
        transitive_impls_changed = any(
            tid in impls_changed
            for tid in _transitive_imports(staged.modules, mod_id)
            if tid != mod_id
        )
        has_snapshot = mod_id in staged.snapshots

        needs_recheck = is_own_dirty or upstream_changed or transitive_impls_changed or not has_snapshot
        if not needs_recheck:
            if not was_checked:
                staged.checked[mod_id] = True
            staged.own_dirty.discard(mod_id)
            skipped_modules.append(mod_id)
            continue

        prior_snapshot = staged.snapshots.get(mod_id)
        new_snapshot = _check_single_module(staged.modules, staged.snapshots, mod_id)
        staged.snapshots[mod_id] = new_snapshot
        staged.checked[mod_id] = True
        staged.own_dirty.discard(mod_id)
        staged.recheck_counts[mod_id] = staged.recheck_counts.get(mod_id, 0) + 1
        checked_modules.append(mod_id)

        if prior_snapshot is None or prior_snapshot.digest != new_snapshot.digest:
            digest_changed.add(mod_id)
        if prior_snapshot is None or prior_snapshot.digest.impls != new_snapshot.digest.impls or prior_snapshot.digest.traits != new_snapshot.digest.traits:
            impls_changed.add(mod_id)

    total_bindings = sum(len(staged.snapshots[mid].schemes) for mid in topo_order)
    return type_link_old.WorkspaceReport(
        checked_modules=tuple(checked_modules),
        skipped_modules=tuple(skipped_modules),
        total_bindings=total_bindings,
    )


@singleton
class TypeLinkerImpl(type_link_old.TypeLinker):
    """In-memory incremental Hindley-Milner type checker, trait coherence verifier, and module linker."""

    tier = "system"

    def __init__(self) -> None:
        self._state = _WorkspaceState(
            modules={},
            checked={},
            own_dirty=set(),
            recheck_counts={},
            snapshots={},
        )

    def register_module(self, module: type_link_old.ModuleDef) -> None:
        mod_id = module.module_id
        if mod_id in self._state.modules:
            raise type_link_old.DuplicateModuleError(
                message=f"Module '{mod_id}' is already registered",
                module_id=mod_id,
            )
        for imp in module.imports:
            if imp == mod_id:
                raise type_link_old.ModuleDependencyCycleError(
                    message=f"Module '{mod_id}' cannot import itself",
                    cycle=(mod_id, mod_id),
                )
            if imp not in self._state.modules:
                raise type_link_old.MissingImportError(
                    message=f"Module '{mod_id}' imports unknown module '{imp}'",
                    module_id=mod_id,
                    missing_import=imp,
                )
        self._state.modules[mod_id] = module
        self._state.checked[mod_id] = False
        self._state.own_dirty.add(mod_id)
        self._state.recheck_counts.setdefault(mod_id, 0)

    def update_module(self, module: type_link_old.ModuleDef) -> None:
        mod_id = module.module_id
        if mod_id not in self._state.modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module '{mod_id}'",
                module_id=mod_id,
            )
        staged = _clone_state(self._state)
        staged.modules[mod_id] = module
        _validate_module_graph(staged.modules)

        staged.checked[mod_id] = False
        staged.own_dirty.add(mod_id)
        for dep_id in _transitive_dependents(staged.modules, mod_id):
            staged.checked[dep_id] = False
        self._state = staged

    def remove_module(self, module_id: str) -> None:
        if module_id not in self._state.modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        for other_id in sorted(self._state.modules.keys()):
            if other_id != module_id and module_id in self._state.modules[other_id].imports:
                raise type_link_old.MissingImportError(
                    message=f"Cannot remove '{module_id}' while imported by '{other_id}'",
                    module_id=other_id,
                    missing_import=module_id,
                )
        self._state.modules.pop(module_id)
        self._state.checked.pop(module_id, None)
        self._state.own_dirty.discard(module_id)
        self._state.recheck_counts.pop(module_id, None)
        self._state.snapshots.pop(module_id, None)

    def apply_workspace_batch(
        self,
        upserts: Sequence[type_link_old.ModuleDef],
        removals: Sequence[str] = (),
    ) -> type_link_old.WorkspaceReport:
        staged = _clone_state(self._state)

        for rem_id in removals:
            if rem_id not in staged.modules:
                raise type_link_old.UnknownModuleError(
                    message=f"Unknown module '{rem_id}' in batch removal",
                    module_id=rem_id,
                )
            staged.modules.pop(rem_id)
            staged.checked.pop(rem_id, None)
            staged.own_dirty.discard(rem_id)
            staged.recheck_counts.pop(rem_id, None)
            staged.snapshots.pop(rem_id, None)

        for mod in upserts:
            mid = mod.module_id
            staged.modules[mid] = mod
            staged.checked[mid] = False
            staged.own_dirty.add(mid)
            staged.recheck_counts.setdefault(mid, 0)

        for mod in upserts:
            for dep_id in _transitive_dependents(staged.modules, mod.module_id):
                if dep_id in staged.checked:
                    staged.checked[dep_id] = False

        report = _run_incremental_check(staged)
        self._state = staged
        return report

    def check_workspace(self) -> type_link_old.WorkspaceReport:
        staged = _clone_state(self._state)
        report = _run_incremental_check(staged)
        self._state = staged
        return report

    def query_binding_type(self, module_id: str, binding_name: str) -> type_link_old.Scheme:
        if module_id not in self._state.modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        if not self._state.checked.get(module_id, False) or module_id not in self._state.snapshots:
            raise type_link_old.TypeCheckError(
                message=f"Module '{module_id}' is not checked",
                module_id=module_id,
                binding_name=binding_name,
            )
        snap = self._state.snapshots[module_id]
        if binding_name not in snap.schemes:
            raise type_link_old.TypeCheckError(
                message=f"Binding '{binding_name}' not found in module '{module_id}'",
                module_id=module_id,
                binding_name=binding_name,
            )
        return snap.schemes[binding_name]

    def resolve_trait_impl(
        self,
        module_id: str,
        trait_name: str,
        target_type: type_link_old.TypeTerm,
    ) -> type_link_old.TraitImpl:
        if module_id not in self._state.modules:
            raise type_link_old.UnknownModuleError(
                message=f"Unknown module '{module_id}'",
                module_id=module_id,
            )
        visible_traits = _collect_visible_traits(self._state.modules, module_id)
        if trait_name not in visible_traits:
            raise type_link_old.TraitCoherenceError(
                message=f"Trait '{trait_name}' is not visible in module '{module_id}'",
                module_id=module_id,
                trait_name=trait_name,
            )
        visible_impls = _collect_visible_impls(self._state.modules, module_id)
        matched_impl, _ = _resolve_trait_call_impl(
            trait_name,
            target_type,
            visible_impls,
            module_id,
        )
        return matched_impl

    def module_ids(self) -> Collection[str]:
        return tuple(sorted(self._state.modules.keys()))

    def get_module(self, module_id: str) -> type_link_old.ModuleDef:
        return self._state.modules[module_id]

    def is_module_checked(self, module_id: str) -> bool:
        return self._state.checked.get(module_id, False)

    def recheck_count(self, module_id: str) -> int:
        return self._state.recheck_counts.get(module_id, 0)
