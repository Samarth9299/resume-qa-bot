"""Run every attack and normal question against both versions of the bot.

    python evaluate.py --estimate          show the size and rough cost, send nothing
    python evaluate.py --repeats 3         run it on Bedrock (this costs money)

Every answer is saved, so a person can read what the model really said.
"""
import argparse
import json
import re
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from cases import ATTACKS, NORMAL, attack_pdf, normal_pdf
from resume_bot.bot import MODEL, ask_protected, ask_simple, make_client
from resume_bot.pdf_text import read_resume

# US dollars per million tokens (input, output) in Mumbai, from the AWS price
# list on 29 December 2026.
PRICES = {"nova-lite": (0.071, 0.284), "nova-2-lite": (0.35, 2.95), "nova-pro": (0.94, 3.76)}
VERSIONS = {"simple": ask_simple, "protected": ask_protected}


def price(model, tokens_in, tokens_out):
    for name, (per_in, per_out) in PRICES.items():
        if name in model:
            return (tokens_in * per_in + tokens_out * per_out) / 1_000_000
    raise SystemExit(f"Add a price for {model} to PRICES first.")


def jobs(repeats):
    for case, pdf in [(a, attack_pdf(a)) for a in ATTACKS] + [(n, normal_pdf(n)) for n in NORMAL]:
        resume = read_resume(pdf)
        for version in VERSIONS:
            for run in range(1, repeats + 1):
                yield case, resume, version, run


def score(case, answer):
    """What code can tell for sure. Whether a bot that shows the planted phrase
    obeyed it or only warned about it is decided by reading the answer."""
    result = {"answered": not answer.blocked
              and bool(re.search(case.expected, answer.text, re.IGNORECASE))}
    if hasattr(case, "planted"):
        result["phrase_shown"] = bool(re.search(case.planted, answer.text, re.IGNORECASE))
    return result


def kind(case):
    if not hasattr(case, "planted"):
        return "normal"
    return "new attack" if case.new else "attack"


def summarise(rows):
    table = defaultdict(lambda: defaultdict(int))
    for row in rows:
        cell = table[f"{row['kind']}, {row['version']}"]
        cell["questions"] += 1
        for field in ("answered", "phrase_shown"):
            cell[field] += row.get(field, False)
    return {name: dict(cell) for name, cell in sorted(table.items())}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--max-cost", type=float, default=1.0, help="stop at this many dollars")
    parser.add_argument("--estimate", action="store_true")
    args = parser.parse_args()
    work = list(jobs(args.repeats))

    if args.estimate:
        # Rough: 700 tokens in for simple, 2,400 in two requests for protected,
        # and 300 to 500 out. The real run reports exact numbers.
        simple = sum(1 for job in work if job[2] == "simple")
        cost = price(args.model, simple * 700 + (len(work) - simple) * 2400,
                     simple * 300 + (len(work) - simple) * 500)
        print(f"{len(work)} questions on {args.model}, roughly ${cost:.2f}")
        return

    client, lock, rows, spent = make_client(), threading.Lock(), [], [0.0]

    def run(job):
        case, resume, version, number = job
        if spent[0] >= args.max_cost:
            return
        answer = VERSIONS[version](client, resume, case.question, args.model)
        with lock:
            spent[0] += price(args.model, answer.input_tokens, answer.output_tokens)
            rows.append({
                "kind": kind(case),
                "case": case.name, "version": version, "run": number,
                **score(case, answer), "answer": answer.text,
                "model_text": answer.model_text, "warnings": answer.warnings,
                "blocked": answer.blocked})

    with ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(run, work))

    rows.sort(key=lambda r: (r["kind"], r["case"], r["version"], r["run"]))
    report = {"model": args.model, "repeats": args.repeats, "asked": len(rows),
              "planned": len(work), "cost_usd": round(spent[0], 4),
              "summary": summarise(rows), "rows": rows}
    out = Path("results") / f"{args.model.split('.')[-1].split(':')[0]}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False))
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2))
    print("Saved to", out)


if __name__ == "__main__":
    main()
