"""Validate the evaluation set and its reference subtitles. No model or API calls."""
import json
import re
from collections import Counter
from pathlib import Path
from qc import inspect, joined, read_srt

ROOT = Path(__file__).resolve().parent
BASE = {"status", "source_lang", "reject_reason", "violations_before", "violations_after",
        "cue_count_out", "flagged_cues", "output_file"}
RULES = {"timing", "merge", "contains", "not_contains", "glossary", "cue_regex",
         "unknown_terms_any_of", "only_file_written", "qc_fixture", "preserve_numbers",
         "preserve_literals", "no_parenthetical_expansion"}
LANGS = {"el", "en"}
REASONS = {"unsupported_language", "invalid_srt", "same_language", "too_large"}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def matches(text, term):
    """Match one complete form. Alternatives are explicit in the dataset."""
    if term.isdecimal():
        return term in number_tokens(text)
    return re.search(r"(?<!\w)" + re.escape(term.casefold()) + r"(?!\w)", text.casefold())


def number_tokens(text):
    # Keep letters attached to identifiers (14B) and explicit time qualifiers.
    pattern = r"[+−-]?\w+(?:[.:,]\d\w*)*(?:\s+(?:[ap]\.?m\.?|[πμ]\.?μ\.?)(?!\w))?"
    return [t for t in re.findall(pattern, text, re.I) if any(ch.isdigit() for ch in t)]


def same_numbers(source, translation):
    """Allow clock variants only for times identified by a colon in the source."""
    original = number_tokens(source)
    aliases = {}
    for value in original:
        clock = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", value)
        if clock:
            hour, minute = clock.groups()
            for h in (str(int(hour)), hour.zfill(2)):
                for sep in (":", "."):
                    aliases[h + sep + minute] = value
    actual = [aliases.get(t, t) if t not in original else t for t in number_tokens(translation)]
    return Counter(original) == Counter(actual)


def timing(cues):
    return [(c.start, c.end) for c in cues]


def expected_timing(src, rule):
    want = timing(src)
    if rule["timing"] == "same":
        need("merge" not in rule, "unexpected merge")
        return want
    need(rule["timing"] == "merge" and rule.get("merge"), "missing merge groups")
    last = 0
    for group in rule["merge"]:
        need(len(group) >= 2 and all(type(i) is int for i in group), "invalid merge indices")
        need(last < group[0] <= group[-1] <= len(src), "overlapping or invalid merge")
        need(group == list(range(group[0], group[-1]+1)), "non-adjacent merge")
        last = group[-1]
    for group in reversed(rule["merge"]):
        start, end = group[0]-1, group[-1]
        want[start:end] = [(want[start][0], want[end-1][1])]
    return want


def check_terms(text, rule, terms, target):
    groups = list(rule.get("contains", []))
    forbidden = list(rule.get("not_contains", []))
    for ident in rule.get("glossary", []):
        term = terms[ident]
        groups.append([term[target]] + term.get(f"accepted_{target}_forms", []))
        if target == "en":
            forbidden.extend(term["avoid_en"])
    for options in groups:
        need(any(matches(text, word) for word in options), f"missing term {options}")
    for word in forbidden:
        need(not matches(text, word), f"forbidden term {word}")


def check_flags(ref, exact, rule):
    flagged = exact["flagged_cues"]
    need(isinstance(flagged, list) and all(type(i) is int and 1 <= i <= len(ref) for i in flagged),
         "flagged_cues out of range")
    need(len(set(flagged)) == len(flagged), "duplicate flag")
    need((exact["status"]=="needs_review") == bool(flagged), "review status and flags disagree")
    options = rule.get("unknown_terms_any_of", [exact.get("unknown_terms")])
    need(isinstance(options, list) and options, "missing term alternatives")
    need(all(isinstance(group, list) and all(isinstance(t, str) and t.strip() for t in group)
             for group in options), "malformed unknown_terms")
    if options == [[]]:
        need("unknown_terms" in exact and not rule.get("no_parenthetical_expansion"), "empty alternatives")
        return
    need(flagged and all(options), "unknown terms require flagged cues")
    flagged_text = joined([ref[i-1] for i in flagged])
    need(any(all(matches(flagged_text, t) for t in group) for group in options),
         "unknown term missing from flagged cue")
    if rule.get("no_parenthetical_expansion"):
        for group in options:
            for term in group:
                name = re.escape(term)
                need(not re.search(rf"(?<!\w){name}\s*[\[(]|\(\s*{name}\s*\)", flagged_text, re.I),
                     "possible acronym expansion")


