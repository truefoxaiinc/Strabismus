import uuid

import pytest

from app.services.storage import storage


def test_storage_rejects_path_traversal():
    with pytest.raises(ValueError, match="Invalid storage key"):
        storage.path_for("../../outside.txt")


def test_storage_path_is_scoped_to_private_root():
    path = storage.path_for(f"{uuid.uuid4()}/profile/avatar.png")
    assert storage.root in path.parents
