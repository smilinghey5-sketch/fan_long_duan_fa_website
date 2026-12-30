"use strict";

const types = ["cases", "laws", "topics"];
const labels = {all:"全部", cases:"案例", laws:"法条", topics:"知识点"};
const colors = {cases:"#3e679d", laws:"#287865", topics:"#a27238"};
const fills = {cases:"#eef3f9",laws:"#edf5ef",topics:"#faf2e5"};
const classes = {cases:"case", laws:"law", topics:"topic"};
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "").replace(/[&<>"']/g, c => (
  {"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
const idOf = row => row.case_id || row.law_id || row.topic_id;
const title = (kind, row) => kind === "cases" ? row.title :
  kind === "laws" ? row.law_name + " · " + row.article_number +
    (row.reference_only && row.version ? "（" + row.version + "）" : "") : row.topic_name;
const route = (kind, id) => "#" + kind + "/" + encodeURIComponent(id);
const localSource = (path, label) => path ?
  '<a href="' + esc(path.split("/").map(encodeURIComponent).join("/")) +
    '" target="_blank" rel="noopener">' + esc(label || path.split("/").pop()) + '</a>' : "";
const pill = (kind, label) => '<span class="pill ' + kind + '">' + esc(label) + '</span>';
const section = (heading, text, anchor) => text?.trim() ?
  '<h3 id="' + anchor + '">' + esc(heading) + '</h3><div class="body-text' +
  (anchor === "law-text" ? " law-text" : "") + '">' + esc(text) + '</div>' : "";

let data, maps, searchIndex, adjacency;
let browse = "cases", selected = null, query = "", filter = "", graphPage = 0, graphFilter = "all";

function relationKey(kind, id) { return kind + "/" + id; }
function lookup(kind, id) { return maps[kind].get(id); }
function entityLink(kind, id, label) {
  return '<a href="' + route(kind,id) + '">' + esc(label || title(kind,lookup(kind,id))) + '</a>';
}

function citationLawEntries(records) {
  const entries = new Map();
  for (const r of records) {
    if (r.citation_status !== "已确认" || r.law_id || entries.has(r.reference_id)) continue;
    entries.set(r.reference_id, {
      law_id:r.reference_id, law_name:r.law_name_as_cited, article_number:r.article_number_as_cited,
      version:r.version_as_cited, reference_only:true
    });
  }
  return [...entries.values()];
}

function buildIndexes() {
  maps = Object.fromEntries(types.map(kind => [kind, new Map(data[kind].map(r => [idOf(r), r]))]));
  adjacency = new Map();
  searchIndex = new Map();
  for (const kind of types) for (const row of data[kind]) {
    const key = relationKey(kind,idOf(row));
    adjacency.set(key, []);
    const searchable = Object.entries(row)
      .filter(([field]) => field !== "citation_status" && field !== "topic_verification")
      .map(([,value]) => value).join(" ").toLowerCase();
    searchIndex.set(key, searchable);
  }
  function addLink(left, leftId, right, rightId, record) {
    const leftKey = relationKey(left,leftId);
    const rightKey = relationKey(right,rightId);
    if (!adjacency.has(leftKey)) throw new Error("关系源不存在：" + leftKey);
    if (!adjacency.has(rightKey)) throw new Error("关系目标不存在：" + rightKey);
    adjacency.get(leftKey).push({kind:right, id:rightId, record});
    const searchable = Object.entries(record)
      .filter(([field]) => field !== "verification_status" && field !== "verification_note")
      .map(([,value]) => value).join(" ").toLowerCase();
    searchIndex.set(leftKey, searchIndex.get(leftKey) + " " + searchable);
  }
  function connect(left, leftId, right, rightId, record) {
    if (record.verification_status !== "已确认" || !rightId) return;
    addLink(left,leftId,right,rightId,record);
    addLink(right,rightId,left,leftId,record);
  }
  for (const r of data.case_law_citations) {
    if (r.citation_status === "已确认") addLink("cases",r.case_id,"laws",r.reference_id,r);
  }
  for (const r of data.law_case_citations) {
    if (r.citation_status === "已确认") addLink("laws",r.reference_id,"cases",r.case_id,r);
  }
  for (const r of data.case_topic_links) connect("cases",r.case_id,"topics",r.topic_id,r);
  for (const r of data.law_topic_links) connect("laws",r.law_id,"topics",r.topic_id,r);
}

function direct(kind,id) { return adjacency.get(relationKey(kind,id)) || []; }
function ancestors(id) {
  const chain = [];
  let row = lookup("topics",id);
  while (row) {
    chain.unshift(row);
    row = lookup("topics",row.parent_id);
  }
  return chain;
}
function descendants(id) {
  return data.topics.filter(t => t.topic_id !== id && ancestors(t.topic_id).some(a => a.topic_id === id));
}
function topicRelations(id, kind) {
  const own = direct("topics",id).filter(r => r.kind === kind);
  const seen = new Set(own.map(r => r.id));
  const inherited = [];
  for (const child of descendants(id)) {
    for (const r of direct("topics",child.topic_id)) {
      if (r.kind !== kind || seen.has(r.id)) continue;
      seen.add(r.id);
      inherited.push({...r, via:child.topic_id});
    }
  }
  return {own,inherited};
}

function chooseTab(kind) {
  browse = kind;
  filter = "";
  renderBrowser();
}
function navigate(kind,id) {
  if (!lookup(kind,id)) return;
  if (location.hash === route(kind,id)) select(kind,id);
  else location.hash = route(kind,id);
}
function select(kind,id,scroll=true) {
  const row = lookup(kind,id);
  if (!row) return;
  if ($("graph-dialog").open) $("graph-dialog").close();
  selected = {kind,id,row};
  graphPage = 0;
  graphFilter = "all";
  if (browse !== "all" && browse !== kind) {
    browse = kind;
    filter = "";
  }
  renderBrowser();
  const list = $("list");
  const active = list.querySelector(".selected");
  if (active) {
    const itemBox = active.getBoundingClientRect();
    const listBox = list.getBoundingClientRect();
    if (itemBox.top < listBox.top + 28) list.scrollTop += itemBox.top - listBox.top - 28;
    if (itemBox.bottom > listBox.bottom) list.scrollTop += itemBox.bottom - listBox.bottom + listBox.height * .42;
  }
  renderDetail();
  renderGraph();
  if (scroll && (window.innerWidth <= 700 || window.scrollY > $("detail").offsetTop)) {
    $("detail").scrollIntoView({behavior:"smooth",block:"start"});
  }
}
function handleRoute() {
  const match = location.hash.match(/^#(cases|laws|topics)\/([^/]+)$/);
  if (match && lookup(match[1],decodeURIComponent(match[2]))) select(match[1],decodeURIComponent(match[2]));
}

function matches(kind,row) {
  if (filter === "cited") {
    const other = kind === "cases" ? "laws" : "cases";
    if (!direct(kind,idOf(row)).some(r => r.kind === other)) return false;
  } else if (filter && ((kind === "cases" && row.year !== filter) ||
                        (kind === "laws" && row.law_name !== filter))) return false;
  const content = searchIndex.get(relationKey(kind,idOf(row)));
  return query.split(/\s+/).every(word => content.includes(word));
}
function item(kind,row,tree=false) {
  const active = selected && selected.kind === kind && selected.id === idOf(row);
  const groupedLaw = kind === "laws" && browse === "laws" && filter !== "cited";
  const subtitle = kind === "cases" ? row.year + " 年 · " + row.source_locator :
    kind === "laws" && row.reference_only ? [row.version,"案例原文引用"].filter(Boolean).join(" · ") :
    groupedLaw ? row.text.slice(row.article_number.length).trim().replace(/\s+/g," ") :
    kind === "laws" ? row.version : row.description;
  const name = tree ? row.topic_name : groupedLaw && !row.reference_only ? row.article_number : title(kind,row);
  const count = kind === "cases" ? direct(kind,idOf(row)).filter(r => r.kind === "laws").length :
    kind === "laws" ? direct(kind,idOf(row)).filter(r => r.kind === "cases").length : 0;
  const depth = tree ? ancestors(idOf(row)).length - 1 : 0;
  return '<button class="item ' + (active ? "selected " : "") + (tree ? "tree-item" + (depth ? "" : " chapter") : "") +
    '" style="--depth:' + depth + '" data-kind="' + kind + '" data-id="' + esc(idOf(row)) +
    '" title="' + esc(title(kind,row)) + '"><strong>' + esc(kind === "cases" ? shortTitle(kind,row) : name) + '</strong><small>' +
    (tree ? "" : esc(subtitle)) + '</small>' + (count ? '<span class="citation-count">' + (kind === "cases" ? "引用法条 " : "关联案例 ") +
      count + '</span>' : "") + '</button>';
}
function renderBrowser() {
  $("tabs").innerHTML = ["cases","laws","topics","all"].map(k =>
    '<button data-tab="' + k + '" class="' + (browse === k ? "active" : "") +
    '" aria-pressed="' + (browse === k) + '">' + labels[k] + '</button>').join("");
  const values = browse === "cases" ? [...new Set(data.cases.map(r => r.year))].reverse() :
    browse === "laws" ? [...new Set(data.laws.filter(r => !r.reference_only).map(r => r.law_name))] : [];
  $("filters").innerHTML = values.length ? '<select id="browse-filter" aria-label="筛选">' +
    '<option value="">' + (browse === "cases" ? "全部年份" : "全部法规") + '</option>' +
    '<option value="cited"' + (filter === "cited" ? " selected" : "") + '>' +
      (browse === "cases" ? "引用法条的案例" : "案例引用的法条") + '</option>' +
    values.map(v => '<option value="' + esc(v) + '"' + (filter === v ? " selected" : "") +
      '>' + esc(v) + '</option>').join("") + '</select>' : "";
  let html = "", total = 0;
  const kinds = browse === "all" ? types : [browse];
  for (const kind of kinds) {
    let rows = data[kind].filter(row => matches(kind,row));
    total += rows.length;
    if (!rows.length) continue;
    if (browse === "all") html += '<div class="group-label">' + labels[kind] + " · " + rows.length + '</div>';
    if (kind === "topics" && !query) {
      const walk = parent => data.topics.filter(t => t.parent_id === parent)
        .map(t => item(kind,t,true) + walk(t.topic_id)).join("");
      html += walk("");
    } else if (kind === "cases" && browse === "cases" && !filter && !query) {
      for (const year of [...new Set(rows.map(r => r.year))]) {
        html += '<div class="group-label">' + esc(year) + ' 年</div>' +
          rows.filter(r => r.year === year).map(r => item(kind,r)).join("");
      }
    } else if (kind === "laws" && browse === "laws" && !filter) {
      const original = rows.filter(r => !r.reference_only);
      const reference = rows.filter(r => r.reference_only);
      if (reference.length) html += '<div class="group-label">案例原文引用 · ' + reference.length + '</div>' +
        reference.map(r => item(kind,r)).join("");
      for (const name of [...new Set(original.map(r => r.law_name))]) {
        html += '<div class="group-label">' + esc(name) + '</div>' +
          original.filter(r => r.law_name === name).map(r => item(kind,r)).join("");
      }
    } else html += rows.map(r => item(kind,r)).join("");
  }
  $("counts").textContent = (query ? "搜索结果 " : labels[browse] + " ") + total + " 项";
  $("list").innerHTML = html || '<div class="empty">没有匹配结果</div>';
  $("tabs").querySelectorAll("button").forEach(b => b.onclick = () => chooseTab(b.dataset.tab));
  $("list").querySelectorAll("button").forEach(b => b.onclick = () => navigate(b.dataset.kind,b.dataset.id));
  const selectFilter = $("browse-filter");
  if (selectFilter) selectFilter.onchange = () => {filter = selectFilter.value; renderBrowser();};
}

function relationCard(rel) {
  const r = rel.record;
  const name = entityLink(rel.kind,rel.id,rel.kind === "laws" && r.citation_text ? r.citation_text : undefined);
  const badge = pill(classes[rel.kind],labels[rel.kind]);
  const note = r.citation_role || r.relation;
  const fromChild = rel.via ? '<small>　细分知识点 ' + entityLink("topics",rel.via) + '</small>' : "";
  const sourceLink = localSource(r.source_path) + "　" + esc(r.source_locator);
  return '<div class="relation"><div class="relation-main">' + badge + name + '</div><small>' +
    esc(note) + (r.version_as_cited ? " · " + esc(r.version_as_cited) : "") + '</small>' + fromChild +
    (rel.kind === "cases" && r.citation_text ? '<p class="citation-excerpt">' + esc(r.citation_text) + '</p>' : "") +
    '<details><summary>查看原文与出处</summary><p class="evidence">' + esc(r.evidence) +
    '</p><p>' + sourceLink + '</p>' +
    (r.law_source ? '<p>法规原件　' + localSource(r.law_source) + '</p>' : "") +
'</details></div>';
}
function relationSection(heading,rels,anchor) {
  return rels.length ? '<h3 id="' + anchor + '">' + esc(heading) + ' <span class="meta">' + rels.length + '</span></h3>' +
    '<div class="relations">' + rels.map(relationCard).join("") + '</div>' : "";
}
function metadata(entries) {
  return '<dl class="detail-meta">' + entries.filter(([,value]) => value?.trim()).map(([name,value]) =>
    '<dt>' + esc(name) + '</dt><dd>' + value + '</dd>').join("") + '</dl>';
}
function detailNavigation(entries) {
  return '<nav class="detail-nav" aria-label="详情章节">' + entries.filter(([, ,visible]) => visible)
    .map(([anchor,label]) => '<button data-jump="' + anchor + '">' + esc(label) + '</button>').join("") + '</nav>';
}
function renderDetail() {
  const {kind,id,row} = selected;
  const links = direct(kind,id);
  let html = '<div class="detail-header"><div class="detail-kicker">' + pill(classes[kind],labels[kind]) +
    '</div>';
  if (kind === "topics") {
    if (row.parent_id) html += '<div class="breadcrumb">' + ancestors(id).slice(0,-1).map(t => entityLink("topics",t.topic_id)).join(' <span class="crumb-sep">›</span> ') + '</div>';
  }
  if (kind === "laws") {
    html += '<div class="detail-subtitle">' + esc(row.law_name) + '</div><h2>' + esc(row.article_number) + '</h2>';
  } else if (kind === "cases") {
    const fullTitle = title(kind,row);
    const suffix = fullTitle.match(/(【[^】]+】|〔[^〕]+〕)$/);
    const heading = suffix ? fullTitle.slice(0,-suffix[0].length) : fullTitle;
    const parts = heading.match(/^(.{3,32}?)[?:](.+)$/);
    html += '<h2>' + esc(parts ? parts[1] : heading) + '</h2>';
    if (parts) html += '<div class="case-parties">' + esc(parts[2]) + '</div>';
    if (suffix && !(row.case_number || "").replace(/\s/g,"").includes(suffix[0].slice(1,-1).replace(/\s/g,""))) {
      html += '<p class="detail-subtitle">' + esc(suffix[0].slice(1,-1)) + '</p>';
    }
  } else html += '<h2>' + esc(title(kind,row)) + '</h2>';
  html += '</div>';
  if (kind === "cases") {
    html += metadata([["发布年份",row.year ? esc(row.year)+" 年" : ""],["案号",esc(row.case_number)],
      ["案例原件",localSource(row.source_path) + "　" + esc(row.source_locator)]]);
    const cited = links.filter(r => r.kind === "laws");
    const topics = links.filter(r => r.kind === "topics");
    html += detailNavigation([["facts","基本案情",row.facts],["holding","裁判结果",row.holding],
      ["significance","典型意义",row.significance],["citations","引用法条 "+cited.length,cited.length],
      ["related-topics","相关知识点 "+topics.length,topics.length]]);
    html += relationSection("引用法条",cited,"citations");
    html += section("基本案情",row.facts,"facts") + section("争议焦点",row.issues,"issues") +
      section("裁判结果",row.holding,"holding") + section("典型意义",row.significance,"significance");
    html += '<details class="original"><summary>查看案例全文</summary><p class="body-text">' + esc(row.original_text) + '</p></details>';
    html += relationSection("相关知识点",topics,"related-topics");
  } else if (kind === "laws") {
    const cases = links.filter(r => r.kind === "cases");
    const topics = links.filter(r => r.kind === "topics");
    if (row.reference_only) {
      html += metadata([["法规名称",esc(row.law_name)],["原文所引版本",esc(row.version)],
        ["引用来源","人民法院典型案例原文"]]);
      html += relationSection("引用本条的案例",cases,"related-cases");
    } else {
      html += metadata([["法规名称",esc(row.law_name)],["版本",esc(row.version)],
      ["法律依据",esc(row.legal_basis)],["所属章节",esc(row.chapter)],
      ["法规原文",localSource(row.source_path,"Word") + (row.pdf_source ? " · " + localSource(row.pdf_source,"PDF") : "")]]);
      html += detailNavigation([["law-text","法条原文",row.text],["related-cases","关联案例 "+cases.length,cases.length],
        ["related-topics","相关知识点 "+topics.length,topics.length]]);
      html += relationSection("引用本条的案例",cases,"related-cases");
      html += section("法条原文",row.text,"law-text");
      html += relationSection("相关知识点",topics,"related-topics");
    }
  } else {
    const lawNames = row.law_labels.split("|");
    html += section("法律要旨",row.description,"topic-description");
    html += section("分析方法",row.analysis,"topic-analysis");
    html += '<h3>核心法条</h3><div class="children">' +
      row.law_ids.split(",").map((lid,i) => entityLink("laws",lid,lawNames[i])).join("") + '</div>';
    const children = data.topics.filter(t => t.parent_id === id);
    if (children.length) html += '<h3>细分知识点</h3><div class="children">' +
      children.map(t => entityLink("topics",t.topic_id)).join("") + '</div>';
    for (const relKind of ["cases","laws"]) {
      const {own,inherited} = topicRelations(id,relKind);
      html += relationSection("直接关联" + labels[relKind],own,"related-"+relKind);
      if (inherited.length) html += '<details class="inherited"><summary>细分知识点关联的' + labels[relKind] +
        '（' + inherited.length + '）</summary><div class="relations">' +
        inherited.map(relationCard).join("") + '</div></details>';
    }
  }
  $("detail").innerHTML = html;
  $("detail").querySelectorAll("[data-jump]").forEach(button => {
    button.onclick = () => $(button.dataset.jump)?.scrollIntoView({behavior:"smooth",block:"start"});
  });
}

function graphNodes() {
  const {kind,id} = selected;
  if (kind === "topics") {
    const cases = topicRelations(id,"cases");
    const laws = topicRelations(id,"laws");
    const primary = selected.row.law_ids.split(",");
    return [...laws.own.filter(r => primary.includes(r.id)),...cases.own,
      ...laws.own.filter(r => !primary.includes(r.id)),...cases.inherited,...laws.inherited];
  }
  return direct(kind,id);
}
function shortTitle(kind,row) {
  if (kind === "laws") return row.article_number + " " + row.law_name +
    (row.reference_only && row.version ? " " + row.version : "");
  if (kind === "cases") return row.title.replace(/(【[^】]+】|〔[^〕]+〕)$/,"").trim();
  return row.topic_name;
}
function graphNode(kind,id,x,y,width,height,root=false,via=false) {
  const row = lookup(kind,id);
  const name = shortTitle(kind,row);
  const limit = root ? 21 : 11;
  const first = name.slice(0,limit);
  const remainder = name.slice(limit);
  const second = remainder.length > limit ? remainder.slice(0,limit-1) + "…" : remainder;
  const color = colors[kind];
  const middle = x + width/2;
  return '<a href="' + route(kind,id) + '" class="graph-node" aria-label="' + esc(title(kind,row)) +
    '"><title>' + esc(title(kind,row)) + (via ? "（细分知识点关联）" : "") +
    '</title><rect x="' + (x+1) + '" y="' + (y+3) + '" width="' + width +
    '" height="' + height + '" rx="8" fill="#203a3710"/><rect class="node-box" x="' + x +
    '" y="' + y + '" width="' + width + '" height="' + height + '" rx="8" fill="' +
    (root ? "#173a43" : fills[kind]) + '" stroke="' + (root ? "#bda277" : color) + '" stroke-width="1.3"/>' +
    '<circle cx="' + (x+13) + '" cy="' + (y+14) + '" r="3.3" fill="' + (root ? "#e4c48d" : color) + '"/>' +
    '<text x="' + (x+21) + '" y="' + (y+17) + '" font-size="9.5" fill="' +
    (root ? "#e8d2ad" : color) + '" font-weight="600">' + (root ? "当前" : "") +
    labels[kind] + (via ? " · 下级" : "") + '</text>' +
    '<text x="' + middle + '" y="' + (y+(second ? 34 : 42)) + '" text-anchor="middle" font-size="11.2" fill="' +
    (root ? "#fffdf7" : "#263b44") + '" font-weight="500">' + esc(first) + '</text>' +
    (second ? '<text x="' + middle + '" y="' + (y+49) + '" text-anchor="middle" font-size="11.2" fill="' +
      (root ? "#fffdf7" : "#263b44") + '" font-weight="500">' + esc(second) + '</text>' : "") + '</a>';
}
function renderGraph() {
  if (!selected) return;
  const all = graphNodes();
  const visible = graphFilter === "all" ? all : all.filter(n => n.kind === graphFilter);
  const perPage = 8;
  const totalPages = Math.max(1,Math.ceil(visible.length/perPage));
  graphPage = Math.min(graphPage,totalPages-1);
  const nodes = visible.slice(graphPage*perPage,(graphPage+1)*perPage);
  const height = Math.max(167,104+Math.ceil(nodes.length/2)*76);
  const pos = nodes.map((n,i) => ({...n,x:nodes.length===1 ? 90 : i%2 ? 177 : 8,y:104+Math.floor(i/2)*76}));
  let edges = pos.map(n => {
    const y = n.y+29;
    if (nodes.length === 1) return '<path class="graph-edge' + (n.via ? " cross-edge" : "") +
      '" d="M 165 76 L 165 '+n.y+'"/>';
    const near = n.x < 165 ? n.x+145 : n.x;
    return '<path class="graph-edge' + (n.via ? " cross-edge" : "") + '" d="M 165 76 V '+y+' H '+near+'"/>';
  }).join("");
  for (let i=0;i<pos.length;i++) for (let j=i+1;j<pos.length;j++) {
    const a=pos[i], b=pos[j];
    if (direct(a.kind,a.id).some(r => r.kind===b.kind && r.id===b.id))
      edges += '<path class="graph-edge cross-edge" d="M '+(a.x+72.5)+' '+(a.y+58)+' Q 165 '+(a.y+b.y)/2+' '+(b.x+72.5)+' '+b.y+'"/>';
  }
  $("graph").innerHTML = '<svg viewBox="0 0 330 ' + height + '" role="group" aria-label="可点击的案例法条知识点关系图">' +
    edges + graphNode(selected.kind,selected.id,30,10,270,66,true) +
    pos.map(n => graphNode(n.kind,n.id,n.x,n.y,145,58,false,Boolean(n.via))).join("") +
    (nodes.length ? "" : '<text x="165" y="119" font-size="12" text-anchor="middle" fill="#667780">暂无关联</text>') +
    '</svg>';
  $("graph-note").textContent = all.length + " 个关联节点" +
    (selected.kind === "topics" ? " · 含下级关联" : "");
  $("graph-legend").innerHTML = ["all",...types].map(k => {
    const count = k === "all" ? all.length : all.filter(n => n.kind === k).length;
    return '<button data-graph-filter="' + k + '" class="' + (graphFilter === k ? "active" : "") +
      '" aria-pressed="' + (graphFilter === k) + '"' + (!count && k !== "all" ? " disabled" : "") +
      '>' + labels[k] + ' ' + count + '</button>';
  }).join("");
  $("graph-legend").querySelectorAll("button").forEach(button => {
    button.onclick = () => {graphFilter=button.dataset.graphFilter;graphPage=0;renderGraph();};
  });
  $("graph-controls").innerHTML = totalPages > 1 ?
    '<button id="prev-graph"' + (graphPage===0?" disabled":"") + '>上一页</button><span>' +
    (graphPage+1) + " / " + totalPages + '</span><button id="next-graph"' +
    (graphPage===totalPages-1?" disabled":"") + '>下一页</button>' : "";
  if (totalPages > 1) {
    $("prev-graph").onclick = () => {graphPage--;renderGraph();};
    $("next-graph").onclick = () => {graphPage++;renderGraph();};
  }
}

async function start() {
  data = window.SITE_DATA;
  if (location.protocol !== "file:") {
    try {
      const response = await fetch("api/data");
      if (response.ok) data = await response.json();
    } catch (_) { /* The generated offline data remains available. */ }
  }
  if (!data) throw new Error("无法加载项目数据");
  const lawCount = data.laws.length;
  data = {...data,laws:[...data.laws,...citationLawEntries(data.law_case_citations)]};
  buildIndexes();
  $("stats").innerHTML = types.map(k => '<button class="stat" data-stat="' + k + '"><strong>' +
    (k === "laws" ? lawCount : data[k].length) + '</strong><span>' +
    (k === "laws" ? "法条原文" : labels[k]) + '</span></button>').join("");
  $("stats").querySelectorAll("button").forEach(b => b.onclick = () => chooseTab(b.dataset.stat));
  const dialog = $("graph-dialog");
  const graphContent = $("graph-content");
  const graphHome = graphContent.parentElement;
  $("graph-expand").onclick = () => {
    $("graph-expanded-host").appendChild(graphContent);
    dialog.showModal();
  };
  $("graph-close").onclick = () => dialog.close();
  dialog.addEventListener("close",() => {
    graphHome.appendChild(graphContent);
    $("graph-expand").focus();
  });
  $("query").oninput = e => {
    query = e.target.value.trim().toLowerCase();
    browse = query ? "all" : (selected ? selected.kind : "cases");
    filter = "";
    renderBrowser();
  };
  document.addEventListener("keydown",e => {
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey &&
        !["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName) &&
        !document.activeElement?.isContentEditable) {
      e.preventDefault();
      $("query").focus();
    }
  });
  window.addEventListener("hashchange",handleRoute);
  if (location.hash) handleRoute();
  if (!selected) select("cases",data.cases[0].case_id,false);
}
start().catch(error => {
  $("detail").innerHTML = '<div class="empty">数据加载失败：' + esc(error.message) + '</div>';
  console.error(error);
});
