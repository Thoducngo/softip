"""Exercise both conversion modes against local QA inputs and compare Word renders."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))
from document_compare import compare_pdf_render, compare_word
from pdf_to_word import convert_pdf

CASES = {
    "real-patent-03055": ("real", ("1-2026-03055",)),
    "3-2026-00428": ("real", ("3-2026-00428",)),
    "2-2023-00728": ("real", ("2-2023-00728",)),
    "42392": ("real", ("42392",)),
    "fixture-utility-publication": ("simulated", ()),
}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(output):
    baseline = read_json(ROOT / "qa/final_exe_qa2/documents.json")
    sources = {row["case"]: Path(row["source"]) for row in baseline}
    output.mkdir(parents=True, exist_ok=False)
    manifest, cases = [], []
    for case, (status, required) in CASES.items():
        source = sources[case]
        sha = digest(source)
        for mode in ("editable", "layout"):
            target = output / f"{case}-{mode}.docx"
            info = convert_pdf(source, target, mode)
            checks = compare_word(target, required=required if mode == "editable" else ())
            if digest(source) != sha:
                raise RuntimeError("PDF nguồn thay đổi trong lúc kiểm thử.")
            manifest.append({"module": mode, "case": case, "source": str(source), "file": str(target)})
            cases.append({"case": case, "fixture": status, "source_sha256": sha, **info, "structural": checks})
            print(case, mode, checks, flush=True)
    write_json(output / "documents.json", manifest)
    write_json(output / "conversion.json", cases)


def compare(output):
    cases = read_json(output / "conversion.json")
    rendered = read_json(output / "render_results.json")
    if len(cases) != len(rendered):
        raise RuntimeError("Thiếu kết quả render Word.")
    for case, row in zip(cases, rendered):
        if (case["case"], case["mode"]) != (row["case"], row["module"]):
            raise RuntimeError("Kết quả render sai thứ tự.")
        case["word_render"] = row["status"]
        if row["status"] == "PASS":
            case["visual"] = compare_pdf_render(row["source"], row["pdf"])
        print(case["case"], case["mode"], case["word_render"],
              case.get("visual", {}).get("rendered_pages"), flush=True)
    write_json(output / "comparison.json", cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=("prepare", "compare"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    (prepare if args.step == "prepare" else compare)(args.output.resolve())
