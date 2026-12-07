#!/usr/bin/env python3
"""Build or verify the static TC 0.0.49 backend-efficiency documentation site."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE_MANIFEST = ROOT / "docs/site/backend-efficiency-sources.json"
DOCUMENTS = {
    "design": "docs/TC后端执行效率设计-0.0.49.md",
    "plan": "docs/TC开发计划-0.0.49.md",
}
REPOSITORY = "https://github.com/tangrb/tc-compiler"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], cwd=ROOT, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, check=False, timeout=30)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip())
    return result.stdout.decode("utf-8", "replace").strip()


def source_records() -> dict[str, dict[str, str]]:
    return {
        name: {"path": relative, "sha256": sha256(ROOT / relative)}
        for name, relative in DOCUMENTS.items()
    }


def check_sources() -> None:
    expected = json.loads(SOURCE_MANIFEST.read_text(encoding="utf-8"))
    if expected.get("schema") != 1 or expected.get("documents") != source_records():
        raise RuntimeError("documentation site source hashes are stale")


def source_url(commit: str, target: str) -> str:
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", target) or target.startswith("#"):
        return target
    path = target.split("#", 1)[0]
    if not path.endswith(".md"):
        return target
    resolved = (ROOT / "docs" / path).resolve()
    try:
        relative = resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return target
    fragment = target[len(path):]
    return f"{REPOSITORY}/blob/{commit}/{relative}{fragment}"


def inline(text: str, commit: str) -> str:
    pattern = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*|\[([^\]]+)\]\(([^)]+)\)")
    pieces: list[str] = []
    position = 0
    for match in pattern.finditer(text):
        pieces.append(html.escape(text[position:match.start()]))
        if match.group(1) is not None:
            pieces.append(f"<code>{html.escape(match.group(1))}</code>")
        elif match.group(2) is not None:
            pieces.append(f"<strong>{html.escape(match.group(2))}</strong>")
        else:
            label = html.escape(match.group(3))
            target = html.escape(source_url(commit, match.group(4)), quote=True)
            pieces.append(f'<a href="{target}">{label}</a>')
        position = match.end()
    pieces.append(html.escape(text[position:]))
    return "".join(pieces)


def table_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def render_markdown(text: str, commit: str) -> str:
    lines = text.splitlines()
    output: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
            continue
        if line.startswith("```"):
            language = line[3:].strip()
            index += 1
            code: list[str] = []
            while index < len(lines) and not lines[index].startswith("```"):
                code.append(lines[index])
                index += 1
            output.append(f'<pre><code class="language-{html.escape(language, quote=True)}">'
                          f'{html.escape(chr(10).join(code))}</code></pre>')
            index += 1
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            level = len(heading.group(1))
            output.append(f"<h{level}>{inline(heading.group(2), commit)}</h{level}>")
            index += 1
            continue
        if line.startswith("|") and index + 1 < len(lines) and \
                re.match(r"^\|?\s*:?-+", lines[index + 1]):
            headers = table_cells(line)
            output.append("<table><thead><tr>" + "".join(
                f"<th>{inline(cell, commit)}</th>" for cell in headers) +
                "</tr></thead><tbody>")
            index += 2
            while index < len(lines) and lines[index].startswith("|"):
                cells = table_cells(lines[index])
                output.append("<tr>" + "".join(
                    f"<td>{inline(cell, commit)}</td>" for cell in cells) + "</tr>")
                index += 1
            output.append("</tbody></table>")
            continue
        if line.startswith(">"):
            quote: list[str] = []
            while index < len(lines) and lines[index].startswith(">"):
                quote.append(lines[index][1:].lstrip())
                index += 1
            output.append(f"<blockquote>{inline(' '.join(quote), commit)}</blockquote>")
            continue
        if re.match(r"^[-*]\s+", line):
            output.append("<ul>")
            while index < len(lines) and re.match(r"^[-*]\s+", lines[index]):
                item = re.sub(r"^[-*]\s+", "", lines[index])
                output.append(f"<li>{inline(item, commit)}</li>")
                index += 1
            output.append("</ul>")
            continue
        if re.match(r"^\d+\.\s+", line):
            output.append("<ol>")
            while index < len(lines) and re.match(r"^\d+\.\s+", lines[index]):
                item = re.sub(r"^\d+\.\s+", "", lines[index])
                output.append(f"<li>{inline(item, commit)}</li>")
                index += 1
            output.append("</ol>")
            continue
        paragraph = [line.strip()]
        index += 1
        while index < len(lines) and lines[index].strip() and \
                not lines[index].startswith(("#", "|", ">", "```", "- ", "* ")) and \
                not re.match(r"^\d+\.\s+", lines[index]):
            paragraph.append(lines[index].strip())
            index += 1
        output.append(f"<p>{inline(' '.join(paragraph), commit)}</p>")
    return "\n".join(output)


STYLE = """
:root { color-scheme: light dark; --bg:#f6f7fb; --panel:#fff; --text:#172033;
  --muted:#5d6678; --line:#d9deea; --accent:#2457d6; --code:#eef1f7; }
@media (prefers-color-scheme: dark) { :root { --bg:#11151d; --panel:#181f2b;
  --text:#e7ebf3; --muted:#aab4c5; --line:#344055; --accent:#8cabff;
  --code:#222c3d; } }
* { box-sizing:border-box; } body { margin:0; background:var(--bg); color:var(--text);
  font:16px/1.75 system-ui,-apple-system,"Segoe UI",sans-serif; }
a { color:var(--accent); } header { background:var(--panel); border-bottom:1px solid var(--line);
  padding:1rem max(1rem,calc((100% - 1080px)/2)); display:flex; gap:1.5rem;
  align-items:center; flex-wrap:wrap; } header strong { font-size:1.15rem; }
nav { display:flex; gap:1rem; flex-wrap:wrap; } main { max-width:1080px; margin:auto;
  padding:2rem 1rem 4rem; } article,.card { background:var(--panel); border:1px solid
  var(--line); border-radius:14px; padding:1.5rem; } .grid { display:grid;
  grid-template-columns:repeat(auto-fit,minmax(260px,1fr)); gap:1rem; }
h1,h2,h3 { line-height:1.3; } h1 { margin-top:0; } h2 { margin-top:2.2rem;
  border-bottom:1px solid var(--line); padding-bottom:.35rem; } code { background:var(--code);
  border-radius:5px; padding:.1rem .3rem; font-family:ui-monospace,SFMono-Regular,monospace;
  font-size:.9em; } pre { overflow:auto; background:var(--code); padding:1rem;
  border-radius:10px; } pre code { padding:0; } table { width:100%; border-collapse:collapse;
  display:block; overflow:auto; margin:1rem 0; } th,td { border:1px solid var(--line);
  padding:.55rem .7rem; vertical-align:top; } th { background:var(--code); }
blockquote { border-left:4px solid var(--accent); margin:1rem 0; padding:.2rem 1rem;
  color:var(--muted); } .meta { color:var(--muted); font-size:.9rem; }
.pill { display:inline-block; border:1px solid var(--line); border-radius:999px;
  padding:.15rem .65rem; margin:.2rem .35rem .2rem 0; color:var(--muted); }
"""


def page(title: str, body: str, prefix: str = "") -> str:
    return ("<!doctype html>\n<html lang=\"zh-CN\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{html.escape(title)}</title><style>{STYLE}</style></head><body>"
            f"<header><strong>TC 0.0.49 设计文档</strong><nav>"
            f"<a href=\"{prefix}index.html\">概览</a>"
            f"<a href=\"{prefix}design.html\">设计说明书</a>"
            f"<a href=\"{prefix}plan.html\">开发计划</a></nav></header>"
            f"<main>{body}</main></body></html>\n")


def build(output: Path) -> None:
    check_sources()
    commit = git("rev-parse", "HEAD")
    branch = git("branch", "--show-current")
    generated_at = git("show", "-s", "--format=%cI", "HEAD")
    records = source_records()
    output.mkdir(parents=True, exist_ok=True)
    for name, relative in DOCUMENTS.items():
        content = render_markdown((ROOT / relative).read_text(encoding="utf-8"), commit)
        (output / f"{name}.html").write_text(page(
            "TC 0.0.49 " + ("设计说明书" if name == "design" else "开发计划"),
            f'<article class="meta"><div class="pill">分支：{html.escape(branch)}</div>'
            f'<div class="pill">提交：<code>{commit}</code></div>'
            f'<div class="pill">生成时间：{html.escape(generated_at)}</div>'
            f'<div class="pill">源 SHA-256：<code>{records[name]["sha256"]}</code></div></article>'
            f'<article>{content}</article>'), encoding="utf-8")
    cards = "".join(
        f'<a class="card" href="{name}.html"><h2>{label}</h2>'
        f'<p>{description}</p><code>{records[name]["sha256"]}</code></a>'
        for name, label, description in (
            ("design", "后端执行效率设计说明书", "能力矩阵、字段/复制、帧/调用、浮点、报告与失败关闭契约。"),
            ("plan", "后端执行效率开发计划", "M0a–M4、性能门槛、测试体系、G13 与交付要求。")))
    index = ("<h1>后端执行效率设计文档</h1><p class=\"meta\">本站点由仓库当前冻结文档生成，"
             "用作在线只读副本；权威来源仍是仓库中的 Markdown 文档。</p>"
             f'<div class="meta"><div class="pill">分支：{html.escape(branch)}</div>'
             f'<div class="pill">提交：<code>{commit}</code></div>'
             f'<div class="pill">生成时间：{html.escape(generated_at)}</div></div>'
             f'<div class="grid">{cards}</div>')
    (output / "index.html").write_text(page("TC 0.0.49 设计文档", index), encoding="utf-8")
    manifest = {"schema": 1, "branch": branch, "commit": commit,
                "generated_at": generated_at, "documents": records}
    (output / "sources.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.check:
            check_sources()
            print("backend-efficiency documentation sources: OK")
        else:
            build(args.output)
            print(f"backend-efficiency documentation site: {args.output}")
    except (OSError, ValueError, RuntimeError) as error:
        print(f"backend-efficiency documentation site: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
