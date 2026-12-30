"""Rebuild the verified data tables from the supplied local documents."""
import csv
import collections
import json
import pathlib
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / "data"
SOURCES = ROOT / "sources"
NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
ARTICLE = re.compile(r"^(第[一二三四五六七八九十百零]+条)")


def read(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write(name, rows):
    with (DATA / name).open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def paragraphs(path):
    with zipfile.ZipFile(path) as doc:
        tree = ET.fromstring(doc.read("word/document.xml"))
    return [
        text.strip()
        for node in tree.findall(".//w:p", NS)
        if (text := "".join(t.text or "" for t in node.findall(".//w:t", NS))).strip()
    ]


def compact(text):
    return re.sub(r"\s+", "", text)


def source(path):
    return path.relative_to(ROOT).as_posix()


def excerpt(text, phrase, radius=65):
    start = text.find(phrase)
    assert start >= 0, (phrase, text[:100])
    return text[max(0, start - radius):start + len(phrase) + radius]


def extract_laws():
    old = read("laws.csv")
    grouped = collections.defaultdict(list)
    for row in old:
        grouped[row["law_name"]].append(row)
    result = []
    for name, rows in grouped.items():
        path = SOURCES / "laws" / (name + ".docx")
        paras = paragraphs(path)
        starts = [(i, ARTICLE.match(compact(p)).group(1)) for i, p in enumerate(paras)
                  if ARTICLE.match(compact(p))]
        assert [number for _, number in starts] == [r["article_number"] for r in rows], name
        # The version is printed before the first article in each source.
        header = paras[:starts[0][0]]
        if name.startswith("最高人民法院"):
            version = compact(header[3]) + " " + compact(header[6])
            legal_basis = header[7]
        else:
            version = compact("".join(p for p in header[1:] if p.startswith("（") or p.startswith("根据")))
            legal_basis = ""
        assert version, name
        pdf = path.with_suffix(".pdf")
        pdf_text = ""
        if pdf.exists() and shutil.which("pdftotext"):
            raw = subprocess.check_output(["pdftotext", "-enc", "UTF-8", str(pdf), "-"]).decode("utf-8")
            raw = re.sub(r"(?m)^\s*[-－—]\s*\d+\s*[-－—]\s*$", "", raw)
            raw = re.sub(r"(?m)^X\s*$", "", raw)
            raw = raw.replace("国家市场监督管理总局规章", "").replace("国家市场监督管理总局发布", "")
            pdf_text = compact(raw)
        chapter = ""
        for n, ((start, number), row) in enumerate(zip(starts, rows)):
            end = starts[n + 1][0] if n + 1 < len(starts) else len(paras)
            for p in paras[:start]:
                if re.match(r"^(第[一二三四五六七八九十]+章|[一二三四五六七八九十]+、)", compact(p)):
                    chapter = compact(p)
            block = []
            for p in paras[start:end]:
                p = compact(p)
                if re.match(r"^(第[一二三四五六七八九十]+章|[一二三四五六七八九十]+、)", p):
                    break
                if re.fullmatch(r"[-－—]\d+[-－—]", p):
                    continue
                # Page-wrap fragments in converted documents are joined to the preceding sentence.
                if block and not re.search(r"[。；：！？）]$", block[-1]) and not p.startswith("（"):
                    block[-1] += p
                else:
                    block.append(p)
            body = "\n".join(block)
            if n == 0 and not legal_basis:
                legal_basis = body
            pdf_match = bool(pdf_text and compact(body) in pdf_text)
            result.append(dict(law_id=row["law_id"], law_name=name, version=version,
                               article_number=number, text=body, source_file=path.name,
                               source_path=source(path), chapter=chapter,
                               legal_basis=legal_basis, source_locator=f"原件第{start+1}—{end}个非空段落",
                               pdf_source=source(pdf) if pdf.exists() else "",
                               extraction_status="已核对DOCX完整条文" + ("；与PDF全文一致" if pdf_match else
                               "；PDF文本差异待核实" if pdf_text else ""),
                               verification_status="已确认" if not pdf_text or pdf_match else "待核实"))
    return result


def extract_cases():
    rows = read("cases.csv")
    sections = {}
    for path in sorted((SOURCES / "cases").glob("*.docx")):
        year = path.name[:4]
        paras = paragraphs(path)
        if year == "2022":
            starts = [i for i, p in enumerate(paras) if i >= 12 and re.match(r"^\d+\.", p)]
        elif year == "2023":
            starts = [i for i, p in enumerate(paras) if re.match(r"^\d+\.", p)]
        elif year in ("2024", "2026"):
            starts = [i for i, p in enumerate(paras) if re.fullmatch(r"案例[一二三四五六]", p)]
        else:
            # The 2025 Word document stores four of its cases in one paragraph.
            text = "\n".join(paras[2:])
            parts = re.split(r"(?=\d+\.“)", text)
            parts = [p.strip() for p in parts if p.strip()]
            starts = list(range(len(parts)))
            paras = parts
        for idx, start in enumerate(starts):
            end = starts[idx + 1] if idx + 1 < len(starts) else len(paras)
            cid = f"C{year}-{idx+1:03d}"
            sections[cid] = "\n".join(paras[start:end])
    assert set(sections) == {r["case_id"] for r in rows}
    result = []
    for row in rows:
        cid = row["case_id"]
        text = sections[cid]
        # Preserve the original case data where verified against its own section.
        for field in ("facts", "issues", "holding"):
            if row[field] and compact(row[field]) not in compact(text):
                print("Case field requires review:", cid, field)
                row[field] = ""
        number = re.search(r"【案号】\s*(.*?)(?=【|$)", text, re.S)
        significance = re.search(r"【典型意义】\s*(.*?)(?=【|$)", text, re.S)
        result.append(dict(
            case_id=cid, year=row["year"], title=row["title"], source_file=row["source_file"],
            source_path="sources/cases/" + row["source_file"],
            source_locator=f"第{int(cid[-3:])}例",
            case_number=number.group(1).strip() if number else "",
            facts=row["facts"], issues=row["issues"], holding=row["holding"],
            significance=significance.group(1).strip() if significance else "",
            source_basis="已按案例原文独立分段核对；原件未单列的字段留空",
            verification_status="已确认", original_text=text))
    return result, sections


LAW_CODES = {
    "中华人民共和国反垄断法": ("A", "反垄断法"),
    "最高人民法院关于审理垄断民事纠纷案件适用法律若干问题的解释": ("J", "垄断民事司法解释"),
    "禁止垄断协议规定": ("P", "禁止垄断协议规定"),
    "禁止滥用市场支配地位行为规定": ("D", "禁止滥用支配地位规定"),
    "经营者集中审查规定": ("C", "经营者集中审查规定"),
    "制止滥用行政权力排除、限制竞争行为规定": ("G", "制止滥用行政权力规定"),
}


def topic_rows(laws):
    refs = {}
    numbers = collections.Counter()
    for law in laws:
        code, label = LAW_CODES[law["law_name"]]
        numbers[code] += 1
        refs[code + str(numbers[code])] = (law["law_id"], label + law["article_number"])
    rows = []
    for line in (ROOT / "doctrine.txt").read_text(encoding="utf-8-sig").splitlines():
        if not line or line.startswith("#"):
            continue
        heading, description, analysis = line.split("|")
        tid, parent, name, keys = heading.split()
        assert parent == "-" or any(t["topic_id"] == parent for t in rows)
        core = [refs[key] for key in keys.split(",")]
        rows.append(dict(topic_id=tid, parent_id="" if parent=="-" else parent,
                         topic_name=name, description=description, analysis=analysis,
                         law_ids=",".join(i for i,_ in core), law_labels="|".join(n for _,n in core)))
    return rows


def case_citations(sections, laws, cases):
    aml = {r["article_number"]: r for r in laws if r["law_name"] == "中华人民共和国反垄断法"}
    case_by_id = {r["case_id"]: r for r in cases}
    # Every numbered statutory reference in the five individual case documents.
    # Contract article references in 2022 and 2025 are excluded.
    references = [
        ("C2022-001", "反垄断法", "第十五条", "2008年施行", "2008年施行的反垄断法第十五条第一款第一项至第五项", "", "REF-AML-2008-15", "裁判论证"),
        ("C2022-008", "反垄断法", "第四十六条", "2008年", "2008年反垄断法第四十六条第一款", "", "REF-AML-2008-46", "裁判论证"),
        ("C2024-003", "反垄断法", "第十三条", "2008年起施行", "2008年起施行的反垄断法第十三条第一款第一项", "", "REF-AML-2008-13", "裁判论证（第一项、第三项）"),
        ("C2024-003", "侵权责任法", "第八条", "", "侵权责任法第八条", "", "REF-TORT-08", "裁判论证"),
        ("C2024-003", "反垄断法", "第十九条", "2022年修改后", "2022年修改后的反垄断法第十九条", "第十九条", "", "典型意义中的案例指引"),
        ("C2026-003", "反垄断法", "第十七条", "", "反垄断法第十七条所禁止的横向垄断协议", "第十七条", "", "裁判结果"),
        ("C2026-006", "中华人民共和国行政处罚法", "第三十五条", "", "《中华人民共和国行政处罚法》第三十五条第二款", "", "REF-ADMIN-PENALTY-35", "裁判论证"),
    ]
    result = []
    for cid, name, article, version, phrase, match, reference, role in references:
        law = aml[match] if match else None
        case = case_by_id[cid]
        law_id = law["law_id"] if law else ""
        note = ("案情载2023年2月；编号及所述规则与项目2022年修正本一致"
                if cid == "C2026-003" else "引用及所引版本条文已核对")
        result.append(dict(case_id=cid, case_title=case["title"], case_year=case["year"],
                           reference_id=law_id or reference, law_id=law_id,
                           law_name_as_cited=name, article_number_as_cited=article, version_as_cited=version,
                           law_version=law["version"] if law else "",
                           relation="原文明确引用", citation_status="已确认", citation_text=phrase,
                           citation_role=role, evidence=excerpt(sections[cid], phrase, 100),
                           source_file=f"{cid[1:5]}年人民法院反垄断典型案例.docx",
                           source_path=f"sources/cases/{cid[1:5]}年人民法院反垄断典型案例.docx",
                           source_locator=f"第{int(cid[-3:])}例",
                           law_source=law["source_path"] if law else "",
                           verification_status="已确认" if law else "待核实",
                           verification_note=note if law else
                           "原文引用已确认；项目缺少相应版本/法规原件，法条ID留空"))
    return result


def law_case_citations(citations):
    # The reference identity is independent of law_id: historical or absent
    # law texts can still lead back to their verified case source.
    first = ("reference_id", "law_id", "law_name_as_cited", "article_number_as_cited",
             "version_as_cited", "law_version", "case_id", "case_title", "case_year")
    return [dict([(key, row[key]) for key in first] +
                 [(key, value) for key, value in row.items() if key not in first])
            for row in sorted(citations, key=lambda r: (r["reference_id"], r["case_id"]))]


def relation_rows(cases, laws, topics, sections):
    topic = {r["topic_id"]: r for r in topics}
    case_map = {
        "C2022-001": [("T10","横向垄断协议")],
        "C2022-002": [("T10","分割销售市场、限制商品生产和销售数量、固定商品价格"),("T21","滥用专利权排除、限制竞争")],
        "C2022-003": [("T10","固定和上涨价格")],
        "C2022-004": [("T39","药品专利反向支付协议"),("T21","药品专利反向支付协议")],
        "C2022-005": [("T10","横向垄断协议")],
        "C2022-006": [("T14","具有市场支配地位"),("T26","限定交易"),("T16","正当理由")],
        "C2022-007": [("T26","限定交易行为"),("T14","市场独占地位")],
        "C2022-008": [("T10","横向垄断协议")],
        "C2022-009": [("T10","横向垄断协议"),("T22","其他协同行为")],
        "C2022-010": [("T41","行业协会"),("T10","统一收费标准")],
        "C2023-001": [("T14","具有市场支配地位"),("T26","限定交易"),("T23","不公平高价"),("T27","附加不合理交易条件"),("T21","专利权的正当行使"),("T16","无正当理由限定交易")],
        "C2023-002": [("T25","拒绝交易"),("T14","独占地位")],
        "C2023-003": [("T11","纵向垄断协议")],
        "C2023-004": [("T10","横向垄断协议")],
        "C2023-005": [("T25","拒绝交易")],
        "C2024-001": [("T50","举证责任"),("T11","限定向第三人转售商品最低价格")],
        "C2024-002": [("T14","具有市场支配地位"),("T26","限定交易"),("T23","不公平高价"),("T27","附加不合理交易条件"),("T21","专利权")],
        "C2024-003": [("T10","横向垄断协议"),("T33","轴辐协议")],
        "C2024-004": [("T12","滥用市场支配地位"),("T21","专利权行使与反垄断的关系"),("T13","需求替代"),("T35","需求替代"),("T14","并不具有支配地位"),("T25","拒绝交易"),("T16","拒绝交易无正当理由")],
        "C2024-005": [("T10","横向垄断协议")],
        "C2025-001": [("T17","滥用行政权力排除、限制竞争"),("T18","缺乏合法性和合理性"),("T30","行政机关行使行政权力限定交易")],
        "C2025-002": [("T10","横向垄断协议"),("T41","行业协会")],
        "C2025-003": [("T10","分割销售市场、固定商品价格"),("T22","价格协同行为"),("T13","相关商品市场界定")],
        "C2025-004": [("T10","横向垄断协议")],
        "C2025-005": [("T10","分割该地区甲醛销售市场的横向垄断协议")],
        "C2026-001": [("T26","限定交易"),("T13","相关市场界定"),("T14","具有市场支配地位"),("T28","惩罚性差别待遇")],
        "C2026-002": [("T28","差别待遇"),("T14","具有支配地位")],
        "C2026-003": [("T50","管辖"),("T10","横向垄断协议")],
        "C2026-004": [("T23","不公平高价"),("T14","具有支配地位")],
        "C2026-005": [("T41","水泥协会组织推动"),("T10","横向垄断协议")],
        "C2026-006": [("T49","罚款"),("T10","横向垄断协议")],
    }
    case_links, law_links = [], []
    def add(rows, entity_id, entity_key, topic_id, evidence, entity_source, locator, basis):
        assert topic_id in topic
        rows.append({entity_key: entity_id, "topic_id": topic_id, "relation": "专题关联",
                     "evidence": evidence, "source_path": entity_source, "source_locator": locator,
                     "basis": basis, "verification_status": "已确认"})
    for case in cases:
        cid = case["case_id"]
        for tid, phrase in case_map[cid]:
            if phrase not in sections[cid]:
                print("Case topic phrase requires review:", cid, tid, phrase)
                continue
            add(case_links, cid, "case_id", tid, excerpt(sections[cid], phrase, 80),
                case["source_path"], case["source_locator"], "按案例中的争议或裁判理由归类，可能包含当事人主张。")

    core = collections.defaultdict(list)
    for t in topics:
        for lid in t["law_ids"].split(","):
            core[lid].append(t["topic_id"])
    by_name = collections.defaultdict(list)
    for law in laws:
        by_name[law["law_name"]].append(law)
    # Article-specific classification; broad scope comes from the regulation's title or statute chapter.
    for name, group in by_name.items():
        for number, law in enumerate(group, 1):
            ids = []
            scope = ""
            if name == "中华人民共和国反垄断法":
                if number <= 15 or number >= 68: ids.append("T06")
                if 16 <= number <= 21: ids.append("T09")
                if 22 <= number <= 24: ids.append("T12")
                if 25 <= number <= 38 or number == 58: ids.append("T20")
                if 39 <= number <= 45 or number in (54,61): ids.append("T17")
                specific = {1:["T03"],2:["T07"],3:["T09","T12","T20"],5:["T06"],6:["T20"],7:["T12"],
                            10:["T18"],14:["T41"],15:["T07","T13"],16:["T22"],
                            17:["T10"],18:["T11"],19:["T33"],20:["T09"],21:["T41"],
                            22:["T15","T16","T23","T24","T25","T26","T27","T28","T29"],
                            23:["T14"],24:["T14"],39:["T19","T30"],40:["T19","T31"],
                            41:["T19","T32"],42:["T19"],43:["T19"],44:["T19"],45:["T19"],
                            56:["T09"],57:["T12"],68:["T21"]}
                ids += specific.get(number, [])
                scope = law["chapter"]
            elif name == "禁止垄断协议规定":
                ids = ["T09"]
                if number in (5,6): ids.append("T22")
                if number == 7: ids.append("T13")
                if 8 <= number <= 13: ids.append("T10")
                if number in (14,15,17,18,19): ids.append("T11")
                scope = name
            elif name == "禁止滥用市场支配地位行为规定":
                ids = ["T12"]
                if number == 5: ids.append("T13")
                if 6 <= number <= 13: ids.append("T14")
                if 14 <= number <= 21: ids.append("T15")
                if 15 <= number <= 19 or number == 22: ids.append("T16")
                ids += {14:["T23"],15:["T24"],16:["T25"],17:["T26"],18:["T27"],19:["T28"],20:["T29"]}.get(number, [])
                scope = name
            elif name == "制止滥用行政权力排除、限制竞争行为规定":
                ids = ["T17"]
                if 4 <= number <= 10: ids += ["T18","T19"]
                ids += {4:["T30"],5:["T31"],6:["T32"]}.get(number, [])
                scope = name
            elif name == "经营者集中审查规定":
                ids = ["T20"]
                scope = name
            else:
                if 14 <= number <= 17: ids = ["T13"]
                if 18 <= number <= 27: ids = ["T09"]
                if 28 <= number <= 42: ids = ["T12"]
                if number == 18: ids += ["T22"]
                if "组织其他经营者" in law["text"]: ids.append("T33")
                if number in (19,20,47): ids += ["T10"]
                if 21 <= number <= 23: ids += ["T11"]
                if 29 <= number <= 34: ids += ["T14"]
                if 35 <= number <= 41: ids += ["T15"]
                if 36 <= number <= 41: ids += [f"T{number-13}"]
                scope = law["chapter"]
            if name == "中华人民共和国反垄断法":
                if 46 <= number <= 55: ids.append("T48")
                if 56 <= number <= 67: ids.append("T47")
            if name.startswith("最高人民法院"):
                if number <= 13 or number == 49: ids.append("T50")
                if 43 <= number <= 48: ids.append("T51")
                if number == 51: ids.append("T07")
                if number == 42: ids.extend(["T26","T38"])
            if name == "经营者集中审查规定":
                if 8 <= number <= 20: ids.append("T44")
                if 31 <= number <= 40: ids.append("T45")
            if name == "禁止垄断协议规定":
                if number in (23,46): ids.append("T41")
                if number in (39,40,44,45,46,47,48,49): ids.append("T49")
            for tid in dict.fromkeys(core[law["law_id"]] + ids):
                add(law_links, law["law_id"], "law_id", tid, law["text"],
                    law["source_path"], law["article_number"],
                    f"按条文内容或所属章节归类（{scope}）")
    return case_links, law_links


def main():
    laws = extract_laws()
    cases, sections = extract_cases()
    topics = topic_rows(laws)
    citations = case_citations(sections, laws, cases)
    reverse_citations = law_case_citations(citations)
    case_topics, law_topics = relation_rows(cases, laws, topics, sections)
    for rows, key, rels in ((cases,"case_id",case_topics),(laws,"law_id",law_topics)):
        linked = {r[key] for r in rels}
        for row in rows:
            row["topic_verification"] = "已确认" if row[key] in linked else "待核实"
    cited = collections.Counter(r["case_id"] for r in citations)
    for row in cases:
        row["citation_status"] = "见引用关系" if cited[row["case_id"]] else "原件未明示具体条号，待核实"
    for name, rows in (("cases.csv",cases),("laws.csv",laws),("topics.csv",topics),
                       ("case_law_citations.csv",citations),("law_case_citations.csv",reverse_citations),
                       ("case_topic_links.csv",case_topics),
                       ("law_topic_links.csv",law_topics)):
        write(name, rows)
        print(name, len(rows))
    print("Law verification:", collections.Counter(r["extraction_status"] for r in laws))
    payload = dict(cases=cases, laws=laws, topics=topics, case_law_citations=citations,
                   law_case_citations=reverse_citations,
                   case_topic_links=case_topics, law_topic_links=law_topics)
    (ROOT / "site-data.js").write_text("window.SITE_DATA = " + json.dumps(payload, ensure_ascii=False) + ";\n",
                                      encoding="utf-8")


if __name__ == "__main__":
    main()
