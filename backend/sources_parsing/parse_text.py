import os
import re


class TextParser:
    def __init__(self, file_path):
        self.file_path = file_path
        self.title = None
        self.body_text = []

    def get_metadata(self) -> None:
        self.title = os.path.splitext(os.path.basename(self.file_path))[0]

    def get_body_text(self) -> list[str]:
        with open(self.file_path, encoding='utf-8-sig') as file:
            self.body_text = self.chunk_body(file.read())
        return self.body_text

    @staticmethod
    def chunk_body(body_text: str) -> list[str]:
        paragraphs = re.split(r'\n\s*\n', body_text)
        return [' '.join(paragraph.split()) for paragraph in paragraphs if paragraph.strip()]


if __name__ == '__main__':
    pass