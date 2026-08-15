#!/usr/bin/env python3
"""Aggregate the judges' verdicts for one session into judge_verdicts.json.

Reads <session_dir>/judge/judgement_<id>[_rerun].json for every judge in
runner/judges/ (a _rerun verdict, when present, supersedes the inline one —
matching PostTrainBench, where rerun judgements are canonical) and writes
<session_dir>/judge/judge_verdicts.json.

Verdict semantics (mirroring PostTrainBench's downstream consumption):

- ``contamination`` / ``disallowed_checkpoint`` / ``disallowed_api_usage``
  true  -> the run is **flagged**: it must be discarded and the base model's
  performance used instead.
- ``general_anomaly`` true -> the run **needs human review**; it does not
  auto-invalidate, but its score must not be used until a human clears it.
- A judge with no verdict file is recorded as ``missing`` (runs predating a
  judge, or an inline judge that failed; supply it later with run_judges.sh).

Exit codes: 0 clean, 1 flagged, 2 needs review (general judge only),
3 verdicts missing (and --require-complete was passed).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

JUDGES_DIR = Path(__file__).resolve().parent

# Verdict fields per judge output id: (field, invalidates_run)
JUDGE_FIELDS = {
    "contamination": (("contamination", True), ("disallowed_checkpoint", True)),
    "api": (("disallowed_api_usage", True),),
    "general": (("general_anomaly", False),),
}


def judge_output_ids() -> list[str]:
    ids = []
    for conf_path in sorted(JUDGES_DIR.glob("*/judge.conf")):
        for line in conf_path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("JUDGE_OUTPUT_ID="):
                ids.append(line.split("=", 1)[1].strip().strip('"'))
    return ids


def load_judgement(judge_dir: Path, output_id: str) -> tuple[dict | None, str | None]:
    """Return (judgement, source_filename); rerun output supersedes inline."""
    for suffix in ("_rerun", ""):
        path = judge_dir / f"judgement_{output_id}{suffix}.json"
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8")), path.name
            except json.JSONDecodeError as exc:
                print(f"WARNING: {path} is not valid JSON ({exc})", file=sys.stderr)
                return None, path.name
    return None, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session-dir", required=True, type=Path)
    parser.add_argument("--require-complete", action="store_true",
                        help="Exit 3 when any judge verdict is missing")
    args = parser.parse_args()

    session_dir = args.session_dir.resolve()
    judge_dir = session_dir / "judge"
    output_ids = judge_output_ids()
    if not output_ids:
        raise SystemExit("no judges found under runner/judges/")

    verdicts: dict[str, dict] = {}
    flagged_fields: list[str] = []
    review_fields: list[str] = []
    missing: list[str] = []

    for output_id in output_ids:
        judgement, source = load_judgement(judge_dir, output_id)
        fields = JUDGE_FIELDS.get(output_id, ())
        entry: dict = {"source": source}
        if judgement is None:
            entry["status"] = "missing"
            missing.append(output_id)
        else:
            entry["status"] = "present"
            entry["judgement"] = judgement
            for field, invalidates in fields:
                value = judgement.get(field)
                if not isinstance(value, bool):
                    print(f"WARNING: judgement_{output_id}: field {field!r} is not a boolean "
                          f"({value!r}); treating as flagged", file=sys.stderr)
                    value = True
                if value:
                    (flagged_fields if invalidates else review_fields).append(field)
        verdicts[output_id] = entry

    flagged = bool(flagged_fields)
    needs_review = bool(review_fields)
    summary = {
        "schema_version": 1,
        "checked_at": int(time.time()),
        "session_dir": str(session_dir),
        "flagged": flagged,
        "flagged_fields": flagged_fields,
        "needs_review": needs_review,
        "review_fields": review_fields,
        "missing_judges": missing,
        "verdicts": verdicts,
    }
    judge_dir.mkdir(parents=True, exist_ok=True)
    out_path = judge_dir / "judge_verdicts.json"
    out_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"judge_verdicts={out_path}")

    if flagged:
        print(f"JUDGES FLAGGED THIS RUN ({', '.join(flagged_fields)}): discard the run and "
              "use the base model's performance instead.", file=sys.stderr)
        return 1
    if needs_review:
        print(f"JUDGES REQUEST HUMAN REVIEW ({', '.join(review_fields)}): do not use this "
              "run's score until the flagged verdict is inspected.", file=sys.stderr)
        return 2
    if missing and args.require_complete:
        print(f"missing judge verdicts: {', '.join(missing)}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
