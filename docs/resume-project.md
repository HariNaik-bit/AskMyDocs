# AskMyDocs

AskMyDocs is a private PDF question-answering workspace that combines retrieval with Gemini and links claims back to their source pages.

- Built a FastAPI and React document workspace for PDFs, OCR, cross-document comparison, conversation history and evidence-linked answers.
- Implemented MiniLM and FAISS hybrid retrieval with per-user document isolation. Measured 100% Recall@5 on a 20-question synthetic holdout.
- Evaluated 20 fresh synthetic questions with 90% strict fact matching, 100% citation correctness and 91.3% citation completeness. The measured mean was 2.60 seconds.

**Stack** React, Vite, Tailwind, FastAPI, PostgreSQL, Gemini, Sentence Transformers, FAISS, PyMuPDF, Tesseract and Docker configuration. Repository and live demo links are pending verified publication.
