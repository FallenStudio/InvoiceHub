"""Create a synthetic workspace ZIP from the same isolated builders used by the tests."""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

BUYER = "虚构购买方测试有限公司"
SELLER = "虚构销售方测试有限公司"
NOTES = """InvoiceHub 合成演练包，所有主体、发票、人员与银行资料均为虚构。
只在隔离的测试环境解压两份，留一份原样备查。不得提交到生产账套或申报系统。
按目录名称登记两家公司。各组为独立边界样本，并非同一本平衡账。
A01 购买方成本与报销同号尾号 17，疑似重复。与销售方开具同号尾号 19，属双方对票。
A02/A03 成本目录 101 份 XML 加同票 OFD 一份。共 101 个票号。
去重后未税 20300.00，税 2639.00，含税 22939.00。每页 50 行，正倒序并核对跨页选择。
B04/B05 仅在副本使用单页与双页 PDF。OFD 为解析样本，不能验收正式票面。
B07 审核表两张，001 已通过，002 借贷差 100.00，应阻断。请勿对外导入。
B09 6 月目录下有一张 7 月清单，空表不可猜月份。银行 7 月期末 78884.00，8 月期末 83000.00。
B11 工资两人，应发 10000.00，实发 8880.00。社保另样，单位 1282.57，个人 529.96。
独立样本里的社保 PDF 仅有前两个险种，不可与 Excel 合并重复计入。
SHA256SUMS 校验解压初始文件。重建或写入后只逐项比较应保持不变的文件。
"""


def populate(root: Path) -> None:
    import fitz
    from scripts.dev.generate_synthetic_release_fixture import _ofd_bytes, _pdf_bytes

    # Reuse only synthetic builders. Never collect a supplied source directory
    # or include any projections created by exercising the generated workspace.
    from test_bank_workpaper import write_statement_pdf
    from test_company_bank import _august, _july
    from test_company_payroll import _excel, _pdf
    from test_company_salary import workbook
    from test_company_vouchers import _company_folder
    from test_source_move import _deduction
    from test_summary_and_costs import _xml_invoice

    if any(root.iterdir()):
        raise ValueError("synthetic inputs need a new, empty directory")
    buyer, seller = root / BUYER, root / SELLER
    _company_folder(buyer)
    cost = buyer / "成本发票"
    expense = buyer / "费用报销"
    issued = seller / "开具发票"
    extra = root / "独立样本"
    for folder in (cost, expense, issued, extra, buyer / "银行流水"):
        folder.mkdir(parents=True)
    for i in range(17, 118):
        number = f"{10**19 + i}"
        amount, tax = ("300.00", "39.00") if i == 18 else ("200.00", "26.00")
        xml = _xml_invoice(number, SELLER, BUYER, [("S1", "2", amount, tax, "合成材料")])
        day = "2026-08-02" if i == 18 else f"2026-0{7 + i % 2}-{i % 28 + 1:02d}"
        data = xml.replace("2026-06-30", day).encode("utf-8")
        (cost / f"{number}.xml").write_bytes(data)
        if i in (17, 19):
            ((expense if i == 17 else issued) / f"{number}.xml").write_bytes(data)
    (cost / "10000000000000000018.ofd").write_bytes(_ofd_bytes())
    _deduction(buyer)
    write_statement_pdf(buyer / "银行流水/7月.pdf", _july())
    write_statement_pdf(buyer / "银行流水/8月.pdf", _august())
    workbook(buyer / "工资社保/工资.xlsx")
    _excel(buyer / "工资社保/8月社保.xlsx")
    _pdf(extra / "社保节选.pdf", one_cell_per_line=False)
    pdf = _pdf_bytes()
    (extra / "单页.pdf").write_bytes(pdf)
    with fitz.open(stream=pdf, filetype="pdf") as doc:
        doc.fullcopy_page(0)
        doc[1].insert_text((56, 400), "Synthetic page 2")
        doc.save(extra / "双页.pdf")
    (root / "演练说明.txt").write_text(NOTES, encoding="utf-8-sig")
    hashes = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n"
              for p in sorted(root.rglob("*")) if p.is_file()]
    (root / "SHA256SUMS").write_text("".join(hashes), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    if args.output.resolve().is_relative_to(root) or args.output.suffix.lower() != ".zip":
        parser.error("use a new .zip path outside the project")
    sys.path[:0] = [str(root), str(root / "src"), str(root / "tests")]
    with TemporaryDirectory() as temp:
        folder = Path(temp)
        populate(folder)
        with ZipFile(args.output, "x", compression=ZIP_DEFLATED) as archive:
            for item in sorted(folder.rglob("*")):
                if item.is_file():
                    archive.write(item, item.relative_to(folder).as_posix())
    print("Synthetic workspace:", args.output)


if __name__ == "__main__":
    main()
