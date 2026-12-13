"""Merge result folders from several machines into one and check that they can be compared.

Each person runs disjoint shards into their own `results/final` and scores it there. This copies every finished run,
its SWE-bench logs and its resolved status into one folder, and refuses to mix runs from different code or prompts.

    python -m mabench.merge results/final_zhenjie results/final_luke results/final_haotian --out results/final
"""
import argparse
import filecmp
import json
import shutil
from collections import defaultdict
from pathlib import Path


class MergeError(Exception):
    pass


def _scored(src: Path) -> dict:
    """{label: instance ids the harness saw}; empty patches are submitted and count as unresolved."""
    out = {}
    for f in src.glob("*__*.mabench_*.json"):
        out[f.name.split(".")[0]] = set(json.loads(f.read_text()).get("submitted_ids", []))
    return out


def _spend(path: Path) -> float:
    if not path.exists():
        return 0.0
    return sum(json.loads(l)["usd"] for l in path.read_text().splitlines() if l.strip())


def merge(sources, out) -> dict:
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        raise MergeError(f"{out} is not empty; merge into a new folder")
    commits, versions, resolved = set(), defaultdict(set), defaultdict(set)
    report = {"sources": [], "runs": 0, "unscored": [], "errors_only": [], "spend_usd": {}}
    cells = {}
    for src in map(Path, sources):
        if not (src / "resolved.json").exists():
            raise MergeError(f"{src} has no resolved.json; run `python -m mabench.evaluate {src}` there first")
        scored = _scored(src)
        for label, ids in json.loads((src / "resolved.json").read_text()).items():
            resolved[label].update(ids)
        for f in sorted(src.glob("*/*/*/result.json")):
            r = json.loads(f.read_text())
            key = (r["system"], str(r["budget"]), r["instance_id"])
            if key in cells:
                raise MergeError(f"{'/'.join(key)} appears in both {cells[key]} and {src}")
            if r.get("git_dirty") is not False:
                raise MergeError(f"{f} was produced from a dirty or unknown checkout")
            cells[key] = src
            commits.add(r.get("git_commit"))
            versions[r["system"]].add(r.get("prompt_version"))
            if r["instance_id"] not in scored.get(f"{key[0]}__{key[1]}", set()):
                report["unscored"].append("/".join(key))
        for f in sorted(src.glob("*/*/*/error.json")):
            if not f.with_name("result.json").exists():
                report["errors_only"].append(f"{src.name}:{'/'.join(f.parent.parts[-3:])}")
        report["sources"].append(str(src))
        report["spend_usd"][str(src)] = round(_spend(src / "spend.jsonl"), 2)
    if len(commits) > 1:
        raise MergeError(f"runs come from different commits: {sorted(map(str, commits))}")
    mixed = {s: sorted(v) for s, v in versions.items() if len(v) > 1}
    if mixed:
        raise MergeError(f"different prompt versions for the same system: {mixed}")

    out.mkdir(parents=True, exist_ok=True)
    for key, src in cells.items():
        shutil.copytree(src.joinpath(*key), out.joinpath(*key))
    for src in map(Path, sources):
        logs = src / "logs" / "run_evaluation"
        for case in logs.glob("*/*/*"):
            dest = out / case.relative_to(src)
            if dest.exists():
                if case.is_file() and not filecmp.cmp(case, dest, shallow=False):
                    raise MergeError(f"{case} differs from an earlier copy")
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if case.is_dir() else shutil.copy2)(case, dest)
        if (src / "spend.jsonl").exists():
            shutil.copy2(src / "spend.jsonl", out / f"spend_{src.name}.jsonl")
    (out / "resolved.json").write_text(json.dumps({k: sorted(v) for k, v in sorted(resolved.items())}, indent=1))
    report.update(runs=len(cells), git_commit=next(iter(commits), None),
                  prompt_versions={s: next(iter(v)) for s, v in sorted(versions.items())},
                  spend_total_usd=round(sum(report["spend_usd"].values()), 2))
    (out / "merge.json").write_text(json.dumps(report, indent=1))
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("sources", nargs="+")
    p.add_argument("--out", required=True)
    a = p.parse_args()
    try:
        report = merge(a.sources, a.out)
    except MergeError as e:
        raise SystemExit(f"merge refused: {e}") from None
    print(f"{report['runs']} runs from {len(report['sources'])} folders, commit {report['git_commit']}, "
          f"spend ${report['spend_total_usd']:.2f}")
    print("prompt versions:", report["prompt_versions"])
    for k in ("unscored", "errors_only"):
        if report[k]:
            print(f"{k} ({len(report[k])}): {', '.join(report[k][:10])}")


if __name__ == "__main__":
    main()
