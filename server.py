#!/usr/bin/env python3
"""Comic web viewer - serves comics from <data_dir>/<comic_name>/*.jpg

Usage: python3 server.py [--data DIR] [--port PORT]
"""

import argparse
import http.server
import os
import re
import shutil
import urllib.parse
from pathlib import Path

SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}


class ComicHandler(http.server.BaseHTTPRequestHandler):

    def do_GET(self):
        path = urllib.parse.unquote(self.path)

        if path == "/" or path == "/index.html":
            self._serve_index()
            return

        if path.startswith("/data/"):
            self._serve_file(path[1:])
            return

        m = re.match(r"^/comic/([^/]+)$", path)
        if m:
            self._serve_comic(m.group(1))
            return

        self.send_error(404)

    def _serve_index(self):
        comics = sorted([d.name for d in self.DATA_DIR.iterdir() if d.is_dir()])

        items = ""
        for c in comics:
            items += f'<li class="comic-item"><a href="/comic/{urllib.parse.quote(c)}">{c}</a></li>'

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Comics</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #1a1a2e; color: #eee; padding: 16px; }}
  h1 {{ font-size: 1.4rem; margin-bottom: 16px; text-align: center; }}
  .search-container {{ margin-bottom: 16px; }}
  #searchInput {{ width: 100%; padding: 12px 16px; background: #16213e; border: 1px solid #333; border-radius: 10px; color: #eee; font-size: 1rem; outline: none; }}
  #searchInput:focus {{ border-color: #7ec8e3; }}
  ul {{ list-style: none; display: flex; flex-direction: column; gap: 8px; }}
  a {{ display: block; padding: 14px 16px; background: #16213e; color: #eee; text-decoration: none; border-radius: 10px; font-size: 1.1rem; }}
  a:active {{ background: #0f3460; }}
  span {{ color: #888; font-size: 0.85rem; margin-left: 6px; }}
</style>
</head>
<body>
<h1>Comics</h1>
<div class="search-container">
  <input type="text" id="searchInput" placeholder="Search comics..." autofocus>
</div>
{"<p id='emptyMsg' style='text-align:center;color:#666;padding:40px'>No comics found. Add folders to data/</p>" if not comics else "<p id='emptyMsg' style='text-align:center;color:#666;padding:40px;display:none'>No matching comics</p>"}
<ul id="comicList">{items}</ul>

<script>
  const searchInput = document.getElementById('searchInput');
  const comicList = document.getElementById('comicList');
  const items = comicList.getElementsByClassName('comic-item');
  const emptyMsg = document.getElementById('emptyMsg');

  searchInput.addEventListener('input', () => {{
    const query = searchInput.value.toLowerCase();
    let visibleCount = 0;
    
    for (const item of items) {{
      const text = item.textContent.toLowerCase();
      if (text.includes(query)) {{
        item.style.display = '';
        visibleCount++;
      }} else {{
        item.style.display = 'none';
      }}
    }}
    
    emptyMsg.style.display = visibleCount === 0 ? '' : 'none';
  }});
</script>
</body>
</html>"""
        self._send_html(html)

    def _serve_comic(self, comic_name):
        safe_name = os.path.basename(comic_name)
        comic_dir = self.DATA_DIR / safe_name
        if not comic_dir.is_dir():
            self.send_error(404, "Comic not found")
            return

        def natkey(p):
            """Natural sort: split stem on digits, convert digit parts to int."""
            parts = re.split(r"(\d+)", p.stem)
            return [int(x) if x.isdigit() else x.lower() for x in parts]

        pages = sorted(
            [p for p in comic_dir.iterdir() if p.suffix.lower() in SUPPORTED_EXTS],
            key=natkey,
        )
        if not pages:
            self.send_error(404, "No pages found")
            return

        # debug: print first 5 and last 5 to verify sort order
        print(f"[{safe_name}] {len(pages)} pages: {[p.name for p in pages[:5]]} ... {[p.name for p in pages[-5:]]}")

        total = len(pages)
        urls_js = "[" + ", ".join(
            f"'{urllib.parse.quote(p.name)}'"
            for p in pages
        ) + "]"

        # Scroll mode: placeholder divs, lazy-loaded via IntersectionObserver
        slots = "\n".join(
            f'<div class="slot" data-i="{i}" data-src="{safe_name}/{urllib.parse.quote(p.name)}"></div>'
            for i, p in enumerate(pages)
        )

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>{safe_name}</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: -apple-system, BlinkMacSystemFont, sans-serif; background: #000; color: #eee; }}
  .topbar {{ display: flex; justify-content: space-between; align-items: center; padding: 8px 12px; background: #1a1a2e; font-size: 0.9rem; position: fixed; top: 0; left: 0; right: 0; z-index: 10; }}
  .topbar a {{ color: #7ec8e3; text-decoration: none; }}
  .topbar .title {{ overflow: hidden; text-overflow: ellipsis; white-space: nowrap; margin: 0 8px; }}
  .topbar button {{ background: #16213e; color: #7ec8e3; border: none; padding: 4px 10px; border-radius: 6px; font-size: 0.8rem; cursor: pointer; -webkit-appearance: none; }}
  .topbar button:active {{ background: #0f3460; }}
  .topjump {{ display: flex; align-items: center; gap: 3px; font-size: 0.78rem; }}
  .topjump input {{ width: 36px; background: #16213e; border: 1px solid #333; color: #eee; padding: 3px 5px; border-radius: 4px; text-align: center; font-size: 0.78rem; }}
  #scrollPos {{ display: none; }}
  .topjumpTotal {{ color: #666; }}

  /* scroll mode */
  #scrollView {{ padding-top: 42px; }}
  .slot {{ width: 100%; min-height: 100px; }}
  .slot img {{ display: block; width: 100%; height: auto; }}
  #scrollView > img {{ display: block; width: 100%; height: auto; }}

  /* spinner */
  .slot.loading {{ display: flex; align-items: center; justify-content: center; }}
  .slot.loading::after {{ content: ""; width: 28px; height: 28px; border: 3px solid #333; border-top-color: #7ec8e3; border-radius: 50%; animation: spin 0.8s linear infinite; }}
  @keyframes spin {{ to {{ transform: rotate(360deg); }} }}

  /* page mode (hidden by default) */
  #pageView {{ display: none; height: 100dvh; flex-direction: column; }}
  body.paged #scrollView {{ display: none; }}
  body.paged #pageView {{ display: flex; }}
  #pageImgWrap {{ flex: 1; display: flex; align-items: center; justify-content: center; overflow: hidden; padding: 44px 0 50px 0; }}
  #pageImg {{ display: block; max-width: 100%; max-height: 100%; width: auto; height: auto; object-fit: contain; }}
  .navbar {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 8px 12px; background: #1a1a2e; position: fixed; bottom: 0; left: 0; right: 0; }}
  .navbar button {{ color: #7ec8e3; background: #16213e; border: none; font-size: 1rem; padding: 8px 12px; border-radius: 8px; cursor: pointer; -webkit-appearance: none; white-space: nowrap; }}
  .navbar button:active {{ background: #0f3460; }}
  .navbar button:disabled {{ color: #444; }}
  .jump {{ display: flex; align-items: center; gap: 4px; font-size: 0.85rem; }}
  .jump input {{ width: 44px; background: #16213e; border: 1px solid #333; color: #eee; padding: 4px 6px; border-radius: 4px; text-align: center; font-size: 0.85rem; }}
  .jump span {{ color: #888; }}
</style>
</head>
<body>
<div class="topbar">
  <a href="/">&#8592; Back</a>
  <div class="title">{safe_name}</div>
  <div class="topjump">
    <input type="number" id="jumpInputTop" value="1" min="1" max="{total}" placeholder="pg">
    <span class="topjumpTotal">/ {total}</span>
  </div>
  <button id="modeToggle" onclick="toggleMode()">Page</button>
</div>

<div id="scrollView">{slots}</div>

<div id="pageView">
  <div id="pageImgWrap">
    <img id="pageImg" src="" alt="">
  </div>
  <div class="navbar">
    <button id="prevBtn" disabled>&#9664; Prev</button>
    <div class="jump">
      <input type="number" id="jumpInput" value="1" min="1" max="{total}">
      <span>/ {total}</span>
    </div>
    <button id="nextBtn">{'Next &#9654;' if total > 1 else 'Next &#9654;'}</button>
  </div>
</div>

<script>
  const COMIC = '{safe_name}';
  const names = {urls_js};
  const total = {total};

  const slots = document.querySelectorAll('.slot');
  const jumpInputTop = document.getElementById('jumpInputTop');
  const jumpInput = document.getElementById('jumpInput');
  const pageImg = document.getElementById('pageImg');
  const prevBtn = document.getElementById('prevBtn');
  const nextBtn = document.getElementById('nextBtn');
  const modeToggle = document.getElementById('modeToggle');

  const loaded = new Set();
  let jumping = false;
  let jumpTimer = null;
  let cur = 0;

  function loadSlot(slot) {{
    const i = parseInt(slot.dataset.i);
    if (loaded.has(i)) return;
    loaded.add(i);
    slot.classList.add('loading');
    const img = document.createElement('img');
    img.src = '/data/' + COMIC + '/' + names[i];
    img.alt = 'page ' + (i + 1);
    img.onload = () => {{
      slot.innerHTML = '';
      slot.appendChild(img);
      slot.classList.remove('loading');
    }};
    img.onerror = () => {{
      slot.classList.remove('loading');
      loaded.delete(i);
      // retry once after 2 seconds
      if (!slot.dataset.retried) {{
        slot.dataset.retried = 'true';
        setTimeout(() => loadSlot(slot), 2000);
      }}
    }};
  }}

  const observer = new IntersectionObserver((entries) => {{
    if (jumping) return;
    
    entries.forEach(e => {{
      if (e.isIntersecting) {{
        loadSlot(e.target);
      }}
    }});

    // Find the slot most prominent in the viewport to update page number
    let best = null;
    let maxRatio = 0;
    slots.forEach(s => {{
      // Simple approximation: check if top of slot is near top of viewport
      const rect = s.getBoundingClientRect();
      const visibleHeight = Math.min(rect.bottom, window.innerHeight) - Math.max(rect.top, 0);
      if (visibleHeight > 0) {{
        const ratio = visibleHeight / rect.height;
        if (ratio > maxRatio) {{
          maxRatio = ratio;
          best = s;
        }}
        // Priority to slots near the top of the viewport
        if (rect.top >= 0 && rect.top < window.innerHeight / 3) {{
           best = s;
           return;
        }}
      }}
    }});

    if (best) {{
        const p = parseInt(best.dataset.i) + 1;
        if (document.activeElement !== jumpInputTop) jumpInputTop.value = p;
        cur = p - 1;
        jumpInput.value = p;
    }}
  }}, {{ rootMargin: '100% 0px', threshold: [0, 0.1, 0.5, 1.0] }});

  slots.forEach(s => observer.observe(s));

  // detect scroll-settle after a jump to re-enable observer
  window.addEventListener('scroll', () => {{
    if (!jumping) return;
    clearTimeout(jumpTimer);
    jumpTimer = setTimeout(() => {{ jumping = false; }}, 400);
  }}, {{ passive: true }});

  // ---- page jump in topbar (works in both modes) ----
  jumpInputTop.onchange = () => {{
    let v = parseInt(jumpInputTop.value);
    if (v < 1 || v > total) {{ jumpInputTop.value = cur + 1; return; }}
    if (document.body.classList.contains('paged')) {{
      go(v - 1);
    }} else {{
      cur = v - 1;
      jumping = true;
      loadSlot(slots[cur]);
      slots[cur].scrollIntoView({{ behavior: 'smooth' }});
    }}
  }};

  // ---- page mode ----
  function go(n) {{
    if (n < 0 || n >= total) return;
    cur = n;
    pageImg.src = '/data/' + COMIC + '/' + names[cur];
    pageImg.alt = 'page ' + (cur + 1);
    jumpInput.value = cur + 1;
    jumpInputTop.value = cur + 1;
    prevBtn.disabled = cur === 0;
    nextBtn.disabled = cur === total - 1;
  }}
  prevBtn.onclick = () => go(cur - 1);
  nextBtn.onclick = () => go(cur + 1);

  jumpInput.onchange = () => {{
    const v = parseInt(jumpInput.value);
    if (v >= 1 && v <= total) go(v - 1);
    else jumpInput.value = cur + 1;
  }};

  // ---- default mode: scroll on touch devices, page on desktop ----
  const isMobile = window.matchMedia('(pointer: coarse)').matches || navigator.maxTouchPoints > 0;
  if (!isMobile) {{
    document.body.classList.add('paged');
    modeToggle.textContent = 'Scroll';
  }}

  // ---- mode toggle ----
  function toggleMode() {{
    document.body.classList.toggle('paged');
    const paged = document.body.classList.contains('paged');
    modeToggle.textContent = paged ? 'Scroll' : 'Page';
    if (paged) {{
      go(cur);
    }}
  }}

  // ---- touch + keyboard (page mode only) ----
  let touchStartX = 0;
  document.addEventListener('touchstart', e => {{
    if (e.target.tagName === 'INPUT' || e.target.tagName === 'BUTTON') return;
    touchStartX = e.touches[0].clientX;
  }});
  document.addEventListener('touchend', e => {{
    if (!document.body.classList.contains('paged')) return;
    const dx = e.changedTouches[0].clientX - touchStartX;
    if (Math.abs(dx) > 60) go(dx < 0 ? cur + 1 : cur - 1);
  }});
  document.addEventListener('keydown', e => {{
    if (!document.body.classList.contains('paged')) return;
    if (e.key === 'ArrowRight') go(cur + 1);
    if (e.key === 'ArrowLeft') go(cur - 1);
  }});

  // init page mode image
  pageImg.src = '/data/' + COMIC + '/' + names[0];
</script>
</body>
</html>"""
        self._send_html(html)

    def _serve_file(self, path):
        # path is "data/comic_name/file.jpg" — strip the "data/" prefix
        # and resolve against the real DATA_DIR
        rel = os.path.relpath(os.path.normpath(path), "data")
        if rel.startswith(".."):
            self.send_error(403)
            return
        filepath = (self.DATA_DIR / rel).resolve()
        if not filepath.is_relative_to(self.DATA_DIR):
            self.send_error(403)
            return
        if not filepath.is_file():
            self.send_error(404)
            return

        ext = filepath.suffix.lower()

        self.send_response(200)
        self.send_header(
            "Content-Type", MIME_TYPES.get(ext, "application/octet-stream")
        )
        self.send_header("Content-Length", filepath.stat().st_size)
        self.end_headers()
        with open(filepath, "rb") as f:
            shutil.copyfileobj(f, self.wfile)

    def _send_html(self, html):
        data = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", len(data))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        print(f"{self.client_address[0]} - {format % args}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Comic web viewer")
    parser.add_argument("--data", default="data", help="Data directory (default: data)")
    parser.add_argument("--port", type=int, default=8080, help="Port (default: 8080)")
    args = parser.parse_args()

    DATA_DIR = Path(args.data).resolve()
    PORT = args.port

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ComicHandler.DATA_DIR = DATA_DIR

    print(f"Serving comics from {DATA_DIR}")
    print(f"Open http://localhost:{PORT} on your phone")
    print("Make sure your phone is on the same WiFi network")
    http.server.ThreadingHTTPServer(("0.0.0.0", PORT), ComicHandler).serve_forever()
