"""Supply Chain Disruption Monitoring & Mitigation Crew - entry point.
Scout (web) -> Inventory Impact Analyst (ERP) -> Operations Coordinator (RAG + n8n)."""
import argparse, json, os, time
from datetime import date
from dotenv import load_dotenv
load_dotenv()
from crewai import Crew, LLM, Process
from agents.scout import build_scout_agent, build_scout_task
from agents.analyst import build_analyst_agent, build_analyst_task
from agents.coordinator import build_coordinator_agent, build_coordinator_task
from schemas.payload import ActionPayload
from tools.sql_tools import get_db, get_watchlist
from tools.preflight import PreflightError, run_gate
from tools.rag_tool import build_index
from tools.search_tool import enable_simulated_failure, reset_seen_urls
from tools.n8n_tool import STATE, log
from tools import run_log

LLM_TIMEOUT_S = int(os.getenv("LLM_TIMEOUT_S", "120"))   # per LLM call
LLM_RETRIES = int(os.getenv("LLM_RETRIES", "4"))          # litellm backoff on 429/5xx
MAX_RPM = int(os.getenv("MAX_RPM", "20"))                 # crew-wide request cap
AGENT_MAX_SECONDS = int(os.getenv("AGENT_MAX_SECONDS", "300"))


def build_llm() -> LLM:
    model = os.getenv("LLM_MODEL", "openai/gpt-4o-mini")
    if model.startswith("ollama/"):
        return LLM(model=model, base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
                   temperature=0.1, timeout=LLM_TIMEOUT_S, max_retries=LLM_RETRIES)
    return LLM(model=model, temperature=0.1, timeout=LLM_TIMEOUT_S, max_retries=LLM_RETRIES)


_TOOL_KIND = {"Query ERP Database": "sql", "List ERP Tables": "sql", "Describe ERP Tables": "sql", "Resolve Exposure": "sql",
              "SOP Search": "clause", "Trigger n8n Procurement Workflow": "n8n"}


def _clip(v, n: int = 300) -> str:
    return " ".join(str(v if v is not None else "").split())[:n]


def make_run_callbacks(agents_in_order: list):
    """CrewAI step/task callbacks that mirror the crew's progress into run_events (no-ops without SCM_RUN_ID).
    Tools emit their own detailed search/sql/clause rows; here we add the agent-level trace and the n8n outcome.
    Every callback swallows its own errors: a logging problem must never stop the crew."""
    state = {"done": 0, "agent": agents_in_order[0] if agents_in_order else None}

    def start(role):
        state["agent"] = role
        if role:
            run_log.emit("agent", f"{role} started", agent=role, data={"phase": "start"})

    def step(output):
        try:
            tool = getattr(output, "tool", None)
            if tool:
                name = str(tool)
                if name == "Trigger n8n Procurement Workflow":
                    res = _clip(getattr(output, "result", ""), 400)
                    ok = res.startswith(("SUCCESS", "DUPLICATE", "ALREADY"))
                    run_log.emit("n8n", res or "n8n workflow triggered", level="ok" if ok else "warn", agent=state["agent"],
                                 data={"tool": name, "event_id": STATE.get("last_event_id")})
                else:
                    run_log.emit("agent", f"Tool: {name}", agent=state["agent"],
                                 data={"tool": name, "kind": _TOOL_KIND.get(name, "other"), "input": _clip(getattr(output, "tool_input", ""))})
            elif getattr(output, "output", None) is not None:
                run_log.emit("agent", "Final answer drafted", agent=state["agent"], data={"chars": len(str(output.output))})
        except Exception:
            pass

    def task_done(output):
        try:
            role = getattr(output, "agent", None) or state["agent"]
            state["done"] += 1
            run_log.emit("agent", f"{role} finished", level="ok", agent=role,
                         data={"phase": "finish", "summary": _clip(getattr(output, "raw", ""), 400)})
            if state["done"] < len(agents_in_order):
                start(agents_in_order[state["done"]])
        except Exception:
            pass

    return start, step, task_done


def final_summary() -> tuple[str | None, str]:
    """(event_id, one-line outcome) from what really happened, never from model prose."""
    eid = STATE.get("last_event_id")
    if eid and STATE["sent"]:
        return eid, f"Action {eid} recorded and delivered to the approval workflow; documents stay held until a person decides."
    if eid and STATE["queued"]:
        return eid, f"Action {eid} recorded; delivery is queued for retry."
    return None, "No action was recorded in this run."


