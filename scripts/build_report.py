"""Собрать записку из содержания, схем, исходного кода и протоколов испытаний.

Зависимость: python-docx. Ключ --pdf обновляет оглавление и экспортирует PDF
с помощью Microsoft Word для Windows. Без ключа записываются DOCX и Markdown.
"""

import argparse
import ast
import json
import os
import re
import subprocess
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt

from report_content import SECTIONS

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
TITLE = "Разработка внутренней CRM-системы для автоматизации работы компании"
AUTHOR = "Кошкидько Александр Павлович"
TEACHER = "Кондыбаева Алмагуль Бауржановна"
FILENAME = "Пояснительная записка — Форма CRM"
ASSIGNMENT = [
    f"Студент {AUTHOR}, группа 4-ИСП9-46.",
    f"Тема работы — «{TITLE}». Основание — индивидуальная тема 16 по МДК 09.01 [1].",
    "Цель работы — связать работу менеджера, руководителя и координатора при подготовке и исполнении заказа проектной мебели.",
    "Исходные данные включают обращения корпоративных заказчиков, контактные сведения, спецификации мебели, условия согласования скидки, план исполнения и сведения о полученных платежах.",
    "Требуется определить роли и полномочия, подготовить техническое задание, спроектировать реляционную базу и HTTP-интерфейсы, реализовать рабочие экраны и проверить сквозной сценарий с учётом повторных и одновременных запросов.",
    "Результат включает исходный код приложения, миграции, учебные данные, документацию API и базы данных, протоколы испытаний и пояснительную записку.",
    f"Руководитель работы — {TEACHER}.",
    "Подпись руководителя _____________________",
    "Дата выдачи задания _____________________",
]


def element(name, **attributes):
    value = OxmlElement("w:" + name)
    for key, item in attributes.items():
        value.set(qn("w:" + key), str(item))
    return value


def field(paragraph, instruction):
    paragraph.add_run()._r.append(element("fldChar", fldCharType="begin"))
    code = element("instrText")
    code.set(qn("xml:space"), "preserve")
    code.text = " " + instruction + " "
    paragraph.add_run()._r.append(code)
    paragraph.add_run()._r.append(element("fldChar", fldCharType="separate"))
    paragraph.add_run()._r.append(element("fldChar", fldCharType="end"))


def face(run, size, bold=False, font="Times New Roman"):
    run.font.name = font
    run.font.size = Pt(size)
    run.bold = bold


def compact(p, before=0, after=0):
    fmt = p.paragraph_format
    fmt.first_line_indent = Cm(0)
    fmt.space_before, fmt.space_after = Pt(before), Pt(after)
    fmt.line_spacing = 1.08


def note(doc, text, keep=False):
    p = doc.add_paragraph()
    compact(p, 6, 4)
    p.paragraph_format.keep_with_next = keep
    face(p.add_run(text), 12)
    return p


def body(doc, text):
    p = doc.add_paragraph(text)
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    return p


def table(doc, rows):
    count = len(rows[0])
    widths = {2: [5.5, 11.4], 3: [4.1, 6.3, 6.5], 5: [4.7, 3.1, 3.2, 2.9, 3.0]}
    if rows[0][0] == "Шаг":
        sizes = [1.35, 7.5, 8.05]
    elif count == 4:
        sizes = [5.0, 3.2, 4.35, 4.35]
    elif rows[0][0] == "Маршрут":
        sizes = [5.7, 3.35, 7.85]
    else:
        sizes = widths.get(count, [16.9 / count] * count)
    t = doc.add_table(rows=0, cols=count)
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    for col, width in zip(t.columns, sizes):
        col.width = Cm(width)
    borders = element("tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        borders.append(element(edge, val="single", sz="4", color="CFD4D8"))
    t._tbl.tblPr.append(borders)
    for n, data in enumerate(rows):
        row = t.add_row()
        trpr = row._tr.get_or_add_trPr()
        trpr.append(element("cantSplit"))
        if n == 0:
            trpr.append(element("tblHeader", val="true"))
        for cell, value, width in zip(row.cells, data, sizes):
            cell.width = Cm(width)
            p = cell.paragraphs[0]
            compact(p, 3, 3)
            p.paragraph_format.keep_with_next = n == 0
            face(p.add_run(value), 11, bold=n == 0)
            if n == 0:
                cell._tc.get_or_add_tcPr().append(element("shd", fill="E7EBEF"))


def figure(doc, image, caption):
    p = doc.add_paragraph()
    compact(p, 5)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(DOCS / image), width=Cm(16.6))
    p = note(doc, caption)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def code_block(doc, source):
    p = doc.add_paragraph()
    compact(p, 2, 6)
    p.paragraph_format.keep_together = True
    p.paragraph_format.line_spacing = 1.03
    face(p.add_run(source), 9, font="Courier New")


