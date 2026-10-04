import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from scanner import TestSmellScanner
from reporter import format_console, format_csv
from detectors.sleepy_test import SleepyTestDetector
from detectors.fragile_locator import FragileLocatorDetector

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Detect test smells in Playwright JavaScript test files.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    scan_parser = subparsers.add_parser("scan", help="Scan a file or directory for test smells.")
    scan_parser.add_argument("path", help="Path to a .js file or a directory to scan.")
    scan_parser.add_argument("--format", choices=["console", "csv"], default="console", help="Output format.")
    scan_parser.add_argument("--output", default=None, help="Optional file path to write the report to.")

    return parser

def run_scan(args: argparse.Namespace) -> None:
    detectors = [SleepyTestDetector(), FragileLocatorDetector()]
    scanner = TestSmellScanner(detectors)
    report = scanner.scan_path(args.path)

    if args.format == "csv":
        output_text = format_csv(report)
    else:
        output_text = format_console(report)

    if args.output:
        Path(args.output).write_text(output_text, encoding="utf-8")
        print(f"Report written to {args.output}")
    else:
        print(output_text)
        
        # Decision 7: files a detector could not read are reported, never hidden.
    for detector in detectors:
        skipped = getattr(detector, "skipped_files", [])
        if skipped:
            print(f"{detector.get_smell_type()}: {len(skipped)} file(s) skipped (see warnings above)",
                  file=sys.stderr)


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "scan":
        run_scan(args)


if __name__ == "__main__":
    main()