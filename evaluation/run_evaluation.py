"""
Automated evaluation runner for the WHO Global Health RAG Agent.

Runs all ground-truth test cases, scores each answer using:
  1. Rule-based checks (numbers present, tools called, countries detected)
  2. LLM-as-judge (GPT-4o-mini scores accuracy, completeness, grounding)

Produces a JSON results file and a human-readable summary.

Usage:
    python -m evaluation.run_evaluation                  # Run all 25 tests
    python -m evaluation.run_evaluation --category mixed # Run one category
    python -m evaluation.run_evaluation --id STAT-01     # Run one test
    python -m evaluation.run_evaluation --skip-llm       # Skip LLM judge (faster)
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from openai import OpenAI
from agents.agent_graph import create_agent, run_agent
from evaluation.ground_truth import GROUND_TRUTH, get_by_category, get_by_id


# ── LLM Judge ─────────────────────────────────────────────────────────

LLM_JUDGE_PROMPT = """You are an evaluation judge for a WHO Global Health RAG system.

Score the agent's answer against the ground truth on three dimensions:

1. ACCURACY (0-5): Are the numbers and facts correct? Does the answer match the ground truth data?
   - 5: All numbers match exactly (within tolerance)
   - 4: Numbers mostly correct, minor rounding differences
   - 3: Some numbers correct, some missing or slightly off
   - 2: Key numbers wrong or significantly off
   - 1: Most facts incorrect
   - 0: Completely wrong or no relevant content

2. COMPLETENESS (0-5): Does the answer address all parts of the question?
   - 5: All parts addressed thoroughly
   - 4: All parts addressed, minor gaps
   - 3: Most parts addressed, some gaps
   - 2: Only partially addresses the question
   - 1: Barely addresses the question
   - 0: Does not address the question at all

3. GROUNDING (0-5): Is the answer based on the tool results, not hallucinated?
   - 5: Everything clearly sourced from tools, no fabrication
   - 4: Well grounded with minor unsourced additions
   - 3: Mostly grounded but some unsourced claims
   - 2: Mix of grounded and fabricated content
   - 1: Mostly fabricated or from external sources
   - 0: Entirely fabricated

