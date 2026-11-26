"""The shared Oracle server has no memory_fts search table (SQLite FTS5): the nightly purge failed there with ORA-00942."""
from munshi_cloud.memory.store import MemoryStore
from munshi_cloud.store import Store


def test_memory_store_skips_the_search_index_on_oracle(tmp_path):
    store = Store(str(tmp_path / "core.sqlite"))
    store.dialect = "oracle"                                  # what the live store reports; no memory_fts table exists
    memory = MemoryStore(store)
    store._conn.execute("DROP TABLE IF EXISTS memory_fts")
    item = memory.add_item(tenant_id="t", user_id="u", layer="semantic", key="k", content="chai")
    memory.update_item(item["id"], content="doodh patti")
    assert memory.search("u", "chai") == {}
    memory.purge(30)
    memory.forget_user("u")
