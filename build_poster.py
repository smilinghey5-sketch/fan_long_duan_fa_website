"""Build the A4 handout with Playwright (Edge) and PyMuPDF."""
from pathlib import Path
from base64 import b64encode
from playwright.sync_api import sync_playwright
import pymupdf

root = Path(__file__).resolve().parent
dest = root / "output/pdf/竞法观_课堂展示海报_A4"
dest.parent.mkdir(parents=True, exist_ok=True)
with sync_playwright() as w:
    browser = w.chromium.launch(channel="msedge")
    page = browser.new_page(viewport=dict(width=1350, height=930), device_scale_factor=2)
    page.goto((root/"index.html").as_uri()+"#cases/C2024-003")
    page.wait_for_selector("#detail h2")
    page.evaluate("document.fonts.ready")
    box = page.locator(".workspace").bounding_box()
    box["height"] = 535
    shot = b64encode(page.screenshot(clip=box)).decode()
    illustration = page.locator(".balance").evaluate("el=>el.outerHTML")
    counts = page.evaluate("Object.fromEntries(Object.entries(window.SITE_DATA).map(([k,v])=>[k,v.length]))")
    page.fill("#query", "横向垄断协议")
    hits = [page.locator(f'#list .item[data-kind="{kind}"]').count() for kind in ("cases","laws","topics")]
    assert all(hits)
    page.set_content("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <title>竞法观 · 反垄断法知识库</title>
    <style>
    @page{size:210mm 297mm;margin:0}
    *{box-sizing:border-box}
    body{margin:0;padding:11mm 12mm 0;color:#153746;font:14px/1.6 "Microsoft YaHei";print-color-adjust:exact}
    header,footer,.row,section{display:flex;align-items:center;justify-content:space-between}
    header{padding-bottom:9px;border-bottom:2px solid #21645e;font-weight:bold;letter-spacing:1px}
    .row{height:157px}
    svg{width:204px;color:#36736c}
    h1,h2,p{margin:0}
    h1{font:bold 55px/1.35 SimSun;letter-spacing:4px}
    h1 span{font-size:28px;letter-spacing:1px;margin-left:18px;color:#24635d}
    .row p{font-size:16px;margin-top:6px}
    section{padding:16px 0;border-block:1px solid #adc3bc}
    section div{flex:1;text-align:center;font-weight:bold}
    section div+div{border-left:1px solid #c6d6d0}
    b{font:40px/1.2 Georgia;color:#296095;vertical-align:middle;margin-right:12px}
    section div:nth-child(2) b{color:#176858}
    section div:last-child b,i{color:#93591e}
    h2{font:bold 23px/1.4 SimSun;margin:26px 0 14px}
    i{font:21px Georgia;margin-right:13px}
    img{display:block;width:100%;border:1px solid #cbd7d2;border-radius:7px}
    .caption{font-size:13px;color:#3c555c;margin:10px 0}
    article{display:grid;grid-template-columns:1fr 1fr;gap:23px 32px;margin-top:20px}
    article div{border-top:1.5px solid #61928a;padding:12px 0 0}
    strong{display:block;font-size:18px;margin-bottom:7px;color:#15594f}
    article p{font-size:15px;line-height:1.85;text-wrap:pretty}
    footer{margin-top:25px;border-top:1px solid #a3b8b3;padding-top:10px;font-size:13px}
    </style>
    <header><span>反垄断法　/　课堂展示</span><span>姓名　黑令仪</span></header>
    <div class="row"><div><h1>竞法观<span>反垄断法知识库</span></h1>
    <p>从案例追溯法条，围绕同一知识点比较裁判理由。</p></div>"""+illustration+f"""</div>
    <section><div><b>{counts['cases']}</b>典型案例</div><div><b>{counts['laws']}</b>法条原文</div><div><b>{counts['topics']}</b>知识点</div></section>
    <h2><i>01</i>网站实景 · “工业润滑油”轴辐协议案</h2>
    <img src="data:image/png;base64,{shot}">
    <p class="caption">“工业润滑油”案关联 3 条法条，涉及横向垄断协议、轴辐协议与组织帮助行为。</p>
    <h2><i>02</i>网站特色</h2>
    <article>
    <div><strong>案例、法条、知识点互相跳转</strong><p>从案例查看引用法条，从法条反查案例，也能通过知识点找到相关案例和条文。</p></div>
    <div><strong>一个关键词，三类结果</strong><p>以“横向垄断协议”为例，一次搜索可找到 {hits[0]} 个案例、{hits[1]} 条法条和 {hits[2]} 个知识点。</p></div>
    <div><strong>用图谱看清关联</strong><p>图谱展示当前条目与其他资料的联系，支持放大查看和按类型筛选。</p></div>
    <div><strong>从法律要件到类案比较</strong><p>七大专题梳理法律要旨、分析方法与核心法条，便于对照同类案件的证据与裁判理由。</p></div>
    </article>
    <footer><span>2022—2026 年人民法院典型案例　·　6 份法律规范</span><span>竞法观　/　反垄断法知识库</span></footer></html>""")
    page.emulate_media(media="print")
    page.set_viewport_size(dict(width=794, height=1123))
    pdf = page.pdf(prefer_css_page_size=True,print_background=True)
    browser.close()
doc = pymupdf.open(stream=pdf,filetype="pdf")
assert len(doc)==1
dest.with_suffix(".pdf").write_bytes(pdf)
doc[0].get_pixmap(dpi=300).save(str(dest.with_suffix(".png")))