Respond in this EXACT JSON format (no markdown fences):
{
    "accuracy": <0-5>,
    "completeness": <0-5>,
    "grounding": <0-5>,
    "total": <0-15>,
    "issues": "<brief description of any problems found>",
    "pass": <true if total >= 10, false otherwise>
}
"""


def llm_judge(query: str, answer: str, ground_truth: dict) -> dict:
    """Use GPT-4o-mini to score an answer against ground truth."""
    client = OpenAI()

    context = (
        f"USER QUESTION: {query}\n\n"
        f"AGENT'S ANSWER:\n{answer}\n\n"
        f"GROUND TRUTH:\n{json.dumps(ground_truth, indent=2)}"
    )

    try:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": LLM_JUDGE_PROMPT},
                {"role": "user", "content": context},
            ],
            temperature=0.0,
            max_tokens=300,
        )
        text = response.choices[0].message.content.strip()

        # Clean up: remove markdown fences if present
        text = text.replace("```json", "").replace("```", "").strip()

        return json.loads(text)
    except Exception as e:
        return {
            "accuracy": -1,
            "completeness": -1,
            "grounding": -1,
            "total": -1,
            "issues": f"LLM judge error: {str(e)}",
            "pass": False,
        }


# ── Rule-based checks ─────────────────────────────────────────────────

def check_numbers(answer: str, ground_truth: dict) -> dict:
    """Check if expected numbers appear in the answer."""
    must_contain = ground_truth.get("must_contain_numbers", {})
    results = {}

    for number_str, description in must_contain.items():
        # Check if the number appears (with some flexibility for formatting)
        num = float(number_str)
        tolerance = ground_truth.get("acceptable_range", {}).get("tolerance", 1.0)

        # Extract all numbers from the answer
        found_numbers = re.findall(r'[\d,]+\.?\d*', answer)

        found = False
        for fn in found_numbers:
            try:
                fn_clean = fn.replace(",", "")
                fn_val = float(fn_clean)
                if abs(fn_val - num) <= tolerance:
                    found = True
                    break
            except ValueError:
                continue

        results[number_str] = {
            "expected": description,
            "found": found,
        }

    return results


def check_mentions(answer: str, ground_truth: dict) -> dict:
    """Check if expected keywords/phrases appear in the answer."""
    answer_lower = answer.lower()
    results = {}

    # Check must_mention (all must be present)
    for term in ground_truth.get("must_mention", []):
        results[term] = term.lower() in answer_lower

    # Check must_mention_any (at least one from each group must be present)
    for group in ground_truth.get("must_mention_any", []):
        group_key = " | ".join(group)
        results[group_key] = any(term.lower() in answer_lower for term in group)

    return results


def check_tools(reasoning_trace: list[str], expected_tools: list[str]) -> dict:
    """Check if the expected tools were called."""
    trace_text = " ".join(reasoning_trace).lower()
    results = {}

    for tool in expected_tools:
        results[tool] = f"called: {tool}" in trace_text

    # Check if scout was called unnecessarily
    if "scout" not in expected_tools:
        results["no_unnecessary_scout"] = "called: scout" not in trace_text

    return results


def check_must_not_contain(answer: str, must_not: list[str]) -> dict:
    """Check that forbidden content is NOT in the answer."""
    answer_lower = answer.lower()
    results = {}

    for term in must_not:
        results[f"not_{term}"] = term.lower() not in answer_lower

    return results


def rule_based_score(answer: str, trace: list[str], test_case: dict) -> dict:
    """Run all rule-based checks and compute a score."""
    gt = test_case.get("ground_truth", {})

    number_checks = check_numbers(answer, gt)
    mention_checks = check_mentions(answer, gt)
    tool_checks = check_tools(trace, test_case.get("expected_tools", []))
    forbidden_checks = check_must_not_contain(
        answer, test_case.get("must_not_contain", [])
    )

    # Compute pass/fail counts
    all_checks = {}
    all_checks.update({f"num_{k}": v["found"] for k, v in number_checks.items()})
    all_checks.update({f"mention_{k}": v for k, v in mention_checks.items()})
    all_checks.update({f"tool_{k}": v for k, v in tool_checks.items()})
    all_checks.update(forbidden_checks)

    total = len(all_checks)
    passed = sum(1 for v in all_checks.values() if v)
    score = (passed / total * 100) if total > 0 else 0

    return {
        "checks": all_checks,
        "passed": passed,
        "total": total,
        "score_pct": round(score, 1),
        "all_passed": passed == total,
    }


# ── Main evaluation runner ────────────────────────────────────────────

def run_single_test(agent, test_case: dict, use_llm_judge: bool = True) -> dict:
    """Run a single test case and return the result."""
    test_id = test_case["id"]
    query = test_case["query"]

    print(f"\n{'─' * 60}")
    print(f"  [{test_id}] {query}")
    print(f"{'─' * 60}")

    # Run the agent
    start = time.time()
    try:
        result = run_agent(agent, query)
        elapsed = time.time() - start
        answer = result.get("final_answer", "")
        trace = result.get("reasoning_trace", [])
        countries = result.get("countries", [])
        gatekeeper = result.get("gatekeeper_decision", "")
        print(f"  Gatekeeper: {gatekeeper}")
        print(f"  Answer length: {len(answer)} chars")
        print(f"  Time: {elapsed:.1f}s")
    except Exception as e:
        elapsed = time.time() - start
        answer = f"ERROR: {str(e)}"
        trace = []
        countries = []
        gatekeeper = "error"
        print(f"  ERROR: {str(e)}")

    # Rule-based scoring
    rule_result = rule_based_score(answer, trace, test_case)
    print(f"  Rule-based: {rule_result['passed']}/{rule_result['total']} checks passed ({rule_result['score_pct']}%)")

    # LLM judge scoring
    llm_result = None
    if use_llm_judge and gatekeeper != "error":
        print("  Running LLM judge...")
        llm_result = llm_judge(query, answer, test_case.get("ground_truth", {}))
        print(f"  LLM judge: {llm_result.get('total', '?')}/15 — {'PASS' if llm_result.get('pass') else 'FAIL'}")
        if llm_result.get("issues"):
            print(f"  Issues: {llm_result['issues']}")

    return {
        "test_id": test_id,
        "query": query,
        "category": test_case["category"],
        "answer": answer,
        "reasoning_trace": trace,
        "countries_detected": countries,
        "gatekeeper_decision": gatekeeper,
        "elapsed_seconds": round(elapsed, 1),
        "rule_based": rule_result,
        "llm_judge": llm_result,
        "overall_pass": (
            rule_result["all_passed"]
            and (llm_result is None or llm_result.get("pass", False))
        ),
    }


def run_evaluation(
    test_cases: list[dict],
    use_llm_judge: bool = True,
) -> dict:
    """Run the full evaluation suite."""
    print("=" * 60)
    print("WHO RAG Agent — Evaluation Suite")
    print(f"Test cases: {len(test_cases)}")
    print(f"LLM judge: {'enabled' if use_llm_judge else 'disabled'}")
    print("=" * 60)

    # Load agent once
    print("\nLoading agent...")
    agent = create_agent()
    print("Agent loaded.\n")

    results = []
    for tc in test_cases:
        result = run_single_test(agent, tc, use_llm_judge)
        results.append(result)

    # ── Summary ───────────────────────────────────────────────────────
    total = len(results)
    passed = sum(1 for r in results if r["overall_pass"])
    failed = total - passed

    # Category breakdown
    categories = {}
    for r in results:
        cat = r["category"]
        if cat not in categories:
            categories[cat] = {"total": 0, "passed": 0}
        categories[cat]["total"] += 1
        if r["overall_pass"]:
            categories[cat]["passed"] += 1

    # Average scores
    rule_scores = [r["rule_based"]["score_pct"] for r in results]
    avg_rule = sum(rule_scores) / len(rule_scores) if rule_scores else 0

    llm_scores = [
        r["llm_judge"]["total"]
        for r in results
        if r["llm_judge"] and r["llm_judge"]["total"] >= 0
    ]
    avg_llm = sum(llm_scores) / len(llm_scores) if llm_scores else 0

    # Average response time
    times = [r["elapsed_seconds"] for r in results]
    avg_time = sum(times) / len(times) if times else 0

    summary = {
        "timestamp": datetime.now().isoformat(),
        "total_tests": total,
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / total * 100, 1) if total > 0 else 0,
        "avg_rule_score": round(avg_rule, 1),
        "avg_llm_score": round(avg_llm, 1),
        "avg_response_time": round(avg_time, 1),
        "category_breakdown": categories,
        "results": results,
    }

    # Print summary
    print("\n" + "=" * 60)
    print("EVALUATION SUMMARY")
    print("=" * 60)
    print(f"  Pass rate: {passed}/{total} ({summary['pass_rate']}%)")
    print(f"  Avg rule-based score: {summary['avg_rule_score']}%")
    if use_llm_judge:
        print(f"  Avg LLM judge score: {summary['avg_llm_score']}/15")
    print(f"  Avg response time: {summary['avg_response_time']}s")
    print(f"\n  Category breakdown:")
    for cat, stats in categories.items():
        print(f"    {cat}: {stats['passed']}/{stats['total']}")

    # Print failures
    failures = [r for r in results if not r["overall_pass"]]
    if failures:
        print(f"\n  Failed tests ({len(failures)}):")
        for r in failures:
            print(f"    [{r['test_id']}] {r['query'][:60]}")
            if r["llm_judge"] and r["llm_judge"].get("issues"):
                print(f"      → {r['llm_judge']['issues'][:100]}")

    return summary


def save_results(summary: dict, output_dir: str = "evaluation"):
    """Save evaluation results to files."""
    output_path = Path(output_dir)
    output_path.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Full results as JSON
    json_path = output_path / f"eval_results_{timestamp}.json"
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
    print(f"\nResults saved to: {json_path}")

    # Human-readable summary
    txt_path = output_path / f"eval_summary_{timestamp}.txt"
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write("WHO RAG Agent — Evaluation Summary\n")
        f.write(f"Date: {summary['timestamp']}\n")
        f.write("=" * 60 + "\n\n")
        f.write(f"Pass rate: {summary['passed']}/{summary['total_tests']} ({summary['pass_rate']}%)\n")
        f.write(f"Avg rule-based score: {summary['avg_rule_score']}%\n")
        f.write(f"Avg LLM judge score: {summary['avg_llm_score']}/15\n")
        f.write(f"Avg response time: {summary['avg_response_time']}s\n\n")

        f.write("Category breakdown:\n")
        for cat, stats in summary["category_breakdown"].items():
            f.write(f"  {cat}: {stats['passed']}/{stats['total']}\n")

        f.write("\n" + "=" * 60 + "\n")
        f.write("DETAILED RESULTS\n")
        f.write("=" * 60 + "\n")

        for r in summary["results"]:
            f.write(f"\n[{r['test_id']}] {r['query']}\n")
            f.write(f"  Category: {r['category']}\n")
            f.write(f"  Overall: {'PASS' if r['overall_pass'] else 'FAIL'}\n")
            f.write(f"  Rule-based: {r['rule_based']['passed']}/{r['rule_based']['total']} ({r['rule_based']['score_pct']}%)\n")
            if r["llm_judge"]:
                lj = r["llm_judge"]
                f.write(f"  LLM judge: accuracy={lj.get('accuracy')}, completeness={lj.get('completeness')}, grounding={lj.get('grounding')}, total={lj.get('total')}/15\n")
                if lj.get("issues"):
                    f.write(f"  Issues: {lj['issues']}\n")
            f.write(f"  Time: {r['elapsed_seconds']}s\n")
            f.write(f"  Answer: {r['answer'][:200]}...\n")

    print(f"Summary saved to: {txt_path}")
    return json_path, txt_path


# ── CLI ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run WHO RAG Agent evaluation")
    parser.add_argument("--category", type=str, help="Run only one category")
    parser.add_argument("--id", type=str, help="Run a single test by ID")
    parser.add_argument("--skip-llm", action="store_true", help="Skip LLM judge (faster)")
    args = parser.parse_args()

    if args.id:
        tc = get_by_id(args.id)
        if tc is None:
            print(f"Test ID '{args.id}' not found.")
            sys.exit(1)
        test_cases = [tc]
    elif args.category:
        test_cases = get_by_category(args.category)
        if not test_cases:
            print(f"Category '{args.category}' not found.")
            sys.exit(1)
    else:
        test_cases = GROUND_TRUTH

    use_llm = not args.skip_llm
    summary = run_evaluation(test_cases, use_llm_judge=use_llm)
    save_results(summary)
