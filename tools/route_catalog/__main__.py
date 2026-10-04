"""CLI keeps network collection explicitly separate from offline auditing."""
import argparse
from pathlib import Path
import sys

from .catalog import audit


def main(argv=None):
    parser = argparse.ArgumentParser(description="Catálogo geométrico histórico; operación sin verificar.")
    commands = parser.add_subparsers(dest="command", required=True)
    offline = commands.add_parser("audit", help="Auditoría offline de todos los sentidos originales")
    collect = commands.add_parser("collect-evidence", help="Recuperación explícita de relaciones históricas OSM")
    for command in (offline, collect):
        command.add_argument("--source", type=Path, required=True)
        command.add_argument("--output", type=Path, required=True)
    offline.add_argument("--evidence", type=Path)
    offline.add_argument("--source-commit", help="Commit de origen declarado explícitamente (40 caracteres hex)")
    args = parser.parse_args(argv)
    try:
        if args.command == "audit":
            result = audit(args.source, args.output, args.evidence, source_commit=args.source_commit)
            for route in result["routes"]:
                print(f"{route['id']}: {route['status']}; operación sin verificar")
        else:
            from .collector import collect as collect_evidence
            result = collect_evidence(args.source, args.output)
            print(f"collected: {len(result['routes'])}; consultar collect-report.json para pendientes")
        return 0
    except (OSError, ValueError, RecursionError) as error:
        print(f"route_catalog: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
