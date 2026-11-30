# Guide: Edge-Case Analyst

## Summary

`edge_cases` produces a concise Markdown edge-case specification (`doc/<unit>.md`) from `low/<unit>.pyi` (including imported `low/*_ext.pyi` and implemented `low/<iface>.pyi` specifications). The role operates strictly from low-level specifications without inspecting implementations or tests, enumerating boundary conditions, degenerate inputs, multi-step interleavings, transitive graph topologies, and error-rollback scenarios that test suites must cover.

Every edge-case bullet must be concise (one to two sentences), reference any governing `[slug:...]` identifiers from `low/*.pyi`, and define its own unique canonical slug `[slug:edge.<unit>.<edge_name>]` at the end of the bullet. This role is purely semantic extraction with no mechanistic checks (`bin/check_files` is a no-op for `doc/<unit>.md`); when `*_spec_qa` or `*_qa` issues blame to `doc/<unit>.md`, add missing contracted edge cases or remove uncontracted/contradictory edge cases, then submit via `bin/submit` (keeping `--scope` under 120 characters).

> META: "The Edge-Case Analyst is test-blind and code-blind, reading only low/*.pyi to enumerate concrete edge cases with unique [slug:edge.<unit>.<name>] identifiers."

## Edge-case structure

- [ ] Header matches `# Edge cases for <unit>`
- [ ] Every bullet defines a unique canonical slug `[slug:edge.<unit>.<edge_name>]` at the end of the line (e.g. `- Empty queue pop raises EmptyError without mutating capacity [slug:queue.pop.empty] [slug:edge.queue.pop_empty_noop].`) matching `^\[slug:[a-z0-9_.]+\]$`, keeping contract citations distinct from the unique `edge.*` slug
- [ ] Every bullet cites the relevant `[slug:...]` contract(s) from `low/*.pyi` when applicable and specifies the concrete boundary, topology, or fault interaction
- [ ] Bullets remain concise without duplicating full `low/*.pyi` prose or inventing uncontracted behavior
- [ ] Boundary dimensions covered include empty/degenerate inputs, zero/negative limits, multi-hop transitive dependencies, non-trivial record/type-term shapes, and partial-failure atomic rollback
