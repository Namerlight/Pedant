import sys
from urllib.request import Request, urlopen

import bs4


class WebpageParser:
    def __init__(self, html_content):
        self.soup = bs4.BeautifulSoup(html_content, 'html.parser')
        self.title = None
        self.meta = None
        self.body_text = None

    def get_metadata(self) -> None:
        """
        Extracts the title and meta description from the HTML content in case we need it for vector metadata.
        """
        title_tag = self.soup.find('title')
        meta_tag = None

        for tag in self.soup.find_all('meta'):
            if tag.get('name', '').lower() == 'description':
                meta_tag = tag
                break
        description = meta_tag.get('content', '').strip() if meta_tag else None

        self.title = title_tag.get_text(' ', strip=True) if title_tag else None
        self.meta = description or None

    def get_body_text(self) -> None:
        """
        Extracts the body text and saves it segmented by paragraphs and lines.
        """
        soup = bs4.BeautifulSoup(str(self.soup), 'html.parser')
        body = soup.body
        if body is None:
            if soup.html:
                self.body_text = []
                return
            body = soup

        for tag in body.find_all(
            ['script', 'style', 'noscript', 'nav', 'header', 'footer', 'aside']
        ):
            tag.decompose()
        for tag in body.find_all(class_='sidebar'):
            tag.decompose()

        for line_break in body.find_all('br'):
            line_break.replace_with('\x00')
        for paragraph in body.find_all('p'):
            paragraph.insert_before('\x00')
            paragraph.insert_after('\x00')

        body_text = body.get_text(' ', strip=True).replace('\x00', '\n')
        self.body_text = self.chunk_body(body_text)

    @staticmethod
    def chunk_body(body_text):
        """
        Chunks the body text into individual lines, removing extra whitespace.
        """
        chunks = []
        for line in body_text.splitlines():
            chunk = ' '.join(line.split())
            if chunk:
                chunks.append(chunk)

        return chunks


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')

    url = 'https://awoiaf.westeros.org/index.php/Storm%27s_End'

    request = Request(
        url,
        headers={
            'User-Agent': (
                'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                'AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/132.0.0.0 Safari/537.36'
            ),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
        },
    )
    with urlopen(request, timeout=30) as response:
        html_content = response.read()

    parser = WebpageParser(html_content)
    parser.get_metadata()
    parser.get_body_text()

    print(f'Title: {parser.title}')
    print(f'Meta description: {parser.meta}')
    print('Body text:', '\n'.join(parser.body_text))