def routine(path, name):
    source = (ROOT / path).read_text(encoding="utf-8")
    fn = next(
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name == name
    )
    start = min([fn.lineno, *(deco.lineno for deco in fn.decorator_list)])
    return "\n".join(source.splitlines()[start - 1 : fn.end_lineno])


def listings(code):
    if code == "price":
        source = routine("crm/services.py", "create_proposal")
        start = source.index('    discount = data["discount"]')
        end = source.index("    ProposalItem.objects")
        return [
            (
                "Расчёт и сохранение суммы версии, crm/services.py",
                source[start:end].rstrip(),
                "python",
            )
        ]
    if code == "balance":
        return [
            (
                "Поступления за вычетом возвратов, crm/services.py",
                routine("crm/services.py", "paid_amount"),
                "python",
            )
        ]
    if code == "refund":
        return [
            (
                "Операция возврата, crm/product_services.py",
                routine("crm/product_services.py", "refund"),
                "python",
            )
        ]
    schema = (DOCS / "schema.sql").read_text(encoding="utf-8")
    example = (DOCS / "demo-example.sql").read_text(encoding="utf-8")
    tables = [
        re.search(rf"CREATE TABLE public\.{name} \(.*?\n\);", schema, re.S).group()
        for name in ("payments", "proposal_items")
    ]
    records = re.search(
        r"INSERT INTO proposals\b.+?INSERT INTO proposal_items\b.+?;", example, re.S
    ).group()
    return [
        ("Таблицы платежей и позиций предложения", "\n\n".join(tables), "sql"),
        ("Предложение и строки спецификации из учебного набора", records, "sql"),
    ]


def measurements():
    evidence = DOCS / "evidence"
    results = (evidence / "tests.txt").read_text(encoding="utf-8-sig")
    match = re.search(r"Ran (\d+) tests? in ([\d.]+)s\s+OK\b", results)
    if not match:
        raise ValueError("В протоколе tests.txt отсутствует успешный итог прогона")
    coverage = (evidence / "coverage.txt").read_text(encoding="utf-8-sig")
    total = re.search(r"^TOTAL\s+[\d\s]+?(\d+)%", coverage, re.M)
    timing = json.loads((evidence / "performance.json").read_text(encoding="utf-8-sig"))
    browser = (evidence / "browser.txt").read_text(encoding="utf-8-sig")
    rows = [["Маршрут", "Запросов", "Среднее, мс", "p95, мс"]]
    for route, item in timing["results"].items():
        rows.append(
            [
                route,
                str(item["samples"]),
                f"{item['mean_ms']:.2f}".replace(".", ","),
                f"{item['p95_ms']:.2f}".replace(".", ","),
            ]
        )
    notes = [
        f"В полном серверном прогоне выполнено {match[1]} тестов за {match[2].replace('.', ',')} с. Все проверки завершились успешно. Подробный перечень сценариев и итог команды сохранены в docs/evidence/tests.txt.",
        "Серверные тесты выполнялись в Windows на PostgreSQL 17 в отдельной базе. Помимо сквозного заказа проверены выдача доступных записей, отказ в создании сделки для архивной компании, исключение отменённого проекта из рабочей очереди координатора, импорт и одновременные операции.",
    ]
    if total:
        notes.append(
            f"По итоговой строке отчёта coverage доля выполненных строк по выбранным модулям составила {total[1]}%. Состав модулей и пропущенные строки приведены в docs/evidence/coverage.txt."
        )
    if "Chromium" in browser or "chromium" in browser:
        notes.append(
            "В Chromium проверены четыре роли, сохранение введённых значений после ошибки формы и работа на ширине 375 пикселей. По протоколу docs/evidence/browser.txt в проверенных сценариях не возникло ошибок JavaScript или горизонтального переполнения страницы."
        )
    notes.append(
        "Время чтения API измерялось последовательными запросами одного авторизованного клиента на локальном демонстрационном наборе. В таблице приведены среднее время и 95-й перцентиль. Такой опыт характеризует отклик при одиночном обращении."
    )
    return notes, rows


def prepare():
    for source in SECTIONS:
        section = dict(source)
        if section.get("evidence"):
            section["paragraphs"], section["rows"] = measurements()
            section["table_title"] = "Отклик API на учебном наборе"
        yield section


