import importlib.metadata
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from errbot.backend_plugin_manager import BackendPluginManager
from errbot.bootstrap import CORE_STORAGE
from errbot.storage import StoreMixin
from errbot.storage.base import StoragePluginBase
from errbot.utils import entry_point_plugins, find_roots
from google.cloud import datastore

from err_storage_gcd.gcd import DEFAULT_NAMESPACE, CloudDatastore, CloudDataStorePlugin


class SampleObject:
    def __init__(self, label: str, count: int) -> None:
        self.label = label
        self.count = count


class FakeQuery:
    def __init__(self, store: dict[tuple[str, str], datastore.Entity], kind: str) -> None:
        self._store = store
        self._kind = kind
        self.keys_only_called = False

    def keys_only(self) -> None:
        self.keys_only_called = True

    def fetch(self) -> list[datastore.Entity]:
        results = []
        for (entity_kind, _), entity in self._store.items():
            if entity_kind == self._kind:
                if self.keys_only_called:
                    results.append(datastore.Entity(key=entity.key))
                else:
                    results.append(entity)
        return results


class FakeDatastoreClient:
    """In-memory fake of google.cloud.datastore.Client using real Key and Entity objects."""

    def __init__(
        self,
        project: str,
        namespace: str,
        credentials_path: str | None = None,
        shared_store: dict[tuple[str, str], datastore.Entity] | None = None,
    ) -> None:
        self.project = project
        self.namespace = namespace
        self.credentials_path = credentials_path
        self.store: dict[tuple[str, str], datastore.Entity] = shared_store if shared_store is not None else {}
        self.closed = False
        self.queries: list[FakeQuery] = []

    def key(self, kind: str, name: str) -> datastore.Key:
        return datastore.Key(kind, name, project=self.project, namespace=self.namespace)

    def get(self, key: datastore.Key) -> datastore.Entity | None:
        return self.store.get((key.kind, key.name))

    def put(self, entity: datastore.Entity) -> None:
        self.store[(entity.key.kind, entity.key.name)] = entity

    def delete(self, key: datastore.Key) -> None:
        self.store.pop((key.kind, key.name), None)

    def query(self, *, kind: str) -> FakeQuery:
        q = FakeQuery(self.store, kind)
        self.queries.append(q)
        return q

    def close(self) -> None:
        self.closed = True


class TestPackaging:
    def test_entry_point_registered(self):
        eps = importlib.metadata.entry_points(group="errbot.backend_plugins")
        names = [ep.name for ep in eps]
        assert "gcd" in names

        ep = next(ep for ep in eps if ep.name == "gcd")
        plugin_cls = ep.load()
        assert plugin_cls.__name__ == "CloudDataStorePlugin"
        assert issubclass(plugin_cls, StoragePluginBase)

    def test_entry_point_discovers_plug_file(self):
        paths = entry_point_plugins("errbot.backend_plugins")
        plug_files = [Path(p) / "gcd.plug" for p in paths if (Path(p) / "gcd.plug").exists()]
        assert plug_files, "Expected gcd.plug to be discoverable via errbot.backend_plugins entry point"

    def test_repo_root_discovers_plug_file(self):
        repo_root = Path(__file__).resolve().parent.parent
        roots = find_roots(str(repo_root))
        expected = str(repo_root / "src" / "err_storage_gcd")
        assert expected in roots

    def test_backend_plugin_manager_loads_via_entry_point(self, tmp_path):
        bot_config = SimpleNamespace(
            BOT_DATA_DIR=str(tmp_path),
            STORAGE_CONFIG={"project": "test-project"},
        )
        spm = BackendPluginManager(
            bot_config,
            "errbot.storage",
            "GoogleCloudDatastore",
            StoragePluginBase,
            CORE_STORAGE,
        )
        assert spm.plugin_info is not None
        assert spm.plugin_info.name == "GoogleCloudDatastore"

        plugin = spm.load_plugin()
        assert isinstance(plugin, StoragePluginBase)
        assert plugin.__class__.__name__ == "CloudDataStorePlugin"
        assert plugin.prj == "test-project"
        assert plugin.ds_namespace == DEFAULT_NAMESPACE
        assert plugin.credentials == os.path.join(str(tmp_path), "servacc.json")


