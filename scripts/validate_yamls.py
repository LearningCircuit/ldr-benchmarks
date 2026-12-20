#!/usr/bin/env python3
"""
Validate community benchmark YAML submissions under results/.

Exit code:
    0 - all files OK
    1 - at least one file failed validation

Checks:
- File is valid YAML and a mapping at the top level
- Required top-level keys present: model, model_provider, search_engine, results
- results has `dataset` and at least one strategy sub-block
- Each strategy block has `accuracy` that parses
- Path matches `results/{dataset_slug}/{strategy_slug}/{search_engine}/{file}`
- Dataset + strategy + search_engine in the path match the YAML contents
- BrowseComp, xbench and Search Discovery accept summary data only
- No obviously sensitive strings (api key patterns, emails in notes)
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import TypedDict

try:
    import yaml
except ImportError:
    sys.exit("Missing dependency: pip install pyyaml")


class BenchmarkEntry(TypedDict):
    canonical_id: str
    path_slug: str
    accepted_names: set[str]
    restricted: bool


# Whitelist of supported benchmarks. Mirrors LDR's DatasetRegistry
# (src/local_deep_research/benchmarks/datasets/__init__.py). To add a
# new benchmark here, add its canonical_id to match LDR's registry,
# list the display names contributors may write in `results.dataset:`,
# set the path_slug used in results/{slug}/..., and set restricted=True
# if per-question examples must not be shared publicly.
BENCHMARKS: list[BenchmarkEntry] = [
    {
        "canonical_id": "simpleqa",
        "path_slug": "simpleqa",
        "accepted_names": {"simpleqa"},
        "restricted": False,
    },
    {
        "canonical_id": "browsecomp",
        "path_slug": "browsecomp",
        "accepted_names": {"browsecomp"},
        "restricted": True,
    },
    {
        "canonical_id": "xbench_deepsearch",
        "path_slug": "xbench-deepsearch",
        "accepted_names": {"xbench_deepsearch", "xbench-deepsearch", "xbenchdeepsearch"},
        "restricted": True,
    },
    {
        "canonical_id": "discovery",
        "path_slug": "discovery",
        "accepted_names": {"discovery", "Search Discovery"},
        "restricted": True,
    },
]


def lookup_benchmark(name: str) -> BenchmarkEntry | None:
    """Look up a benchmark whitelist entry by any accepted form of the name."""
    if not name:
        return None
    key = re.sub(r"[^a-z0-9]+", "", str(name).lower())
    # Try each entry's normalized accepted names + path_slug.
    for b in BENCHMARKS:
        candidates = b["accepted_names"] | {b["path_slug"], b["canonical_id"]}
        if any(re.sub(r"[^a-z0-9]+", "", c.lower()) == key for c in candidates):
            return b
    return None


REQUIRED_TOP_LEVEL = ["model", "model_provider", "search_engine", "results"]
RESERVED_RESULT_KEYS = {"dataset", "total_questions"}

# A subset or a different ordering has its own ID. Check both versions
# of each complete set against their known origin counts.
DISCOVERY_SETS = {
    "8fa53e402798bb1c": {"arxiv": 50, "wikipedia": 50},
    "74a416b91758267e": {"pubmed": 50, "openalex": 50},
    "d4e0dace65365cd4": {"arxiv": 50, "wikipedia": 50},
    "189f3823763a183b": {"pubmed": 50, "openalex": 50},
}

SENSITIVE_PATTERNS = [
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "OpenAI-style API key"),
    (re.compile(r"hf_[A-Za-z0-9]{20,}"), "Hugging Face token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key ID"),
    (re.compile(r"ghp_[A-Za-z0-9]{20,}"), "GitHub personal access token"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._-]{20,}"), "Bearer token"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "Email address"),
]


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")


def parse_accuracy(raw: object) -> bool:
    if raw is None:
        return False
    if isinstance(raw, int | float):
        return True
    return bool(re.search(r"[\d.]+", str(raw)))


# Mirror the summary exporter and the documented community template. A
# Discovery submission has no per-question fields or arbitrary nested blobs.
DISCOVERY_FIELDS = {
    "model", "model_provider", "quantization", "search_engine", "search_provider_version",
    "average_results_per_query", "contributor", "date_tested", "notes", "strategy",
}
DISCOVERY_SECTIONS = {
    "configuration": {
        "context_window", "context_window_unrestricted", "temperature", "max_tokens",
        "local_provider_context_window_size",
    },
    "hardware": {"gpu", "ram", "cpu"},
    "evaluator": {"model", "provider", "temperature"},
    "versions": {"ldr_version", "ollama_version", "searxng_version"},
    "test_details": {"date_tested", "rate_limiting_issues", "search_failures"},
}
DISCOVERY_METRICS = {
    "accuracy", "iterations", "questions_per_iteration", "avg_time_per_question",
    "total_tokens_used",
}


def summary_fields(block: object, allowed: set[str]) -> bool:
    return (
        isinstance(block, dict)
        and block.keys() <= allowed
        and not any(isinstance(v, dict | list | set | bytes) for v in block.values())
    )


def valid_discovery_metadata(data: dict) -> bool:
    fields = {k: v for k, v in data.items()
              if k not in DISCOVERY_SECTIONS and k not in {"results", "discovery"}}
    if not summary_fields(fields, DISCOVERY_FIELDS):
        return False
    for key in ("model", "model_provider", "search_engine"):
        if not isinstance(fields.get(key), str) or not fields[key].strip():
            return False
    for key in ("notes", "contributor"):
        if fields.get(key) is not None and not isinstance(fields[key], str):
            return False
    return all(
        data.get(key) is None or summary_fields(data[key], allowed)
        for key, allowed in DISCOVERY_SECTIONS.items()
    )


def valid_discovery_score(
    raw: object, total: int, counts: tuple[int, int] | None = None,
) -> bool:
    """A grid needs explicit graded counts. Older summaries may give just a score."""
    if isinstance(raw, int | float):
        return counts is None and not isinstance(raw, bool) and 0 <= raw <= 100
    if not isinstance(raw, str):
        return False
    value = raw.strip()
    fraction = r"(\d{1,3})\s*/\s*(\d{1,3})"
    if re.fullmatch(fraction, value):
        value = f"({value})"
    match = re.fullmatch(rf"(?:(\d{{1,3}}(?:\.\d+)?)\s*%\s*)?(?:\({fraction}\))?", value)
    if not match or (match[1] and float(match[1]) > 100):
        return False
    pct = float(match[1]) if match[1] else None
    if not match[2]:
        return counts is None and pct is not None
    correct, graded = int(match[2]), int(match[3])
    return (
        0 < graded <= total and correct <= graded
        and (counts is None or (pct is not None and counts == (correct, graded)))
        and (pct is None or abs(pct - 100 * correct / graded) <= 0.050001)
    )


def check_origin_counts(
    block: dict, total: int, expected: dict[str, int] | None,
) -> list[str]:
    """A strategy can report counts by source engine alongside its accuracy."""
    origins = block["by_origin"]
    if not isinstance(origins, dict) or not origins:
        return ["by_origin must map each source engine to its counts."]

    fields = {"questions", "graded", "correct", "source_checks", "source_matches"}
    sizes: dict[str, int] = {}
    graded = correct = 0
    for engine, counts in origins.items():
        if not isinstance(engine, str) or not re.fullmatch(r"[a-z0-9_]{1,64}", engine):
            return ["Invalid source engine under by_origin."]
        if (not isinstance(counts, dict) or set(counts) != fields
                or any(type(n) is not int or n < 0 for n in counts.values())):
            return ["Expected nonnegative integer counts for " + ", ".join(sorted(fields))]
        size = counts["questions"]
        if (size == 0 or not counts["correct"] <= counts["graded"] <= size
                or not counts["source_matches"] <= counts["source_checks"] <= size):
            return ["Inconsistent grade or source counts under by_origin."]
        sizes[engine] = size
        graded += counts["graded"]
        correct += counts["correct"]

    errors = []
    if sum(sizes.values()) != total:
        errors.append("by_origin question counts must sum to results.total_questions.")
    if expected is not None and sizes != expected:
        errors.append("by_origin must match the origins and sizes of the specified fixed set.")
    if not valid_discovery_score(block.get("accuracy"), total, (correct, graded)):
        errors.append("by_origin must match the graded accuracy, e.g. '75.0% (3/4)'.")
    return errors


def check_discovery_summary(data: dict) -> list[str]:
    """Keep live evidence private and validate optional question-set provenance."""
    errors = []
    if not valid_discovery_metadata(data):
        errors.append("Use only the Search Discovery summary fields without examples or settings.")
    expected = None
    if "discovery" in data:
        provenance = data["discovery"]
        if not isinstance(provenance, dict) or set(provenance) != {"mode", "set_id"}:
            return [*errors, "discovery must contain only mode and set_id."]
        if provenance["mode"] not in ("fixed", "live", "replay"):
            errors.append("discovery.mode must be fixed, live or replay.")
        set_id = provenance["set_id"]
        if not isinstance(set_id, str) or not re.fullmatch(r"[a-f0-9]{16}", set_id):
            errors.append("discovery.set_id must be a quoted 16-character hexadecimal string.")
        else:
            expected = DISCOVERY_SETS.get(set_id)

    results = data["results"]
    total = results.get("total_questions")
    if type(total) is not int or not 1 <= total <= 100:
        return [*errors, "Search Discovery requires 1 to 100 total_questions."]
    if expected and total != sum(expected.values()):
        errors.append("A full Search Discovery set ID requires the full question count.")
    for key, block in results.items():
        if key in RESERVED_RESULT_KEYS:
            continue
        if not isinstance(block, dict) or not summary_fields(
            {k: v for k, v in block.items() if k != "by_origin"}, DISCOVERY_METRICS,
        ):
            errors.append("Each Search Discovery strategy must contain only summary metrics.")
            continue
        if "by_origin" in block:
            errors.extend(check_origin_counts(block, total, expected))
        elif not valid_discovery_score(block.get("accuracy"), total):
            errors.append("Invalid Search Discovery accuracy or graded count.")
    return errors


def check_file(path: Path, results_root: Path) -> list[str]:
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except Exception as e:
        return [f"could not read file: {e}"]

    # Sensitive-string scan on raw text
    for pattern, label in SENSITIVE_PATTERNS:
        if pattern.search(text):
            errors.append(f"possible {label} found in file content")

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        return [*errors, f"invalid YAML: {e}"]
    if not isinstance(data, dict):
        return [*errors, "top-level YAML must be a mapping"]

    for key in REQUIRED_TOP_LEVEL:
        if key not in data:
            errors.append(f"missing required top-level key: {key}")

    results_block = data.get("results") or {}
    if not isinstance(results_block, dict):
        errors.append("results: must be a mapping")
        return errors

    # Alias matching strips punctuation, including YAML collection delimiters.
    name = results_block.get("dataset", "")
    dataset = name.strip() if isinstance(name, str) else ""
    if not isinstance(name, str):
        errors.append("results.dataset must be a string.")
    elif not dataset:
        errors.append("results.dataset is missing or empty")
    benchmark_entry = lookup_benchmark(dataset) if dataset else None
    if dataset and benchmark_entry is None:
        allowed = ", ".join(sorted(b["canonical_id"] for b in BENCHMARKS))
        errors.append(
            f"results.dataset '{dataset}' is not in the supported benchmark "
            f"whitelist. Allowed: {allowed}. To add a new benchmark, update "
            f"BENCHMARKS in scripts/validate_yamls.py."
        )

    if any(not isinstance(k, str) for k in results_block):
        return [*errors, "results keys must be strings."]
    strategy_blocks: list[str] = [
        k for k, v in results_block.items()
        if k not in RESERVED_RESULT_KEYS and isinstance(v, dict)
    ]
    if not strategy_blocks:
        errors.append("results has no strategy sub-block (expected at least one)")

    for strat in strategy_blocks:
        block = results_block[strat]
        if "accuracy" not in block:
            errors.append(f"results.{strat}.accuracy is missing")
        elif benchmark_entry and benchmark_entry["canonical_id"] == "discovery":
            # Checked together with the total and optional per-origin counts below.
            continue
        elif not parse_accuracy(block.get("accuracy")):
            errors.append(
                f"results.{strat}.accuracy could not be parsed: "
                f"{block.get('accuracy')!r}"
            )

    # Path convention: results/{dataset}/{strategy}/{search_engine}/{file}.yaml
    try:
        rel = path.resolve().relative_to(results_root.resolve())
    except ValueError:
        rel = None
        errors.append(
            f"file is not under results dir '{results_root}' — cannot verify "
            f"path convention results/{{dataset}}/{{strategy}}/{{search_engine}}/{{file}}.yaml"
        )
    if rel is not None:
        parts = rel.parts
        if len(parts) != 4:
            errors.append(
                f"path should be results/{{dataset}}/{{strategy}}/{{search_engine}}/{{file}}.yaml "
                f"(got depth {len(parts)})"
            )
        else:
            path_dataset, path_strategy, path_search, _ = parts
            expected_slug = benchmark_entry["path_slug"] if benchmark_entry else slugify(dataset)
            if dataset and expected_slug != path_dataset:
                errors.append(
                    f"path dataset '{path_dataset}' does not match results.dataset "
                    f"'{dataset}' (expected '{expected_slug}')"
                )
            if strategy_blocks:
                strategy_slugs = {slugify(s) for s in strategy_blocks}
                if slugify(path_strategy) not in strategy_slugs:
                    errors.append(
                        f"path strategy '{path_strategy}' does not match any strategy "
                        f"block in the file ({sorted(strategy_blocks)})"
                    )
            search_engine = str(data.get("search_engine", "")).strip()
            if search_engine and slugify(search_engine) != path_search:
                errors.append(
                    f"path search_engine '{path_search}' does not match "
                    f"search_engine '{search_engine}'"
                )

    # Restricted benchmarks must not contain examples
    if benchmark_entry and benchmark_entry["restricted"] and "examples" in data:
        errors.append(
            f"dataset '{benchmark_entry['canonical_id']}' is restricted — "
            f"per-question examples are not allowed for this benchmark. "
            f"Remove the 'examples:' block before submitting."
        )

    if benchmark_entry and benchmark_entry["canonical_id"] == "discovery":
        errors.extend(check_discovery_summary(data))

    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results-dir", default="results", type=Path)
    ap.add_argument("paths", nargs="*", type=Path,
                    help="Specific YAML files to check (default: all under results/)")
    args = ap.parse_args()

    if args.paths:
        yaml_files = [p for p in args.paths if p.suffix.lower() in {".yaml", ".yml"}]
    else:
        if not args.results_dir.exists():
            print(f"results dir not found: {args.results_dir}", file=sys.stderr)
            return 1
        yaml_files = (
            sorted(args.results_dir.rglob("*.yaml"))
            + sorted(args.results_dir.rglob("*.yml"))
        )

    if not yaml_files:
        print("no YAML files to validate")
        return 0

    failed = 0
    for path in yaml_files:
        errs = check_file(path, args.results_dir)
        if errs:
            failed += 1
            print(f"\n❌ {path}")
            for e in errs:
                print(f"   - {e}")
        else:
            print(f"✓ {path}")

    print(f"\n{len(yaml_files) - failed}/{len(yaml_files)} files valid")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
