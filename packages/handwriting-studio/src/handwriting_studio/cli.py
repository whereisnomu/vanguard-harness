"""Command line entry point for Handwriting Studio."""
import argparse
from importlib.resources import files
import json
from pathlib import Path

from .core.cli import add_commands, run


def main(argv=None):
    parser = argparse.ArgumentParser(prog="handwriting-studio", description=__doc__)
    commands = add_commands(parser)
    serve = commands.add_parser("serve", help="Open the local review interface")
    serve.add_argument("--port", type=int, default=8765, help="Loopback port, or 0 for an available port")
    skill = commands.add_parser("skill", help="Export the portable Agent Skill")
    skill.add_argument("--output", required=True, help="New directory outside Git")
    args = parser.parse_args(argv)
    if args.onboard_command == "skill":
        from .core.bank import new_output
        try:
            resource = files("handwriting_studio").joinpath("assets/skills/handwriting-studio/SKILL.md")
            if resource.is_file():
                data = resource.read_bytes()
            else:
                data = (Path(__file__).resolve().parents[2] / "skills/handwriting-studio/SKILL.md").read_bytes()
            target = new_output(args.output)
            with (target / "SKILL.md").open("xb") as stream:
                stream.write(data)
            print(json.dumps({"skill": str(target)}, ensure_ascii=False))
            return 0
        except (ValueError, OSError) as exc:
            parser.exit(2, f"Ошибка: {exc}\n")
    if args.onboard_command == "serve":
        if not 0 <= args.port <= 65535:
            parser.error("port must be between 0 and 65535")
        from .web.server import serve_local
        return serve_local(args.port)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())