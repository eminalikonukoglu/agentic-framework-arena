"""Komut satırı girişi: varsayılan stdio, `--http` ile streamable HTTP."""

from __future__ import annotations

import argparse
import logging
import sys

from arena_mcp import config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arena_mcp",
        description=(
            "Agentic Arena MCP sunucusu (JSON-RPC 2.0). Varsayılan: stdio taşıyıcısı; "
            "`--http` ile streamable HTTP modu (ARENA_MCP_PORT, vars. 8081)."
        ),
    )
    parser.add_argument(
        "--http",
        action="store_true",
        help="stdio yerine streamable HTTP taşıyıcısında dinle (POST /mcp).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="HTTP dinleme limanı (ARENA_MCP_PORT ortam değişkenini geçersiz kılar).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")

    # Geç import: araçlar yalnız sunucu başlarken kurulur.
    from arena_mcp.server import McpServer

    server = McpServer()
    if args.http:
        from arena_mcp.http import run_http

        run_http(server, port=args.port)
        return 0
    from arena_mcp.stdio import run_stdio

    run_stdio(server)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
