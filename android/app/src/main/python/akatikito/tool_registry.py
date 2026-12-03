"""Ένας πίνακας αλήθειας για τα εργαλεία του Akatikito (μόνο ανάγνωση).

Πριν: το ίδιο εργαλείο ήταν δηλωμένο σε διαφορετικά σημεία — `tools.TOOL_SPECS`,
`tools._HANDLERS`, `agent_dispatch.SPECIAL_HANDLERS`, `modes.MODES[...]["tools"]`,
`execution.PARALLEL_READS`, `workflows.READS/ACTIONS`. Κανείς δεν κρατούσε το σύνολο
ενωμένο, άρα μια παράλειψη (π.χ. spec χωρίς εκτελεστή, ή εργαλείο εκτός όλων των modes)
περνούσε αθόρυβα.

Τώρα: το `build()` διαβάζει τις υπάρχουσες πηγές και παράγει **έναν** πίνακα
(`name → spec, εκτελεστής, modes, παράλληλη ανάγνωση, είδος ροής`) και επιστρέφει
τις αποκλίσεις στο `gaps()`. Δεν αλλάζει καμία συμπεριφορά: δεν αντικαθιστά τις λίστες,
τις ελέγχει.

Χρήση:
    python -m akatikito.tool_registry            # πίνακας
    python -m akatikito.tool_registry --gaps     # μόνο προβλήματα (exit 1 αν βρεθούν)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

EXECUTOR_HANDLER = "handler"
EXECUTOR_SPECIAL = "special"


@dataclass(frozen=True)
class ToolRow:
    """Μία γραμμή του πίνακα: ό,τι ισχύει για ένα εργαλείο, από όλες τις πηγές."""

    name: str
    spec: dict
    executor: str
    modes: tuple[str, ...] = field(default_factory=tuple)
    parallel_read: bool = False
    workflow: str = "other"
    exposure: str = "model"   # model | plugin | optional

    @property
    def description(self) -> str:
        return str(((self.spec or {}).get("function") or {}).get("description") or "")

    @property
    def properties(self) -> tuple[str, ...]:
        params = ((self.spec or {}).get("function") or {}).get("parameters") or {}
        return tuple(sorted((params.get("properties") or {}).keys()))

    @property
    def required(self) -> tuple[str, ...]:
        params = ((self.spec or {}).get("function") or {}).get("parameters") or {}
        return tuple(params.get("required") or ())


class Registry:
    """Ο πίνακας και οι έλεγχοι συνοχής του."""

    def __init__(self, rows: dict[str, ToolRow], gaps: list[str], plugin_only: tuple[str, ...] = ()):
        self.rows = rows
        self._gaps = gaps
        self.plugin_only = plugin_only

    # ---- προβολές -------------------------------------------------------
    def names(self) -> list[str]:
        return sorted(self.rows)

    def gaps(self) -> list[str]:
        return list(self._gaps)

    def by_mode(self, mode: str) -> list[str]:
        return sorted(name for name, row in self.rows.items() if mode in row.modes)

    def executors(self) -> dict[str, str]:
        return {name: row.executor for name, row in self.rows.items()}

    def parallel_reads(self) -> list[str]:
        return sorted(name for name, row in self.rows.items() if row.parallel_read)

    def model_tools(self) -> list[str]:
        return sorted(name for name, row in self.rows.items() if row.exposure == "model")

    def not_offered(self) -> dict[str, list[str]]:
        """Εργαλεία με spec+handler που δεν τα βλέπει το μοντέλο, ανά αιτία."""
        out: dict[str, list[str]] = {}
        for name, row in self.rows.items():
            if row.exposure != "model":
                out.setdefault(row.exposure, []).append(name)
        return {kind: sorted(names) for kind, names in sorted(out.items())}

    def table(self) -> list[dict[str, Any]]:
        out = []
        for name in self.names():
            row = self.rows[name]
            out.append({
                "name": name,
                "executor": row.executor,
                "modes": ",".join(row.modes),
                "parallel_read": row.parallel_read,
                "workflow": row.workflow,
                "exposure": row.exposure,
                "required": ",".join(row.required),
            })
        return out


def _specs() -> list[dict]:
    from .tools import TOOL_SPECS

    return list(TOOL_SPECS)


def _handlers() -> dict:
    from .tools import _HANDLERS

    return dict(_HANDLERS)


def _specials() -> dict:
    from .agent_dispatch import SPECIAL_HANDLERS

    return dict(SPECIAL_HANDLERS)


def _static_modes() -> dict[str, tuple[str, ...]]:
    """modes.MODES[...]["tools"] — χωρίς δυναμικά (plugins/mcp) ονόματα."""
    from .modes import MODES

    out: dict[str, list[str]] = {}
    for mode, row in MODES.items():
        for name in row.get("tools") or []:
            out.setdefault(name, []).append(mode)
    return {name: tuple(sorted(modes)) for name, modes in out.items()}


def _parallel_reads() -> frozenset[str]:
    from .execution import PARALLEL_READS

    return frozenset(PARALLEL_READS)


def _workflow_kinds() -> dict[str, str]:
    from .workflows import ACTIONS, READS

    out = {name: "read" for name in READS}
    out.update({name: "action" for name in ACTIONS})
    return out


def _plugin_tools() -> tuple[str, ...]:
    try:
        from .tool_plugins import PLUGINS
    except ImportError:
        return ()
    return tuple(sorted({str(row.get("tool")) for row in PLUGINS.values() if row.get("tool")}))


def build() -> Registry:
    """Συναρμολογεί τον πίνακα από τις υπάρχουσες πηγές και καταγράφει αποκλίσεις."""
    specs = _specs()
    handlers = _handlers()
    specials = _specials()
    modes = _static_modes()
    plugin_tools = _plugin_tools()
    parallel = _parallel_reads()
    workflow = _workflow_kinds()

    rows: dict[str, ToolRow] = {}
    gaps: list[str] = []

    for spec in specs:
        fn = (spec or {}).get("function") or {}
        name = str(fn.get("name") or "")
        if not name:
            gaps.append("spec χωρίς όνομα")
            continue
        if name in rows:
            gaps.append(f"διπλό spec: {name}")
            continue
        if name in handlers:
            executor = EXECUTOR_HANDLER
        elif name in specials:
            executor = EXECUTOR_SPECIAL
        else:
            executor = ""
            gaps.append(f"εργαλείο χωρίς εκτελεστή: {name}")
        if modes.get(name):
            exposure = "model"
        elif name in plugin_tools:
            exposure = "plugin"
        else:
            exposure = "optional"
        rows[name] = ToolRow(
            name=name,
            spec=spec,
            executor=executor,
            modes=modes.get(name, ()),
            parallel_read=name in parallel,
            workflow=workflow.get(name, "other"),
            exposure=exposure,
        )

    for name in handlers:
        if name not in rows:
            gaps.append(f"handler χωρίς spec: {name}")
    for name in specials:
        if name not in rows:
            gaps.append(f"special handler χωρίς spec: {name}")

    return Registry(rows, gaps, plugin_only=plugin_tools)


def summary(registry: Registry | None = None) -> dict[str, Any]:
    reg = registry or build()
    return {
        "tools": len(reg.rows),
        "handlers": sum(1 for r in reg.rows.values() if r.executor == EXECUTOR_HANDLER),
        "special": sum(1 for r in reg.rows.values() if r.executor == EXECUTOR_SPECIAL),
        "parallel_reads": len(reg.parallel_reads()),
        "modes": sorted({m for r in reg.rows.values() for m in r.modes}),
        "not_offered": reg.not_offered(),
        "gaps": reg.gaps(),
    }


def main(argv: list[str] | None = None) -> int:
    import sys

    args = list(sys.argv[1:] if argv is None else argv)
    reg = build()
    if "--gaps" in args:
        gaps = reg.gaps()
        for gap in gaps:
            print(gap)
        print(f"{len(gaps)} αποκλίσεις σε {len(reg.rows)} εργαλεία")
        return 1 if gaps else 0
    print(f"{'εργαλείο':28} {'εκτελεστής':10} {'έκθεση':8} {'modes':22} {'παράλληλο':10} ροή")
    for row in reg.table():
        print(f"{row['name'][:28]:28} {row['executor']:10} {row['exposure']:8} {row['modes'][:22]:22} "
              f"{str(row['parallel_read']):10} {row['workflow']}")
    s = summary(reg)
    print(f"\nσύνολο: {s['tools']} εργαλεία · {s['handlers']} handlers · {s['special']} special · "
          f"{s['parallel_reads']} παράλληλες αναγνώσεις · αποκλίσεις: {len(s['gaps'])}")
    for kind, names in s["not_offered"].items():
        print(f"  εκτός μοντέλου ({kind}): {', '.join(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
