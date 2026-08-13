"""
grant_workspace/vector_store.py
~~~~~~~~~~~~~~~~~~~~~~~~~~
Backwards-compatibility shim.

All grant storage now goes through the shared Supabase cloud store.
This module re-exports GrantCloudStore under the original GrantVectorStore
name so that existing imports in search.py and app.py need no changes.
"""
from grant_workspace.cloud_store import GrantCloudStore as GrantVectorStore

__all__ = ["GrantVectorStore"]
