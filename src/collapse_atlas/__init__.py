"""Collapse Atlas, a bilingual open-ended response benchmark."""

__version__ = "0.1.0"

BACKENDS = ("api", "sentence-transformers", "tfidf-svd", "tfidf-char")
PROJECTIONS = ("auto", "pca", "umap", "tsne")