def clear_editor_name(path):
    # Word записывает здесь имя владельца локальной установки Office.
    temporary = path.with_suffix(".tmp")
    with ZipFile(path) as source, ZipFile(temporary, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == "docProps/core.xml":
                root = etree.fromstring(data)
                for tag in root.xpath('//*[local-name()="lastModifiedBy"]'):
                    root.remove(tag)
                data = etree.tostring(root, encoding="utf-8", xml_declaration=True, standalone=True)
            target.writestr(info, data)
    temporary.replace(path)


def export_word(path):
    if os.name != "nt":
        raise SystemExit("Для автоматического экспорта PDF нужен Microsoft Word для Windows.")
    script = r"""
$ErrorActionPreference = 'Stop'
$app = New-Object -ComObject Word.Application
$app.Visible = $false
$app.DisplayAlerts = 0
try {
    $doc = $app.Documents.Open($env:CRM_REPORT_DOCX)
    try {
        $doc.Repaginate()
        $toc = $doc.TablesOfContents.Item(1)
        $toc.Update()
        $doc.Repaginate()
        $toc.UpdatePageNumbers()
        $doc.Save()
        $doc.ExportAsFixedFormat([IO.Path]::ChangeExtension($env:CRM_REPORT_DOCX, 'pdf'), 17, $false, 0, 0, 1, 1, 0, $true, $true, 1)
    } finally { $doc.Close(0) }
} finally { $app.Quit() }
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "CRM_REPORT_DOCX": str(path)},
        check=True,
    )


def build(pdf):
    doc = Document(Path(__file__).with_name("report-template.docx"))
    for index, value in [(5, TITLE), (7, AUTHOR), (9, TEACHER)]:
        doc.paragraphs[index].runs[0].text = value
    doc.core_properties.author = AUTHOR
    doc.core_properties.title = TITLE
    doc.core_properties.subject = "Пояснительная записка к курсовой работе"
    doc.core_properties.comments = ""
    doc.core_properties.last_modified_by = ""
    p = doc.add_paragraph("Задание на курсовую работу", "Title")
    p.paragraph_format.page_break_before = True
    for text in ASSIGNMENT:
        body(doc, text)
    p = doc.add_paragraph("Содержание", "Title")
    p.paragraph_format.page_break_before = True
    p = doc.add_paragraph()
    compact(p)
    field(p, r'TOC \o "1-2" \h \z \u')
    doc.settings.element.append(element("updateFields", val="true"))
    md = [
        "# " + TITLE,
        "Курсовая работа. Пояснительная записка.",
        f"{AUTHOR}, группа 4-ИСП9-46. Руководитель — {TEACHER}.",
        "## Задание на курсовую работу",
        *ASSIGNMENT,
    ]
    tables = figures = codes = 0
    for item in prepare():
        title = item["title"]
        level = 2 if re.match(r"^\d+\.\d+", title) else 1
        heading = doc.add_heading(title, level=level)
        if item.get("new_page"):
            heading.paragraph_format.page_break_before = True
        md.append("#" * (level + 1) + " " + title)
        for text in item["paragraphs"]:
            p = body(doc, text)
            if title == "Список использованных источников":
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.space_after = Pt(6)
            md.append(text)
        if item.get("rows"):
            tables += 1
            caption = f"Таблица {tables} — {item['table_title']}"
            note(doc, caption, keep=True)
            table(doc, item["rows"])
            lines = ["| " + " | ".join(row) + " |" for row in item["rows"]]
            lines.insert(1, "| " + " | ".join(["---"] * len(item["rows"][0])) + " |")
            md.extend([caption, "\n".join(lines)])
        if item.get("image"):
            figures += 1
            caption = f"Рисунок {figures} — {item['caption']}"
            figure(doc, item["image"], caption)
            md.append(f"![{caption}]({item['image']})")
        if item.get("listing"):
            for name, source, language in listings(item["listing"]):
                codes += 1
                caption = f"Листинг {codes} — {name}"
                note(doc, caption, keep=True)
                code_block(doc, source)
                md.extend([caption, f"```{language}\n{source}\n```"])
    output = ROOT / "submission" / (FILENAME + ".docx")
    output.parent.mkdir(exist_ok=True)
    doc.save(output)
    (DOCS / "REPORT.md").write_text("\n\n".join(md) + "\n", encoding="utf-8")
    if pdf:
        export_word(output)
        clear_editor_name(output)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pdf", action="store_true", help="Обновить оглавление в Word и сохранить PDF"
    )
    build(parser.parse_args().pdf)
