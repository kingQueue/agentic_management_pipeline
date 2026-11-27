# Private RAG curation

- Store private knowledge only in the ignored `rag_data` directory.
- Assign stable document IDs and meaningful metadata kinds such as `project`, `resume`, or `reference`.
- Prefer verified primary material. Mark uncertain content explicitly.
- Search before adding duplicates. Require confirmation before deleting a document.
- Never commit RAG contents, OAuth credentials, tokens, resumes, or private workspace files to Git.
