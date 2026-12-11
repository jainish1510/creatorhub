"""License classification from Hub metadata. Reports what the metadata says; never certifies legal safety."""
from __future__ import annotations

PERMISSIVE = {"apache-2.0", "mit", "bsd-2-clause", "bsd-3-clause", "isc", "unlicense", "cc0-1.0", "bsd", "zlib", "cc-by-4.0", "cc-by-3.0", "wtfpl", "mpl-2.0", "bsl-1.0"}
COPYLEFT = {"gpl-3.0", "gpl-2.0", "agpl-3.0", "lgpl-3.0", "lgpl-2.1", "cc-by-sa-4.0", "cc-by-sa-3.0", "eupl-1.2"}
RESTRICTED_HINTS = ("nc", "non-commercial", "noncommercial", "research", "openrail", "llama", "gemma", "creativeml", "bigscience", "deepfloyd", "flux", "stability", "community", "other", "custom")


def classify(license_id: str | None, gated: bool | str = False) -> dict:
    lid = (license_id or "").strip().lower()
    if not lid:
        cls, msg = "unknown", "No license is declared in the model metadata. Read the model card before any commercial use."
    elif lid in PERMISSIVE:
        cls, msg = "permissive", "The declared license is generally permissive for commercial use. Still verify the model card and any attribution requirements."
    elif lid in COPYLEFT:
        cls, msg = "copyleft", "Copyleft license: commercial use may be allowed with obligations (source sharing, share-alike). Read the terms."
    elif any(h in lid for h in RESTRICTED_HINTS):
        cls, msg = "restricted", "Custom or restricted license (may limit commercial use, add acceptable-use rules, or require attribution). Read the license text before commercial use."
    else:
        cls, msg = "unknown", "License not recognised by this app. Read the model card."
    if gated:
        msg += " This repository is gated: you must accept its terms on Hugging Face and provide your own access token."
    return {"id": lid or None, "class": cls, "message": msg, "gated": bool(gated)}
