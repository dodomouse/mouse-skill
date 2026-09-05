#!/usr/bin/env python3
"""Generate the deterministic one-page Chinese PDF used by real Provider E2E."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path


TEXT = "\u4e1a\u52a1\u89c4\u5219\uff1a\u542f\u52a8\u91c7\u96c6\u5fc5\u987b\u7531 AcquisitionService.start \u9a8c\u8bc1\u3002\u6d41\u7a0b\uff1a\u7533\u8bf7\u3001\u9a8c\u8bc1\u3001\u6267\u884c\u3001\u8bb0\u5f55\u3002"
EXPECTED_PDF_SHA256 = "88aa2161c6ac7f9b97b711b53d8340fb00265e527381814e03a8da04f53004da"
BUSINESS_RULE_MARKDOWN = (
    "# \u91c7\u96c6\u4e1a\u52a1\u89c4\u5219\n\n"
    "## \u542f\u52a8\u6761\u4ef6\n\n"
    "\u4e1a\u52a1\u5b9e\u4f53\u201c\u91c7\u96c6\u4efb\u52a1\u201d\u7531 `AcquisitionService.start` \u542f\u52a8\u3002"
    "\u542f\u52a8\u524d\u5fc5\u987b\u9a8c\u8bc1\u7533\u8bf7\u72b6\u6001\uff0c\u9a8c\u8bc1\u5931\u8d25\u65f6\u4e0d\u5f97\u6267\u884c\u3002\n\n"
    "## \u8bb0\u5f55\u8981\u6c42\n\n"
    "\u6bcf\u6b21\u6267\u884c\u90fd\u5fc5\u987b\u5199\u5165\u5ba1\u8ba1\u8bb0\u5f55\uff0c\u5e76\u5173\u8054[\u91c7\u96c6\u6d41\u7a0b](workflow.md)\u3002\n"
)
WORKFLOW_MARKDOWN = (
    "# \u91c7\u96c6\u6d41\u7a0b\n\n"
    "## \u7533\u8bf7\n\n\u64cd\u4f5c\u5458\u521b\u5efa\u91c7\u96c6\u7533\u8bf7\u3002\n\n"
    "## \u9a8c\u8bc1\n\n`AcquisitionService.start` \u68c0\u67e5\u7533\u8bf7\u72b6\u6001\u3002\n\n"
    "## \u6267\u884c\u4e0e\u8bb0\u5f55\n\n\u7cfb\u7edf\u6267\u884c\u91c7\u96c6\u5e76\u4fdd\u5b58\u5ba1\u8ba1\u8bb0\u5f55\u3002\n"
)


def _stream(value: bytes) -> bytes:
    return b"<< /Length " + str(len(value)).encode("ascii") + b" >>\nstream\n" + value + b"\nendstream"


def build_pdf(text: str = TEXT) -> bytes:
    # Content uses compact sequential CIDs.  A ToUnicode map gives every CID a
    # deterministic UTF-16BE mapping, so pypdf can recover Chinese without a
    # host font or a platform-specific PDF generator.
    characters = list(text)
    content_hex = "".join(f"{index:04X}" for index in range(1, len(characters) + 1))
    mappings = "\n".join(
        f"<{index:04X}> <{character.encode('utf-16-be').hex().upper()}>"
        for index, character in enumerate(characters, 1)
    )
    cmap = (
        "/CIDInit /ProcSet findresource begin\n"
        "12 dict begin\nbegincmap\n"
        "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n"
        "/CMapName /WuyongUnicode def\n/CMapType 2 def\n"
        "1 begincodespacerange\n<0000> <FFFF>\nendcodespacerange\n"
        f"{len(characters)} beginbfchar\n{mappings}\nendbfchar\n"
        "endcmap\nCMapName currentdict /CMap defineresource pop\nend\nend"
    ).encode("ascii")
    content = f"BT /F1 12 Tf 36 780 Td <{content_hex}> Tj ET".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 7 0 R >>",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /WuyongUnicode /Encoding /Identity-H /DescendantFonts [5 0 R] /ToUnicode 6 0 R >>",
        b"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /WuyongUnicode /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /DW 1000 >>",
        _stream(cmap),
        _stream(content),
    ]
    payload = bytearray(b"%PDF-1.7\n%\xE2\xE3\xCF\xD3\n")
    offsets = [0]
    for number, body in enumerate(objects, 1):
        offsets.append(len(payload))
        payload.extend(f"{number} 0 obj\n".encode("ascii"))
        payload.extend(body)
        payload.extend(b"\nendobj\n")
    xref = len(payload)
    payload.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    payload.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        payload.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    payload.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    return bytes(payload)


def write_document_project(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "business-rule.md").write_text(BUSINESS_RULE_MARKDOWN, encoding="utf-8")
    (root / "workflow.md").write_text(WORKFLOW_MARKDOWN, encoding="utf-8")
    pdf = root / "business-rule.pdf"
    pdf_bytes = build_pdf()
    if hashlib.sha256(pdf_bytes).hexdigest() != EXPECTED_PDF_SHA256:
        raise RuntimeError("deterministic Graphify PDF fixture identity drift")
    pdf.write_bytes(pdf_bytes)
    source = root / "source"
    source.mkdir(exist_ok=True)
    (source / "acquisition_service.py").write_text(
        "class AcquisitionService:\n"
        "    def start(self, request):\n"
        "        if not request.is_approved:\n"
        "            raise ValueError('request must be approved')\n"
        "        return {'status': 'started', 'audit': True}\n",
        encoding="utf-8",
    )
    return pdf


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, nargs="?")
    parser.add_argument("--project-root", type=Path)
    args = parser.parse_args()
    if args.project_root is not None:
        print(write_document_project(args.project_root))
        return 0
    if args.output is None:
        parser.error("output or --project-root is required")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(build_pdf())
    print(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
