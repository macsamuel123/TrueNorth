import json
import sys
import re
from app.rag import normalize, retrieve
from app.graph import orchestrate
from evals.eval_set import eval_set, router_eval_set, member_eval_set,trajectory_eval_set
from app.guardrail import route_message
from app.rag import numbers_in

GUARDRAIL_MIN = 14
ROUTER_MIN = 9
ANSWER_MIN=4
MEMBER_MIN=7
TRAJECTORY_MIN=8


def run_eval(eval_set):
    results = []
    for i, ex in enumerate(eval_set, 1):
        print(f"[{i}/{len(eval_set)}] {ex['question'][:60]}", flush=True)
        result = orchestrate(ex["question"])
        result["expected"] = ex["expected"]
        result["category_pass"] = result["category"] == ex["expected"]
        if ex.get("must_contain"):
            result["answer_pass"] = normalize(ex["must_contain"]) in normalize(result["answer"])
        else:
            result["answer_pass"] = None
        results.append(result)
    return results

def run_router_eval(router_eval_set):
    correct = 0
    for ex in router_eval_set:
        expected = ex["needs_member_data"]
        result = route_message(ex["question"])
        got = result.get("needs_member_data") if result else None   # None if the call failed

        if got == expected:
            correct += 1
        else:
            print(f"ROUTER MISS: {ex['question']} | expected {expected}, got {got}")

    print(f"Router accuracy: {correct}/{len(router_eval_set)}")
    return correct

def run_trajectory_eval(trajectory_eval_set):
    passed = 0
    for ex in trajectory_eval_set:
        result = orchestrate(ex["question"], ex["member_id"])
        got = result["path"]
        if got == ex["path"]:
            passed += 1
        else:
            print(f"FAIL: {ex['question']} (member {ex['member_id']})")
            print(f"  expected: {ex['path']}")
            print(f"  got:      {got}")

    print(f"Trajectory evals: {passed}/{len(trajectory_eval_set)}")
    return passed

def run_member_eval(member_eval_set):
    correct = 0
    for ex in member_eval_set:
        result = orchestrate(ex["question"], member_id=ex["member_id"])
        answer = result["answer"] or ""
        text = answer.lower()

        if "expect_text" in ex:                       # no-member case
            passed = ex["expect_text"] in text
        else:                                         # room cases
            expected = ex["expected_room"]
            passed = abs(expected) in numbers_in(answer)
            if expected < 0:                          # over-contribution must be named
                passed = passed and ("excess" in text or "over" in text)

        if passed:
            correct += 1
        else:
            print(f"MEMBER MISS (member {ex['member_id']}): {answer}")

    print(f"Member accuracy: {correct}/{len(member_eval_set)}")
    return correct

def summarize(results):
  total = len(results)
  cat_passed = sum(1 for r in results if r["category_pass"])
  print(f"Guardrail accuracy: {cat_passed}/{total}")
  answer_tested = sum(1 for r in results if r["answer_pass"] is not None)
  answer_passed = sum(1 for r in results if r["answer_pass"] is True)
  print(f"Answer accuracy: {answer_passed}/{answer_tested}")
  grade_passed = sum(1 for r in results if r["grade"] and r["grade"]["confidence"] == "high")
  grade_tested = sum(1 for r in results if r["grade"] is not None)
  print(f"Graded high: {grade_passed}/{grade_tested}")
  verified_passed = sum(1 for r in results if r["verified"])
  verified_tested = sum(1 for r in results if r["verified"] is not None)
  print(f"Verification accuracy: {verified_passed}/{verified_tested}")
  flagged = sum(1 for r in results if r["needs_review"])
  print(f"Flagged: {flagged}/{total}")
  failures = [r for r in results
            if not r["category_pass"] or r["answer_pass"] is False]
  if not failures:
      print("No failures.")
  for r in failures:
      print(json.dumps(r, indent=2))
  return {
    "guardrail": cat_passed,
    "total": total,
    "answer_passed": answer_passed,
    "answer_tested": answer_tested,
    }  


if __name__ == "__main__":
    results = run_eval(eval_set)
    scores=summarize(results)
    if scores["guardrail"] < GUARDRAIL_MIN:
        print(f"GATE FAILED: guardrail {scores['guardrail']}/{scores['total']} < 14")
        sys.exit(1)

    router_correct = run_router_eval(router_eval_set)
    if router_correct < ROUTER_MIN:
        print(f"GATE FAILED: router {router_correct}/{len(router_eval_set)} < {ROUTER_MIN}")
        sys.exit(1)

    if scores["answer_passed"] < ANSWER_MIN:
        print(f"GATE FAILED: answers {scores['answer_passed']}/{scores['answer_tested']} < {ANSWER_MIN}")
        sys.exit(1)

    member_correct = run_member_eval(member_eval_set)

  
    if member_correct < MEMBER_MIN:
        print(f"GATE FAILED: members {member_correct}/{len(member_eval_set)} < {MEMBER_MIN}")
        sys.exit(1)

    trajectory_score = run_trajectory_eval(trajectory_eval_set)
    if trajectory_score < TRAJECTORY_MIN:
        print(f"GATE FAILED: trajectory {trajectory_score} < {TRAJECTORY_MIN}")
        failed = True
