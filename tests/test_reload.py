"""A reload during traffic must never return a half-loaded list: every answer must be fully
consistent with exactly one list version (its list_id and its entities)."""
import shutil
import threading

from screening.lists import load_sdn

from conftest import ADMIN, FIX, H

NAMES = ["Banco Nacional de Cuba", "Benevolence International Foundation", "Ayman Al Zawahiri",
         "Nabil Abdul Salam Sayadi", "Aerocaribbean Airlines"]


def test_reload_under_traffic_is_atomic(client, data_dir):
    versions = {}
    for label in ("sdn_a", "sdn_b"):
        sl = load_sdn(FIX / label)
        versions[sl.version["list_id"]] = set(sl.entities)
    assert len(versions) == 2

    errors, seen = [], set()
    stop = threading.Event()

    def traffic():
        i = 0
        while not stop.is_set():
            r = client.post("/screen", json={"name": NAMES[i % len(NAMES)]}, headers=H)
            i += 1
            if r.status_code != 200:
                errors.append(r.status_code)
                continue
            b = r.json()
            lid = b["list_version"]["list_id"]
            seen.add(lid)
            if lid not in versions or any(m["ent_num"] not in versions[lid] for m in b["matches"]):
                errors.append(("mixed", lid))

    threads = [threading.Thread(target=traffic) for _ in range(4)]
    for t in threads:
        t.start()
    for k in range(6):
        src = FIX / ("sdn_b" if k % 2 == 0 else "sdn_a")
        for f in ("sdn.csv", "alt.csv", "add.csv"):
            shutil.copy(src / f, data_dir / f)
        assert client.post("/admin/reload", headers={"X-API-Key": ADMIN}).status_code == 200
    stop.set()
    for t in threads:
        t.join()
    assert not errors
    assert seen == set(versions)  # traffic saw both versions