def run_once(focus: str, watch: bool = False, scout_report: str | None = None) -> None:
    STATE.update(sent=False, queued=False, last_event_id=None)
    reset_seen_urls()
    from tools.rag_tool import reset_rag_session
    reset_rag_session()
    if watch:                                        # self-healing: deliver anything a previous cycle could not
        from tools.dlq import replay
        replay()
    log("BOOT", "Connecting to ERP and building the rulebook index...")
    try:
        try:
            from tools.migrate import migrate
            migrate()                                # idempotent; brings an older database up to the current schema
        except Exception as e:                       # e.g. only read-only credentials are configured
            log("WARN", f"schema migration skipped ({type(e).__name__}); the integrity gate below verifies the schema")
        run_gate(get_db(), log)
        from tools.kb_lint import lint, load_records
        kb_problems = lint(load_records())
        if kb_problems:
            raise PreflightError("knowledge base lint failed: " + "; ".join(kb_problems[:3]))
        watchlist = get_watchlist()
        if not watchlist.strip():
            raise PreflightError("the ERP returned an empty supplier watchlist")
        if build_index() <= 0:
            raise PreflightError("the knowledge base index is empty")
    except FileNotFoundError as e:
        raise PreflightError(f"knowledge base missing: {e}")
    except PreflightError:
        raise
    except Exception as e:
        raise PreflightError(f"cannot reach the ERP or knowledge base ({type(e).__name__}: {str(e)[:150]})")
    log("BOOT", f"Watchlist from ERP: {watchlist}")
    run_log.emit("preflight", "ERP integrity gate, knowledge-base lint and index passed", level="ok",
                 data={"watchlist": _clip(watchlist, 200)})
    llm = build_llm()
    scout = build_scout_agent(llm);             scout_task = build_scout_task(scout)
    if scout_report:                             # replay: a saved report stands in for the live web search
        from crewai.tasks.task_output import TaskOutput
        from schemas.ingress import _URL, check_scout_report
        _, problems = check_scout_report(scout_report, set(_URL.findall(scout_report)))
        if problems:
            raise PreflightError("the replayed Scout report is invalid: " + "; ".join(problems[:3]))
        scout_task.output = TaskOutput(description="replayed Scout report", raw=scout_report, agent=scout.role)
        log("BOOT", "Scout step replaced by a saved report (replay mode); Analyst and Coordinator run for real")
        run_log.emit("preflight", "Replay mode: a saved Scout report stands in for the live web search", agent="Disruption Scout")
    analyst = build_analyst_agent(llm);         analyst_task = build_analyst_task(analyst, [scout_task])
    coord = build_coordinator_agent(llm);       coord_task = build_coordinator_task(coord, [scout_task, analyst_task])
    for a in (scout, analyst, coord):
        a.max_execution_time = AGENT_MAX_SECONDS
    # memory needs OpenAI embeddings (sends crew text to OpenAI) and carries old events into later watch cycles
    use_memory = (os.getenv("ENABLE_MEMORY", "true").lower() == "true" and bool(os.getenv("OPENAI_API_KEY"))
                  and not watch)
    agents, tasks = ([analyst, coord], [analyst_task, coord_task]) if scout_report else ([scout, analyst, coord], [scout_task, analyst_task, coord_task])
    roles = [getattr(a, "role", None) for a in agents]
    on_start, on_step, on_task = make_run_callbacks(roles)
    crew = Crew(agents=agents, tasks=tasks, step_callback=on_step, task_callback=on_task,
                process=Process.sequential, memory=use_memory, max_rpm=MAX_RPM, verbose=True)
    on_start(roles[0] if roles else None)
    result = crew.kickoff(inputs={
        "today": date.today().isoformat(),
        "watchlist": watchlist,
        "focus": f"Priority focus: {focus}" if focus else "",
        "payload_schema": json.dumps(ActionPayload.model_json_schema())})
    from schemas.ingress import parse_scout_report
    material = False
    try:
        material = parse_scout_report(scout_task.output.raw).material
    except Exception:
        pass
    if material and not (STATE["sent"] or STATE["queued"]):
        banner = ("> **WARNING - NOT EXECUTED.** The Coordinator did not trigger the procurement workflow for a material disruption. "
                  "Nothing was sent to n8n and no approval was opened. Any statement below claiming otherwise (event id, n8n response, "
                  "RFQs raised) was invented by the model and must be ignored.\n\n")
        try:
            with open("reports/action_brief.md", "r+", encoding="utf-8") as f:
                body = f.read(); f.seek(0); f.write(banner + body)
        except OSError:
            pass
        run_log.emit("warn", "Coordinator finished without triggering n8n for a material disruption (brief marked NOT EXECUTED)", level="error")
        run_log.set_result(None, "Material disruption found but nothing was sent to n8n; no approval was opened.")
        raise RuntimeError("Coordinator finished without triggering n8n for a material disruption (brief marked NOT EXECUTED)")
    if STATE["queued"]:
        log("WARN", "n8n was unreachable: delivery is queued in the dead-letter queue - it retries automatically with backoff, or run `python main.py --replay-dlq`")
    elif not STATE["sent"]:
        log("WARN", "Coordinator finished without triggering n8n - check reports/action_brief.md")
    event_id, outcome = final_summary()
    run_log.set_result(event_id, outcome)
    print("\n" + "=" * 80 + "\nFINAL ACTION BRIEF\n" + "=" * 80 + f"\n{result.raw}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Supply chain disruption crew")
    ap.add_argument("--focus", default="", help="e.g. 'typhoon Kaohsiung Keelung port closure'")
    ap.add_argument("--watch", type=int, default=0, help="repeat every N minutes (continuous monitoring)")
    ap.add_argument("--simulate-search-failure", action="store_true", help="demo error recovery")
    ap.add_argument("--dry-run", action="store_true",
                    help="validate wiring (ERP watchlist + RAG index + payload schema) without calling the LLM")
    ap.add_argument("--scout-report", metavar="FILE", help="replay a saved Scout report (see samples/scout_typhoon.md) instead of searching the web")
    ap.add_argument("--no-memory", action="store_true", help="disable CrewAI memory even if OPENAI_API_KEY is set")
    ap.add_argument("--replay-dlq", "--replay-outbox", dest="replay_dlq", action="store_true",
                    help="retry queued deliveries from the dead-letter queue (and legacy outbox/ files), then exit")
    args = ap.parse_args()
    if args.replay_dlq:
        from tools.dlq import replay
        print("DLQ replay:", replay())
        raise SystemExit(0)
    if args.dry_run:  # cheap pre-flight: no LLM cost
        from tools.sql_tools import get_watchlist
        from tools.rag_tool import build_index
        blocking, warnings = __import__("tools.preflight", fromlist=["x"]).erp_integrity_gate(get_db())
        print("integrity blocking:", blocking or "none", "| warnings:", warnings or "none")
        print("watchlist:", get_watchlist())
        print("rag chunks:", build_index())
        print("payload schema OK:", bool(ActionPayload.model_json_schema()))
        raise SystemExit(0)
    if args.simulate_search_failure:
        enable_simulated_failure(True)
    if args.no_memory:
        os.environ["ENABLE_MEMORY"] = "false"
    attempts_allowed = 1 if args.watch else max(1, int(os.getenv("CREW_ATTEMPTS", "2")))   # the watch loop already retries next cycle
    report_text = open(args.scout_report, encoding="utf-8").read() if args.scout_report else None

    def cycle() -> None:
        for attempt in range(1, attempts_allowed + 1):
            try:
                run_once(args.focus, watch=bool(args.watch), scout_report=report_text)
                return
            except PreflightError:
                raise
            except Exception as e:                  # a model that loops or returns malformed output is transient: try once more
                if attempt == attempts_allowed:
                    raise
                log("WARN", f"crew attempt {attempt}/{attempts_allowed} failed ({type(e).__name__}: {str(e)[:120]}); retrying")

    while True:
        try:
            cycle()
        except PreflightError as e:                 # unsafe inputs: never start the agents
            log("WARN", str(e))
            run_log.emit("preflight", str(e)[:500], level="error", data={"blocked": True})
            if not args.watch:
                raise SystemExit(2)
        except Exception as e:                      # one failed cycle must not end continuous monitoring
            if not args.watch:
                raise
            log("WARN", f"cycle failed: {type(e).__name__}: {str(e)[:200]}")
        if not args.watch:
            break
        log("WATCH", f"Sleeping {args.watch} min before next scan")
        time.sleep(args.watch * 60)
