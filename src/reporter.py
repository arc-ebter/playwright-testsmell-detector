import csv
import io
from collections import defaultdict

from colorama import Fore, Style, init

from models import ScanReport

init(autoreset=True)
def format_console(report: ScanReport) -> str:
    lines = []

    lines.append(f"{Fore.CYAN}Test Smell Scanner Report{Style.RESET_ALL}")
    lines.append(f"Total files scanned: {report.scanned_files}")
    lines.append(f"Total smells found: {report.total_smells_found}")
    lines.append("Summary by smell type:")
    for smell_type, count in report.smells_by_type.items():
        lines.append(f"  - {smell_type}: {count}")
    grouped = defaultdict(list)
    for result in report.results:
        grouped[result.file].append(result)

    severity_colors = {"high": Fore.RED, "medium": Fore.YELLOW, "low": Fore.GREEN}

    lines.append("\nFindings:")
    for file_path, findings in grouped.items():
        lines.append(f"\n{Fore.CYAN}{file_path}{Style.RESET_ALL}")
        for result in findings:
            color = severity_colors.get(result.severity, "")
            lines.append(
                f"  {color}[{result.severity.upper()}]{Style.RESET_ALL} "
                f"{result.smell_type}/{result.pattern_type} (line {result.line}): {result.code_snippet}"
            )

    lines.append(f"\nExecution time: {report.execution_time:.6f}s")

    return "\n".join(lines)

def format_csv(report: ScanReport) -> str:
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")

    writer.writerow(["file", "smell_type", "severity", "line", "pattern_type", "message", "code_snippet"])
    for result in report.results:
        writer.writerow([
            result.file,
            result.smell_type,
            result.severity.upper(),
            result.line,
            result.pattern_type,
            result.message,
            result.code_snippet,
        ])

    return output.getvalue()