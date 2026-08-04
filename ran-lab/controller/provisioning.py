"""Idempotent Open5GS subscriber provisioning and UE config rendering.

Subscriber document format is pinned to the Open5GS 2.7/2.8 schema used by
upstream misc/db/open5gs-dbctl (v0.10.x).
"""

from pathlib import Path

import pymongo
import yaml

DB_URI = "mongodb://127.0.0.1/open5gs"
BASE_IMSI = 999700000000001
KEY = "465B5CE8B199B49FAA5F0A2EE238A6BC"
OPC = "E8ED289DEBA952E4283B54E88E6183CA"


def supi_for(index):
    return f"imsi-{BASE_IMSI + index:015d}"


def subscriber_doc(imsi):
    return {
        "imsi": imsi,
        "subscribed_rau_tau_timer": 12,
        "network_access_mode": 0,
        "subscriber_status": 0,
        "access_restriction_data": 32,
        "slice": [{
            "sst": 1,
            "default_indicator": True,
            "session": [{
                "name": "internet",
                "type": 3,
                "pcc_rule": [],
                "ambr": {"uplink": {"value": 1, "unit": 3},
                         "downlink": {"value": 1, "unit": 3}},
                "qos": {"index": 9,
                        "arp": {"priority_level": 8,
                                "pre_emption_capability": 1,
                                "pre_emption_vulnerability": 1}},
            }],
        }],
        "ambr": {"uplink": {"value": 1, "unit": 3},
                 "downlink": {"value": 1, "unit": 3}},
        "security": {"k": KEY, "amf": "8000", "op": None, "opc": OPC},
        "schema_version": 1,
        "__v": 0,
    }


def provision_subscribers(count):
    client = pymongo.MongoClient(DB_URI)
    col = client.get_default_database().subscribers
    for i in range(count):
        imsi = supi_for(i)[len("imsi-"):]
        col.replace_one({"imsi": imsi}, subscriber_doc(imsi), upsert=True)
    client.close()


def render_ue_configs(template_path, out_dir, count):
    """Generate per-UE YAML files with sequential SUPIs. Returns paths."""
    template = yaml.safe_load(Path(template_path).read_text())
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i in range(count):
        cfg = dict(template)
        cfg["supi"] = supi_for(i)
        cfg["useNamespace"] = True
        # Namespace-mode TUNs are created in the root namespace before being
        # moved; unique names avoid EBUSY races between concurrent UEs.
        cfg["tunName"] = f"uesimtun{i}"
        path = out_dir / f"ue-{i:03d}.yaml"
        path.write_text(yaml.safe_dump(cfg, sort_keys=False))
        paths.append(path)
    return paths
