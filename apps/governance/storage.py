from pathlib import Path
from uuid import uuid4


class LocalDocumentProvider:
    name = "local"

    def store(self, reference, upload):
        safe_name = f"{uuid4().hex}{Path(upload.name).suffix.lower()}"
        reference.local_file.save(safe_name, upload, save=False)
        reference.original_name = Path(upload.name).name
        reference.mime_type = upload.content_type
        reference.size = upload.size
        reference.provider = self.name
        reference.sync_status = "available"
        return reference

    def delete(self, reference):
        if reference.local_file:
            reference.local_file.delete(save=False)