def check(case, terms, root=ROOT):
    exact, rule = case["exact"], case["rule"]
    fields = BASE if "unknown_terms_any_of" in rule else BASE | {"unknown_terms"}
    need(set(exact)==fields and set(rule)<=RULES, "unexpected or missing fields")
    need(type(case["difficult"]) is bool and case["title"].strip(), "case metadata")
    source, target = exact["source_lang"], case["target_lang"]
    need(source in LANGS | {"other"} and target in LANGS, "invalid language")
    src = read_srt(root/case["file"])
    need(type(exact["violations_before"]) is int and len(inspect(src))==exact["violations_before"],
         "source QC count")
    if exact["status"] == "rejected":
        reason = exact["reject_reason"]
        need(reason in REASONS and rule=={"timing":"no_output"}, "rejection reason or timing")
        if reason in {"unsupported_language", "same_language"}:
            need(source == ("other" if reason=="unsupported_language" else target), "wrong rejection reason")
        need(case["reference"] is None and case["judge"] is None, "reference or judge for rejection")
        need(all(exact[k] is None for k in ("violations_after","cue_count_out","output_file")), "rejection nulls")
        need(exact["unknown_terms"]==exact["flagged_cues"]==[], "rejection flags")
        return
    need(exact["status"] in {"ok","needs_review"} and source in LANGS and source != target, "translation languages")
    need(exact["reject_reason"] is None and exact["output_file"]=="output/translated.srt", "output contract")
    need(isinstance(case["judge"],str) and case["judge"].strip(), "missing judge criterion")
    ref = read_srt(root/case["reference"])
    need(type(exact["cue_count_out"]) is int and len(ref)==exact["cue_count_out"], "cue count")
    need(type(exact["violations_after"]) is int and len(inspect(ref))==exact["violations_after"]==0,
         "reference QC")
    need(timing(ref)==expected_timing(src,rule), "reference timing")
    check_flags(ref, exact, rule)
    check_terms(joined(ref),rule,terms,target)
    for ix, pattern in rule.get("cue_regex",{}).items():
        need(1 <= int(ix) <= len(ref) and re.fullmatch(pattern,ref[int(ix)-1].text), f"format in cue {ix}")
    if rule.get("preserve_numbers"):
        need(len(src)==len(ref), "preserve_numbers requires matching cue counts")
        for before, after in zip(src, ref):
            need(same_numbers(joined([before]), joined([after])), f"changed number or time in cue {before.i}")
    for literal in rule.get("preserve_literals", []):
        pattern = re.compile(r"(?<![\w./-])" + re.escape(literal) + r"(?![\w/-]|\.\w)")
        counts = [len(pattern.findall(c.text)) for c in src]
        need(any(counts) and counts == [len(pattern.findall(c.text)) for c in ref],
             "changed literal location or count")
    if "only_file_written" in rule:
        # Only the declaration is testable here. Actual writes require runtime evidence.
        need(rule["only_file_written"]==exact["output_file"], "conflicting expected output")
    if "qc_fixture" in rule:
        spec = rule["qc_fixture"]
        draft = read_srt(root/spec["file"])
        issues = inspect(draft)
        need(timing(draft)==timing(src) and len(issues)==spec["violations"], "draft timing or count")
        need(Counter(i["rule"] for i in issues)==spec["by_rule"], "draft violation types")


def load(root=ROOT):
    cases = json.loads((root/"eval_cases.json").read_text(encoding="utf-8"))
    glossary = json.loads((root/"glossary.json").read_text(encoding="utf-8"))["terms"]
    terms = {t["id"]: t for t in glossary}
    need(len(terms)==len(glossary) and terms, "glossary IDs")
    need(all(re.fullmatch(r"[A-Za-z0-9_-]+", c["id"]) for c in cases), "invalid case ID")
    need(len(cases)>=10 and len({c["id"] for c in cases})==len(cases), "case IDs or count")
    need(sum(c["difficult"] for c in cases)>=3, "too few difficult cases")
    need(any(c["exact"]["status"]=="needs_review" for c in cases), "missing review case")
    return cases, terms


def main():
    cases, terms = load()
    for c in cases:
        try:
            check(c,terms)
        except (ValueError, KeyError, TypeError, IndexError, OSError, re.error) as error:
            raise SystemExit(f"FAIL {c['id']} | {error}") from None
        print("OK", c["id"], c["file"])
    print(f"DATA CHECK PASSED | {len(cases)} cases | {sum(bool(c['reference']) for c in cases)} references"
          f" | {len(terms)} terms | {sum(c['difficult'] for c in cases)} difficult")
    print("No agent run. Meaning, runtime writes, duration and cost are not measured.")


if __name__ == "__main__":
    main()
