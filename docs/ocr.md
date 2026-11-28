# OCR on Windows

AskMyDocs recognizes image-heavy pages with little native text. Ordinary pages retain their native text. The original PDF and page numbers are preserved.

Install a Windows build from the [Tesseract installation guide](https://tesseract-ocr.github.io/tessdoc/Installation.html), including English language data. Run `tesseract --version` and `tesseract --list-langs`. If the executable is outside PATH, set `TESSERACT_CMD=C:/Program Files/Tesseract-OCR/tesseract.exe` in `backend/.env`.

## Embedded Tesseract

PyMuPDF's embedded Tesseract engine works with official language data. From the repository root:

```powershell
New-Item -ItemType Directory -Force .tools\tessdata | Out-Null
curl.exe -fLsS https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/eng.traineddata -o .tools\tessdata\eng.traineddata
```

Leave `TESSERACT_CMD` blank. Set `OCR_TESSDATA_PATH` for another directory and `OCR_LANGUAGES` for language codes separated by `+`.

Defaults use 225 DPI, six million pixels, 12 scanned pages per extraction, and a 12-second timeout per page. Page status distinguishes unavailable OCR, timeout, and low CLI confidence. Embedded OCR marks successful pages as `recognized_unscored`. Mixed PDFs retain usable text when a scan fails. An owner can reprocess older mixed PDFs with the re-index endpoint. Handwriting, faint text, rotation, and scanned tables can require manual correction.
