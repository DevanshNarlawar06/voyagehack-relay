"""Registry validation (PRD 11.1): a definition can only be activated if this returns no errors.

Checks: schema; unique step ids; every `needs` resolves; no cycles; every CEL expression
compiles; every `uses` resolves to a registered rule, connector op or skill; every `action` is
declared in rbac.yaml; a human step for a reserved action is assigned to a role that can decide it.
"""

from __future__ import annotations

from collections.abc import Iterable

from relay.core.dsl.model import Step, WorkflowDefinition
from relay.core.engine.ports import EngineDeps
from relay.core.policy import cel
from relay.core.policy.packs import PolicySet


def _cel_exprs(step: Step) -> Iterable[tuple[str, str]]:
    if step.when:
        yield "when", step.when
    if step.until:
        yield "until", step.until
    for group in ("inputs", "attributes", "outputs"):
        for key, expr in getattr(step, group).items():
            yield f"{group}.{key}", expr
    if step.expect:
        yield "expect.that", step.expect.that
    if step.confirm:
        if step.confirm.expect:
            yield "confirm.expect", step.confirm.expect
        yield from ((f"confirm.inputs.{k}", e) for k, e in step.confirm.inputs.items())
        yield from ((f"confirm.equals.{k}", e) for k, e in step.confirm.equals.items())
    if step.problem:
        yield from ((f"problem.facts.{k}", e) for k, e in step.problem.facts.items())
        if step.problem.pick:
            yield from ((f"problem.pick.{k}", e) for k, e in step.problem.pick.inputs.items())
        if step.problem.defer:
            yield from ((f"problem.defer.{k}", e) for k, e in step.problem.defer.payload.items())
    if step.task:
        yield from ((f"task.facts.{k}", e) for k, e in step.task.facts.items())
        if step.task.assignee_user:
            yield "task.assignee_user", step.task.assignee_user
        for i, expr in enumerate(step.task.context_from):
            yield f"task.context_from[{i}]", expr


def _cycle(steps: list[Step]) -> list[str] | None:
    graph = {s.id: s.needs for s in steps}
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1:
                return [*stack[stack.index(nxt) :], nxt]
            if state.get(nxt) is None:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in graph:
        if state.get(node) is None:
            found = visit(node)
            if found:
                return found
    return None


def _ancestors(steps: list[Step], step_id: str) -> set[str]:
    needs = {s.id: s.needs for s in steps}
    seen: set[str] = set()
    todo = list(needs.get(step_id, []))
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(needs.get(node, []))
    return seen


def _workflow_errors(wf: WorkflowDefinition, steps: list[Step]) -> list[str]:
    """Checks on the parts that belong to the whole workflow: uniqueness, outcomes, children."""
    exprs: list[tuple[str, str | None]] = [("employee_id", wf.employee_id)]
    if wf.unique:
        exprs.append(("unique.key", wf.unique.key))
    for child in wf.on_complete:
        exprs.append((f"on_complete.{child.workflow}.when", child.when))
    for o in wf.outcomes:
        exprs += [(f"outcomes.{o.id}.when", o.when), (f"outcomes.{o.id}.that", o.that)]
    errors = []
    for where, expr in exprs:
        try:
            if expr:
                cel.check(expr)
        except cel.CelError as exc:
            errors.append(f"{where}: {exc}")
    known = {s.id for s in steps}
    errors += [
        f"outcomes.{o.id}: unknown step {o.step!r}" for o in wf.outcomes if o.step not in known
    ]
    if wf.unique is None and any(s.once == "business" for s in steps):
        errors.append("`once: business` needs `unique.key`")
    return errors


def _step_errors(s: Step, steps: list[Step], deps: EngineDeps | None) -> list[str]:
    """Checks on how a step recovers and how its outcome is confirmed."""
    errors = []
    if s.problem:
        before = _ancestors(steps, s.id)
        for name in (s.problem.ask_again, s.problem.choose_from):
            if name is not None and name not in before and name != s.id:
                errors.append(f"{s.id}: can only go back to an earlier step, not {name!r}")
        pick = s.problem.pick
        if deps is not None and pick and pick.uses not in deps.rules:
            errors.append(f"{s.id}: unknown rule {pick.uses!r}")
    if deps is not None and s.confirm:
        try:
            conn, op = deps.connector_op(s.confirm.uses)
            if conn.ops()[op].side_effect:
                errors.append(
                    f"{s.id}: confirm must only read, and {s.confirm.uses} changes things"
                )
        except KeyError as exc:
            errors.append(f"{s.id}: {exc.args[0]}")
    return errors


def validate_definition(
    wf: WorkflowDefinition, policies: PolicySet, deps: EngineDeps | None = None
) -> list[str]:
    """Return human-readable errors; empty means valid. `deps=None` skips `uses` resolution."""
    errors: list[str] = []
    steps = wf.flat_steps()
    ids = [s.id for s in steps]
    dupes = {i for i in ids if ids.count(i) > 1}
    errors += [f"duplicate step id {d!r}" for d in sorted(dupes)]
    known = set(ids)
    declared = set(policies.rbac.actions)

    for expr_name, expr in wf.context.items():
        try:
            cel.check(expr)
        except cel.CelError as exc:
            errors.append(f"context.{expr_name}: {exc}")
    for i, child in enumerate(wf.on_complete):
        for key, expr in child.payload.items():
            try:
                cel.check(expr)
            except cel.CelError as exc:
                errors.append(f"on_complete[{i}].payload.{key}: {exc}")

    for s in steps:
        for n in s.needs:
            if n not in known:
                errors.append(f"{s.id}: needs unknown step {n!r}")
        for where, expr in _cel_exprs(s):
            try:
                cel.check(expr)
            except cel.CelError as exc:
                errors.append(f"{s.id}.{where}: {exc}")
        if s.action not in declared:
            errors.append(f"{s.id}: action {s.action!r} is not declared in rbac.yaml actions")
        if s.kind == "human" and s.task is not None:
            approver = policies.reserved_approver(s.action)
            role = s.task.assignee_role
            if approver is not None and role != approver:
                errors.append(
                    f"{s.id}: reserved action {s.action} must be assigned to {approver}, not {role}"
                )
            if not policies.rbac.permits([role], s.action):
                errors.append(f"{s.id}: role {role!r} is not permitted to perform {s.action}")
        if deps is not None and s.uses:
            if s.kind == "rule" and s.uses not in deps.rules:
                errors.append(f"{s.id}: unknown rule {s.uses!r}")
            elif s.kind == "connector":
                try:
                    deps.connector_op(s.uses)
                except KeyError as exc:
                    errors.append(f"{s.id}: {exc.args[0]}")
            elif s.kind == "skill" and s.uses not in deps.skills:
                errors.append(f"{s.id}: unknown skill {s.uses!r}")

        errors += _step_errors(s, steps, deps)

    errors += _workflow_errors(wf, steps)
    cycle = _cycle(steps)
    if cycle:
        errors.append("cycle: " + " -> ".join(cycle))
    if (
        wf.trigger.require_decision
        and policies.reserved_approver(wf.trigger.require_decision) is None
    ):
        errors.append(
            f"trigger.require_decision {wf.trigger.require_decision!r} is not a reserved action"
        )
    return errors
