"""Compare Python and Rust search on an isolated, reproducible corpus."""

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from vanguard.agents import private
from vanguard.code_search import _search_code, search_code
from vanguard.native_search import make_scanner, rust_available


def compare(operation, repeat):
    expected = operation("python")
    if operation("rust") != expected:
        raise RuntimeError("Python and Rust results differ")
    samples = {"python": [], "rust": []}
    for iteration in range(repeat):
        for engine in (("python", "rust") if iteration % 2 == 0 else ("rust", "python")):
            start = time.perf_counter()
            operation(engine)
            samples[engine].append(time.perf_counter() - start)
    medians = {engine: statistics.median(values) for engine, values in samples.items()}
    return expected, {"python_ms": round(medians["python"] * 1000, 3),
                      "rust_ms": round(medians["rust"] * 1000, 3),
                      "python_over_rust": round(medians["python"] / medians["rust"], 3)}


def source_checkout(repeat):
    root = Path(__file__).resolve().parents[1]
    scopes = sorted(path.relative_to(root).as_posix() for path in (root / "src" / "vanguard").glob("*.py")
                    if not private(path.relative_to(root).as_posix().casefold()))
    result = {}
    for query in ("__vanguard_absent_benchmark_91__", "search_code", "def "):
        def search(engine):
            return search_code(root, scopes, query, private=private, engine=engine)

        expected, timings = compare(search, repeat)
        result[query] = {"files": expected["files"], "bytes": expected["bytes_read"],
                         "matches": len(expected["matches"]), "reasons": expected["reasons"], **timings}
    return result


def compare_handles(root, scopes, query, repeat):
    """Measure ancestry reuse separately from the scanner choice."""
    configurations = [(engine, reuse) for engine in ("python", "rust") for reuse in (False, True)]

    def search(configuration):
        engine, reuse = configuration
        if reuse:
            return search_code(root, scopes, query, private=private, engine=engine)
        return _search_code(root, scopes, query, private=private, engine=engine, reuse_directories=False)

    expected = search(configurations[0])
    if any(search(configuration) != expected for configuration in configurations[1:]):
        raise RuntimeError("Search results differ across configurations")
    samples = {configuration: [] for configuration in configurations}
    for iteration in range(repeat):
        for configuration in configurations if iteration % 2 == 0 else reversed(configurations):
            start = time.perf_counter()
            search(configuration)
            samples[configuration].append(time.perf_counter() - start)
    return {f"{engine}_{'reuse' if reuse else 'original'}_ms": round(statistics.median(values) * 1000, 3)
            for (engine, reuse), values in samples.items()}


def source_handles(repeat):
    root = Path(__file__).resolve().parents[1]
    scopes = sorted(path.relative_to(root).as_posix() for path in (root / "src" / "vanguard").glob("*.py")
                    if not private(path.relative_to(root).as_posix().casefold()))
    return {query: compare_handles(root, scopes, query, repeat)
            for query in ("__vanguard_absent_benchmark_91__", "search_code", "def ")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--files", type=int, default=96)
    parser.add_argument("--bytes-per-file", type=int, default=49152)
    parser.add_argument("--repeat", type=int, default=7)
    parser.add_argument("--source-checkout", action="store_true", help="Measure this checkout's Python sources")
    parser.add_argument("--compare-handles", action="store_true", help="Compare original and reused ancestry")
    args = parser.parse_args()
    marker = b"\nbenchmark_needle\n"
    if not (1 <= args.files <= 200 and 128 <= args.bytes_per_file <= 2 * 1024 * 1024 - len(marker)
            and args.files * (args.bytes_per_file + 1) + len(marker) - 1 <= 8 * 1024 * 1024
            and args.repeat >= 1):
        parser.error("Corpus must fit search limits and repeat must be positive.")
    if not rust_available():
        parser.error("Build the Rust library first with tools/build_native_search.py.")
    if args.source_checkout:
        print(json.dumps(source_handles(args.repeat) if args.compare_handles else source_checkout(args.repeat), indent=2))
        return

    with tempfile.TemporaryDirectory(prefix="vanguard-search-bench-") as temporary:
        root = Path(temporary)
        scopes, buffers = [], []
        row = "def process_item(value): return value + 'данные'\n".encode()
        for index in range(args.files):
            name = f"file_{index:03}.py"
            content = (row * (args.bytes_per_file // len(row) + 1))[:args.bytes_per_file]
            # Keep the byte boundary valid UTF-8 and reserve a final line for the match.
            content = content.decode("utf-8", errors="ignore").encode()
            content += marker if index == args.files - 1 else b"\n"
            (root / name).write_bytes(content)
            scopes.append(name)
            buffers.append(bytearray(content))

        result = {"files": args.files, "bytes": sum(map(len, buffers)), "repeat": args.repeat, "cases": {}}
        for query in ("absent_needle", "benchmark_needle"):
            if args.compare_handles:
                result["cases"][query] = compare_handles(root, scopes, query, args.repeat)
                continue
            scanners = {engine: make_scanner(engine, query) for engine in ("python", "rust")}

            def scan(engine):
                return [scanners[engine](buffer, 41)[0] for buffer in buffers]

            def search(engine):
                return search_code(root, scopes, query, private=private, engine=engine)

            case = {}
            for label, operation in (("scan", scan), ("end_to_end", search)):
                _, case[label] = compare(operation, args.repeat)
            result["cases"][query] = case
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
