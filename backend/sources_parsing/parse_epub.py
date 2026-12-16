import posixpath
import re
import sys
import zipfile
from collections import Counter
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree

import bs4
from bs4.element import NavigableString, Tag


class EPUBParser:
    def __init__(self, epub_path):
        self.epub_path = epub_path
        self.title = None
        self.author: list[str] = []
        self.body_text: list[str] = []
        self.chapters: list[str] = []

    def get_metadata(self) -> None:
        with zipfile.ZipFile(self.epub_path) as epub:
            package_path = self._get_package_path(epub)
            package = ElementTree.fromstring(epub.read(package_path))

        self.title = self._get_package_text(package, 'title')
        self.author = self._get_package_authors(package)

    def get_body_text(self) -> None:
        with zipfile.ZipFile(self.epub_path) as epub:
            package_path = self._get_package_path(epub)
            package = ElementTree.fromstring(epub.read(package_path))
            manifest = {
                item.get('id'): item
                for item in package.iter()
                if item.tag.endswith('}item') and item.get('id') and item.get('href')
            }
            package_dir = posixpath.dirname(package_path)
            spine_items = []
            for itemref in package.iter():
                if itemref.tag.endswith('}itemref') and itemref.get('linear', 'yes') != 'no':
                    item = manifest.get(itemref.get('idref'))
                    if item is not None and 'nav' not in item.get('properties', '').split():
                        path = self._resolve_path(package_dir, item.get('href'))
                        if path in epub.namelist():
                            spine_items.append((path, epub.read(path)))

            toc_path = self._get_toc_path(package, manifest, package_dir, epub.namelist())
            toc_data = epub.read(toc_path) if toc_path else None
            title = self._get_package_text(package, 'title')

        body_chunks = []
        heading_titles = []
        for _, chapter in spine_items:
            soup = bs4.BeautifulSoup(chapter, 'html.parser')
            for tag in soup.find_all(['script', 'style', 'noscript', 'nav']):
                tag.decompose()
            body = soup.body or soup

            for heading in body.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6']):
                text = ' '.join(heading.get_text('', strip=True).split())
                if text and text.casefold() != (title or '').casefold():
                    heading_titles.append(text)

            body_chunks.extend(self._extract_body_chunks(body))

        toc_titles = self._get_toc_titles(toc_data, title) if toc_data else []
        self.chapters = self._clean_chapter_titles(toc_titles, title)
        if not self.chapters:
            self.chapters = self._clean_chapter_titles(heading_titles, title)
        self.body_text = self._clean_chunks(body_chunks, title)

    @staticmethod
    def chunk_body(body_text):
        chunks = []
        for line in body_text.splitlines():
            chunk = ' '.join(line.split())
            if chunk:
                if len(chunk) > 2000:
                    sentences = re.split(r'(?<=[.!?])\s+', chunk)
                    for start in range(0, len(sentences), 5):
                        chunks.append(' '.join(sentences[start:start + 5]))
                else:
                    chunks.append(chunk)
        return chunks

    @classmethod
    def _extract_body_chunks(cls, body):
        block_tags = {
            'address', 'article', 'blockquote', 'dd', 'div', 'dl', 'dt', 'figcaption',
            'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'li', 'ol', 'p', 'pre', 'section',
            'table', 'td', 'th', 'tr', 'ul',
        }
        chunks = []

        def flush(text):
            value = ''.join(text)
            text.clear()
            chunks.extend(cls.chunk_body(value))

        def walk(element):
            text = []
            for child in element.children:
                if isinstance(child, NavigableString):
                    text.append(str(child))
                elif isinstance(child, Tag) and child.name == 'br':
                    flush(text)
                elif isinstance(child, Tag) and child.name in block_tags:
                    flush(text)
                    walk(child)
                    flush(text)
                elif isinstance(child, Tag):
                    walk_inline(child, text)
            flush(text)

        def walk_inline(element, text):
            for child in element.children:
                if isinstance(child, NavigableString):
                    text.append(str(child))
                elif isinstance(child, Tag) and child.name == 'br':
                    flush(text)
                elif isinstance(child, Tag) and child.name in block_tags:
                    flush(text)
                    walk(child)
                    flush(text)
                elif isinstance(child, Tag):
                    walk_inline(child, text)

        text = []
        walk_inline(body, text)
        flush(text)
        return chunks

    def _clean_chunks(self, chunks, title):
        counts = Counter(chunks)
        cleaned = []
        boilerplate = (
            'all rights reserved', 'isbn', 'library of congress',
            'copyright', 'rights reserved',
        )
        for chunk in chunks:
            lower = chunk.casefold()
            if not any(char.isalpha() for char in chunk):
                continue
            if any(phrase in lower for phrase in boilerplate):
                continue
            repeated_label = (
                len(chunk) <= 60
                and counts[chunk] >= 50
                and (
                    chunk.casefold() == (title or '').casefold()
                    or lower == 'back to text'
                    or chunk.isupper()
                    or not chunk.endswith(('.', '!', '?', '"', '”', '’'))
                )
            )
            if not repeated_label:
                cleaned.append(chunk)
        return cleaned

    @staticmethod
    def _clean_chapter_titles(titles, book_title):
        ignored = {
            'about the author', 'acknowledgements', 'acknowledgments',
            'contents', 'cover', 'copyright', 'copyrightnotice', 'dedication',
            'maps', 'start', 'tableofcontents', 'titlepage',
        }
        chapters = []
        for title in titles:
            normalized = ''.join(char for char in title.casefold() if char.isalnum())
            if (
                not title
                or title.casefold() == (book_title or '').casefold()
                or normalized in ignored
                or normalized.startswith(('alsoby', 'copyright'))
                or title in chapters
            ):
                continue
            chapters.append(title)
        return chapters

    @staticmethod
    def _get_package_path(epub):
        container = ElementTree.fromstring(epub.read('META-INF/container.xml'))
        for rootfile in container.iter():
            if rootfile.tag.endswith('}rootfile'):
                return rootfile.get('full-path')
        raise ValueError('EPUB container does not declare a package document')

    @staticmethod
    def _get_package_text(package, name):
        for element in package.iter():
            if element.tag.endswith(f'}}{name}') and element.text:
                return element.text.strip() or None
        return None

    @staticmethod
    def _get_package_authors(package):
        authors = []
        for element in package.iter():
            if not element.tag.endswith('}creator') or not element.text:
                continue
            role = next(
                (value for key, value in element.attrib.items() if key.endswith('}role')),
                None,
            )
            if role and role.casefold() not in {'aut', 'author'}:
                continue
            author = element.text.strip()
            if author and author not in authors:
                authors.append(author)
        return authors

    @classmethod
    def _get_toc_path(cls, package, manifest, package_dir, names):
        spine = next((element for element in package.iter() if element.tag.endswith('}spine')), None)
        toc_id = spine.get('toc') if spine is not None else None
        items = sorted(
            manifest.values(),
            key=lambda item: 'nav' not in item.get('properties', '').split(),
        )
        for item in items:
            if (
                item.get('id') == toc_id
                or 'nav' in item.get('properties', '').split()
                or item.get('media-type') == 'application/x-dtbncx+xml'
            ):
                path = cls._resolve_path(package_dir, item.get('href'))
                if path in names:
                    return path
        return None

    @staticmethod
    def _get_toc_titles(toc_data, book_title=None):
        if b'<ncx' in toc_data.lower():
            root = ElementTree.fromstring(toc_data)
            labels = [
                element for element in root.iter()
                if element.tag.endswith('}navLabel')
            ]
            titles = [' '.join(''.join(label.itertext()).split()) for label in labels]
            return [
                title for title in titles
                if title
                and title.casefold() != (book_title or '').casefold()
                and title.casefold() not in {'cover', 'title page'}
            ]

        soup = bs4.BeautifulSoup(toc_data, 'html.parser')
        navs = soup.find_all('nav')
        if navs:
            nav = next(
                (
                    element for element in navs
                    if any(
                        'toc' in value
                        for key, raw in element.attrs.items()
                        if key.endswith('type')
                        for value in (raw if isinstance(raw, list) else [raw])
                    )
                ),
                navs[0],
            )
            titles = []
            links = nav.find_all('a')
            for link in links:
                title = ' '.join(link.get_text('', strip=True).split())
                if (
                    title
                    and title.casefold() != (book_title or '').casefold()
                    and title.casefold() not in {'cover', 'title page'}
                    and title not in titles
                ):
                    titles.append(title)
            return titles
        return []

    @staticmethod
    def _resolve_path(package_dir, href):
        href_path = unquote(urlsplit(href).path)
        return posixpath.normpath(posixpath.join(package_dir, href_path))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')

    # epub_path = r'D:\Files\Books\C.S.Lewis\Narnia 1 - The Lion, The Witch and The W - Lewis_ C.S_.epub'
    epub_path = r'D:\Files\Books\Rick Riordan\Percy Jackson 1 - The Lightning Thief - Riordan_ Rick.epub'
    parser = EPUBParser(epub_path)
    parser.get_metadata()
    parser.get_body_text()

    print(f'Title: {parser.title}')
    print(f'Author: {", ".join(parser.author)}')
    print('Chapters:')
    print('\n'.join(parser.chapters))
    print('Body text:')
    print('\n'.join(parser.body_text))
