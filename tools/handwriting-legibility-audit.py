#!/usr/bin/env python3
"""Command line entry for the page-level handwriting legibility audit.

Usage:
    python tools/handwriting-legibility-audit.py --manifest manifest.json --output audit-dir
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from vanguard.ink_legibility_audit import AuditError, run_audit, write_invalid_report  # noqa: E402


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Аудит растровых рукописных страниц: высота слов, интервалы, строки и края.")
    parser.add_argument("--manifest", required=True, help="Путь к JSON-манифесту страниц (UTF-8)")
    parser.add_argument("--output", required=True, help="Каталог для report.json, report.md и накладок PNG")
    args = parser.parse_args(argv)
    try:
        report = run_audit(args.manifest, args.output)
    except AuditError as exc:
        for error in exc.errors:
            print(f"Ошибка [{error.get('code')}]: {error.get('message')}", file=sys.stderr)
        write_invalid_report(args.manifest, args.output, exc.errors)
        return 2
    warnings = report["summary"]["warnings"]
    print(f"Готово: страниц {report['summary']['pages']}, предупреждений {warnings}. "
          f"Отчёт: {Path(args.output) / 'report.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
