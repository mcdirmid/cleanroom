# Ultra-High-Level Specification Language & Joint Alignment Revamp (`spec_revamp.md`)

**Status:** Proposed Architecture & Design Specification  
**Supersedes / Revises:** [high_level_spec_format.md](file:///Users/seanmcdirmid/projects/cleanroom/design-docs/high_level_spec_format.md), [low_level_spec_format.md](file:///Users/seanmcdirmid/projects/cleanroom/design-docs/low_level_spec_format.md), and [planning_format.md](file:///Users/seanmcdirmid/projects/cleanroom/design-docs/planning_format.md) (target pipeline evolution)

---

## 1. Motivation & Core Shift

In the current pipeline ([high_level_spec_format.md](file:///Users/seanmcdirmid/projects/cleanroom/design-docs/high_level_spec_format.md)), High-Level Specifications (HLS) avoid Python syntax, yet still encode **API-level decisions**: discrete operations, parameter lists, return shapes, module-level facades, and internal collaborator delegations. This creates three problems:

1. **Premature API Lock-In**: Interface specs bake in operation boundaries and collaborator wiring before we know how callers and sibling interfaces will actually interact.
2. **Prose-Level Pseudo-Code**: Describing discrete operations in prose drifts toward imperative recipes ("first check X, then call Y, then return Z") rather than declarative intent.
3. **Flat Decomposition**: Implementation components cannot cleanly decompose into internal sub-interfaces and sub-implementations without leaking those internal boundaries into top-level `parts/` or parent interfaces.

This document defines a **revamped specification architecture** built on four pillars:

1. **HLS as an Ultra-High-Level Declarative Natural-Language Programming Language**: Strictly sectional, concise, and **completely free of discrete operations or API concerns**.
2. **Hierarchical Implementation Decomposition**: An implementation component can recursively decompose into internal interface and implementation sub-components.
3. **Joint (Co-Aligned) HLS $\to$ LLS Synthesis**: Because HLS omits all API concerns, related components are aligned **together** rather than in isolation to synthesize mutually compatible APIs.
4. **Two-Tier Grounding & LLS Revamp**: HLS checks coarse responsibility ("does this collaborator's bill of sale cover that capability?"), while a revamped LLS layer enforces concrete API synthesis, grounding, and contract verification.

---

## 2. The Ultra-High-Level Specification Language (`high/*.md`)

The revamped HLS is a **constrained natural-language programming language**. Every document uses a fixed, minimal sectional grammar designed to express *what* a component is for, *what* activities it supports, *what* constraints govern it, and *who* it shares concepts with—while making it structurally awkward or invalid to write procedural pseudo-code or discrete API signatures.

### 2.1 Expressive Constraints (What HLS Forbids)

To preserve declarative clarity and prevent API leakage, HLS prose is governed by strict negative rules:

- **No Discrete Operations or Signatures**: Never name methods, callable functions, endpoints, parameter lists, or return types (e.g., no *"exposes a `record_change` operation taking a `delta` and `why`"*). Express supported *activities* instead (e.g., *"supports recording structured change history on submitted files"*).
- **No Procedural Control Flow**: Ban imperative sequencing (`first`, `then`, `next`, `finally`, `loop over`, `if X fails, fall back to Y` as a recipe). State **invariants** and **behavioral constraints** declaratively.
- **No Internal Collaborator Leakage in Interfaces**: An interface component must never name implementation strategies or internal sub-components.

### 2.2 Interface Components (`<name>.md`)

An interface component defines a **Bill of Sale** and **Use Cases** for a domain boundary.

#### Canonical Structure

```markdown
# <name> interface component

imports: <comma-separated interface components>

## Bill of Sale
[Concise, declarative statement of why this component exists, what responsibility it owns, and what is explicitly out of scope.]

## Use Cases
[Flat bulleted list of functional activities this component supports for its callers, without spelling out discrete operations or API shapes.]

## Concepts and Constraints
[Domain concepts/data owned by this component, semantic ties to imported concepts, and declarative invariants/constraints on what the component can do and how it must be used.]
```

#### Semantic Basis for `imports:`

Interfaces still declare `imports:`, but **every import must have an explicit semantic basis** rather than acting as an arbitrary dependency edge:

- **Concept Ownership / Shared Data**: If an interface refers to a domain concept defined elsewhere (e.g., a *tool*, *file alias*, or *graph node*), it imports the interface that defines that concept so both sides share the same ontological meaning.
- **Activity Compatibility**: If a use case inherently operates over concepts owned by another interface (e.g., a *session coordinator* tracking *graph nodes*), importing that interface anchors the shared vocabulary.
- **Lintable Rule**: An unused import (no concept or constraint in the spec relies on the imported interface's concepts) is a specification defect; conversely, referring to a foreign domain concept without importing its defining interface is an ungrounded reference.

### 2.3 Implementation Components (`<name>_impl.md`)

An implementation component specifies **how** one or more interfaces are realized—in terms of collaborators, external knowledge, and optional internal hierarchy—still without writing procedural code.

#### Canonical Structure

```markdown
# <name>_impl implementation component

implements: <comma-separated interface components>
uses: <comma-separated interface and _ext components>

## Realization Strategy
[Concise declarative overview of how the implemented interfaces are realized using the declared collaborators and external boundaries.]

## Decomposition (optional)
[If this implementation is further broken down, declares its internal sub-interface and sub-implementation components and how responsibilities partition across them.]

## Constraints and Grounding Notes
[Implementation-level invariants, lifecycle/state custody constraints, and coarse responsibility mapping to `uses:` components.]
```

- **Special Knowledge via `_ext`**: Any specialized algorithm (e.g., topological sorting, diff rebasing, SHA-256 hashing) or foreign API/format access (e.g., filesystem, JSON, HTML/hash comment syntax) must enter through an `_ext` component listed in `uses:`.
- **No Direct `_impl` Imports Across Peers**: Implementation components never depend on another peer's `_impl` directly; they depend on interfaces and `_ext` components.

### 2.4 External Boundary Components (`<name>_ext.md`)

External components remain the home for non-derivable knowledge:

- **Foreign APIs & Formats**: OS interfaces, serialization schemas, third-party SDKs.
- **Computational Procedures**: Algorithms whose exact tie-breaking, ordering, or edge-case behavior cannot be left to LLM guesswork.

Structure stays focused on `## Purpose` (why the boundary exists) and `## Provided Knowledge` (the formats, foreign capabilities, or algorithmic rules supplied).

### 2.5 Hierarchical Decomposition

A key addition in this revamp is **first-class hierarchy inside implementation components**:

- An implementation component (`<parent>_impl.md`) may declare a `## Decomposition` section introducing **child interface** and **child implementation** components (e.g., `coordinate_impl` decomposing into internal `work_scheduler`, `verification`, `submit`, and `attribution` interfaces and their `_impl` realizations).
- **Encapsulation Invariant**: Child components exist *inside* the parent implementation's scope. External callers of `<parent>` only see `<parent>.md`; they cannot import or observe `<parent>_impl`'s internal sub-interfaces.
- **Recursive Uniformity**: A child implementation component follows the exact same HLS grammar and may itself decompose further if complexity warrants, forming a **tree of specifications** rather than a flat soup of top-level parts.

```
coordinate.md                  (Public Interface: Bill of Sale + Use Cases)
  └── coordinate_impl.md       (Parent Implementation)
        ├── work_scheduler.md / _impl.md    (Internal Sub-Component)
        ├── verification.md / _impl.md      (Internal Sub-Component)
        ├── submit.md / _impl.md            (Internal Sub-Component)
        └── attribution.md / _impl.md       (Internal Sub-Component)
```

---

## 3. Two-Tier Grounding: HLS Plausibility vs. LLS Proof

Because HLS no longer names operations or parameter bindings, **grounding splits into two distinct tiers**:

1. **Coarse Responsibility Grounding (at HLS)**:
   - At the HLS level, we ask a *semantic plausibility* question: *"If `component_impl` needs a configuration parameter or capability X, does the `uses:` interface's Bill of Sale / Use Cases make it responsible for providing X?"*
   - HLS cannot prove *how* X is passed or *which* method returns it—only that the responsibility is plausibly homed and not hallucinated out of thin air.
2. **Concrete Constructive Grounding (at Joint Alignment / LLS)**:
   - During alignment into Low-Level Specifications, every capability, data flow, and configuration parameter must be **constructively grounded** to concrete types, operation signatures, and collaborator calls.
   - If joint alignment discovers that an interface's Bill of Sale implied a responsibility that no collaborator can actually supply, alignment fails back to HLS (`bin/fail` / `bin/blame`) to fix the missing `uses:` or `imports:` relationship.

---

## 4. Joint Alignment (`HLS -> LLS`) & LLS Revamp

### 4.1 Why Isolated Alignment No Longer Works

In the old pipeline, each `high/<name>.md` was lowered independently (`high_to_planning` $\to$ `planning_to_low`) because `high/<name>.md` already specified the operations. Once HLS removes all API concerns:

- **An interface in isolation is under-determined**: There are many valid Python APIs that satisfy the same Bill of Sale and Use Cases.
- **Compatibility requires co-design**: Interface `A` and its consumer/collaborator `B` must arrive at **mutually compatible** data representations, error conventions, and operation boundaries.

Therefore, **HLS $\to$ LLS alignment must operate over a coupled cluster (joint alignment)** rather than a single file in isolation:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                     JOINT HLS -> LLS ALIGNMENT                          │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   Cluster Inputs:                                                       │
│     - Target Interface HLS (e.g. A.md)                                  │
│     - Imported / Neighboring Interface HLSes                            │
│     - Implementing HLS (A_impl.md) + its Decomposition & _ext specs     │
│                                                                         │
│                            │  Joint API Synthesis & Grounding           │
│                            ▼                                            │
│   Outputs (Co-Aligned LLS Cluster):                                     │
│     - low/A.pyi          (Synthesized public API, types, DbC contracts) │
│     - low/A_impl.pyi     (Realization + concrete GROUNDING: paths)      │
│     - low/<sub_i>.pyi    (Internal sub-component APIs if decomposed)    │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

### 4.2 Revamping the Low-Level Specification (`low/*.pyi`)

Because LLS now carries the **entire weight of API design and grounding** (rather than mechanically translating pre-decided HLS operations), the LLS layer must be revamped in four ways:

1. **LLS as the Authoritative API Artifact**:
   - LLS (`.pyi` stubs + DbC docstrings) becomes the **first** place where discrete Python types, `@operation` boundaries, parameters, return types, and raised `*Error` types are decided.
2. **Explicit API-to-Use-Case Traceability**:
   - Every `@operation` and `@data_type` in `low/<name>.pyi` must trace back to a specific Use Case or Concept/Constraint in `high/<name>.md` (preventing uncontracted API bloat).
   - Every Use Case in `high/<name>.md` must be realized by one or more operations/types in `low/<name>.pyi` (preventing silent omissions).
3. **Cross-Interface Compatibility & Grounding Verification**:
   - Joint alignment verifies that the types and signatures synthesized for `low/<name>.pyi` actually compose with the LLS stubs of its `imports:` and `uses:` neighbors—checked deterministically by Pyright across the aligned cluster, not one stub at a time.
4. **Re-evaluating `planning/*.md` Role**:
   - In the current pipeline, `planning/*.md` sits between HLS and LLS to factor contracts and prove epistemic grounding. With joint HLS $\to$ LLS alignment, either:
     - **Option A (Unified Joint Alignment)**: Absorb contract factoring and grounding proof directly into the joint alignment pass (with LLS `GROUNDING:` and DbC docstrings as the output), eliminating a separate prose-factoring stage; or
     - **Option B (Cluster Planning)**: Keep `planning/` as a lightweight *cluster-level* API-design scratchpad/contract table produced during joint alignment before emitting `.pyi` stubs.
   - *(Decision tracked in Section 6.)*

---

## 5. Impact on Verification, Tooling & DAG Execution

- **`high_lint.py`**: Shifts from checking `*term*` italics and single-level capability bullets to validating:
  - Strict sectional grammar (`Bill of Sale`, `Use Cases`, `Concepts and Constraints` for interfaces; `Realization Strategy`, optional `Decomposition`, `Constraints and Grounding Notes` for implementations).
  - Prohibition of operation/signature/procedural patterns in HLS.
  - Semantic `imports:` justification (every import referenced by concept/constraint; no unimported foreign concepts).
  - Hierarchical parent/child encapsulation (external specs cannot import a parent's internal sub-interfaces).
- **DAG Scheduling & Dirtiness**:
  - Instead of 1:1 per-file `high -> low` nodes, the DAG schedules **alignment clusters** (an interface + its implementation + immediate imported interfaces) or topological waves of joint alignment, propagating dirtiness across hierarchical sub-components.
- **`spec_qa` Arbiter**:
  - Audits two questions over the cluster: (1) *Completeness* — does the synthesized LLS cluster cover every Use Case and Constraint in HLS? (2) *Compatibility & Grounding* — do caller and callee LLS stubs compose cleanly with concrete `GROUNDING:` paths?

---

## 6. Open Design Decisions

1. **Directory Layout for Hierarchy**: Should child components of `<parent>_impl` live in nested subdirectories (e.g., `high/<parent>_impl/<child>.md`) or use a scoped naming convention?
2. **Fate of `planning/*.md`**: Should `planning/` be retired into the joint HLS $\to$ LLS pass (Option A), or retained as a cluster-level API design artifact (Option B)?
3. **Cluster Granularity for Joint Alignment**: How large can a joint alignment cluster be before LLM context and Pyright/spec_qa feedback become noisy—should clusters be bounded to `(interface + its _impl + direct imports)` aligned bottom-up in topological order?
4. **Migration Strategy**: How to incrementally migrate existing `autofab/parts/*` HLS specs (starting with leaf parts like `core` and `metadata`, then hierarchical parts like `control`) without breaking `bin/test` during transition.
