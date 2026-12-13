"""Probe checkpointed review boundaries across real local process exits."""
import argparse
from hashlib import sha256
from importlib.metadata import version
import inspect
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.func import task
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict, total=False):
    master_sha256: str
    approved_sha256: str


MASTER = sha256(b"Synthetic Factory Review fixture").hexdigest()
CONFIG = {"configurable": {"thread_id": "fixture-review"}}


def stage(mode, root, phase):
    def append(event, digest):
        with (root / "events.log").open("a", encoding="utf-8") as handle:
            handle.write(f"{event} {digest}\n")
            handle.flush()
            os.fsync(handle.fileno())

    def perform(digest):
        append("dispatch", digest)
        if mode == "crash" and phase == "start":
            os._exit(79)  # Terminate after the durable synthetic side effect, before task result storage.
        return digest

    @task
    def dispatch(digest):
        return perform(digest)

    def review(state):
        current = state["master_sha256"]
        append("node", current)
        completed = perform(current) if mode == "plain" else dispatch(current).result()
        decision = interrupt({"review_sha256": completed})
        if decision != {"approved_sha256": completed}:
            raise ValueError("Synthetic decision references a different artifact")
        return {"approved_sha256": completed}

    with SqliteSaver.from_conn_string(str(root / "checkpoints.sqlite")) as saver:
        graph = StateGraph(State).add_node("review", review).add_edge(START, "review").add_edge("review", END)
        graph = graph.compile(checkpointer=saver)
        arguments = {"start": {"master_sha256": MASTER}, "retry": None,
                     "confirm": Command(resume={"approved_sha256": MASTER})}
        result = graph.invoke(arguments[phase], CONFIG, durability="sync")
        pauses = [pause.value for pause in result.get("__interrupt__", [])]
        if phase == "confirm":
            assert not pauses and result["approved_sha256"] == MASTER
        else:
            assert pauses == [{"review_sha256": MASTER}]


def measure(root):
    cases = {}
    for mode, phases in {"plain": ["start", "confirm"], "task": ["start", "confirm"],
                         "crash": ["start", "retry", "confirm"]}.items():
        destination = root / mode
        destination.mkdir()
        exits = []
        for phase in phases:
            child = subprocess.run([sys.executable, __file__, "stage", mode, str(destination), phase],
                                   check=False, capture_output=True, text=True, timeout=25)
            expected = 79 if mode == "crash" and phase == "start" else 0
            assert child.returncode == expected, child.stderr
            exits.append(child.returncode)
        events = (destination / "events.log").read_text(encoding="utf-8").splitlines()
        assert all(event.endswith(MASTER) for event in events), events
        cases[mode] = {"child_exit_codes": exits, "node_runs": sum(event.startswith("node ") for event in events),
                       "dispatches": sum(event.startswith("dispatch ") for event in events)}
    assert [cases[mode]["dispatches"] for mode in ("plain", "task", "crash")] == [2, 1, 2], cases
    return {"python": sys.version.split()[0], "langgraph": version("langgraph"),
            "checkpointer": version("langgraph-checkpoint-sqlite"), "durability": "sync", "cases": cases,
            "package_sources": [inspect.getfile(StateGraph), inspect.getfile(SqliteSaver)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    probe = commands.add_parser("stage")
    probe.add_argument("mode", choices=("plain", "task", "crash"))
    probe.add_argument("root", type=Path)
    probe.add_argument("phase", choices=("start", "retry", "confirm"))
    commands.add_parser("measure")
    args = parser.parse_args()
    if args.command == "stage":
        stage(args.mode, args.root, args.phase)
    else:
        with TemporaryDirectory(prefix="langgraph-replay-") as temporary:
            print(json.dumps(measure(Path(temporary)), indent=2))
