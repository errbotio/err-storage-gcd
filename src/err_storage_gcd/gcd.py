import logging
import os
from typing import Any

from errbot.storage.base import StorageBase, StoragePluginBase
from google.cloud import datastore
from jsonpickle import decode, encode

log = logging.getLogger("errbot.storage.gcd")

ACCOUNT_FILE_ENTRY = "accountfile"
PROJECT_ENTRY = "project"
NAMESPACE_ENTRY = "namespace"
DEFAULT_NAMESPACE = "Errbot"  # Datastore namespace, not Errbot plugin namespace


class CloudDatastore(StorageBase):
    def __init__(self, namespace: str, kind: str, project: str, credentials: str | None) -> None:
        log.debug("Try to authenticate Google Cloud Datastore on %s with %s", project, credentials)
        if credentials:
            self.ds = datastore.Client.from_service_account_json(
                credentials,
                project=project,
                namespace=namespace,
            )
        else:
            self.ds = datastore.Client(project=project, namespace=namespace)
        log.debug("API built %s", self.ds)
        self.kind = kind

    def _gkey(self, key: str) -> datastore.Key:
        return self.ds.key(self.kind, key)

    def _get_all_keys(self) -> list[datastore.Entity]:
        query = self.ds.query(kind=self.kind)
        query.keys_only()
        return list(query.fetch())

    def get(self, key: str) -> Any:
        resp = self.ds.get(self._gkey(key))
        if resp is None or "value" not in resp:
            raise KeyError(f"{key} doesn't exist.")
        return decode(resp["value"], keys=True)

    def remove(self, key: str) -> None:
        gkey = self._gkey(key)
        if self.ds.get(gkey) is None:
            raise KeyError(f"{key} doesn't exist.")
        self.ds.delete(gkey)

    def set(self, key: str, value: Any) -> None:
        ent = datastore.Entity(key=self._gkey(key), exclude_from_indexes=("value",))
        ent["value"] = encode(value, keys=True)
        self.ds.put(ent)

    def len(self) -> int:
        return len(self._get_all_keys())

    def keys(self) -> list[str]:
        return [ent.key.name for ent in self._get_all_keys()]

    def close(self) -> None:
        self.ds.close()


class CloudDataStorePlugin(StoragePluginBase):
    def __init__(self, bot_config: Any) -> None:
        super().__init__(bot_config)
        if PROJECT_ENTRY not in self._storage_config:
            raise ValueError(
                'You need to specify a project in your config.py like this: STORAGE_CONFIG = {"project": "albator"}'
            )
        self.credentials = (
            self._storage_config[ACCOUNT_FILE_ENTRY]
            if ACCOUNT_FILE_ENTRY in self._storage_config
            else os.path.join(bot_config.BOT_DATA_DIR, "servacc.json")
        )
        self.prj = self._storage_config[PROJECT_ENTRY]
        self.ds_namespace = self._storage_config.get(NAMESPACE_ENTRY, DEFAULT_NAMESPACE)

    def open(self, namespace: str) -> StorageBase:
        return CloudDatastore(
            kind=namespace,
            namespace=self.ds_namespace,  # Datastore namespace vs Errbot plugin namespace (kind).
            project=self.prj,
            credentials=self.credentials,
        )
