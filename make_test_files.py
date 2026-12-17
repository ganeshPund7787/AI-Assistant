from pathlib import Path
from pypdf import PdfWriter

writer = PdfWriter()
writer.add_blank_page(width=200, height=200)
writer.write("blank.pdf")
writer.encrypt("secret", algorithm="RC4-128")
writer.write("locked.pdf")

Path("corrupt.pdf").write_bytes(b"%PDF-1.4\ngarbage\n%%EOF")
Path("spaces.txt").write_text("   \n   ", encoding="utf-8")