class TestCloudDataStorePlugin:
    def test_missing_project_raises(self, tmp_path):
        bot_config = SimpleNamespace(BOT_DATA_DIR=str(tmp_path), STORAGE_CONFIG={})
        with pytest.raises(ValueError, match="project"):
            CloudDataStorePlugin(bot_config)

    def test_default_config_values(self, tmp_path):
        bot_config = SimpleNamespace(
            BOT_DATA_DIR=str(tmp_path),
            STORAGE_CONFIG={"project": "my-gcp-project"},
        )
        plugin = CloudDataStorePlugin(bot_config)
        assert plugin.prj == "my-gcp-project"
        assert plugin.ds_namespace == DEFAULT_NAMESPACE
        assert plugin.credentials == os.path.join(str(tmp_path), "servacc.json")

    def test_custom_config_values(self, tmp_path):
        creds_path = str(tmp_path / "custom-sa.json")
        bot_config = SimpleNamespace(
            BOT_DATA_DIR=str(tmp_path),
            STORAGE_CONFIG={
                "project": "custom-project",
                "accountfile": creds_path,
                "namespace": "CustomNamespace",
            },
        )
        plugin = CloudDataStorePlugin(bot_config)
        assert plugin.prj == "custom-project"
        assert plugin.ds_namespace == "CustomNamespace"
        assert plugin.credentials == creds_path

    def test_open_uses_service_account_json(self, tmp_path):
        creds_path = str(tmp_path / "sa.json")
        bot_config = SimpleNamespace(
            BOT_DATA_DIR=str(tmp_path),
            STORAGE_CONFIG={
                "project": "my-project",
                "accountfile": creds_path,
                "namespace": "BotNS",
            },
        )
        plugin = CloudDataStorePlugin(bot_config)

        fake_client = FakeDatastoreClient("my-project", "BotNS", creds_path)
        with patch.object(datastore.Client, "from_service_account_json", return_value=fake_client) as mock_from_sa:
            storage = plugin.open("MyPlugin")

        mock_from_sa.assert_called_once_with(creds_path, project="my-project", namespace="BotNS")
        assert isinstance(storage, CloudDatastore)
        assert storage.kind == "MyPlugin"
        assert storage.ds is fake_client

    def test_open_uses_default_credentials_when_accountfile_is_none(self, tmp_path):
        bot_config = SimpleNamespace(
            BOT_DATA_DIR=str(tmp_path),
            STORAGE_CONFIG={
                "project": "adc-project",
                "accountfile": None,
            },
        )
        plugin = CloudDataStorePlugin(bot_config)

        fake_client = FakeDatastoreClient("adc-project", DEFAULT_NAMESPACE)
        with patch.object(datastore, "Client", return_value=fake_client) as mock_client:
            storage = plugin.open("Core")

        mock_client.assert_called_once_with(project="adc-project", namespace=DEFAULT_NAMESPACE)
        assert isinstance(storage, CloudDatastore)
        assert storage.kind == "Core"


