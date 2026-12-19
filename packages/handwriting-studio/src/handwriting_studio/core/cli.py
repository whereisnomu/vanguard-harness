"""Local handwriting onboarding CLI. See the accompanying workflow guide."""

import json
import sys

from .bank import extract_freeform, extract_pages, export_bank, new_output, read_json, write_json
from .layout import make_layout, worksheet_svg


def add_commands(parser):
    commands = parser.add_subparsers(dest="onboard_command", required=True)
    sheet = commands.add_parser("sheet", help="Create printable SVG pages and their cell map")
    sheet.add_argument("--output", required=True, help="New directory outside Git")
    sheet.add_argument("--set", choices=("basic", "full"), default="full")
    sheet.add_argument("--repeats", type=int, default=1)
    extract = commands.add_parser("extract", help="Extract worksheet crops from selected photos")
    extract.add_argument("--layout", required=True)
    extract.add_argument("--page", action="append", required=True, metavar="NUMBER=IMAGE")
    extract.add_argument("--corners", help="Optional JSON mapping page numbers to ordered mark centers")
    extract.add_argument("--output", required=True)
    freeform = commands.add_parser("freeform", help="Propose word crops from a selected scan")
    freeform.add_argument("--image", required=True)
    freeform.add_argument(
        "--transcript", help="Optional JSON array of lines; otherwise label proposed crops manually"
    )
    freeform.add_argument("--output", required=True)
    export = commands.add_parser("export", help="Build a bank from explicitly accepted crops")
    export.add_argument("--session", required=True)
    export.add_argument("--decisions", required=True)
    export.add_argument("--output", required=True)
    export.add_argument("--text", help="Optional preview text, using only accepted labels")
    export.add_argument("--seed", type=int, default=19)
    return commands


def run(args, *, renderer=None):
    try:
        if args.onboard_command == "sheet":
            layout = make_layout(set_name=args.set, repeats=args.repeats)
            target = new_output(args.output)
            write_json(target / "layout.json", layout)
            for page in layout["pages"]:
                with (target / f"sheet-{page['number']:03d}.svg").open("x", encoding="utf-8") as stream:
                    stream.write(worksheet_svg(layout, page["number"]))
            result = {"pages": len(layout["pages"]), "samples": sum(len(p["cells"]) for p in layout["pages"])}
        elif args.onboard_command == "extract":
            pages = {}
            for value in args.page:
                number, sep, path = value.partition("=")
                if not sep or not number.isdecimal() or not path or int(number) in pages:
                    raise ValueError("Use unique --page NUMBER=IMAGE arguments")
                pages[int(number)] = path
            corners = read_json(args.corners) if args.corners else None
            if corners is not None:
                if not isinstance(corners, dict) or any(not k.isdecimal() for k in corners):
                    raise ValueError("Corners must be a mapping by page number")
                corners = {int(k): v for k, v in corners.items()}
            result = extract_pages(read_json(args.layout), pages, args.output, corners=corners)
        elif args.onboard_command == "freeform":
            result = extract_freeform(
                args.image, read_json(args.transcript) if args.transcript else None, args.output
            )
        else:
            result = export_bank(
                args.session, read_json(args.decisions), args.output, text=args.text, seed=args.seed, renderer=renderer
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(f"Ошибка: {exc}", file=sys.stderr)
        return 2
