"""
Scraper module for beta.churchofjesuschrist.org/study
Handles:
1. High-level category & collection directory tree indexing (cached in library_tree.json).
2. Cover thumbnail downloading and caching.
3. On-demand downloading and caching of individual books and reading leaves.
   - Saves clean, semantic HTML preserving headings, verses, italics, bold, and footnotes.
   - Handles multi-level structures (Books -> Divisions -> Chapters -> Content)
     as well as direct single-page documents (e.g. The Living Christ).
4. Re-syncing of existing downloaded books during directory sync (without scraping new ones).
"""

import hashlib
import html as html_escape
import json
import os
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import List, Dict, Optional, Callable, Tuple
from bs4 import BeautifulSoup

BASE_URL = "https://beta.churchofjesuschrist.org"

class Scraper:
    def __init__(self, cache_dir: Optional[str] = None):
        if cache_dir is None:
            self.cache_dir = os.path.expanduser("~/.cache/scripturelibrary")
        else:
            self.cache_dir = cache_dir

        self.thumbnails_dir = os.path.join(self.cache_dir, "thumbnails")
        self.books_dir = os.path.join(self.cache_dir, "books")
        os.makedirs(self.thumbnails_dir, exist_ok=True)
        os.makedirs(self.books_dir, exist_ok=True)
        self.cache_file = os.path.join(self.cache_dir, "library_tree.json")

    def get_book_slug(self, path: str) -> str:
        """Derives a safe filesystem directory slug from a web path."""
        clean = path.split("?")[0].strip("/")
        return re.sub(r"[^a-zA-Z0-9_-]", "_", clean)

    def is_book_downloaded(self, path: str) -> bool:
        """Returns True if the book's metadata and content have been cached locally."""
        slug = self.get_book_slug(path)
        meta_file = os.path.join(self.books_dir, slug, "meta.json")
        if not os.path.exists(meta_file):
            return False
        try:
            with open(meta_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return bool(data.get("downloaded", True))
        except Exception:
            return False

    def load_book_meta(self, path: str) -> Optional[Dict]:
        """Loads cached metadata for a downloaded book."""
        slug = self.get_book_slug(path)
        meta_file = os.path.join(self.books_dir, slug, "meta.json")
        if os.path.exists(meta_file):
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None
        return None

    def load_content_html(self, book_path: str, chapter_file: str) -> Optional[str]:
        """Loads the saved HTML content for a chapter or single-page document."""
        slug = self.get_book_slug(book_path)
        full_path = os.path.join(self.books_dir, slug, chapter_file)
        if os.path.exists(full_path):
            try:
                with open(full_path, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                return None
        return None

    def get_downloaded_books(self) -> List[Dict]:
        """Returns a list of all currently downloaded books in cache."""
        downloaded = []
        if not os.path.exists(self.books_dir):
            return downloaded
        for entry in os.listdir(self.books_dir):
            meta_file = os.path.join(self.books_dir, entry, "meta.json")
            if os.path.exists(meta_file):
                try:
                    with open(meta_file, "r", encoding="utf-8") as f:
                        meta = json.load(f)
                        if meta.get("downloaded"):
                            downloaded.append(meta)
                except Exception:
                    pass
        return downloaded

    def fetch_soup(self, path: str) -> BeautifulSoup:
        clean_path = path.split("?")[0]
        url = f"{BASE_URL}{clean_path}?lang=eng"
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        return BeautifulSoup(html, "html.parser")

    def parse_library_items(self, path: str) -> List[Dict]:
        """
        Parses collection and category tiles in the given path.
        Terminal rules:
        - Single-page documents (Proclamations, Articles of Faith, etc.)
          have reading body blocks and should not be crawled for sub-items.
        - Book/issue chapter tables-of-contents (horizontal tiles) are terminal books.
        - Only links that are actual collection/category tile elements are collected.
        """
        soup = self.fetch_soup(path)
        current_clean_path = path.split("?")[0].rstrip("/")

        has_body_block = bool(soup.find(class_=lambda c: c and "body-block" in c.lower()))
        if has_body_block:
            return []

        has_horizontal_toc = bool(soup.find(class_=lambda c: c and "horizontal-tiles" in c))
        has_portrait_tiles = bool(soup.find(class_=lambda c: c and ("nhfpma_tile" in c.lower() or "portraitcontainer" in c.lower())))
        # Some current pages use a generic portrait/tile naming pattern instead.
        if not has_portrait_tiles:
            has_portrait_tiles = bool(soup.find(class_=lambda c: c and ("portrait" in c.lower() or "tile" in c.lower())))

        if has_horizontal_toc and not has_portrait_tiles:
            return []

        if not has_portrait_tiles:
            return []

        items = []
        seen_paths = {current_clean_path, "/study", ""}

        for a in soup.find_all("a", href=True):
            href = a["href"].split("?")[0].rstrip("/")
            if not href.startswith("/study"):
                continue
            if href in seen_paths:
                continue
            if current_clean_path.startswith(href) and current_clean_path != "/study":
                continue

            parent_classes = " ".join(a.parent.get("class", [])) if a.parent and a.parent.get("class") else ""
            a_classes = " ".join(a.get("class", []))
            combined_classes = f"{parent_classes} {a_classes}".lower()

            if "horizontal-tiles" in combined_classes:
                continue

            is_tile = (
                any(k in combined_classes for k in ["tile", "portrait", "card"]) or
                bool(a.find_parent(class_=lambda c: c and ("tile" in c.lower() or "portrait" in c.lower())))
            )
            if not is_tile:
                continue

            img_el = a.find("img")
            title_el = a.find(class_=re.compile(r"title", re.I))
            title = title_el.get_text(strip=True) if title_el else a.get_text(strip=True)
            title = re.sub(r"^Collection", "", title).strip()

            if not title:
                continue

            img_src = None
            if img_el:
                img_src = img_el.get("src") or img_el.get("data-src")

            seen_paths.add(href)
            items.append({
                "title": title,
                "path": f"{href}?lang=eng",
                "image": img_src,
                "thumbnail": None,
                "children": []
            })

        return items

    def download_thumbnail(self, image_url: str) -> Optional[str]:
        if not image_url:
            return None
        try:
            h = hashlib.sha256(image_url.encode("utf-8")).hexdigest()[:16] + ".jpg"
            dest = os.path.join(self.thumbnails_dir, h)
            rel_path = os.path.join("thumbnails", h)

            if os.path.exists(dest) and os.path.getsize(dest) > 0:
                return rel_path

            req = urllib.request.Request(
                image_url,
                headers={
                    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                    "Accept": "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"
                }
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = resp.read()

            with open(dest, "wb") as f:
                f.write(data)

            return rel_path
        except Exception:
            return None

    def resolve_thumbnail_path(self, item: Dict) -> Optional[str]:
        thumb_rel = item.get("thumbnail")
        if thumb_rel:
            full = os.path.join(self.cache_dir, thumb_rel)
            if os.path.exists(full) and os.path.getsize(full) > 0:
                return full

        img_url = item.get("image")
        if img_url:
            h = hashlib.sha256(img_url.encode("utf-8")).hexdigest()[:16] + ".jpg"
            full = os.path.join(self.thumbnails_dir, h)
            if os.path.exists(full) and os.path.getsize(full) > 0:
                return full

        return None

    def _clean_inline_markup(self, el) -> str:
        """Preserves inner text, italic, bold, and superscript note markers with clickable refs."""
        output = []
        for child in el.children:
            if child.name is None:
                output.append(html_escape.escape(str(child)))
            elif child.name in ("em", "i"):
                output.append(f"<em>{self._clean_inline_markup(child)}</em>")
            elif child.name in ("strong", "b"):
                output.append(f"<strong>{self._clean_inline_markup(child)}</strong>")
            elif child.name == "sup":
                marker = child.get("data-value") or child.get("aria-label") or child.get_text(strip=True)
                if marker:
                    output.append(f'<sup class="marker">{html_escape.escape(marker)}</sup>')
            elif child.name == "span" and "verse-number" in child.get("class", []):
                vn = child.get_text(strip=True)
                output.append(f'<span class="verse-number">{html_escape.escape(vn)} </span>')
            elif child.name == "a":
                classes = child.get("class", [])
                href = child.get("href", "")
                if any("study-note-ref" in c for c in classes):
                    sup = child.find("sup")
                    marker = (sup.get("data-value") or sup.get("aria-label") or sup.get_text(strip=True)) if sup else ""
                    if sup:
                        sup.decompose()
                    word_text = child.get_text(" ", strip=True)
                    marker_html = f'<a class="study-note-ref" href="{html_escape.escape(href)}"><sup class="marker">{html_escape.escape(marker)}</sup></a>' if marker else ""
                    output.append(f"{html_escape.escape(word_text)}{marker_html}")
                elif href:
                    inner = self._clean_inline_markup(child)
                    output.append(f'<a href="{html_escape.escape(href)}" class="reference-link">{inner}</a>')
                else:
                    output.append(self._clean_inline_markup(child))
            elif child.name in ("span", "small"):
                output.append(self._clean_inline_markup(child))
            else:
                output.append(self._clean_inline_markup(child))
        return "".join(output).strip()

    def clean_article_html(self, soup: BeautifulSoup, title_fallback: str = "") -> str:
        """
        Extracts clean semantic HTML for a chapter or single-page document.
        Preserves exact heading hierarchy (book title, subtitle, book summary,
        chapter number, italicized chapter study summary), verses with numbers,
        element IDs and destination anchors on paragraphs and headings, italics,
        bold, and footnotes with active cross-reference links.
        """
        main = soup.find("article") or soup.find("main") or soup
        parts = []

        # 1. Header block
        header = main.find("header")
        hdr_parts = []
        if header:
            for child in header.find_all(recursive=False):
                tag_name = child.name
                classes = child.get("class", [])
                cid = child.get("id")
                c_data_aid = child.get("data-aid")
                id_attr = f' id="{html_escape.escape(cid)}"' if cid else ""
                aid_attr = f' data-aid="{html_escape.escape(c_data_aid)}"' if c_data_aid else ""
                attrs = f"{id_attr}{aid_attr}"
                anchor = f'<a name="{html_escape.escape(cid)}"></a>' if cid else ""

                if tag_name in ("span", "figure") and not child.get_text(strip=True):
                    continue

                text = child.get_text(" ", strip=True)
                if not text:
                    continue

                is_title_number = "title-number" in classes or (cid and "title_number" in cid.lower())
                is_study_summary = "study-summary" in classes or (cid and "study_summary" in cid.lower())
                is_subtitle = "subtitle" in classes or (cid and "subtitle" in cid.lower())
                is_intro = "intro" in classes or (cid and "intro" in cid.lower())
                is_h1 = tag_name == "h1" or ("title" in classes and not is_title_number)

                cleaned_text = self._clean_inline_markup(child)
                if not cleaned_text:
                    continue

                if is_h1:
                    hdr_parts.append(f'<h1 class="book-title"{attrs}>{anchor}{cleaned_text}</h1>')
                elif is_subtitle:
                    hdr_parts.append(f'<p class="subtitle"{attrs}>{anchor}{cleaned_text}</p>')
                elif is_intro:
                    hdr_parts.append(f'<p class="intro"{attrs}>{anchor}{cleaned_text}</p>')
                elif is_title_number:
                    hdr_parts.append(f'<h2 class="title-number"{attrs}>{anchor}{cleaned_text}</h2>')
                elif is_study_summary:
                    hdr_parts.append(f'<p class="study-summary"{attrs}><em>{anchor}{cleaned_text}</em></p>')
                else:
                    hdr_parts.append(f'<p class="header-meta"{attrs}>{anchor}{cleaned_text}</p>')
        elif title_fallback:
            hdr_parts.append(f'<h1 class="book-title">{html_escape.escape(title_fallback)}</h1>')

        if hdr_parts:
            parts.append('<header class="content-header">\n  ' + "\n  ".join(hdr_parts) + "\n</header>")

        # 2. Main Body Content
        body_block = main.find(class_=lambda c: c and "body-block" in c) or main
        body_parts = []

        for el in body_block.find_all(["p", "h2", "h3", "h4", "h5", "h6", "blockquote", "section"]):
            if el.find_parent(["header", "footer", "nav", "aside"]):
                continue
            if el.name == "section":
                continue

            classes = el.get("class", [])
            cid = el.get("id")
            c_data_aid = el.get("data-aid")
            id_attr = f' id="{html_escape.escape(cid)}"' if cid else ""
            aid_attr = f' data-aid="{html_escape.escape(c_data_aid)}"' if c_data_aid else ""
            attrs = f"{id_attr}{aid_attr}"
            anchor = f'<a name="{html_escape.escape(cid)}"></a>' if cid else ""

            cleaned = self._clean_inline_markup(el)
            if not cleaned:
                continue

            if el.name.startswith("h"):
                body_parts.append(f'<{el.name}{attrs}>{anchor}{cleaned}</{el.name}>')
            elif el.name == "blockquote":
                body_parts.append(f'<blockquote{attrs}>{anchor}{cleaned}</blockquote>')
            elif "verse" in classes:
                body_parts.append(f'<p class="verse"{attrs}>{anchor}{cleaned}</p>')
            else:
                body_parts.append(f'<p{attrs}>{anchor}{cleaned}</p>')

        if body_parts:
            parts.append('<div class="content-body">\n  ' + "\n  ".join(body_parts) + "\n</div>")

        # 3. Footnotes
        ft = soup.find(class_=lambda c: c and ("inlineFootnotes" in c or "footnotes" in c)) or soup.find("footer")
        if ft:
            lis = ft.find_all("li")
            if lis:
                ft_items = []
                for li in lis:
                    marker = li.get("data-full-marker", "")
                    p = li.find("p")
                    pid = p.get("id") if p else (li.get("id") or "")

                    note_id = ""
                    if pid:
                        note_id = pid.replace("_p1", "")
                    elif marker:
                        note_id = f"note{marker}"

                    cleaned_content = self._clean_inline_markup(li)
                    if not cleaned_content:
                        continue

                    anchors = []
                    if note_id:
                        anchors.append(f'<a name="{html_escape.escape(note_id)}"></a>')
                    if pid and pid != note_id:
                        anchors.append(f'<a name="{html_escape.escape(pid)}"></a>')
                    anchors_html = "".join(anchors)

                    marker_badge = f'<span class="footnote-marker"><strong>{html_escape.escape(marker)} </strong></span>' if marker else ""
                    li_id_attr = f' id="{html_escape.escape(note_id or pid)}"' if (note_id or pid) else ""
                    ft_items.append(f'    <li{li_id_attr}>{anchors_html}{marker_badge}{cleaned_content}</li>')
                if ft_items:
                    parts.append('<section class="content-footnotes" id="footnotes">\n  <h3>Footnotes</h3>\n  <ul>\n' + "\n".join(ft_items) + "\n  </ul>\n</section>")

        return "\n\n".join(parts)
    def scrape_book(self, path: str, title: str, progress_callback: Optional[Callable[[str, int, int], None]] = None) -> Dict:
        """Scrapes and caches a book or leaf, including its chapters/content."""
        slug = self.get_book_slug(path)
        book_dir = os.path.join(self.books_dir, slug)
        chapters_dir = os.path.join(book_dir, "chapters")
        os.makedirs(chapters_dir, exist_ok=True)

        if progress_callback:
            progress_callback(f"Inspecting structure for {title}...", 0, 1)

        soup = self.fetch_soup(path)
        body_block = soup.find(class_=lambda c: c and "body-block" in c)
        manifest = soup.find(["nav", "div"], class_=lambda c: c and "manifest" in c)
        articles = soup.find_all("article", class_=lambda c: c and "list-tile" in c)
        accordions = soup.find_all("details", class_=lambda c: c and ("accordion-drawer" in c or "eden-accordion-drawer" in c))

        # 1. Single-page document (e.g. The Living Christ, The Family Proclamation)
        if body_block and not manifest and not articles and not accordions:
            if progress_callback:
                progress_callback(f"Formatting {title}...", 1, 1)

            html = self.clean_article_html(soup, title)
            content_file = "content.html"
            with open(os.path.join(book_dir, content_file), "w", encoding="utf-8") as f:
                f.write(html)

            meta = {
                "title": title,
                "path": path,
                "is_single_page": True,
                "content_file": content_file,
                "downloaded": True,
                "children": []
            }
            self._save_book_meta(book_dir, meta)
            return meta

        # 2. Structured book/manual with manifest navigation
        if not manifest:
            manifest = soup.find("nav")

        children = []
        content_tasks = []

        if manifest and manifest.find("ul"):
            top_lis = manifest.find("ul").find_all("li", recursive=False)
            for li in top_lis:
                det = li.find("details")
                if det:
                    summary = det.find("summary")
                    section_title = summary.get_text(" ", strip=True) if summary else "Section"
                    links = det.find_all("a", href=True)
                    contents_link = next((a for a in links if a.get_text(" ", strip=True).lower() == "contents"), None)
                    sub_links = [a for a in links if a is not contents_link]

                    if len(sub_links) == 1:
                        # Single-chapter section (e.g. Enos, Jarom, Omni, Words of Mormon)
                        a = sub_links[0]
                        child_path = a["href"]
                        child_file = os.path.join("chapters", f"{self.get_book_slug(child_path)}.html")
                        children.append({
                            "title": section_title,
                            "path": child_path,
                            "is_single_page": True,
                            "content_file": child_file,
                            "children": []
                        })
                        content_tasks.append((child_path, section_title, child_file))
                    elif len(sub_links) > 1:
                        # Multi-chapter division (e.g. 1 Nephi with 22 chapters, PMG Ch 3 with 6 lessons)
                        div_path = contents_link["href"] if contents_link else sub_links[0]["href"]
                        sub_children = []
                        for a in sub_links:
                            meta_el = a.find(class_=lambda c: c and "meta--primary" in c)
                            title_el = a.find(class_=lambda c: c and "title" in c.lower())
                            m_txt = meta_el.get_text(" ", strip=True) if meta_el else ""
                            t_txt = title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)
                            if m_txt and t_txt and m_txt not in t_txt:
                                child_title = f"{m_txt}: {t_txt}"
                            else:
                                child_title = t_txt or m_txt
                            child_path = a["href"]
                            child_file = os.path.join("chapters", f"{self.get_book_slug(child_path)}.html")
                            sub_children.append({
                                "title": child_title,
                                "path": child_path,
                                "is_single_page": True,
                                "content_file": child_file,
                                "children": []
                            })
                            content_tasks.append((child_path, child_title, child_file))
                        children.append({
                            "title": section_title,
                            "path": div_path,
                            "is_single_page": False,
                            "children": sub_children
                        })
                else:
                    a = li.find("a", href=True)
                    if a:
                        meta_el = a.find(class_=lambda c: c and "meta--primary" in c)
                        title_el = a.find(class_=lambda c: c and "title" in c.lower())
                        m_txt = meta_el.get_text(" ", strip=True) if meta_el else ""
                        t_txt = title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)
                        if m_txt and t_txt and m_txt not in t_txt:
                            child_title = f"{m_txt}: {t_txt}"
                        else:
                            child_title = t_txt or m_txt
                        child_path = a["href"]
                        child_file = os.path.join("chapters", f"{self.get_book_slug(child_path)}.html")
                        children.append({
                            "title": child_title,
                            "path": child_path,
                            "is_single_page": True,
                            "content_file": child_file,
                            "children": []
                        })
                        content_tasks.append((child_path, child_title, child_file))

        # Fallback if manifest was not present or yielded no children:
        if not children and accordions:
            for det in accordions:
                summary = det.find("summary")
                section_title = summary.get_text(" ", strip=True) if summary else "Section"
                links = det.find_all("a", href=True)
                contents_link = next((a for a in links if a.get_text(" ", strip=True).lower() == "contents"), None)
                sub_links = [a for a in links if a is not contents_link]
                if len(sub_links) == 1:
                    a = sub_links[0]
                    child_path = a["href"]
                    child_file = os.path.join("chapters", f"{self.get_book_slug(child_path)}.html")
                    children.append({
                        "title": section_title,
                        "path": child_path,
                        "is_single_page": True,
                        "content_file": child_file,
                        "children": []
                    })
                    content_tasks.append((child_path, section_title, child_file))
                elif len(sub_links) > 1:
                    div_path = contents_link["href"] if contents_link else sub_links[0]["href"]
                    sub_children = []
                    for a in sub_links:
                        title_el = a.find(class_=lambda c: c and "title" in c.lower())
                        child_title = title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)
                        child_path = a["href"]
                        child_file = os.path.join("chapters", f"{self.get_book_slug(child_path)}.html")
                        sub_children.append({
                            "title": child_title,
                            "path": child_path,
                            "is_single_page": True,
                            "content_file": child_file,
                            "children": []
                        })
                        content_tasks.append((child_path, child_title, child_file))
                    children.append({
                        "title": section_title,
                        "path": div_path,
                        "is_single_page": False,
                        "children": sub_children
                    })
        elif not children and articles:
            seen_paths = set()
            for art in articles:
                a = art.find("a", href=True)
                if not a:
                    continue
                child_path = a["href"]
                clean_child_path = child_path.split("?")[0]
                if clean_child_path in seen_paths:
                    continue
                seen_paths.add(clean_child_path)
                title_el = art.find(class_=lambda c: c and "title" in c)
                child_title = title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)
                child_file = os.path.join("chapters", f"{self.get_book_slug(child_path)}.html")
                children.append({
                    "title": child_title,
                    "path": child_path,
                    "is_single_page": True,
                    "content_file": child_file,
                    "children": []
                })
                content_tasks.append((child_path, child_title, child_file))

        if content_tasks:
            self._download_content_tasks(book_dir, content_tasks, progress_callback)
            meta = {
                "title": title,
                "path": path,
                "is_single_page": False,
                "content_file": None,
                "downloaded": True,
                "children": children
            }
            self._save_book_meta(book_dir, meta)
            return meta

        meta = {
            "title": title,
            "path": path,
            "is_single_page": False,
            "content_file": None,
            "downloaded": False,
            "children": []
        }
        return meta
    def _download_content_tasks(self, book_dir: str, tasks: List, progress_callback=None):
        total = len(tasks)
        if not tasks:
            return

        def _download(task):
            path, title, rel_path = task
            try:
                content_path = os.path.join(book_dir, rel_path)
                os.makedirs(os.path.dirname(content_path), exist_ok=True)
                child_soup = self.fetch_soup(path)
                html = self.clean_article_html(child_soup, title)
                with open(content_path, "w", encoding="utf-8") as f:
                    f.write(html)
                return True
            except Exception:
                return False

        with ThreadPoolExecutor(max_workers=8) as pool:
            for index, _ in enumerate(pool.map(_download, tasks), start=1):
                if progress_callback and (index % 5 == 0 or index == total):
                    progress_callback(f"Downloading written content ({index}/{total})...", index, total)

    def _save_book_meta(self, book_dir: str, meta: Dict):
        os.makedirs(book_dir, exist_ok=True)
        meta_path = os.path.join(book_dir, "meta.json")
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

    def sync_saved_books(self, progress_callback: Optional[Callable[[str, int, int], None]] = None):
        """Refresh only already-cached reading HTML; never expand into newly found content."""
        saved_books = self.get_downloaded_books()
        total = len(saved_books)
        for index, info in enumerate(saved_books, start=1):
            path = info.get("path")
            title = info.get("title", "Saved book")
            if not path:
                continue
            if progress_callback:
                progress_callback(f"Updating saved content: {title} ({index}/{total})", index, total)
            try:
                book_dir = os.path.join(self.books_dir, self.get_book_slug(path))
                tasks = []
                if info.get("is_single_page") and info.get("content_file"):
                    tasks.append((path, title, info["content_file"]))
                else:
                    def collect(node):
                        if node.get("content_file"):
                            tasks.append((node.get("path"), node.get("title", title), node["content_file"]))
                        for child in node.get("children", []):
                            collect(child)
                    collect(info)
                self._download_content_tasks(book_dir, tasks, progress_callback)
            except Exception:
                # Keep other saved content syncing if one page fails.
                continue

    def sync_tree(self, progress_callback: Optional[Callable[[str, int, int], None]] = None) -> Dict:
        """
        Rebuilds the directory tree and thumbnails, then refreshes only books already
        saved by the user. It does not download content for newly discovered leaves.
        """
        root = {
            "title": "Library",
            "path": "/study?lang=eng",
            "image": None,
            "thumbnail": None,
            "children": []
        }

        top_items = self.parse_library_items("/study?lang=eng")
        root["children"] = top_items

        total_top = len(top_items)
        for idx, item in enumerate(top_items):
            if progress_callback:
                progress_callback(f"Indexing {item['title']}", idx + 1, total_top + 1)
            self._crawl_node(item)

        all_nodes = []
        def _collect_nodes(node):
            all_nodes.append(node)
            for child in node.get("children", []):
                _collect_nodes(child)

        _collect_nodes(root)

        items_with_images = [n for n in all_nodes if n.get("image")]
        total_images = len(items_with_images)
        if total_images > 0 and progress_callback:
            progress_callback("Downloading thumbnails...", total_top, total_top + 1)

        with ThreadPoolExecutor(max_workers=8) as pool:
            future_to_node = {
                pool.submit(self.download_thumbnail, node["image"]): node
                for node in items_with_images
            }
            completed = 0
            for future in future_to_node:
                node = future_to_node[future]
                try:
                    rel_path = future.result()
                    if rel_path:
                        node["thumbnail"] = rel_path
                except Exception:
                    pass
                completed += 1
                if progress_callback and completed % 5 == 0:
                    progress_callback(f"Downloading covers ({completed}/{total_images})", completed, total_images)

        self.save_cache(root)
        self.sync_saved_books(progress_callback)
        return root

    def _crawl_node(self, node: Dict, depth: int = 1, max_depth: int = 4):
        if depth >= max_depth:
            return
        try:
            children = self.parse_library_items(node["path"])
            node["children"] = children
            for child in children:
                self._crawl_node(child, depth + 1, max_depth)
        except Exception:
            pass

    def save_cache(self, tree: Dict):
        with open(self.cache_file, "w", encoding="utf-8") as f:
            json.dump(tree, f, indent=2, ensure_ascii=False)

    def load_cache(self) -> Optional[Dict]:
        if os.path.exists(self.cache_file):
            try:
                with open(self.cache_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None
        return None

    def get_reading_pages(self, node: Dict) -> List[Dict]:
        """Recursively collects all leaf pages with content_file in reading order."""
        pages = []
        if node.get("content_file"):
            pages.append(node)
        for child in node.get("children", []):
            pages.extend(self.get_reading_pages(child))
        return pages

    def find_downloaded_chapter(self, target_path: str) -> Optional[Tuple[Dict, Dict]]:
        """
        Searches all locally downloaded books for a chapter matching target_path.
        Returns (book_meta, chapter_item) or None.
        """
        clean_target = target_path.split("?")[0].strip("/")
        if not os.path.exists(self.books_dir):
            return None
        for slug in os.listdir(self.books_dir):
            meta_file = os.path.join(self.books_dir, slug, "meta.json")
            if not os.path.isfile(meta_file):
                continue
            try:
                with open(meta_file, "r", encoding="utf-8") as f:
                    meta = json.load(f)
                if meta.get("is_single_page") and meta.get("content_file"):
                    m_path = meta.get("path", "").split("?")[0].strip("/")
                    if clean_target == m_path:
                        return (meta, meta)
                def search_node(n):
                    for child in n.get("children", []):
                        cp = child.get("path", "").split("?")[0].strip("/")
                        if cp == clean_target and child.get("content_file"):
                            return child
                        sub = search_node(child)
                        if sub:
                            return sub
                    return None
                matched_child = search_node(meta)
                if matched_child:
                    return (meta, matched_child)
            except Exception:
                continue
        return None

    def find_book_node_for_path(self, target_path: str, tree: Optional[Dict] = None) -> Optional[Tuple[Dict, List[Dict]]]:
        """
        Finds the book/leaf node in the library tree corresponding to target_path.
        Returns (leaf_node, ancestry_stack) or None.
        """
        if tree is None:
            tree = self.load_cache()
        if not tree:
            return None

        clean_target = target_path.split("?")[0].strip("/")

        def search(node, current_stack):
            c_path = node.get("path", "").split("?")[0].strip("/")
            stack = current_stack + [node]
            if not node.get("children"):
                if clean_target == c_path or clean_target.startswith(c_path + "/"):
                    return (node, stack, len(c_path))
                return None
            best = None
            best_len = -1
            for child in node.get("children", []):
                res = search(child, stack)
                if res and res[2] > best_len:
                    best = res
                    best_len = res[2]
            return best

        result = search(tree, [])
        if result:
            return (result[0], result[1])
        return None
