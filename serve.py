from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import csv, json

ROOT = Path(__file__).resolve().parent
FILES = {name: ROOT / 'data' / f'{name}.csv' for name in
         ('cases', 'laws', 'topics', 'case_law_citations', 'law_case_citations',
          'case_topic_links', 'law_topic_links')}

def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

class Handler(SimpleHTTPRequestHandler):
    def send_head(self):
        path = Path(self.translate_path(self.path)).resolve()
        if path == ROOT:
            path = ROOT / "index.html"
        public = [ROOT / name for name in ("index.html", "styles.css", "app.js", "site-data.js")]
        if path not in public and not any(
            path.is_relative_to(ROOT / "sources" / folder) and path.suffix.lower() in {".pdf", ".docx"}
            for folder in ("cases", "laws")
        ):
            return self.send_error(404)
        return super().send_head()

    def do_GET(self):
        if self.path == '/api/data':
            payload = {k: read_csv(v) for k, v in FILES.items()}
            b = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(200); self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(b))); self.end_headers(); self.wfile.write(b)
            return
        super().do_GET()
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

if __name__ == '__main__':
    print('反垄断法知识库：http://localhost:8765')
    ThreadingHTTPServer(('127.0.0.1', 8765), Handler).serve_forever()