class TestCloudDatastore:
    @pytest.fixture
    def make_storage(self):
        shared_store: dict[tuple[str, str], datastore.Entity] = {}

        def _factory(kind: str = "TestPlugin", namespace: str = "Errbot", project: str = "test-proj"):
            fake_client = FakeDatastoreClient(project, namespace, "/path/sa.json", shared_store=shared_store)
            with patch.object(datastore.Client, "from_service_account_json", return_value=fake_client):
                storage = CloudDatastore(
                    namespace=namespace,
                    kind=kind,
                    project=project,
                    credentials="/path/sa.json",
                )
            return storage, fake_client

        return _factory

    def test_set_and_get_primitives_and_collections(self, make_storage):
        storage, fake_client = make_storage()
        values = {
            "str": "hello",
            "int": 42,
            "bool": True,
            "none": None,
            "dict": {"nested": [1, 2, 3]},
            "int_keys": {1: "one", 2: "two"},
        }
        for key, value in values.items():
            storage.set(key, value)

        for key, expected in values.items():
            assert storage.get(key) == expected

        # Verify 'value' property is excluded from indexes to support payloads > 1500 bytes
        entity = fake_client.store[("TestPlugin", "str")]
        assert "value" in entity.exclude_from_indexes

    def test_set_and_get_custom_object(self, make_storage):
        storage, _ = make_storage()
        obj = SampleObject("demo", 7)
        storage.set("obj", obj)

        loaded = storage.get("obj")
        assert isinstance(loaded, SampleObject)
        assert loaded.label == "demo"
        assert loaded.count == 7

    def test_overwrite_existing_key(self, make_storage):
        storage, _ = make_storage()
        storage.set("k", "first")
        storage.set("k", "second")
        assert storage.get("k") == "second"
        assert storage.len() == 1

    def test_get_missing_key_raises_key_error(self, make_storage):
        storage, _ = make_storage()
        with pytest.raises(KeyError, match="missing"):
            storage.get("missing")

    def test_get_entity_without_value_raises_key_error(self, make_storage):
        storage, fake_client = make_storage()
        empty_entity = datastore.Entity(key=fake_client.key("TestPlugin", "empty"))
        fake_client.put(empty_entity)

        with pytest.raises(KeyError, match="empty"):
            storage.get("empty")

    def test_remove_deletes_key_and_missing_raises_key_error(self, make_storage):
        storage, _ = make_storage()
        storage.set("foo", "bar")
        assert storage.len() == 1

        storage.remove("foo")
        assert storage.len() == 0

        with pytest.raises(KeyError, match="foo"):
            storage.get("foo")

        with pytest.raises(KeyError, match="foo"):
            storage.remove("foo")

    def test_keys_and_len_use_keys_only_queries(self, make_storage):
        storage, fake_client = make_storage()
        assert storage.len() == 0
        assert storage.keys() == []

        storage.set("alpha", 1)
        storage.set("beta", 2)

        assert sorted(storage.keys()) == ["alpha", "beta"]
        assert storage.len() == 2
        assert fake_client.queries
        assert all(q.keys_only_called for q in fake_client.queries)

    def test_namespaces_are_isolated_by_kind(self, make_storage):
        storage_a, _ = make_storage(kind="PluginA")
        storage_b, _ = make_storage(kind="PluginB")

        storage_a.set("shared_key", "from_a")
        storage_b.set("shared_key", "from_b")

        assert storage_a.get("shared_key") == "from_a"
        assert storage_b.get("shared_key") == "from_b"
        assert storage_a.keys() == ["shared_key"]
        assert storage_b.keys() == ["shared_key"]

    def test_close_closes_client(self, make_storage):
        storage, fake_client = make_storage()
        assert fake_client.closed is False
        storage.close()
        assert fake_client.closed is True

    def test_store_mixin_integration(self, tmp_path):
        bot_config = SimpleNamespace(
            BOT_DATA_DIR=str(tmp_path),
            STORAGE_CONFIG={"project": "mixin-project"},
        )
        plugin = CloudDataStorePlugin(bot_config)
        fake_client = FakeDatastoreClient("mixin-project", DEFAULT_NAMESPACE)

        store = StoreMixin()
        with patch.object(datastore.Client, "from_service_account_json", return_value=fake_client):
            store.open_storage(plugin, "SamplePlugin")

        store["greeting"] = "hello"
        assert "greeting" in store
        assert store["greeting"] == "hello"
        assert len(store) == 1
        assert list(store.keys()) == ["greeting"]

        with store.mutable("counter", {"n": 0}) as data:
            data["n"] += 1
        assert store["counter"] == {"n": 1}

        del store["greeting"]
        assert "greeting" not in store

        store.close_storage()
        assert fake_client.closed is True
