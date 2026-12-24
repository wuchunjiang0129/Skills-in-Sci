"""Read-only triage for Chinese report PDFs and optional TeX logs. Python 3.8+."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET


def scan_log(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    pattern = re.compile(
        r"^! |undefined (references|citations)|(?:reference|citation).*undefined"
        r"|Missing character:|Overfull \\[hv]box|Rerun to get|multiply defined"
        r"|Label\(s\) may have changed|Font Warning:", re.I)
    return [line.strip() for line in text.splitlines() if pattern.search(line)]


def scan_pdf(path, cutoff):
    exe = shutil.which("pdftotext")
    if not exe:
        raise RuntimeError("缺少 Poppler 的 pdftotext，请安装或加入 PATH。")
    result = subprocess.run([exe, "-enc", "UTF-8", "-bbox", str(path.resolve()), "-"],
                            capture_output=True, timeout=120, check=False)
    if result.returncode or not result.stdout:
        raise RuntimeError(result.stderr.decode("utf-8", "replace") or "无法读取 PDF")
    pages = ET.fromstring(result.stdout).findall(".//{*}page")
    if not pages:
        raise RuntimeError("没有可解析的页面。")
    print(f"共 {len(pages)} 页。下列页码为 PDF 页序，正文尾部按文字框估算。")
    alerts = []
    for i, page in enumerate(pages, 1):
        h = float(page.attrib["height"])
        words = [(float(w.attrib["yMax"]) / h, "".join(w.itertext()).strip())
                 for w in page.findall(".//{*}word")]
        body = [(y, word) for y, word in words if word and
                not (y > .91 and re.fullmatch(r"[-—]?\d+[-—]?", word))]
        if not body:
            alerts.append(f"第 {i} 页未提取到正文，请查看是否为扫描页、插图或空页。")
            continue
        blank = max(0, 1 - max(y for y, _ in body))
        if blank >= cutoff:
            alerts.append(f"第 {i} 页底部约 {blank:.0%} 未见文字，需结合图片、封面和末页判断。")
        text = "".join(word for _, word in body)
        for marker in ("??", "（大纲）", "写作计划与提交要求", "示例题目", "待补充"):
            if marker in text:
                alerts.append(f"第 {i} 页请核对“{marker}”。")
    return alerts


def main():
    parser = argparse.ArgumentParser(description="标出待人工复查的页面和编译警告，不修改文件。")
    parser.add_argument("pdf", type=Path)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--blank", type=float, default=.25,
                        help="页底无文字区域的提示阈值，默认 0.25")
    args = parser.parse_args()
    if not 0 < args.blank < 1:
        parser.error("--blank 应介于 0 和 1 之间")
    try:
        alerts = scan_pdf(args.pdf, args.blank)
        if args.log:
            alerts.extend(scan_log(args.log))
    except (OSError, RuntimeError, ET.ParseError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"检查未完成：{exc}", file=sys.stderr)
        return 2
    for msg in alerts:
        print(msg)
    print(f"发现 {len(alerts)} 条待核对提示。仍需查看渲染页面并核对原始文献。")
    return 1 if alerts else 0


if __name__ == "__main__":
    sys.exit(main())
